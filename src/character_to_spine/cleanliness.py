"""圖層雜訊的量測與清理：零碎小島、小破洞、半透明邊緣、邊緣染色。

清理在切圖時做（部件範圍還能調整的時候）：小島歸給最近的其他部件，沒有像素被丟掉；染色的邊緣像素換回部件自己的顏色。
量測在圖層寫出後做，validate 依 LIMITS 判定。
"""
import cv2
import numpy as np

from . import material
from .analyzer import ALPHA_MIN

# 面積低於這個比例（且不是最大那一塊）才算零碎小島或小破洞：被頭分成兩邊的頭髮、原圖的鏤空都不算
SMALL_FRAC = 0.005
SMALL_MIN = 12
BAND = 2  # 邊緣帶寬度（px）：反鋸齒把相鄰部件的顏色混進來的範圍
BLEED_T = 0.25  # 邊緣像素的顏色往鄰居方向偏了這個比例以上，算染色
BLEED_MIN_CONTRAST = 0.08  # 自己和鄰居的顏色差不到這麼多（0~1），染了也看不出來，不算
# 門檻（依 docs/acceptance/v1.4.0/noise_survey.md 的量測決定，見 DECISIONS D-93；tests/test_guardrails.py 凍結）。
# 小島與破洞留 2 個的餘地：被擋得很碎的部件，看得見的部分本來就會分成幾小塊。
# 半透明邊緣 3.5 px：2D 手繪圖沒被動過的原始圖層，柔邊就有 2～3.3 px
LIMITS = {"islands": 2, "pinholes": 2, "fringe_px": 3.5, "bleed": 0.10}
LABELS = {"islands": "零碎小島", "pinholes": "小破洞", "fringe_px": "半透明邊緣寬度", "bleed": "邊緣染色"}


def _small_parts(mask, connectivity):
    """mask 裡除了最大那塊以外、面積很小的區塊。回傳 (那些像素, 區塊數)。"""
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity)
    if n <= 2:
        return np.zeros(mask.shape, bool), 0
    areas = stats[1:, 4]
    limit = max(SMALL_MIN, SMALL_FRAC * mask.sum())
    small = [i + 1 for i, a in enumerate(areas) if i != int(areas.argmax()) and a < limit]
    return np.isin(lab, small), len(small)


def pinholes(mask):
    """被部件包住（不連到圖層外）的小透明洞。回傳 (那些像素, 洞數)。"""
    n, lab, stats, _ = cv2.connectedComponentsWithStats((~np.pad(mask, 1)).astype(np.uint8), 4)
    limit = max(SMALL_MIN, SMALL_FRAC * mask.sum())
    small = [i for i in range(1, n) if i != lab[0, 0] and stats[i, 4] < limit]
    return np.isin(lab, small)[1:-1, 1:-1], len(small)


def measure(rgba, bleed=0.0, source_fg=None):
    """圖層（RGBA）的四項雜訊量測。bleed 需要相鄰部件才量得到，由呼叫端提供。
    source_fg：原圖在圖層範圍內哪些像素是前景；有給時，原圖本來就透明的地方（捲髮之間的縫、鏤空）不算破洞。"""
    alpha = rgba[..., 3]
    mask = alpha > 0
    contours = cv2.findContours(mask.astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)[0]
    length = max(1.0, sum(cv2.arcLength(c, True) for c in contours))
    holes, count = pinholes(mask)
    if source_fg is not None and count:
        n, lab = cv2.connectedComponents(holes.astype(np.uint8), connectivity=4)
        count = sum(1 for i in range(1, n) if source_fg[lab == i].mean() > 0.5)
    return {"islands": _small_parts(mask, 8)[1], "pinholes": count,
            "fringe_px": round(float(((alpha > 0) & (alpha < 250)).sum() / length), 2), "bleed": round(float(bleed), 4)}


def problems(name, m):
    return [f"{name} 的{LABELS[k]} {m[k]} 超過門檻 {limit}" for k, limit in LIMITS.items() if m.get(k, 0) > limit]


DUST_PX = 3  # 這麼小、又沒連到主體的像素群是反鋸齒邊緣的碎屑：直接不要


