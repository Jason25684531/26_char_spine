"""依 parts.json 把角色切成透明分層 PNG，並誠實回報被遮擋／需要人工修補的部分。"""
import hashlib
import os
import shutil
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from contextlib import contextmanager

from . import C2SError, NeedsInput, cleanliness, exclusive, load_json, ownership, save_json
from .analyzer import ALPHA_MIN
from . import gen_repair
from .gen_repair import load_provenance, overrides_dir
from .providers import REPAIR_PROVIDERS
from .refine_mask import find_underlay_gaps, refine_masks
from .rig_builder import FX, PRESETS, default_role, required_parts

# 被遮住的面積超過部件的這個比例，就不把自動填補當成完成，改列人工修補任務
MAX_AUTO_HIDDEN_RATIO = 0.35
# 補圖可靠度門檻（校準依據見 docs/DECISIONS.md D-31）。不可靠的補圖若在動畫中露出，refine 會改為 needs_manual。
HOLDOUT_MAX = 0.08
CONTOUR_HIDDEN_MAX = 0.25


def part_mask(part, shape):
    if "mask" in part:
        return np.array(Image.open(part["mask"]).convert("L")) > 127
    m = np.zeros(shape, np.uint8)
    cv2.fillPoly(m, [np.array(part["polygon"], np.int32)], 1)
    return m.astype(bool)


SHADOW_COLOR_TOL = 48  # 與影子典型顏色的 RGBA 距離超過此值，就不是影子


def _is_ground(part):
    return (part.get("role") or default_role(part["name"])) == "ground"


def _ground_keeps_shadow(parts, masks, rgba):
    """地面影子留在地上不跟著跳，所以它的範圍只能有影子：顏色不像影子、且連到身體部件附近（角色高度 3% 內）的像素區塊
    （多邊形多畫到的腳尖、裙襬）改歸最近的身體部件。影子的典型顏色取遠離身體那一段的中位數。原地修改 masks。"""
    fg = rgba[..., 3] > ALPHA_MIN
    ground = [p["name"] for p in parts if _is_ground(p)]
    others = [p["name"] for p in parts if p["name"] not in ground]
    if not ground or not others:
        return
    body = np.any([masks[n] for n in others], axis=0)
    ys = np.nonzero(body)[0]
    k = max(3, round(0.03 * (ys.max() - ys.min() + 1)))
    near = cv2.dilate(body.astype(np.uint8), np.ones((2 * k + 1, 2 * k + 1), np.uint8)).astype(bool)
    px = rgba.astype(int)  # 連透明度一起比：常見的影子是半透明的深色，靴子、裙襬是不透明的
    for g in ground:
        far = masks[g] & fg & ~near
        if far.sum() < 20:  # 影子幾乎都在腳下，量不到典型顏色：不動
            continue
        ref = np.median(px[far], axis=0)
        unlike = masks[g] & fg & ~body & (np.linalg.norm(px - ref, axis=2) > SHADOW_COLOR_TOL)
        lab = cv2.connectedComponents(unlike.astype(np.uint8))[1]
        touching = np.unique(lab[unlike & near])  # 不像影子的區塊只要有一部分貼著身體，整塊都歸身體
        moved = np.isin(lab, touching[touching > 0])
        if not moved.any():
            continue
        masks[g] &= ~moved
        _give_to_nearest(moved, others, masks)


def _give_to_nearest(pixels, names, masks):
    """pixels 逐像素歸給最近的部件。逐一比較、只留目前最近的距離：一次堆疊全部距離圖在 4096² 的圖上每個部件要 64MB。"""
    best = np.full(pixels.shape, np.inf, np.float32)
    owner = np.zeros(pixels.shape, np.int16)
    for i, n in enumerate(names):
        d = cv2.distanceTransform((~masks[n]).astype(np.uint8), cv2.DIST_L2, 3)
        closer = d < best
        best[closer], owner[closer] = d[closer], i
    for i, n in enumerate(names):
        masks[n] |= pixels & (owner == i)


SNAP_FRAC = 0.02  # 未分配的區塊有一半以上落在部件外側這個距離內（角色高度的比例），就是多邊形沒畫到的邊緣


def _settle_unassigned(parts, masks, rgba):
    """多邊形是目測的，邊緣與特效交給像素決定。原地修改 masks，回傳特效遮罩（沒有特效時 None）。
    1. 混切：與角色本體不相連、又被部件邊界切開的前景區塊（多邊形順手包到的金幣、花瓣）移出部件。
       整塊都在同一個部件內的獨立區塊視為 Agent 刻意畫進去的，保留。
    2. 邊緣：未分配的區塊大多貼著部件（髮絲、蕾絲、描邊光暈）→ 整塊歸最近的部件。
    3. 其餘未分配的前景是散落的特效 → fx 圖層，不再從輸出中消失。"""
    fg = rgba[..., 3] > ALPHA_MIN
    body_names = [p["name"] for p in parts if not _is_ground(p)]
    if not body_names:
        return None
    n, lab, stats, _ = cv2.connectedComponentsWithStats(fg.astype(np.uint8), connectivity=8)
    if n > 2:
        main = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        for i in range(1, n):
            if i == main:
                continue
            comp = lab == i
            owners = [b for b in body_names if (masks[b] & comp).any()]
            if owners and (len(owners) > 1 or (comp & ~masks[owners[0]]).any()):
                for b in owners:
                    masks[b] &= ~comp
    body = np.any([masks[b] for b in body_names], axis=0)
    loose = fg & ~np.any(list(masks.values()), axis=0)
    if not loose.any():
        return None
    ys = np.nonzero(body)[0]
    near = cv2.distanceTransform((~body).astype(np.uint8), cv2.DIST_L2, 3) <= max(4, SNAP_FRAC * (ys.max() - ys.min() + 1))
    n, lab = cv2.connectedComponents(loose.astype(np.uint8), connectivity=8)
    snap = np.isin(lab, [i for i in range(1, n) if (near & (lab == i)).sum() * 2 >= (lab == i).sum()])
    if snap.any():
        _give_to_nearest(snap, body_names, masks)
    fx = loose & ~snap
    return fx if fx.any() else None


def _bbox(mask):
    ys, xs = np.nonzero(mask)
    return int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)


