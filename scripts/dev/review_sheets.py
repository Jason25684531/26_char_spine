"""把一個工作目錄的成品整理成給人（或審查 Agent）逐格檢視的圖。

python scripts/dev/review_sheets.py <工作目錄>... --out output/v1.4.0/review [--blind]

--blind：給獨立審查用。圖上只標部件名稱，不標狀態；不複製補圖候選的對照圖；index.json 只列角色與動畫。
審查者因此不知道哪些部件被補過。

每個角色一個資料夾（ASCII 名稱：序號加工作目錄在清單中的位置），內容：
- <動畫>_frames.png：預覽 GIF 平均取 12 格排成 4x3（每格都是 Python Simulation Preview）
- layers_on_green.png：每個部件圖層單獨放在綠底上，邊緣的碎屑、破洞、染色看得出來
- visual_review_<部件>.png：補圖候選的三格對照（原圖｜補好的圖層｜移開遮擋物後），由 c2s 產生，原樣複製
- index.json：角色名稱、動畫、每個部件的狀態與量測
"""
import argparse
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from character_to_spine import load_json, save_json

GREEN = (0, 255, 0)


def frames_sheet(gif, out, count=12, columns=4):
    im = Image.open(gif)
    picks = [round(i * (im.n_frames - 1) / (count - 1)) for i in range(count)]
    frames = []
    for i in picks:
        im.seek(i)
        frames.append(im.convert("RGB"))
    w, h = frames[0].size
    sheet = Image.new("RGB", (w * columns, h * ((count + columns - 1) // columns)), "white")
    for k, f in enumerate(frames):
        sheet.paste(f, ((k % columns) * w, (k // columns) * h))
    sheet.save(out)


def layers_sheet(wd, parts, out, tile=420, columns=4, blind=False):
    tiles = []
    for e in parts:
        a = np.array(Image.open(wd / e["file"]).convert("RGBA"))
        alpha = a[..., 3:4] / 255.0
        im = Image.fromarray((a[..., :3] * alpha + np.array(GREEN) * (1 - alpha)).astype(np.uint8))
        im.thumbnail((tile, tile - 22))
        cell = Image.new("RGB", (tile, tile), GREEN)
        cell.paste(im, (0, 22))
        ImageDraw.Draw(cell).text((4, 4), e["name"] if blind else f"{e['name']} [{e['status']}]", fill=(0, 0, 0))
        tiles.append(cell)
    sheet = Image.new("RGB", (tile * columns, tile * ((len(tiles) + columns - 1) // columns)), GREEN)
    for k, t in enumerate(tiles):
        sheet.paste(t, ((k % columns) * tile, (k // columns) * tile))
    sheet.save(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("workdirs", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--blind", action="store_true")
    a = ap.parse_args()
    for index, wd in enumerate(map(Path, a.workdirs), 1):
        out = Path(a.out) / f"{index:02d}"
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        meta = load_json(wd / "metadata.json")
        parts = [e for e in meta["parts"] if "file" in e]
        animations = []
        for gif in sorted((wd / "preview").glob("*_python_simulation_preview.gif")):
            name = gif.name.split("_python_")[0]
            frames_sheet(gif, out / f"{name}_frames.png")
            animations.append(name)
        layers_sheet(wd, parts, out / "layers_on_green.png", blind=a.blind)
        if a.blind:
            save_json(out / "index.json", {"character": wd.name, "animations": animations, "parts": [e["name"] for e in parts]})
            print(f"{out}：{wd.name}，{len(animations)} 段動畫、{len(parts)} 個圖層（blind）")
            continue
        for p in sorted((wd / "visual_review").glob("*.png")) if (wd / "visual_review").is_dir() else []:
            shutil.copyfile(p, out / f"visual_review_{p.stem}.png")
        save_json(out / "index.json", {
            "character": wd.name, "workdir": str(wd), "animations": animations,
            "parts": [{"name": e["name"], "status": e["status"], "hidden_ratio": e.get("hidden_ratio"),
                       "exposed": {k: e["exposed"].get(k) for k in ("px", "ratio", "reliable")} if e.get("exposed") else None,
                       "noise": e.get("noise")} for e in parts]})
        print(f"{out}：{wd.name}，{len(animations)} 段動畫、{len(parts)} 個圖層")


if __name__ == "__main__":
    sys.exit(main())
