"""露出範圍補圖：被遮住的區域只保留「交付動畫實際會露出的那一圈」，其餘留透明。

prepare 先把整個被遮區補成草稿；animate 之後由 expose 逐格重建畫面，找出每個部件從前方圖層後面露出的像素
（反算回部件圖層座標，所有影格取聯集，外加接縫餘量），圖層只留看得見的像素與這一圈。
補圖只對用來計算的動畫有效：動畫或圖層順序改了，validate 會判定驗收失效（見 scope_fingerprint）。
"""
import hashlib
import io
import json
import os
import zipfile
import zlib
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from . import C2SError, cleanliness, gen_repair, inpaint, inside, load_json, mesh, reference, save_image, save_json, write_if_changed
from .animation_builder import duration
from .fusion import SEAM_BAND, fuse, judge
from .preview import framing, image_to_canvas, slot_frames, world_matrices
from .providers import REPAIR_PROVIDERS
from .spine_exporter import build_skeleton

FPS = 30  # 取樣密度（另加全部關鍵影格）
MARGIN_FRAC = 0.01  # 接縫餘量：角色高度的比例（至少 MARGIN_MIN px），圖層動起來時仍有重疊
MARGIN_MIN = 4
UNCOVERED_MAX = 0.005  # 動畫露出、圖層卻沒有內容的像素上限（佔圖層不透明像素的比例）；取樣解析度的邊緣誤差在這以下
MAX_SIDE = 1024  # 計算畫面的最長邊。預覽的 480 在 2000 px 的角色上會漏掉小於約 7 px 的縫（v1.4.0 程式審查）


ALGO = "rings-1 fill-1"  # 露出圈與補圖的演算法版本：改了輸出的程式要改這個字串，快取才不會沿用舊結果
# 程式本身的指紋（與 pipeline.CODE_ID 同法）：開發中忘了改 ALGO 時，快取也不會沿用舊程式算的結果
# 編譯版的核心是 .pyd：一起算，快取鍵才會隨程式改變（只有 .py 時與原本相同）
CODE_ID = hashlib.sha256(b"".join(f.read_bytes() for f in sorted(
    f for pat in ("*.py", "*.pyd") for f in Path(__file__).parent.rglob(pat)))).hexdigest()[:16]
CACHE_KEEP = 400  # expose/cache/ 只留最近用過的這麼多個檔


def _times(data):
    keys = {k.get("time", 0) for tls in data["bones"].values() for ks in tls.values() for k in ks}
    return sorted({round(i / FPS, 4) for i in range(round(duration(data) * FPS) + 1)} | keys)


def _grow(mask, radius):
    if radius <= 0 or not mask.any():
        return mask
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1))
    return cv2.dilate(mask.astype(np.uint8), k).astype(bool)


def allowed_transparency(wd, meta, entry, alpha):
    """Allowed Transparency Mask（圖層座標）：補圖範圍內、動畫露出時透明也是正確外形的像素，不算破洞（uncovered）。
    三種遮罩：Protected＝這個部件在初始姿勢看得見的原圖像素（quality._setup_defects 比對）；Required Fill＝補圖範圍內
    動畫實際露出的像素（rings 的 raw），透明就是破洞；Allowed Transparency＝只有以下兩種證據成立的透明像素：
    (1) 原圖這裡就是背景（alpha ≤ ALPHA_MIN）；(2) 這個部件有 See-through 候選，而且每一個候選在這裡都是透明（髮絲間隙、鏤空）。
    圖層是人工替換的、透明處接到外面都不算證據：缺的補圖通常也接到圖層外緣。沒有證據時一律不允許。alpha：圖層的 alpha 通道。"""
    from .analyzer import ALPHA_MIN
    wd = Path(wd)
    h, w = alpha.shape
    y, x = entry["y"], entry["x"]

    def crop(canvas_mask, fill):  # 畫面座標 → 圖層座標，超出畫面的部分以 fill 補
        out = np.full((h, w), fill, bool)
        part = canvas_mask[max(0, y):y + h, max(0, x):x + w]
        out[max(0, -y):max(0, -y) + part.shape[0], max(0, -x):max(0, -x) + part.shape[1]] = part
        return out
    clear = alpha == 0
    allowed = crop(np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))[..., 3] <= ALPHA_MIN, True)  # (1)
    log = ((meta.get("seethrough") or {}).get("parts") or {}).get(entry["name"]) or {}
    cands = [p for p in dict.fromkeys(wd / "seethrough_candidates" / f"{entry['name']}_{a['strategy']}_seed{a['seed']}.png"
                                      for a in log.get("attempts", [])) if p.exists()]
    if cands:  # (2)
        allowed |= np.logical_and.reduce([crop(np.array(Image.open(p).convert("RGBA"))[..., 3] <= ALPHA_MIN, False) for p in cands])
    return allowed & clear


def _digest(*parts):
    h = hashlib.sha256(CODE_ID.encode())
    for p in parts:
        if isinstance(p, np.ndarray):
            h.update(f"{p.dtype}{p.shape}".encode())
            p = np.ascontiguousarray(p).tobytes()
        h.update(p if isinstance(p, bytes) else json.dumps(p, sort_keys=True, default=str).encode())
        h.update(b"|")
    return h.hexdigest()


