"""算圖比對（tasks 3.3）：同一個合成函式，分別用 v1.4.1 基準解法與官方 3.8 runtime 對新 JSON 取樣的骨頭世界矩陣算圖。

    python scripts/release/render_compare.py --new output/v1.5.0/acceptance --out docs/acceptance/v1.5.0/render_compare

每段動畫取 14 個時間點（首尾＋中間 12 個均勻點），輸出 <角色>__<動畫>.png 接觸表（舊｜新｜差異 ×8）與 render_compare.json。
判定（凍結，不得放寬）：差異像素（任一通道差 > 24/255）占「任一邊有畫到（alpha > 0）的像素」比例 ≤ 0.1% 為 PASS。
有 FAIL 時 exit 1，缺 Java／jar（BLOCKED）時 exit 2。
"""
import argparse
import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from character_to_spine import spine38_runtime  # noqa: E402
from baseline import OUT, SRC, _matrix, world_matrices  # noqa: E402  v1.4.1 解法（8e0f33e 原樣）

BASE_SAMPLES, OLD = OUT / "samples", SRC / "acceptance"

DIFF_LEVEL, RATIO = 24, 0.001  # 凍結
POINTS = 14  # 首尾 + 12 個均勻點
MAX_SIDE = 1024
THUMB = 240


def framing(meta, max_side):  # 同 preview.framing（複製，preview.py 正在改）
    bx, by, bw, bh = meta["bbox"]
    pad = int(bh * 0.3)
    scale = min(1.0, max_side / (max(bw, bh) + pad * 2))
    canvas = (round((bw + pad * 2) * scale), round((bh + pad * 2) * scale))
    return canvas, ((meta["origin"][0] - bx + pad) * scale, (meta["origin"][1] - by + pad) * scale), scale


def render(skel, frame, bones, images, canvas, origin, scale, cache):
    """frame：每根骨頭 [worldX, worldY, a, b, c, d]（y 向上）。依插槽順序合成在白底上，回傳 (uint8 RGB, alpha 0~1)。"""
    w, h = canvas
    to_canvas = np.array([[scale, 0, origin[0]], [0, -scale, origin[1]], [0, 0, 1]])
    skin, idx = skel["skins"][0]["attachments"], {b: i for i, b in enumerate(bones)}
    out, alpha = np.full((h, w, 3), 255.0), np.zeros((h, w))
    for slot in skel["slots"]:
        name = slot["attachment"]
        att = skin[slot["name"]][name]
        wx, wy, a, b, c, d = frame[idx[slot["bone"]]]
        key = (str(images), name)
        if key not in cache:
            img = np.array(Image.open(Path(images) / f"{name}.png").convert("RGBA")).astype(np.float32)
            img[..., :3] *= img[..., 3:4] / 255  # 預乘 alpha（同 preview.warp_slots）
            cache[key] = img
        img = cache[key]
        ih, iw = img.shape[:2]
        m = (to_canvas @ np.array([[a, b, wx], [c, d, wy], [0, 0, 1]])
             @ _matrix(att.get("x", 0), att.get("y", 0), att.get("rotation", 0), att.get("scaleX", 1), att.get("scaleY", 1))
             @ np.array([[1, 0, -iw / 2], [0, -1, ih / 2], [0, 0, 1]]))[:2]
        warped = cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LINEAR)
        wa = warped[..., 3] / 255
        out = warped[..., :3] + out * (1 - wa[..., None])
        alpha = wa + alpha * (1 - wa)
    return np.clip(np.round(out), 0, 255).astype(np.uint8), alpha


def frame_diff(img_o, a_o, img_n, a_n):
    diff = np.abs(img_o.astype(np.int16) - img_n.astype(np.int16)).max(axis=2)
    cover = (a_o > 0) | (a_n > 0)
    return int(diff.max()), float((diff > DIFF_LEVEL).sum() / max(int(cover.sum()), 1)), diff


def thumb(arr):
    im = Image.fromarray(arr)
    return im.resize((THUMB, max(1, round(im.height * THUMB / im.width))), Image.LANCZOS)


