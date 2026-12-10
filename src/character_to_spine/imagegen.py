"""c2s imagegen：用 Codex 內建 image_gen 補單一部件被遮住的地方。

prepare：在使用者資料目錄的隔離資料夾放「只有這個部件、要補的地方塗洋紅」的 input.png 與 prompt.txt（只有這兩個檔），
         對位資料留在專案的 imagegen/。
run：    Claude Code 等沒有內建產圖的操作者用：在隔離資料夾以唯讀沙箱呼叫 codex exec，取回產出的圖。
         資料夾在 git 工作樹或 c2s 專案裡、或有多餘的檔：拒絕執行（雲端工具只看得到這兩個檔）。
apply：  本機對位融合（v1.5.1 hybrid_fill 的必要部分），原圖看得見的像素不改，再走 c2s prepare --replace 的替換與發布關卡。
"""
import os
import re
import shutil
import subprocess
import tempfile
import time
from datetime import date
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from . import C2SError, __version__, load_json, save_json
from .analyzer import ALPHA_MIN
from .gen_repair import MAX_ATTEMPTS, _need_consent, _open, _record, _save, local_box, remaining
from .hq import generative_roles
from .image_processor import REFERENCE_REOPEN, SEETHROUGH_REOPEN
from .quality import PURITY_KINDS

FILES = ("input.png", "prompt.txt")
UNSAFE = set('&|<>^%"' + chr(13) + chr(10))  # npm 安裝的 codex 是 .cmd，argv 會經過 cmd.exe 解析
PROMPT = """只能讀寫目前資料夾；不要讀取、列出或搜尋目前資料夾以外的任何路徑，包括任何專案資料夾、使用者家目錄、任何 skills 資料夾。不要執行任何 shell 指令。

任務：用 view_image 開啟 input.png，以它為編輯目標呼叫 image_gen 產生一張編輯後的圖。只呼叫一次 image_gen。完成後回覆「done」即可。

編輯這張圖片：畫面上只有角色的一個部件「{part}」（{role}），白色是背景。洋紅色（#FF00FF）的區域原本被別的部件擋住。
請把洋紅色區域整塊畫滿這個部件本身被擋住的內容：顏色、光影、線條與材質完全延續看得見的部分；洋紅色的外緣就是這個部件的外輪廓。
洋紅色以外的所有內容保持完全不變：構圖、畫布比例、部件的位置與大小、白色背景，不要重新構圖或放大。
洋紅色區域裡不可以出現別的部件或物件（例如臉、五官、皮膚、手、衣服、配件），只能是這個部件。
不要留下任何洋紅色。白色背景保持白色。
"""


def home():
    """隔離資料夾的根：使用者資料目錄，不在任何專案或 repo 裡（C2S_IMAGEGEN_HOME 可改向）。"""
    return Path(os.environ.get("C2S_IMAGEGEN_HOME") or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "character-to-spine" / "imagegen")


def _masks(wd, part):
    m = Path(wd) / "masks"
    if not (m / f"{part}.visible.png").exists() or not (m / f"{part}.repair.png").exists():
        raise C2SError(f"找不到 {part} 的遮罩（masks/{part}.visible.png、.repair.png）：先執行 c2s run 或 c2s prepare")
    vis = np.array(Image.open(m / f"{part}.visible.png")) > 0
    return vis, (np.array(Image.open(m / f"{part}.repair.png")) > 0) & ~vis


def used(prov, part):
    """已用掉的雲端產圖次數：換圖移到 replaced_history 的紀錄、流程自動重開本機來源之前的嘗試都算，只有使用者附理由重開才歸零。"""
    rec = prov["parts"].get(part, {"attempts": []})
    n = 0
    for r in (*prov.get("replaced_history", {}).get(part, []), rec):
        start = max((o["after_attempt"] for o in r.get("reopened", []) if o["reason"] not in (SEETHROUGH_REOPEN, REFERENCE_REOPEN)),
                    default=None)
        n = (0 if start is not None else n) + sum(a.get("strategy") == "imagegen" for a in r["attempts"][start or 0:])
    return max(n, MAX_ATTEMPTS - remaining(rec, cloud=True))


