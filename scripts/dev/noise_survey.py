"""量測一批工作目錄裡每個圖層的雜訊（零碎小島、小破洞、半透明邊緣、邊緣染色），輸出 Markdown 表格。

python scripts/dev/noise_survey.py <工作目錄的上層資料夾> --out docs/acceptance/v1.4.0/noise_survey.md
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from character_to_spine import cleanliness, load_json


def survey(wd):
    """回傳 [(部件, 狀態, 量測)]。流程有記錄就用流程的量測；舊版輸出沒有紀錄時，從圖層與原圖重量（邊緣染色以各部件看得見的範圍量，
    破洞不排除原圖本來透明的地方，所以會偏高）。"""
    meta = load_json(wd / "metadata.json")
    src = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))[..., :3]
    visible = {p.name[:-len(".visible.png")]: np.array(Image.open(p)) > 0 for p in (wd / "masks").glob("*.visible.png")}
    rows = []
    for e in meta["parts"]:
        if "file" not in e:
            continue
        if "noise" in e:  # v1.4.0 起流程自己記錄（破洞已排除原圖本來透明的地方，染色只看緊貼前方部件的邊緣）
            rows.append((e["name"], e["status"], e["noise"]))
            continue
        mine = visible.get(e["name"])
        others = np.any([m for n, m in visible.items() if n != e["name"]], axis=0) if len(visible) > 1 else None
        bleed = cleanliness.bleed_ratio(src, mine, others) if mine is not None and others is not None else 0.0
        rows.append((e["name"], e["status"], cleanliness.measure(np.array(Image.open(wd / e["file"]).convert("RGBA")), bleed)))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    lines = ["# 圖層雜訊量測", "", f"來源：`{a.root}`。門檻見 `src/character_to_spine/cleanliness.py` 的 `LIMITS`。", "",
             "| 角色 | 部件 | 狀態 | 零碎小島 | 小破洞 | 半透明邊緣（px） | 邊緣染色 | 超過門檻 |", "|---|---|---|---|---|---|---|---|"]
    for wd in sorted(p for p in Path(a.root).iterdir() if (p / "metadata.json").exists()):
        for name, status, m in survey(wd):
            over = "、".join(cleanliness.LABELS[k] for k, v in cleanliness.LIMITS.items() if m[k] > v)
            lines.append(f"| {wd.name} | {name} | {status} | {m['islands']} | {m['pinholes']} | {m['fringe_px']} | {m['bleed']:.1%} | {over} |")
    Path(a.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(lines) - 6} 個圖層 → {a.out}")


if __name__ == "__main__":
    sys.exit(main())
