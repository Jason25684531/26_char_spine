"""High Quality 拆補圖（design D8）：在 prepare 之後，以完整部件輪廓重建每個部件，被遮住的區域走候選階梯，
每個候選經對位、配色、純度（D5）與接縫檢查才採用。Standard 不呼叫這裡，輸出不變。

輸入都是 prepare 寫出的檔案：source_rgba.png、metadata.json、masks/（visible／amodal／repair／unknown）、
seethrough_candidates/，外部候選放在 hq/import/<部件>*.png（人工提供，不是自動生成）。
輸出：layers/ 與 metadata.json 的部件紀錄、masks/ 同步、hq/report.json、hq/coverage.png（補圖範圍圖）、
masks/<部件>.outline.png（完整部件輪廓＝編輯安全範圍）、hq/candidates/（每個試過的候選，供比較）。
"""
import re
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from . import C2SError, cleanliness, gen_repair, inpaint, load_json, material, save_json
from .analyzer import ALPHA_MIN
from .fusion import SEAM_BAND, SEAM_DELTA_MAX, fuse, judge
from .ownership import GAP, MATCH, _touching, back_layers
from .providers import REPAIR_PROVIDERS
from .rig_builder import default_role

QUALITIES = ("standard", "high")
COPY_TOL = 0.06        # 候選與原圖（遮擋者）幾乎相同的色差（與 fusion 判定照抄的門檻相同）
FOREIGN_PX = 25        # 候選在補圖區裡像別的部件、而且連成一塊的像素：一塊達到這個數就不採用。污染是局部的一塊，
                       # 不按補圖區比例算（實測後髮 5.8 萬 px 的補圖區裡抄進 1064 px 的吉他，按 2% 算會放行）
COVERAGE_MIN = 0.9     # 候選至少要蓋住補圖區的這個比例；剩下的小縫由候選與可見像素往內延伸
FRAGMENT_FRAC = 0.02   # 部件可見範圍裡與主體不相連、面積小於主體這個比例的碎塊
FLAT_RATIO = 0.35     # 補圖區的紋理強度（平均梯度）低於旁邊看得見像素的這個比例：平塗色塊，不採用
FLAT_MIN = 4.0        # 看得見的像素本身梯度低於這個值（純色部件）就不判平塗
NEAR = 48             # 「旁邊」：離補圖區這個距離內（px）
REVIEW_PX = 50         # 只有一個來源判定是別的部件的像素超過這個數：部件待複核
CLOUD_PURPOSE = "image_generation"
# 生成式候選只用在剛體道具與頭／身體後方的背層：v1.5.1 審查 head／body 用紋理合成的 8 個部件全數變差，v1.5.2 先導 arm_r 補圖變差
GENERATIVE_BASIS = "v1.5.1 審查：頭與身體用紋理合成 8/8 變差；v1.5.2 先導角色兩位審查者：剛體道具與後方背層變好，手臂變差"


def generative_roles(entries):
    """{部件: {allowed, role, reason}}：角色依 parts／rig 模板的 role（沒填用 rig_builder.default_role）。
    允許：prop（剛體道具）；hair 而且 z 在所有 head／body 之下（背層）。其他角色的缺口維持重建前並列入人工補畫。"""
    role = {n: e.get("role") or default_role(n) for n, e in entries.items()}
    behind = back_layers([{"name": n, "z": e["z"], "role": role[n]} for n, e in entries.items()])
    out = {}
    for n, e in entries.items():
        back = n in behind
        ok = role[n] == "prop" or back
        out[n] = {"allowed": ok, "role": role[n], "reason": "剛體道具" if role[n] == "prop" else
                  "背層（hair，z 在 head／body 之下）" if back else "不在允許清單（剛體道具、背層）"}
    return out


class Unavailable(Exception):
    """候選來源沒有安裝、沒有素材或沒有許可：記錄原因，換下一個來源。"""


def _bbox(mask):
    ys, xs = np.nonzero(mask)
    return [int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)] if len(xs) else None


def _err(cand, rgb):
    return np.abs(cand[..., :3].astype(np.int16) - rgb).mean(-1) / 255