def plan(workdir):
    """唯讀：允許產圖的部件（hq.generative_roles）中，需要人工補畫或有圖層純度缺陷的，附原因與已用次數。"""
    wd, doc, _, prov = _open(workdir)
    q = wd / "quality" / "quality_report.json"
    check = load_json(q).get("check") if q.exists() else None
    if check is None:
        return {"status": "NOT_TESTED", "message": "還沒有品質檢查結果（quality/quality_report.json），不能判斷哪些部件要產圖",
                "next": "先執行 c2s run <圖片> --resume 跑完品質檢查，再執行 c2s imagegen plan"}
    reasons = {e["name"]: ["needs_manual：本機補不好，列為人工補畫"]
               for e in load_json(wd / "metadata.json")["parts"] if e.get("status") == "needs_manual"}
    words = {"foreign": "foreign：混進別的部件", "overfill": "overfill：補過頭、超出部件範圍", "review": "review：疑似混進別的部件"}
    for d in check.get("defects", []):
        if d["kind"] in PURITY_KINDS and words[d["kind"]] not in reasons.setdefault(d["part"], []):
            reasons[d["part"]].append(words[d["kind"]])
    roles = generative_roles({p["name"]: p for p in doc["parts"]})
    parts = [{"part": n, "role": roles[n]["role"], "reasons": r,
              "attempts_used": used(prov, n)}
             for n, r in reasons.items() if n in roles and roles[n]["allowed"]]
    return {"status": "ok", "parts": parts,
            "next": f"逐一 c2s imagegen prepare → 產圖 → c2s imagegen apply；attempts_used 到 {MAX_ATTEMPTS} 的部件不再產圖，列人工補畫"
            if parts else "沒有要產圖的部件"}


def prepare(workdir, part):
    wd, doc, odir, prov = _open(workdir)
    entry = next((p for p in doc["parts"] if p["name"] == part), None)
    if entry is None:
        raise C2SError(f"沒有名為 {part} 的部件")
    kind = generative_roles({p["name"]: p for p in doc["parts"]})[part]
    if not kind["allowed"]:
        raise C2SError(f"{part}（{kind['role']}）不產圖：只有剛體道具與後方背層可以產圖，其他部件實測產圖會變差。"
                       "請列人工補畫，修好的圖用 c2s prepare --replace 換上")
    _need_consent(prov)
    vis, fill = _masks(wd, part)
    if not fill.any():
        raise C2SError(f"{part} 沒有被遮住、要補的地方，不需要產圖")
    rec = _record(prov, part)
    if used(prov, part) >= MAX_ATTEMPTS:
        raise C2SError(f"{part} 的雲端產圖已用完 {MAX_ATTEMPTS} 次：列人工補畫。使用者明確要求時，"
                       f"以 c2s prepare --reopen {part} --reason \"<理由>\" 附理由重開")
    src = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))
    x0, y0, x1, y1 = local_box(vis | fill)
    img = np.full(src.shape[:2] + (3,), 255, np.uint8)
    a = src[..., 3:4].astype(np.float32) / 255
    img[vis] = (src[..., :3] * a + 255 * (1 - a)).astype(np.uint8)[vis]  # 只有這個部件看得見的像素，疊在白底上
    img[fill] = (255, 0, 255)
    home().mkdir(parents=True, exist_ok=True)
    # mkdtemp：同一秒內準備兩次也不撞名
    folder = Path(tempfile.mkdtemp(prefix=f"{re.sub(r'[^A-Za-z0-9_-]', '_', part)}-{time.strftime('%Y%m%d-%H%M%S')}-", dir=home()))
    code = folder.name
    Image.fromarray(img[y0:y1, x0:x1]).save(folder / "input.png")
    (folder / "prompt.txt").write_text(PROMPT.format(part=part, role=entry.get("role") or "部件"), encoding="utf-8")
    # 有輸入圖才計次；imagegen apply 不回寫結果，記為 interrupted（登記後沒有結果）
    rec["attempts"].append({"verdict": "interrupted", "strategy": "imagegen", "date": date.today().isoformat(),
                            "c2s_version": __version__})
    _save(odir, prov, rec)
    side = wd / "imagegen"
    side.mkdir(exist_ok=True)
    save_json(side / f"{part}.json", {"box": [x0, y0, x1, y1], "code": code, "folder": str(folder)})
    Image.fromarray(fill.astype(np.uint8) * 255).save(side / f"{part}.fill.png")
    apply_cmd = f'c2s imagegen apply "{wd}" --part {part} --image <產出的圖>'
    return {"status": "ok", "part": part, "code": code, "folder": str(folder), "input": str(folder / "input.png"),
            "prompt": str(folder / "prompt.txt"), "fill_px": int(fill.sum()),
            "next": {"codex": "用內建 image_gen：view_image 開 input.png，照 prompt.txt 只產一張圖（只送這一張，不送專案或其他圖），"
                              f"產出的圖（在 Codex 的 generated_images 底下）交給：{apply_cmd}",
                     "other": f"c2s imagegen run {code}，取回的圖交給：{apply_cmd}"}}


