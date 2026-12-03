"""組出 v1.5.2 的兩個不壓縮交付資料夾（tasks 10.1a、spec release-channels）：

    python scripts/release/assemble_v152.py --commit <release commit> [--characters output/v1.5.2/characters]

- Character-to-Spine-v1.5.2-Developer-Master/：Source（git archive）、OpenSpec、Build、Tests、Security-Reports、Acceptance、
  Characters/{Interview,Additional,Regression}、Documentation（PDF 與原稿）、Interview-Presentation（pptx 與 pdf，取自 docs/v1.5.2，缺就列在 README）、
  README.md、RELEASE_GATE.md（由 gates.json 產生）、BUILD_MANIFEST.json、SHA256SUMS.txt；前置檢查不過時 APP 放在 APP-Internal/ 並附 LIMITATIONS.md。
- Character-to-Spine-v1.5.2-PoC/：APP（Setup、Portable/ 內含 c2s.exe）、Skills/character-to-spine、Documentation（User-Guide、
  Architecture）、Licenses、README.md、CHANGELOG.md、THIRD_PARTY_NOTICES、SHA256SUMS.txt。

來源（相對專案根）：output/v1.5.2/build/Build-Manifest.json（建置紀錄：commit 與 setup／portable／skill 的檔名與 SHA-256，
格式同 v1.5.1 的 assistant_build.json；portable／skill 可以是 .zip 或資料夾）、output/test_runs/v1.5.2_release_<commit 前 7 碼>.json、
docs/acceptance/v1.5.2/（gates.json 決定發布狀態、security/findings.json）、docs/v1.5.2/（三份 PDF 與 Markdown 原稿）。
官方 Viewer 擷取從 docs/acceptance/v1.5.2/viewer/<角色>/<動畫>/ 讀（沿用 v1.5.1 的 viewer_captures）。

APP 進 PoC 的條件：受測 commit 一致（建置、Gate、回歸）、資料安全測試通過、發布包稽核（audit_package.audit）命中 0、
security/findings.json 沒有未解決的 Critical／High、PoC 內容掃描乾淨。任一不過，PoC 不含 APP 與 Skill，原因寫進兩個 README。
目的地任一已存在就停，什麼都不寫。共用函式取自 assemble_v151（put、source、write_sums、ha_character）。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

import assemble_v151 as v151
from audit_package import PEM, _machine_markers

ROOT = v151.ROOT
OUT = ROOT / "output" / "v1.5.2"
ACC = ROOT / "docs" / "acceptance" / "v1.5.2"
DOCS = ROOT / "docs" / "v1.5.2"
DM_NAME = "Character-to-Spine-v1.5.2-Developer-Master"
POC_NAME = "Character-to-Spine-v1.5.2-PoC"
DOCS_PDF = ("Architecture", "User-Guide", "Visual-Report")
POC_DOCS = ("Architecture", "User-Guide")
PRESENTATION = ("Interview-Presentation.pptx", "Interview-Presentation.pdf")
STATUSES = ("PoC Completed", "PoC RC")
RESOLVED = {"fixed", "verified", "closed"}
INTERVIEW = set(v151.GROUPS["Interview"])
INTERNAL = re.compile(r"ACCEPTANCE_REPORT|RELEASE_GATE|gates\.json|findings\.json|code_review|ponytail_review|openspec_|crosscheck|SECURITY_",
                      re.I)
DEV_PATH = re.compile(rb"[A-Za-z]:[\\/]+(?:Users|Project)[\\/]+[A-Za-z0-9_.-]")


def _load(p):
    return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).is_file() else None


def _stage(rec, dst, label):
    """把建置紀錄裡的一個項目（.zip 解開、資料夾照搬、單檔複製）放到 dst；回傳問題清單。"""
    src = OUT / (rec or {}).get("file", f"<Build-Manifest 沒有 {label}>")
    if not src.exists():
        return [f"建置紀錄的 {label} 不存在：{src.name}"]
    if src.is_file() and v151.sha256(src) != rec.get("sha256"):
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
        return ["找不到 output/v1.5.2/build/Build-Manifest.json：沒有可交付的安裝檔"]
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
    run = _load(ROOT / "output" / "test_runs" / f"v1.5.2_release_{commit[:7]}.json")
    if run is None:
        problems.append(f"找不到 release commit 的整輪回歸結果 output/test_runs/v1.5.2_release_{commit[:7]}.json")
    else:
        batches = run.get("batches", {})
        problems += [f"資料安全測試 tests/{f} 沒有通過（{batches.get(f'tests/{f}', {}).get('status', '沒有執行')}）"
                     for f in v151.SAFETY if batches.get(f"tests/{f}", {}).get("status") != "passed"]
    tested = str((_load(ACC / "gates.json") or {}).get("release_commit", ""))
    if len(tested) < 7 or not commit.startswith(tested):
        problems.append(f"gates.json 的受測 commit「{tested}」不是 release commit {commit}")
    findings = _load(ACC / "security" / "findings.json")
    if findings is None:
        problems.append("找不到 docs/acceptance/v1.5.2/security/findings.json")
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
            text = f.suffix.lower() in v151.TEXT
            why = ("私鑰樣式" if PEM.search(data)
                   else "開發機路徑" if (DEV_PATH.search(data) if text else any(m.search(data) for m in machine))
                   else "使用者名稱" if f.suffix.lower() in v151.TEXT and home and home in data else "")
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
    return (f"# Character-to-Spine v1.5.2 Release Gate\n\n發布狀態：**{status}**　release commit：{commit}\n\n"
            f"| 編號 | Gate | 結果 | 說明 | 證據 |\n|---|---|---|---|---|\n{rows}")


def _readme(kind, commit, status, problems, app_in_poc, no_slides=()):
    lines = [f"# Character-to-Spine v1.5.2 {kind}", "", f"發布狀態：**{status}**　release commit：{commit}", "",
             "這是內部概念驗證（PoC），沒有取得 Spine 商業散布授權；Spine Skeleton Viewer 與 Runtime 由使用者自行取得，本包不散布。", ""]
    if kind == "PoC":
        lines += ["內容：`APP/`（安裝程式與免安裝版，`c2s.exe` 在 `APP/Portable/` 內）、`Skills/character-to-spine/`、`Documentation/`、`Licenses/`。"
                  if app_in_poc else "這一版沒有附 APP 與 Skill：前置檢查沒有通過，原因見 Developer Master 的 README。", "",
                  "核心程式編譯成原生模組，只提高逆向分析的成本，不能防止逆向；安裝檔沒有程式碼簽章。", ""]
    else:
        lines += ["內容：Source、OpenSpec、Build、Tests、Characters（Interview／Additional／Regression）、Acceptance、Security-Reports、"
                  "Documentation、Interview-Presentation、RELEASE_GATE.md、BUILD_MANIFEST.json。", ""]
        if no_slides:
            lines += ["缺少的面試簡報（docs/v1.5.2）：" + "、".join(no_slides), ""]
        lines += ["## 前置檢查", ""] + ([f"- {p}" for p in problems] or ["全部通過，APP 已放進 PoC。"])
        if problems:
            lines += ["", "APP 沒有放進 PoC；若有建置，放在 `APP-Internal/`，限制見 `APP-Internal/LIMITATIONS.md`。"]
    return "\n".join(lines) + "\n"


def assemble(commit, characters, audit=None):
    """產生兩個資料夾；回傳摘要。目的地已存在就 SystemExit，什麼都不寫。audit 預設為 audit_package.audit（延遲匯入）。"""
    dm, poc = OUT / DM_NAME, OUT / POC_NAME
    if existing := [p.name for p in (dm, poc) if p.exists()]:
        raise SystemExit(f"{'、'.join(existing)} 已存在：不覆蓋既有交付")
    if audit is None:
        from audit_package import audit  # C2 線的發布包稽核；只有實際組裝時才需要
    v151.ACC, v151.STALE = ACC, []  # ha_character 的 Viewer 擷取改讀 v1.5.2 的證據
    v151.missing.clear()

    build = _manifest()
    app = dm / "APP-Internal"
    problems = stage_app(build, app) + checks(commit, build)
    if app.is_dir():
        r = audit(app)
        problems += [f"發布包稽核命中：{h.get('path')}（{h.get('category', h.get('detail', ''))}）" for h in r.get("findings", r.get("hits", []))]
        problems += [f"PoC 不得含{h['why']}：{h['path']}" for h in poc_scan(app)]

    # Developer Master
    v151.source(commit, dm / "Source")
    v151.put(dm / "Source" / "openspec", dm / "OpenSpec")
    v151.put(OUT / "build", dm / "Build")
    for z in (dm / "Build").glob("*.zip"):  # 可攜版已解開放在 APP 底下；交付資料夾不放壓縮包
        z.unlink()
    v151.put(ROOT / "output" / "test_runs" / f"v1.5.2_release_{commit[:7]}.json", dm / "Tests" / f"v1.5.2_release_{commit[:7]}.json")
    v151.put(ACC / "security", dm / "Security-Reports")
    for p in sorted(ACC.iterdir()) if ACC.is_dir() else []:
        if p.name != "security":
            v151.put(p, dm / "Acceptance" / p.name)
    chars = []
    for group in sorted(p for p in Path(characters).iterdir() if p.is_dir()) if Path(characters).is_dir() else []:
        for wd in sorted(p for p in group.iterdir() if p.is_dir()):
            lacking, rejected = v151.ha_character(wd, dm / "Characters" / group.name / wd.name)
            chars.append({"group": group.name, "name": wd.name, "lacking": lacking, "rejected_previews": rejected})
    for n in DOCS_PDF:
        v151.put(DOCS / f"{n}.pdf", dm / "Documentation" / f"{n}.pdf")
    no_slides = [n for n in PRESENTATION if not v151.put(DOCS / n, dm / "Interview-Presentation" / n)]
    for p in sorted(DOCS.iterdir()) if DOCS.is_dir() else []:
        if p.suffix.lower() != ".pdf" and p.name not in PRESENTATION:
            v151.put(p, dm / "Documentation" / "source" / p.name)

    # PoC
    poc.mkdir(parents=True)
    for n in POC_DOCS:  # 有公開版（<名稱>-Public.pdf）就放公開版：開發者版含模組與路徑，只在 Developer Master
        public = DOCS / f"{n}-Public.pdf"
        v151.put(public if public.is_file() else DOCS / f"{n}.pdf", poc / "Documentation" / f"{n}.pdf")
    v151.put(dm / "Source" / "LICENSES.md", poc / "Licenses" / "LICENSES.md")
    v151.put(dm / "Source" / "packaging" / "licenses", poc / "Licenses" / "packaging")
    v151.put(dm / "Source" / "CHANGELOG.md", poc / "CHANGELOG.md")
    notices = sorted((dm / "Source").glob("THIRD_PARTY_NOTICES*"))
    if notices:
        v151.put(notices[0], poc / notices[0].name)
    else:
        problems.append("release commit 沒有 THIRD_PARTY_NOTICES")
    if leftovers := poc_scan(poc):  # 文件、授權等也不得帶禁止內容
        problems += [f"PoC 不得含{h['why']}：{h['path']}" for h in leftovers]
    app_in_poc = not problems and app.is_dir()
    if app_in_poc:
        for sub in ("APP", "Skills"):
            shutil.move(str(app / sub), str(poc / sub))
        shutil.rmtree(app)
    elif app.is_dir():
        (app / "LIMITATIONS.md").write_text("# 內部建置的限制\n\n這份 APP 沒有通過 PoC 的前置檢查，只供內部使用，不得對外提供：\n\n"
                                            + "\n".join(f"- {p}" for p in problems) + "\n", encoding="utf-8")
    if leftovers:
        shutil.rmtree(poc)  # 這次才建立的資料夾；帶禁止內容的 PoC 不留

    gate_status = (_load(ACC / "gates.json") or {}).get("release_status")
    status = gate_status if gate_status in STATUSES and app_in_poc else "PoC RC"
    (dm / "README.md").write_text(v151.clean(_readme("Developer Master", commit, status, problems, app_in_poc, no_slides)), encoding="utf-8")
    if poc.is_dir():
        (poc / "README.md").write_text(_readme("PoC", commit, status, problems, app_in_poc), encoding="utf-8")
    if gate_md := release_gate_md(commit, status):
        (dm / "RELEASE_GATE.md").write_text(v151.clean(gate_md), encoding="utf-8")
    summary = {"version": "1.5.2", "release_commit": commit, "release_status": status, "app_in_poc": app_in_poc,
               "problems": problems, "characters": chars, "missing_sources": list(v151.missing), "missing_presentation": no_slides, "build": build}
    (dm / "BUILD_MANIFEST.json").write_text(v151.clean(json.dumps(summary, ensure_ascii=False, indent=1)), encoding="utf-8")
    if zips := [f"{d.name}/{z}" for d in (dm, poc) if d.is_dir() for z in _zips(d)]:
        raise SystemExit(f"交付資料夾裡有 .zip（版面規定不壓縮）：{zips}")
    for d in (dm, poc):
        if d.is_dir():
            files, leaks = v151.write_sums(d)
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
