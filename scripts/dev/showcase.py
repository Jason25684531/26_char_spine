"""README 與報告用的成品圖：每個角色一張「原圖｜各段動畫的兩格」，另把預覽 GIF 複製成 ASCII 檔名。

python scripts/dev/showcase.py <工作目錄>... --out docs/img/v1.4.1
輸出 showcase_<代號>.png、<代號>_<動畫>.gif 與 showcase_index.json（代號 → 角色名稱與來源路徑）。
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("workdirs", nargs="+")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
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