def _core_palette(rgba, mask):
    solid = mask & (rgba[..., 3] > 200)
    inner = cv2.erode(solid.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    return material.palette(rgba[..., :3], inner if inner.sum() >= 50 else solid)


ST_FILE = re.compile(r"^(?P<name>.+)_(?P<strategy>seethrough(?:-material|-best)?)_seed(?P<seed>[^_]+)$")


def seethrough_candidates(wd, names):
    """{部件: [(策略, seed, RGBA)]}，seethrough_candidates/ 中 prepare 算好的候選（畫布座標）。"""
    out = {n: [] for n in names}
    for p in sorted((Path(wd) / "seethrough_candidates").glob("*.png")):
        m = ST_FILE.match(p.stem)
        if m and m["name"] in out:
            out[m["name"]].append((m["strategy"], m["seed"], np.array(Image.open(p).convert("RGBA"))))
    return out


def refine_owner(rgba, vis, z, st):
    """歸屬精修（D8-1）：See-through 候選說這個像素畫的是另一個部件 Q（Q 的候選相符、自己的候選不相符），
    而且顏色不是自己的材質、是 Q 的材質（兩個來源同意）：改歸 Q。只有一個來源這麼說：記為待複核，不改。
    之後與主體不相連、顏色不是自己材質的小碎塊，歸給緊鄰而且材質相符的部件。
    vis：{部件: bool}（彼此不重疊）；st：{部件: [(策略, seed, RGBA)]}。回傳 (新 vis, 移動 [{part, to, basis, px, bbox}], 待複核 {部件: px})。"""
    rgb = rgba[..., :3]
    solid = rgba[..., 3] > 200
    names = sorted(vis, key=lambda n: z[n])
    pal = {n: _core_palette(rgba, vis[n]) for n in names}
    says = {n: np.any([(c[..., 3] > 128) & (_err(c, rgb) < MATCH) for s, _, c in st.get(n, []) if s == "seethrough"]
                      or [np.zeros(solid.shape, bool)], axis=0) for n in names}
    has_st = {n: any(s == "seethrough" for s, _, _ in st.get(n, [])) for n in names}
    # 材質只取自己的圖層也認得的像素：被誤判進來的琴弦數量多時，會混進「自己的材質」
    own = {n: _core_palette(rgba, vis[n] & says[n]) if has_st[n] else None for n in names}
    own = {n: pal[n] if own[n] is None else own[n] for n in names}
    # 部件邊緣是兩個部件的反鋸齒混色，兩個來源本來就常不一致；待複核只算內部
    interior = {n: cv2.erode(vis[n].astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool) for n in names}
    new = {n: m.copy() for n, m in vis.items()}
    moves, review = [], {}
    for p in names:
        taken = np.zeros(solid.shape, bool)
        for q in sorted(names, key=lambda n: -z[n]):
            if q == p or pal[q] is None:
                continue
            claim = vis[p] & solid & says[q] & ~says[p] & ~taken
            if not claim.any():
                continue
            agree = claim & material.foreign(rgb, claim, own[p]) & ~material.foreign(rgb, claim, pal[q])
            review[p] = review.get(p, 0) + int((claim & ~agree & interior[p]).sum())
            if agree.any():
                new[p] &= ~agree
                new[q] |= agree
                taken |= agree
                moves.append({"part": p, "to": q, "basis": ["seethrough", "material"], "px": int(agree.sum()), "bbox": _bbox(agree)})
    k = np.ones((3, 3), np.uint8)
    for p in names:
        n, lab, stats, _ = cv2.connectedComponentsWithStats(new[p].astype(np.uint8), connectivity=8)
        if n <= 2 or pal[p] is None:
            continue
        main = stats[1:, cv2.CC_STAT_AREA].max()
        for c in range(1, n):
            if stats[c, cv2.CC_STAT_AREA] >= FRAGMENT_FRAC * main:
                continue
            blob = lab == c
            # 第二個來源：顏色不是自己的材質，或自己的 See-through 圖層沒有畫到這塊（胸口的花瓣顏色和紅袖子一樣，只能靠分割）
            basis = [b for b, hit in (("material", material.foreign(rgb, blob, pal[p])[blob].mean() > 0.5),
                                      ("seethrough", has_st[p] and not (says[p] & blob).any())) if hit]
            if not basis:  # 自己的材質、自己的圖層也畫了：可能是自己的鏤空或髮梢，不動
                continue
            ring = cv2.dilate(blob.astype(np.uint8), k).astype(bool) & ~blob
            near = [(int((ring & new[q]).sum()), q) for q in names if q != p and pal[q] is not None]
            near = [(t, q) for t, q in near if t and material.foreign(rgb, blob, pal[q])[blob].mean() <= 0.5]
            if not near:
                review[p] = review.get(p, 0) + int(blob.sum())
                continue
            q = max(near)[1]
            new[p] &= ~blob
            new[q] |= blob
            moves.append({"part": p, "to": q, "basis": ["fragment", *basis], "px": int(blob.sum()), "bbox": _bbox(blob)})
    return new, moves, {n: px for n, px in review.items() if px}


def _small(mask):
    """mask 的連通區塊中小於主塊 FRAGMENT_FRAC 的（碎點）：[(區塊遮罩)]。"""
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    if n <= 2:
        return []
    main = stats[1:, cv2.CC_STAT_AREA].max()
    return [lab == c for c in range(1, n) if stats[c, cv2.CC_STAT_AREA] < FRAGMENT_FRAC * main]


def _settle_moves(before, after, allowed, behind=()):
    """歸屬精修的搬移哪些撤回（像素回到原本的部件）。回傳 (新 vis, {撤回的接收部件: px})：
    - 不在允許清單的部件不接收搬入的像素（v1.5.2 先導：arm_r 多出吉他邊飾與花葉碎屑）；整塊被接收部件原有的像素
      包住的例外（臉上被判給後髮的五官）：留在別的部件會在接收部件中間開洞
    - 背層（behind：ownership.back_layers）不接收整塊被前面部件包住的像素：背層不會從不透明的頭、身體中間露出來
      （臉上的深色妝和後髮同色，See-through 與材質兩個來源其實都只是顏色相符）
    - 原部件被搬走一圈、剩下的原圖像素成了碎點：撤回碰到它的那塊搬移
    - 搬進來在新部件裡自成碎點（先導角色實測：c2s check 多出的 1～5 px fragment 多數是這種）"""
    out = {n: m.copy() for n, m in after.items()}
    reverted = {}

    def give_back(blob, q):
        out[q] &= ~blob
        for p, b in before.items():
            out[p] |= blob & b
        reverted[q] = reverted.get(q, 0) + int(blob.sum())
    k = np.ones((3, 3), np.uint8)
    front = np.zeros(next(iter(before.values())).shape, bool)  # 背層以外的部件原有的像素
    for p, m in before.items():
        if p not in behind:
            front |= m
    for q in out:
        if not (out[q] & ~before[q]).any() or (q in allowed and q not in behind):
            continue
        n, lab = cv2.connectedComponents((out[q] & ~before[q]).astype(np.uint8), connectivity=8)
        for c in range(1, n):
            blob = lab == c
            ring = cv2.dilate(blob.astype(np.uint8), k).astype(bool) & ~blob
            inside = not (ring & ~(front if q in behind else before[q])).any()
            if inside == (q in behind):  # 背層：被前面的部件包住就撤回；不在允許清單的部件：沒被自己包住就撤回
                give_back(blob, q)
    for p in out:
        for speck in _small(out[p]):
            if (speck & ~before[p]).any():
                continue
            ring = cv2.dilate(speck.astype(np.uint8), k).astype(bool)
            gone = before[p] & ~out[p]
            n, lab = cv2.connectedComponents(gone.astype(np.uint8), connectivity=8)
            for c in set(np.unique(lab[ring & gone])) - {0}:
                for q in out:
                    if q != p and ((lab == c) & out[q]).any():
                        give_back((lab == c) & out[q], q)
    for q in out:
        for blob in _small(out[q]):
            if not (blob & before[q]).any():
                give_back(blob, q)
    return out, reverted


def regions(fg, vis, amodal, repair, unknown, zown, z):
    """四種區域（D8-2）：可見、必要補圖（完整輪廓內被前面部件擋住）、合法透明（輪廓圍住的原圖背景）、
    未知（沒有輪廓證據卻被擋住、或歸屬不確定）。未知不當透明：由候選補上並標為推測性補圖。"""
    front = fg & (zown > z)
    contour = vis | (amodal if amodal is not None else False)
    required = contour & front & ~vis
    speculative = (repair & front & ~contour & ~vis) | (unknown & required)
    required &= ~speculative
    closed = cv2.morphologyEx(contour.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((GAP, GAP), np.uint8)).astype(bool)
    return {"visible": vis, "required": required, "speculative": speculative, "legal_transparent": closed & ~fg & ~contour,
            "front": front}


def check(rgba, cand, part, fill, vis, owner_of, pal_own, pals, own_pixels_only=False):
    """候選的對位後檢查：覆蓋、純度（照抄遮擋者、或像遮擋者的材質）、接縫。回傳 (配色後的 RGB, 缺陷清單, 量測值)。
    own_pixels_only：候選的每個像素都是從這個部件自己看得見的像素搬來的（紋理合成），不查顏色像不像遮擋物
    （實測自己少見的顏色碰巧和吉他同色，33～111 px 的誤判；v1.5.2 先導角色實測拿掉這個例外，後髮與裙子被審查判 BETTER 的補圖
    全被擋下，頭頂的拼貼卻仍通過：拼貼不是顏色污染，這道檢查量不到）。
    缺陷格式與 quality.check 相同：kind、part、from、basis、px、bbox。"""
    src = rgba[..., :3].astype(np.float32)
    op = cand[..., 3] > 128
    both = vis & op & (rgba[..., 3] > 200)
    shift = (src[both] - cand[both][:, :3]).mean(0) if both.sum() >= 50 else np.zeros(3, np.float32)
    rgb = np.clip(cand[..., :3].astype(np.float32) + shift, 0, 255).astype(np.uint8)  # 整體配色：亮度與色溫對齊原圖
    defects, m = [], {"coverage": round(float((op & fill).sum() / max(1, fill.sum())), 4)}
    if m["coverage"] < COVERAGE_MIN:
        defects.append({"kind": "uncovered", "part": part, "px": int((fill & ~op).sum()), "bbox": _bbox(fill & ~op)})
    at = fill & op
    copied = at & (np.abs(rgb.astype(np.float32) - src).mean(-1) / 255 < COPY_TOL) & material.foreign(rgb, at, pal_own)
    for q in () if own_pixels_only else _owners(owner_of[at]):
        if q == part:
            continue
        here = at & (owner_of == q)
        like = here & material.foreign(rgb, here, pal_own) & ~material.foreign(rgb, here, pals.get(q)) if pals.get(q) is not None \
            else np.zeros_like(here)
        bad = (copied & here) | like
        bad = _blobs(bad, FOREIGN_PX)
        if bad.any():
            basis = (["occluder_copy"] if (copied & here).any() else []) + (["material"] if like.any() else [])
            defects.append({"kind": "foreign", "part": part, "from": str(q), "basis": basis, "px": int(bad.sum()), "bbox": _bbox(bad)})
    near = _near(vis & (rgba[..., 3] > 200), fill)
    core = cv2.erode(at.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)  # 補圖區內部：不算和可見像素的接縫
    if near.sum() >= 200 and core.sum() >= 200:
        m.update(texture_visible=round(float(_grad(rgba[..., :3])[near].mean()), 2), texture_fill=round(float(_grad(rgb)[core].mean()), 2))
        if m["texture_visible"] >= FLAT_MIN and m["texture_fill"] < FLAT_RATIO * m["texture_visible"]:
            defects.append({"kind": "flat", "part": part, "px": int(core.sum()), "bbox": _bbox(core),
                            "value": m["texture_fill"], "against": m["texture_visible"]})
    kb = 2 * SEAM_BAND + 1
    band = vis & op & cv2.dilate(fill.astype(np.uint8), np.ones((kb, kb), np.uint8)).astype(bool)
    m["seam_delta"] = round(float(np.abs(rgb[band].astype(np.float32) - src[band]).mean() / 255), 4) if band.any() else 0.0
    if m["seam_delta"] > SEAM_DELTA_MAX:
        defects.append({"kind": "seam", "part": part, "px": int(band.sum()), "bbox": _bbox(band), "value": m["seam_delta"]})
    return rgb, defects, m


MIGAN_BAND = 24  # 每次只補離已知像素這個距離內的一圈，由外往內：整個被遮區一次開洞時，模型在洞中央畫出不相干的臉、琴弦（實測後髮）


def _owners(owner):
    """歸屬陣列裡出現的部件名稱（排序）。沒有部件認領的像素是 None：另外處理，不和名稱一起排序。"""
    return sorted({q for q in owner.tolist() if q is not None})


def _blobs(mask, min_px):
    """mask 中面積至少 min_px 的連通區塊（8 連通）。"""
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    return np.isin(lab, [i for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] >= min_px])


