"""PERFORMANCE_FINAL.json → 兩張圖（Pillow；venv 沒有 matplotlib）：
  before_after.png：每個情境優化前後的中位數（橫條，含 P95 細線）
  stages.png：每個情境優化前後各階段的中位秒數（堆疊橫條）

    python scripts/release/perf_charts.py <PERFORMANCE_FINAL.json> <輸出資料夾>
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

COLORS = {"A": (150, 150, 150), "B": (31, 119, 180)}
STAGE_COLORS = [(31, 119, 180), (255, 127, 14), (44, 160, 44), (214, 39, 40), (148, 103, 189), (140, 86, 75), (227, 119, 194),
                (127, 127, 127), (188, 189, 34), (23, 190, 207), (57, 59, 121), (200, 200, 200), (174, 199, 232), (255, 187, 120),
                (152, 223, 138), (255, 152, 150), (197, 176, 213), (196, 156, 148), (247, 182, 210), (219, 219, 141), (158, 218, 229)]
LABELS = {"speed": "只改速度", "energy": "幅度（新值／調回交替）", "energy_up": "幅度加大（新值）", "energy_back": "幅度調回",
          "four": "四個參數一次", "four_up": "四個參數一起（新值）", "four_back": "四個參數調回", "replace_part": "替換部件",
          "warmup": "第一次套用（無紀錄）", "pipeline": "完整流程"}


def font(size):
    for name in ("msjh.ttc", "msjhbd.ttc", "mingliu.ttc", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def bars(rows, out, title):
    """rows：[(標籤, A 中位, A P95, B 中位, B P95)]，秒。"""
    f, fs = font(18), font(14)
    w, lh = 1100, 64
    h = 90 + lh * len(rows) + 40
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    d.text((20, 15), title, fill="black", font=f)
    x0, x1 = 330, w - 140
    top = max(max(r[2] or r[1], r[4] or r[3]) for r in rows) or 1
    scale = (x1 - x0) / top
    for i, (label, am, ap, bm, bp) in enumerate(rows):
        y = 70 + i * lh
        d.text((20, y + 14), label, fill="black", font=fs)
        for j, (m, p, side) in enumerate(((am, ap, "A"), (bm, bp, "B"))):
            yy = y + j * 24
            d.rectangle([x0, yy, x0 + max(1, m * scale), yy + 18], fill=COLORS[side])
            if p:
                d.line([x0 + m * scale, yy + 9, x0 + p * scale, yy + 9], fill="black", width=1)
            d.text((x0 + max(m, p or 0) * scale + 6, yy), f"{m:.1f} s", fill="black", font=fs)
    d.rectangle([20, h - 30, 34, h - 16], fill=COLORS["A"])
    d.text((40, h - 32), "優化前（基準）中位數（兩邊的細線都延伸到 P95）", fill="black", font=fs)
    d.rectangle([380, h - 30, 394, h - 16], fill=COLORS["B"])
    d.text((400, h - 32), "優化後中位數", fill="black", font=fs)
    img.save(out)


def stacked(rows, names, out, title):
    """rows：[(標籤, {階段: 秒})]。"""
    f, fs = font(18), font(13)
    w, lh = 1200, 40
    h = 90 + lh * len(rows) + 30 + 22 * ((len(names) + 3) // 4)
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    d.text((20, 15), title, fill="black", font=f)
    x0, x1 = 360, w - 90
    top = max(sum(v.values()) for _, v in rows) or 1
    scale = (x1 - x0) / top
    for i, (label, st) in enumerate(rows):
        y = 70 + i * lh
        d.text((20, y + 6), label, fill="black", font=fs)
        x = x0
        for k, n in enumerate(names):
            s = st.get(n, 0.0)
            if s > 0:
                d.rectangle([x, y, x + s * scale, y + 26], fill=STAGE_COLORS[k % len(STAGE_COLORS)])
                x += s * scale
        d.text((x + 6, y + 6), f"{sum(st.values()):.1f} s", fill="black", font=fs)
    y = 70 + len(rows) * lh + 20
    for k, n in enumerate(names):
        cx, cy = 20 + (k % 4) * 290, y + (k // 4) * 22
        d.rectangle([cx, cy, cx + 14, cy + 14], fill=STAGE_COLORS[k % len(STAGE_COLORS)])
        d.text((cx + 20, cy - 2), n, fill="black", font=fs)
    img.save(out)


def main():
    doc = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    rows, stage_rows, names = [], [], []
    for char, scen in doc["scenarios"].items():
        for s, r in scen.items():
            if not (r.get("A") and r.get("B") and r["A"].get("median") is not None and r["B"].get("median") is not None):
                continue
            rows.append((f"{char}：{LABELS.get(s, s)}", r["A"]["median"], r["A"].get("p95"), r["B"]["median"], r["B"].get("p95")))
            for side in ("A", "B"):
                st = r[side].get("stages") or {}
                names += [n for n in st if n not in names]
                stage_rows.append((f"{char}：{LABELS.get(s, s)} {'前' if side == 'A' else '後'}", st))
    bars(rows, out / "before_after.png", "Character-to-Spine v1.5.1 套用參數與完整流程：優化前後（秒，中位數）")
    stacked(stage_rows, names, out / "stages.png", "各階段耗時（中位秒數，前＝基準、後＝優化）")
    print(out / "before_after.png", out / "stages.png")


if __name__ == "__main__":
    main()