def _cache_get(cache, key, suffix, read):
    """read(np.load 的結果) 的回傳值；沒有快取或檔案讀不出來（損毀）時 None，損毀的檔案刪掉、重算後重寫。"""
    p = cache / f"{key}{suffix}" if cache else None
    if p is None or not p.is_file():
        return None
    try:
        with np.load(io.BytesIO(p.read_bytes())) as z:  # 讀進記憶體：損毀時 np.load 不留開著的檔案，才刪得掉
            out = read(z)
    except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile, zlib.error):
        p.unlink(missing_ok=True)
        return None
    os.utime(p)  # 最近用過：清理時保留
    return out


def _cache_put(cache, key, suffix, write):
    if not cache:
        return
    cache.mkdir(parents=True, exist_ok=True)
    tmp = cache / f".{key}{suffix}.tmp"
    write(tmp)
    os.replace(tmp, cache / f"{key}{suffix}")
    files = sorted((p for p in cache.iterdir() if p.is_file()), key=lambda p: p.stat().st_mtime)
    for old in files[:-CACHE_KEEP]:
        old.unlink(missing_ok=True)


def _savez(path, arrays):
    with open(path, "wb") as f:  # 檔案物件：np.savez 拿到路徑字串會自己補 .npz
        np.savez(f, **arrays)


def _seen(skel, anim, alpha, parts, canvas, origin, scale, roi=None):
    """一段動畫裡每個部件曾經露出（透光 > 127）的像素（圖層座標）。各段動畫取聯集＝全部影格取最大值後再比 127。
    透光圖只更新部件畫到畫面上的範圍：範圍外變形後的 alpha 恰好是 0，乘 1 不變，結果與整張畫面計算逐位元相同。
    roi：{部件: 圖層座標遮罩}。mesh 部件只取樣這些像素（呼叫者只用到被擋住的範圍；逐三角形取樣比整張仿射慢）。"""
    w, h = canvas
    seen = {n: np.zeros(alpha[n].shape, np.uint8) for n in parts}
    skin = skel["skins"][0]["attachments"]
    meshes = {s["name"]: s for s in skel["slots"] if skin[s["name"]][s["attachment"]].get("type") == "mesh"}
    static = {}  # mesh 圖層像素屬於哪個三角形：只跟網格有關，每段動畫算一次
    names = [b["name"] for b in skel["bones"]]
    for t in _times(skel["animations"][anim]):
        through = np.full((h, w), 255, np.uint8)  # 這一格的每個畫面像素：前方圖層還讓多少光透過來
        world = world_matrices(skel, anim, t) if meshes else None
        left = set(seen)
        for slot, name, frame in reversed(list(slot_frames(skel, origin, anim, t, scale))):
            if not left:  # 需要的部件都算過了：後面的圖層不會再影響結果
                break
            left.discard(name)
            ih, iw = alpha[name].shape
            if slot in meshes:  # 網格變形：逐三角形仿射（tasks 5.6，露出範圍依變形後的覆蓋）
                att = skin[slot][name]
                if slot not in static:
                    static[slot] = (*mesh.layer_index(att, iw, ih, (roi or {}).get(name)), mesh.weighted(att))
                src, tris, pix, box, parsed = static[slot]
                dst = mesh.canvas_points(att, meshes[slot]["bone"], world, names, origin, scale, parsed)
                if name in seen:
                    np.maximum(seen[name], mesh.to_layer(through, src, dst, tris, pix, box, (ih, iw)), out=seen[name])
                xs, ys = dst[:, 0], dst[:, 1]
            else:
                m = image_to_canvas(frame, iw, ih)
                if name in seen:
                    np.maximum(seen[name], cv2.warpAffine(through, m, (iw, ih), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP),
                               out=seen[name])
                # 圖層像素 -1～iw（雙線性內插會碰到的範圍）映到畫面上的外框，再放寬 2 px（定點座標的捨入）
                xs, ys = m @ np.array([[-1, iw, -1, iw], [-1, -1, ih, ih], [1, 1, 1, 1]], np.float64)
            x0, y0 = max(0, int(np.floor(xs.min())) - 2), max(0, int(np.floor(ys.min())) - 2)
            x1, y1 = min(w, int(np.ceil(xs.max())) + 3), min(h, int(np.ceil(ys.max())) + 3)
            if x1 <= x0 or y1 <= y0:
                continue
            if slot in meshes:
                a = mesh.to_canvas(alpha[name], src, dst, tris, (x0, y0, x1, y1))
            else:
                # 輸出只取到 (x1, y1)：左上原點不變，每個畫面像素的取樣位置與整張畫面變形相同
                a = cv2.warpAffine(alpha[name], m, (x1, y1), flags=cv2.INTER_LINEAR)[y0:, x0:]
            through[y0:y1, x0:x1] = (through[y0:y1, x0:x1] * (1 - a)).astype(np.uint8)
    return {n: s > 127 for n, s in seen.items()}


