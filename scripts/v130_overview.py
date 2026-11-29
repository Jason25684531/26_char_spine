"""全角色美術品質總覽圖：每張角色一列，原圖｜分層重組（layer_preview）｜Idle 與 Happy 關鍵影格（visual_check）｜狀態。
狀態文字全部從輸出檔重算（validation_report、metadata），不讀報告文字。

python scripts/v130_overview.py <工作目錄>... --out 總覽.png
"""
import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from character_to_spine import load_json  # noqa: E402
from character_to_spine.report import font  # noqa: E402

ROW = 260
STATUS_COLOR = {"PASS": (30, 140, 60), "FAIL": (200, 40, 40), "BLOCKED": (200, 120, 0), "NOT_TESTED": (110, 110, 110)}


def fit(path, h):
    src = Image.open(path).convert("RGBA")
    im = Image.new("RGB", src.size, (255, 255, 255))
    im.paste(src, mask=src.split()[3])
    return im.resize((max(1, round(im.width * h / im.height)), h), Image.LANCZOS)


def facts(wd):
    meta = load_json(wd / "metadata.json")
    v = load_json(wd / "validation_report.json")
    by = lambda st: [e["name"] for e in meta["parts"] if e["status"] == st]  # noqa: E731
    st = [e for e in meta["parts"] if e["status"] == "st_repaired"]
    reviewed = ", ".join(f"{e['name']}:{(e.get('review') or {}).get('verdict', '未判定')}" for e in st) or "—"
    return {"status": v["status"], "preset": meta.get("preset"), "manual": by("needs_manual"), "st": reviewed,
            "checks": {c["check"]: c["status"] for c in v["checks"]}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("workdirs", nargs="+")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rows = []
    for d in map(Path, a.workdirs):
        f = facts(d)
        tiles = [fit(d / "source_rgba.png", ROW)]
        for p in (d / "layer_preview.png", d / "report" / "visual_check.png"):
            if p.exists():
                tiles.append(fit(p, ROW))
        text = Image.new("RGB", (460, ROW), (255, 255, 255))
        dr = ImageDraw.Draw(text)
        dr.text((10, 8), d.name, fill=(0, 0, 0), font=font(22))
        dr.text((10, 40), f"驗證：{f['status']}　preset：{f['preset']}", fill=STATUS_COLOR.get(f["status"], (0, 0, 0)), font=font(17))
        dr.text((10, 66), f"人工補畫 {len(f['manual'])}：{', '.join(f['manual']) or '—'}", fill=(0, 0, 0), font=font(15))
        dr.text((10, 90), f"See-through 補圖：{f['st']}", fill=(0, 0, 0), font=font(15))
        y = 118
        for k, s in f["checks"].items():
            dr.text((10 + (y - 118) // 132 * 225, 118 + (y - 118) % 132), f"{k}: {s}", fill=STATUS_COLOR.get(s, (0, 0, 0)), font=font(13))
            y += 18
        rows.append([text] + tiles)
    width = max(sum(t.width for t in r) for r in rows) + 10
    out = Image.new("RGB", (width, len(rows) * (ROW + 8) + 40), (240, 240, 240))
    ImageDraw.Draw(out).text((10, 8), "Character-to-Spine v1.3.0 美術品質總覽（預覽為 Python Simulation Preview，非 Spine 算圖）",
                             fill=(0, 0, 0), font=font(20))
    for i, r in enumerate(rows):
        x = 0
        for t in r:
            out.paste(t, (x, 40 + i * (ROW + 8)))
            x += t.width + 2
    out.save(a.out)
    print(json.dumps({"out": a.out, "rows": len(rows)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
