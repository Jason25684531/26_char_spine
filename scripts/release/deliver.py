"""一次更新並核對三份交付物（PoC、Developer-Master、Interview-Final），讓它們全部來自同一個 commit 與同一次建置。
交付標籤與資料夾名稱取自 assemble.LABEL。

在專案根目錄執行：
    .venv\\Scripts\\python.exe scripts\\release\\deliver.py --build <build_assistant.py 的輸出資料夾> --commit <commit> [--check]

做法：先在 output/work/ 的暫存資料夾用既有的組裝函式重新組出三份交付物（assemble.assemble 組 PoC 與
Developer-Master，interview_final.build 組 Interview-Final），再和 output/<LABEL>/ 的現有交付物比對。
- 建置輸出資料夾要有 Build-Manifest.json、Setup.exe、Portable.zip（build_assistant.py 的輸出）；Skill 取 commit 裡的
  skills/character-to-spine（與 build_skill.py 同一份）；Source 由 git archive 取得；角色、驗收證據、文件取專案現行檔案。
- --check：只核對、不寫入交付物。列出版本標記（各處的 commit 與 Skill 版本）、SHA256SUMS.txt、三份交付物之間
  同一來源的檔案、與這次該交付內容的差異；有不一致就以 1 結束。
- 不加 --check：組裝的前置檢查（建置 commit、回歸結果、gates.json、安全報告、發布包稽核）沒過就不寫入。
  有程式正從交付資料夾執行、或現有交付資料夾裡有不在它 SHA256SUMS.txt 的檔案時停下並列出，不刪任何檔。被換掉的舊 APP 存到 output/work/delivery_prev_<舊 commit>/APP，
  已存在就不覆蓋。
輸出一律 UTF-8，不依賴主控台編碼。
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import assemble as asm  # noqa: E402
import interview_final  # noqa: E402

ROOT = asm.ROOT
OUT = asm.OUT
WORK = ROOT / "output" / "work"
CHARS = OUT / "characters"
NAMES = (asm.POC_NAME, asm.DM_NAME, "Interview-Final")
SUMS = "SHA256SUMS.txt"
SKILL = "Skills/character-to-spine"
# 兩份交付物裡來自同一來源、內容必須相同的位置（相對 output/<LABEL>）
PAIRS = ((f"{NAMES[0]}/{SKILL}", f"{NAMES[1]}/Build/skill/character-to-spine"),
         (f"{NAMES[0]}/CHANGELOG.md", f"{NAMES[1]}/Source/CHANGELOG.md"),
         (f"{NAMES[1]}/Interview-Presentation", f"{NAMES[2]}/Presentation"))


def tree(d):
    d = Path(d)
    return {p.relative_to(d).as_posix(): asm.sha256(p) for p in sorted(d.rglob("*")) if p.is_file()}


def _cap(lines, n=8):
    return lines[:n] + ([f"……另 {len(lines) - n} 項"] if len(lines) > n else [])


def listed_sums(d):
    """{相對路徑: 雜湊}：資料夾的 SHA256SUMS.txt 與使用者附加的 SHA256SUMS-extras.txt 列的檔案。"""
    listed = {}
    for name in (SUMS, asm.EXTRAS_SUMS):
        for line in (Path(d) / name).read_text(encoding="utf-8").splitlines() if (Path(d) / name).is_file() else []:
            h, rel = line.split(None, 1)
            listed[rel.lstrip("*")] = h.lower()
    return listed


def unknown_files(out):
    """現有交付資料夾裡不在雜湊清單、也不在附加資料夾（out/PoC-extras）的檔案：組裝不會產生，是有人自己放的。"""
    found = []
    for n in NAMES:
        d, extras = Path(out) / n, Path(out) / asm.EXTRAS.name
        known = listed_sums(d)
        for p in sorted(d.rglob("*")):
            rel = p.relative_to(d).as_posix()
            if p.is_file() and rel not in (SUMS, asm.EXTRAS_SUMS) and rel not in known and not (n == NAMES[0] and (extras / rel).is_file()):
                found.append(f"{n}/{rel}")
    return found


def sums_problems(d):
    listed = listed_sums(d)
    if not listed:
        return ["沒有 SHA256SUMS.txt"]
    actual = tree(d)
    actual.pop(SUMS, None), actual.pop(asm.EXTRAS_SUMS, None)
    return ((["SHA256SUMS.txt 把自己列進清單"] if listed.keys() & {SUMS, asm.EXTRAS_SUMS} else [])
            + _cap([f"雜湊不符：{k}" for k in sorted(listed.keys() & actual.keys()) if listed[k] != actual[k]])
            + _cap([f"清單有但檔案不存在：{k}" for k in sorted(listed.keys() - actual.keys() - {SUMS, asm.EXTRAS_SUMS})])
            + _cap([f"沒列進清單：{k}" for k in sorted(actual.keys() - listed.keys())]))


def diff(expected, actual):
    """和這次該交付的內容比，按前兩層資料夾彙總。"""
    e, a = tree(expected), tree(actual)
    e.pop(SUMS, None), a.pop(SUMS, None)
    groups = {}
    for k in sorted(e.keys() | a.keys()):
        if e.get(k) != a.get(k):
            kind = "缺少" if k not in a else "多出" if k not in e else "內容不同"
            groups.setdefault("/".join(k.split("/")[:2]), []).append((kind, k))
    return [f"{g}：{len(rows)} 個檔與這次該交付的不同（"
            + "、".join(f"{kind} {sum(r[0] == kind for r in rows)}" for kind in ("缺少", "多出", "內容不同") if any(r[0] == kind for r in rows))
            + f"），例如 {rows[0][1]}" for g, rows in groups.items()]


def _grep(p, pattern):
    m = re.search(pattern, p.read_text(encoding="utf-8", errors="replace"), re.M) if p.is_file() else None
    return m.group(1).strip() if m else ""


def _json(p, key):
    try:
        return str(json.loads(p.read_text(encoding="utf-8")).get(key, ""))
    except (OSError, ValueError):
        return ""


def markers(out):
    """各處寫著的 commit 與版本；鍵名含 commit 的必須等於這次的 commit。"""
    poc, dm = (Path(out) / n for n in NAMES[:2])
    version = r'^\s*version:\s*"([^"]+)"'
    return {
        "PoC README.md 的 release commit": _grep(poc / "README.md", r"release commit：(\w+)"),
        "Developer-Master README.md 的 release commit": _grep(dm / "README.md", r"release commit：(\w+)"),
        "Developer-Master BUILD_MANIFEST.json 的 release_commit": _json(dm / "BUILD_MANIFEST.json", "release_commit"),
        "Developer-Master Build/Build-Manifest.json 的 commit": _json(dm / "Build" / "Build-Manifest.json", "commit"),
        "Developer-Master Source/COMMIT.txt 的 commit": _grep(dm / "Source" / "COMMIT.txt", r"(\w+)"),
        "Developer-Master Acceptance/gates.json 的 release_commit": _json(dm / "Acceptance" / "gates.json", "release_commit"),
        "PoC APP 安裝檔 SHA-256": next((asm.sha256(p)[:16] for p in sorted((poc / "APP").glob("*Setup.exe"))), ""),
        "Developer-Master Build 安裝檔 SHA-256": next((asm.sha256(p)[:16] for p in sorted((dm / "Build").glob("*Setup.exe"))), ""),
        "PoC Skill 版本": _grep(poc / SKILL / "SKILL.md", version),
        "Developer-Master Build Skill 版本": _grep(dm / "Build" / "skill" / "character-to-spine" / "SKILL.md", version),
        "PoC CHANGELOG.md 最新一節": _grep(poc / "CHANGELOG.md", r"^## (.+)$"),
    }


def check(out, commit, expected=None):
    """回傳不一致清單；空清單＝三份交付物一致。expected：這次該交付的三份（暫存組裝結果），有給才比內容。"""
    out, problems = Path(out), []
    m, em = markers(out), markers(expected) if expected else {}
    for k, v in m.items():
        if "commit" in k and v[:7] != commit[:7]:
            problems.append(f"{k} 是 {v[:7] or '（找不到）'}，不是 {commit[:7]}")
        elif em and v != em[k]:
            problems.append(f"{k}：交付物是 {v or '（找不到）'}，這次應為 {em[k] or '（找不到）'}")
    if m["PoC APP 安裝檔 SHA-256"] != m["Developer-Master Build 安裝檔 SHA-256"]:
        problems.append("PoC 的 APP 安裝檔和 Developer-Master Build 的安裝檔不是同一個")
    for a, b in PAIRS:
        digest = [tree(p) if p.is_dir() else asm.sha256(p) if p.is_file() else None for p in (out / a, out / b)]
        if None not in digest and digest[0] != digest[1]:
            problems.append(f"同一來源的檔案在兩份交付物裡不同：{a} ≠ {b}")
    for n in NAMES:
        if not (out / n).is_dir():
            problems.append(f"{n}：資料夾不存在")
            continue
        problems += [f"{n}：{p}" for p in sums_problems(out / n)]
        if expected:
            problems += [f"{n}/{p}" for p in diff(Path(expected) / n, out / n)]
    return problems


def running_from(folder):
    """執行檔位於 folder 底下、正在執行的程式：[(pid, 路徑)]。"""
    import psutil
    root = os.path.normcase(str(Path(folder).resolve())) + os.sep
    return [(p.info["pid"], p.info["exe"]) for p in psutil.process_iter(["pid", "exe"])
            if p.info["exe"] and os.path.normcase(p.info["exe"]).startswith(root)]


def _setup_sha(folder):
    return next((asm.sha256(p) for p in sorted(Path(folder).glob("*Setup.exe"))), None)


def old_app_commit(out, staged, commit):
    """現有 PoC APP 是哪個 commit 的建置：和新建置或 Developer-Master 的建置紀錄比對安裝檔雜湊。"""
    poc, dm = Path(out) / NAMES[0] / "APP", Path(out) / NAMES[1] / "Build"
    sha = _setup_sha(poc)
    if sha is None or sha == _setup_sha(Path(staged) / NAMES[0] / "APP"):
        return commit[:7]  # 沒有 APP，或與這次的 APP 相同：不必另存
    if sha == _setup_sha(dm):
        return _json(dm / "Build-Manifest.json", "commit")[:7] or f"setup-{sha[:12]}"
    return f"setup-{sha[:12]}"


def install(staged, out, work, commit):
    """把暫存的三份交付物換上；舊 APP 另存一次。有程式正從交付資料夾執行、或裡面有不在雜湊清單的檔案就停下，什麼都不動。"""
    staged, out, work = Path(staged), Path(out), Path(work)
    busy = [f"  pid {pid}：{exe}" for n in NAMES for pid, exe in running_from(out / n)]
    if busy:
        raise SystemExit("以下程式正從交付資料夾執行；沒有覆蓋或刪除任何檔案。請關閉後重跑：\n" + "\n".join(busy))
    if unknown := unknown_files(out):
        raise SystemExit("現有交付資料夾裡有不在 SHA256SUMS.txt 的檔案（組裝不會產生，可能是你自己放的）；沒有覆蓋或刪除任何檔案。"
                         f"要附在 PoC 的請移到 output/{asm.LABEL}/{asm.EXTRAS.name}/，其他的移到別處後重跑：\n" + "\n".join(f"  {p}" for p in _cap(unknown, 30)))
    old = old_app_commit(out, staged, commit)
    work.mkdir(parents=True, exist_ok=True)
    aside = Path(tempfile.mkdtemp(dir=work, prefix="deliver_old_"))
    done = []  # 已完成的改名，出錯時倒著還原
    try:
        for src, dst in [(out / n, aside / n) for n in NAMES if (out / n).exists()] + [(staged / n, out / n) for n in NAMES]:
            asm.rename(src, dst)
            done.append((src, dst))
    except OSError as e:
        for src, dst in reversed(done):
            asm.rename(dst, src)
        aside.rmdir()
        raise SystemExit(f"換上新交付物時出錯，已全部還原：{e}") from e
    app, prev = aside / NAMES[0] / "APP", work / f"delivery_prev_{old}" / "APP"
    if app.is_dir() and old != commit[:7] and not prev.exists():
        prev.parent.mkdir(parents=True, exist_ok=True)
        asm.rename(app, prev)
    shutil.rmtree(aside)
    return {"old_app": old, "old_app_saved_to": prev.relative_to(work).as_posix() if prev.is_dir() else None}


def _skill(commit, dst):
    """commit 裡的 skills/character-to-spine（與 build_skill.py 複製的同一份）放到 dst/character-to-spine。"""
    tar = subprocess.run(["git", "-C", str(ROOT), "archive", commit, "skills/character-to-spine"], capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        t.extractall(dst / "_archive", filter="data")
    asm.rename(dst / "_archive" / "skills" / "character-to-spine", dst / "character-to-spine")
    shutil.rmtree(dst / "_archive")


def stage(commit, build, dst):
    """用既有組裝函式把三份交付物組到 dst；回傳 assemble 的摘要（含前置檢查問題）。"""
    b = Path(dst) / "build"
    shutil.copytree(build, b)
    _skill(commit, b / "skill")
    asm.OUT = Path(dst)  # assemble 從 OUT/build 讀建置、寫到 OUT/<交付>；角色、驗收、文件仍取專案現行檔案
    try:
        summary = asm.assemble(commit, CHARS)
        interview_final.build(CHARS, ROOT / "Ref_pic" / "面試作業", asm.DOCS, Path(dst) / NAMES[2], asm.ACC / "viewer")
    finally:
        asm.OUT = OUT
    shutil.rmtree(b)
    return summary


def _report(title, out, commit, problems, summary=None):
    lines = [f"# {title}", "", f"commit：{commit}", "", "## 現有交付物的版本標記", ""]
    lines += [f"- {k}：{v or '（找不到）'}" for k, v in markers(out).items()]
    if summary and summary.get("missing_sources"):
        lines += ["", "## 組裝時缺少的來源（沿用組裝腳本的行為，只列出）", ""] + [f"- {p}" for p in _cap(summary["missing_sources"], 20)]
    lines += ["", f"## 不一致（{len(problems)} 項）", ""] + ([f"- {p}" for p in problems] or ["三份交付物一致。"])
    return "\n".join(lines) + "\n"


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", required=True, help="build_assistant.py 的輸出資料夾（Build-Manifest.json、Setup.exe、Portable.zip）")
    ap.add_argument("--commit", required=True)
    ap.add_argument("--check", action="store_true", help="只核對，不寫入")
    a = ap.parse_args()
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", a.commit], capture_output=True, text=True, check=True).stdout.strip()
    WORK.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK, prefix="deliver_stage_", ignore_cleanup_errors=True) as tmp:
        summary = stage(commit, Path(a.build).resolve(), Path(tmp))
        pre = [f"組裝前置檢查：{p}" for p in summary["problems"]]
        if a.check:
            problems = pre + check(OUT, commit, Path(tmp))
            print(_report("交付物核對（--check，未寫入）", OUT, commit, problems, summary))
            return 1 if problems else 0
        if pre:
            print(_report("前置檢查沒過，沒有寫入交付物", OUT, commit, pre, summary))
            return 1
        result = install(Path(tmp), OUT, WORK, commit)
    problems = check(OUT, commit)
    print(_report("交付物已更新", OUT, commit, problems, summary) + f"\n舊 APP：{json.dumps(result, ensure_ascii=False)}\n")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
