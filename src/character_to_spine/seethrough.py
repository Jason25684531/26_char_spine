"""See-through（shitagaki-lab/see-through）本機圖層分解的執行器。

See-through 裝在主套件之外的獨立環境（install.ps1 -SeeThrough），以子程序執行：結束時作業系統回收全部
VRAM 與 RAM，主套件不需要 torch。角色圖片只在本機處理，唯一的網路存取是第一次下載模型權重。

位置（C2S_SEETHROUGH 可改向）：<home>/repo（固定 commit 的官方 Repo）、<home>/venv、<home>/hf_cache（模型權重）。
輸出：<快取>/<鍵>/src/<標籤>.png（RGBA，1:1 正方形，邊長＝配置的解析度）與 <標籤>_depth.png，<快取>/<鍵>/run.json。
"""
import ctypes
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
import zlib
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from . import C2SError, exclusive, load_json, save_json
from .inpaint import python_exe

ALPHA_MIN = 8
SEED = 42  # 官方預設
# 每張圖分解兩次：擴散生成對隨機種子敏感。試點實測 3D 算圖風角色在 seed 42 完全沒有頭髮與軀幹圖層，
# seed 7 有完整的後髮與上衣（全圖重組誤差 0.316 → 0.174）。每個部件的補圖候選從兩組圖層中挑，仍由凍結門檻與目視決定
SEEDS = (42, 7)
# 配置的參數全部取自官方 README 與 inference/scripts（2026-11 的 commit）；只用官方支援的方式
CONFIGS = {
    "bf16": {"script": "inference_psd.py", "args": []},
    "bf16-offload": {"script": "inference_psd.py", "args": ["--group_offload"]},
    # NF4 權重全部放在 GPU：官方 NF4 腳本預設開 group offload，會在主機記憶體留一份權重；
    # 本機實測（RTX 4060 8 GB、RAM 16 GB 且常只剩 3～4 GB）載入時 commit 耗盡，cuBLAS 初始化失敗。關掉後 VRAM 峰值約 7 GB
    "nf4": {"script": "inference_psd_quantized.py", "args": ["--no_group_offload"]},
    "nf4-offload": {"script": "inference_psd_quantized.py", "args": []},  # 官方預設：省 VRAM、吃主機記憶體
    "blockswap": {"script": "inference_psd_blockswap.py", "args": []},
}
# (最少 VRAM MB, 依序嘗試的 (配置, 解析度))。8 GB 從 NF4 1024 開始（使用者要求，1280 等實測有餘裕才提高）。
# 記憶體不足（VRAM 或主機）時換下一個：GPU 放不下就改 offload，offload 吃不下就降解析度
LADDERS = [
    (15000, [("bf16", 1280), ("bf16-offload", 1280), ("nf4", 1024)]),
    (11000, [("bf16-offload", 1280), ("nf4", 1024), ("nf4-offload", 1024)]),
    (7000, [("nf4", 1024), ("nf4-offload", 1024), ("nf4", 896)]),
]
DOWNLOAD_MB = 9000  # 第一次執行要下載的權重加上暫存（實測值見 docs/acceptance/v1.3.0/hardware.json）
WORK_MB = 1000      # 已有權重時，一張圖的輸出與暫存
# 主機記憶體不足（MemoryError、cuBLAS 配置失敗）和 VRAM 不足一樣，換更省的配置重試
OOM_MARKERS = ("out of memory", "outofmemoryerror", "cudaerrormemoryallocation", "cublas_status_alloc_failed", "memoryerror")


MIN_RAM_FREE_MB = 4000     # 啟動分解前至少要有的可用實體記憶體：載入模型約需 4 GB（v1.3.0 兩次在載入時被系統記憶體保護終止）
MIN_COMMIT_FREE_MB = 6000  # 可用 commit（實體＋分頁檔）：v1.3.0 被終止時只剩 1.5 GB


class ResourceShort(C2SError):
    """可用記憶體不足，不啟動分解（避免被系統的記憶體保護終止）。不是永久失敗：稍後資源足夠時再試。"""


