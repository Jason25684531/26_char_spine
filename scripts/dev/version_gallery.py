"""從實際留存的輸出，產生面試四張角色在各版本的對照圖（給迭代報告用）。

.venv\\Scripts\\python.exe scripts\\dev\\version_gallery.py
.venv\\Scripts\\python.exe scripts\\dev\\version_gallery.py --version "v1.4.1=v1.4.1/acceptance/{name}"

每個角色產生：
- gallery_happy_<角色>.png：每一欄是一個版本，三列是 Happy 預覽 GIF 的固定時間點；
- gallery_layer_<圖層>_<角色>.png：每一欄是一個版本的同一個圖層，墊綠底，看得出雜訊與補圖的邊。
每欄標出版本與來源路徑（相對於專案根目錄），找不到來源的版本畫成窄欄並標「沒有留存」。
gallery_index.json 列出每張圖、每個版本的來源路徑（沒有留存的是 null）。
路徑含中文，所以全程用 PIL 讀寫（OpenCV 在 Windows 讀不了非 ASCII 路徑）。
"""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageSequence

ROOT = Path(__file__).resolve().parents[2]
# 檔名用的 ASCII 代號 → (角色資料夾名稱, v1.1／v1.2 的資料夾代號)
CHARACTERS = {"ren": ("人", "c1"), "renwu_copy": ("人物 拷贝", "c2"), "zhuanchang2": ("转场2", "c3"), "yuzhongjiang": ("预中奖", "c4")}
# (版本標籤, output/ 底下的工作目錄；{name} 是角色資料夾名稱、{c} 是 c1～c4)
VERSIONS = [
    ("v1.0～1.1 早期", "_archive/{name}"),
    ("v1.1 基準", "_archive/v11_base/{c}"),
    ("v1.2", "_archive/v12/{c}"),
    ("v1.3.0 legacy", "_archive/v130/legacy/{name}"),
    ("v1.3.0 auto", "_archive/v130/auto/{name}"),
    ("v1.3.1", "_archive/v131/new/{name}"),
    ("v1.3.1 手工", "_archive/v131/animation_finish/{name}"),
    ("v1.4.0", "v1.4.0/acceptance/{name}"),
    ("v1.4.1", "v1.4.1/acceptance/{name}"),
]
GIF = "preview/happy_python_simulation_preview.gif"
GREEN = (0, 177, 64)
CELL_W, FRAME_H, LAYER_H, MISSING_W, PAD = 230, 260, 300, 120, 8


def font(size, bold=False):
    try:
        return ImageFont.truetype("C:/Windows/Fonts/msjhbd.ttc" if bold else "C:/Windows/Fonts/msjh.ttc", size)
    except OSError:  # shortcut: 非 Windows 沒有正黑體時中文會變方框，要跨平台再改成指定字型檔
        return ImageFont.load_default()


def wrap(text, fnt, width):
    lines, line = [], ""
    for ch in text:
        if fnt.getlength(line + ch) > width:
            lines.append(line)
            line = ""
        line += ch
    return lines + [line]


def fit(im, w, h):
    im = im.copy()
    im.thumbnail((w, h), Image.LANCZOS)
    return im


def happy_frames(gif, times):
    with Image.open(gif) as im:
        frames = [f.convert("RGB") for f in ImageSequence.Iterator(im)]
        duration = im.info.get("duration") or 50
    return [frames[min(int(round(t * 1000 / duration)), len(frames) - 1)] for t in times]


def content_box(frames, header=30):
    """所有影格非白色範圍的聯集（跳過預覽頂端的說明文字列），各版本裁同一塊，比例不變。"""
    boxes = [f.crop((0, header, *f.size)).convert("L").point(lambda v: 255 if v < 245 else 0).getbbox() for f in frames]
    boxes = [b for b in boxes if b] or [(0, 0, *frames[0].size)]
    pad = 6
    return (max(min(b[0] for b in boxes) - pad, 0), max(min(b[1] for b in boxes) + header - pad, 0),
            min(max(b[2] for b in boxes) + pad, min(f.width for f in frames)),
            min(max(b[3] for b in boxes) + header + pad, min(f.height for f in frames)))


def layer_cells(paths):
    """同一個畫布大小時用所有版本 alpha 範圍的聯集裁切，各版的比例與位置才對得起來。"""
    layers = {k: Image.open(p).convert("RGBA") for k, p in paths.items()}
    boxes = [im.getchannel("A").getbbox() for im in layers.values()]
    same = len({im.size for im in layers.values()}) == 1 and all(boxes)
    union = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)) if same else None
    cells = {}
    for k, im in layers.items():
        box = union or im.getchannel("A").getbbox() or (0, 0, *im.size)
        crop = im.crop(box)
        bg = Image.new("RGBA", crop.size, GREEN + (255,))
        cells[k] = fit(Image.alpha_composite(bg, crop).convert("RGB"), CELL_W - 2 * PAD, LAYER_H)
    return cells


