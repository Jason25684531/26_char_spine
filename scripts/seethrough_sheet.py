"""See-through 圖層總覽與逐圖層座標誤差（試點驗收用）。

python scripts/seethrough_sheet.py <工作目錄> [--out 總覽.png]
讀工作目錄的 analysis.json（seethrough.dir）與 source_rgba.png，輸出：
- 總覽圖：每個圖層一格（棋盤格＝透明），標出標籤、面積比例、座標誤差
- JSON（stdout）：每個圖層的面積、自身可見像素數、可見像素與原圖的平均誤差（0~1）、全圖重組誤差
座標誤差只用「該圖層不透明、原圖不透明、而且沒有被深度更近的圖層蓋住」的像素：那些像素應該和原圖相同。
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from character_to_spine import load_json  # noqa: E402
from character_to_spine.image_processor import composite, masked_mae  # noqa: E402
from character_to_spine.seethrough import load_layers  # noqa: E402

CELL = 220


def measure(src, layers):
    h, w = src.shape[:2]
    solid = src[..., 3] > 200
    out = {}
    for tag, (lay, depth) in layers.items():
        on = lay[..., 3] > 128
        nearer = np.zeros((h, w), bool)
        for t2, (l2, d2) in layers.items():
            if t2 != tag:
                nearer |= (l2[..., 3] > 128) & (d2 < depth)
        own = on & solid & ~nearer
        err = float(np.abs(lay[..., :3].astype(np.int16) - src[..., :3])[own].mean() / 255) if own.any() else None
        out[tag] = {"area_ratio": round(float(on.sum() / max(1, (src[..., 3] > 8).sum())), 4), "own_visible_px": int(own.sum()),
                    "visible_mae": None if err is None else round(err, 4)}
    order = sorted(layers, key=lambda t: -float(np.median(layers[t][1][layers[t][0][..., 3] > 128])))
    rec = composite([(layers[t][0], 0, 0) for t in order], (w, h))
    return out, round(masked_mae(rec, composite([(src, 0, 0)], (w, h))), 4), rec


def checker(w, h, s=8):
    yy, xx = np.mgrid[0:h, 0:w]
    return np.where(((yy // s + xx // s) % 2)[..., None] == 0, 235, 200).astype(np.uint8).repeat(3, -1)


def sheet(src, layers, stats, rec):
    h, w = src.shape[:2]
    scale = CELL / max(w, h)
    tw, th = int(w * scale), int(h * scale)
    tiles = [("source", src), ("recomposed", np.dstack([rec[0].astype(np.uint8), (rec[1] * 255).astype(np.uint8)]))]
    tiles += [(f"{t} {stats[t]['area_ratio']:.1%} err={stats[t]['visible_mae']}", layers[t][0]) for t in layers]
    cols = 5
    rows = (len(tiles) + cols - 1) // cols
    out = Image.new("RGB", (cols * tw, rows * (th + 18)), (255, 255, 255))
    d = ImageDraw.Draw(out)
    for i, (label, arr) in enumerate(tiles):
        img = Image.fromarray(arr).resize((tw, th), Image.LANCZOS)
        bg = Image.fromarray(checker(tw, th))
        bg.paste(img, (0, 0), img)
        x, y = (i % cols) * tw, (i // cols) * (th + 18)
        out.paste(bg, (x, y + 18))
        d.text((x + 3, y + 3), label, fill=(0, 0, 0))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("workdir")
    ap.add_argument("--out")
    a = ap.parse_args()
    wd = Path(a.workdir)
    st = load_json(wd / "analysis.json")["seethrough"]
    src = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))
    layers = load_layers(st["dir"], (src.shape[1], src.shape[0]))
    stats, recon, rec = measure(src, layers)
    sheet(src, layers, stats, rec).save(a.out or wd / "seethrough_sheet.png")
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({"recompose_mae": recon, "config": st.get("config"), "stats": st.get("stats"), "layers": stats},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