def _cut(part, rgba, masks, parts, repair):
    """回傳 (RGBA 圖層, metadata 條目, 補圖遮罩或 None)。圖層與遮罩都裁切到部件自身範圍。"""
    fg = rgba[..., 3] > ALPHA_MIN
    above = np.zeros(fg.shape, bool)
    for other in parts:
        if other["z"] > part["z"]:
            above |= masks[other["name"]]
    mine = masks[part["name"]] & fg
    visible, hidden = mine & ~above, mine & above
    entry = {"name": part["name"], "z": part["z"], "parent": part.get("parent"), "role": part.get("role"),
             "motion": part.get("motion", 1.0), "attach": part.get("attach", [])}
    if not visible.any():
        entry.update(status="needs_manual", reason="完全被其他部件遮住或範圍內沒有前景，無法自動產生")
        return None, entry, None
    x, y, w, h = _bbox(mine)
    crop = rgba[y:y + h, x:x + w].copy()
    vis, hid = visible[y:y + h, x:x + w], hidden[y:y + h, x:x + w]
    # 緊貼前方部件的邊緣像素被反鋸齒混進了對方的顏色：換回自己的顏色，否則對方移開時留下一條色邊，補圖也會從這條邊往內抹
    front = above[y:y + h, x:x + w] & fg[y:y + h, x:x + w]
    crop[..., :3] = cleanliness.debleed(crop[..., :3], vis, front)
    entry["bleed"] = round(cleanliness.bleed_ratio(crop[..., :3], vis, front), 4)
    solid = vis & (crop[..., 3] > 200)  # 半透明的邊緣像素混了背景色，不拿來當修補來源
    crop[..., 3] = np.where(vis, crop[..., 3], 0)
    ratio = hidden.sum() / mine.sum()
    entry.update(x=x, y=y, w=w, h=h, hidden_ratio=round(float(ratio), 4))
    if not hid.any():
        entry["status"] = "ok"
        return crop, entry, None
    if _is_ground(part):
        # 影子被腳擋住的地方還是影子：用看得見的影子的典型顏色與透明度平塗。邊緣延伸會補成不透明、
        # 腳形的色塊，角色跳起時留在地上
        crop[hid] = np.median(crop[vis], axis=0)
        entry.update(status="auto_repaired", repair_reliable=True)
        return crop, entry, hid
    # 遮擋者範圍先在整張畫布內縮 4px 再裁切：部件之間為了不留縫而刻意重疊的淺接縫不算「被遮住的輪廓」，
    # 裁切邊緣的輪廓也不會被誤刪
    deep = cv2.erode(above.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool)[y:y + h, x:x + w]
    holdout, contour = _repair_risk(crop[..., :3], solid, hid, mine[y:y + h, x:x + w], deep, repair)
    entry.update(holdout_error=round(holdout, 4), contour_hidden=round(contour, 4),
                 repair_reliable=holdout <= HOLDOUT_MAX and contour <= CONTOUR_HIDDEN_MAX,
                 occluders=[o["name"] for o in parts if o["z"] > part["z"] and (masks[o["name"]] & hidden).any()])
    # 只用這個部件自己看得見的像素往被遮住的區域延伸，避免染到別的部件的顏色
    crop[..., :3] = repair(crop[..., :3], ~solid)
    crop[..., 3] = np.where(hid, 255, crop[..., 3])
    entry["status"] = "auto_repaired"
    if ratio > MAX_AUTO_HIDDEN_RATIO:
        # 整塊補不可信：只當草稿。animate 之後由 exposure.expose 裁到動畫會露出的那一圈，是否需要人工看那一圈補得好不好
        entry["repair_reliable"] = False
    return crop, entry, hid


