"""組出 v1.5.1 的發布版資料夾（不壓縮）：APP、Skills、Documentation、Characters、Acceptance、Source 與根目錄文件。

    python scripts/release/assemble_v151.py [--art C:\\Project\\char_spine\\art_work] [--name Character-to-Spine-v1.5.1-RC]

每個檔案都複製自實際輸出或證據；不存在的來源會列在結尾的「缺少」清單，不放替代檔。
文字檔裡開發機的絕對路徑改成 <開發機>、使用者家目錄改成 <使用者資料夾>；結尾掃描整個資料夾並寫出 SHA256SUMS.txt。
重跑會先刪掉上一次組出的同名資料夾（只有這支腳本寫它）。
"""
import argparse
import hashlib
import io
import json
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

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


def character(group, name, out, art):
    wd, dst = OUT151 / "characters" / group / name, out / "Characters" / group / name
    put(wd / "deliver", dst)  # spine/、layers/、preview/、原圖、總覽圖、驗收摘要.md
    for rel in DATA:
        if (wd / rel).exists():
            put(wd / rel, dst / "data" / Path(rel).name)
    if (wd / "source_rgba.png").exists():
        put(wd / "source_rgba.png", dst / "data" / "source_rgba.png")
    for anim in sorted(p.name for p in (ACC / "viewer" / name).iterdir() if p.is_dir()) if (ACC / "viewer" / name).is_dir() else []:
        v, e, r2 = ACC / "viewer" / name / anim, dst / "evidence" / anim, ACC / "viewer_r2" / name / anim
        if r2.is_dir():  # 今天改過並在隔離桌面重新擷取的段落：只放新的擷取，舊的不代表現在的成果
            for f in sorted(p for p in r2.iterdir() if p.suffix.lower() in (".png", ".gif") and not p.name.startswith("frame_")):
                put(f, e / ("viewer_r2_" + f.name))
            continue_old = False
        else:
            continue_old = [name, anim] not in STALE
        for f in ("contact_sheet.png", "zoom_upper_2x.png", f"{anim}_viewer_capture_loop.gif", "before_after_v150_viewer.png"):
            if (v / f).exists() and continue_old:
                put(v / f, e / ("viewer_" + f if not f.startswith(anim) else f))
        r = art / "final" / name / anim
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--art", default=r"C:\Project\char_spine\art_work")
    ap.add_argument("--name", default="Character-to-Spine-v1.5.1-RC")
    ap.add_argument("--commit", default="HEAD", help="Source/ 要放的 commit（與安裝檔相同的 release commit）")
    ap.add_argument("--zip", help="另外壓成這個檔名的 zip，放在資料夾旁")
    a = ap.parse_args()
    art, out = Path(a.art), OUT151 / a.name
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
    gates = json.loads((ACC / "gates.json").read_text(encoding="utf-8"))  # RELEASE_GATE.md 的表由 gates.json 產生，兩者不會不一致
    count = {s: sum(g["status"] == s for g in gates["gates"]) for s in ("PASS", "FAIL", "BLOCKED", "NOT_TESTED")}
    table = "".join(f"| {g['id']} | {g['name']} | {g['status']} | {g['detail']} | {g['evidence']} |\n" for g in gates["gates"])
    (acc / "RELEASE_GATE.md").write_text(clean(
        f"# Character-to-Spine v{gates['version']} Release Gate\n\n日期：{gates['date']}　發布狀態：**{gates['release_status']}**\n\n"
        + "　".join(f"{k} {v}" for k, v in count.items()) + f"\n\n{gates['note']}\n\n| # | Gate | 狀態 | 說明 | 證據 |\n|---|---|---|---|---|\n"
        + table + "\n" + (ACC / "RELEASE_GATE_notes.md").read_text(encoding="utf-8")), encoding="utf-8")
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
    tar = subprocess.run(["git", "-C", str(ROOT), "archive", a.commit], capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        t.extractall(out / "Source", filter="data")
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", a.commit], capture_output=True, text=True, check=True).stdout.strip()
    (out / "Source" / "COMMIT.txt").write_text(commit + "\n", encoding="utf-8")
    put(ACC / "README_release.md", out / "README.md")
    for f in ("CHANGELOG.md", "LICENSES.md"):
        put(ROOT / f, out / f)

    files = sorted(p for p in out.rglob("*") if p.is_file())
    leaks = [str(p.relative_to(out)) for p in files if p.suffix.lower() in TEXT and "Source" not in p.relative_to(out).parts[:1]
             and re.search(r"C:[\\/]+(Users|Project)", p.read_text(encoding="utf-8", errors="replace"))]
    (out / "SHA256SUMS.txt").write_text("".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out).as_posix()}\n" for p in files), encoding="utf-8")
    size = sum(p.stat().st_size for p in files)
    if a.zip:
        shutil.make_archive(str(OUT151 / a.zip.removesuffix(".zip")), "zip", OUT151, a.name)
    print(json.dumps({"out": str(out), "commit": commit, "files": len(files), "mb": round(size / 1e6, 1),
                      "missing": missing, "text_files_with_dev_paths": leaks}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
