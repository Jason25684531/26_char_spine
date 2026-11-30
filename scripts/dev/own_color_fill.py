"""產生「只用指定顏色來源延伸」的部件覆寫圖：被遮區由來源像素做邊緣延伸再模糊，原圖看得見的像素原樣保留。

python scripts/dev/own_color_fill.py <工作目錄> <部件> <輸出.png> [--red]

- 預設來源是這個部件自己看得見的像素；--red 改用角色附近的紅布像素（部件看得見的地方大多是別色裝飾時）。
- 只留最大的一塊（孤立的 1～數 px 小點會讓 layer_cleanliness 不合格）。
- 產生的是覆寫圖：用 `c2s prepare <圖> -w <工作目錄> --replace <部件>=<輸出.png>` 匯入後狀態是 replaced，
  不是補圖鏈自動通過的結果，報告要照實標示（DECISIONS D-101）。
shortcut: 只有平滑的顏色延伸，沒有紋理；露出的是有花紋的區域時不適用，那時要人工補畫。
"""
import argparse
from pathlib import Path

import cv2
import numpy as np
from PIL import Image


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("workdir")
    ap.add_argument("part")
    ap.add_argument("out")
    ap.add_argument("--red", action="store_true")
    a = ap.parse_args()
    wd = Path(a.workdir)
    src = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))
    vis = np.array(Image.open(wd / "masks" / f"{a.part}.visible.png")) > 0
    rep = np.array(Image.open(wd / "masks" / f"{a.part}.repair.png")) > 0
    near = cv2.dilate((vis | rep).astype(np.uint8), np.ones((61, 61), np.uint8)).astype(bool)
    ys, xs = np.nonzero(near)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    if a.red:
        hsv = cv2.cvtColor(src[..., :3], cv2.COLOR_RGB2HSV)
        known = ((hsv[..., 0] <= 6) | (hsv[..., 0] >= 174)) & (hsv[..., 1] > 140) & (hsv[..., 2] > 90) & (src[..., 3] > 250) & near
        known[y0 + int((y1 - y0) * 0.78):] = False  # 裙子的蕾絲與下襬不當來源
    else:
        known = vis & (src[..., 3] > 250)
    known = cv2.erode(known.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)[y0:y1, x0:x1]
    assert known.any(), "沒有可用的來源像素"
    fill = cv2.GaussianBlur(cv2.inpaint(src[y0:y1, x0:x1, :3].copy(), (~known).astype(np.uint8) * 255, 7, cv2.INPAINT_TELEA), (0, 0), 3)
    out = np.zeros_like(src)
    hid = rep & ~vis
    out[hid, :3] = np.pad(fill, ((y0, src.shape[0] - y1), (x0, src.shape[1] - x1), (0, 0)))[hid]
    out[hid, 3] = 255
    out[vis] = src[vis]
    n, lab, st, _ = cv2.connectedComponentsWithStats((out[..., 3] > 0).astype(np.uint8), connectivity=8)
    out[lab != 1 + int(st[1:, cv2.CC_STAT_AREA].argmax())] = 0
    Image.fromarray(out).save(a.out)
    print(a.out, "來源", int(known.sum()), "px，補", int(hid.sum()), "px")


if __name__ == "__main__":
    main()