def _near(mask, fill):
    """mask 中離 fill 不超過 NEAR 的像素（內縮 2px，不含輪廓線）。"""
    inner = cv2.erode(mask.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    return inner & (cv2.distanceTransform((~fill).astype(np.uint8), cv2.DIST_L2, 3) <= NEAR)


def _grad(rgb):
    g = cv2.cvtColor(np.ascontiguousarray(rgb), cv2.COLOR_RGB2GRAY).astype(np.float32)
    return np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))


def _migan(rgba, vis, fill):
    if inpaint.missing():
        raise Unavailable(f"本機補圖模型未安裝（{inpaint.home()}）")
    grow = cv2.dilate((fill | vis).astype(np.uint8), np.ones((33, 33), np.uint8)).astype(bool)
    ys, xs = np.nonzero(grow)
    box = np.s_[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    known = vis[box] & (rgba[box][..., 3] > 200)
    todo = fill[box] & ~known
    rgb = np.ascontiguousarray(rgba[box][..., :3])
    while todo.any():
        now = todo & (cv2.distanceTransform((~known).astype(np.uint8), cv2.DIST_L2, 3) <= MIGAN_BAND)
        now = now if now.any() else todo
        # 模型只看這個部件自己的像素（原圖可見＋已補好的）：其他地方先由它們邊緣延伸鋪滿，遮擋物不進模型的視野
        rgb = inpaint.repair(REPAIR_PROVIDERS["opencv"](rgb, ~known), now)
        known |= now
        todo &= ~now
    cand = np.zeros_like(rgba)
    cand[box][..., :3] = rgb
    cand[..., 3] = (fill | vis) * 255
    return cand


def _texture(rgba, vis, fill):
    """只用這個部件自己看得見的像素逐塊合成：顏色都來自自己，不會帶進別的部件。實測 MI-GAN 在身體、裙子的大片被遮區
    補出橘色色塊與方格雜點，被純度檢查擋下後由這一層接手。"""
    solid = vis & (rgba[..., 3] > 200)
    inner = cv2.erode(solid.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    near = _near(solid, fill)
    # 只取內部的像素當紋理：邊緣是和相鄰部件的混色（實測裙子貼著吉他的那圈被抄進被遮區，判成像吉他）。
    # 優先取補圖區旁邊的：頭頂被花冠擋住的地方該接髮線的頭髮，不是整張臉的彩繪
    src = near if near.sum() >= 200 else inner if inner.sum() >= 200 else solid
    rgb = material.resynthesize(rgba[..., :3], fill, src)
    if rgb is None:
        raise Unavailable("看得見的像素太少，無法合成紋理")
    cand = np.zeros_like(rgba)
    cand[..., :3] = rgb
    cand[..., 3] = (vis | (fill & np.any(rgb != rgba[..., :3], -1))) * 255  # 沒合成到的地方還是原圖（遮擋物）：不算有內容
    return cand


def ladder(rgba, part, fill, vis, contour, front, owner_of, pal_own, pals, st, imports, before, cand_dir=None, generative_ok=True):
    """逐區域的候選階梯（D4）：fill 的每個連通區域（缺口）各自選來源。重建前的內容是每個缺口的基準：
    它在該區通過檢查就保留（候選不可能嚴格更好）；否則依序試 See-through → MI-GAN → 自己的紋理合成 → 本機生成式
    → 匯入的外部候選（人工提供），該區採用第一個通過的。全部不通過的缺口維持重建前並列入人工補畫，不影響其他缺口。
    每個缺口都定了，之後的來源不啟動。回傳 (缺口清單, 嘗試紀錄)；缺口：{mask, px, bbox, result, source, candidate, id, rgb, alpha}。"""
    def closed():
        if not generative_ok:
            raise Unavailable(f"部件角色不在生成式候選的允許清單（{GENERATIVE_BASIS}）")

    def see():
        closed()
        if not st:
            raise Unavailable("See-through 沒有這個部件的候選")
        for strategy, seed, c in st:
            yield f"{strategy} seed {seed}", c

    def migan():
        closed()
        yield "MI-GAN", _migan(rgba, vis, fill)

    def texture():
        closed()
        yield "自己看得見的紋理合成", _texture(rgba, vis, fill)

    def imported():
        if not imports:
            raise Unavailable("沒有匯入的外部候選（hq/import/<部件>*.png）")
        for path in imports:
            gen = np.array(Image.open(path).convert("RGBA"))
            fused, m = fuse(rgba, contour | fill, front, gen)  # 自動對位（縮放＋位移）與配色，只取補圖區
            reasons = judge(m, precomposite_check=False)
            if reasons:
                yield f"{Path(path).name}（人工提供）", ValueError("；".join(reasons))
                continue
            yield f"{Path(path).name}（人工提供）", fused

    n, lab = cv2.connectedComponents(fill.astype(np.uint8), connectivity=8)
    nv, lv, sv, _ = cv2.connectedComponentsWithStats(vis.astype(np.uint8), connectivity=8)
    body = np.isin(lv, [i for i in range(1, nv) if sv[i, cv2.CC_STAT_AREA] >= FRAGMENT_FRAC * sv[1:, cv2.CC_STAT_AREA].max()])
    touch = cv2.dilate(body.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)  # 主體（不算碎屑）旁邊
    gaps = []
    for i in range(1, n):
        m = lab == i
        if not (m & touch).any():  # 和部件主體不相連：補上只會多一塊漂浮碎塊（fragment），維持重建前
            gaps.append({"mask": m, "px": int(m.sum()), "bbox": _bbox(m), "baseline": [], "result": "detached",
                         "source": "before", "candidate": "重建前的內容", "id": None})
            continue
        base = check(rgba, before, part, m, vis, owner_of, pal_own, pals)[1]
        gaps.append({"mask": m, "px": int(m.sum()), "bbox": _bbox(m), "baseline": [d["kind"] for d in base],
                     "result": "failed" if base else "kept", "source": "before", "candidate": "重建前的內容", "id": None})
    trail = []
    for source, produce in (("seethrough", see), ("migan", migan), ("texture", texture), ("imported", imported)):
        todo = [g for g in gaps if g["result"] == "failed"]
        if not todo:
            break
        try:
            for i, (label, cand) in enumerate(produce()):
                if isinstance(cand, Exception):
                    trail.append({"source": source, "candidate": label, "result": "reject", "reasons": [f"無法對位：{cand}"]})
                    continue
                if cand_dir is not None:
                    cand_dir.mkdir(parents=True, exist_ok=True)
                    Image.fromarray(cand).save(cand_dir / f"{part}_{source}_{i}.png")
                entry = {"source": source, "candidate": label, "id": f"{source}_{i}", "result": "reject", "defects": [], "metrics": []}
                for g in todo:
                    rgb, defects, m = check(rgba, cand, part, g["mask"], vis, owner_of, pal_own, pals,
                                            own_pixels_only=source == "texture")
                    entry["defects"] += defects
                    entry["metrics"].append({"bbox": g["bbox"], **m})
                    if not defects:
                        g.update(result="adopted", source=source, candidate=label, id=f"{source}_{i}", rgb=rgb, alpha=cand[..., 3])
                        entry["result"] = "pass"
                trail.append(entry)
                todo = [g for g in todo if g["result"] == "failed"]
                if not todo:
                    break
        except Unavailable as e:
            trail.append({"source": source, "result": "unavailable", "reason": str(e)})
        except C2SError as e:  # 來源執行失敗（模型壞了）：換下一個
            trail.append({"source": source, "result": "error", "reason": str(e)[:300]})
    return gaps, trail


def audit(rgba, layer, part, vis, front, owner_of, pal_own, pals):
    """已發布圖層（人工修補圖）的純度：看得見的範圍外、又不在前面部件後方的像素是越界（蓋到後面部件的可見區或原圖背景），
    與原圖相同就是抄了那個部件（foreign）；前面部件後方的內容照候選檢查。回傳缺陷清單（空＝通過）。"""
    op = layer[..., 3] > 128
    behind = op & front & ~vis
    defects = [d for d in check(rgba, layer, part, behind, vis, owner_of, pal_own, pals)[1] if d["kind"] == "foreign"]         if behind.any() else []
    out = op & ~front & ~vis
    same = np.abs(layer[..., :3].astype(np.int16) - rgba[..., :3]).mean(-1) / 255 < COPY_TOL
    unowned = out & (owner_of == None) & (rgba[..., 3] > ALPHA_MIN)  # noqa: E711 — 物件陣列逐元素比較
    if unowned.sum() > FOREIGN_PX:  # 沒有部件認領的前景：來源無法確認，列為未知（待複核），不當透明也不算通過
        defects.append({"kind": "unknown", "part": part, "basis": ["no_owner"], "px": int(unowned.sum()), "bbox": _bbox(unowned)})
    for q in [None] + _owners(owner_of[out]):
        here = out & (owner_of == q) if q is not None else out & (rgba[..., 3] <= ALPHA_MIN)
        if here.sum() <= FOREIGN_PX:
            continue
        if q is not None and (here & same).sum() > FOREIGN_PX:
            defects.append({"kind": "foreign", "part": part, "from": q, "basis": ["copied_visible"], "px": int((here & same).sum()),
                            "bbox": _bbox(here & same)})
        rest = here & ~same if q is not None else here
        if rest.sum() > FOREIGN_PX:
            defects.append({"kind": "overfill", "part": part, "from": q, "basis": ["outside_contour"], "px": int(rest.sum()),
                            "bbox": _bbox(rest)})
    return defects


def cloud_gate(prov, purpose=CLOUD_PURPOSE, provider=gen_repair.IMAGE_GEN_TOOL):
    """雲端用途只在既有同意紀錄涵蓋用途與 Provider 時才可用；這裡從不新增或擴張同意，也不自己呼叫雲端
    （可用時由 Agent 走 c2s prepare --begin 的流程）。"""
    c = prov.get("cloud_consent") or {}
    if not c.get("granted"):
        return {"status": "BLOCKED", "purpose": purpose, "provider": provider, "reason": "這個角色沒有雲端處理的同意紀錄"}
    if c.get("scope") != provider or purpose not in c.get("purposes", [CLOUD_PURPOSE]):
        return {"status": "BLOCKED", "purpose": purpose, "provider": provider,
                "reason": f"既有同意（{c.get('scope')}，{'、'.join(c.get('purposes', [CLOUD_PURPOSE]))}）不涵蓋這個用途或 Provider"}
    return {"status": "available_via_agent", "purpose": purpose, "provider": provider,
            "reason": "同意紀錄涵蓋；High 模式不自動呼叫，需要時由 Agent 依 references/generative-repair.md 進行"}


def _extend_contour(rgba, vis, amodal, front, st, pal):
    """完整輪廓補上 See-through 圖層畫到、被前面部件擋住、顏色是自己材質、和輪廓相連、而且在輪廓凸包內的地方。
    amodal.png 是 prepare 交付的圖層範圍：人工修補圖在手臂橫過吉他處留了缺口時，輪廓也跟著缺。
    限在凸包內：只補輪廓上的缺口，不往外長（實測頭的圖層在花冠後面畫了一圈，往外長出兩隻像耳朵的肉色塊）。"""
    base = vis | (amodal if amodal is not None else False)
    hull = np.zeros(vis.shape, np.uint8)
    cv2.fillPoly(hull, [cv2.convexHull(np.argwhere(base)[:, ::-1].astype(np.int32))], 1)
    front = front & hull.astype(bool)
    ext = np.zeros(vis.shape, bool)
    for s, _, c in st:
        if s == "seethrough":
            here = (c[..., 3] > 128) & front & ~base
            ext |= here & ~material.foreign(c[..., :3], here, pal)
    if not ext.any():
        return amodal
    add = _touching(ext, base, 5)
    return base | add if add.any() else amodal


def _read_mask(path):
    return np.array(Image.open(path)) > 0 if path.exists() else None


def reconstruct(workdir, imports=None):
    """High Quality 重建。imports：{部件: [PNG]}，另外也讀 hq/import/<部件>*.png。先全部算完再寫入：
    中途出錯時不改動任何已發布的圖層。回傳 hq/report.json 的內容。"""
    wd = Path(workdir)
    rgba = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))
    meta = load_json(wd / "metadata.json")
    fg = rgba[..., 3] > ALPHA_MIN
    entries = {e["name"]: e for e in meta["parts"]}
    masks = wd / "masks"
    names = [e["name"] for e in sorted(meta["parts"], key=lambda e: e["z"]) if (masks / f"{e['name']}.visible.png").exists()]
    z = {n: entries[n]["z"] for n in names}
    vis = {n: _read_mask(masks / f"{n}.visible.png") & fg for n in names}
    unknown = _read_mask(masks / "unknown.png")
    unknown = unknown if unknown is not None else np.zeros(fg.shape, bool)
    st = seethrough_candidates(wd, names)
    gen = generative_roles({n: entries[n] for n in names})
    vis0 = vis
    vis, moves, review = refine_owner(rgba, vis, z, st)
    vis, reverted = _settle_moves(vis0, vis, {n for n in names if gen[n]["allowed"]},
                                  back_layers([{"name": n, "z": z[n], "role": gen[n]["role"]} for n in names]))
    owner_of = np.full(fg.shape, None, object)
    zown = np.full(fg.shape, -10 ** 9, np.int64)
    for n in names:
        owner_of[vis[n]] = n
        zown[vis[n]] = z[n]
    pals = {n: _core_palette(rgba, vis[n]) for n in names}
    prov = gen_repair.load_provenance(gen_repair.overrides_dir(wd, load_json(wd / "parts.json")))
    imports = {k: [Path(p) for p in v] for k, v in (imports or {}).items()}
    for p in sorted((wd / "hq" / "import").glob("*.png")):
        n = next((n for n in sorted(names, key=len, reverse=True) if p.stem == n or p.stem.startswith(n + "_")), None)
        if n:
            imports.setdefault(n, []).append(p)
    cand_root = wd / "hq" / "candidates"
    shutil.rmtree(cand_root, ignore_errors=True)
    report = {"quality": "high", "cloud": cloud_gate(prov), "ownership_moves": moves, "reverted_moves": reverted, "parts": {},
              "generative_roles": {"rule": "只用在剛體道具（prop）與背層（hair 且 z 在 head／body 之下）", "basis": GENERATIVE_BASIS}}
    out_layers, contours, fills = {}, {}, {}
    for n in names:
        e = entries[n]
        if e.get("role") in ("ground", "effect") or "file" not in e or not vis[n].any():
            continue  # 影子、特效不動
        am = _read_mask(masks / f"{n}.amodal.png")
        am = _extend_contour(rgba, vis[n], am, zown > z[n], st[n], pals[n])
        rep = _read_mask(masks / f"{n}.repair.png")
        r = regions(fg, vis[n], am, rep if rep is not None else np.zeros(fg.shape, bool), unknown, zown, z[n])
        fill = r["required"] | r["speculative"]
        rec = {"regions": {k: int(r[k].sum()) for k in ("visible", "required", "speculative", "legal_transparent")},
               "full_contour": am is not None, "review_px": review.get(n, 0), "generative": gen[n]}
        before = np.zeros_like(rgba)  # 重建前已發布的圖層（畫布座標）：每個缺口的基準
        if (wd / e["file"]).exists():
            lay = np.array(Image.open(wd / e["file"]).convert("RGBA"))
            before[e["y"]:e["y"] + lay.shape[0], e["x"]:e["x"] + lay.shape[1]] = lay
        human = e["status"] == "replaced"
        if human:  # 人工修補圖：通過純度、歸屬也沒變就原樣保留；不通過時它仍是各缺口的基準
            rec["audit"] = audit(rgba, before, n, vis[n], r["front"], owner_of, pals[n], pals)
            if not rec["audit"] and np.array_equal(vis[n], vis0[n]):
                rec.update(status="pass", adopted={"source": "replaced", "candidate": "已發布的人工修補圖", "id": None})
                report["parts"][n] = rec
                continue
        gaps = []
        if fill.any():
            gaps, rec["attempts"] = ladder(rgba, n, fill, vis[n], vis[n] | (am if am is not None else False) | fill, r["front"],
                                           owner_of, pals[n], pals, st[n], list(imports.get(n, [])), before, cand_root,
                                           generative_ok=gen[n]["allowed"])
        rec["gaps"] = [{k: g[k] for k in ("px", "bbox", "result", "source", "candidate", "id", "baseline")} for g in gaps]
        won = [g for g in gaps if g["result"] == "adopted"]
        failed = any(g["result"] == "failed" for g in gaps)
        doubt = r["speculative"].any() or rec["review_px"] > REVIEW_PX or bool(rec.get("audit"))
        rec["status"] = "failed" if failed else "review" if doubt else "pass"
        kinds = {(g["source"], g["candidate"], g["id"]) for g in won}
        rec["adopted"] = (dict(zip(("source", "candidate", "id"), next(iter(kinds)))) if len(kinds) == 1 else None if not won
                          else {"source": "mixed", "candidate": "、".join(sorted({g["candidate"] for g in won})), "id": None})
        if won:
            rec["speculative"] = {"px": int(r["speculative"].sum()), "bbox": _bbox(r["speculative"])} if r["speculative"].any() else None
            rec["repaired"] = {"px": int(fill.sum()), "bbox": _bbox(fill), "source": rec["adopted"]["source"],
                               "candidate": rec["adopted"]["id"]}
        elif failed:
            rec["repaired"] = {"px": int(fill.sum()), "bbox": _bbox(fill), "source": None, "candidate": None}
        report["parts"][n] = rec
        if not won and np.array_equal(vis[n], vis0[n]):  # 看撤回後的歸屬：搬移全被撤回的部件也不重寫（否則人工擦掉的像素會被原圖蓋回）
            continue  # 沒有缺口採用新內容、歸屬也沒變：已發布的圖層不動（失敗的缺口列入人工補畫，候選留在 hq/candidates/）
        layer = before.copy()  # 沒有採用候選的缺口維持重建前的內容
        holes = np.zeros(fill.shape, bool)
        for g in won:
            got = g["mask"] & (g["alpha"] > 128)
            layer[got, :3] = g["rgb"][got]
            layer[got, 3] = 255
            holes |= g["mask"] & ~got
        if holes.any():  # 候選沒蓋到的小縫：由已確定的像素往內延伸
            layer[..., :3] = np.where(holes[..., None], cv2.inpaint(np.ascontiguousarray(layer[..., :3]), holes.astype(np.uint8) * 255,
                                                                    3, cv2.INPAINT_TELEA), layer[..., :3])
            layer[holes, 3] = 255
        out = vis[n] | fill
        layer[~out] = 0  # 圖層＝kept＋各缺口的結果；範圍外的舊內容（含歸屬精修移走的像素）不留
        # kept：原圖可見且歸屬正確的像素逐像素等於原圖（含移進來的）。人工修補圖只寫這次移進來的：其餘可見範圍以人工的為準，
        # 擦掉（留成透明）的別部件碎片、改過的像素都不拿原圖蓋回去
        keep = vis[n] & ~vis0[n] if human else vis[n]
        layer[keep] = rgba[keep]
        layer = np.where(vis[n][..., None], layer, cleanliness.drop_dust(layer))  # 碎屑只清補圖與舊內容，不動 kept
        if (b := _bbox(layer[..., 3] > 0)) is not None:  # expose 量的是重建前的圖層：雜訊以交付的圖層重量（算法同 expose）
            sl = np.s_[b[1]:b[1] + b[3], b[0]:b[0] + b[2]]
            behind = np.any([vis[o] for o in names if z[o] < z[n]] or [np.zeros(fg.shape, bool)], axis=0)
            e["noise"] = cleanliness.measure(layer[sl], e.get("bleed", 0.0), (fg & ~behind)[sl])
        out_layers[n], contours[n], fills[n] = layer, out, (r["required"], r["speculative"])
    report["manual"] = [n for n, r in report["parts"].items() if r["status"] == "failed"]
    report["review"] = [n for n, r in report["parts"].items() if r["status"] == "review"]
    report["resized"] = _publish(wd, meta, entries, rgba, out_layers, contours, fills, vis, report)
    return report


