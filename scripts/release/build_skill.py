"""組出可安裝的 Skill 套件（輕量版，設計 D6）：skills/character-to-spine/ 原樣複製，不帶核心。c2s 由 APP 或可攜版提供，
Skill 的啟動器（scripts/c2s.py）找到它並核對版本後轉呼叫。

python scripts/release/build_skill.py [--dist <資料夾>]   → <dist>/character-to-spine/ 與 <dist>/character-to-spine-v<版本>.zip
執行資料夾裡的 install.ps1（會先備份舊版 Skill），或把資料夾放進 ~/.claude/skills/、~/.agents/skills/。
掃描（scan_paths）不通過時刪掉 zip 並失敗：缺檔、版本不一致、金鑰、開發機路徑、第三方 jar／Java、模型權重、快取。
"""
import argparse
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from character_to_spine import __version__  # noqa: E402

ZIP_NAME = f"character-to-spine-v{__version__}.zip"
NEED = ("SKILL.md", "install.ps1", "scripts/c2s.py", "references/seethrough-licenses.md")


def skill_version(skill_md):
    m = re.search(r'^\s*version:\s*"([^"]+)"', Path(skill_md).read_text(encoding="utf-8"), re.M)
    return m and m.group(1)


def build(dist=ROOT / "dist"):
    from scan_paths import scan
    dist = Path(dist)
    src = ROOT / "skills" / "character-to-spine"
    if skill_version(src / "SKILL.md") != __version__:
        raise SystemExit(f"SKILL.md 的 metadata.version 是 {skill_version(src / 'SKILL.md')}，套件是 {__version__}：兩者必須相同")
    out = dist / "character-to-spine"
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(src, out, ignore=shutil.ignore_patterns(".venv", "__pycache__", ".c2s-runtime", "*.pyc"))
    skill = (out / "SKILL.md").read_text(encoding="utf-8")
    problems = [f"缺少 {n}" for n in NEED if not (out / n).is_file()]
    problems += [f"SKILL.md 引用了不存在的 {r}" for r in sorted(set(re.findall(r"references/[\w.-]+\.md", skill)))
                 if not (out / r).is_file()]
    zip_path = Path(shutil.make_archive(str(dist / ZIP_NAME.removesuffix(".zip")), "zip", dist, out.name))
    problems += scan(zip_path)
    if problems:
        zip_path.unlink()
        raise SystemExit("Skill 安裝包內容掃描 FAIL，已刪除 zip：\n" + "\n".join(f"  - {p}" for p in problems))
    return out, zip_path


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--dist", default=str(ROOT / "dist"))
    for p in build(Path(ap.parse_args().dist).resolve()):
        print(p)
