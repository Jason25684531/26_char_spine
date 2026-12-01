"""不依賴 Spine 的骨架求值與預覽算圖：讀 Spine JSON，算出指定時間的畫面。

用途是檢查自己的輸出（圖層位置、順序、動畫方向），不是 Spine 的算圖結果。
3.8 JSON 以 3.8 runtime 的規則取樣（_sample38）；4.x 解法（_sample、_solve、_bezier）只供 animations.json、
匯出器的細分誤差與 v1.4.1 基準比對使用。
"""
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from . import load_json
from .animation_builder import duration

DEFAULTS = {"rotate": {"value": 0}, "translate": {"x": 0, "y": 0}, "scale": {"x": 1, "y": 1}}


def _sample(keys, kind, t):
    base = DEFAULTS[kind]
    vals = [{c: k.get(c, d) for c, d in base.items()} for k in keys]
    times = [k.get("time", 0) for k in keys]
    if t <= times[0]:
        return vals[0]
    for i in range(len(keys) - 1):
        if t < times[i + 1]:
            u = (t - times[i]) / (times[i + 1] - times[i])
            curve = keys[i].get("curve")
            if curve == "stepped":
                return vals[i]
            if not curve:
                return {c: vals[i][c] + (vals[i + 1][c] - vals[i][c]) * u for c in base}
            # Spine 4.x：每個 channel 四個數字 [t1, v1, t2, v2]（絕對座標），先由時間解出曲線參數再求值
            out = {}
            for j, c in enumerate(base):
                seg = curve[4 * j:4 * j + 4]  # 先取出再解包：直接解包切片會讓 Cython 3.3 編譯時當掉
                c1t, c1v, c2t, c2v = seg
                out[c] = _bezier(_solve(times[i], c1t, c2t, times[i + 1], t), vals[i][c], c1v, c2v, vals[i + 1][c])
            return out
    return vals[-1]


def _bezier(s, p0, p1, p2, p3):
    return (1 - s) ** 3 * p0 + 3 * (1 - s) ** 2 * s * p1 + 3 * (1 - s) * s * s * p2 + s ** 3 * p3


def _solve(t0, t1, t2, t3, t):
    """時間曲線單調遞增：二分法解 bezier 參數。"""
    lo, hi = 0.0, 1.0
    for _ in range(30):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if _bezier(mid, t0, t1, t2, t3) < t else (lo, mid)
    return (lo + hi) / 2


def curve38(curve, percent):
    """spine-libgdx 3.8 CurveTimeline：setCurve 以 10 段前向差分存 9 個點，getCurvePercent 在
    (0,0)、9 個點、(1,1) 之間線性內插。percent 可為 numpy 陣列。"""
    cx1, cy1, cx2, cy2 = curve
    tmpx, tmpy = (-cx1 * 2 + cx2) * 0.03, (-cy1 * 2 + cy2) * 0.03
    dddfx, dddfy = ((cx1 - cx2) * 3 + 1) * 0.006, ((cy1 - cy2) * 3 + 1) * 0.006
    ddfx, ddfy = tmpx * 2 + dddfx, tmpy * 2 + dddfy
    dfx, dfy = cx1 * 0.3 + tmpx + dddfx * 0.16666667, cy1 * 0.3 + tmpy + dddfy * 0.16666667
    xs, ys, x, y = [0.0], [0.0], dfx, dfy
    for _ in range(9):
        xs.append(x)
        ys.append(y)
        dfx, dfy, ddfx, ddfy = dfx + ddfx, dfy + ddfy, ddfx + dddfx, ddfy + dddfy
        x, y = x + dfx, y + dfy
    return np.interp(np.clip(percent, 0, 1), xs + [1.0], ys + [1.0])


def wrap180(r):
    """3.8 RotateTimeline 把差值折回 ±180°（最短路徑）。"""
    return r - (16384 - int(16384.499999999996 - r / 360)) * 360


DEFAULTS38 = {"rotate": {"angle": 0}, "translate": {"x": 0, "y": 0}, "scale": {"x": 1, "y": 1}}


