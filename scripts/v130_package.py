"""交付目錄（v1.3.0 起）：全部從實際輸出複製，不覆蓋 v1.2.1 的交付物。

python scripts/v130_package.py --auto output/v130/auto --legacy output/v130/legacy --out Character-to-Spine-Deliverables-v1.3.0
結構：
  01_Characters/<角色>/  layers/、spine/character.json、spine/images/、preview/*.gif、validation_report.json、
                         repair_tasks.md、report/、visual_review/、metadata.json
  02_AB_Compare/         compare_v121_v130.md、overview_v121.png、overview_v130.png
  03_Acceptance/         docs/acceptance/v1.3.0 全部
  04_Skill/              dist/character-to-spine-skill-v<版本>.zip（先執行 scripts/build_skill.py）
沒有 .spine：Spine 完整版未取得（BLOCKED），不放任何替代檔。
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from character_to_spine import __version__  # noqa: E402

PER_CHAR = ["layers", "spine", "preview", "report", "visual_review", "manual", "masks", "validation_report.json", "repair_tasks.md",
            "metadata.json", "layer_preview.png", "quality/quality_report.json"]


def copy(src, dst):
    if src.is_dir():
        shutil.copytree(src, dst, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    elif src.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def digest(d):
    return {p.relative_to(d).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path(d).rglob("*")) if p.is_file()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--auto", required=True, nargs="+", help="成品工作目錄的上層（可多個，例如依類別分開的資料夾）")
    ap.add_argument("--legacy", required=True)
    ap.add_argument("--out", default=f"Character-to-Spine-Deliverables-v{__version__}")
    a = ap.parse_args()
    out = ROOT / a.out
    protected = [ROOT / "Character-to-Spine-Deliverables", ROOT / "dist" / "character-to-spine-skill-v1.2.1.zip",
                 ROOT / "dist" / "character-to-spine-skill-v1.3.0.zip"]
    before = {str(p): digest(p) if p.is_dir() else hashlib.sha256(p.read_bytes()).hexdigest() for p in protected if p.exists()}
    if out.resolve() in [p.resolve() for p in protected]:
        raise SystemExit("不可覆蓋 v1.2.1 的交付物")
    shutil.rmtree(out, ignore_errors=True)
    chars = sorted((d for base in a.auto for d in Path(base).iterdir() if (d / "validation_report.json").exists()), key=lambda d: d.name)
    for d in chars:
        for item in PER_CHAR:
            copy(d / item, out / "01_Characters" / d.name / item)
    cmp = out / "02_AB_Compare"
    cmp.mkdir(parents=True)
    pairs = [f"{d.name}={Path(a.legacy) / d.name},{d}" for d in chars if (Path(a.legacy) / d.name / "metadata.json").exists()]
    py = sys.executable
    subprocess.run([py, str(ROOT / "scripts" / "v12_compare.py"), *pairs, "--versions", "v1.2.1", f"v{__version__}",
                    "--out", str(cmp / f"compare_v121_v{__version__.replace('.', '')}.md")], check=True, cwd=ROOT, stdout=subprocess.DEVNULL)
    for tag, dirs in (("v121", [str(Path(a.legacy) / d.name) for d in chars if (Path(a.legacy) / d.name / "validation_report.json").exists()]),
                      (f"v{__version__.replace('.', '')}", [str(d) for d in chars])):
        subprocess.run([py, str(ROOT / "scripts" / "v130_overview.py"), *dirs, "--out", str(cmp / f"overview_{tag}.png")],
                       check=True, cwd=ROOT, stdout=subprocess.DEVNULL)
    copy(ROOT / "docs" / "acceptance" / f"v{__version__}", out / "03_Acceptance")
    z = ROOT / "dist" / f"character-to-spine-skill-v{__version__}.zip"
    if z.exists():
        copy(z, out / "04_Skill" / z.name)
    after = {str(p): digest(p) if p.is_dir() else hashlib.sha256(p.read_bytes()).hexdigest() for p in protected if p.exists()}
    assert after == before, "v1.2.1 的交付物被改動"
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({"out": str(out), "characters": [d.name for d in chars], "skill_zip": z.exists(),
                      "v121_untouched": True}, ensure_ascii=False))


if __name__ == "__main__":
    main()
