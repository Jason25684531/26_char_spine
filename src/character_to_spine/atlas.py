"""把 spine/images/ 的分層 PNG 打包成 Spine 3.8 Atlas（libgdx 文字格式）與貼圖頁。

不旋轉、不裁邊（orig = size、offset 0）；每個 region 四周 2 px 邊緣外擴，相鄰 region 間隔 4 px。
貼圖頁輸出預乘 alpha：Skeleton Viewer 3.8.99 的 Premultiplied alpha 預設開啟（docs/DECISIONS.md v1.5.0）。
images/ 的原檔不動，Editor 仍讀非預乘的原圖。
"""
import hashlib
import io
from pathlib import Path

import numpy as np
from PIL import Image

PAD = 2
MAX_PAGE = 2048


def _premultiply(rgba):
    a = rgba[..., 3:4].astype(np.uint32)
    out = rgba.copy()
    out[..., :3] = ((rgba[..., :3].astype(np.uint32) * a + 127) // 255).astype(np.uint8)
    return out


def _shelves(sizes):
    """依高度排序的 shelf 打包：回傳 [(頁, x, y)]，座標是含外擴的格子左上角。"""
    order = sorted(range(len(sizes)), key=lambda i: (-sizes[i][1], -sizes[i][0]))
    place, page, x, y, shelf_h = [None] * len(sizes), 0, 0, 0, 0
    for i in order:
        w, h = sizes[i][0] + 2 * PAD, sizes[i][1] + 2 * PAD
        if w > MAX_PAGE or h > MAX_PAGE:
            raise ValueError(f"圖片 {sizes[i]} 超過貼圖頁上限 {MAX_PAGE}")
        if x + w > MAX_PAGE:
            x, y, shelf_h = 0, y + shelf_h, 0
        if y + h > MAX_PAGE:
            page, x, y, shelf_h = page + 1, 0, 0, 0
        place[i] = (page, x, y)
        x, shelf_h = x + w, max(shelf_h, h)
    return place


def _pow2(n):
    return 1 << max(0, int(n - 1).bit_length())


def write_if_changed(path, data):
    """內容相同就不寫（修改時間不變：Viewer 依修改時間重新載入）。回傳是否寫入。"""
    path = Path(path)
    if path.is_file() and path.read_bytes() == data:
        return False
    path.write_bytes(data)
    return True


_PACKED = {}  # 輸入圖片內容雜湊 → (Atlas 文字, [貼圖頁 PNG bytes])：同一次套用的匯出與 Viewer 暫存打包同一組圖片


def _build(names, raws):
    imgs = [np.asarray(Image.open(io.BytesIO(r)).convert("RGBA")) for r in raws]
    place = _shelves([(a.shape[1], a.shape[0]) for a in imgs])
    pages = []
    for p in range(max(pl[0] for pl in place) + 1 if place else 1):
        idx = [i for i, pl in enumerate(place) if pl[0] == p]
        w = _pow2(max((place[i][1] + imgs[i].shape[1] + 2 * PAD for i in idx), default=1))
        h = _pow2(max((place[i][2] + imgs[i].shape[0] + 2 * PAD for i in idx), default=1))
        pages.append({"canvas": np.zeros((h, w, 4), np.uint8), "idx": idx})
    for i, (p, x, y) in enumerate(place):
        cell = np.pad(_premultiply(imgs[i]), ((PAD, PAD), (PAD, PAD), (0, 0)), mode="edge")
        pages[p]["canvas"][y:y + cell.shape[0], x:x + cell.shape[1]] = cell
    lines, blobs = [], []
    for p, page in enumerate(pages):
        buf = io.BytesIO()
        Image.fromarray(page["canvas"], "RGBA").save(buf, format="PNG")
        blobs.append(buf.getvalue())
        h, w = page["canvas"].shape[:2]
        lines += ["", _page_name(p), f"size: {w},{h}", "format: RGBA8888", "filter: Linear,Linear", "repeat: none"]
        for i in page["idx"]:
            _, x, y = place[i]
            rh, rw = imgs[i].shape[:2]
            lines += [names[i], "  rotate: false", f"  xy: {x + PAD}, {y + PAD}", f"  size: {rw}, {rh}",
                      f"  orig: {rw}, {rh}", "  offset: 0, 0", "  index: -1"]
    return "\n".join(lines) + "\n", blobs


def _page_name(p):
    return "character.png" if p == 0 else f"character{p + 1}.png"


def pack(spine_dir, names):
    """讀 spine_dir/images/<name>.png，寫 spine_dir/character.atlas 與 character.png（character2.png…）。內容沒變的檔案不重寫。"""
    spine_dir = Path(spine_dir)
    raws = [(spine_dir / "images" / f"{n}.png").read_bytes() for n in names]
    h = hashlib.sha256(f"{PAD},{MAX_PAGE}".encode())
    for n, r in zip(names, raws):
        h.update(n.encode() + b"\0" + hashlib.sha256(r).digest())
    key = h.hexdigest()
    if key not in _PACKED:
        _PACKED[key] = _build(names, raws)
        while len(_PACKED) > 4:
            del _PACKED[next(iter(_PACKED))]
    text, blobs = _PACKED[key]
    paths, written = [], False
    for p, blob in enumerate(blobs):
        written |= write_if_changed(spine_dir / _page_name(p), blob)
        paths.append(str(spine_dir / _page_name(p)))
    atlas = spine_dir / "character.atlas"
    if not (atlas.is_file() and atlas.read_text(encoding="utf-8") == text):
        atlas.write_text(text, encoding="utf-8")
        written = True
    return {"atlas": str(atlas), "pages": paths, "written": written}


def read(atlas_path):
    """解析 pack 寫出的 Atlas：回傳 {region: {"page": 檔名, "xy": (x, y), "size": (w, h)}}。供驗證與測試使用。"""
    regions, page, cur = {}, None, None
    for raw in Path(atlas_path).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            page = None
        elif page is None:
            page = line
        elif ":" in line and raw.startswith(" ") and cur:
            k, v = (s.strip() for s in line.split(":", 1))
            if k in ("xy", "size"):
                cur[k] = tuple(int(s) for s in v.split(","))
        elif ":" not in line:
            cur = regions[line] = {"page": page}
    return regions