def rings(skel, layers, hidden, canvas, origin, scale, margin, cache=None):
    """layers：{部件: RGBA 圖層}；hidden：{部件: 圖層座標中補上的像素}。
    回傳 ({部件: 露出圈（含餘量，不超出 hidden）}, {部件: 實際露出的像素})。
    每一格由前往後累積遮擋。前面圖層被裁掉的像素本來就從沒被看見過，裁不裁都不影響後面圖層的露出，所以用草稿算一次即可。
    外層跑影格、內層跑部件：只留一張畫面大小的透光圖與每個部件一張累積圖，記憶體不隨影格數成長，解析度才拉得高（D3）。
    cache：資料夾。每段動畫的結果以「骨架＋該段動畫＋圖層＋被遮區＋畫面＋演算法版本」為鍵存檔，只改一段動畫時其他段沿用。"""
    alpha = {n: img[..., 3].astype(np.float32) / 255 for n, img in layers.items()}
    parts = [n for n, hid in hidden.items() if hid is not None and hid.any()]
    base = _digest(ALGO, "rings", [skel["bones"], skel["slots"], skel["skins"]], list(canvas), list(origin), float(scale), parts,
                   *[x for n in alpha for x in (n, layers[n][..., 3])], *[x for n in parts for x in (n, hidden[n])])
    seen = {n: np.zeros(hidden[n].shape, bool) for n in parts}
    for anim in skel["animations"]:
        key = _digest(base, anim, skel["animations"][anim])
        got = _cache_get(cache, key, ".npz",
                         lambda z: {n: np.unpackbits(z[n], count=hidden[n].size).reshape(hidden[n].shape).astype(bool) for n in parts})
        if got is None:
            got = _seen(skel, anim, alpha, parts, canvas, origin, scale, hidden)
            _cache_put(cache, key, ".npz", lambda p: _savez(p, {n: np.packbits(got[n]) for n in parts}))
        for n in parts:
            seen[n] |= got[n]
    raw = {n: s & hidden[n] for n, s in seen.items()}
    return {n: _grow(r, margin) & hidden[n] for n, r in raw.items()}, raw


def mesh_gaps(workdir):
    """Mesh 變形後才露出、圖層卻沒有內容的範圍（唯讀，不改圖層；tasks 5.6）。同一份圖層以 region 輸出時就有的破洞不算（那是 expose 的事）。
    回傳 {部件: {"px": 像素數, "bbox": [x, y, w, h]（原圖座標）}}；沒有 mesh 或沒有被擋住範圍的紀錄（masks/*.repair.png）時為 {}。"""
    wd = Path(workdir)
    meta = load_json(wd / "metadata.json")
    rig = load_json(wd / "rig.json")
    if not any("mesh" in a for a in rig["attachments"].values()) or not (wd / "source_rgba.png").exists():
        return {}
    skel = build_skeleton(wd, animations=pose_animations(wd))
    rigid = mesh.region_skeleton(skel, rig)
    entries = {e["name"]: e for e in meta["parts"] if "file" in e}
    layers = {n: np.array(Image.open(wd / e["file"]).convert("RGBA")) for n, e in entries.items()}
    wanted = {}
    for n, e in entries.items():
        region = wd / "masks" / f"{n}.repair.png"
        if region.exists() and e.get("role") != "ground":
            full = np.zeros(layers[n].shape[:2], bool)
            crop = (np.array(Image.open(region)) > 0)[e["y"]:e["y"] + full.shape[0], e["x"]:e["x"] + full.shape[1]]
            full[:crop.shape[0], :crop.shape[1]] = crop
            wanted[n] = full
    if not wanted:
        return {}
    # shortcut: 設定時的提示用一半解析度（約 4 倍快）；正式的露出範圍與破洞檢查在 expose 以 MAX_SIDE 重算
    canvas, origin, scale = framing(meta, MAX_SIDE // 2)
    holes = []
    for sk in (skel, rigid):  # region 那次的結果不隨 Mesh 設定改變：走快取
        _, raw = rings(sk, layers, wanted, canvas, origin, scale, 0, wd / "expose" / "cache")
        holes.append({n: r & (layers[n][..., 3] == 0) & ~allowed_transparency(wd, meta, entries[n], layers[n][..., 3])
                      for n, r in raw.items()})
    out = {}
    for n, h in holes[0].items():
        new = h & ~holes[1][n]
        if new.sum() > UNCOVERED_MAX * max(1, (layers[n][..., 3] > 0).sum()):  # 以下是取樣解析度的邊緣誤差
            ys, xs = np.nonzero(new)
            e = entries[n]
            out[n] = {"px": int(new.sum()), "bbox": [int(e["x"] + xs.min()), int(e["y"] + ys.min()),
                                                    int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)]}
    return out


