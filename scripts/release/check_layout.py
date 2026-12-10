"""檢查專案目錄是否符合 docs/CONVENTIONS.md。違反時列出項目，結束碼 1。

python scripts/release/check_layout.py [--root <專案根目錄>]
"""
import argparse
import re
import sys
from pathlib import Path

PURPOSES = {"acceptance", "experiment", "review", "deliverable", "src"}
DELIVERY = {"build", "characters", "PoC-extras", "Interview-Final"}  # 交付組裝（assemble.py）放在 output/<交付標籤>/ 的項目
OUTPUT_TOP = {"_archive", "test_runs", "work"}
VERSION = re.compile(r"^v\d+\.\d+\.\d+(_v\d+)?$")
# 現行文件：裡面寫到的專案內路徑必須存在。歷史驗收報告與交接文件描述的是當時的狀態，不檢查
CURRENT_DOCS = ("README.md", "docs/ARCHITECTURE.md", "docs/ARCHITECTURE_INTERNAL.md", "docs/USER_GUIDE.md", "docs/USAGE.md",
                "docs/CONVENTIONS.md", "docs/ROADMAP.md")
PATH = re.compile(r"(?<![\w/\.-])((?:scripts|src|skills|tests)/[\w./-]*\w)")


def _texts(root, patterns):
    for pattern in patterns:
        for p in root.glob(pattern):
            if p.is_file():
                yield p, p.read_text(encoding="utf-8", errors="replace")


def unreferenced_scripts(root):
    """沒有被程式、測試、Skill 或文件提到的腳本。"""
    scripts = sorted(p for p in (root / "scripts").rglob("*.py"))
    haystack = list(_texts(root, ("src/**/*.py", "tests/**/*.py", "scripts/**/*.py", "skills/**/*", "docs/*.md",
                                  "docs/handoff/*.md", "README.md", "pyproject.toml", "CHANGELOG.md")))
    return [s.relative_to(root).as_posix() for s in scripts
            if not any(s.stem in text for path, text in haystack if path != s)]


def missing_paths(root):
    """現行文件與 Skill 裡寫到、但不存在的專案內路徑。"""
    out = []
    docs = [(p, t) for p, t in _texts(root, CURRENT_DOCS + ("skills/**/*.md",))]
    for doc, text in docs:
        for ref in sorted(set(PATH.findall(text))):
            if "<" in ref or "*" in ref:
                continue
            if not (root / ref).exists():
                out.append(f"{doc.relative_to(root).as_posix()} 提到 {ref}")
    return out


def stray_output(root):
    """output/ 裡不符合 <版本>/<用途>/ 的資料夾。"""
    out = []
    base = root / "output"
    if not base.is_dir():
        return out
    for top in sorted(p for p in base.iterdir() if p.is_dir()):
        if top.name in OUTPUT_TOP:
            continue
        if not VERSION.match(top.name):
            out.append(f"output/{top.name}")
            continue
        out += [f"output/{top.name}/{sub.name}" for sub in sorted(p for p in top.iterdir() if p.is_dir())
                if sub.name not in PURPOSES | DELIVERY and not sub.name.startswith("Character-to-Spine-")]
    return out


SKILL_ALLOWED = {"SKILL.md", "references", "scripts", "install.ps1", "seethrough-requirements.txt"}
SKILL_MAX_LINES = 200
SKILL_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
# 使用者自然會說的話：描述沒寫到，Agent 就不會觸發本 Skill
SKILL_TRIGGERS = ("拆圖", "補圖", "綁骨架", "Spine 動畫", "Idle", "Happy")
WHEN_MARKERS = ("時使用", "use when")
FIRST_PERSON = re.compile(r"我|\b(?:I|I'm|I'll|me|my|we|our|us)\b")


def skill_problems(root):
    """skills/<名稱>/ 的結構、標頭（名稱、描述）與主文件長度。"""
    out = []
    base = root / "skills"
    if not base.is_dir():
        return out
    for d in sorted(p for p in base.iterdir() if p.is_dir()):
        where = f"skills/{d.name}"
        # 以 . 開頭的是執行期產物（.venv、寫入測試），不進版控
        out += [f"{where} 有規範外的項目 {p.name}（只允許 {'、'.join(sorted(SKILL_ALLOWED))}）"
                for p in sorted(d.iterdir()) if p.name not in SKILL_ALLOWED and not p.name.startswith(".")]
        md = d / "SKILL.md"
        if not md.is_file():
            out.append(f"{where} 缺少 SKILL.md")
            continue
        text = md.read_text(encoding="utf-8").replace("\r\n", "\n")
        if (n := len(text.splitlines())) > SKILL_MAX_LINES:
            out.append(f"{where}/SKILL.md 有 {n} 行，超過 {SKILL_MAX_LINES} 行")
        head = re.match(r"---\n(.*?)\n---", text, re.S)
        field = lambda k: (m.group(1).strip() if head and (m := re.search(rf"^{k}:\s*(.+)$", head.group(1), re.M)) else "")
        name, desc = field("name"), field("description")
        if not SKILL_NAME.match(name) or name != d.name:
            out.append(f"{where} 的 name「{name}」要全小寫、以連字號串接，並與資料夾同名")
        sentences = [s for s in re.split(r"。|\.(?:\s|$)", desc) if s.strip()]
        when = [s for s in sentences if any(m in s.lower() for m in WHEN_MARKERS)]
        if not when or len(when) == len(sentences):
            out.append(f"{where} 的 description 要同時寫出做什麼與何時用（{'／'.join(WHEN_MARKERS)}）")
        if missing := [t for t in SKILL_TRIGGERS if t not in desc]:
            out.append(f"{where} 的 description 缺少觸發詞：{'、'.join(missing)}")
        if FIRST_PERSON.search(desc):
            out.append(f"{where} 的 description 要用第三人稱，不能出現「{FIRST_PERSON.search(desc).group(0)}」")
    return out


CHECKS = (("沒有任何引用的腳本", unreferenced_scripts), ("文件提到的路徑不存在", missing_paths),
          ("output/ 裡不符合命名規範的資料夾", stray_output), ("Skill 不符合規範", skill_problems))


def check(root):
    """回傳 {檢查名稱: [違反項目]}，只列有違反的檢查。"""
    root = Path(root)
    return {title: found for title, fn in CHECKS if (found := fn(root))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    problems = check(ap.parse_args().root)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # cp950 主控台印不出部分資料夾名稱
    for title, found in problems.items():
        print(f"{title}：")
        for item in found:
            print(f"  - {item}")
    if not problems:
        print("目錄結構符合 docs/CONVENTIONS.md")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