def empty(alpha):
    """看得見的像素（alpha 高於 ALPHA_MIN）不超過 DUST_PX 個：沒有內容可交付的空圖層。"""
    return int((alpha > ALPHA_MIN).sum()) <= DUST_PX


def drop_dust(rgba):
    """圖層裡沒有連到主體、不超過 DUST_PX 個像素的碎屑變透明。沒有碎屑時回傳原陣列。"""
    mask = rgba[..., 3] > 0
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), 8)
    if n <= 2:
        return rgba
    areas = stats[1:, 4]
    dust = [i + 1 for i, a in enumerate(areas) if i != int(areas.argmax()) and a <= DUST_PX]
    if not dust:
        return rgba
    out = rgba.copy()
    out[np.isin(lab, dust)] = 0
    return out


def fill_pinholes(rgba, fillable):
    """圖層裡被包住的小洞用周圍的顏色補起來。fillable：哪些像素可以補（被前方部件蓋住或沒有歸屬的前景）。
    給已採用的補圖候選用：它們是用整理前的部件範圍做的，範圍後來補進的小洞在圖層裡還是空的。"""
    holes = pinholes(rgba[..., 3] > 0)[0] & fillable
    if not holes.any():
        return rgba
    out = rgba.copy()
    unknown = (rgba[..., 3] == 0).astype(np.uint8) * 255
    out[..., :3][holes] = cv2.inpaint(np.ascontiguousarray(rgba[..., :3]), unknown, 3, cv2.INPAINT_TELEA)[holes]
    out[..., 3][holes] = 255
    return out


def absorb_islands(masks, names, fg=None, rgb=None):
    """每個部件「看得見的範圍」裡的零碎小島，緊貼著別的部件時歸給它（就地修改 masks）。
    names 由後到前；fg：原圖的前景（部件範圍可以畫到背景上，是否相連要看實際的像素）。回傳 {部件: 移出的像素數}。
    用看得見的範圍而不是整個部件範圍：部件範圍互相重疊，整個範圍離小島最近的常是壓在底下的那個部件，
    歸給它等於在前面的部件上打洞。沒有貼著任何部件的小島（飄在旁邊的亮點）留在原部件。
    rgb：原圖顏色。有給時，超過小島上限的離體區塊也整塊歸給它貼著的部件，但只在材質像對方、不像自己時
    （臉外圍的一圈頭髮）；像自己的（被頭隔開的後髮）、不貼任何部件的都留在原部件。"""
    shape = next(iter(masks.values())).shape
    fg = np.ones(shape, bool) if fg is None else fg
    visible, covered = {}, np.zeros(shape, bool)
    for n in reversed(names):
        visible[n] = masks[n] & fg & ~covered
        covered |= masks[n]
    moved = {}
    for n in names:
        others = [o for o in names if o != n and visible[o].any()]
        for piece, o in _pieces_like_a_neighbour(visible, n, others, rgb) if rgb is not None else []:
            masks[n] &= ~piece
            visible[n] &= ~piece
            masks[o] |= piece
            visible[o] |= piece
            moved[n] = moved.get(n, 0) + int(piece.sum())
        island, count = _small_parts(visible[n], 8)
        if not count or not others:
            continue
        dist = np.stack([cv2.distanceTransform((~visible[o]).astype(np.uint8), cv2.DIST_L2, 3)[island] for o in others])
        nearest = dist.argmin(0)
        # 只搬整塊都貼著鄰居的小島：逐塊看它離最近的部件有沒有超過 1.5px
        k, lab = cv2.connectedComponents(island.astype(np.uint8), connectivity=8)
        touching = np.zeros(shape, bool)
        best = np.full(shape, np.inf, np.float32)
        best[island] = dist.min(0)
        for i in range(1, k):
            piece = lab == i
            if best[piece].min() <= 1.5:
                touching |= piece
        if not touching.any():
            continue
        nearest = nearest[touching[island]]
        island = touching
        masks[n] &= ~island
        visible[n] &= ~island
        ys, xs = np.nonzero(island)
        for i, o in enumerate(others):
            masks[o][ys[nearest == i], xs[nearest == i]] = True
            visible[o][ys[nearest == i], xs[nearest == i]] = True
        moved[n] = moved.get(n, 0) + int(island.sum())
    return moved