def pose_animations(wd, anims=None):
    """{動畫: 去掉速度後的動畫內容}。速度只把時間軸除以倍率，姿勢路徑不變，所以露出範圍以這份計算，改速度不必重算（設計 D6）。
    animations.json（或傳入的 anims）不是由目前的 rig.json、tuning.json、parts.json 產生的（例如手動改過）時，照它的內容算。"""
    from .animation_builder import _animation
    wd = Path(wd)
    anims = load_json(wd / "animations.json") if anims is None else anims
    over = load_json(wd / "parts.json").get("motion_overrides", {}) if (wd / "parts.json").exists() else {}
    if not any("speed" in (over.get(n) or {}) for n in anims):
        return anims
    rig = load_json(wd / "rig.json")
    tuning = load_json(wd / "tuning.json") if (wd / "tuning.json").exists() else {}
    same = lambda a, b: json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    out = {}
    for name, data in anims.items():
        o = over.get(name) or {}
        if "speed" in o:
            try:
                if same(_animation(rig, name, tuning, over), data):
                    data = json.loads(json.dumps(_animation(rig, name, tuning, {name: {k: v for k, v in o.items() if k != "speed"}})))
            except Exception:  # noqa: BLE001 — 重建不出來就照檔案內容算（與改速度前的做法相同）
                pass
        out[name] = data
    return out


def scope_fingerprint(wd):
    """{動畫: 指紋}。指紋涵蓋動畫的姿勢路徑（不含速度）、圖層順序與骨架（骨頭位置、樞軸、附件）：任一個改了，露出範圍就要重算。
    速度是 1 時與 v1.5.0 的指紋相同。"""
    wd = Path(wd)
    rig = load_json(wd / "rig.json")
    # 網格不算：它在露出圈之後才重建，露出圈照 region 算（沒有 mesh 欄位時指紋不變）
    skeleton = [rig["bones"], rig["slots"], {n: {k: v for k, v in a.items() if k != "mesh"} for n, a in rig["attachments"].items()}]
    return {name: hashlib.sha256(json.dumps([data, skeleton], sort_keys=True).encode()).hexdigest()[:16]
            for name, data in pose_animations(wd).items()}


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class Unavailable(Exception):
    """來源沒有安裝、沒有素材或沒有許可：跳過並記錄原因（不是補不好）。"""


def _from_seethrough(c):
    """prepare 時 See-through 給過的每個候選（含以整個被遮區判定未通過的），這次只看露出圈。"""
    st = c["meta"].get("seethrough") or {}
    if st.get("status") != "ok":
        raise Unavailable("這張圖沒有 See-through 圖層（未安裝或沒有分解結果）")
    log = (st.get("parts") or {}).get(c["name"]) or {}
    paths = dict.fromkeys(c["wd"] / "seethrough_candidates" / f"{c['name']}_{a['strategy']}_seed{a['seed']}.png"
                          for a in log.get("attempts", []))
    paths = [p for p in paths if p.exists()]
    if not paths:
        raise Unavailable(log.get("result") or "See-through 沒有這個部件的候選")
    for p in paths:
        yield p.stem, np.array(Image.open(p).convert("RGBA")), {}


PAIRS = {"_l": "_r", "_r": "_l"}


def _from_mirror(c):
    """另一邊看得見的原圖像素左右翻轉，以同角色參考圖的相似變換對位（reference.candidate：對位誤差、輪廓、材質）。"""
    name = c["name"]
    if name[-2:] not in PAIRS:
        raise Unavailable("不是左右成對（_l／_r）的部件")
    partner = name[:-2] + PAIRS[name[-2:]]
    path = c["wd"] / "masks" / f"{partner}.visible.png"
    if not path.exists():
        raise Unavailable(f"沒有成對的部件 {partner}")
    src = c["source"]
    cand, m = reference.candidate(src, c["visible"], np.ascontiguousarray(src[:, ::-1]),
                                  np.ascontiguousarray(np.array(Image.open(path))[:, ::-1]))
    yield f"{partner} 鏡射", cand, m


def _from_inpaint(c):
    if inpaint.missing():
        raise Unavailable(f"本機補圖模型未安裝（{inpaint.home()}）：執行 install.ps1 -Inpaint")
    box, layer = c["box"], c["layer"]
    k = 2 * SEAM_BAND + 1
    band = c["visible"][box] & cv2.dilate(c["ring"][box].astype(np.uint8), np.ones((k, k), np.uint8)).astype(bool)
    # 模型只看部件自己看得見的像素：其餘先以邊緣延伸鋪滿（草稿的透明背景混著黑色）。洞只開露出圈＋圈旁的可見帶：
    # 整個被遮區都開洞時，遠離已知像素的地方實測會被補成不相干的紋理（inpaint_trial.md）；可見帶由模型重畫，接縫色差才量得到它接不接得上原圖
    known = c["visible"][box] & (layer[..., 3] > 200)
    rgb = REPAIR_PROVIDERS["inpaint"](REPAIR_PROVIDERS["opencv"](layer[..., :3], ~known), c["ring"][box] | band)
    cand = np.zeros_like(c["source"])
    cand[box][..., :3] = rgb
    cand[..., 3] = (c["visible"] | c["hidden"]) * 255
    yield "MI-GAN", cand, {}


