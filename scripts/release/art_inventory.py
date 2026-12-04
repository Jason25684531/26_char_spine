"""缺陷盤點（tasks 7.2／7.3 的前置）：只用程式量測圖層，不目視。給 G 線校準純度門檻、H 線修復用。

    python scripts/release/art_inventory.py --out <資料夾> <工作目錄> [<工作目錄> ...]

寫出 <資料夾>/defect_inventory.json 與 defect_inventory.md。每筆：角色、部件、量測種類、使用者回報的問題類型（對得上時）、
像素數、bbox（原圖像素 [x, y, 寬, 高]）、量測方法。只讀工作目錄與 See-through 快取，不寫入。

量測（每個部件圖層的不透明像素，alpha > 127）：
- copied_foreign：圖層在自己的原圖可見區外（visible 遮罩外擴 3 px），內容卻與原圖幾乎相同，且歸屬圖說那裡屬於別的部件
  ＝把別的部件的原圖像素帶進來（design D5 來源 1）
- seg_foreign：圖層在自己的可見區內，但 See-through 分割（與歸屬圖不同源）在那裡最上層的標籤只對應到別的部件（D5 來源 2）
- skin_visible／skin_repaired：顏色落在這個角色的膚色範圍（See-through「face」為最上層標籤的像素，k-means 3 群取最大群，
  Lab 5～95 百分位 ±4），分可見區與補圖區
- fragment／detached_piece：不連到最大塊的連通區塊，面積小於／不小於圖層的 quality.FRAGMENT_FRAC（5%）
- abnormal_color：補圖區（可見區外）中與該部件可見區主要顏色（Lab k-means 8 色）色差 > 20 的連通區塊
- gap：See-through 完整輪廓（masks/<部件>.amodal.png）內、角色不透明、圖層卻透明；以及圖層內部被包住的透明洞
連通區塊小於 MIN_PX 的不列（柔邊與一兩個像素的雜點）。
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).parent))
from art_views import SAME, load, on_canvas  # noqa: E402
from character_to_spine import load_json, quality, save_json  # noqa: E402

MIN_PX = 20
EDGE = 3          # 可見區外擴（px）：柔邊與兩部件交界不算
DE_ABNORMAL = 20  # Lab 色差
SKIN_MARGIN = 4
NEAR = 15         # skin_near：離別的部件看得見的膚色多近（px）
FACE_PARTS = ("eyewhite", "irides", "mouth", "nose", "eyebrow", "eyelash")  # face 標籤內不是皮膚的標籤
ISSUES = {
    "arm_has_guitar_or_pattern": "手臂含吉他／琴弦／胸口花紋",
    "guitar_has_finger_or_gap": "吉他含手指或琴身缺口",
    "head_top_fragment": "頭頂碎片",
    "hair_back_skin": "後髮含膚色",
    "body_abnormal_patch": "身體大面積異常色塊",
    "skirt_has_leg": "裙子含腿部像素",
}


def blobs(mask, min_px=MIN_PX):
    """mask 中面積 ≥ min_px 的 8 連通區塊：[(像素數, [x, y, 寬, 高])]，由大到小。"""
    n, _, s, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), 8)
    return sorted(((int(s[i, 4]), [int(v) for v in s[i, :4]]) for i in range(1, n) if s[i, 4] >= min_px), reverse=True)


def union(boxes):
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    return [x0, y0, max(b[0] + b[2] for b in boxes) - x0, max(b[1] + b[3] for b in boxes) - y0]


def dilate(mask, r):
    return cv2.dilate(mask.astype(np.uint8), np.ones((2 * r + 1, 2 * r + 1), np.uint8)).astype(bool)


def in_box(L, box):
    return np.all((L >= box[0]) & (L <= box[1]), axis=2)


def lab(rgb):
    return cv2.cvtColor(np.ascontiguousarray(rgb[..., :3]).astype(np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)


def seethrough_tags(wd, src):
    """See-through 分解快取中每個像素最上層（深度最小）的標籤；沒有快取時回 None。回傳 (標籤圖, 標籤名稱表, {標籤: 遮罩})。"""
    from character_to_spine import seethrough as st
    meta = load_json(wd / "metadata.json").get("seethrough") or {}
    if meta.get("status") != "ok":
        return None
    h = st.home()
    ladder = st.pick_configs(st.hardware())
    _, data = st._cleared_png(wd / "source_rgba.png")
    commit = st.repo_commit(h)
    for seed in meta.get("seeds", [st.SEED]):
        key = hashlib.sha256(data + f"|{commit}|{seed}|{[(c['name'], c['resolution']) for c in ladder]}".encode()).hexdigest()[:20]
        d = h / "cache" / key / "src"
        if d.is_dir():
            layers = st.load_layers(d, (src.shape[1], src.shape[0]))
            names = sorted(layers)
            depth = np.stack([np.where(layers[t][0][..., 3] > 128, layers[t][1], 2.0) for t in names])
            top = np.where(depth.min(axis=0) < 2.0, depth.argmin(axis=0), -1)
            return top, names, {t: layers[t][0][..., 3] > 128 for t in names}, {"seed": seed, "cache": str(d)}
    return None


def tag_parts(own_parts, names):
    """標籤 -> 對應的部件集合（ownership.json 的 layers 欄位）。"""
    out = {t: set() for t in names}
    for p, info in own_parts.items():
        for t in info.get("layers", []):
            out.setdefault(t, set()).add(p)
    return out


def skin_box(src, seg):
    if seg is None or "face" not in seg[2]:
        return None
    m = seg[2]["face"] & (src[..., 3] == 255)
    for t in FACE_PARTS:
        if t in seg[2]:
            m &= ~seg[2][t]
    m &= seg[0] == seg[1].index("face")  # 只取 face 是最上層標籤的像素（被頭髮蓋住的不算）
    if m.sum() < 200:
        return None
    v = lab(src)[m]
    # face 標籤也含輪廓線、陰影與髮絲：取 k-means 3 群中最大的一群當膚色，範圍＝該群 5～95 百分位 ±4
    _, lbl, _ = cv2.kmeans(v, 3, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0), 2, cv2.KMEANS_PP_CENTERS)
    core = v[lbl.ravel() == np.bincount(lbl.ravel()).argmax()]
    return np.percentile(core, 5, axis=0) - SKIN_MARGIN, np.percentile(core, 95, axis=0) + SKIN_MARGIN


def measure(wd):
    """一個角色工作目錄的所有量測紀錄。"""
    wd = Path(wd)
    src, layers = load(wd)
    shape = src.shape[:2]
    own_doc = load_json(wd / "masks" / "ownership.json")
    owner = np.array(Image.open(wd / "masks" / "ownership.png"))
    index = {info["index"]: p for p, info in own_doc["parts"].items()}
    seg = seethrough_tags(wd, src)
    t2p = tag_parts(own_doc["parts"], seg[1]) if seg else {}
    skin = skin_box(src, seg)
    src_lab = lab(src)
    skin_near = {}
    if skin is not None:
        src_skin = in_box(src_lab, skin) & (src[..., 3] == 255)
        for e, _ in layers:
            vp = wd / "masks" / f"{e['name']}.visible.png"
            if vp.exists() and (m := (np.array(Image.open(vp).convert("L")) > 127) & src_skin).sum() >= 50:
                skin_near[e["name"]] = dilate(m, NEAR)
    char = wd.name
    recs = []

    def add(part, kind, mask, method, other=None, extra=None, min_px=MIN_PX):
        found = blobs(mask, min_px)
        if found:
            recs.append({"character": char, "part": part, "kind": kind, "other_part": other,
                         "px": sum(p for p, _ in found), "bbox": union([b for _, b in found]),
                         "blobs": [{"px": p, "bbox": b} for p, b in found[:5]], "method": method, **(extra or {})})

    for e, lay in layers:
        n = e["name"]
        full = on_canvas(e, lay, shape)
        opaque = full[..., 3] > 127
        vp = wd / "masks" / f"{n}.visible.png"
        vis = np.array(Image.open(vp).convert("L")) > 127 if vp.exists() else np.zeros(shape, bool)
        outside = opaque & ~dilate(vis, EDGE)
        same = (np.abs(full[..., :3].astype(int) - src[..., :3]).mean(axis=2) <= SAME) & (src[..., 3] == 255)
        for idx, p in index.items():
            if p != n:
                add(n, "copied_foreign", outside & same & (owner == idx),
                    "圖層像素在自身 visible 遮罩（外擴 3 px）外、與原圖平均通道差 ≤ 0.06，且 ownership.png 屬於 other_part", p)
        if seg:
            top, names = seg[0], seg[1]
            inside = opaque & vis & ~dilate(~vis, EDGE)  # 可見區內部，交界 3 px 不算
            for i, t in enumerate(names):
                ps = t2p.get(t, set())
                if ps and n not in ps:
                    add(n, "seg_foreign", inside & (top == i), f"See-through 最上層標籤「{t}」只對應 {sorted(ps)}，"
                        f"像素卻在本部件 visible 遮罩內（交界 3 px 不算）", ",".join(sorted(ps)), {"tag": t})
        if skin is not None:
            is_skin = opaque & in_box(lab(full), skin)
            add(n, "skin_visible", is_skin & vis, "顏色在膚色 Lab 範圍內，位於可見區")
            add(n, "skin_repaired", is_skin & ~vis, "顏色在膚色 Lab 範圍內，位於可見區外（補圖）")
            for p, near in skin_near.items():
                if p != n:
                    add(n, "skin_near", is_skin & near, f"膚色像素，距 other_part 在原圖看得見的膚色像素 ≤ {NEAR} px"
                        "（手指、腿、臉被帶進別的部件的候選）", p)
        n_cc, lbl, st_, _ = cv2.connectedComponentsWithStats(opaque.astype(np.uint8), 8)
        if n_cc > 2:
            big = int(st_[1:, 4].argmax()) + 1
            top_y, hgt, small = st_[big, 1], st_[big, 3], quality.FRAGMENT_FRAC * opaque.sum()
            others = [i for i in range(1, n_cc) if i != big]
            for kind, ids, how in (("fragment", [i for i in others if st_[i, 4] < small], "面積 < 圖層 5%"),
                                   ("detached_piece", [i for i in others if st_[i, 4] >= small], "面積 ≥ 圖層 5%")):
                add(n, kind, np.isin(lbl, ids) & opaque, f"不連到最大塊的 8 連通區塊，{how}（quality.FRAGMENT_FRAC）", min_px=4,
                    extra={"main_bbox": [int(v) for v in st_[big, :4]],
                           "near_top": bool(any(st_[i, 1] < top_y + 0.25 * hgt for i in ids if st_[i, 4] >= 4))})
        kept = opaque & vis & same
        if outside.sum() >= MIN_PX and kept.sum() >= 50:
            samp = src_lab[kept][:: max(1, int(kept.sum()) // 20000)]
            _, _, centers = cv2.kmeans(samp, min(8, len(samp)), None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0),
                                       2, cv2.KMEANS_PP_CENTERS)
            L = lab(full)
            de = np.full(shape, 0.0, np.float32)
            de[outside] = np.sqrt(((L[outside][:, None, :] - centers[None]) ** 2).sum(axis=2)).min(axis=1)
            add(n, "abnormal_color", outside & (de > DE_ABNORMAL), "補圖區（visible 外擴 3 px 之外）像素與本部件原圖可見區"
                f"主要顏色（Lab k-means 8 色）的最小色差 > {DE_ABNORMAL}", min_px=max(100, int(0.005 * opaque.sum())))
        ap = wd / "masks" / f"{n}.amodal.png"
        if ap.exists():
            amodal = np.array(Image.open(ap).convert("L")) > 127
            add(n, "gap", amodal & ~opaque & (src[..., 3] > 127), "See-through 完整輪廓（masks/<部件>.amodal.png）內、"
                "角色不透明，圖層卻透明")
        filled = np.pad(opaque, 1).astype(np.uint8)  # 外圍多一圈透明，從角落灌水就是「外部」
        cv2.floodFill(filled, None, (0, 0), 2)
        add(n, "hole", filled[1:-1, 1:-1] == 0, "圖層內部被不透明像素包住的透明洞")
    for r in recs:
        r["issue"] = classify(r)
    return recs, {"parts": [e["name"] for e, _ in layers], "seethrough": seg[3] if seg else None, "skin_lab_box": [b.round(1).tolist() for b in skin] if skin else None}


def classify(r):
    """對應到使用者指出的問題類型（依部件名稱與量測種類，沒有角色專屬條件）。"""
    # 單看膚色範圍不分派：木吉他、淺色裙子本身就落在膚色範圍內；要靠近別的部件看得見的膚色（skin_near）才算
    p, k, o = r["part"], r["kind"], r.get("other_part") or ""
    foreign = k in ("copied_foreign", "seg_foreign", "skin_near")
    if "arm" in p and k in ("copied_foreign", "seg_foreign") and ("guitar" in o or "body" in o):
        return "arm_has_guitar_or_pattern"
    if "guitar" in p and ((foreign and ("arm" in o or "hand" in o)) or k in ("gap", "hole", "detached_piece")):
        return "guitar_has_finger_or_gap"
    if r.get("near_top") and ((k == "fragment" and any(s in p for s in ("head", "hair", "crown", "hat")))
                              or (k == "detached_piece" and p == "head")):  # 後髮常是左右兩大塊，大塊只對頭部算
        return "head_top_fragment"
    if "hair_back" in p and (k == "skin_repaired" or (foreign and "head" in o)):
        return "hair_back_skin"
    if p == "body" and k in ("abnormal_color", "copied_foreign"):
        return "body_abnormal_patch"
    if "skirt" in p and foreign and "leg" in o:
        return "skirt_has_leg"
    return None


def markdown(doc):
    lines = ["# 缺陷盤點（程式量測，未目視）", "", f"產生：`{doc['command']}`", "",
             "量測方法見 `scripts/release/art_inventory.py` 開頭說明；每筆的 `method` 欄位寫明判定條件。座標為原圖像素 [x, y, 寬, 高]。",
             "量測結果是候選，不是結論：See-through 分割與膚色範圍本身會錯，需視覺審查確認（目前未取得送圖授權）。",
             "限制：(1) 歸屬圖與 See-through 都把某些像素判給同一個錯的部件時（例如琴弦同時被判成手臂），seg_foreign 量不到，"
             "copied_foreign 也量不到（那些像素在該部件自己的可見區內）。(2) 單看膚色範圍不分派問題類型：木吉他、淺色裙子本身就在膚色範圍內；"
             "分派用 skin_near（靠近別的部件看得見的膚色）。(3) 沒有 See-through 快取的角色只量 copied_foreign、fragment、"
             "detached_piece、abnormal_color、gap（無 amodal 時不量）、hole。(4) abnormal_color 量的是補圖區與本部件可見色的差，"
             "部件本來就有、但可見區沒出現的顏色也會被列入。", "",
             "## 使用者指出的問題 × 部件", "", "| 角色 | 問題 | 部件 | 量測 | 對方部件 | 像素 | bbox |", "|---|---|---|---|---|---:|---|"]
    for r in doc["records"]:
        if r["issue"]:
            lines.append(f"| {r['character']} | {ISSUES[r['issue']]} | {r['part']} | {r['kind']} | {r.get('other_part') or ''} | "
                         f"{r['px']} | {r['bbox']} |")
    lines += ["", "## 各角色量測來源", ""]
    for c, info in doc["characters"].items():
        guitar = [p for p in info["parts"] if "guitar" in p]
        lines.append(f"- {c}：部件 {info['parts']}" + (f"（吉他角色：有 {guitar}）" if guitar else "")
                     + f"；See-through 快取 {'有（seed ' + str(info['seethrough']['seed']) + '）' if info['seethrough'] else '無（seg_foreign、skin 未量）'}"
                     f"；c2s check 的 defects：{info['check_defects']}")
    lines += ["", "## 其他量測紀錄（未對應到使用者指出的類型，供 G／H 線參考）", "",
              "| 角色 | 部件 | 量測 | 對方部件 | 像素 | bbox |", "|---|---|---|---|---:|---|"]
    for r in doc["records"]:
        if not r["issue"]:
            lines.append(f"| {r['character']} | {r['part']} | {r['kind']} | {r.get('other_part') or ''} | {r['px']} | {r['bbox']} |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("workdirs", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--checks", help="資料夾：<角色名>/check.json（c2s check --out 的結果），一併列出 check 的 defects")
    a = ap.parse_args(argv)
    doc = {"command": "python scripts/release/art_inventory.py " + " ".join(sys.argv[1:] if argv is None else argv),
           "characters": {}, "records": []}
    for wd in a.workdirs:
        recs, info = measure(wd)
        name = Path(wd).name
        cp = Path(a.checks) / name / "check.json" if a.checks else None
        defects = load_json(cp)["defects"] if cp and cp.exists() else None
        doc["characters"][name] = {**info, "workdir": str(wd),
                                   "check_defects": [{k: d.get(k) for k in ("kind", "part", "animation", "px", "bbox")}
                                                     for d in defects] if defects is not None else "未提供"}
        doc["records"] += recs
        print(name, len(recs), flush=True)
    out = Path(a.out)
    save_json(out / "defect_inventory.json", doc)
    (out / "defect_inventory.md").write_text(markdown(doc), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