def check_isolated(folder):
    """雲端工具只能看到 input.png 與 prompt.txt：資料夾在 git 工作樹或 c2s 專案裡、或有別的檔，拒絕。"""
    folder = Path(folder).resolve()
    if not folder.is_dir():
        raise C2SError(f"找不到隔離資料夾 {folder}：先執行 c2s imagegen prepare")
    for d in (folder, *folder.parents):
        if (d / ".git").exists():
            raise C2SError(f"{folder} 在 git 工作樹（{d}）裡，Codex 可能讀到原始碼：拒絕執行。請用 c2s imagegen prepare 建的隔離資料夾")
        if (d / "parts.json").exists():
            raise C2SError(f"{folder} 在 c2s 專案（{d}）裡，Codex 可能讀到專案其他檔：拒絕執行。請用 c2s imagegen prepare 建的隔離資料夾")
    names = sorted(p.name for p in folder.iterdir())
    if names != sorted(FILES):
        extra = [n for n in names if n not in FILES]
        raise C2SError(f"隔離資料夾只能有 input.png 與 prompt.txt，" +
                       (f"多了：{'、'.join(extra)}" if extra else f"缺了：{'、'.join(n for n in FILES if n not in names)}") + "：拒絕執行")
    if UNSAFE & set(str(folder)):
        raise C2SError(f"{folder} 含命令列特殊字元，無法安全傳給 codex：請設定 C2S_IMAGEGEN_HOME 到沒有特殊字元的資料夾")
    return folder


