"""組出 v1.5.1 的發布版資料夾（不壓縮）：APP、Skills、Documentation、Characters、Acceptance、Source 與根目錄文件。

    python scripts/release/assemble_v151.py [--art C:\\Project\\char_spine\\art_work] [--name Character-to-Spine-v1.5.1-RC]
    python scripts/release/assemble_v151.py --layout human-acceptance --commit <release commit>

每個檔案都複製自實際輸出或證據；不存在的來源會列在結尾的「缺少」清單，不放替代檔。
文字檔裡開發機的絕對路徑改成 <開發機>、使用者家目錄改成 <使用者資料夾>；結尾掃描整個資料夾並寫出 SHA256SUMS.txt。
rc 版面重跑會先刪掉上一次組出的同名資料夾（只有這支腳本寫它）。
human-acceptance 版面（spec human-acceptance-delivery）：目的地已存在就停；release commit 的整輪回歸
（output/test_runs/v1.5.1_release_<commit 前 7 碼>.json）有資料安全測試沒過、安裝包或 gates.json 不是同一個 commit 就停，
什麼都不輸出。Portable 與 Skill 解開成資料夾，整個版面不產生任何 .zip；動畫預覽逐檔解碼檢查，不合格的不放並列在
ACCEPTANCE_REPORT.md；角色缺的項目列為缺，不放替代檔。
"""
import argparse
import hashlib
import io
import json
import re
import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
OUT151 = ROOT / "output" / "v1.5.1"
ACC = ROOT / "docs" / "acceptance" / "v1.5.1_final"
GROUPS = {"Interview": ["人", "人物 拷贝", "转场2", "预中奖"], "Additional": ["01_magician", "02_cat_girl", "03_cyber_gambler"],
          "Regression": ["04_jester", "05_", "06_"]}
TEXT = {".json", ".md", ".txt", ".atlas", ".csv", ".log"}
DATA = ("parts.json", "rig.json", "animations.json", "metadata.json", "tuning.json", "validation_report.json", "export_report.json",
        "defects.json", "repair_history.json", "quality/quality_report.json")
missing = []
_stale = ACC / "viewer" / "stale.json"  # [[角色, 動畫], …]：Viewer 擷取與兩位審查之後又改過的段落
STALE = json.loads(_stale.read_text(encoding="utf-8")) if _stale.exists() else []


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


def viewer_anims(name):
    base = ACC / "viewer" / name
    return sorted(p.name for p in base.iterdir() if p.is_dir()) if base.is_dir() else []


def viewer_captures(name):
    """官方 Viewer 擷取：[(動畫, 檔案, 交付檔名)]。"""
    found = []
    for anim in viewer_anims(name):
        v, r2 = ACC / "viewer" / name / anim, ACC / "viewer_r2" / name / anim
        if r2.is_dir():  # 今天改過並在隔離桌面重新擷取的段落：只放新的擷取，舊的不代表現在的成果
            found += [(anim, f, "viewer_r2_" + f.name) for f in sorted(r2.iterdir())
                      if f.suffix.lower() in (".png", ".gif") and not f.name.startswith("frame_")]
        elif [name, anim] not in STALE:
            found += [(anim, v / f, f if f.startswith(anim) else "viewer_" + f)
                      for f in ("contact_sheet.png", "zoom_upper_2x.png", f"{anim}_viewer_capture_loop.gif", "before_after_v150_viewer.png")
                      if (v / f).exists()]
    return found


def character(group, name, out, art):
    wd, dst = OUT151 / "characters" / group / name, out / "Characters" / group / name
    put(wd / "deliver", dst)  # spine/、layers/、preview/、原圖、總覽圖、驗收摘要.md
    for rel in DATA:
        if (wd / rel).exists():
            put(wd / rel, dst / "data" / Path(rel).name)
    if (wd / "source_rgba.png").exists():
        put(wd / "source_rgba.png", dst / "data" / "source_rgba.png")
    for anim, f, fname in viewer_captures(name):
        put(f, dst / "evidence" / anim / fname)
    for anim in viewer_anims(name):
        e, r = dst / "evidence" / anim, art / "final" / name / anim
        for f in ("sheet_dark.png", "sheet_light.png", f"{anim}_loop.gif"):
            if (r / f).exists():
                put(r / f, e / ("renderer_" + f))
    for f in ("check.json", "validate.json", "parity.json"):
        src = next((p for p in (art / "final2" / name / f, art / "final" / name / f) if p.exists()), None)
        if src:
            put(src, dst / "evidence" / f)
    ba = art / "after" / name / "ba"
    if ba.is_dir():
        put(ba, dst / "evidence" / "repair_before_after")