def _from_generated(c):
    """雲端生圖要由 Agent 呼叫（c2s 不能自己呼叫）：可用時回報部件與輸入圖，流程照常完成，匯入後 c2s run --resume。"""
    prov = gen_repair.load_provenance(gen_repair.overrides_dir(c["wd"], load_json(c["wd"] / "parts.json")))
    rec = prov["parts"].get(c["name"]) or {}
    marked = c["wd"] / "gen_inputs" / f"{c['name']}.png"
    if not prov.get("cloud_consent", {}).get("granted"):
        raise Unavailable("沒有使用者對雲端生圖的許可（Agent 問過使用者、同意後執行 c2s consent）")
    if rec.get("unavailable"):
        raise Unavailable("生成工具無法使用：" + rec["unavailable"][-1]["reason"])
    if rec and gen_repair.remaining(rec, cloud=True) <= 0:
        raise Unavailable(f"雲端生圖已用完 {gen_repair.MAX_ATTEMPTS} 次")
    if not marked.exists():
        raise Unavailable("沒有生圖輸入圖（gen_inputs/）")
    yield "agent", None, {"input": marked.relative_to(c["wd"]).as_posix()}


# 露出圈的補圖來源（design D4）：邊緣延伸判為不可靠時依序嘗試，第一個通過的採用、後面的不啟動；都沒通過時由品質檢查列人工。
# 每個候選都用 fusion 的凍結門檻只判露出圈，沒有來源專屬的門檻
RING_SOURCES = (("seethrough", _from_seethrough), ("mirror", _from_mirror), ("inpaint", _from_inpaint),
                ("generated", _from_generated))
SOURCE_LABELS = {"edge": "邊緣延伸", "seethrough": "See-through 圖層（只取圈內）", "mirror": "成對部件鏡射",
                 "inpaint": "本機補圖模型（MI-GAN）", "generated": "雲端生圖（Agent）", "manual": "人工補畫"}


def fill_ring(c):
    """c：{wd, meta, name, source, box, layer, visible, hidden, ring, exposed}（visible 以下為整張畫布的 bool；layer 是 box 範圍的草稿）。
    回傳 (通過的融合結果（整張畫布 RGBA）或 None, 每個來源的紀錄)。"""
    trail = []
    for source, produce in RING_SOURCES:
        try:
            for label, cand, info in produce(c):
                if "input" in info:  # 要 Agent 接手：後面只剩人工
                    trail.append({"source": source, "result": "needs_agent", **info})
                    return None, trail
                if cand is None:
                    trail.append({"source": source, "candidate": label, "result": "fail", "reason": info.get("reason"), "align": info})
                    continue
                layer, m = fuse(c["source"], c["visible"] | c["ring"], c["ring"], cand)
                reasons = judge(m, precomposite_check=False)
                bare = int((c["exposed"] & (layer[..., 3] == 0)).sum())
                if bare > UNCOVERED_MAX * c["opaque_px"]:  # 與 validate 的 exposure_scope 同一個門檻：露出卻沒有內容
                    reasons.append(f"動畫會露出的像素有 {bare} 沒有內容")
                trail.append({"source": source, "candidate": label, "result": "fail" if reasons else "pass", "reasons": reasons,
                              "metrics": m, **({"align": info} if info else {})})
                if not reasons:
                    return layer, trail
        except Unavailable as e:
            trail.append({"source": source, "result": "unavailable", "reason": str(e)})
        except C2SError as e:  # 來源執行失敗（模型壞了）不停住流程
            trail.append({"source": source, "result": "fail", "reason": str(e)[:300]})
    trail.append({"source": "manual", "result": "pending", "reason": "以上來源都沒有通過：動畫中露出超過門檻時列人工補畫"})
    return None, trail


def _fill_key(c):
    """fill_ring 的全部輸入：露出圈與圖層、各來源會讀的檔案（See-through 候選、成對部件、本機模型、雲端生圖紀錄）。"""
    wd, name = c["wd"], c["name"]
    st = c["meta"].get("seethrough") or {}
    partner = wd / "masks" / f"{name[:-2] + PAIRS[name[-2:]]}.visible.png" if name[-2:] in PAIRS else None
    home = inpaint.home()
    model = home / inpaint.MODEL
    try:
        prov = gen_repair.load_provenance(gen_repair.overrides_dir(wd, load_json(wd / "parts.json")))
        gen = [prov.get("cloud_consent"), prov["parts"].get(name)]
    except Exception as e:  # noqa: BLE001 — 讀不到時 fill_ring 自己會照原樣處理；這裡只是鍵的一部分
        gen = repr(e)
    files = [x for p in sorted((wd / "seethrough_candidates").glob(f"{name}_*.png")) for x in (p.name, p.read_bytes())]
    return _digest(ALGO, "fill", name, str(c["box"]), c["opaque_px"], c["source"], c["layer"], c["visible"], c["hidden"], c["ring"],
                   c["exposed"], [st.get("status"), (st.get("parts") or {}).get(name)], *files,
                   partner.read_bytes() if partner and partner.exists() else None,
                   [str(home), inpaint.missing(home), (home / "run.py").read_bytes().hex() if (home / "run.py").exists() else None,
                    [model.stat().st_size, model.stat().st_mtime_ns] if model.exists() else None],
                   gen, (wd / "gen_inputs" / f"{name}.png").exists(),
                   sorted(f"{k}={f.__module__}.{f.__qualname__}" for k, f in REPAIR_PROVIDERS.items()))