def _repair_risk(rgb, solid, hid, region, deep_above, repair, narrow=False):
    """補圖可靠度的兩個實測值。
    holdout_error：在破洞外圍挖掉一圈（寬度＝破洞的厚度）看得見的像素，連同破洞一起補，量該圈與真值的平均誤差（0~1）。
        紋理越複雜，邊緣延伸越補不回來。
    contour_hidden：部件輪廓線落在被遮擋區的比例。那段形狀是看圖猜的，任何補圖都補不出來。"""
    k3 = np.ones((3, 3), np.uint8)
    erode = lambda m, n: cv2.erode(m.astype(np.uint8), k3, iterations=n, borderType=cv2.BORDER_CONSTANT, borderValue=0).astype(bool)
    hid_u8 = hid.astype(np.uint8)
    perimeter = max(1.0, sum(cv2.arcLength(c, True) for c in cv2.findContours(hid_u8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]))
    # 圈寬＝破洞平均厚度（2×面積÷周長），不超過部件短邊的 1/4，免得把可見像素挖光
    width = min(max(2.0, 2 * hid.sum() / perimeter), 0.25 * min(hid.shape))
    dist = cv2.distanceTransform((~hid).astype(np.uint8), cv2.DIST_L2, 3)
    core = erode(solid, 2)  # 內縮 2px：部件自己的輪廓線與反鋸齒邊緣不算進紋理
    ring = core & (dist <= width + 2)
    known = core & ~ring
    while narrow and width > 2 and known.sum() < max(50, ring.sum() // 2):
        # 看得見的部分只有薄薄一圈（頭後面的頭髮）：挖窄一點的圈來驗證，不要因為量不到就判不可靠
        width = max(2.0, width / 2)
        ring = core & (dist <= width + 2)
        known = core & ~ring
    if ring.sum() < 16 or known.sum() < max(50, ring.sum() // 2):
        holdout = 1.0  # 可見像素太少，無法驗證，也就不能宣稱可靠
    else:
        pred = repair(rgb, ~known)
        holdout = float(np.abs(pred[ring].astype(float) - rgb[ring]).mean() / 255)
    edge = region & ~erode(region, 1)
    return holdout, float((edge & deep_above).sum() / max(1, edge.sum()))


def _read_override(path, canvas_size):
    """讀人工修好的圖層。讀不到、整張畫布大小卻全透明、或比畫布大（自動圖層在畫布內，不會比畫布大）的圖，
    不論切圖結果如何都放不上去：prepare 在拆圖前就先用這裡判定，不用等完整拆圖跑完才失敗。"""
    try:
        img = Image.open(path).convert("RGBA")
    except OSError as e:  # 含 UnidentifiedImageError
        raise C2SError(f"{path} 不是可讀取的圖片：{e}") from e
    arr = np.array(img)
    if img.size == tuple(canvas_size):
        if not (arr[..., 3] > ALPHA_MIN).any():
            raise C2SError(f"{path} 是全透明的")
    elif img.size[0] > canvas_size[0] or img.size[1] > canvas_size[1]:
        raise C2SError(f"{path} 尺寸 {img.size[0]}x{img.size[1]} 比畫布大，無法定位，需要 {canvas_size[0]}x{canvas_size[1]}（整張畫布）"
                       "或與自動圖層相同的尺寸")
    return arr


def _apply_override(path, entry, canvas_size):
    """人工修好的圖層：可以是整張畫布大小（保留原座標），或與自動圖層相同大小。"""
    arr = _read_override(path, canvas_size)
    size = (arr.shape[1], arr.shape[0])
    if size == tuple(canvas_size):
        x, y, w, h = _bbox(arr[..., 3] > ALPHA_MIN)
        arr = arr[y:y + h, x:x + w]
        entry.update(x=x, y=y, w=w, h=h)
    elif "w" in entry and size == (entry["w"], entry["h"]):
        pass
    else:
        want = f"{canvas_size[0]}x{canvas_size[1]}（整張畫布）"
        if "w" in entry:
            want += f" 或 {entry['w']}x{entry['h']}（與自動圖層相同）"
        raise C2SError(f"{path} 尺寸 {size[0]}x{size[1]} 無法定位，需要 {want}")
    entry.update(status="replaced", reason=None)
    return arr


def _with_visible(layer, entry, rgba, masks, parts, part):
    """圖層缺少的、這個部件看得見的原圖像素補回去（必要時擴大圖層範圍）。"""
    above = np.zeros(rgba.shape[:2], bool)
    for other in parts:
        if other["z"] > part["z"]:
            above |= masks[other["name"]]
    full = np.zeros_like(rgba)
    full[entry["y"]:entry["y"] + layer.shape[0], entry["x"]:entry["x"] + layer.shape[1]] = layer
    missing = masks[part["name"]] & (rgba[..., 3] > ALPHA_MIN) & ~above & (full[..., 3] == 0)
    full[missing] = rgba[missing]
    full = cleanliness.fill_pinholes(full, masks[part["name"]] & above)  # 範圍後來補進的小洞（被前方部件蓋住）
    x, y, w, h = _bbox(full[..., 3] > 0)
    entry.update(x=x, y=y, w=w, h=h)
    return full[y:y + h, x:x + w]


def composite(layers, canvas_size):
    """layers: [(RGBA, x, y)] 由後到前。回傳 (疊在白底上的 RGB float, alpha 0~1)。"""
    w, h = canvas_size
    out, alpha = np.full((h, w, 3), 255.0), np.zeros((h, w))
    for arr, x, y in layers:
        a = arr[..., 3:4].astype(float) / 255
        region = out[y:y + arr.shape[0], x:x + arr.shape[1]]
        region[:] = arr[..., :3] * a + region * (1 - a)
        ar = alpha[y:y + arr.shape[0], x:x + arr.shape[1]]
        ar[:] = a[..., 0] + ar * (1 - a[..., 0])
    return out, alpha


def masked_mae(a, b):
    """比較兩個 composite 結果，只計算任一方有前景的範圍，空白背景不會把差異稀釋掉。顏色與 alpha 差異取大者。"""
    region = (a[1] > 0.02) | (b[1] > 0.02)
    if not region.any():
        return 0.0
    diff = np.maximum(np.abs(a[0] - b[0]).mean(axis=2) / 255, np.abs(a[1] - b[1]))
    return float(diff[region].mean())


def _default_pivot(p, entry, masks, anchors):
    """必要部件用 preset 的關節比例；其餘部件（頭髮、裙擺、飾品、道具）放在它和父部件相接的地方，
    不放在裁切框中心（Spine-SKILL：樞軸在解剖或機構的轉動點）。父部件是 hip 等虛擬骨頭時以 body 代替。"""
    if p["name"] not in anchors:
        parent = p.get("parent") if p.get("parent") in masks else "body"
        if parent in masks and parent != p["name"]:
            near = cv2.dilate(masks[p["name"]].astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool) & masks[parent]
            if near.sum() >= 30:
                ys, xs = np.nonzero(near)
                return [round(float(xs.mean()), 1), round(float(ys.mean()), 1)]
    fx, fy = anchors.get(p["name"], (0.5, 0.5))
    return [round(entry["x"] + fx * entry["w"], 1), round(entry["y"] + fy * entry["h"], 1)]


def _same_png(path, arr):
    return path.exists() and np.array_equal(np.array(Image.open(path).convert("RGBA")), arr)


ENGINES = ("auto", "legacy", "seethrough")
SEETHROUGH_REOPEN = "v1.3.0：改用本機 See-through 圖層分解，方法實質改變（不經雲端）"


def _seethrough_layers(wd, rgba, engine):
    """analyze 階段的 See-through 結果 → (圖層, 紀錄)。沒有結果時 auto 回傳 (None, 原因)，seethrough 引擎則報錯。"""
    from . import seethrough
    a = load_json(wd / "analysis.json") if (wd / "analysis.json").exists() else {}
    st = a.get("seethrough") or {}
    if st.get("status") != "ok":
        if engine == "seethrough":
            raise C2SError(f"沒有可用的 See-through 分解結果：{st.get('reason') or '未執行'}（c2s run 會自動執行）")
        return None, {"status": st.get("status", "not_run"), "reason": st.get("reason")}
    h, w = rgba.shape[:2]
    runs = st.get("runs") or [{"dir": st["dir"], "seed": None}]
    sets = [(r.get("seed"), seethrough.load_layers(r["dir"], (w, h))) for r in runs]  # 第一組是主圖層
    return sets, {"status": "ok", "config": st.get("config"), "seeds": [s for s, _ in sets]}


def _seethrough_repairs(wd, rgba, parts, masks, odir, prov, engine, only, sets, out, own=None):
    """用 See-through 圖層補被遮住的區域，走與生成圖相同的融合、數值判定、來源紀錄與目視關卡。
    auto：只補原有引擎列為人工或補圖不可靠的部件；seethrough：所有被遮住的部件（A/B 用）。人工修補圖一律不動。
    每個部件的紀錄寫進 out["parts"]（metadata）。"""
    from . import seethrough
    fg = rgba[..., 3] > ALPHA_MIN
    z = {p["name"]: p["z"] for p in parts}
    out["parts"] = {}
    above_of = {}
    for p in parts:
        above_of[p["name"]] = np.zeros(fg.shape, bool)
        for o in parts:
            if o["z"] > z[p["name"]]:
                above_of[p["name"]] |= masks[o["name"]]
    # 每組圖層各自判定「哪些圖層屬於哪個部件」（與分界校正同一個規則），補圖候選只從屬於這個部件的圖層挑
    allowed = {seed: own["seeds"][seed]["tags"] if own else
               seethrough.owners(rgba, layers, {n: masks[n] & fg & ~above_of[n] for n in above_of}) for seed, layers in sets}
    cand_dir = wd / "seethrough_candidates"
    for p in parts:
        name = p["name"]
        if p.get("role") in ("ground", "effect") or (only and name != only):
            continue
        above = np.zeros(fg.shape, bool)
        for o in parts:
            if o["z"] > z[name]:
                above |= masks[o["name"]]
        visible, hidden = masks[name] & fg & ~above, masks[name] & fg & above
        if not hidden.any() or not visible.any():
            continue
        rec = prov["parts"].get(name, {})
        manual = (odir / f"{name}.png").exists() and rec.get("accepted") is None
        local = rec.get("accepted") is not None and rec["attempts"][rec["accepted"]].get("source") == "seethrough"
        if manual or (engine == "auto" and (odir / f"{name}.png").exists() and not local):
            continue  # 人工修補圖、已採用的雲端生成成果不動
        if local:  # See-through 的成果可重現：以目前的部件範圍重新融合，不沿用以舊範圍算出的圖
            gen_repair._adopt(odir, rec, name, None)
        # v1.3.0（舊路徑）只替原有引擎列為人工或不可靠的部件補。新路徑每個被遮住的部件都試：數值判定「可靠」的 OpenCV 修補
        # 實測仍會把遮擋物的顏色抹進去（被裙襬蕾絲擋住的靴子上緣）。每個候選都要目視判定，不通過就退回原有引擎，不會比 v1.2.1 差
        if engine == "auto" and not own:
            _, legacy, _ = _cut(p, rgba, masks, parts, REPAIR_PROVIDERS["opencv"])
            if legacy["status"] != "needs_manual" and legacy.get("repair_reliable", True):
                continue
        found = {seed: (layers, [(t, None, None) for t in allowed[seed].get(name, ())] if own else
                        [x for x in seethrough.picks(rgba, layers, visible) if x[0] in allowed[seed].get(name, ())])
                 for seed, layers in sets}
        log = out["parts"][name] = {"picks": {str(s): f for s, (_, f) in found.items()}, "attempts": []}
        if not any(f for _, f in found.values()):
            log["result"] = "沒有任何圖層畫出這個部件看得見的像素"
            continue
        # 候選順序：每組圖層的「全部相符圖層」，再來是主圖層「最相符的一個圖層」。次數上限照舊（三次）
        plan = [("seethrough", seed, [t for t, _, _ in f]) for seed, (_, f) in found.items() if f]
        cands = {}
        if own:  # 換過材質的版本排在原始候選後面：顏色分不出「抄了遮擋物」和「被遮住的另一種材質」，由目視判定原始候選後才輪到它
            for _, seed, tags in list(plan):
                cands[("seethrough", seed)] = raw = own["seeds"][seed]["candidate"](name)
                if raw is None:  # 這組圖層裡這個部件沒有和看得見的部分相連的主體
                    plan.remove(("seethrough", seed, tags))
                    continue
                fixed, frac = own["seeds"][seed]["cleaned"](raw, name)
                log.setdefault("foreign_material", {})[str(seed)] = frac
                if fixed is not None:
                    cands[("seethrough-material", seed)] = fixed
                    plan.append(("seethrough-material", seed, tags))
        primary = next(iter(found))
        if found[primary][1] and not own:
            plan.append(("seethrough-best", primary, [found[primary][1][0][0]]))
        rec = gen_repair._record(prov, name)
        if gen_repair.remaining(rec) <= 0 and not any(x.get("strategy") in gen_repair.LOCAL for x in rec["attempts"]):
            gen_repair.reopen_record(rec, SEETHROUGH_REOPEN)
        tried = set()
        for strategy, seed, tags in plan:
            key = (strategy == "seethrough-material", seed, tuple(tags))  # 舊路徑同一張圖的 seethrough／-best 只試一次
            if key in tried:
                continue
            tried.add(key)
            if own:  # 候選只含這個部件在圖層裡的份；補圖範圍是這組圖層的完整輪廓中被擋住的部分
                cand = cands[(strategy, seed)]
                ext = masks[name] | (own["seeds"][seed]["masks"][name] & above)
            else:
                cand = seethrough.candidate(found[seed][0], tags)
                ext = seethrough.extend(rgba, masks[name], above, cand)
            cand_dir.mkdir(exist_ok=True)
            path = cand_dir / f"{name}_{strategy}_seed{seed}.png"
            Image.fromarray(cand).save(path)
            try:
                gen_repair.import_generated((name, path, f"{strategy} seed {seed}：{', '.join(tags)}"), None, strategy, rgba, parts,
                                            {**masks, name: ext}, odir, prov)
            except C2SError as e:  # 未通過（NeedsInput）、次數用盡，或同一張候選以目前範圍重新融合未通過：換下一個策略
                log["attempts"].append({"strategy": strategy, "seed": seed, "tags": tags, "result": str(e)[:300]})
                continue
            att = rec["attempts"][-1] if rec["attempts"] else {}
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            if rec.get("accepted") is not None and rec["attempts"][rec["accepted"]].get("sha256") == sha:
                log["attempts"].append({"strategy": strategy, "seed": seed, "tags": tags, "result": "pass",
                                        "extended_px": int((ext & ~masks[name]).sum())})
                break
            log["attempts"].append({"strategy": strategy, "seed": seed, "tags": tags,
                                    "result": "；".join(att.get("reasons") or ["未採用"])[:300]})
        log["result"] = log["attempts"][-1]["result"] if log["attempts"] else "已用盡"
    return out


REFERENCE_REOPEN = "v1.3.1：改用同角色參考圖對位（本機，方法實質改變）"


def _reference_repairs(wd, rgba, parts, masks, odir, prov, references, only, out):
    """補圖備援第二層：同角色參考圖對位（reference.py）。只處理還沒有採用任何補圖、原有引擎列為人工或補圖不可靠的部件；
    人工修補圖與已採用的補圖不動。每張參考圖是一次嘗試，沿用同一套融合判定、來源紀錄與目視關卡。"""
    from . import reference
    fg = rgba[..., 3] > ALPHA_MIN
    z = {p["name"]: p["z"] for p in parts}
    cand_dir = wd / "reference_candidates"
    for p in parts:
        name = p["name"]
        if p.get("role") in ("ground", "effect") or (only and name != only) or (odir / f"{name}.png").exists():
            continue
        above = np.zeros(fg.shape, bool)
        for o in parts:
            if o["z"] > z[name]:
                above |= masks[o["name"]]
        visible, hidden = masks[name] & fg & ~above, masks[name] & fg & above
        if not hidden.any() or not visible.any():
            continue
        _, legacy, _ = _cut(p, rgba, masks, parts, REPAIR_PROVIDERS["opencv"])
        if legacy["status"] != "needs_manual" and legacy.get("repair_reliable", True):
            continue
        log = out.setdefault(name, {"attempts": []})
        for ref_wd in references:
            got = reference.load_reference(ref_wd, name)
            entry = {"reference": str(ref_wd)}
            if got is None:
                log["attempts"].append({**entry, "result": "參考工作目錄沒有這個部件看得見的像素（masks/）"})
                continue
            cand, m = reference.candidate(rgba, visible, *got)
            entry.update(m)
            if cand is None:
                entry["result"] = m["reason"]
                log["attempts"].append(entry)
                continue
            cand_dir.mkdir(exist_ok=True)
            path = cand_dir / f"{name}_{Path(ref_wd).name}.png"
            Image.fromarray(cand).save(path)
            source_image = reference.describe(ref_wd)
            rec = gen_repair._record(prov, name)  # 有實際候選才重開次數（對不上的參考圖不算一次嘗試，也不能重設上限）
            if not any(a.get("strategy") == "reference-align" for a in rec["attempts"][gen_repair._window(rec):]):
                gen_repair.reopen_record(rec, REFERENCE_REOPEN)
            try:
                gen_repair.import_generated((name, path, f"同角色參考圖對位：{source_image}"), source_image, "reference-align",
                                            rgba, parts, masks, odir, prov)
            except C2SError as e:
                entry["result"] = str(e)[:300]
                log["attempts"].append(entry)
                continue
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            ok = rec.get("accepted") is not None and rec["attempts"][rec["accepted"]].get("sha256") == sha
            entry["result"] = "pass" if ok else "未採用（比現有成果差）"
            log["attempts"].append(entry)
            if ok:
                break
        log["result"] = log["attempts"][-1]["result"] if log["attempts"] else "沒有參考圖"
    return out


def prepare(workdir, only=None, replace=None, generated=None, reference=None, strategy=None, engine="auto", references=()):
    """overrides 資料夾與 provenance.json 由同一張圖的所有工作目錄共用（例如 legacy 與 auto 的 A/B）：同時只讓一個程序寫。"""
    wd = Path(workdir)
    if not (wd / "parts.json").exists():
        return _prepare(workdir, only, replace, generated, reference, strategy, engine, references)
    if replace and (wd / "source_rgba.png").exists():  # 怎樣都放不上去的替換圖在拆圖前就失敗：不刪報告、不動露出圈狀態、不跑補圖
        with Image.open(wd / "source_rgba.png") as src:
            canvas = src.size
        for png in map(Path, replace.values()):
            if png.is_file():
                _read_override(png, canvas)
    odir = overrides_dir(wd, load_json(wd / "parts.json"))
    with exclusive(odir.with_name(odir.name + ".lock"), "這張圖的 overrides（補圖紀錄）"):  # 放在旁邊：被拒絕的操作不建立資料夾
        if replace and (wd / "expose" / "state.json").exists():  # 已裁過露出圈的專案：局部替換只寫被替換的部件
            with _only_these(wd, set(replace)):
                return _prepare(workdir, only, replace, generated, reference, strategy, engine, references)
        return _prepare(workdir, only, replace, generated, reference, strategy, engine, references)


def _put_back(files, saved):
    """files() 列出的檔案回到 saved 的內容：多出來的刪掉、改過或被刪的寫回。"""
    for p in files():
        if p not in saved:
            p.unlink()
    for p, data in saved.items():
        if not p.is_file() or p.read_bytes() != data:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)


@contextmanager
def restore_on_error(wd):
    """局部替換不論在哪一步、因為什麼失敗，工作目錄（與圖片旁的 overrides/）都回到開始前的樣子，一個檔案都不差。
    shortcut: 圖片旁的 overrides/ 由同一張圖的工作目錄共用，另一個工作目錄同時寫入又遇到這裡失敗時會被蓋回；要並行時改成整段持有 overrides 鎖。"""
    wd = Path(wd)
    odir = overrides_dir(wd, load_json(wd / "parts.json"))
    roots = [wd] + ([] if odir.resolve().is_relative_to(wd.resolve()) else [odir])

    def files():
        return [p for r in roots if r.is_dir() for p in r.rglob("*") if p.is_file()]
    saved = {p: p.read_bytes() for p in files()}
    try:
        yield
    except BaseException:
        _put_back(files, saved)
        raise


@contextmanager
def _only_these(wd, names):
    """局部替換（設計 D4）：部件之間互相遮擋，切圖照樣全部重算，但其他部件的圖層、遮罩、補圖遮罩、生成輸入、
    metadata 紀錄與露出圈狀態放回原樣（prepare 會把它們重寫成整個被遮區都補上的草稿）。
    失敗時不寫回任何東西：呼叫端（restore_on_error）把整個工作目錄還原。"""
    meta, state_path = load_json(wd / "metadata.json"), wd / "expose" / "state.json"
    state = load_json(state_path)
    others = [e["name"] for e in meta["parts"] if e["name"] not in names]

    def files():
        return [p for n in others for p in (wd / "layers" / f"{n}.png", wd / "repair_masks" / f"{n}.png",
                                            *(wd / "masks").glob(f"{n}.*.png"), *(wd / "gen_inputs").glob(f"{n}.png"),
                                            *(wd / "gen_inputs").glob(f"{n}_local.*")) if p.is_file()]
    saved = {p: p.read_bytes() for p in files()}
    yield
    _put_back(files, saved)
    new, old = load_json(wd / "metadata.json"), {e["name"]: e for e in meta["parts"]}
    new["parts"] = [old.get(e["name"], e) if e["name"] in others else e for e in new["parts"]]
    if "exposure_scope" in meta:
        new["exposure_scope"] = meta["exposure_scope"]
    save_json(wd / "metadata.json", new)
    save_json(state_path, {k: v for k, v in state.items() if k.rsplit(".", 1)[0] not in names})


def _prepare(workdir, only=None, replace=None, generated=None, reference=None, strategy=None, engine="auto", references=()):
    """切圖。每次都重算全部部件（部件之間的遮擋互相影響），但只寫入內容有變的圖層檔。
    only：強制重寫這個部件的圖層；replace：{部件名: 人工修好的 PNG}，驗證通過才保存到永久的 overrides 目錄。
    generated：(部件名, 生成圖 PNG, 生成 Prompt)，只取被遮住的像素融合進該部件（見 fusion.py）；
    reference：生成圖其實取自這張同角色的參考圖（不經過雲端，不需要許可）。"""
    wd = Path(workdir)
    if not (wd / "source_rgba.png").exists() or not (wd / "parts.json").exists():
        raise NeedsInput(f"{wd} 尚未完成分析或缺少 parts.json，請先執行 c2s analyze 並補上 parts.json")
    rgba = np.array(Image.open(wd / "source_rgba.png"))
    h, w = rgba.shape[:2]
    doc = load_json(wd / "parts.json")
    src = Path(doc.get("source", wd / "parts.json"))
    if src.resolve() != (wd / "parts.json").resolve() and src.exists() and src.stat().st_mtime > (wd / "parts.json").stat().st_mtime:
        raise NeedsInput(f"{src} 比工作目錄內的複本新（改過了），請重新執行 c2s analyze 或 c2s run，修改才會生效")
    parts = sorted(doc["parts"], key=lambda p: p["z"])
    names = [p["name"] for p in parts]
    preset = PRESETS[doc.get("preset", "humanoid-chibi")]
    replace = {k: Path(v) for k, v in (replace or {}).items()}
    for name in ([only] if only else []) + list(replace) + ([generated[0]] if generated else []):
        if name not in names:
            raise C2SError(f"沒有名為 {name} 的部件（現有：{', '.join(names)}）")
    for src in list(replace.values()) + ([Path(generated[1])] if generated else []):
        if not src.is_file():
            raise C2SError(f"找不到替換用的圖片：{src}")
    odir = overrides_dir(wd, doc)
    prov = load_provenance(odir)
    if generated and not reference:
        gen_repair._need_consent(prov)

    masks = {p["name"]: part_mask(p, (h, w)) for p in parts}
    mask_refine = refine_masks(rgba, parts, masks)  # 多邊形的可見邊界貼齊影像邊緣；沒有改善的部件維持原樣
    if engine not in ENGINES:
        raise C2SError(f"未知的引擎：{engine}（可用：{', '.join(ENGINES)}）")
    layers, st_log = (None, None) if engine == "legacy" else _seethrough_layers(wd, rgba, engine)
    own = None
    if layers and os.environ.get("C2S_OWNERSHIP", "1") != "0":  # 0＝v1.3.0 的分界校正（取代證明用，見 replacement_proof.md）
        own = ownership.build(rgba, parts, masks, layers)
        masks = {n: m.copy() for n, m in own["masks"].items()}
        st_log["reassigned_px"] = own["moved"]
    elif layers:  # 圖層說「這個像素是上層部件的」：修正多邊形分界，遮擋物的邊緣不再被當成下層部件看得見的像素
        from .seethrough import reassign
        st_log["reassigned_px"] = reassign(rgba, parts, masks, layers[0][1])
    _ground_keeps_shadow(parts, masks, rgba)
    fx = _settle_unassigned(parts, masks, rgba)
    underlay = find_underlay_gaps(parts, masks, rgba[..., 3] > ALPHA_MIN)  # 要在零碎邊緣歸屬之後：那些像素也算下層
    if fx is not None:  # 放在最後面、掛在 hip：跟著角色跳，不擋住角色
        parts = [{"name": FX, "z": parts[0]["z"] - 1, "parent": "hip", "role": "effect"}] + parts
        masks[FX] = fx
    generation_masks = masks.copy()
    if own:
        for n, fallback in own["fallback"].items():
            base = own["masks"][n]
            # 採用補圖前後用同一個待補範圍，保留後續調整的影子和零碎邊緣。
            generation_masks[n] = (fallback | (masks[n] & ~base)) & ~(base & ~masks[n])
    (wd / "quality" / "quality_report.json").unlink(missing_ok=True)  # 圖層變了，舊的品質報告不再有效
    (wd / "validation_report.json").unlink(missing_ok=True)  # 驗證報告也一樣；之後要重新 c2s run --resume
    # 圖層會重寫成整個被遮區都補上的草稿：露出圈要重算（c2s run --resume 會從 expose 接著做）
    (wd / "expose" / "state.json").unlink(missing_ok=True)
    if generated:
        ring_path = wd / "masks" / f"{generated[0]}.exposed.png"  # 上一次 expose 算出的露出圈（還沒被這次 prepare 重寫）
        gen_repair.import_generated(generated, reference, strategy, rgba, parts, masks, odir, prov,
                                    generation_masks=generation_masks,
                                    only=np.array(Image.open(ring_path)) > 0 if ring_path.exists() else None)
    if layers:
        _seethrough_repairs(wd, rgba, parts, masks, odir, prov, engine, only, layers, st_log, own)
    ref_log = _reference_repairs(wd, rgba, parts, masks, odir, prov, list(references), only, {}) \
        if references and engine != "legacy" else None
    if own:  # 沒有採用任何補圖的部件，由原有引擎在 v1.2.1 的範圍內補（不比 v1.2.1 差）
        for n in own["fallback"]:
            if not (odir / f"{n}.png").exists() and n not in replace:
                masks[n] = generation_masks[n]
    # 零碎小島歸給最近的其他部件（特效與影子本來就是散的，不處理）
    solid_parts = [p["name"] for p in parts if (p.get("role") or default_role(p["name"])) not in ("ground", "effect") and p["name"] != FX]
    cleanup = {"islands_moved_px": cleanliness.absorb_islands(masks, solid_parts, rgba[..., 3] > ALPHA_MIN),
               "holes_closed_px": cleanliness.close_holes(masks, solid_parts, rgba[..., 3] > ALPHA_MIN)}
    repair = REPAIR_PROVIDERS["opencv"]
    results = []  # (entry, layer 或 None, 補圖遮罩或 None)
    for p in parts:
        name = p["name"]
        layer, entry, filled = _cut(p, rgba, masks, parts, repair)
        override = replace.get(name) or odir / f"{name}.png"
        rec = prov["parts"].get(name, {})
        local = rec.get("accepted") is not None and rec["attempts"][rec["accepted"]].get("source") == "seethrough"
        if override.exists() and not (engine == "legacy" and local and name not in replace):  # legacy＝v1.2.1，不用 See-through 的成果
            layer = _apply_override(override, entry, (w, h))  # 尺寸不對會在寫入任何檔案前就失敗
            filled = None  # 人工修補圖沒有「自動補的像素」
            if name not in replace and (odir / "provenance.json").exists() and prov["parts"].get(name, {}).get("accepted") is not None:
                # 補圖候選是用整理前的部件範圍做的：之後才歸給這個部件的像素（零碎小島）要從原圖補上，否則初始姿勢就有破洞
                layer = _with_visible(layer, entry, rgba, masks, parts, p)
            rec = None if name in replace else prov["parts"].get(name, {})
            if rec and rec.get("accepted") is not None:
                att = rec["attempts"][rec["accepted"]]
                entry.update(status=gen_repair.STATUS[att["source"]], repair_source=att["file"], review=att.get("review"),
                             raw_verified=att["source"] in ("reference", "seethrough") or bool(att.get("raw_source")))
        elif rec.get("exhausted") and any(a.get("source") != "seethrough" for a in rec["attempts"]):
            # 只有雲端生成用盡才強制轉人工；本機 See-through 試不出來時維持原有引擎的結果（不比 v1.2.1 差）
            entry.update(status="needs_manual", reason=f"生成式補圖連續 {gen_repair.MAX_ATTEMPTS} 次未通過品質判定"
                         "（量測值見 provenance.json），需要人工修補")
        if layer is not None and entry["status"] != "replaced":
            layer = cleanliness.drop_dust(layer)  # 反鋸齒邊緣的 1～3 px 碎屑（人工修補圖不動）
        if layer is not None:
            entry["file"] = f"layers/{name}.png"
            entry["pivot"] = p.get("pivot") or _default_pivot(p, entry, masks, preset["anchors"])
        results.append((entry, layer, filled))

    (wd / "layers").mkdir(exist_ok=True)
    shutil.rmtree(wd / "repair_masks", ignore_errors=True)
    gen_repair.write_gen_inputs(wd, rgba, parts, generation_masks)
    written = []
    for entry, layer, filled in results:
        if filled is not None and layer is not None:  # 補上的像素：品質檢查用來量測動畫中是否露出
            (wd / "repair_masks").mkdir(exist_ok=True)
            Image.fromarray(filled.astype(np.uint8) * 255).save(wd / "repair_masks" / f"{entry['name']}.png")
        if layer is None:
            continue
        path = wd / entry["file"]
        if entry["name"] == only or not _same_png(path, layer):
            Image.fromarray(layer).save(path)
            written.append(entry["name"])
    produced = {f"{e['name']}.png" for e, layer, _ in results if layer is not None}
    for stale in (wd / "layers").glob("*.png"):  # 部件被刪除或變成完全被遮住時，舊圖層不能留著被當成有效輸出
        if stale.name not in produced:
            stale.unlink()
    for name, new in replace.items():
        odir.mkdir(parents=True, exist_ok=True)
        dest = odir / f"{name}.png"
        if dest.exists() and dest.resolve() != new.resolve():
            shutil.copyfile(dest, dest.with_suffix(".png.bak"))  # 人工修補圖不可回復，覆蓋前先備份
        if not dest.exists() or dest.resolve() != new.resolve():
            shutil.copyfile(new, dest)
        if (gone := prov["parts"].pop(name, None)) is not None:  # 人工修補圖取代了生成圖，之後以人工為準
            prov.setdefault("replaced_history", {}).setdefault(name, []).append(gone)  # 試過什麼仍要查得到
            save_json(odir / "provenance.json", prov)
    entries = [e for e, _, _ in results]
    final = ownership.from_masks(rgba, parts, masks)  # 寫出的是最後切圖用的範圍（影子與零碎邊緣歸屬之後）
    if own:
        final.update(confidence=np.where(final["owner"] >= 0, np.maximum(own["confidence"], 1), 0).astype(np.uint8),
                     unknown=own["unknown"], moved=own["moved"], unresolved=own["unresolved"],
                     tags={n: own["tags"].get(n, []) for n in final["names"]},
                     amodal={n: own["amodal"].get(n) for n in final["names"]})
        for e, layer, _ in results:  # 完整輪廓以最後交付的圖層為準（採用的可能是另一個 seed 的候選），遮罩與成品一致
            n = e["name"]
            if layer is None or final["amodal"].get(n) is None:
                continue
            full = np.zeros((h, w), np.uint8)
            full[e["y"]:e["y"] + layer.shape[0], e["x"]:e["x"] + layer.shape[1]] = layer[..., 3]
            final["amodal"][n] = np.maximum(final["visible"][n], full)
            final["repair"][n] = np.where(final["visible"][n] > 0, 0, full).astype(np.uint8)
    own_doc = ownership.write(wd, final, "seethrough" if own else "polygon")
    enclosed = [r for r in ownership.enclosed_behind(final["owner"], final["names"])
                if r["part"] in solid_parts and r["owner"] in solid_parts]
    if st_log is not None and own:
        st_log["ownership"] = {"unknown_px": own_doc["unknown_px"], "unresolved": own["unresolved"]}

    assigned = np.zeros((h, w), bool)
    for m in masks.values():
        assigned |= m
    fg = rgba[..., 3] > ALPHA_MIN
    loose = fg & masks[FX] if FX in masks else fg & ~assigned  # 不屬於任何角色部件的前景（已收進 fx 圖層）
    body = fg & ~loose  # 只算角色部件的像素：散落的特效不影響骨架原點與尺寸
    if not body.any():
        raise C2SError("parts.json 的範圍內沒有任何前景像素，請檢查座標")
    ys, xs = np.nonzero(body)
    drawable = [(e, layer) for e, layer, _ in results if layer is not None]
    recomposed = composite([(layer, e["x"], e["y"]) for e, layer in drawable], (w, h))
    source_rgba = rgba.copy()
    source_rgba[..., 3] = np.where(assigned, source_rgba[..., 3], 0)
    source = composite([(source_rgba, 0, 0)], (w, h))
    meta = {
        "image": doc.get("image"), "canvas": [w, h], "preset": doc.get("preset", "humanoid-chibi"), "absent": doc.get("absent", []),
        "bbox": [int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)],
        # 骨架原點：角色腳底中央（原圖像素座標）
        "origin": [round(float(xs.min() + xs.max()) / 2, 1), int(ys.max()) + 1],
        "unassigned_ratio": round(float(loose.sum() / fg.sum()), 4),
        "recompose_mae": round(masked_mae(recomposed, source), 5),
        "unassigned_regions": _unassigned_regions(loose, {k: m for k, m in masks.items() if k != FX}),
        "mask_refine": mask_refine, "underlay_gaps": underlay, "enclosed_behind": enclosed, "engine": engine, "cleanup": cleanup,
        **({"reference": {"workdirs": [str(r) for r in references], "parts": ref_log}} if ref_log is not None else {}),
        **({"seethrough": st_log} if st_log is not None else {}),
        "parts": entries,
    }
    save_json(wd / "metadata.json", meta)
    missing_required, manual = write_reports(wd)
    shown = recomposed[0].copy()
    shown[loose] = (255, 0, 255)  # 洋紅色：不屬於任何角色部件的前景（特效，或漏畫的部件），已收進 fx 圖層
    _write_preview(wd, composite([(rgba, 0, 0)], (w, h))[0], shown, entries)
    _write_review_sheets(wd, rgba, drawable)
    status = "needs_parts" if missing_required else "needs_repair" if manual else "ok"
    return {"status": status, "layers": [e["name"] for e, _ in drawable], "written": written,
            "missing_required": missing_required, "needs_manual": manual,
            "recompose_mae": meta["recompose_mae"], "unassigned_ratio": meta["unassigned_ratio"]}