def free_memory_mb():
    """(可用實體記憶體, 可用 commit)，MB。非 Windows 回傳 None（不檢查）。"""
    if sys.platform != "win32":
        return None

    class Mem(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
            (n, ctypes.c_ulonglong) for n in ("total", "avail", "tpf", "apf", "tv", "av", "aev")]
    m = Mem()
    m.dwLength = ctypes.sizeof(m)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.avail >> 20, m.apf >> 20


class Blocked(C2SError):
    """硬體或環境不足，無法執行任何官方配置。流程改用原有引擎。"""


def home():
    return Path(os.environ.get("C2S_SEETHROUGH") or
                Path(os.environ.get("LOCALAPPDATA", Path.home())) / "character-to-spine" / "seethrough")


def repo_commit(h):
    try:
        return subprocess.run(["git", "-C", str(h / "repo"), "rev-parse", "HEAD"], capture_output=True, text=True,
                              timeout=30).stdout.strip() or "unknown"
    except OSError:
        return "unknown"


def _free_ram_mb():
    if sys.platform != "win32":
        return None

    class Mem(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
            (n, ctypes.c_ulonglong) for n in ("total", "avail", "tpf", "apf", "tv", "av", "aev")]
    m = Mem()
    m.dwLength = ctypes.sizeof(m)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.total >> 20, m.avail >> 20


def hardware():
    """GPU、VRAM、RAM、磁碟。不匯入 torch：用 nvidia-smi 與標準函式庫。"""
    hw = {"gpu": None, "cuda": False, "vram_mb": 0, "vram_free_mb": 0, "python": sys.version.split()[0]}
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,memory.free,driver_version",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=30).stdout
        name, total, free, driver = [x.strip() for x in out.splitlines()[0].split(",")]
        hw.update(gpu=name, cuda=True, vram_mb=int(total), vram_free_mb=int(free), driver=driver)
    except (OSError, IndexError, ValueError, subprocess.TimeoutExpired):
        pass
    ram = _free_ram_mb()
    if ram:
        hw.update(ram_mb=ram[0], ram_free_mb=ram[1])
    h = home()
    hw["disk_free_mb"] = shutil.disk_usage(h if h.exists() else h.anchor or Path.home()).free >> 20
    return hw


def pick_configs(hw):
    """依 VRAM 由好到省排列的配置清單；不足以執行任何官方配置時為空。"""
    if not hw.get("cuda"):
        return []
    ladder = next((cfgs for need, cfgs in LADDERS if hw["vram_mb"] >= need), [])
    return [{"name": n, "resolution": r, **CONFIGS[n]} for n, r in ladder]


def _cleared_png(src):
    """透明像素的 RGB 清零後的 PNG：原圖透明區殘留的顏色不能讓模型當成角色的一部分。"""
    a = np.array(Image.open(src).convert("RGBA"))
    a[a[..., 3] < ALPHA_MIN] = 0
    buf = io.BytesIO()
    Image.fromarray(a).save(buf, format="PNG")
    return a, buf.getvalue()


def _complete(keydir):
    run = keydir / "run.json"
    if not run.exists():
        return None
    rec = load_json(run)
    if rec.get("status") != "ok" or not all((keydir / "src" / f).exists() for f in rec.get("files", [])):
        return None
    return rec


NOT_LAYERS = ("src_img", "src_head", "reconstruction", "head")  # head 只是官方用來裁頭部的整顆頭，不是語意圖層


def unpad(arr, size):
    """官方 center_square_pad_resize 的反函式：正方形圖（邊長＝解析度）→ 原圖 (w, h) 的座標。
    RGBA 以預乘 alpha 縮放，透明像素的顏色不會滲進邊緣。"""
    w, h = size
    sz = max(w, h)
    px, py = (sz - w) // 2, (sz - h) // 2
    if arr.shape[0] != sz:
        interp = cv2.INTER_AREA if arr.shape[0] > sz else cv2.INTER_LINEAR
        if arr.ndim == 3 and arr.shape[2] == 4:
            a = arr[..., 3:4].astype(np.float32) / 255
            pm = np.concatenate([arr[..., :3] * a, a * 255], -1)
            pm = cv2.resize(pm, (sz, sz), interpolation=interp)
            alpha = pm[..., 3:4] / 255
            rgb = np.where(alpha > 1e-3, pm[..., :3] / np.maximum(alpha, 1e-3), 0)
            arr = np.clip(np.concatenate([rgb, pm[..., 3:4]], -1), 0, 255).round().astype(np.uint8)
        else:
            arr = cv2.resize(arr, (sz, sz), interpolation=interp)
    return arr[py:py + h, px:px + w]


