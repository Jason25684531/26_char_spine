"""部件材質：哪些像素不像這個部件（foreign），以及用部件自己的紋理把那些地方重新長出來（resynthesize）。

用在兩個地方：像素歸屬的改判要通過材質檢查（圖層把遮擋物的蕾絲邊抄進鞋子圖層時，那些白點雖然和原圖相符也不是鞋子）；
補圖候選在被遮區畫了別種材質（後髮圖層在臉的位置畫一塊膚色）時，保留圖層給的輪廓，材質改用部件看得見的紋理。
"""
import cv2
import numpy as np

BINS = 24          # 每個色版的格數（一格約 11 階）
RARE = 0.0005      # 部件樣本中佔比低於這個值的顏色不算它的材質
PATCH = 9          # 紋理合成的區塊邊長（px）
FOREIGN_MIN = 0.02  # 被遮區裡異材質的比例超過這個值，才值得重新合成


def palette(rgb, mask):
    """部件的顏色分佈：BINS³ 的 bool 表，樣本顏色與相鄰一格都算（光影造成的小偏移）。樣本太少回傳 None。"""
    px = rgb[mask]
    if len(px) < 50:
        return None
    q = (px.astype(np.int32) * BINS) // 256
    hist = np.zeros((BINS,) * 3, np.int32)
    np.add.at(hist, (q[:, 0], q[:, 1], q[:, 2]), 1)
    ok = hist >= max(2, RARE * len(px))
    pad = np.pad(ok, 1)
    out = np.zeros_like(ok)
    for dx in range(3):
        for dy in range(3):
            for dz in range(3):
                out |= pad[dx:dx + BINS, dy:dy + BINS, dz:dz + BINS]
    return out


def foreign(rgb, where, pal):
    """where 裡顏色不在 pal 的像素。pal 是 None（沒有足夠樣本）時沒有依據，一律不算。"""
    out = np.zeros(where.shape, bool)
    if pal is None or not where.any():
        return out
    q = (rgb[where].astype(np.int32) * BINS) // 256
    out[where] = ~pal[q[:, 0], q[:, 1], q[:, 2]]
    return out


def resynthesize(rgb, fill, source):
    """把 fill 的像素用 source 區域的紋理填滿（由外往內，一次貼一塊最相符的區塊）。回傳新的 RGB；沒有可用的來源區塊時回傳 None。
    shortcut: 逐塊貪婪搜尋、沒有接縫最佳化，大面積中心會出現重複紋理；只用在動畫中幾乎不會露出的被遮區，結果仍要目視判定。"""
    ys, xs = np.nonzero(fill | source)
    if not fill.any() or not source.any():
        return None
    r = PATCH // 2
    y0, y1, x0, x1 = max(0, ys.min() - r), ys.max() + r + 1, max(0, xs.min() - r), xs.max() + r + 1
    img = rgb[y0:y1, x0:x1].astype(np.float32)
    todo = fill[y0:y1, x0:x1].copy()
    src = source[y0:y1, x0:x1] & ~todo
    img, todo, src = [np.pad(a, ((r, r), (r, r)) + ((0, 0),) * (a.ndim - 2)) for a in (img, todo, src)]
    k = np.ones((PATCH, PATCH), np.float32)
    whole = cv2.erode(src.astype(np.uint8), k.astype(np.uint8), borderValue=0).astype(bool)  # 區塊中心：整塊都在來源內
    if not whole.any():
        return None
    valid = whole[r:-r, r:-r]  # matchTemplate 結果的座標＝區塊左上角＝中心 - r
    usable = src.copy()  # 可拿來比對的像素：來源與已經填好的
    while todo.any():
        count = cv2.filter2D(usable.astype(np.float32), -1, k, borderType=cv2.BORDER_CONSTANT)
        count[~todo] = -1
        cy, cx = np.unravel_index(int(count.argmax()), count.shape)
        if count[cy, cx] <= 0:  # 剩下的洞四周沒有任何可比對的像素（孤立在透明區）
            break
        sl = (slice(cy - r, cy + r + 1), slice(cx - r, cx + r + 1))
        mask = usable[sl].astype(np.float32)
        res = cv2.matchTemplate(img, img[sl], cv2.TM_SQDIFF, mask=np.repeat(mask[..., None], 3, 2))
        res[~valid] = np.inf
        res[~np.isfinite(res)] = np.inf
        by, bx = np.unravel_index(int(res.argmin()), res.shape)
        hole = todo[sl]
        img[sl][hole] = img[by:by + PATCH, bx:bx + PATCH][hole]
        usable[sl] |= hole
        todo[sl] = False
    out = rgb.copy()
    done = fill[y0:y1, x0:x1] & ~todo[r:-r, r:-r]
    out[y0:y1, x0:x1][done] = img[r:-r, r:-r][done].round().astype(np.uint8)
    return out