def qa_matrix():
    def load(p):
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    fv, ve = load(ACC / "art" / "final_verification.json"), load(ACC / "viewer" / "viewer_evidence.json")
    reviews = {k: {(r["character"], r["animation"]): r for r in (load(ACC / "art" / f"review_{k}.json") or [])} for k in "AB"}
    viewer = {(r["character"], r["animation"]): r for r in (ve or {}).get("rows", [])}
    rows = []
    for r in (fv or {}).get("rows", []):
        key = (r["character"], r["animation"])
        row = {"character": key[0], "animation": key[1], "check": r["check"]["status"], "check_items": r["check"].get("items", []),
               "validate_animation": r["validate_animation"]["status"], "parity": r["parity"]["status"],
               "parity_max_px": round(max(r["parity"]["pos_px"], r["parity"]["corner_px"]), 6),
               "viewer_playback": viewer.get(key, {}).get("status", "NOT_TESTED"),
               "viewer_took_focus": viewer.get(key, {}).get("focus_taken_launches")}
        for k in "AB":
            rv = reviews[k].get(key)
            row[f"review_{k}"] = rv["verdict"] if rv else "NOT_TESTED"
            row[f"review_{k}_defects"] = [f"{d.get('where')}：{d.get('what')}" for d in (rv or {}).get("defects", [])]
        r2 = next((x for x in (load(ACC / "viewer_r2" / "viewer_evidence_r2.json") or {}).get("segments", [])
                   if (x.get("character"), x.get("animation")) == key), None)
        if r2:  # 今天重新擷取的段落：Viewer 結果與審查結論都以第二輪為準
            row.update(viewer_playback=r2.get("status", "NOT_TESTED"), viewer_capture="隔離桌面、軟體 OpenGL（第二輪）",
                       viewer_took_focus=not r2.get("checks", {}).get("user_foreground_untouched", True))
            for k in "AB":
                rr = next((x for x in (load(ACC / "art" / f"rereview_{k}.json") or [])
                           if (x.get("character"), x.get("animation")) == key), None)
                row[f"review_{k}_first_round"] = row[f"review_{k}"]
                row[f"review_{k}"] = rr["verdict"] if rr else "NOT_TESTED"
                row[f"review_{k}_defects"] = [f"{d.get('where')}：{d.get('what')}" for d in (rr or {}).get("defects", [])]
        elif list(key) in STALE:
            row.update(viewer_playback="NOT_TESTED", viewer_took_focus=None, review_A_previous=row["review_A"],
                       review_B_previous=row["review_B"], review_A="NOT_TESTED", review_B="NOT_TESTED",
                       note="這段動畫在 Viewer 擷取與美術審查之後改過；check／一致性以角色資料夾 evidence/ 的檔案為準，審查結論是改之前的")
        rows.append(row)
    return {"code": (fv or {}).get("code"), "rows": rows}


def write_release_gate(path):
    """RELEASE_GATE.md 的表由 gates.json 產生，兩者不會不一致。"""
    gates = json.loads((ACC / "gates.json").read_text(encoding="utf-8"))
    count = {s: sum(g["status"] == s for g in gates["gates"]) for s in ("PASS", "FAIL", "BLOCKED", "NOT_TESTED")}
    table = "".join(f"| {g['id']} | {g['name']} | {g['status']} | {g['detail']} | {g['evidence']} |\n" for g in gates["gates"])
    Path(path).write_text(clean(
        f"# Character-to-Spine v{gates['version']} Release Gate\n\n日期：{gates['date']}　發布狀態：**{gates['release_status']}**"
        f"　受測 commit：{gates.get('release_commit', '未記錄')}\n\n"
        + "　".join(f"{k} {v}" for k, v in count.items()) + f"\n\n{gates['note']}\n\n| # | Gate | 狀態 | 說明 | 證據 |\n|---|---|---|---|---|\n"
        + table + "\n" + (ACC / "RELEASE_GATE_notes.md").read_text(encoding="utf-8")), encoding="utf-8")