UNPADDED = "unpadded-1"  # load_layers 存回的快取格式與算法版本：改了 unpad 或 load_layers 的輸出就改這個字串


def load_layers(d, size):
    """{標籤: (RGBA，原圖座標，透明區 RGB 為 0；深度 0~1，越小越靠近鏡頭，圖層外為 1)}
    第一次算出的結果（只含有內容的圖層）存回同一個資料夾的 unpadded_<鍵>.npz，旁邊的 .sha256 記它的雜湊：
    之後直接讀它，不再解碼與縮放每個圖層（v1.5.1 實測 70 層要 20 秒）。鍵涵蓋每個來源 PNG 的內容與原圖尺寸；
    雜湊不符（損毀）或讀不出來就當沒有快取重算。"""
    d = Path(d)
    pngs = sorted(d.glob("*.png"))
    key = hashlib.sha256(f"{UNPADDED}|{tuple(size)}".encode() + b"".join(
        p.name.encode() + hashlib.sha256(p.read_bytes()).digest() for p in pngs)).hexdigest()[:16]
    cache = d / f"unpadded_{key}.npz"
    try:
        data = cache.read_bytes()
        if hashlib.sha256(data).hexdigest() == cache.with_suffix(".sha256").read_text(encoding="ascii").strip():
            with np.load(io.BytesIO(data)) as z:
                return {t: (z[t], z[f"{t}.depth"].astype(np.float32) / 255 if f"{t}.depth" in z.files
                            else np.where(z[t][..., 3] > 128, 0.5, 1).astype(np.float32)) for t in json.loads(str(z["tags"]))}
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, zlib.error):
        pass  # 沒有快取、損毀或格式不對：重算
    out, keep = {}, {}
    for p in pngs:
        tag = p.stem
        if tag.endswith("_depth") or tag in NOT_LAYERS:
            continue
        rgba = unpad(np.array(Image.open(p).convert("RGBA")), size)
        rgba[rgba[..., 3] < ALPHA_MIN] = 0
        if not (rgba[..., 3] > 128).any():
            continue
        keep[tag] = rgba
        dp = p.with_name(f"{tag}_depth.png")
        if dp.exists():
            keep[f"{tag}.depth"] = unpad(np.array(Image.open(dp).convert("L")), size)
        depth = keep[f"{tag}.depth"].astype(np.float32) / 255 if dp.exists()             else np.where(rgba[..., 3] > 128, 0.5, 1).astype(np.float32)
        out[tag] = (rgba, depth)
    try:
        buf = io.BytesIO()
        np.savez_compressed(buf, tags=np.array(json.dumps(list(out))), **keep)
        for old in d.glob("unpadded_*"):  # 同一個資料夾只會有一個原圖尺寸；舊鍵的檔案不留
            old.unlink(missing_ok=True)
        cache.write_bytes(buf.getvalue())
        cache.with_suffix(".sha256").write_text(hashlib.sha256(buf.getvalue()).hexdigest(), encoding="ascii")
    except OSError:
        pass  # 快取資料夾不能寫：照樣回傳結果
    return out


MATCH = 0.10     # 單一像素與原圖的平均誤差（0~1）在這以內算「畫的是同一個東西」（與融合的可見區門檻 VISIBLE_MAE_MAX 相同）
PICK_MIN = 0.05  # 圖層至少畫出部件看得見像素的這個比例，才算這個部件的來源
RIM_FRAC = 0.006  # 遮擋物外緣窄帶寬（畫面長邊的比例；887px 高約 5px）
GAP = 9          # 延伸時一併收進的細縫寬度上限（閉運算核寬，px）
SAME = 0.06      # 與 fusion 判定「和原圖幾乎相同」的標準相同：被遮區裡這樣的像素是遮擋物本身


