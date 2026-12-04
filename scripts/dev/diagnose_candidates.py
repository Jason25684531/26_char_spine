"""快取診斷：See-through 補圖候選不通過，是模型畫錯（圖層本身），還是整合取錯（歸屬、範圍）。只讀既有檔案，不啟動分解。

python scripts/dev/diagnose_candidates.py <工作目錄>... [--out diagnosis.md]
每個部件的每個 See-through 候選量四類證據（不只看顏色）：
  顏色：候選在部件看得見的實心像素上與原圖的平均誤差（同 fusion 的 visible_mae）
  結構：被遮區裡候選的連通區塊數、最大區塊佔比（碎成很多塊＝圖層把別的東西的碎片帶了進來）
  材質：被遮區裡「不像部件自己、而且像那個像素前面的部件」的比例（圖層把遮擋物畫了進來）
  輪廓：前面部件在被遮區內的邊緣，有多少比例在候選裡也出現同樣的邊緣（圖層把遮擋物的輪廓畫了進來）
初步分類：任一項超過門檻＝模型；四項都正常但目視不通過＝整合（範圍、歸屬或融合）。最後結論以目視判定為準。
需要工作目錄裡的 masks/（v1.3.1 的像素歸屬）與 provenance；缺少時回報，不自行補跑。
"""
import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from character_to_spine import load_json, material  # noqa: E402
from character_to_spine.fusion import VISIBLE_MAE_MAX  # noqa: E402
from character_to_spine.gen_repair import load_provenance, overrides_dir  # noqa: E402

PIECES_MAX = 0.7      # 最大區塊佔被遮區候選的比例低於這個值：碎片化
COPIED_MAX = 0.15     # 抄自遮擋物的比例
ECHO_MAX = 0.3        # 遮擋物輪廓重現率


def measure(src, cand, vis, hidden, owner, me):
    """四類證據。src、cand：原圖與候選（同尺寸 RGBA）；vis、hidden：部件看得見與被遮住的範圍；owner：歸屬索引（-1＝無）。"""
    op = cand[..., 3] > 128
    solid = vis & (src[..., 3] > 200) & op
    err = np.abs(cand[..., :3].astype(np.float32) - src[..., :3]).mean(-1) / 255
    color = float(err[solid].mean()) if solid.any() else 1.0
    fill = hidden & op
    n, lab, stats, _ = cv2.connectedComponentsWithStats(fill.astype(np.uint8))
    areas = stats[1:, cv2.CC_STAT_AREA] if n > 1 else np.array([0])
    largest = float(areas.max() / max(1, areas.sum()))
    pal_me = material.palette(src[..., :3], vis & (src[..., 3] > 200))
    bad = material.foreign(cand[..., :3], fill, pal_me)
    copied = np.zeros_like(bad)
    for j in np.unique(owner[bad]):
        if j < 0 or j == me:
            continue
        pal = material.palette(src[..., :3], (owner == j) & (src[..., 3] > 200))
        if pal is not None:
            at = bad & (owner == j)
            copied |= at & ~material.foreign(cand[..., :3], at, pal)
    gray = lambda a: cv2.cvtColor(np.ascontiguousarray(a[..., :3]), cv2.COLOR_RGB2GRAY)  # noqa: E731
    inner = cv2.erode(fill.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)  # 不算被遮區自己的邊界（接縫）
    src_edge = (cv2.Canny(gray(src), 60, 140) > 0) & inner
    cand_edge = cv2.dilate((cv2.Canny(gray(cand), 60, 140) > 0).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    echo = float((src_edge & cand_edge).sum() / src_edge.sum()) if src_edge.sum() >= 20 else 0.0
    return {"color": round(color, 4), "pieces": int(n - 1), "largest": round(largest, 4),
            "copied": round(float(copied.sum() / max(1, fill.sum())), 4), "echo": round(echo, 4), "hidden_px": int(fill.sum())}


def classify(m):
    model = []
    if m["color"] > VISIBLE_MAE_MAX:
        model.append("顏色：看得見的部分被改畫")
    if m["largest"] < PIECES_MAX and m["pieces"] > 1:
        model.append("結構：被遮區碎成多塊")
    if m["copied"] > COPIED_MAX:
        model.append("材質：畫了遮擋物")
    if m["echo"] > ECHO_MAX:
        model.append("輪廓：畫了遮擋物的輪廓")
    return ("模型", model) if model else ("整合或無明顯問題", [])


def diagnose(wd):
    wd = Path(wd)
    if not (wd / "masks" / "ownership.json").exists() or not (wd / "parts.json").exists():
        return None, "沒有 masks/（v1.3.1 像素歸屬）或 parts.json：沒有快取可診斷，不自行執行分解"
    src = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))
    info = load_json(wd / "masks" / "ownership.json")["parts"]
    index = np.array(Image.open(wd / "masks" / "ownership.png"))
    owner = np.where((index > 0) & (index < 255), index.astype(np.int32) - 1, -1)
    odir = overrides_dir(wd, load_json(wd / "parts.json"))
    prov = load_provenance(odir)
    rows = []
    for name, rec in prov["parts"].items():
        if name not in info:
            continue
        me = info[name]["index"] - 1
        vis = np.array(Image.open(wd / "masks" / f"{name}.visible.png")) > 0
        hidden = np.array(Image.open(wd / "masks" / f"{name}.repair.png")) > 0
        for i, a in enumerate(rec["attempts"]):
            if a.get("source") != "seethrough" or not a.get("file") or not (odir / a["file"]).exists():
                continue
            cand = np.array(Image.open(odir / a["file"]).convert("RGBA"))
            if cand.shape[:2] != src.shape[:2]:
                continue
            m = measure(src, cand, vis, hidden, owner, me)
            kind, why = classify(m)
            review = (a.get("review") or {})
            rows.append({"part": name, "attempt": i + 1, "strategy": a.get("strategy"), "numeric": a.get("verdict"),
                         "visual": review.get("verdict"), "visual_note": review.get("note"), "kind": kind, "why": why, **m})
    return rows, None


def table(wd, rows):
    lines = [f"### {Path(wd).name}", "", "| 部件 | 第幾次 | 策略 | 數值 | 目視 | 顏色 | 區塊（最大佔比） | 抄遮擋物 | 輪廓重現 | 量測初判 | 目視結論 |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        initial = r["kind"] + (f"（{'；'.join(r['why'])}）" if r["why"] else "")
        lines.append(f"| {r['part']} | {r['attempt']} | {r['strategy']} | {r['numeric']} | {r['visual'] or '未判定'} | {r['color']} | "
                     f"{r['pieces']}（{r['largest']:.0%}） | {r['copied']:.0%} | {r['echo']:.0%} | {initial} | {r['visual_note'] or '—'} |")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("workdirs", nargs="+")
    ap.add_argument("--out")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    parts = []
    for wd in a.workdirs:
        rows, problem = diagnose(wd)
        parts.append(f"### {Path(wd).name}\n\n{problem}" if problem else table(wd, rows))
    text = "\n\n".join(parts)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