def _fill(c, cache):
    """fill_ring，回傳 (box 範圍內的融合結果或 None, 紀錄)。輸入相同時沿用上次的結果（不再跑補圖模型）；
    來源執行出錯（例如模型逾時）的結果不存，下次重試。"""
    key = _fill_key(c) if cache else None
    hit = _cache_get(cache, key, ".fill.npz", lambda z: ((z["got"] if "got" in z else None), json.loads(str(z["trail"]))))
    if hit:
        return hit
    fused, trail = fill_ring(c)
    got = None if fused is None else fused[c["box"]]
    if not any(t["result"] == "fail" and "candidate" not in t for t in trail):
        _cache_put(cache, key, ".fill.npz",
                   lambda p: _savez(p, {"trail": np.array(json.dumps(trail, ensure_ascii=False)), **({} if got is None else {"got": got})}))
    return got, trail


def describe_sources(record):
    """露出圈試過的來源，一行一個（repair_tasks.md、人工素材包 README）。"""
    out = []
    for s in record.get("sources", []):
        why = s.get("reason") or "；".join(s.get("reasons") or [])
        word = {"pass": "通過", "fail": "未通過", "unavailable": "不可用", "needs_agent": "等 Agent 生圖", "pending": "待補畫"}[s["result"]]
        m = s.get("metrics") or {}
        nums = "、".join(f"{k} {m[k]}" for k in ("holdout_error", "contour_exposed", "occluder_copy", "seam_delta", "coverage") if k in m)
        out.append(f"{SOURCE_LABELS[s['source']]}：{word}" + (f"（{s['candidate']}）" if s.get("candidate") else "")
                   + (f"，{nums}" if nums else "") + (f"，{why}" if why else "") + (f"，輸入圖 `{s['input']}`" if s.get("input") else ""))
    return out


def _draft(wd, state, name, kind, path):
    """prepare 產生的草稿（整個被遮區都補上）。expose 會改寫 layers/ 與 repair_masks/，所以第一次處理時留一份；
    之後檔案仍是自己上次寫的（雜湊相同）就讀草稿，否則是 prepare 重寫過的新草稿。"""
    keep = wd / "expose" / "draft" / f"{name}.{kind}.png"
    if state.get(f"{name}.{kind}") != _sha(path) or not keep.exists():
        write_if_changed(keep, Path(path).read_bytes())
    return np.array(Image.open(keep))


def drafts(wd):
    """{部件: 裁切前的草稿圖層路徑}，只列 layers/ 目前確實是 expose 裁過的那些。"""
    wd = Path(wd)
    state_path = wd / "expose" / "state.json"
    state = load_json(state_path) if state_path.exists() else {}
    out = {}
    for key, sha in state.items():
        name, kind = key.rsplit(".", 1)
        layer, keep = wd / "layers" / f"{name}.png", wd / "expose" / "draft" / f"{name}.layer.png"
        if kind == "layer" and layer.exists() and keep.exists() and _sha(layer) == sha:
            out[name] = keep
    return out


