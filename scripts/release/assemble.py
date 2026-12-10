"""組出兩個不壓縮的交付資料夾（spec release-channels）；交付標籤只定義在 LABEL：

    python scripts/release/assemble.py --commit <release commit> [--characters output/<LABEL>/characters]

- Character-to-Spine-<LABEL>-Developer-Master/：Source（git archive）、OpenSpec、Build、Tests、Security-Reports、Acceptance、
  Characters/{Interview,Additional,Regression}、Documentation（PDF 與 docs/<LABEL>/ 的其他原稿）、
  Interview-Presentation（pptx 與 pdf，取自 docs/<LABEL>/，缺就列在 README）、
  README.md、RELEASE_GATE.md（由 gates.json 產生）、BUILD_MANIFEST.json、SHA256SUMS.txt；前置檢查不過時 APP 放在 APP-Internal/ 並附 LIMITATIONS.md。
- Character-to-Spine-<LABEL>-PoC/：APP（Setup、Portable/ 內含 c2s.exe）、Skills/character-to-spine、Documentation（User-Guide、
  Architecture）、Licenses、README.md、CHANGELOG.md、THIRD_PARTY_NOTICES、SHA256SUMS.txt。
  output/<LABEL>/PoC-extras/ 的頂層項目在 PoC 內容掃描之後原樣帶入，雜湊另列在 SHA256SUMS-extras.txt，README 有「使用者附加」一節。

來源（相對專案根）：output/<LABEL>/build/Build-Manifest.json（建置紀錄：commit 與 setup／portable／skill 的檔名與 SHA-256；
portable／skill 可以是 .zip 或資料夾）、output/test_runs/<LABEL>_release_<commit 前 7 碼>.json、
docs/acceptance/<LABEL>/（gates.json 決定發布狀態、security/findings.json、viewer/ 官方 Viewer 擷取）、
docs/ARCHITECTURE.md、docs/ARCHITECTURE_INTERNAL.md、docs/USER_GUIDE.md 旁由 scripts/dev/md_to_pdf.py 印出的同名 PDF、
docs/<LABEL>/（Visual-Report.pdf 與面試簡報）。

APP 進 PoC 的條件：受測 commit 一致（建置、Gate、回歸）、資料安全測試通過、發布包稽核（audit_package.audit）命中 0、
security/findings.json 沒有未解決的 Critical／High、PoC 內容掃描乾淨。任一不過，PoC 不含 APP 與 Skill，原因寫進兩個 README。
目的地任一已存在就停，什麼都不寫。每個檔案都複製自實際輸出或證據；不存在的來源列在 missing，不放替代檔。
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import time
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

from audit_package import PEM, _machine_markers

LABEL = "v1.5.2_v2"
ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / LABEL
ACC = ROOT / "docs" / "acceptance" / LABEL
DOCS = ROOT / "docs" / LABEL
DM_NAME = f"Character-to-Spine-{LABEL}-Developer-Master"
POC_NAME = f"Character-to-Spine-{LABEL}-PoC"
EXTRAS = OUT / "PoC-extras"  # 使用者要附在 PoC 的內容；固定在 OUT 底下，deliver 改 OUT 到暫存資料夾時仍讀這裡
EXTRAS_SUMS = "SHA256SUMS-extras.txt"
# 交付的 PDF 名稱：(Developer-Master 用的原稿, PoC 用的原稿)；PDF 由 md_to_pdf.py 印在原稿旁
DOC_SOURCES = {"Architecture": ("ARCHITECTURE_INTERNAL.md", "ARCHITECTURE.md"), "User-Guide": ("USER_GUIDE.md", "USER_GUIDE.md")}
PRESENTATION = ("Interview-Presentation.pptx", "Interview-Presentation.pdf")
STATUSES = ("PoC Completed", "PoC RC")
RESOLVED = {"fixed", "verified", "closed"}
INTERVIEW = {"人", "人物 拷贝", "转场2", "预中奖"}
INTERNAL = re.compile(r"ACCEPTANCE_REPORT|RELEASE_GATE|gates\.json|findings\.json|code_review|ponytail_review|openspec_|crosscheck|SECURITY_",
                      re.I)
DEV_PATH = re.compile(rb"[A-Za-z]:[\\/]+(?:Users|Project)[\\/]+[A-Za-z0-9_.-]")
TEXT = {".json", ".md", ".txt", ".atlas", ".csv", ".log"}
SAFETY = ("test_project_lock.py", "test_transaction_scope.py", "test_partial_repair.py", "test_resume.py", "test_generate_cancel.py")
# 每個角色要交的項目：(報告上的名稱, 交付位置, 角色工作目錄裡的來源，依序取第一個存在的)。有 * 的來源把符合的檔案都放進交付資料夾。
ITEMS = (("原圖", "原圖.png", ("deliver/{name}.png", "src/{name}.png")),
         ("修復前分層 PNG", "layers/before", ("review/layers_before",)),
         ("修復後分層 PNG", "layers/after", ("layers",)),
         ("高品質部件", "parts", ("review/parts",)),
         ("拆圖爆炸圖", "review/exploded.png", ("review/exploded.png",)),
         ("缺陷標記圖", "review/defects.png", ("review/defects.png",)),
         ("補圖範圍圖", "review/fill_range.png", ("review/fill_range.png",)),
         ("合成預覽", "review/composite.png", ("review/composite.png", "layer_preview.png")),
         ("parts.json", "parts.json", ("parts.json",)),
         ("rig.json", "rig.json", ("rig.json",)),
         ("animations.json", "animations.json", ("animations.json",)),
         ("Spine 3.8.99 JSON", "spine", ("deliver/spine/*.json",)),
         ("Atlas", "spine", ("deliver/spine/*.atlas",)),
         ("貼圖", "spine", ("deliver/spine/*.png",)),
         ("驗收摘要", "acceptance/驗收摘要.md", ("deliver/驗收摘要.md",)),
         ("品質報告", "acceptance/quality_report.json", ("quality/quality_report.json",)),
         ("驗證報告", "acceptance/validation_report.json", ("validation_report.json",)))
FORMAT_EXT = {"GIF": ".gif"}  # shortcut: Pillow 解不了 MP4，MP4 預覽會被判為無法解碼；交付出現 MP4 時改用 cv2 解碼
missing = []


def clean(text):
    """開發機路徑不進交付：三種寫法（JSON 跳脫、反斜線、斜線）都換掉。"""
    text = re.sub(r"C:[\\/]+Users(?:[\\/]+[^\\/\"'\s`|）)]+)?", "<使用者資料夾>", text)
    text = re.sub(r"C:[\\/]+Project(?:[\\/]+char_spine)?", "<開發機>", text)
    return re.sub(r"C:[\\/]+Software", "<開發機工具>", text)


def put(src, dst):
    src, dst = Path(src), Path(dst)
    if not src.exists():
        missing.append(str(src))
        return False
    if src.is_dir():
        for f in sorted(p for p in src.rglob("*") if p.is_file()):
            put(f, dst / f.relative_to(src))
        return True
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() in TEXT:
        dst.write_text(clean(src.read_text(encoding="utf-8", errors="replace")), encoding="utf-8")
    else:
        shutil.copyfile(src, dst)
    return True


def sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def source(commit, dst):
    """Source/：git archive 展開（openspec/ 已在版控內），附 COMMIT.txt。"""
    tar = subprocess.run(["git", "-C", str(ROOT), "archive", commit], capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        t.extractall(dst, filter="data")
    (dst / "COMMIT.txt").write_text(commit + "\n", encoding="utf-8")


def write_sums(out, extras=()):
    """最後一步：SHA256SUMS.txt 涵蓋資料夾內的組裝產物，頂層名稱在 extras 裡的（使用者附加）另列在 SHA256SUMS-extras.txt；
    清單不列自己。回傳 (檔案, 含開發機路徑的文字檔)。"""
    for n in ("SHA256SUMS.txt", EXTRAS_SUMS):
        (out / n).unlink(missing_ok=True)
    files = sorted(p for p in out.rglob("*") if p.is_file())
    leaks = [str(p.relative_to(out)) for p in files if p.suffix.lower() in TEXT and "Source" not in p.relative_to(out).parts[:1]
             and re.search(r"C:[\\/]+(Users|Project)", p.read_text(encoding="utf-8", errors="replace"))]
    lists = {"SHA256SUMS.txt": [], EXTRAS_SUMS: []}
    for p in files:
        lists[EXTRAS_SUMS if p.relative_to(out).parts[0] in extras else "SHA256SUMS.txt"].append(p)
    for name, group in lists.items():
        if group or name == "SHA256SUMS.txt":
            (out / name).write_text("".join(f"{sha256(p)}  {p.relative_to(out).as_posix()}\n" for p in group), encoding="utf-8")
    return files, leaks


def add_extras(poc):
    """把 EXTRAS 的頂層項目原樣複製進 PoC（不改寫內容）；回傳 (帶入的名稱, 和組裝產物同名而沒帶入的名稱)。"""
    added, skipped = [], []
    for p in sorted(EXTRAS.iterdir()) if EXTRAS.is_dir() else []:
        if (poc / p.name).exists() or p.name in ("README.md", "SHA256SUMS.txt", EXTRAS_SUMS):
            skipped.append(p.name)
            continue
        (shutil.copytree if p.is_dir() else shutil.copyfile)(p, poc / p.name)
        added.append(p.name)
    return added, skipped


def viewer_captures(viewer, name):
    """官方 Viewer 擷取：[(動畫, 檔案, 交付檔名)]；viewer 是證據裡的 viewer/ 資料夾。
    擷取平放在 <角色>/<動畫>.gif 與 <動畫>_rep.png，或放在舊版的 <角色>/<動畫>/ 子資料夾。"""
    found = []
    base = Path(viewer) / name
    for v in sorted(base.iterdir()) if base.is_dir() else []:
        if v.is_file() and v.suffix.lower() in (".gif", ".png"):
            found.append((v.stem.split("_")[0], v, v.name))
        elif v.is_dir():
            anim = v.name
            found += [(anim, v / f, f if f.startswith(anim) else "viewer_" + f)
                      for f in ("contact_sheet.png", "zoom_upper_2x.png", f"{anim}_viewer_capture_loop.gif", "before_after_v150_viewer.png")
                      if (v / f).exists()]
    return found


def anim_seconds(spine_json):
    """{動畫: 長度秒數}：每個動畫所有時間軸裡最大的 time。"""
    def times(o):
        if isinstance(o, dict):
            yield from ([o["time"]] if isinstance(o.get("time"), (int, float)) else [])
            for v in o.values():
                yield from times(v)
        elif isinstance(o, list):
            for v in o:
                yield from times(v)
    return {k: max(times(v), default=0.0) for k, v in json.loads(Path(spine_json).read_text(encoding="utf-8"))["animations"].items()}


def preview_problem(path, seconds):
    """動畫預覽不合格的原因；空字串＝合格。seconds 是交付的 Spine JSON 裡這個動畫的長度（None＝JSON 沒有這個動畫）。"""
    path = Path(path)
    try:
        with Image.open(path) as im:
            fmt, frames, ms = im.format, [], []
            for i in range(getattr(im, "n_frames", 1)):
                im.seek(i)
                frames.append(np.asarray(im.convert("RGBA")))
                ms.append(im.info.get("duration", 0))
    except Exception as e:  # noqa: BLE001  解不開的原因照實寫進報告
        return f"無法解碼：{e}"
    if FORMAT_EXT.get(fmt) != path.suffix.lower():
        return f"實際格式 {fmt} 與副檔名 {path.suffix} 不符"
    if len(frames) < 2:
        return "只有 1 個影格"
    if all(np.array_equal(frames[0], f) for f in frames[1:]):
        return "影格之間沒有變化"
    if seconds is None:
        return "交付的 Spine JSON 沒有這個動畫"
    if abs(sum(ms) / 1000 - seconds) > max(ms) / 1000:  # 容許一個影格的取樣誤差
        return f"長度 {sum(ms) / 1000:.2f}s 與動畫 {seconds:.2f}s 不符"
    return ""


def ha_character(wd, dst, viewer):
    """一個角色的交付；viewer 是官方 Viewer 擷取所在的證據資料夾。回傳 (缺的項目, 不合格的動畫預覽)。"""
    name, lacking, rejected = wd.name, [], []
    for label, to, sources in ITEMS:
        hits = []
        for s in sources:
            s = s.format(name=name)
            hits = sorted(wd.glob(s)) if "*" in s else [wd / s] if (wd / s).exists() else []
            if hits:
                break
        if not hits:
            lacking.append(label)
        for p in hits:
            put(p, dst / to / p.name if "*" in s else dst / to)
    spine = dst / "spine" / "character.json"
    seconds = anim_seconds(spine) if spine.is_file() else {}
    # Python 模擬預覽與官方 Viewer 擷取分開放；動畫預覽（GIF／MP4）逐檔檢查，PNG 截圖照放
    for label, folder, found in (
            ("Python 模擬預覽", "python-simulation", [(f.name.split("_")[0], f, f.name) for f in sorted((wd / "deliver" / "preview").glob("*.*"))]),
            ("官方 Viewer 擷取", "skeleton-viewer", viewer_captures(viewer, name))):
        ok = bad = 0
        for anim, f, fname in found:
            if f.suffix.lower() != ".png" and (why := preview_problem(f, seconds.get(anim))):
                rejected.append(f"{label} {f.name}：{why}")
                bad += 1
                continue
            ok += f.suffix.lower() != ".png"
            put(f, dst / "previews" / folder / (anim if folder == "skeleton-viewer" else "") / fname)
        if not ok and not bad:  # 有檔但都不合格已列在 rejected，不重複算成缺
            lacking.append(f"{label}（動畫）")
    return lacking, rejected


def _load(p):
    return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).is_file() else None


def _pdf(md):
    return ROOT / "docs" / Path(md).with_suffix(".pdf")


def _stage(rec, dst, label):
    """把建置紀錄裡的一個項目（.zip 解開、資料夾照搬、單檔複製）放到 dst；回傳問題清單。"""
    src = OUT / (rec or {}).get("file", f"<Build-Manifest 沒有 {label}>")
    if not src.exists():
        return [f"建置紀錄的 {label} 不存在：{src.name}"]
    if src.is_file() and sha256(src) != rec.get("sha256"):
        return [f"{src.name} 的雜湊與 Build-Manifest.json 不符"]
    if src.suffix.lower() == ".zip":  # 只解開，不壓縮
        with zipfile.ZipFile(src) as z:
            z.extractall(dst)
    elif src.is_dir():  # shortcut: 資料夾不比對雜湊（建置紀錄只記檔案雜湊）；C2 改記資料夾清單雜湊時再補
        shutil.copytree(src, dst / src.name)
    else:
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst / src.name)
    return []


def _manifest():
    """建置紀錄。build_assistant.py 寫的是 {"commit", "artifacts": {"setup"／"portable": {file, sha256}}}，檔名相對 build/；
    Skill 由 build_skill.py 輸出到 build/skill/character-to-spine/（資料夾）。這裡轉成 stage_app 用的形狀。"""
    m = _load(OUT / "build" / "Build-Manifest.json")
    if not m or "artifacts" not in m:
        return m
    out = {**m, **{k: {**v, "file": f"build/{v['file']}"} for k, v in m["artifacts"].items()}}
    if (OUT / "build" / "skill" / "character-to-spine").is_dir():
        out["skill"] = {"file": "build/skill/character-to-spine"}
    return out


def rename(src, dst, wait=120):
    """os.rename；防毒或專案資料夾的檔案監看正在讀剛寫好的檔案時 Windows 回 PermissionError（WinError 5），等它放手再試，最多 wait 秒。"""
    end = time.monotonic() + wait
    while True:
        try:
            return os.rename(src, dst)
        except PermissionError:
            if time.monotonic() >= end:
                raise
            time.sleep(1)


def stage_app(build, app):
    """APP-Internal/APP（Setup、Portable/）與 APP-Internal/Skills/character-to-spine；回傳問題清單。"""
    if not build:
        return [f"找不到 output/{LABEL}/build/Build-Manifest.json：沒有可交付的安裝檔"]
    problems = _stage(build.get("setup"), app / "APP", "setup")
    tmp = app / "_portable"
    problems += _stage(build.get("portable"), tmp, "portable")
    if tmp.is_dir():
        tops = list(tmp.iterdir())
        rename(tops[0] if len(tops) == 1 and tops[0].is_dir() else tmp, app / "APP" / "Portable")
        shutil.rmtree(tmp, ignore_errors=True)
        if not next((app / "APP" / "Portable").rglob("c2s.exe"), None):
            problems.append("Portable 內沒有 c2s.exe")
    problems += _stage(build.get("skill"), app / "Skills", "skill")
    if (app / "Skills").is_dir() and not (app / "Skills" / "character-to-spine").is_dir():
        problems.append("Skill 套件頂層不是 character-to-spine/")
    return problems


def checks(commit, build):
    """受測 commit、資料安全測試、Gate、安全報告；回傳問題清單。"""
    problems = []
    if build and build.get("commit") != commit:
        problems.append(f"安裝包的建置 commit {build.get('commit')} 不是 release commit {commit}")
    run = _load(ROOT / "output" / "test_runs" / f"{LABEL}_release_{commit[:7]}.json")
    if run is None:
        problems.append(f"找不到 release commit 的整輪回歸結果 output/test_runs/{LABEL}_release_{commit[:7]}.json")
    else:
        batches = run.get("batches", {})
        problems += [f"資料安全測試 tests/{f} 沒有通過（{batches.get(f'tests/{f}', {}).get('status', '沒有執行')}）"
                     for f in SAFETY if batches.get(f"tests/{f}", {}).get("status") != "passed"]
    tested = str((_load(ACC / "gates.json") or {}).get("release_commit", ""))
    if len(tested) < 7 or not commit.startswith(tested):
        problems.append(f"gates.json 的受測 commit「{tested}」不是 release commit {commit}")
    findings = _load(ACC / "security" / "findings.json")
    if findings is None:
        problems.append(f"找不到 docs/acceptance/{LABEL}/security/findings.json")
    else:
        problems += [f"安全問題 {f.get('id')}（{f.get('severity')}）尚未解決：{f.get('status')}" for f in findings.get("findings", [])
                     if str(f.get("severity", "")).lower() in ("critical", "high") and str(f.get("status", "")).lower() not in RESOLVED]
    return problems


def poc_scan(folder):
    """PoC 不得含：專有核心 .py、wheel、面試素材、內部報告、私鑰、開發機路徑。回傳 [{path, why}]。"""
    home = Path.home().name.encode()
    machine = _machine_markers()[0]
    hits = []
    for f in sorted(p for p in Path(folder).rglob("*") if p.is_file()):
        rel = f.relative_to(folder)
        why = ("專有核心原始碼" if "character_to_spine" in rel.parts and f.suffix.lower() in (".py", ".pyc") and f.stem not in ("__init__", "__main__")
               else "wheel" if f.suffix.lower() == ".whl"
               else "面試素材" if f.suffix.lower() == ".pptx" or any(Path(p).stem in INTERVIEW or p.startswith("Interview-Presentation") for p in rel.parts)
               else "內部報告" if INTERNAL.search(f.name) else "")
        if not why:
            data = f.read_bytes()
            # 二進位檔只比對這台建置機的標記：Qt 等第三方 DLL 內建它們自己 CI 的路徑，通用樣式會誤中（實測 26 個檔）
            text = f.suffix.lower() in TEXT
            why = ("私鑰樣式" if PEM.search(data)
                   else "開發機路徑" if (DEV_PATH.search(data) if text else any(m.search(data) for m in machine))
                   else "使用者名稱" if text and home and home in data else "")
        if why:
            hits.append({"path": rel.as_posix(), "why": why})
    return hits


def _zips(folder):
    """PyInstaller 執行期自帶的 _internal/base_library.zip 是程式本身，不算交付的壓縮包。"""
    return [p.relative_to(folder).as_posix() for p in folder.rglob("*.zip") if "_internal" not in p.relative_to(folder).parts]


def release_gate_md(commit, status):
    """RELEASE_GATE.md：gates.json 的白話表格；沒有 gates.json 回傳 None。"""
    g = _load(ACC / "gates.json")
    if g is None:
        return None
    rows = "".join(f"| {x.get('id')} | {x.get('name')} | {x.get('status')} | {x.get('detail', '')} | {x.get('evidence', '')} |\n"
                   for x in g.get("gates", []))
    return (f"# Character-to-Spine {LABEL} Release Gate\n\n發布狀態：**{status}**　release commit：{commit}\n\n"
            f"| 編號 | Gate | 結果 | 說明 | 證據 |\n|---|---|---|---|---|\n{rows}")


def _version(source_dir):
    """release commit 的程式版本（src/character_to_spine/__init__.py 的 __version__）；找不到回傳空字串。"""
    init = Path(source_dir) / "src" / "character_to_spine" / "__init__.py"
    m = re.search(r'^__version__\s*=\s*"([^"]+)"', init.read_text(encoding="utf-8"), re.M) if init.is_file() else None
    return m.group(1) if m else ""


def _readme(commit, status, problems, app_in_poc, version, no_slides=()):
    lines = [f"# Character-to-Spine {LABEL} Developer Master", "", f"發布狀態：**{status}**　release commit：{commit}", "",
             f"程式版本：{version or '（找不到）'}　交付標籤：{LABEL}", "",
             "這是內部概念驗證（PoC），沒有取得 Spine 商業散布授權；Spine Skeleton Viewer 與 Runtime 由使用者自行取得，本包不散布。", "",
             "內容：Source、OpenSpec、Build、Tests、Characters（Interview／Additional／Regression）、Acceptance、Security-Reports、"
             "Documentation、Interview-Presentation、RELEASE_GATE.md、BUILD_MANIFEST.json。", ""]
    if no_slides:
        lines += [f"缺少的面試簡報（docs/{LABEL}）：" + "、".join(no_slides), ""]
    lines += ["## 前置檢查", ""] + ([f"- {p}" for p in problems] or ["全部通過，APP 已放進 PoC。"])
    if problems:
        lines += ["", "APP 沒有放進 PoC；若有建置，放在 `APP-Internal/`，限制見 `APP-Internal/LIMITATIONS.md`。"]
    return "\n".join(lines) + "\n"


# PoC 頂層項目的一行說明，以檔名去掉副檔名查
POC_ITEMS = {"APP": "安裝程式（`*-Setup.exe`）與可攜版（`Portable/`）。桌面 APP 與命令列 `c2s.exe` 都在可攜版裡。",
             "Skills": "給 Claude Code 與 Codex 用的 Skill。`install.ps1` 是安裝指令。",
             "Documentation": "使用說明（`User-Guide.pdf`）與架構說明（`Architecture.pdf`）。",
             "Licenses": "本產品與第三方元件的授權文件。",
             "README": "這份說明。",
             "CHANGELOG": "每一版改了什麼。",
             "THIRD_PARTY_NOTICES": "第三方元件的聲明。",
             "SHA256SUMS": "組裝產物的 SHA-256 清單，用來確認檔案沒有被改過。",
             "SHA256SUMS-extras": "使用者附加內容的 SHA-256 清單。"}
LIMITS = ("拆出來的部件還沒全部通過美術審查。被遮住的地方常要照 `repair_tasks.md` 人工補畫。",
          "只輸出 Spine 3.8.99 的 JSON、Atlas 與貼圖，不產生 `.spine` 專案。沒有 IK、表情、手肘與膝蓋彎曲。",
          "只支援一個站著的人形或 Q 版角色。坐姿、躺姿、四足、多個角色都不支援。",
          "Spine Skeleton Viewer 與 Runtime 要自己取得，本包不附。本產品也沒有取得 Spine 商業散布授權。",
          "安裝檔沒有程式碼簽章，Windows 可能跳出警告。核心編譯成原生模組，只提高逆向的成本，不能防止逆向。")


def _poc_readme(poc, commit, status, app_in_poc, version, added, skipped):
    setup = next((p.name for p in sorted((poc / "APP").glob("*Setup.exe"))), "*-Setup.exe")
    lines = [f"# Character-to-Spine PoC（{LABEL}）", "", "## 這是什麼", "",
             "把一張 2D 角色圖（PNG 或 JPG）拆成分層，補上被遮住的地方，綁上骨架，做成 Spine 動畫。",
             "動畫有 Idle 與 Happy，可以再加 Walk 或 Shake。輸出 Spine 3.8.99 的 JSON、Atlas 與貼圖。",
             "可以用桌面 APP，也可以在 Claude Code 或 Codex 裡用 Skill。", "",
             "這是內部概念驗證（PoC），不是上市產品。", "", "## 五分鐘試用", ""]
    if app_in_poc:
        lines += [f"1. 安裝：執行 `APP/{setup}`。不想安裝，就直接開可攜版 `APP/Portable/Character-to-Spine-Assistant.exe`。",
                  "2. 環境設定：第一次開啟會自動跳出「環境設定」。要在官方 Viewer 看動畫，照畫面裝好 Skeleton Viewer 與 Java。",
                  "3. 匯入圖片：按「匯入角色圖片」，選一張站著的人形或 Q 版角色圖。",
                  "4. 一鍵生成：按「一鍵生成角色」，等它跑完。畫面會顯示分層與動畫。", "",
                  "要用 Skill，在 PowerShell 執行：", "",
                  "    powershell -NoProfile -ExecutionPolicy Bypass -File Skills\\character-to-spine\\install.ps1", "",
                  "裝好後對 Claude Code 或 Codex 說「把這張角色圖做成 Spine 動畫」。Skill 會找安裝檔裝好的 APP。"
                  "只用可攜版時，把環境變數 `C2S_CLI` 設成 `APP\\Portable\\c2s.exe` 的完整路徑。"]
    else:
        lines += ["這一版沒有附 APP 與 Skill：前置檢查沒有通過，原因見 Developer Master 的 README。"]
    names = {p.name for p in poc.iterdir()} - set(added) | {"README.md", "SHA256SUMS.txt"} | ({EXTRAS_SUMS} if added else set())
    lines += ["", "## 資料夾裡有什麼", ""]
    lines += [f"- `{n}{'/' if (poc / n).is_dir() else ''}`：{POC_ITEMS.get(Path(n).stem, '組裝產物。')}" for n in sorted(names)]
    if added or skipped:
        lines += ["", "## 使用者附加", "", f"下面是使用者放進 `output/{LABEL}/PoC-extras/` 的內容，組裝時原樣帶入。"
                  f"它們不是組裝流程產生的，也沒有經過 PoC 的內容稽核。雜湊另列在 `{EXTRAS_SUMS}`。", ""]
        lines += [f"- `{n}{'/' if (poc / n).is_dir() else ''}`：使用者附加。" for n in added]
        lines += [f"- 沒有帶入（和組裝產物同名）：`{n}`" for n in skipped]
    lines += ["", "## 已知限制", ""] + [f"- {x}" for x in LIMITS]
    lines += ["", "## 版本與發布狀態", "", f"- 發布狀態：**{status}**", f"- release commit：{commit}",
              f"- 程式版本：{version or '（找不到）'}（APP、`c2s --version` 與 Skill 回報的版本）", f"- 交付標籤：{LABEL}（交付資料夾名稱用的標籤）"]
    return "\n".join(lines) + "\n"


def assemble(commit, characters, audit=None):
    """產生兩個資料夾；回傳摘要。目的地已存在就 SystemExit，什麼都不寫。audit 預設為 audit_package.audit（延遲匯入）。"""
    dm, poc = OUT / DM_NAME, OUT / POC_NAME
    if existing := [p.name for p in (dm, poc) if p.exists()]:
        raise SystemExit(f"{'、'.join(existing)} 已存在：不覆蓋既有交付")
    if audit is None:
        from audit_package import audit  # C2 線的發布包稽核；只有實際組裝時才需要
    missing.clear()

    build = _manifest()
    app = dm / "APP-Internal"
    problems = stage_app(build, app) + checks(commit, build)
    if app.is_dir():
        r = audit(app)
        problems += [f"發布包稽核命中：{h.get('path')}（{h.get('category', h.get('detail', ''))}）" for h in r.get("findings", r.get("hits", []))]
        problems += [f"PoC 不得含{h['why']}：{h['path']}" for h in poc_scan(app)]

    # Developer Master
    source(commit, dm / "Source")
    put(dm / "Source" / "openspec", dm / "OpenSpec")
    put(OUT / "build", dm / "Build")
    for z in (dm / "Build").glob("*.zip"):  # 可攜版已解開放在 APP 底下；交付資料夾不放壓縮包
        z.unlink()
    run = f"{LABEL}_release_{commit[:7]}.json"
    put(ROOT / "output" / "test_runs" / run, dm / "Tests" / run)
    put(ACC / "security", dm / "Security-Reports")
    for p in sorted(ACC.iterdir()) if ACC.is_dir() else []:
        if p.name != "security":
            put(p, dm / "Acceptance" / p.name)
    chars = []
    for group in sorted(p for p in Path(characters).iterdir() if p.is_dir()) if Path(characters).is_dir() else []:
        for wd in sorted(p for p in group.iterdir() if p.is_dir()):
            lacking, rejected = ha_character(wd, dm / "Characters" / group.name / wd.name, ACC / "viewer")
            chars.append({"group": group.name, "name": wd.name, "lacking": lacking, "rejected_previews": rejected})
    for n, (internal, _) in DOC_SOURCES.items():
        put(_pdf(internal), dm / "Documentation" / f"{n}.pdf")
    put(DOCS / "Visual-Report.pdf", dm / "Documentation" / "Visual-Report.pdf")
    no_slides = [n for n in PRESENTATION if not put(DOCS / n, dm / "Interview-Presentation" / n)]
    for p in sorted(DOCS.iterdir()) if DOCS.is_dir() else []:
        if p.suffix.lower() != ".pdf" and p.name not in PRESENTATION:
            put(p, dm / "Documentation" / "source" / p.name)

    # PoC
    poc.mkdir(parents=True)
    for n, (_, public) in DOC_SOURCES.items():  # 公開版：完整版含模組與路徑，只在 Developer Master
        put(_pdf(public), poc / "Documentation" / f"{n}.pdf")
    put(dm / "Source" / "LICENSES.md", poc / "Licenses" / "LICENSES.md")
    put(dm / "Source" / "packaging" / "licenses", poc / "Licenses" / "packaging")
    put(dm / "Source" / "CHANGELOG.md", poc / "CHANGELOG.md")
    notices = sorted((dm / "Source").glob("THIRD_PARTY_NOTICES*"))
    if notices:
        put(notices[0], poc / notices[0].name)
    else:
        problems.append("release commit 沒有 THIRD_PARTY_NOTICES")
    if leftovers := poc_scan(poc):  # 文件、授權等也不得帶禁止內容
        problems += [f"PoC 不得含{h['why']}：{h['path']}" for h in leftovers]
    app_in_poc = not problems and app.is_dir()
    if app_in_poc:
        for sub in ("APP", "Skills"):
            rename(app / sub, poc / sub)
        shutil.rmtree(app)
    elif app.is_dir():
        (app / "LIMITATIONS.md").write_text("# 內部建置的限制\n\n這份 APP 沒有通過 PoC 的前置檢查，只供內部使用，不得對外提供：\n\n"
                                            + "\n".join(f"- {p}" for p in problems) + "\n", encoding="utf-8")
    if leftovers:
        shutil.rmtree(poc)  # 這次才建立的資料夾；帶禁止內容的 PoC 不留
    added, skipped = add_extras(poc) if poc.is_dir() else ([], [])  # 掃描之後才帶入：使用者附加的內容不受 PoC 內容限制

    gate_status = (_load(ACC / "gates.json") or {}).get("release_status")
    status = gate_status if gate_status in STATUSES and app_in_poc else "PoC RC"
    version = _version(dm / "Source")
    (dm / "README.md").write_text(clean(_readme(commit, status, problems, app_in_poc, version, no_slides)), encoding="utf-8")
    if poc.is_dir():
        (poc / "README.md").write_text(_poc_readme(poc, commit, status, app_in_poc, version, added, skipped), encoding="utf-8")
    if gate_md := release_gate_md(commit, status):
        (dm / "RELEASE_GATE.md").write_text(clean(gate_md), encoding="utf-8")
    summary = {"label": LABEL, "version": version, "release_commit": commit, "release_status": status, "app_in_poc": app_in_poc,
               "problems": problems, "characters": chars, "missing_sources": list(missing), "missing_presentation": no_slides,
               "poc_extras": added, "poc_extras_skipped": skipped, "build": build}
    (dm / "BUILD_MANIFEST.json").write_text(clean(json.dumps(summary, ensure_ascii=False, indent=1)), encoding="utf-8")
    if zips := [f"{d.name}/{z}" for d in (dm, poc) if d.is_dir() for z in _zips(d)]:
        raise SystemExit(f"交付資料夾裡有 .zip（版面規定不壓縮）：{zips}")
    for d in (dm, poc):
        if d.is_dir():
            files, leaks = write_sums(d, added if d == poc else ())
            summary[f"{d.name}_files"] = len(files)
            summary[f"{d.name}_text_files_with_dev_paths"] = leaks
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", required=True, help="release commit（與安裝檔、Gate、回歸結果相同）")
    ap.add_argument("--characters", default=str(OUT / "characters"), help="角色成果資料夾（<分組>/<角色>/）")
    a = ap.parse_args()
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", a.commit], capture_output=True, text=True, check=True).stdout.strip()
    print(json.dumps(assemble(commit, Path(a.characters)), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