def _publish(wd, meta, entries, rgba, out_layers, contours, fills, vis, report):
    """全部算完才寫：圖層、metadata、masks/、範圍圖、報告。外框變了的部件回傳，呼叫端要重建骨架。"""
    hq = wd / "hq"
    hq.mkdir(exist_ok=True)
    resized = []
    for n, layer in out_layers.items():
        e = entries[n]
        box = _bbox(layer[..., 3] > 0)
        if box is None:
            continue
        x, y, w, h = box
        if [e.get("x"), e.get("y"), e.get("w"), e.get("h")] != box:
            resized.append(n)
        Image.fromarray(layer[y:y + h, x:x + w]).save(wd / e["file"])
        rec = report["parts"][n]
        e.update(x=x, y=y, w=w, h=h, quality="high", hq=rec)
        if e["status"] != "replaced":  # 人工修補圖仍是人工修補圖：狀態與來源不改，重建的內容記在 hq
            e.update(status="auto_repaired", reason=None, repair_reliable=rec["status"] == "pass")
            if rec["adopted"]:  # 採用了候選：來源以 hq 紀錄為準。只因歸屬變動重寫的，來源不變
                e["repair_source"] = "hq/report.json" + (f"#{rec['adopted']['id']}" if rec["adopted"]["id"] else "")
        Image.fromarray(contours[n].astype(np.uint8) * 255).save(wd / "masks" / f"{n}.outline.png")  # 完整部件輪廓＝編輯安全範圍
        Image.fromarray(np.where(vis[n], rgba[..., 3], 0).astype(np.uint8)).save(wd / "masks" / f"{n}.visible.png")
        req, spec = fills[n]
        Image.fromarray(((req | spec) * 255).astype(np.uint8)).save(wd / "masks" / f"{n}.repair.png")
        Image.fromarray((contours[n] * 255).astype(np.uint8)).save(wd / "masks" / f"{n}.amodal.png")
        (wd / "repair_masks" / f"{n}.png").unlink(missing_ok=True)
    for n, rec in report["parts"].items():
        if rec["status"] == "failed" and entries[n]["status"] == "replaced":
            entries[n].update(quality="high", hq=rec)  # 沒通過的缺口列在 hq/report.json 的 manual；人工修補的狀態不改
        elif rec["status"] == "failed":
            entries[n].update(status="needs_manual", quality="high", hq=rec,
                              reason="High Quality 有缺口的候選全部未通過檢查，那些缺口維持重建前的內容（hq/report.json 的 gaps），需要人工補畫或外部候選")
    meta["quality"] = "high"
    meta.pop("exposure_scope", None)
    for e in meta["parts"]:
        e.pop("exposed", None)  # High 沒有露出圈：舊的露出圈紀錄不再描述目前的圖層
    save_json(wd / "metadata.json", meta)
    # High 不裁露出圈：完整輪廓就是成品。沒有露出圈狀態，品質檢查與 refine 就不會再照露出圈裁切
    (wd / "expose" / "state.json").unlink(missing_ok=True)
    (wd / "quality" / "quality_report.json").unlink(missing_ok=True)  # 圖層變了，舊的品質報告不再有效
    (wd / "validation_report.json").unlink(missing_ok=True)
    _coverage_map(wd, rgba, fills, report)
    save_json(hq / "report.json", report)
    from .image_processor import write_reports
    write_reports(wd)
    return resized


