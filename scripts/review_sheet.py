"""一張圖所有待目視判定的部件（st_repaired／ai_repaired 且還沒判定）疊成一張：每列是 visual_review/<部件>.png 加上部件名稱。

python scripts/review_sheet.py <工作目錄> <輸出.png> [--width 1500] [--all]
--all：連已判定的也列出（給第二審查用）。沒有待判定部件時不輸出，結束碼 0。
"""
import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from character_to_spine import load_json  # noqa: E402
from character_to_spine.gen_repair import STATUS  # noqa: E402
from character_to_spine.report import font  # noqa: E402


def pending(wd, everything=False):
    meta = load_json(Path(wd) / "metadata.json")
    return [e["name"] for e in meta["parts"] if e["status"] in STATUS.values() and (everything or not e.get("review"))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("workdir"); ap.add_argument("out")
    ap.add_argument("--width", type=int, default=1500)
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    wd = Path(a.workdir)
    names = [n for n in pending(wd, a.all) if (wd / "visual_review" / f"{n}.png").exists()]
    sys.stdout.reconfigure(encoding="utf-8")
    if not names:
        print("沒有待判定的部件")
        return 0
    rows = []
    for n in names:
        im = Image.open(wd / "visual_review" / f"{n}.png").convert("RGB")
        im = im.resize((a.width, max(1, round(im.height * a.width / im.width))))
        bar = Image.new("RGB", (a.width, 30), (30, 30, 30))
        ImageDraw.Draw(bar).text((8, 4), f"{wd.name} / {n}　（原圖｜補好的圖層｜移開遮擋物後）", fill=(255, 255, 255), font=font(18))
        rows += [bar, im]
    out = Image.new("RGB", (a.width, sum(r.height for r in rows)), (255, 255, 255))
    y = 0
    for r in rows:
        out.paste(r, (0, y))
        y += r.height
    out.save(a.out)
    print(", ".join(names))
    return 0


if __name__ == "__main__":
    sys.exit(main())
