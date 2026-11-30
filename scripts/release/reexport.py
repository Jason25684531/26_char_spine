"""v1.5.0 正式驗收：以本 commit 的匯出器只重新匯出（不重跑 refine），並核對設計來源與素材雜湊與 v1.4.1 相同。

python scripts/release/reexport.py --old output/v1.4.1/acceptance --new output/v1.5.0/acceptance --out docs/acceptance/v1.5.0/migration_summary.json
"""
import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts" / "release"))
from character_to_spine import load_json  # noqa: E402
from character_to_spine.preview import write_previews  # noqa: E402
from character_to_spine.spine_exporter import export  # noqa: E402
from character_to_spine.validator import validate  # noqa: E402
from migrate import hashes  # noqa: E402

# 這 4 個角色的品質報告沿用 v1.4.1（refine 重跑會改寫素材，見 migrate.py --export-only）；其餘 6 個為 3.8 重新量測
CARRIED = {"04_jester", "05_", "06_", "人"}


def images(wd):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((wd / "spine" / "images").glob("*.png"))}


def run(old, new):
    qpath = new / "quality" / "quality_report.json"
    quality = qpath.read_bytes()
    t0 = time.time()
    export(new)
    qpath.write_bytes(quality)
    v = validate(new)
    write_previews(new)
    before, after = hashes(old), hashes(new)
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    img_same = images(new) == images(old)
    old_v = load_json(old / "validation_report.json").get("status")
    spine = load_json(new / "spine" / "character.json")["skeleton"]["spine"]
    ok = not changed and img_same and spine == "3.8.99" and v.get("status") == old_v
    return {"method": "export_only", "quality_report": "v1.4.1 沿用（4.x 取樣量測）" if new.name in CARRIED else "3.8 重新量測（保留原檔，未重跑 refine）",
            "hashed_files": len(after), "changed_sources": changed, "spine_images_identical": img_same, "spine": spine,
            "validation_v1.4.1": old_v, "validation_v1.5.0": v.get("status"), "seconds": round(time.time() - t0, 1),
            "status": "PASS" if ok else "FAIL"}


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--old", required=True)
    ap.add_argument("--new", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    result = {"commit": commit, "exporter": str(Path(sys.modules["character_to_spine.spine_exporter"].__file__).relative_to(ROOT).as_posix()), "characters": {}}
    for new in sorted(p for p in Path(a.new).iterdir() if (p / "rig.json").exists()):
        result["characters"][new.name] = r = run(Path(a.old) / new.name, new)
        print(new.name, r["status"], r["validation_v1.5.0"], r["spine"], r["changed_sources"], flush=True)
    result["status"] = "PASS" if result["characters"] and all(r["status"] == "PASS" for r in result["characters"].values()) else "FAIL"
    Path(a.out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    sys.exit(0 if result["status"] == "PASS" else 1)