def source(commit, dst):
    """Source/：git archive 展開（openspec/ 已在版控內），附 COMMIT.txt。"""
    tar = subprocess.run(["git", "-C", str(ROOT), "archive", commit], capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        t.extractall(dst, filter="data")
    (dst / "COMMIT.txt").write_text(commit + "\n", encoding="utf-8")


def write_sums(out):
    """最後一步：SHA256SUMS.txt 涵蓋資料夾內所有檔案；回傳 (檔案, 含開發機路徑的文字檔)。"""
    files = sorted(p for p in out.rglob("*") if p.is_file())
    leaks = [str(p.relative_to(out)) for p in files if p.suffix.lower() in TEXT and "Source" not in p.relative_to(out).parts[:1]
             and re.search(r"C:[\\/]+(Users|Project)", p.read_text(encoding="utf-8", errors="replace"))]
    (out / "SHA256SUMS.txt").write_text("".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out).as_posix()}\n" for p in files), encoding="utf-8")
    return files, leaks


HA_NAME = "Character-to-Spine-v1.5.1-Human-Acceptance"
HA_GROUPS = ("Interview", "Additional", "Regression", "Unseen-Test")
SAFETY = ("test_project_lock.py", "test_transaction_scope.py", "test_partial_repair.py", "test_resume.py", "test_generate_cancel.py")
# 每個角色要交的項目：(報告上的名稱, 交付位置, 角色工作目錄裡的來源，依序取第一個存在的)。有 * 的來源把符合的檔案都放進交付資料夾。
# review/ 由角色線產生（tasks 7.4：修復前分層、三種底色的部件檢視、爆炸圖、缺陷標記圖、補圖範圍圖、合成預覽）。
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
ACC_AREAS = {"Layer-Quality": ("layer_quality", "art/purity_calibration.md"),
             "Animation-Quality": ("art",),
             "Performance": ("performance",),
             "Viewer-Evidence": ("viewer/viewer_evidence.md", "viewer/viewer_evidence.json", "viewer/before_after.json",
                                 "viewer_r2/viewer_evidence_r2.md", "viewer_r2/viewer_evidence_r2.json"),
             "UI": ("ui",),
             "Regression": ("restore", "release")}
FORMAT_EXT = {"GIF": ".gif"}  # shortcut: Pillow 解不了 MP4，MP4 預覽會被判為無法解碼；交付出現 MP4 時改用 cv2 解碼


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


def sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def preflight(commit, out):
    """組裝前的檢查：回傳問題清單，有問題就什麼都不輸出。commit 是完整的 release commit。"""
    if out.exists():
        return [f"{out.name} 已存在：不覆蓋既有交付"]
    problems = []
    run = ROOT / "output" / "test_runs" / f"v1.5.1_release_{commit[:7]}.json"
    if not run.is_file():
        problems.append(f"找不到 release commit 的整輪回歸結果 output/test_runs/{run.name}")
    else:
        batches = json.loads(run.read_text(encoding="utf-8")).get("batches", {})
        problems += [f"資料安全測試 tests/{f} 沒有通過（{batches.get(f'tests/{f}', {}).get('status', '沒有執行')}）"
                     for f in SAFETY if batches.get(f"tests/{f}", {}).get("status") != "passed"]
        problems += [f"還原相關測試失敗：{t}" for b in batches.values() for t in b.get("failed", []) if "restore" in t.lower()]
    build = json.loads((OUT151 / "assistant_build.json").read_text(encoding="utf-8")) if (OUT151 / "assistant_build.json").is_file() else {}
    if build.get("commit") != commit:
        problems.append(f"安裝包的建置 commit {build.get('commit')} 不是 release commit {commit}")
    for key in ("setup", "portable", "skill"):
        rec = build.get(key) or {}
        f = OUT151 / rec.get("file", f"<assistant_build.json 沒有 {key}>")
        if not f.is_file() or sha256(f) != rec.get("sha256"):
            problems.append(f"{f.name} 不存在或雜湊與 assistant_build.json 不符")
    gates = json.loads((ACC / "gates.json").read_text(encoding="utf-8")) if (ACC / "gates.json").is_file() else {}
    tested = str(gates.get("release_commit", ""))
    if len(tested) < 7 or not commit.startswith(tested):
        problems.append(f"gates.json 的受測 commit「{tested}」不是 release commit {commit}")
    return problems


def ha_character(wd, dst):
    """一個角色的交付；回傳 (缺的項目, 不合格的動畫預覽)。"""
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
            ("官方 Viewer 擷取", "skeleton-viewer", viewer_captures(name))):
        ok = 0
        for anim, f, fname in found:
            if f.suffix.lower() != ".png" and (why := preview_problem(f, seconds.get(anim))):
                rejected.append(f"{label} {f.name}：{why}")
                continue
            ok += f.suffix.lower() != ".png"
            put(f, dst / "previews" / folder / (anim if folder == "skeleton-viewer" else "") / fname)
        if not ok:
            lacking.append(f"{label}（動畫）")
    return lacking, rejected


