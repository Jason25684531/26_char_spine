"""像素歸屬總覽（只讀快取，不啟動分解）：原圖｜歸屬圖（黑＝Unknown）｜可信度，以及每個部件的 可見｜Amodal｜候選圖。

python scripts/ownership_sheet.py <工作目錄> --out 總覽.png [--parts a,b]
工作目錄要有 source_rgba.png、parts.json、analysis.json（含 seethrough.runs）。JSON（stdout）：每個部件的圖層、像素數、改判數。
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from character_to_spine import load_json, ownership  # noqa: E402
from character_to_spine.image_processor import part_mask, refine_masks  # noqa: E402
from character_to_spine.seethrough import load_layers  # noqa: E402
from character_to_spine.report import font  # noqa: E402


def load(wd):
    """(rgba, parts, 提示遮罩, [(seed, 圖層)])；沒有快取時 layer_sets 是空的。"""
    wd = Path(wd)
    rgba = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))
    h, w = rgba.shape[:2]
    parts = sorted(load_json(wd / "parts.json")["parts"], key=lambda p: p["z"])
    hints = {p["name"]: part_mask(p, (h, w)) for p in parts}
    refine_masks(rgba, parts, hints)
    st = load_json(wd / "analysis.json").get("seethrough") or {}
    sets = [(r.get("seed"), load_layers(r["dir"], (w, h))) for r in st.get("runs", []) if Path(r["dir"]).is_dir()]
    return rgba, parts, hints, sets


def checker(h, w, c=12):
    yy, xx = np.mgrid[0:h, 0:w]
    return np.where(((yy // c + xx // c) % 2)[..., None] == 0, 235, 200).astype(np.uint8).repeat(3, 2)


def over(rgba):
    a = rgba[..., 3:4].astype(np.float32) / 255
    return (rgba[..., :3] * a + checker(*rgba.shape[:2]) * (1 - a)).astype(np.uint8)


def crop_box(mask, shape, pad=12):
    ys, xs = np.nonzero(mask)
    if len(ys) == 0:
        return 0, 0, shape[1], shape[0]
    return max(0, xs.min() - pad), max(0, ys.min() - pad), min(shape[1], xs.max() + pad), min(shape[0], ys.max() + pad)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("workdir")
    ap.add_argument("--out", required=True)
    ap.add_argument("--parts")
    a = ap.parse_args()
    rgba, parts, hints, sets = load(a.workdir)
    if not sets:
        raise SystemExit("這個工作目錄沒有分解快取，不啟動分解")
    own = ownership.build(rgba, parts, hints, sets)
    names = [n for n in own["names"] if not a.parts or n in a.parts.split(",")]
    h, w = rgba.shape[:2]
    pal = ownership._palette(len(own["names"]))
    col = np.full((h, w, 3), 255, np.uint8)
    for i in range(len(own["names"])):
        col[own["owner"] == i] = pal[i]
    col[own["unknown"]] = 0
    S = 300
    rows = [[("原圖", over(rgba)), ("歸屬（黑＝Unknown）", col), ("可信度", np.repeat(own["confidence"][..., None], 3, 2))]]
    seeds = list(own["seeds"])
    for n in names:
        i = own["names"].index(n)
        am = own["amodal"][n]
        box = crop_box((own["visible"][n] > 0) | (own["repair"][n] > 0), (h, w))
        x0, y0, x1, y1 = box
        vis = rgba.copy()
        vis[..., 3] = own["visible"][n]
        cells = [(f"{n} 可見", over(vis)[y0:y1, x0:x1])]
        shape_img = np.full((h, w, 3), 255, np.uint8)
        shape_img[own["visible"][n] > 0] = pal[i]
        shape_img[own["repair"][n] > 0] = (90, 90, 90)
        cells.append(("Amodal 未知（灰＝多邊形內被擋）" if am is None else "Amodal（灰＝Repair）", shape_img[y0:y1, x0:x1]))
        for s in seeds:
            c = own["seeds"][s]["candidate"](n)
            if c is not None:
                cells.append((f"候選 seed {s}：{','.join(own['seeds'][s]['tags'][n])}", over(c)[y0:y1, x0:x1]))
        rows.append(cells)
    f = font(13)
    W = max(len(r) for r in rows) * (S + 6)
    sheet = Image.new("RGB", (W, len(rows) * (S + 24)), "white")
    d = ImageDraw.Draw(sheet)
    for ri, cells in enumerate(rows):
        for ci, (label, img) in enumerate(cells):
            im = Image.fromarray(img)
            im.thumbnail((S, S))
            sheet.paste(im, (ci * (S + 6), ri * (S + 24) + 20))
            d.text((ci * (S + 6) + 2, ri * (S + 24) + 2), label[:44], fill="black", font=f)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    sheet.save(a.out)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({n: {"layers": {str(s): own["seeds"][s]["tags"][n] for s in seeds}, "visible_px": int((own["visible"][n] > 0).sum()),
                          "repair_px": int((own["repair"][n] > 0).sum()), "moved_in": own["moved"].get(n, 0),
                          "unknown_px": int((own["unknown"] & (own["owner"] == own["names"].index(n))).sum()),
                          "unresolved": own["unresolved"].get(n)} for n in own["names"]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