def _pieces_like_a_neighbour(visible, n, others, rgb):
    """visible[n] 裡不是最大塊、面積不低於小島上限、貼著（8 鄰接）別的部件，而且過半像素不是自己主體的材質、
    又過半是那個部件的材質（material.foreign）的區塊：[(區塊, 部件)]。貼著好幾個部件時取接觸最多的。"""
    k, lab, stats, _ = cv2.connectedComponentsWithStats(visible[n].astype(np.uint8), 8)
    if k <= 2 or not others:
        return []
    main = int(stats[1:, 4].argmax()) + 1
    limit = max(SMALL_MIN, SMALL_FRAC * visible[n].sum())
    big = [i for i in range(1, k) if i != main and stats[i, 4] >= limit]
    own = material.palette(rgb, lab == main) if big else None
    out = []
    for i in big:
        piece = lab == i
        ring = cv2.dilate(piece.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) & ~piece
        contact = {o: int((ring & visible[o]).sum()) for o in others}
        o = max(contact, key=contact.get)
        half = piece.sum() / 2
        if contact[o] and material.foreign(rgb, piece, own).sum() > half \
                and material.foreign(rgb, piece, material.palette(rgb, visible[o])).sum() < half:
            out.append((piece, o))
    return out


def close_holes(masks, names, fg=None):
    """部件範圍裡的小洞，如果蓋在上面的是更前面的部件，就補進這個部件的範圍（成為被遮區，之後會補圖）。
    洞裡是沒有歸給任何部件的前景（證據不足的零星像素）時也補進來。洞裡看得到的是更後面的部件時不動（那是鏤空）。
    names 由後到前；fg：原圖的前景。回傳 {部件: 補進的像素數}。"""
    front = np.full(next(iter(masks.values())).shape, -1, np.int32)  # 每個像素最前面的部件
    for i, n in enumerate(names):
        front[masks[n]] = i
    orphan = (front < 0) & fg if fg is not None else np.zeros(front.shape, bool)
    closed = {}
    for i, n in enumerate(names):
        add = pinholes(masks[n])[0] & ((front > i) | orphan)
        if add.any():
            masks[n] |= add
            closed[n] = int(add.sum())
    return closed


def _nearest_color(rgb, known):
    """每個像素取最近的 known 像素的顏色。"""
    _, labels = cv2.distanceTransformWithLabels((~known).astype(np.uint8), cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL)
    lut = np.zeros((int(labels.max()) + 1, 3), np.float32)
    lut[labels[known]] = rgb[known]
    return lut[labels]


def _bleeding(rgb, part, neighbour):
    """(染色的像素, 邊緣帶, 部件自己的顏色往外延伸的結果)。邊緣帶＝部件裡緊貼其他部件的 BAND px。"""
    k = np.ones((3, 3), np.uint8)
    erode = lambda m: cv2.erode(m.astype(np.uint8), k, iterations=BAND).astype(bool)
    band = part & cv2.dilate(neighbour.astype(np.uint8), k, iterations=BAND).astype(bool)
    inside, outside = erode(part), erode(neighbour)
    none = np.zeros(part.shape, bool)
    if not band.any() or not inside.any() or not outside.any():
        return none, band, None
    own, other = _nearest_color(rgb, inside), _nearest_color(rgb, outside)
    span = other - own
    contrast = np.abs(span).mean(-1) / 255
    t = ((rgb.astype(np.float32) - own) * span).sum(-1) / np.maximum((span * span).sum(-1), 1e-6)
    return band & (t > BLEED_T) & (contrast > BLEED_MIN_CONTRAST), band, own


def bleed_ratio(rgb, part, neighbour):
    bad, band, _ = _bleeding(rgb, part, neighbour)
    return float(bad.sum() / band.sum()) if band.any() else 0.0


def debleed(rgb, part, neighbour):
    """邊緣帶裡染了鄰居顏色的像素換成部件自己的顏色。只動邊緣帶，內部像素不變。"""
    bad, _, own = _bleeding(rgb, part, neighbour)
    if not bad.any():
        return rgb
    out = rgb.copy()
    out[bad] = own[bad].round().astype(np.uint8)
    return out