def human_acceptance(commit, out):
    """組出不壓縮的人工驗收交付資料夾；回傳摘要。前置檢查不過就 SystemExit，不輸出任何東西。"""
    if problems := preflight(commit, out):
        raise SystemExit("不組裝 human-acceptance 交付：\n" + "\n".join(f"  - {p}" for p in problems))
    build = json.loads((OUT151 / "assistant_build.json").read_text(encoding="utf-8"))
    put(OUT151 / build["setup"]["file"], out / "APP" / build["setup"]["file"])
    put(OUT151 / "assistant_build.json", out / "APP" / "assistant_build.json")
    with zipfile.ZipFile(OUT151 / build["portable"]["file"]) as z:  # 只解開，不壓縮
        top = z.namelist()[0].split("/")[0]
        z.extractall(out / "APP")
    (out / "APP" / top).rename(out / "APP" / "Portable")
    with zipfile.ZipFile(OUT151 / build["skill"]["file"]) as z:
        z.extractall(out / "Skills")  # zip 內頂層就是 character-to-spine/
    rows = []
    for group in HA_GROUPS:
        base = OUT151 / "characters" / group
        names = sorted(p.name for p in base.iterdir() if p.is_dir()) if base.is_dir() else []
        rows += [(group, n, *ha_character(base / n, out / "Characters" / group / n)) for n in names]
        if not names:
            rows.append((group, "（沒有角色）", ["整組"], []))
    acc_missing = []
    for area, rels in ACC_AREAS.items():
        for rel in rels:
            if not put(ACC / rel, out / "Acceptance" / area / Path(rel).name):
                acc_missing.append(f"Acceptance/{area}：docs/acceptance/v1.5.1_final/{rel}")
    (out / "Acceptance" / "Animation-Quality").mkdir(parents=True, exist_ok=True)
    (out / "Acceptance" / "Animation-Quality" / "qa_matrix.json").write_text(clean(json.dumps(qa_matrix(), ensure_ascii=False, indent=1)), encoding="utf-8")
    put(ROOT / "output" / "test_runs" / f"v1.5.1_release_{commit[:7]}.json", out / "Acceptance" / "Regression" / f"v1.5.1_release_{commit[:7]}.json")
    source(commit, out / "Source")
    if not (out / "Source" / "openspec").is_dir():
        acc_missing.append(f"Source/openspec：release commit {commit[:7]} 沒有 openspec/")
    put(ACC / "README_release.md", out / "README.md") or acc_missing.append("README.md：docs/acceptance/v1.5.1_final/README_release.md")
    for f in ("CHANGELOG.md", "LICENSES.md"):  # 取自 Source/，與 release commit 相同
        put(out / "Source" / f, out / f)
    write_release_gate(out / "RELEASE_GATE.md")
    report = [f"# Character-to-Spine v1.5.1 人工驗收交付清單\n\nrelease commit：{commit}\n",
              "Python 模擬預覽在各角色的 `previews/python-simulation/`，官方 Skeleton Viewer 擷取在 `previews/skeleton-viewer/`。"
              "「缺」是交付時沒有這個項目，沒有放替代檔；不合格的動畫預覽沒有放進交付。\n",
              "## 角色資產\n", "| 分組 | 角色 | 缺 | 不合格的動畫預覽 |", "|---|---|---|---|"]
    report += [f"| {g} | {n} | {'、'.join(lack) or '無'} | {'；'.join(bad) or '無'} |" for g, n, lack, bad in rows]
    report += ["\n## 驗收資料缺少\n"] + [f"- {m}" for m in acc_missing or ["無"]]
    if (ACC / "ACCEPTANCE_REPORT.md").is_file():
        report += ["\n---\n", (ACC / "ACCEPTANCE_REPORT.md").read_text(encoding="utf-8")]
    (out / "ACCEPTANCE_REPORT.md").write_text(clean("\n".join(report) + "\n"), encoding="utf-8")
    # PyInstaller 執行期自帶的 _internal/base_library.zip 是程式本身，不是交付的壓縮包
    zips = [str(p.relative_to(out)) for p in out.rglob("*.zip") if "_internal" not in p.relative_to(out).parts]
    if zips:
        raise SystemExit(f"交付資料夾裡有 .zip（版面規定不壓縮）：{zips}")
    files, leaks = write_sums(out)
    return {"out": str(out), "commit": commit, "files": len(files), "characters": [{"group": g, "name": n, "lacking": lack, "rejected_previews": bad}
            for g, n, lack, bad in rows], "acceptance_missing": acc_missing, "text_files_with_dev_paths": leaks}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--art", default=r"C:\Project\char_spine\art_work")
    ap.add_argument("--layout", choices=("rc", "human-acceptance"), default="rc")
    ap.add_argument("--name", help="輸出資料夾名稱（預設依版面）")
    ap.add_argument("--commit", default="HEAD", help="Source/ 要放的 commit（與安裝檔相同的 release commit）")
    ap.add_argument("--zip", help="另外壓成這個檔名的 zip，放在資料夾旁（只有 rc 版面）")
    a = ap.parse_args()
    if a.layout == "human-acceptance":
        if a.zip:
            ap.error("human-acceptance 版面不壓縮")
        commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", a.commit], capture_output=True, text=True, check=True).stdout.strip()
        print(json.dumps(human_acceptance(commit, OUT151 / (a.name or HA_NAME)), ensure_ascii=False, indent=1))
        return
    art, out = Path(a.art), OUT151 / (a.name or "Character-to-Spine-v1.5.1-RC")
    if out.exists():
        shutil.rmtree(out)
    for f in ("Character-to-Spine-Assistant-v1.5.1-Setup.exe", "Character-to-Spine-Assistant-v1.5.1-Portable.zip", "assistant_build.json"):
        put(OUT151 / f, out / "APP" / f)
    put(OUT151 / "character-to-spine-v1.5.1.zip", out / "Skills" / "character-to-spine-v1.5.1.zip")
    for doc in ("Architecture", "User-Guide", "Visual-Report"):
        put(OUT151 / "Documentation" / f"Character-to-Spine-v1.5.1-{doc}.pdf", out / "Documentation" / f"Character-to-Spine-v1.5.1-{doc}.pdf")
    for group, names in GROUPS.items():
        for name in names:
            character(group, name, out, art)
    acc = out / "Acceptance"
    for f in ("ACCEPTANCE_REPORT.md", "gates.json", "openspec_verify.md", "ponytail_review.md", "ponytail_review_release.md", "code_review.md", "audit.md", "cleanup.md"):
        put(ACC / f, acc / f)
    write_release_gate(acc / "RELEASE_GATE.md")
    (acc / "qa_matrix.json").write_text(clean(json.dumps(qa_matrix(), ensure_ascii=False, indent=1)), encoding="utf-8")
    put(ROOT / "openspec" / "changes" / "skill-v1-5-1-full-optimization", acc / "OpenSpec")  # openspec/ 不在版控內，Source 裡沒有
    put(ACC / "performance", acc / "Performance")
    put(ACC / "art", acc / "Art")
    for f in ("acceptance.md", "acceptance.json"):
        put(ACC / "ui" / f, acc / "UI" / f)
    for f in sorted((ACC / "release").glob("clean_install*.*")):
        put(f, acc / "Install" / f.name)
    put(ACC / "restore" / "restore_report.md", acc / "Restore" / "restore_report.md")
    put(ACC / "restore" / "restore_report.json", acc / "Restore" / "restore_report.json")
    for f in ("viewer_evidence_r2.md", "viewer_evidence_r2.json"):
        if (ACC / "viewer_r2" / f).exists():
            put(ACC / "viewer_r2" / f, acc / "Viewer-Evidence" / f)
    for f in ("viewer_evidence.md", "viewer_evidence.json", "before_after.json"):
        put(ACC / "viewer" / f, acc / "Viewer-Evidence" / f)
    for run in sorted([*(ROOT / "output" / "test_runs").glob("v1.5.1_final_*.json"), *(ROOT / "output" / "test_runs").glob("v1.5.1_release_*.json")]):
        put(run, acc / "Tests" / run.name)
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", a.commit], capture_output=True, text=True, check=True).stdout.strip()
    source(commit, out / "Source")
    put(ACC / "README_release.md", out / "README.md")
    for f in ("CHANGELOG.md", "LICENSES.md"):
        put(ROOT / f, out / f)

    files, leaks = write_sums(out)
    if a.zip:
        shutil.make_archive(str(OUT151 / a.zip.removesuffix(".zip")), "zip", OUT151, a.name)
    print(json.dumps({"out": str(out), "commit": commit, "files": len(files), "mb": round(sum(p.stat().st_size for p in files) / 1e6, 1),
                      "missing": missing, "text_files_with_dev_paths": leaks}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
