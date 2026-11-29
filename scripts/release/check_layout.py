"""檢查專案目錄是否符合 docs/CONVENTIONS.md。違反時列出項目，結束碼 1。

python scripts/release/check_layout.py [--root <專案根目錄>]
"""
import argparse
import re
import sys
from pathlib import Path

PURPOSES = {"acceptance", "experiment", "review", "deliverable", "src"}
OUTPUT_TOP = {"_archive", "test_runs"}
VERSION = re.compile(r"^v\d+\.\d+\.\d+$")
# 現行文件：裡面寫到的專案內路徑必須存在。歷史驗收報告與交接文件描述的是當時的狀態，不檢查
CURRENT_DOCS = ("README.md", "docs/USAGE.md", "docs/ARCHITECTURE.md", "docs/CONVENTIONS.md")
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
                if sub.name not in PURPOSES]
    return out


CHECKS = (("沒有任何引用的腳本", unreferenced_scripts), ("文件提到的路徑不存在", missing_paths),
          ("output/ 裡不符合命名規範的資料夾", stray_output))


def check(root):
    """回傳 {檢查名稱: [違反項目]}，只列有違反的檢查。"""
    root = Path(root)
    return {title: found for title, fn in CHECKS if (found := fn(root))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    problems = check(ap.parse_args().root)
    for title, found in problems.items():
        print(f"{title}：")
        for item in found:
            print(f"  - {item}")
    if not problems:
        print("目錄結構符合 docs/CONVENTIONS.md")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