def run(target, timeout=900):
    folder = check_isolated(target if Path(target).is_absolute() else home() / target)
    # 只在 PATH 的絕對路徑找（同 spine_bridge）：不從目前工作目錄載入同名的 codex
    path = os.pathsep.join(p for p in os.environ.get("PATH", "").split(os.pathsep) if p and os.path.isabs(p))
    codex = shutil.which("codex", path=path)
    if codex is None:
        raise C2SError("找不到 Codex CLI：安裝 Codex CLI 並以 ChatGPT 帳號登入（codex login）後再執行；"
                       "或在 Codex 裡用內建 image_gen 照 prompt.txt 產圖，再執行 c2s imagegen apply")
    t0 = time.time()
    try:
        r = subprocess.run([codex, "exec", "--skip-git-repo-check", "-C", str(folder), "-s", "read-only",
                            "-i", str(folder / "input.png"), "-"], cwd=folder, input=(folder / "prompt.txt").read_text(encoding="utf-8"),
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise C2SError(f"codex 超過 {timeout} 秒沒有結束") from None
    log = r.stdout + r.stderr
    sid = re.search(r"session id:\s*([0-9a-fA-F-]{36})", log)
    gen = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "generated_images" / (sid.group(1) if sid else "")
    pngs = sorted(gen.glob("*.png"), key=lambda p: p.stat().st_mtime) if sid and gen.is_dir() else []
    if not pngs:
        tail = "\n".join(log.strip().splitlines()[-8:])
        raise C2SError(f"codex 沒有產出圖（結束碼 {r.returncode}；可能是沒登入、額度用完或被服務拒絕）。最後的輸出：\n{tail}")
    out = folder.parent / f"{folder.name}.output.png"  # 放在資料夾外：資料夾維持只有兩個檔
    shutil.copyfile(pngs[-1], out)
    return {"status": "ok", "image": str(out), "session": sid.group(1), "seconds": round(time.time() - t0, 1),
            "next": "c2s imagegen apply <專案> --part <部件> --image " + str(out)}


def _layer_canvas(wd, part):
    """目前的圖層放回整張畫布。"""
    wd = Path(wd)
    e = next(e for e in load_json(wd / "metadata.json")["parts"] if e["name"] == part)
    src = Image.open(wd / "source_rgba.png")
    canvas = np.zeros((src.size[1], src.size[0], 4), np.uint8)
    layer = np.array(Image.open(wd / e.get("file", f"layers/{part}.png")).convert("RGBA"))
    canvas[e["y"]:e["y"] + layer.shape[0], e["x"]:e["x"] + layer.shape[1]] = layer
    return canvas


def fuse(workdir, part, generated):
    """縮回送出的尺寸 → ±6 px 位移搜尋 → 在看得見的像素上做 Lab 色彩匹配 → 只把生成像素放進要補的地方。
    看得見的像素與要補範圍以外的像素一律是目前的圖層。回傳 (整張畫布 RGBA, 數值)。"""
    wd = Path(workdir)
    side = wd / "imagegen"
    if not (side / f"{part}.json").exists():
        raise C2SError(f"找不到 {part} 的對位資料（imagegen/{part}.json）：先執行 c2s imagegen prepare")
    x0, y0, x1, y1 = load_json(side / f"{part}.json")["box"]
    fill = np.array(Image.open(side / f"{part}.fill.png")) > 0
    vis = np.array(Image.open(wd / "masks" / f"{part}.visible.png")) > 0
    fill &= ~vis
    src = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))
    source_transparent = fill & (src[..., 3] <= ALPHA_MIN)
    fill &= ~source_transparent
    base = _layer_canvas(wd, part)
    gen = np.array(generated.convert("RGB").resize((x1 - x0, y1 - y0), Image.LANCZOS)).astype(np.float32)
    # 250：和 cleanliness 的半透明邊緣同一條線。有些原圖整張 alpha 只有 251 左右，要求 255 會沒有像素可對位
    v = cv2.erode((vis[y0:y1, x0:x1] & (src[y0:y1, x0:x1, 3] >= 250)).astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    if v.sum() < 20:
        raise C2SError(f"{part} 看得見的像素太少，無法對位")
    ref = src[y0:y1, x0:x1, :3].astype(np.float32)
    err, dy, dx = min(((np.abs(np.roll(gen, (dy, dx), axis=(0, 1))[v] - ref[v]).mean(), dy, dx)
                       for dy in range(-6, 7) for dx in range(-6, 7)), key=lambda t: (round(t[0], 3), abs(t[1]) + abs(t[2])))  # 平手取最小位移
    gen = np.roll(gen, (dy, dx), axis=(0, 1))
    lab_g = cv2.cvtColor(gen.astype(np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)
    lab_s = cv2.cvtColor(ref.astype(np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)
    lab = np.clip((lab_g - lab_g[v].mean(0)) / (lab_g[v].std(0) + 1e-6) * lab_s[v].std(0) + lab_s[v].mean(0), 0, 255)
    matched = cv2.cvtColor(lab.astype(np.uint8), cv2.COLOR_LAB2RGB)
    # 送出的圖是白底：連到邊框的白色是背景，不放進圖層；被包住的亮色是內容
    _, comp = cv2.connectedComponents((gen.min(axis=2) > 235).astype(np.uint8))
    edge = np.unique(np.concatenate([comp[0], comp[-1], comp[:, 0], comp[:, -1]]))
    white = np.isin(comp, edge[edge > 0])
    f = fill[y0:y1, x0:x1] & ~white
    out = base.copy()
    region = out[y0:y1, x0:x1]
    region[f, :3] = matched[f]
    region[f, 3] = 255
    out[vis] = base[vis]
    out[source_transparent] = 0
    return out, {"offset": [int(dx), int(dy)], "visible_mae_raw": round(float(err) / 255, 4),
                 "visible_mae_colour_matched": round(float(np.abs(matched[v].astype(np.float32) - ref[v]).mean()) / 255, 4),
                 "filled_px": int(f.sum()), "fill_px": int(fill.sum()), "white_in_fill": int((fill[y0:y1, x0:x1] & white).sum())}


def apply_fused(workdir, part, image):
    """融合結果存到專案的 imagegen/<部件>.fused.png，回傳 (路徑, 數值)；接著由 CLI 走 prepare --replace。"""
    try:
        generated = Image.open(image)
        generated.load()
    except OSError as e:
        raise C2SError(f"{image} 不是可讀取的圖片：{e}") from e
    out, stats = fuse(workdir, part, generated)
    path = Path(workdir) / "imagegen" / f"{part}.fused.png"
    Image.fromarray(out).save(path)
    return path, stats