def expose(workdir, only=None, cache=True):
    """算出露出圈並改寫圖層。可重複執行：每次都從 prepare 的草稿重算。
    自動補的草稿與已採用的補圖候選（See-through、生成、參考圖）都只留露出圈；人工修補圖（replaced）原樣保留。
    only：只改寫這些部件（局部補圖，設計 D4）。其他部件照算（遮擋互相影響）但不寫入，全部重算會讓它的圖層或露出圈改變時列在 affected。
    cache：每段動畫的露出圈與每個部件的補圖結果以輸入內容為鍵存在 expose/cache/，輸入相同時沿用（結果與不用快取逐位元相同）；
    False＝全部重算，不讀也不寫快取。"""
    from .analyzer import ALPHA_MIN
    from .fusion import MARKER
    from .gen_repair import STATUS
    from .image_processor import CONTOUR_HIDDEN_MAX, HOLDOUT_MAX, _repair_risk, _same_png, write_reports
    wd = Path(workdir)
    meta = load_json(wd / "metadata.json")
    skel = build_skeleton(wd, animations=pose_animations(wd))
    if any(a.get("type") == "mesh" for slot in skel["skins"][0]["attachments"].values() for a in slot.values()):
        # 網格在露出圈之後才依最後的圖層重建（mesh.rebuild）：露出圈照 region 算，完整重跑與增量更新的結果才相同
        skel = mesh.region_skeleton(skel, load_json(wd / "rig.json"))
    cache = wd / "expose" / "cache" if cache else None
    canvas, origin, scale = framing(meta, MAX_SIDE)
    state_path = wd / "expose" / "state.json"
    state = load_json(state_path) if state_path.exists() else {}
    entries = {e["name"]: e for e in meta["parts"] if "file" in e}
    source = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))
    source_alpha = source[..., 3]
    box = lambda e, arr: np.s_[e["y"]:e["y"] + arr.shape[0], e["x"]:e["x"] + arr.shape[1]]
    layers, hidden, drafted, wanted = {}, {}, set(), {}
    for name, e in entries.items():
        mask_path, visible_path = wd / "repair_masks" / f"{name}.png", wd / "masks" / f"{name}.visible.png"
        if e["status"] in STATUS.values() and visible_path.exists():  # 採用的補圖候選：被遮區＝圖層裡不是原圖看得見的像素
            layers[name] = _draft(wd, state, name, "layer", wd / e["file"]).copy()
            hidden[name] = (layers[name][..., 3] > 0) & ~(np.array(Image.open(visible_path))[box(e, layers[name])] > 0)
        elif e["status"] != "replaced" and mask_path.exists():  # 自動補的草稿
            layers[name] = _draft(wd, state, name, "layer", wd / e["file"]).copy()
            hidden[name] = _draft(wd, state, name, "mask", mask_path) > 0
            drafted.add(name)
        else:
            layers[name] = np.array(Image.open(wd / e["file"]).convert("RGBA"))
            if only is None or name in only:
                e.pop("exposed", None)
        region = wd / "masks" / f"{name}.repair.png"
        if name not in drafted and region.exists() and e.get("role") != "ground":
            # 人工修補圖與補圖候選的內容不會再變多：另外記下「這個部件被擋住的整個範圍」，用來量動畫露出、圖層卻沒有內容的地方
            lay = layers[name]
            full = np.zeros(lay.shape[:2], bool)
            crop = (np.array(Image.open(region)) > 0)[box(e, lay)]
            full[:crop.shape[0], :crop.shape[1]] = crop
            wanted[name] = full
            hidden[name] = hidden.get(name, np.zeros(lay.shape[:2], bool)) | full
    margin = max(MARGIN_MIN, round(MARGIN_FRAC * meta["bbox"][3])) + int(np.ceil(1 / scale))
    ring, raw = rings(skel, layers, hidden, canvas, origin, scale, margin, cache)
    scope = scope_fingerprint(wd)
    (wd / "masks").mkdir(exist_ok=True)
    generation = []  # 本機來源都沒通過、可以交給 Agent 雲端生圖的部件
    affected = []
    for name, hid in hidden.items():
        e, layer = entries[name], layers[name]
        keep = only is not None and name not in only
        if keep:
            e = json.loads(json.dumps(e))  # 不寫的部件：紀錄也不動
        opaque = layer[..., 3] > 0
        if name not in ring:  # 沒有任何被擋住的範圍
            ring[name] = raw[name] = np.zeros(hid.shape, bool)
        if name in wanted:
            # 露出、但圖層沒有內容的像素：補圖是為別的動畫（或只為當時的露出圈）做的，現在的動畫會露出破洞
            uncovered = raw[name] & wanted[name] & ~opaque & ~allowed_transparency(wd, meta, e, layer[..., 3])
            gap = {"uncovered_px": int(uncovered.sum()), "uncovered_ratio": round(float(uncovered.sum() / max(1, opaque.sum())), 4)}
            if e["status"] == "replaced":
                e["exposed"] = {**gap, "animations": scope, "reliable": True}
                if keep and e["exposed"] != entries[name].get("exposed"):
                    affected.append(name)
                continue  # 人工修補圖不裁切
            hid = hid & opaque
            ring[name], raw[name] = ring[name] & opaque, raw[name] & opaque
        visible = opaque & ~hid
        # 圈和看得見的像素圍出來的小洞留著不裁：永遠被擋住，但單獨看圖層時不會是一個個破洞
        ring[name] |= cleanliness.pinholes(visible | ring[name])[0] & hid
        # 圈裡沒有連到主體的零星碎塊不留
        ring[name] &= ~cleanliness._small_parts(visible | ring[name], 8)[0]
        record = {"px": int(ring[name].sum()), "hidden_px": int(hid.sum()),
                  "ratio": round(float(ring[name].sum() / max(1, opaque.sum())), 4), "animations": scope}
        if not ring[name].any() or name not in drafted or e.get("repair_reliable", True):
            # 沒有露出；已通過判定的補圖候選；或整個被遮區都補得可靠，其中一圈不會更差
            record["reliable"] = True
        else:
            # 與 prepare 相同的兩個量測，但洞只算露出圈：圈越窄，邊緣延伸越補得回來。
            # 輪廓只算離看得見的像素超過 4px 的露出（與 prepare 排除淺接縫的做法一致）
            deep = raw[name] & ~_grow(visible, 4)
            holdout, contour = _repair_risk(layer[..., :3], visible & (layer[..., 3] > 200), ring[name], opaque, deep,
                                            REPAIR_PROVIDERS["opencv"], narrow=True)
            record.update(holdout_error=round(holdout, 4), contour_exposed=round(contour, 4),
                          reliable=holdout <= HOLDOUT_MAX and contour <= CONTOUR_HIDDEN_MAX)
            record["sources"] = [{"source": "edge", "result": "pass" if record["reliable"] else "fail",
                                  "metrics": {"holdout_error": record["holdout_error"], "contour_exposed": record["contour_exposed"]}}]
            if not record["reliable"]:
                on_canvas = lambda m: _place(m, box(e, layer), source_alpha.shape)
                got, trail = _fill({"wd": wd, "meta": meta, "name": name, "source": source, "box": box(e, layer), "layer": layer,
                                    "visible": on_canvas(visible), "hidden": on_canvas(hid), "ring": on_canvas(ring[name]),
                                    "exposed": on_canvas(raw[name] & ring[name]), "opaque_px": int(opaque.sum())}, cache)
                record["sources"] += trail
                if got is not None:
                    bare = raw[name] & ring[name] & (got[..., 3] == 0)
                    ring[name] &= got[..., 3] > 0  # 候選沒有內容的圈內像素（沒有露出的餘量）留透明
                    layer[ring[name]] = got[ring[name]]
                    record.update(reliable=True, source=trail[-1]["source"], px=int(ring[name].sum()),
                                  ratio=round(float(ring[name].sum() / max(1, opaque.sum())), 4), uncovered_px=int(bare.sum()),
                                  uncovered_ratio=round(float(bare.sum() / max(1, opaque.sum())), 4))
                elif trail[-1]["result"] == "needs_agent" and not keep:
                    generation.append({"part": name, "input": trail[-1]["input"]})
        if name in wanted:
            record.update(gap)
        if name in drafted and record["reliable"] and record["px"] and e["status"] == "needs_manual":
            # 雲端生圖用完次數被列人工，但動畫會露出的那一圈本機來源補過關了：雲端沒補好不該蓋掉本機已通過的結果
            e.update(status="auto_repaired", reason=f"雲端生圖未通過；露出圈由本機來源（{record.get('source', 'edge')}）補上並通過判定")
        e["exposed"] = record
        layer[hid & ~ring[name]] = 0
        full = np.zeros(source_alpha.shape, np.uint8)
        full[box(e, layer)] = ring[name] * 255
        if keep:
            was = wd / "masks" / f"{name}.exposed.png"
            same_ring = was.exists() and np.array_equal(np.array(Image.open(was)) > 0, full > 0)
            if not (same_ring and _same_png(wd / e["file"], layer)):
                affected.append(name)
            continue
        target = inside(wd, e["file"])  # metadata.json 帶來的路徑：寫入前確認仍在專案內（S-02）
        save_image(Image.fromarray(layer), target)
        state[f"{name}.layer"] = _sha(target)
        if name in drafted:  # 品質檢查以這張遮罩量「不可靠的補圖在動畫中露出多少」
            save_image(Image.fromarray(ring[name].astype(np.uint8) * 255), wd / "repair_masks" / f"{name}.png")
            state[f"{name}.mask"] = _sha(wd / "repair_masks" / f"{name}.png")
        save_image(Image.fromarray(full), wd / "masks" / f"{name}.exposed.png")
        marked = wd / "gen_inputs" / f"{name}.png"
        if marked.exists() and full.any():
            # 生成工具只需要補這一圈：重寫 prepare 產生的輸入圖（原本標的是整個被遮區）
            img = source.copy()
            img[full > 0] = (*MARKER, 255)
            save_image(Image.fromarray(img), marked)
            local = marked.with_name(f"{name}_local.json")
            if local.exists():
                # 局部圖只留這個部件自己看得見的像素：畫面上沒有遮擋物，生成工具就不會把臉、手、道具重畫回圈裡
                alone = np.zeros_like(source)
                seen = np.zeros(source_alpha.shape, bool)
                seen[box(e, layer)] = visible
                alone[seen] = source[seen]
                alone[full > 0] = (*MARKER, 255)
                x0, y0, x1, y1 = load_json(local)["box"]
                save_image(Image.fromarray(alone[y0:y1, x0:x1]), marked.with_name(f"{name}_local.png"))
        save_json(state_path, state)  # 寫完一個部件就存：中途失敗時，下次不會把裁過的圖層當成草稿
    # 破洞只算「原圖那裡有東西、而且不是從這個部件後面透出來的」：捲髮之間的背景、頭與花冠之間看得到的後髮都是原圖的樣子
    seen = {}
    for name in entries:
        p = wd / "masks" / f"{name}.visible.png"
        seen[name] = np.array(Image.open(p)) > 0 if p.exists() else np.zeros(source_alpha.shape, bool)
    for name, e in entries.items():
        if only is not None and name not in only:
            continue
        behind = np.any([seen[o] for o, other in entries.items() if other["z"] < e["z"]] or [np.zeros(source_alpha.shape, bool)], axis=0)
        real = (source_alpha > ALPHA_MIN) & ~behind
        e["noise"] = cleanliness.measure(layers[name], e.get("bleed", 0.0), real[box(e, layers[name])])
    if not affected:  # 有部件沒照目前的動畫重算時，維持舊的適用範圍：validate 才會指出要重算
        meta["exposure_scope"] = scope
    save_json(state_path, state)
    save_json(wd / "metadata.json", meta)
    write_reports(wd)
    out = {"margin_px": margin, "animations": sorted(scope),
           "parts": {n: {k: e["exposed"][k] for k in ("px", "ratio", "reliable", "uncovered_ratio", "source") if k in e["exposed"]}
                     for n, e in entries.items() if "exposed" in e}}
    if only is not None:
        out["affected"] = affected
    return {**out, "needs_generation": generation} if generation else out


def _place(crop_mask, where, shape):
    full = np.zeros(shape, bool)
    full[where] = crop_mask
    return full