def compare_char(char, wd, out_dir):
    old_skel = json.loads((OLD / char / "spine" / "character.json").read_text(encoding="utf-8"))
    new_path = wd / "spine" / "character.json"
    new_skel = json.loads(new_path.read_text(encoding="utf-8"))
    bones = [b["name"] for b in old_skel["bones"]]
    durs = {n: a["duration"] for n, a in json.loads((BASE_SAMPLES / f"{char}.json").read_text(encoding="utf-8"))["animations"].items()}
    times = {n: [d * i / (POINTS - 1) for i in range(POINTS)] for n, d in durs.items()}
    got = spine38_runtime.sample(new_path, 60, times=times)
    if "status" in got:
        return [], f"{got['status']}：{got['detail']}", got["status"]
    meta_path = wd / "metadata.json" if (wd / "metadata.json").is_file() else OLD / char / "metadata.json"
    canvas, origin, scale = framing(json.loads(meta_path.read_text(encoding="utf-8")), MAX_SIDE)
    old_img, new_img = OLD / char / "spine" / "images", wd / "spine" / "images"
    if not new_img.is_dir():
        return [], f"缺少 {new_img}", "FAIL"
    rows, cache = [], {}
    for name, ts in times.items():
        if name not in got["animations"]:
            rows.append({"character": char, "animation": name, "status": "FAIL", "error": "新版缺少此動畫"})
            continue
        new_frames, sheet, worst_max, worst_ratio, worst_t = got["animations"][name]["frames"], [], 0, 0.0, None
        for t, fn in zip(ts, new_frames):
            w = world_matrices(old_skel, name, t)
            fo = [[w[b][0][2], w[b][1][2], w[b][0][0], w[b][0][1], w[b][1][0], w[b][1][1]] for b in bones]
            io, ao = render(old_skel, fo, bones, old_img, canvas, origin, scale, cache)
            inn, an = render(new_skel, fn, [b["name"] for b in new_skel["bones"]], new_img, canvas, origin, scale, cache)
            mx, ratio, diff = frame_diff(io, ao, inn, an)
            worst_max = max(worst_max, mx)
            if ratio >= worst_ratio:
                worst_ratio, worst_t = ratio, round(t, 4)
            sheet.append([io, inn, np.repeat(np.clip(diff * 8, 0, 255).astype(np.uint8)[..., None], 3, axis=2)])
        cells = [[thumb(x) for x in row] for row in sheet]
        ch = cells[0][0].height
        img = Image.new("RGB", (THUMB * 3, ch * len(cells)), "white")
        for r, row in enumerate(cells):
            for c, cell in enumerate(row):
                img.paste(cell, (c * THUMB, r * ch))
        sheet_path = out_dir / f"{char}__{name}.png"
        img.save(sheet_path)
        rows.append({"character": char, "animation": name, "times": [round(t, 4) for t in ts], "max_diff": worst_max,
                     "diff_ratio": worst_ratio, "worst_at": worst_t, "sheet": sheet_path.name,
                     "status": "PASS" if worst_ratio <= RATIO else "FAIL"})
    return rows, None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--new", required=True, help="v1.5.0 的 acceptance 資料夾（內含各角色工作目錄）")
    ap.add_argument("--out", default=str(ROOT / "docs" / "acceptance" / "v1.5.0" / "render_compare"))
    a = ap.parse_args()
    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    result = {"threshold": {"channel_diff_gt": DIFF_LEVEL, "diff_ratio_max": RATIO,
                            "denominator": "任一邊 alpha > 0 的像素"},
              "points_per_animation": POINTS, "max_side": MAX_SIDE,
              "old": "v1.4.1 解法（baseline.world_matrices）＋ v1.4.1 JSON 附件與 images",
              "new": "官方 spine-libgdx 3.8.99 取樣新 JSON ＋ 新 JSON 附件與 images", "errors": {}, "rows": []}
    status = "PASS"
    for base in sorted(BASE_SAMPLES.glob("*.json")):
        char, wd = base.stem, Path(a.new) / base.stem
        if not (wd / "spine" / "character.json").is_file():
            result["errors"][char], status = "找不到新版 character.json", "FAIL"
            continue
        rows, err, st = compare_char(char, wd, out_dir)
        if err:
            result["errors"][char] = err
            status = "BLOCKED" if st == "BLOCKED" and status != "FAIL" else "FAIL"
        result["rows"] += rows
        if any(r["status"] == "FAIL" for r in rows):
            status = "FAIL"
    result["status"] = status
    (out_dir / "render_compare.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in result["rows"]:
        print(f"{r['character']} / {r['animation']}: max_diff={r.get('max_diff')} diff_ratio={r.get('diff_ratio', 0):.6f} {r['status']}")
    print(f"render_compare：{status}（{len(result['rows'])} 段）→ {out_dir / 'render_compare.json'}")
    return {"PASS": 0, "FAIL": 1, "BLOCKED": 2}[status]


if __name__ == "__main__":
    sys.exit(main())