def _write_review_sheets(wd, rgba, drawable):
    """visual_review/<部件>.png：原圖｜補好的圖層（棋盤格＝透明）｜移開遮擋物後的樣子（只畫這個部件與它後面的圖層）。
    每個生成式補圖都要有人或 Agent 看過這張圖並以 c2s review 記錄判定，數值通過不算數。"""
    out = Path(wd) / "visual_review"
    shutil.rmtree(out, ignore_errors=True)
    h, w = rgba.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    checker = np.where(((yy // 10 + xx // 10) % 2)[..., None] == 0, 235.0, 200.0).repeat(3, 2)
    for e, layer in drawable:
        if e["status"] not in gen_repair.STATUS.values():
            continue
        x0, y0 = max(0, e["x"] - 12), max(0, e["y"] - 12)
        x1, y1 = min(w, e["x"] + e["w"] + 12), min(h, e["y"] + e["h"] + 12)
        behind = composite([(lay, o["x"], o["y"]) for o, lay in drawable if o["z"] <= e["z"]], (w, h))
        alone = composite([(layer, e["x"], e["y"])], (w, h))

        def on_checker(c):
            return c[0] * c[1][..., None] + checker * (1 - c[1][..., None])
        tiles = [composite([(rgba, 0, 0)], (w, h))[0], on_checker(alone), on_checker(behind)]
        k = max(1, min(4, 600 // max(1, y1 - y0)))  # 小部件放大，看得清楚殘留與接縫
        sheet = Image.new("RGB", (3 * (x1 - x0) * k + 16, (y1 - y0) * k), "white")
        for i, t in enumerate(tiles):
            tile = Image.fromarray(t[y0:y1, x0:x1].astype(np.uint8)).resize(((x1 - x0) * k, (y1 - y0) * k), Image.LANCZOS)
            sheet.paste(tile, (i * ((x1 - x0) * k + 8), 0))
        out.mkdir(exist_ok=True)
        sheet.save(out / f"{e['name']}.png")


def _unassigned_regions(mask, masks, top=10, min_area=20):
    """未被任何部件涵蓋的前景區塊（最大的幾塊），附上最近的部件，供 Agent 判斷是漏畫還是特效。"""
    n, _, stats, cents = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    boxes = {k: _bbox(m) for k, m in masks.items() if m.any()}
    out = []
    for i in sorted(range(1, n), key=lambda i: -stats[i, 4])[:top]:
        x, y, w, h, area = (int(v) for v in stats[i])
        if area < min_area:
            break
        cx, cy = cents[i]
        gap = lambda b: max(b[0] - cx, 0, cx - (b[0] + b[2])) ** 2 + max(b[1] - cy, 0, cy - (b[1] + b[3])) ** 2
        near = min(boxes, key=lambda k: gap(boxes[k])) if boxes else None
        out.append({"bbox": [x, y, w, h], "area": area, "nearest_part": near,
                    "distance_px": round(gap(boxes[near]) ** 0.5, 1) if near else None})
    return out


def write_reports(wd):
    """依 metadata.json 重寫 missing_parts.json 與 repair_tasks.md。回傳 (缺少的必要部件, 需人工修補的部件)。"""
    meta = load_json(Path(wd) / "metadata.json")
    entries = meta["parts"]
    names = {e["name"] for e in entries}
    missing_required = [n for n in required_parts(meta.get("preset", "humanoid-chibi"), meta.get("absent", [])) if n not in names]
    manual = [{"name": e["name"], "reason": e["reason"], "hidden_ratio": e.get("hidden_ratio"), "layer": e.get("file")}
              for e in entries if e["status"] == "needs_manual"]
    save_json(Path(wd) / "missing_parts.json", {"missing_required": missing_required, "needs_manual": manual,
                                                "underlay_gaps": meta.get("underlay_gaps", []),
                                                "unassigned_ratio": meta["unassigned_ratio"],
                                                "unassigned_regions": meta.get("unassigned_regions", [])})
    _write_repair_tasks(Path(wd), missing_required, manual, entries, meta)
    if (Path(wd) / "masks").is_dir() and (Path(wd) / "parts.json").exists():  # 人工補畫素材包（manual/<部件>/）
        from . import manual_kit
        odir = overrides_dir(Path(wd), load_json(Path(wd) / "parts.json"))
        manual_kit.write(wd, entries, meta["canvas"], odir, load_provenance(odir))
    return missing_required, [m["name"] for m in manual]


def _write_repair_tasks(wd, missing_required, manual, entries, meta):
    lines = ["# 修補任務", "", "由 `c2s prepare` 產生。修完後不需要重新分析，照下方指令接續即可。", ""]
    if meta.get("exposure_scope"):
        lines += [f"**補圖只對這些動畫有效：{'、'.join(sorted(meta['exposure_scope']))}。** 被遮住的區域只補了動畫會露出的那一圈，"
                  "其餘是透明的；新增動作、加大幅度、改圖層順序或單獨使用圖層之前，要重新執行 `c2s run --resume` 重算露出範圍。", ""]
    if missing_required:
        lines += ["## 缺少的必要部件", ""] + [f"- [ ] `{n}`：在 parts.json 補上 polygon 或 mask 後重新執行 `c2s prepare`" for n in missing_required] + [""]
    if meta.get("absent"):
        lines += ["## 畫面上看不到的必要部件（可選擇補畫）", "",
                  "parts.json 宣告這些部件在原圖完全看不到，目前沒有骨頭也沒有動畫。要讓它動，畫好後在 parts.json 加上該部件、"
                  "從 absent 移除，再執行 `c2s run`。", ""] + [f"- [ ] `{n}`" for n in meta["absent"]] + [""]
    from .exposure import describe_sources
    by_name = {e["name"]: e for e in entries}
    agent = [e for e in entries if any(s["result"] == "needs_agent" for s in e.get("exposed", {}).get("sources", []))]
    if agent:
        lines += ["## 可以先交給 Agent 雲端生圖補露出圈", "",
                  "本機來源（See-through、鏡射、本機補圖模型）都沒補好，使用者已許可雲端生圖、次數也還沒用完。輸入圖只有露出圈塗成洋紅色；"
                  "流程見 Skill 的 `references/generative-repair.md`：`c2s prepare --begin <部件>` → 生成 → "
                  "`c2s prepare --generated <部件>=<原始輸出>` → `c2s review` → `c2s run <圖片> --resume`。", ""]
        lines += [f"- [ ] `{e['name']}`：`gen_inputs/{e['name']}.png`" for e in agent] + [""]
    if manual:
        lines += ["## 需要人工修補的圖層", ""]
        for m in manual:
            lines += [f"- [ ] `{m['name']}`：{m['reason']}",
                      f"  - 草稿圖層：`{m['layer'] or '（無，需整張重畫）'}`",
                      f"  - 修好後執行：`c2s prepare --replace {m['name']}=<修好的.png>`"
                      f"（PNG 尺寸要等於整張畫布 {meta['canvas'][0]}x{meta['canvas'][1]}，或與草稿圖層相同）",
                      f"  - 素材包：`manual/{m['name']}/`（原圖裁切、可見像素、要畫的範圍、完整輪廓參考、最佳候選、README）"]
            lines += [f"  - 露出圈試過：{s}" for s in describe_sources(by_name[m["name"]].get("exposed", {}))]
        lines.append("")
    ai = [e for e in entries if e["status"] in gen_repair.STATUS.values()]
    if ai:
        lines += ["## 已用生成圖或參考圖補上被遮住的區域", "",
                  "原始看得見的像素沒有改變；來源、Prompt 與量測值見 overrides 目錄的 `provenance.json`。", ""]
        seen = {None: "尚未目視判定", "pass": "目視通過", "unsure": "目視不確定，待確認", "fail": "目視不通過"}
        lines += [f"- `{e['name']}`：{e['status']}（{e.get('repair_source')}），{seen[(e.get('review') or {}).get('verdict')]}"
                  + ("" if e.get("raw_verified", True) else "，**來源未驗證**（在生成工具的輸出目錄找不到相同的檔案）") for e in ai] + [""]
    auto = [e for e in entries if e["status"] == "auto_repaired"]
    if auto:
        lines += ["## 已自動填補（OpenCV 邊緣延伸）", ""]
        for e in auto:
            ring = e.get("exposed")
            if e.get("repair_reliable", True):
                note = "可靠"
            elif ring and ring.get("source"):
                from .exposure import SOURCE_LABELS
                note = (f"邊緣延伸補不好，動畫會露出的一圈改由{SOURCE_LABELS[ring['source']]}補上並通過判定（佔圖層 {ring['ratio']:.0%}）；"
                        f"只對 {'、'.join(sorted(ring['animations']))} 有效，換動作要重算")
            elif ring and ring["reliable"]:
                # 整塊補不可信，但只留下動畫會露出的那一圈，而那一圈補得可靠
                note = (f"只保留動畫會露出的一圈（佔圖層 {ring['ratio']:.0%}），這一圈補得可靠；"
                        f"只對 {'、'.join(sorted(ring['animations']))} 有效，換動作要重算")
            else:
                at = ring or e
                note = (f"**不可靠**（留出誤差 {at.get('holdout_error')}、被遮輪廓 {at.get('contour_exposed', e.get('contour_hidden'))}）"
                        + (f"，動畫中露出 {e['exposure']:.1%}（門檻內），建議目視" if e.get("exposure") else "，動畫中沒有露出"))
            lines.append(f"- `{e['name']}`：{note}")
        lines.append("")
    if meta.get("enclosed_behind"):
        lines += ["## 部件裡被後方部件佔據的區域（請確認，工具不會自動修改）", "",
                  "這些區塊被前面的部件整圈包住，卻歸給排在後面的部件。是鏤空（蕾絲孔、髮絲間的縫）就不用處理；"
                  "是歸屬錯誤（例如臉上的眼嘴被歸給後髮）就修改 parts.json 的範圍後重跑 `c2s run --resume`。", ""]
        lines += [f"- [ ] `{r['part']}` 內有 {r['px']} 像素（{r['regions']} 塊，x={r['bbox'][0]} y={r['bbox'][1]} 寬={r['bbox'][2]} "
                  f"高={r['bbox'][3]}）歸給 `{r['owner']}`" for r in meta["enclosed_behind"]] + [""]
    if meta["unassigned_ratio"] > 0.01:
        lines += ["## 未分配像素", "", f"- 有 {meta['unassigned_ratio']:.1%} 的前景像素不屬於任何部件。"
                  "緊貼部件的小區塊多半是漏畫（擴大該部件的 polygon）；遠離角色的多半是特效，可以忽略。", ""]
        lines += [f"- 區塊 x={r['bbox'][0]} y={r['bbox'][1]} 寬={r['bbox'][2]} 高={r['bbox'][3]}，{r['area']} 像素，"
                  f"最近的部件 `{r['nearest_part']}`（距離 {r['distance_px']}px）" for r in meta.get("unassigned_regions", [])] + [""]
    if len(lines) == 4:
        lines.append("目前沒有待處理的修補任務。")
    (wd / "repair_tasks.md").write_text("\n".join(lines), encoding="utf-8")


def _write_preview(wd, source, recomposed, entries):
    """layer_preview.png：原圖 | 圖層重組（洋紅＝未分配像素） | 部件範圍標示。"""
    h, w = source.shape[:2]
    label = Image.fromarray((source * 0.35 + 255 * 0.65).astype(np.uint8))
    draw = ImageDraw.Draw(label)
    palette = [(230, 60, 60), (60, 140, 230), (40, 170, 90), (230, 150, 30), (150, 80, 200), (30, 170, 180), (200, 80, 150)]
    for i, e in enumerate(e for e in entries if "file" in e):
        c = palette[i % len(palette)]
        draw.rectangle([e["x"], e["y"], e["x"] + e["w"] - 1, e["y"] + e["h"] - 1], outline=c, width=2)
        draw.text((e["x"] + 4, e["y"] + 3), f"{e['name']} z{e['z']} {e['status']}", fill=c)
        px, py = e["pivot"]
        draw.ellipse([px - 4, py - 4, px + 4, py + 4], fill=c, outline=(0, 0, 0))
    sheet = Image.new("RGB", (w * 3 + 20, h), (255, 255, 255))
    for i, img in enumerate([Image.fromarray(source.astype(np.uint8)), Image.fromarray(recomposed.astype(np.uint8)), label]):
        sheet.paste(img, (i * (w + 10), 0))
    sheet.save(wd / "layer_preview.png")
