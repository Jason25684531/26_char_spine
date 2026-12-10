"""角色檢視圖（tasks 7.4）：對一個工作目錄輸出人工驗收要看的圖。只寫 --out，不改工作目錄的其他檔案。

    python scripts/release/art_views.py <工作目錄> [--out <資料夾>] [--check <c2s check --out 存的 JSON>]

--out 預設是 <工作目錄>/review（R 線組裝腳本讀這個位置）。輸出（同樣的輸入重跑得到同樣的檔案）：
- layers_before/：第一次執行時的 layers/ 複本（修復前分層）。已存在就不動，修復後重跑不會蓋掉
- parts/<部件>_white.png、_dark.png、_checker.png：部件圖層在白底、深灰底、棋盤格上
- fill_range.png：補圖範圍，每個部件一格。綠＝原圖可見且與原圖相同，黃＝原圖可見但被改過，洋紅＝原圖看不到（補圖）
- exploded.png：爆炸圖（各部件依中心離角色中心的方向外推，標 z、名稱與外框）
- defects.png：c2s check 的 defects 以 bbox 框出並標「種類:部件」（座標為原圖像素）
- composite.png：圖層依 z 疊在白底（初始姿勢）；source.png：原圖
- views.json：每個部件的像素統計、使用的缺陷清單與檔案列表
沒給 --check 時直接跑 quality.check（完整模式，與 c2s check 相同，較慢）。
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from character_to_spine import load_json, save_json  # noqa: E402

WHITE, DARK = 255, 48
CHECKER = (204, 153, 16)  # 兩種灰與格子邊長（px）
PAD = 8
SAME = 0.06 * 255  # 與 fusion 判定「和原圖幾乎相同」的門檻相同：平均通道差在這以內算「與原圖幾乎相同」
KEPT, ALTERED, REPAIRED = (40, 190, 80), (240, 190, 0), (230, 40, 200)
KIND_COLORS = {"fragment": (255, 0, 0), "residue": (255, 120, 0), "protected": (200, 0, 200), "intrudes": (0, 90, 255),
               "uncovered": (0, 170, 170), "foreign": (255, 0, 120), "overfill": (140, 0, 255)}


def load(wd):
    """(原圖 RGBA, [(metadata 部件項, 圖層 RGBA)] 依 z 由後到前)。圖層的位置是 (x, y)，座標為原圖像素。"""
    wd = Path(wd)
    src = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))
    order = sorted(load_json(wd / "metadata.json")["parts"], key=lambda e: e["z"])
    return src, [(e, np.array(Image.open(wd / e["file"]).convert("RGBA"))) for e in order if (wd / e["file"]).exists()]


def on_canvas(e, lay, shape):
    """圖層放回原圖大小的畫布（與 quality._setup_defects 相同的裁切方式）。"""
    h, w = shape
    out = np.zeros((h, w, 4), np.uint8)
    crop = lay[:h - e["y"], :w - e["x"]]
    out[e["y"]:e["y"] + crop.shape[0], e["x"]:e["x"] + crop.shape[1]] = crop
    return out


def checker(h, w):
    a, b, s = CHECKER
    yy, xx = np.indices((h, w)) // s
    return np.repeat(np.where((yy + xx) % 2 == 0, a, b)[..., None], 3, axis=2).astype(float)


def over(rgba, bg):
    """RGBA 疊在 RGB 背景上（背景為純量或 HxWx3）。"""
    a = rgba[..., 3:4].astype(float) / 255
    return np.clip(rgba[..., :3] * a + np.broadcast_to(bg, rgba[..., :3].shape) * (1 - a) + 0.5, 0, 255).astype(np.uint8)


def extent(wd, e, lay, src):
    """部件圖層每個不透明像素的來源分類（圖層座標）：kept／altered／repaired 三個布林陣列。
    原圖可見區取 masks/<部件>.visible.png；沒有遮罩時以「與原圖幾乎相同」當可見。"""
    y0, x0, (lh, lw) = e["y"], e["x"], lay.shape[:2]
    fit = lambda a: np.pad(a, [(0, lh - a.shape[0]), (0, lw - a.shape[1])] + [(0, 0)] * (a.ndim - 2))  # 超出畫布的部分當透明
    sub = fit(src[y0:y0 + lh, x0:x0 + lw])
    opaque = lay[..., 3] > 127
    same = (np.abs(lay[..., :3].astype(int) - sub[..., :3]).mean(axis=2) <= SAME) & (sub[..., 3] > 127)
    mp = Path(wd) / "masks" / f"{e['name']}.visible.png"
    vis = fit(np.array(Image.open(mp).convert("L"))[y0:y0 + lh, x0:x0 + lw] > 127) if mp.exists() else same
    return opaque & vis & same, opaque & vis & ~same, opaque & ~vis


def _label(draw, xy, text, color):
    x, y = xy
    box = draw.textbbox((x, y), text)
    draw.rectangle([box[0] - 2, box[1] - 1, box[2] + 2, box[3] + 1], fill=(255, 255, 255))
    draw.text((x, y), text, fill=color)


def exploded(layers, k=0.6, margin=24):
    """各部件中心沿著離角色中心的方向外推 k 倍距離。回傳 RGB 圖。"""
    boxes = [(e["x"], e["y"], lay.shape[1], lay.shape[0]) for e, lay in layers]
    cx = (min(b[0] for b in boxes) + max(b[0] + b[2] for b in boxes)) / 2
    cy = (min(b[1] for b in boxes) + max(b[1] + b[3] for b in boxes)) / 2
    moved = [(round(x + (x + bw / 2 - cx) * k), round(y + (y + bh / 2 - cy) * k), bw, bh) for x, y, bw, bh in boxes]
    ox, oy = min(m[0] for m in moved) - margin, min(m[1] for m in moved) - margin
    cw, ch = max(m[0] + m[2] for m in moved) - ox + margin, max(m[1] + m[3] for m in moved) - oy + margin
    img = Image.fromarray(checker(ch, cw).astype(np.uint8)).convert("RGBA")
    for (e, lay), (x, y, bw, bh) in zip(layers, moved):
        img.alpha_composite(Image.fromarray(lay), (x - ox, y - oy))
    img = img.convert("RGB")
    draw = ImageDraw.Draw(img)
    palette = list(KIND_COLORS.values())
    for i, ((e, _), (x, y, bw, bh)) in enumerate(zip(layers, moved)):
        color = palette[i % len(palette)]
        draw.rectangle([x - ox, y - oy, x - ox + bw - 1, y - oy + bh - 1], outline=color, width=2)
        _label(draw, (x - ox + 3, y - oy + 3), f"{e['z']}:{e['name']}", color)
    return img


def sheet(tiles, max_w, gap=12, title_h=14):
    """[(標題, RGB 陣列)] 依序排成多列（每列寬不超過 max_w），標題在每格上方。"""
    rows, row, w = [], [], 0
    for t in tiles:
        if row and w + t[1].shape[1] + gap > max_w:
            rows.append(row)
            row, w = [], 0
        row.append(t)
        w += t[1].shape[1] + gap
    rows.append(row)
    W = max(sum(a.shape[1] + gap for _, a in r) for r in rows) + gap
    H = sum(max(a.shape[0] for _, a in r) + title_h + gap for r in rows) + gap
    img = Image.new("RGB", (W, H), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    y = gap
    for r in rows:
        x = gap
        for title, a in r:
            draw.text((x, y), title, fill=(0, 0, 0))
            img.paste(Image.fromarray(a), (x, y + title_h))
            x += a.shape[1] + gap
        y += max(a.shape[0] for _, a in r) + title_h + gap
    return img


def composite(layers, shape):
    h, w = shape
    img = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    for e, lay in layers:
        img.alpha_composite(Image.fromarray(on_canvas(e, lay, shape)))
    return img.convert("RGB")


def defect_marks(base, defects):
    img = base.copy()
    draw = ImageDraw.Draw(img)
    for d in defects:
        if not d.get("bbox"):
            continue
        x, y, w, h = d["bbox"]
        color = KIND_COLORS.get(d["kind"], (255, 0, 0))
        draw.rectangle([x, y, x + w - 1, y + h - 1], outline=color, width=2)
        _label(draw, (x + 2, max(0, y - 12)), f"{d['kind']}:{d.get('part')}" + (f"@{d['animation']}" if d.get("animation") else ""), color)
    return img


def render(wd, out, check):
    """寫出全部檢視圖到 out，回傳 views.json 的內容。check：c2s check 的結果（含 defects）。"""
    wd, out = Path(wd), Path(out)
    (out / "parts").mkdir(parents=True, exist_ok=True)
    if not (out / "layers_before").exists():
        shutil.copytree(wd / "layers", out / "layers_before")
    src, layers = load(wd)
    shape = src.shape[:2]
    stats, tiles = {}, []
    for e, lay in layers:
        n = e["name"]
        padded = np.pad(lay, ((PAD, PAD), (PAD, PAD), (0, 0)))
        ph, pw = padded.shape[:2]
        Image.fromarray(over(padded, WHITE)).save(out / "parts" / f"{n}_white.png")
        Image.fromarray(over(padded, DARK)).save(out / "parts" / f"{n}_dark.png")
        Image.fromarray(over(padded, checker(ph, pw))).save(out / "parts" / f"{n}_checker.png")
        kept, altered, repaired = extent(wd, e, lay, src)
        gray = over(lay, WHITE).mean(axis=2, keepdims=True).repeat(3, axis=2)
        tint = gray.copy()
        for m, c in ((kept, KEPT), (altered, ALTERED), (repaired, REPAIRED)):
            tint[m] = gray[m] * 0.45 + np.array(c) * 0.55
        stats[n] = {"z": e["z"], "bbox": [e["x"], e["y"], lay.shape[1], lay.shape[0]], "opaque_px": int((lay[..., 3] > 127).sum()),
                    "kept_px": int(kept.sum()), "altered_px": int(altered.sum()), "repaired_px": int(repaired.sum())}
        tiles.append((f"{n}  kept {stats[n]['kept_px']}  altered {stats[n]['altered_px']}  repaired {stats[n]['repaired_px']}",
                      tint.astype(np.uint8)))
    sheet(tiles, max(2 * shape[1], max(t.shape[1] for _, t in tiles))).save(out / "fill_range.png")
    base = composite(layers, shape)
    base.save(out / "composite.png")
    Image.fromarray(src).save(out / "source.png")
    exploded(layers).save(out / "exploded.png")
    defects = check.get("defects", [])
    defect_marks(base, defects).save(out / "defects.png")
    views = {"workdir": str(wd), "check_status": check.get("status"), "check_mode": check.get("mode"), "parts": stats,
             "defects": defects, "files": sorted(p.relative_to(out).as_posix() for p in out.rglob("*.png"))}
    save_json(out / "views.json", views)
    return views


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("workdir")
    ap.add_argument("--out", help="輸出資料夾，預設 <工作目錄>/review")
    ap.add_argument("--check", help="c2s check --out 存下的 JSON；沒給時直接跑 quality.check")
    a = ap.parse_args(argv)
    if a.check:
        check = load_json(a.check)
    else:
        from character_to_spine import quality
        check = quality.check(a.workdir)
    out = a.out or str(Path(a.workdir) / "review")
    views = render(a.workdir, out, check)
    print(json.dumps({"out": out, "parts": len(views["parts"]), "defects": len(views["defects"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
