"""README 與報告用的成品圖：每個角色一張「原圖｜各段動畫的兩格」，另把預覽 GIF 複製成 ASCII 檔名。

python scripts/dev/showcase.py <工作目錄>... --out docs/img/v1.4.1
輸出 showcase_<代號>.png、<代號>_<動畫>.gif 與 showcase_index.json（代號 → 角色名稱與來源路徑）。
加 --ring <部件> 時，另外用第一個工作目錄畫「露出圈」說明圖 ring_<部件>.png（五格：原圖、看得見的像素、
整塊草稿、露出圈標成洋紅、交付的圖層），並把它的 layer_preview.png 複製成 layers_c01.png。
路徑含中文，全程用 PIL（OpenCV 在 Windows 讀不了非 ASCII 路徑）。
"""
import argparse
import json
import shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageSequence

ROOT = Path(__file__).resolve().parents[2]
H = 300  # 每一格的高度


def fit(im, h=H):
    im = im.convert("RGBA")
    bg = Image.new("RGBA", im.size, "white")
    bg.alpha_composite(im)
    return bg.convert("RGB").resize((max(1, round(im.width * h / im.height)), h))


def ring(wd, part, out):
    src = Image.open(wd / "source_rgba.png").convert("RGBA")
    vis = Image.open(wd / "masks" / f"{part}.visible.png").convert("L")
    exp = Image.open(wd / "masks" / f"{part}.exposed.png").convert("L")
    seen = Image.new("RGBA", src.size)
    seen.paste(src, mask=vis)
    marked = seen.copy()
    marked.paste((255, 0, 200, 255), mask=exp)
    draft = Image.open(wd / "expose" / "draft" / f"{part}.layer.png").convert("RGBA")
    final = Image.open(wd / "layers" / f"{part}.png").convert("RGBA")
    e = next(x for x in json.loads((wd / "metadata.json").read_text(encoding="utf-8"))["parts"] if x["name"] == part)
    box = (e["x"], e["y"], e["x"] + e["w"], e["y"] + e["h"])  # 圖層檔已裁到這個範圍，整張圖的三格照它裁
    tiles = [fit(im.crop(box) if im.size == src.size else im) for im in (src, seen, draft, marked, final)]
    sheet = Image.new("RGB", (sum(t.width for t in tiles) + 8 * (len(tiles) + 1), H + 16), (235, 235, 235))
    x = 8
    for i, t in enumerate(tiles, 1):
        sheet.paste(t, (x, 8))
        ImageDraw.Draw(sheet).text((x + 6, 12), str(i), fill=(0, 0, 0))
        x += t.width + 8
    sheet.save(out / f"ring_{part}.png")
    shutil.copyfile(wd / "layer_preview.png", out / "layers_c01.png")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("workdirs", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--ring")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.ring:
        ring(Path(a.workdirs[0]), a.ring, out)
    index = {}
    for i, wd in enumerate(map(Path, a.workdirs), 1):
        code = f"c{i:02d}"
        tiles = [("原圖", fit(Image.open(wd / "source_rgba.png")))]
        gifs = sorted((wd / "preview").glob("*_python_simulation_preview.gif"))
        for g in gifs:
            anim = g.name.split("_")[0]
            shutil.copyfile(g, out / f"{code}_{anim}.gif")
            frames = [f.copy() for f in ImageSequence.Iterator(Image.open(g))]
            for k in (len(frames) // 4, len(frames) * 2 // 3):
                tiles.append((anim, fit(frames[k])))
        sheet = Image.new("RGB", (sum(t.width for _, t in tiles) + 8 * (len(tiles) + 1), H + 16), "white")
        x = 8
        for label, t in tiles:
            sheet.paste(t, (x, 8))
            ImageDraw.Draw(sheet).text((x + 4, 10), label if label.isascii() else "", fill=(120, 120, 120))
            x += t.width + 8
        sheet.save(out / f"showcase_{code}.png")
        index[code] = {"character": wd.name, "source": wd.resolve().relative_to(ROOT).as_posix(), "animations": [g.name.split("_")[0] for g in gifs]}
    (out / "showcase_index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(index)} 個角色 → {out}")


if __name__ == "__main__":
    main()