def picks(rgba, layers, visible):
    """哪些圖層畫的是這個部件：在部件看得見的實心像素上與原圖相符的比例。回傳 [(標籤, 比例, 深度中位數)]，由相符多到少。
    以內容比對而不是以名稱對照：不同畫風、不同 parts.json 的命名都適用。"""
    solid = visible & (rgba[..., 3] > 200)
    n = int(solid.sum())
    out = []
    if n == 0:
        return out
    for tag, (lay, depth) in layers.items():
        on = solid & (lay[..., 3] > 128)
        if not on.any():
            continue
        err = np.abs(lay[..., :3].astype(np.int16) - rgba[..., :3]).mean(-1) / 255
        share = float((err[on] < MATCH).sum()) / n
        if share >= PICK_MIN:
            out.append((tag, round(share, 4), float(np.median(depth[lay[..., 3] > 128]))))
    return sorted(out, key=lambda x: -x[1])


OWN_MIN = 0.15  # 圖層屬於部件的雙向門檻：圖層相符像素落在部件的比例、部件可見像素被圖層解釋的比例，兩者都要達到


def owners(rgba, layers, visible):
    """{部件: [圖層]}：圖層 t 屬於部件 P，要 t 的相符像素有 OWN_MIN 以上落在 P 看得見的範圍，而且 P 看得見的實心像素
    有 OWN_MIN 以上被 t 解釋。只看單一方向會出錯：多邊形包住了別的部件時（裙子包住鞋），多數決把鞋子圖層判給裙子；
    只看「解釋了部件幾成」則會讓吉他挑到只沾一點邊的上衣圖層。一個圖層可以屬於多個部件（兩隻腳共用鞋子圖層）。"""
    solid = rgba[..., 3] > 200
    vis = {n: v & solid for n, v in visible.items()}
    out = {n: [] for n in visible}
    for t in layers:
        m = _matches(rgba, layers, [t]) & solid
        counts = {n: int((m & v).sum()) for n, v in vis.items()}
        total = sum(counts.values())
        ok = {n: c / total for n, c in counts.items() if total and c / total >= OWN_MIN and c / max(1, int(vis[n].sum())) >= OWN_MIN}
        for n, frac in ok.items():
            if frac >= 0.5 * max(ok.values()):  # 共享時只留份量相近的部件：兩隻腳共用鞋子；後髮不因頭的多邊形包到一圈而歸頭
                out[n].append(t)
    return out


def candidate(layers, tags):
    """把選定的圖層由遠到近（深度大的先畫）疊成一張 RGBA 候選圖。"""
    order = sorted(tags, key=lambda t: -float(np.median(layers[t][1][layers[t][0][..., 3] > 128])))
    h, w = layers[order[0]][0].shape[:2]
    rgb, alpha = np.zeros((h, w, 3), np.float32), np.zeros((h, w, 1), np.float32)
    for t in order:
        lay = layers[t][0]
        a = lay[..., 3:4].astype(np.float32) / 255
        rgb = lay[..., :3] * a + rgb * (1 - a)
        alpha = a + alpha * (1 - a)
    out = np.zeros((h, w, 4), np.uint8)
    out[..., :3] = np.clip(np.where(alpha > 0, rgb / np.maximum(alpha, 1e-6), 0), 0, 255).round()  # rgb 是預乘後累加的
    out[..., 3] = (alpha[..., 0] * 255).round()
    out[out[..., 3] < ALPHA_MIN] = 0
    return out