def _coverage_map(wd, rgba, fills, report):
    """hq/coverage.png：原圖淡化，綠＝必要補圖、橘＝推測性補圖（待複核）、洋紅＝歸屬精修改判的像素。"""
    base = rgba[..., :3].astype(np.float32) * 0.35 + 255 * 0.65
    for req, spec in fills.values():
        base[req] = base[req] * 0.4 + np.array([40, 200, 80]) * 0.6
        base[spec] = base[spec] * 0.4 + np.array([255, 150, 0]) * 0.6
    for mv in report["ownership_moves"]:
        x, y, w, h = mv["bbox"]
        cv2.rectangle(base, (x, y), (x + w - 1, y + h - 1), (230, 0, 230), 1)
    Image.fromarray(base.clip(0, 255).astype(np.uint8)).save(Path(wd) / "hq" / "coverage.png")


def main(argv=None):
    """python -m character_to_spine.hq <工作目錄> [部件=候選.png ...]：對已跑過 Standard（c2s run）的工作目錄做 High 重建，
    再接著重建骨架（外框變了時）、品質修正、驗證、預覽與報告（與 c2s run 的後段相同）。"""
    import json
    from .pipeline import _rerig_if_resized
    from .preview import write_previews
    from .quality import refine
    from .report import report as write_report
    from .validator import validate
    argv = sys.argv[1:] if argv is None else argv
    wd = Path(argv[0])
    imports = {}
    for a in argv[1:]:
        k, v = a.split("=", 1)
        imports.setdefault(k, []).append(v)
    r = reconstruct(wd, imports)
    if r["resized"]:
        _rerig_if_resized(wd, r["resized"])
    motions = ",".join(load_json(wd / "animations.json"))
    out = {"hq": {k: r[k] for k in ("cloud", "manual", "review", "resized")},
           "refine": refine(wd, motions, quality="high"), "validate": validate(wd)["status"]}
    write_previews(wd)
    write_report(wd)
    print(json.dumps(out, ensure_ascii=False, default=str)[:4000])
    return out


if __name__ == "__main__":
    main()
