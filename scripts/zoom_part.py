"""部件放大對照（目視驗收用）：原圖｜部件圖層（棋盤格＝透明），整數倍放大、不內插。

python scripts/zoom_part.py <工作目錄> <部件> <輸出.png> [--box x0 y0 x1 y1] [--scale 3]
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from character_to_spine import load_json  # noqa: E402


def over_checker(a):
    yy, xx = np.mgrid[0:a.shape[0], 0:a.shape[1]]
    c = np.where(((yy // 6 + xx // 6) % 2)[..., None] == 0, 235, 190).astype(np.float32)
    al = a[..., 3:4] / 255
    return (a[..., :3] * al + c * (1 - al)).astype(np.uint8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("workdir"); ap.add_argument("part"); ap.add_argument("out")
    ap.add_argument("--box", type=int, nargs=4); ap.add_argument("--scale", type=int, default=3)
    a = ap.parse_args()
    wd = Path(a.workdir)
    src = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))
    e = next(e for e in load_json(wd / "metadata.json")["parts"] if e["name"] == a.part)
    lay = np.zeros_like(src)
    lay[e["y"]:e["y"] + e["h"], e["x"]:e["x"] + e["w"]] = np.array(Image.open(wd / e["file"]).convert("RGBA"))
    x0, y0, x1, y1 = a.box or (e["x"], e["y"], e["x"] + e["w"], e["y"] + e["h"])
    t = np.concatenate([over_checker(src[y0:y1, x0:x1]), over_checker(lay[y0:y1, x0:x1])], 1)
    Image.fromarray(t).resize((t.shape[1] * a.scale, t.shape[0] * a.scale), Image.NEAREST).save(a.out)


if __name__ == "__main__":
    main()