def _sample38(keys, kind, t):
    """3.8 runtime 的取樣：曲線是正規化的 curve/c2/c3/c4（x、y 共用）或 "stepped"，rotate 走最短路徑。"""
    base = DEFAULTS38[kind]
    vals = [{c: k.get(c, d) for c, d in base.items()} for k in keys]
    times = [k.get("time", 0) for k in keys]
    if t < times[0]:
        return vals[0]
    if t >= times[-1]:
        return vals[-1]
    i = next(i for i in range(len(keys) - 1) if t < times[i + 1])
    c = keys[i].get("curve")
    p = 0.0 if c == "stepped" else (t - times[i]) / (times[i + 1] - times[i])
    if c is not None and c != "stepped":
        p = float(curve38((c, keys[i].get("c2", 0), keys[i].get("c3", 1), keys[i].get("c4", 1)), p))
    if kind == "rotate":
        return {"angle": vals[i]["angle"] + wrap180(vals[i + 1]["angle"] - vals[i]["angle"]) * p}
    return {ch: vals[i][ch] + (vals[i + 1][ch] - vals[i][ch]) * p for ch in base}


def _matrix(x, y, rotation, sx=1.0, sy=1.0):
    r = math.radians(rotation)
    c, s = math.cos(r), math.sin(r)
    return np.array([[c * sx, -s * sy, x], [s * sx, c * sy, y], [0, 0, 1]])


def world_matrices(skel, animation=None, t=0.0):
    timelines = skel["animations"][animation]["bones"] if animation else {}
    # 3.8 JSON 用 3.8 規則；其他版本（v1.4.1 的 4.x 基準）用原本的三次 bezier 解法
    sample, angle = (_sample38, "angle") if str(skel.get("skeleton", {}).get("spine", "")).startswith("3.8") else (_sample, "value")
    world = {}
    for b in skel["bones"]:
        tl = timelines.get(b["name"], {})
        rot = sample(tl["rotate"], "rotate", t)[angle] if "rotate" in tl else 0
        tr = sample(tl["translate"], "translate", t) if "translate" in tl else {"x": 0, "y": 0}
        sc = sample(tl["scale"], "scale", t) if "scale" in tl else {"x": 1, "y": 1}
        local = _matrix(b.get("x", 0) + tr["x"], b.get("y", 0) + tr["y"], b.get("rotation", 0) + rot,
                        b.get("scaleX", 1) * sc["x"], b.get("scaleY", 1) * sc["y"])
        world[b["name"]] = world[b["parent"]] @ local if "parent" in b else local
    return world


def slot_frames(skel, origin, animation=None, t=0.0, scale=1.0):
    """依繪製順序（由後到前）產生 (slot 名稱, 附件名稱, 附件本地座標 → 畫布像素的 3x3 矩陣)。"""
    world = world_matrices(skel, animation, t)
    to_canvas = np.array([[scale, 0, origin[0]], [0, -scale, origin[1]], [0, 0, 1]])  # Spine y 向上 → 影像 y 向下
    skin = skel["skins"][0]["attachments"]
    for slot in skel["slots"]:
        name = slot["attachment"]
        att = skin[slot["name"]][name]
        yield slot["name"], name, to_canvas @ world[slot["bone"]] @ _matrix(
            att.get("x", 0), att.get("y", 0), att.get("rotation", 0), att.get("scaleX", 1), att.get("scaleY", 1))


def image_to_canvas(frame, iw, ih):
    """圖片像素（左上原點、y 向下）→ 畫布像素的 2x3 矩陣。frame 來自 slot_frames。"""
    return (frame @ np.array([[1, 0, -iw / 2], [0, -1, ih / 2], [0, 0, 1]]))[:2]


