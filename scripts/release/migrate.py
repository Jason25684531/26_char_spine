"""把 v1.4.1 的工作目錄副本遷移成 3.8.99：只重跑 refine（品質檢查＋export）、validate、preview，並核對設計來源與素材的雜湊沒有改變。

python scripts/release/migrate.py --old output/v1.4.1/acceptance --new output/v1.5.0/acceptance
"""
import argparse
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from character_to_spine import load_json  # noqa: E402
from character_to_spine.preview import write_previews  # noqa: E402
from character_to_spine.quality import refine  # noqa: E402
from character_to_spine.spine_exporter import export  # noqa: E402
from character_to_spine.validator import validate  # noqa: E402

KEEP = ("parts.json", "rig.json", "animations.json", "source_rgba.png", "layers", "masks", "repair_masks")


def hashes(wd):
    files = [p for k in KEEP for p in ([wd / k] if (wd / k).is_file() else sorted((wd / k).rglob("*"))) if p.is_file()]
    return {p.relative_to(wd).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def migrate(old, new, export_only=False):
    before = hashes(old)
    motion = ",".join(m for m in load_json(new / "animations.json") if m != "idle") or "happy"
    t0 = time.time()
    if export_only:
        # refine 重跑會改寫這個角色的圖層或動畫（違反「既有素材不重做」）：從 v1.4.1 還原後只重新匯出，
        # 品質報告沿用 v1.4.1 的（以 4.x 取樣量測，不是 3.8 重新量測）
        shutil.rmtree(new)
        shutil.copytree(old, new)
        quality = (new / "quality" / "quality_report.json").read_bytes()
        export(new)
        (new / "quality" / "quality_report.json").write_bytes(quality)
        r = {"status": "CARRIED_OVER"}
    else:
        r = refine(new, motion)
    v = validate(new)
    write_previews(new)
    after = hashes(new)
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    images = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (new / "spine" / "images").glob("*.png")}
    old_images = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (old / "spine" / "images").glob("*.png")}
    return {"method": "export_only" if export_only else "refine", "motion": motion, "refine": r.get("status"), "validate": v.get("status"), "seconds": round(time.time() - t0, 1),
            "changed_sources": changed, "spine_images_identical": images == old_images,
            "spine": load_json(new / "spine" / "character.json")["skeleton"]["spine"],
            "status": "PASS" if not changed and images == old_images else "FAIL"}


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--old", required=True)
    ap.add_argument("--new", required=True)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--export-only", action="store_true", help="不重跑 refine：從 --old 還原後只重新匯出")
    ap.add_argument("--out", default=str(ROOT / "docs/acceptance/v1.5.0/migration.json"))
    a = ap.parse_args()
    out = Path(a.out)
    result = load_json(out) if out.exists() else {}
    for new in sorted(p for p in Path(a.new).iterdir() if (p / "rig.json").exists()):
        if a.only and new.name not in a.only:
            continue
        result[new.name] = migrate(Path(a.old) / new.name, new, a.export_only)
        print(new.name, json.dumps(result[new.name], ensure_ascii=False))
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    sys.exit(0 if all(r["status"] == "PASS" for r in result.values()) else 1)