def extend(rgba, part, above, cand):
    """補圖範圍超出原多邊形：候選圖在「被上層部件遮住」而且「不是遮擋物本身」（顏色與原圖不同）的地方，
    只取與部件相連的區塊。原圖看得見的區域都不在 above 裡，所以任何部件的可見像素都不會改變。"""
    fg = rgba[..., 3] > ALPHA_MIN
    differ = np.abs(cand[..., :3].astype(np.int16) - rgba[..., :3]).mean(-1) / 255 >= SAME
    opaque = (cand[..., 3] > 128) & above & fg & ~part
    grow = (opaque & differ).astype(np.uint8)
    out = part
    if grow.any():
        n, lab = cv2.connectedComponents(grow)
        touch = cv2.dilate(part.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
        keep = np.unique(lab[touch & (lab > 0)])
        out = part | np.isin(lab, keep[keep > 0])
    # 和原圖幾乎一樣的地方大多是遮擋物本身，不併入；但夾在部件內容之間的細縫（上層多邊形包到一條下層的暗部）
    # 要併入，否則上層一動就露出一道縫。只收閉運算補得起來的寬度
    k = np.ones((GAP, GAP), np.uint8)
    return out | (opaque & ~differ & cv2.morphologyEx(out.astype(np.uint8), cv2.MORPH_CLOSE, k).astype(bool))


def _matches(rgba, layers, tags):
    """這些圖層在每個像素是否「畫的是原圖這個像素」。"""
    out = np.zeros(rgba.shape[:2], bool)
    for t in tags:
        lay = layers[t][0]
        err = np.abs(lay[..., :3].astype(np.int16) - rgba[..., :3]).mean(-1) / 255
        out |= (lay[..., 3] > 128) & (err < MATCH)
    return out


def reassign(rgba, parts, masks, layers):
    """用圖層校正多邊形分界：原本歸下層部件的可見像素，若只和某個上層部件的圖層相符（下層部件自己的圖層不認得它），
    就併入那個上層部件。遮擋物畫在多邊形外的邊緣（垂下的蕾絲、吉他木邊）不再被當成下層部件看得見的像素原樣保留。
    只往 z 較高的部件併、只併與該部件相連的區塊；直接修改 masks，回傳 {部件: 併入的像素數}。"""
    fg = rgba[..., 3] > ALPHA_MIN
    order = sorted(parts, key=lambda p: p["z"])
    names = [p["name"] for p in order if p["name"] in masks]
    owner = np.full(fg.shape, -1, np.int32)
    for i, n in enumerate(names):
        owner[masks[n]] = i
    tags_of = owners(rgba, layers, {n: (owner == i) & fg for i, n in enumerate(names)})
    own_match = {n: _matches(rgba, layers, tags_of[n]) for n in names}
    cover = {n: np.any([layers[t][0][..., 3] > 128 for t in tags_of[n]], axis=0) if tags_of[n] else np.zeros(fg.shape, bool)
             for n in names}
    # 遮擋物外緣（反鋸齒、滾邊）顏色是混合的，連遮擋物自己的圖層也不完全相符：在它遮罩外這條窄帶內，
    # 只要它的圖層蓋著、下層部件的圖層不認得，就歸它。窄帶限制住模型 alpha 畫太胖時的誤抓
    band = max(3, round(RIM_FRAC * max(fg.shape)))
    kb = np.ones((2 * band + 1, 2 * band + 1), np.uint8)
    moved = {}
    k = np.ones((3, 3), np.uint8)
    for qi in range(len(names) - 1, -1, -1):
        q = names[qi]
        below = (owner >= 0) & (owner < qi) & fg
        if not below.any():
            continue
        lower_claims = np.zeros(fg.shape, bool)
        for li in range(qi):
            lower_claims |= (owner == li) & own_match[names[li]]
        rim = cover[q] & cv2.dilate(masks[q].astype(np.uint8), kb).astype(bool)
        grab = (below & (own_match[q] | rim) & ~lower_claims).astype(np.uint8)
        if not grab.any():
            continue
        n, lab = cv2.connectedComponents(grab)
        touch = cv2.dilate(masks[q].astype(np.uint8), k).astype(bool)
        keep = np.unique(lab[touch & (lab > 0)])
        add = np.isin(lab, keep[keep > 0])
        if add.any():
            masks[q] |= add
            owner[add] = qi
            moved[q] = int(add.sum())
    # 反方向：上層部件的多邊形畫太大，包進了後面部件看得見的像素（頭的多邊形包住臉旁的後髮）。上層部件的圖層連蓋都沒蓋到、
    # 後面某個部件的圖層與原圖相符：還給那個部件，並從它上面所有部件的範圍移除。沒有任何圖層代表的部件沒有依據，不動
    for qi in range(len(names) - 1, 0, -1):
        q = names[qi]
        if not tags_of[q]:
            continue
        stray = (owner == qi) & fg & ~own_match[q] & ~cover[q]
        for li in range(qi - 1, -1, -1):
            p = names[li]
            give = (stray & own_match[p]).astype(np.uint8)
            if not tags_of[p] or not give.any():
                continue
            n, lab = cv2.connectedComponents(give)
            touch = cv2.dilate(masks[p].astype(np.uint8), k).astype(bool)
            keep = np.unique(lab[touch & (lab > 0)])
            add = np.isin(lab, keep[keep > 0])
            if not add.any():
                continue
            masks[p] |= add
            for r in names[li + 1:]:
                masks[r] &= ~add
            owner[add] = li
            stray &= ~add
            moved[p] = moved.get(p, 0) + int(add.sum())
    return moved


def recompose_mae(rgba, layers):
    """圖層依深度由遠到近疊回去，與原圖在前景範圍的平均差（0~1，顏色與 alpha 取大者）。只用來比較同一張圖的兩次分解。"""
    a = rgba[..., 3:4].astype(np.float32) / 255
    rgb, alpha = np.zeros(rgba.shape[:2] + (3,), np.float32), np.zeros(rgba.shape[:2] + (1,), np.float32)
    for t in sorted(layers, key=lambda t: -float(np.median(layers[t][1][layers[t][0][..., 3] > 128]))):
        la = layers[t][0][..., 3:4].astype(np.float32) / 255
        rgb = layers[t][0][..., :3] * la + rgb * (1 - la)
        alpha = la + alpha * (1 - la)
    region = (a[..., 0] > 0.02) | (alpha[..., 0] > 0.02)
    diff = np.maximum(np.abs(rgb - rgba[..., :3].astype(np.float32) * a).mean(-1) / 255, np.abs(alpha - a)[..., 0])
    return round(float(diff[region].mean()), 4) if region.any() else 0.0


def composition(layers, fg):
    """依圖層內容判定構圖：看得到鞋＝全身；沒有鞋但有腿＝截切式（大腿以下被裁）；兩者都沒有＝半身。"""
    area = {t: float((layers[t][0][..., 3] > 128).sum()) / max(1, int(fg.sum())) for t in ("footwear", "legwear") if t in layers}
    kind = "full" if area.get("footwear", 0) >= 0.003 else "cropped" if area.get("legwear", 0) >= 0.01 else "bust"
    return kind, {t: round(v, 4) for t, v in area.items()}


def decompose(src, cache_root, hw=None, seed=SEED, resolution=None):
    """同一張圖、同一組參數同時只允許一個程序分解（共用同一個快取資料夾，也會搶同一張 GPU）。"""
    data = _cleared_png(src)[1]
    key = hashlib.sha256(data + f"|{seed}|{resolution}".encode()).hexdigest()[:16]
    with exclusive(Path(cache_root) / f"{key}.lock", "See-through 分解"):
        return _decompose(src, cache_root, hw, seed, resolution)


def _decompose(src, cache_root, hw, seed, resolution):
    """分解一張圖。回傳 {dir: 圖層資料夾, cached, config, run}。同一內容、同一程式版本與配置直接用快取。
    seed、resolution：重試時換策略用（resolution 只換第一個配置的解析度，記憶體不足仍照階梯往下）。"""
    h = home()
    if not (h / "repo" / "inference" / "scripts").is_dir():
        raise C2SError(f"See-through 未安裝（找不到 {h / 'repo'}）。請執行 Skill 資料夾內的 install.ps1 -SeeThrough")
    arr, data = _cleared_png(src)
    commit = repo_commit(h)
    # 上一次成功的分解：查 GPU（nvidia-smi 子程序，實測約 4 秒）之前先找它，命中快取就不查。
    # shortcut: 換了 GPU 仍沿用舊配置的結果；要依新硬體重跑時刪掉 <快取>/*.last.json
    last = Path(cache_root) / f"{hashlib.sha256(data + f'|{commit}|{seed}|{resolution}'.encode()).hexdigest()[:20]}.last.json"
    try:
        keydir = Path(cache_root) / Path(load_json(last)["key"]).name
        done = _complete(keydir)
        if done:
            return {"dir": keydir / "src", "cached": True, "config": done["config"], "run": done}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    hw = hw or hardware()
    ladder = pick_configs(hw)
    if ladder and resolution:
        ladder = [{**ladder[0], "resolution": resolution}] + ladder
    if not ladder:
        raise Blocked(f"沒有可用的 CUDA GPU 或 VRAM 不足（{hw.get('gpu')}，{hw.get('vram_mb')} MB）：See-through 無法執行")
    key = hashlib.sha256(data + f"|{commit}|{seed}|{[(c['name'], c['resolution']) for c in ladder]}".encode()).hexdigest()[:20]
    keydir = Path(cache_root) / key
    done = _complete(keydir)
    if done:
        save_json(last, {"key": key})
        return {"dir": keydir / "src", "cached": True, "config": done["config"], "run": done}
    weights = h / "hf_cache" / "hub"
    need = WORK_MB if weights.is_dir() and any(weights.glob("models--*seethrough*")) else DOWNLOAD_MB
    if hw.get("disk_free_mb", need) < need:
        raise Blocked(f"磁碟空間不足：需要約 {need} MB，目前只有 {hw['disk_free_mb']} MB。"
                      f"可設定 C2S_SEETHROUGH 把 See-through 放到其他磁碟")
    mem = free_memory_mb()
    if mem and (mem[0] < MIN_RAM_FREE_MB or mem[1] < MIN_COMMIT_FREE_MB):
        raise ResourceShort(f"可用記憶體不足：實體 {mem[0]} MB、commit {mem[1]} MB（需要 {MIN_RAM_FREE_MB}／{MIN_COMMIT_FREE_MB} MB），"
                            "不啟動 See-through 分解，避免被系統記憶體保護終止。請稍後重試，或先關閉其他程式")
    shutil.rmtree(keydir, ignore_errors=True)
    (keydir / "input").mkdir(parents=True)
    (keydir / "input" / "src.png").write_bytes(data)  # ASCII 檔名：官方腳本以檔名當輸出資料夾名稱
    env = {**os.environ, "HF_HOME": str(h / "hf_cache"), "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    attempts = []
    for i, cfg in enumerate(ladder):
        cmd = [str(python_exe(h)), str(h / "repo" / "inference" / "scripts" / cfg["script"]),
               "--srcp", str(keydir / "input" / "src.png"), "--save_dir", str(keydir),
               "--resolution", str(cfg["resolution"]), "--seed", str(seed), *cfg["args"]]
        log = keydir / f"attempt_{i + 1}.log"
        t0 = time.time()
        with log.open("w", encoding="utf-8") as f:
            code = subprocess.run(cmd, cwd=h / "repo", env=env, stdout=f, stderr=subprocess.STDOUT).returncode
        text = log.read_text(encoding="utf-8", errors="replace")
        result = "ok" if code == 0 else "out_of_memory" if any(m in text.lower() for m in OOM_MARKERS) else "error"
        attempts.append({"config": cfg["name"], "resolution": cfg["resolution"], "result": result, "exit": code,
                         "seconds": round(time.time() - t0, 1), "log": log.name})
        if result == "ok":
            break
        shutil.rmtree(keydir / "src", ignore_errors=True)
        if result == "error":  # 只有記憶體不足才降階重試；其他錯誤換配置也不會好
            break
    rec = {"status": attempts[-1]["result"], "commit": commit, "seed": seed, "hardware": hw, "attempts": attempts,
           "config": {"name": attempts[-1]["config"], "resolution": attempts[-1]["resolution"]},
           "input_size": [int(arr.shape[1]), int(arr.shape[0])]}
    if rec["status"] == "ok":
        out = keydir / "src"
        stats = out / "stats.json"
        rec["stats"] = load_json(stats) if stats.exists() else {}
        rec["files"] = sorted(p.name for p in out.glob("*.png"))
    save_json(keydir / "run.json", rec)
    if rec["status"] != "ok":
        tail = (keydir / attempts[-1]["log"]).read_text(encoding="utf-8", errors="replace")[-800:]
        raise C2SError(f"See-through 執行失敗（{[(a['config'], a['resolution'], a['result']) for a in attempts]}）：{tail}")
    save_json(last, {"key": key})
    return {"dir": keydir / "src", "cached": False, "config": rec["config"], "run": rec}
