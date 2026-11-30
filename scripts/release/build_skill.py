"""組出可安裝的 Skill 套件：skills/character-to-spine/ + Python Core 的 wheel + 版本釘選，打包後做內容掃描。

python scripts/release/build_skill.py [--dist <資料夾>]   → <dist>/character-to-spine/ 與 <dist>/character-to-spine-v<版本>.zip
解壓後執行 character-to-spine/install.ps1，或把資料夾放進 ~/.claude/skills/、~/.agents/skills/。
掃描（release_gate.check_package＋scan_paths）不通過時刪掉 zip 並失敗：缺檔、版本不一致、金鑰、開發機路徑、
第三方 jar／Java、模型權重、快取。
"""
import argparse
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from character_to_spine import __version__  # noqa: E402

SAMPLER = "character_to_spine/tools/spine38-sampler.jar"  # 本專案自己的取樣器；官方 Viewer jar 不隨包散布
RUNTIME = ("numpy", "opencv-python", "pillow")  # pyproject 的執行期依賴；版本取自 requirements-lock.txt
ZIP_NAME = f"character-to-spine-v{__version__}.zip"


def skill_version(skill_md):
    m = re.search(r'^\s*version:\s*"([^"]+)"', Path(skill_md).read_text(encoding="utf-8"), re.M)
    return m and m.group(1)


def build(dist=ROOT / "dist"):
    from release_gate import check_package
    from scan_paths import scan
    dist = Path(dist)
    src = ROOT / "skills" / "character-to-spine"
    if skill_version(src / "SKILL.md") != __version__:
        raise SystemExit(f"SKILL.md 的 metadata.version 是 {skill_version(src / 'SKILL.md')}，套件是 {__version__}：兩者必須相同")
    out = dist / "character-to-spine"
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(src, out, ignore=shutil.ignore_patterns(".venv", "__pycache__", ".c2s-runtime", "*.pyc"))
    subprocess.run([sys.executable, "-m", "pip", "wheel", str(ROOT), "--no-deps", "-q", "-w", str(out / "core")], check=True)
    whl = max((out / "core").glob("*.whl"))
    with zipfile.ZipFile(whl) as z:
        assert SAMPLER in z.namelist(), f"{whl.name} 沒有 {SAMPLER}：檢查 pyproject.toml 的 package-data"
    assert whl.name.startswith(f"character_to_spine-{__version__}-"), f"wheel 版本不是 {__version__}：{whl.name}"
    pins = [ln for ln in (ROOT / "requirements-lock.txt").read_text(encoding="utf-8").splitlines()
            if ln.split("==")[0].lower() in RUNTIME]
    assert len(pins) == len(RUNTIME), pins
    (out / "core" / "constraints.txt").write_text("\n".join(pins) + "\n", encoding="utf-8")
    zip_path = Path(shutil.make_archive(str(dist / ZIP_NAME.removesuffix(".zip")), "zip", dist, out.name))
    status, note = check_package(zip_path)
    problems = ([note] if status != "PASS" else []) + scan(zip_path)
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