def sheet(title, subtitle, columns, rows, row_labels, cell_h):
    """columns：[(版本, 來源路徑或 None)]；rows[r][c]：PIL 圖或 None。"""
    f_title, f_head, f_small = font(22, True), font(17, True), font(12)
    label_w = 70 if row_labels else 0
    widths = [CELL_W if src else MISSING_W for _, src in columns]
    path_lines = [wrap(src or "", f_small, w - 2 * PAD) for w, (_, src) in zip(widths, columns)]
    head_h, foot_h = 70, 16 * max(len(p) for p in path_lines) + 2 * PAD
    W = label_w + sum(widths)
    H = head_h + 30 + len(rows) * (cell_h + PAD) + foot_h
    page = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(page)
    d.text((PAD, 8), title, font=f_title, fill="black")
    d.text((PAD, 40), subtitle, font=f_small, fill="#555")
    x = label_w
    for c, ((version, src), w) in enumerate(zip(columns, widths)):
        d.rectangle([x, head_h, x + w - 1, H - 1], outline="#ccc", fill=None if src else "#eeeeee")
        d.text((x + PAD, head_h + 5), version, font=f_head, fill="black" if src else "#888")
        for r, row in enumerate(rows):
            y = head_h + 30 + r * (cell_h + PAD)
            if row[c] is not None:
                page.paste(row[c], (x + (w - row[c].width) // 2, y + (cell_h - row[c].height) // 2))
            elif r == len(rows) // 2:
                d.text((x + PAD, y + cell_h // 2), "沒有留存", font=f_head, fill="#888")
        for i, line in enumerate(path_lines[c]):
            d.text((x + PAD, H - foot_h + PAD + 16 * i), line, font=f_small, fill="#333")
        x += w
    for r, label in enumerate(row_labels):
        d.text((PAD, head_h + 30 + r * (cell_h + PAD) + cell_h // 2), label, font=f_head, fill="#333")
    return page


def build(out, versions, times, layer_names):
    out.mkdir(parents=True, exist_ok=True)
    index = []
    for key, (name, c) in CHARACTERS.items():
        dirs = [(label, ROOT / "output" / tpl.format(name=name, c=c)) for label, tpl in versions]
        rel = lambda p: p.relative_to(ROOT).as_posix() if p.exists() else None

        gifs = [(label, d / GIF) for label, d in dirs]
        frames = {label: happy_frames(p, times) for label, p in gifs if p.exists()}
        box = content_box([f for fs in frames.values() for f in fs])
        rows = [[fit(frames[label][r].crop(box), CELL_W - 2 * PAD, FRAME_H) if label in frames else None for label, _ in gifs]
                for r in range(len(times))]
        file = f"gallery_happy_{key}.png"
        sheet(f"{name}：Happy 動畫各版本對照", f"每欄是一個版本；各列是預覽 GIF 的 {'、'.join(f'{t:g}' for t in times)} 秒；欄底是來源檔案",
              [(label, rel(p)) for label, p in gifs], rows, [f"{t:g} 秒" for t in times], FRAME_H).save(out / file)
        index.append({"file": file, "character": name, "kind": "happy", "times_s": times, "versions": {label: rel(p) for label, p in gifs}})

        for layer in layer_names:
            pngs = [(label, d / "layers" / f"{layer}.png") for label, d in dirs]
            cells = layer_cells({label: p for label, p in pngs if p.exists()})
            file = f"gallery_layer_{layer}_{key}.png"
            sheet(f"{name}：圖層 {layer} 各版本對照（綠底）", "每欄是一個版本的同一個圖層，裁切範圍相同；欄底是來源檔案",
                  [(label, rel(p)) for label, p in pngs], [[cells.get(label) for label, _ in pngs]], [], LAYER_H).save(out / file)
            index.append({"file": file, "character": name, "kind": "layer", "layer": layer, "versions": {label: rel(p) for label, p in pngs}})
    (out / "gallery_index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    return index


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "reference" / "img")
    ap.add_argument("--version", action="append", default=[], metavar="標籤=路徑",
                    help="新增或取代一個版本，路徑相對於 output/，可用 {name}（角色資料夾）與 {c}（c1～c4）")
    ap.add_argument("--times", type=float, nargs=3, default=[0.6, 1.2, 1.8], help="取 Happy 預覽的三個時間點（秒）")
    ap.add_argument("--layers", nargs="+", default=["hair_back", "body"])
    args = ap.parse_args()
    versions = dict(VERSIONS)
    for spec in args.version:
        label, _, tpl = spec.partition("=")
        if not tpl:
            ap.error(f"--version 要寫成 標籤=路徑：{spec}")
        versions[label] = tpl
    for item in build(args.out, list(versions.items()), args.times, args.layers):
        kept = sum(v is not None for v in item["versions"].values())
        print(f"{args.out / item['file']}：{kept}/{len(item['versions'])} 個版本有留存")


if __name__ == "__main__":
    main()