def warp_slots(skel, images_dir, canvas, origin, animation=None, t=0.0, scale=1.0, cache=None, masks_dir=None):
    """依繪製順序（由後到前）逐一產生 (slot 名稱, 變形後的預乘 RGBA float32, 變形後的補圖遮罩 0~1 或 None)。
    canvas=(w, h)，origin=骨架原點在畫布上的像素位置（已含 scale）。cache 可跨影格重用已讀取的圖片。"""
    w, h = canvas
    cache = {} if cache is None else cache
    for slot, name, frame in slot_frames(skel, origin, animation, t, scale):
        if name not in cache:
            img = np.array(Image.open(Path(images_dir) / f"{name}.png").convert("RGBA")).astype(np.float32)
            img[..., :3] *= img[..., 3:4] / 255  # 先乘 alpha 再變形，邊緣才不會出現黑邊
            mp = Path(masks_dir) / f"{name}.png" if masks_dir else None
            mask = np.array(Image.open(mp).convert("L")).astype(np.float32) / 255 if mp and mp.exists() else None
            cache[name] = (img, mask)
        img, mask = cache[name]
        m = image_to_canvas(frame, img.shape[1], img.shape[0])
        yield (slot, cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LINEAR),
               cv2.warpAffine(mask, m, (w, h), flags=cv2.INTER_LINEAR) if mask is not None else None)


def render(skel, images_dir, canvas, origin, animation=None, t=0.0, scale=1.0, cache=None):
    """回傳 (疊在白底上的 HxWx3 float, alpha 0~1)。"""
    w, h = canvas
    out, alpha = np.full((h, w, 3), 255.0), np.zeros((h, w))
    for _, warped, _ in warp_slots(skel, images_dir, canvas, origin, animation, t, scale, cache):
        a = warped[..., 3] / 255
        out = warped[..., :3] + out * (1 - a[..., None])
        alpha = a + alpha * (1 - a)
    return out, alpha


def framing(meta, max_side=None):
    """預覽與品質檢查共用的畫面：以角色外框為中心、四周留 30% 高度的邊，縮到最長邊 max_side。
    回傳 (canvas, origin, scale)。"""
    max_side = max_side or PREVIEW_MAX_SIDE
    bx, by, bw, bh = meta["bbox"]
    pad = int(bh * 0.3)
    scale = min(1.0, max_side / (max(bw, bh) + pad * 2))
    canvas = (round((bw + pad * 2) * scale), round((bh + pad * 2) * scale))
    return canvas, ((meta["origin"][0] - bx + pad) * scale, (meta["origin"][1] - by + pad) * scale), scale


def _rigid_skeleton(wd):
    """已匯出的骨架；有 mesh 的部件換回同位置的 region 再算預覽。
    shortcut: 預覽把 mesh 當剛性部件畫，看不到網格變形；要看變形請用官方 Viewer。之後改成逐三角形變形（mesh.canvas_points）。"""
    skel = load_json(wd / "spine" / "character.json")
    if any(a.get("type") == "mesh" for slot in skel["skins"][0]["attachments"].values() for a in slot.values()):
        from . import mesh
        skel = mesh.region_skeleton(skel, load_json(wd / "rig.json"))
    return skel


def render_setup_pose(workdir):
    wd = Path(workdir)
    meta = load_json(wd / "metadata.json")
    skel = _rigid_skeleton(wd)
    return render(skel, wd / "spine" / "images", meta["canvas"], meta["origin"])


LABEL = "Python Simulation Preview - not a Spine render"
PREVIEW_MAX_SIDE = 480  # ponytail: 預覽只用來看動作，縮小可把大圖角色的記憶體用量壓在數十 MB


def write_previews(workdir, fps=20):
    """每個動畫輸出一個 GIF 到 <workdir>/preview/<動畫>_python_simulation_preview.gif。
    畫面以角色外框為中心、四周留邊，跳躍與舉手才不會被裁掉。"""
    wd = Path(workdir)
    meta = load_json(wd / "metadata.json")
    skel = _rigid_skeleton(wd)
    canvas, origin, scale = framing(meta)
    out = wd / "preview"
    out.mkdir(exist_ok=True)
    paths, cache = [], {}
    for name, anim in skel["animations"].items():
        frames = []
        for i in range(max(2, round(duration(anim) * fps))):
            frame = Image.fromarray(render(skel, wd / "spine" / "images", canvas, origin, name, i / fps, scale, cache)[0].clip(0, 255).astype(np.uint8))
            ImageDraw.Draw(frame).text((4, 3), f"{LABEL} | {name} t={i / fps:.2f}s", fill=(70, 70, 70))
            frames.append(frame)
        path = out / f"{name}_python_simulation_preview.gif"
        frames[0].save(path, save_all=True, append_images=frames[1:], duration=round(1000 / fps), loop=0)
        paths.append(str(path))
    return paths
