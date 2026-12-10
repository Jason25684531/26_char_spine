"""部件的 mesh attachment（design D5）：網格產生、全角色面數分配、骨架權重、Spine 3.8 mesh 格式。

資料形狀：
- parts.json 的 `mesh`：{enabled, target, mode, per_part: {部件: {enabled, density}}}
- rig.json 的 attachments[部件]["mesh"]：{vertices: [[x, y]…], uvs: [[u, v]…], triangles: [i…],
  weights: [[[骨骼, 權重]…]…], hull: n, margin: px}，座標在部件圖片空間（像素，y 向下）。沒有這個欄位就是 region。

網格：alpha 外擴 margin 後的輪廓（含洞、多個連通塊）簡化成多邊形 → 內部三角格點 → Delaunay（cv2.Subdiv2D）→
缺少的輪廓邊在中點細分後重做，直到每條輪廓邊都是三角形的邊（conforming Delaunay）→ 以奇偶規則保留多邊形內的三角形。
每條輪廓邊都在網格裡，三角形不是整個在多邊形內就是整個在外，所以三角形與它的邊都不會穿過透明區。
"""
import json
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from . import NeedsInput, load_json, save_json

MIN_TARGET, MAX_TARGET = 100, 3000  # 全角色三角面數（2026-12-03 面試前收斂：10000 → 3000）
DEFAULT_TARGET = 2000
MODES = ("adaptive", "uniform")
MAX_BONES_PER_VERTEX = 4
# 官方 3.8 runtime 以 short 讀 triangles（docs/acceptance/v1.5.2/mesh/runtime_limits.json）：單一 attachment 的頂點索引上限
MAX_VERTICES_PER_ATTACHMENT = 32767
RIGID_ROLES = ("prop", "ground", "effect")  # 預設維持 region，除非 per_part 明確啟用
# (外擴 px, 輪廓簡化容許 px)：簡化最多往內切 eps，外擴比 eps 多 1 px 以上，不透明像素仍在多邊形內
LADDER = ((2, 1.0), (3, 1.8), (4, 2.8), (6, 4.5), (9, 7.0), (13, 10.5), (18, 15.0))
MIN_SPACING = 6.0  # 內部頂點最小間距 px：再密就是無意義的細分（規格：不以無意義細分湊面數）
JOINT_REACH = 0.25  # 相鄰骨骼的權重影響半徑：部件長邊的比例
JOINT_MAX = 0.5  # 關節處相鄰骨骼的權重上限


# ---------- 單一部件的網格 ----------

def _polygons(alpha, margin, eps):
    """外擴後 mask 的所有輪廓（外框與洞）簡化成多邊形，座標為連續像素座標並夾在圖片範圍內。最大外框排第一。"""
    h, w = alpha.shape
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * margin + 1,) * 2)
    m = cv2.dilate((alpha > 0).astype(np.uint8), k)
    cs, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    polys = []
    for i, c in enumerate(cs):
        p = cv2.approxPolyDP(c, eps, True)[:, 0].astype(np.float64)
        # 像素 i 的範圍是 [i, i+1]：中心 i+0.5；貼著圖片邊的輪廓推到邊上，邊上的像素才整個被蓋到
        p = np.where(p == 0, 0.0, np.where(p == [w - 1, h - 1], [w, h], p + 0.5))
        keep = np.r_[True, np.any(np.diff(p, axis=0) != 0, axis=1)]
        p = p[keep]
        if len(p) >= 2 and (p[0] == p[-1]).all():
            p = p[:-1]
        if len(p) >= 3 and abs(cv2.contourArea(p.astype(np.float32))) > 1:
            polys.append((hier[0][i][3] < 0, p))
    polys.sort(key=lambda hp: (not hp[0], -abs(cv2.contourArea(hp[1].astype(np.float32)))))
    return [p for _, p in polys]


def _region(polys, shape):
    """多邊形的奇偶規則填色（洞、洞中的島都正確）。"""
    out = np.zeros(shape, np.uint8)
    for p in polys:
        tmp = np.zeros(shape, np.uint8)
        cv2.fillPoly(tmp, [np.round(p * 4).astype(np.int32)], 1, shift=2)
        out ^= tmp
    return out


def _lattice(region, spacing, joints):
    """三角格點（均勻）；adaptive 另在關節周圍加一圈點。只留離多邊形邊至少半個間距的點。"""
    h, w = region.shape
    dist = cv2.distanceTransform(region, cv2.DIST_L2, 5)
    rows = np.arange(spacing / 2, h, spacing * math.sqrt(3) / 2)
    pts = [(x + (spacing / 2 if r % 2 else 0), y) for r, y in enumerate(rows) for x in np.arange(spacing / 2, w, spacing)]
    for jx, jy in joints:
        for a in np.linspace(0, 2 * math.pi, 9)[:-1]:
            pts.append((jx + 0.6 * spacing * math.cos(a), jy + 0.6 * spacing * math.sin(a)))
    pts = np.array(pts, np.float64).reshape(-1, 2)
    ok = (pts[:, 0] >= 0) & (pts[:, 0] < w) & (pts[:, 1] >= 0) & (pts[:, 1] < h)
    pts = pts[ok]
    d = dist[pts[:, 1].astype(int), pts[:, 0].astype(int)]
    pts = pts[d >= max(1.5, spacing / 2)]
    # 關節圈與格點太近的點去掉（避免細長三角形）
    if joints and len(pts):
        keep, taken = [], []
        for p in pts:
            if all((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 >= (spacing * 0.45) ** 2 for q in taken[-64:]):
                keep.append(p)
                taken.append(p)
        pts = np.array(keep).reshape(-1, 2)
    return pts


def _delaunay(pts, w, h):
    sub = cv2.Subdiv2D((-4, -4, w + 8, h + 8))
    pts32 = pts.astype(np.float32)
    index = {(float(x), float(y)): i for i, (x, y) in enumerate(pts32)}
    sub.insert([(float(x), float(y)) for x, y in pts32])
    tris = []
    for t in sub.getTriangleList():
        ids = [index.get((float(np.float32(t[k])), float(np.float32(t[k + 1])))) for k in (0, 2, 4)]
        if None not in ids:
            tris.append(ids)
    return np.array(tris, np.int64).reshape(-1, 3)


def _inside(polys, pt):
    return sum(cv2.pointPolygonTest(p.astype(np.float32), pt, False) > 0 for p in polys) % 2 == 1


def _triangulate(polys, interior, w, h):
    """conforming Delaunay：輪廓邊缺了就在中點細分重做。回傳 (頂點, 三角形, hull 數) 或 None。"""
    loops, pts, index = [], [], {}

    def add(p):
        key = (float(np.float32(p[0])), float(np.float32(p[1])))
        if key not in index:
            index[key] = len(pts)
            pts.append(key)
        return index[key]

    for p in polys:
        loop = [add(q) for q in p]
        loops.append([v for i, v in enumerate(loop) if v != loop[i - 1]])
    for q in interior:
        add(q)
    for _ in range(30):
        arr = np.array(pts, np.float64)
        tri = _delaunay(arr, w, h)
        edges = {(min(a, b), max(a, b)) for t in tri.tolist() for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0]))}
        missing = {(min(a, b), max(a, b)) for loop in loops for a, b in zip(loop, loop[1:] + loop[:1])} - edges
        if not missing:
            break
        new_loops = []
        for loop in loops:
            out = []
            for a, b in zip(loop, loop[1:] + loop[:1]):
                out.append(a)
                if (min(a, b), max(a, b)) in missing:
                    out.append(add(((pts[a][0] + pts[b][0]) / 2, (pts[a][1] + pts[b][1]) / 2)))
            new_loops.append(out)
        loops = new_loops
    else:
        return None
    arr = np.array(pts, np.float64)
    a, b, c = arr[tri[:, 0]], arr[tri[:, 1]], arr[tri[:, 2]]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    cen = (a + b + c) / 3
    keep = [i for i in range(len(tri)) if abs(area[i]) > 1e-6 and _inside(polys, (float(cen[i, 0]), float(cen[i, 1])))]
    tri = tri[keep]
    tri = np.unique(np.sort(tri, axis=1), axis=0) if len(tri) else tri  # 去重複（理論上不會有）
    # 重新編號：hull（最大外框）在前且依序，其餘輪廓、內部點在後；沒用到的點丟掉
    used = set(tri.ravel().tolist())
    order = [v for loop in loops for v in loop if v in used]
    order = list(dict.fromkeys(order)) + [v for v in range(len(pts)) if v in used and v not in set(order)]
    hull = len([v for v in loops[0] if v in used])
    remap = np.full(len(pts), -1)
    remap[order] = np.arange(len(order))
    tri = remap[tri]
    v = arr[order]
    # 統一為逆時針（圖片座標 y 向下時的正面積），Spine 的面積正負號檢查才有固定基準
    a, b, c = v[tri[:, 0]], v[tri[:, 1]], v[tri[:, 2]]
    flip = ((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])) < 0
    tri[flip] = tri[flip][:, [0, 2, 1]]
    return v, tri, hull


def build_part(alpha, budget, mode="adaptive", joints=()):
    """一個部件在 budget 個三角形以內的網格；做不到回傳 None（維持 region）。joints：部件圖片座標的關節點。"""
    h, w = alpha.shape
    if not (alpha > 0).any():
        return None
    share = 0.5 if mode == "adaptive" else 0.25  # 輪廓頂點可用的面數比例：自適應多給輪廓
    levels = []
    for margin, eps in LADDER:
        polys = _polygons(alpha, margin, eps)
        nb = sum(len(p) for p in polys)
        levels.append((margin, eps, polys, nb))
    pick = [lv for lv in levels if lv[3] <= share * budget] or [lv for lv in levels if lv[3] <= budget]
    if not pick:
        return None
    margin, eps, polys, nb = pick[0]
    region = _region(polys, alpha.shape)
    area = float(region.sum())
    holes = len(polys) - 1
    want = max(0, (budget - nb - 2 * holes) // 2)
    js = list(joints) if mode == "adaptive" else []
    spacing = max(MIN_SPACING, math.sqrt(area / max(want, 1) * 2 / math.sqrt(3))) if want else None
    best = None
    for _ in range(12):
        interior = _lattice(region, spacing, js) if spacing else np.zeros((0, 2))
        got = _triangulate(polys, interior, w, h)
        if got is not None and len(got[1]) <= budget:
            best = got
            break
        if spacing is None:
            break
        spacing *= 1.15 if got is None else max(1.05, math.sqrt(len(got[1]) / budget) * 1.02)
    if best is None:
        got = _triangulate(polys, np.zeros((0, 2)), w, h)
        if got is None or len(got[1]) > budget:
            return None
        best = got
    v, tri, hull = best
    if len(v) > MAX_VERTICES_PER_ATTACHMENT or not len(tri):
        return None
    return {"vertices": np.round(v, 3).tolist(), "uvs": np.round(v / [w, h], 6).tolist(),
            "triangles": tri.ravel().tolist(), "hull": int(hull), "margin": int(margin)}


def max_triangles(alpha):
    """不做無意義細分時這個部件最多幾個面：內部頂點間距不小於 MIN_SPACING。"""
    polys = _polygons(alpha, *LADDER[0])
    area = float(_region(polys, alpha.shape).sum())
    return int(2 * area / (MIN_SPACING ** 2 * math.sqrt(3) / 2) + sum(len(p) for p in polys))


# ---------- 權重 ----------

def _world(rig):
    """骨骼名稱 → 3x3 世界矩陣，以 rig 的本地值逐層算（與 runtime 的初始姿勢相同，不用四捨五入過的 world 欄位）。"""
    out = {}
    for b in rig["bones"]:
        r = math.radians(b.get("rotation", 0))
        local = np.array([[math.cos(r), -math.sin(r), b.get("x", 0)], [math.sin(r), math.cos(r), b.get("y", 0)], [0, 0, 1]])
        out[b["name"]] = out[b["parent"]] @ local if b.get("parent") else local
    return out


def _weights(name, e, verts_world, rig, world):
    """每個頂點的 [(骨骼, 權重)]：自己的骨骼為主，自己關節附近混入父骨骼（每個頂點最多 4 根，和為 1）。
    不往子骨骼混：手臂抬到頭頂時，身體肩膀處的頂點會被拉過去翻面（合成測試角色的 happy 實測 42 個三角形翻面）。"""
    parents = {b["name"]: b.get("parent") for b in rig["bones"]}
    reach = JOINT_REACH * max(e["w"], e["h"])
    x0, y0 = world[name][0, 2], world[name][1, 2]
    joints = [(parents[name], (x0, y0))] if parents.get(name) not in (None, "root") else []
    out = []
    for vx, vy in verts_world:
        ws = {}
        for bone, (jx, jy) in joints:
            d = math.hypot(vx - jx, vy - jy)
            if d < reach:
                ws[bone] = ws.get(bone, 0) + JOINT_MAX * (1 - d / reach) ** 2
        total = sum(ws.values())
        if total > JOINT_MAX:
            ws = {k: v * JOINT_MAX / total for k, v in ws.items()}
        ws = dict(sorted(ws.items(), key=lambda kv: -kv[1])[:MAX_BONES_PER_VERTEX - 1])
        ws = {k: v for k, v in ws.items() if v >= 1e-3}
        own = 1 - sum(ws.values())
        pairs = [(name, own)] + list(ws.items())
        s = sum(w for _, w in pairs)
        out.append([[b, round(w / s, 6)] for b, w in pairs])
    return out


def _to_world(e, origin, v):
    ox, oy = origin
    v = np.asarray(v, np.float64)
    return np.c_[e["x"] + v[:, 0] - ox, oy - (e["y"] + v[:, 1])]


def to_spine(att, rig):
    """rig.json 的 mesh 欄位 → Spine 3.8 JSON 的 mesh attachment（座標轉成各骨骼的本地座標）。"""
    m = att["mesh"]
    world = _world(rig)
    names = [b["name"] for b in rig["bones"]]
    meta_w = m["world"]  # 初始姿勢的世界座標（產生時算好，與 region 位置相同）
    single = all(len(ws) == 1 for ws in m["weights"])
    verts = []
    for (wx, wy), ws in zip(meta_w, m["weights"]):
        if single:
            inv = np.linalg.inv(world[ws[0][0]])
            lx, ly, _ = inv @ [wx, wy, 1]
            verts += [round(lx, 4), round(ly, 4)]
            continue
        verts.append(len(ws))
        for bone, wt in ws:
            lx, ly, _ = np.linalg.inv(world[bone]) @ [wx, wy, 1]
            verts += [names.index(bone), round(lx, 4), round(ly, 4), wt]
    return {"type": "mesh", "uvs": [c for uv in m["uvs"] for c in uv], "triangles": m["triangles"],
            "vertices": verts, "hull": m["hull"], "width": att["width"], "height": att["height"]}


def region_skeleton(skel, rig):
    """mesh attachment 換回同位置的 region attachment（初始姿勢兩者相同，check 驗證）：只懂 region 的算圖與比較用。"""
    out = json.loads(json.dumps(skel))
    for slot in out["slots"]:
        att = rig["attachments"][slot["attachment"]]
        out["skins"][0]["attachments"][slot["name"]][slot["attachment"]] = {
            k: v for k, v in att.items() if k != "mesh" and (v or k in ("width", "height"))}
    return out


def check(wd, skel):
    """網格驗收（規格「網格是合法且貼合輪廓的」「骨架權重」）：回傳問題清單，空＝通過。"""
    wd = Path(wd)
    meta = load_json(wd / "metadata.json")
    rig = load_json(wd / "rig.json")
    entries = {e["name"]: e for e in meta["parts"]}
    ox, oy = meta["origin"]
    names = [b["name"] for b in skel["bones"]]
    from .preview import world_matrices
    setup = world_matrices(skel)
    problems = []
    for slot in skel["slots"]:
        att = skel["skins"][0]["attachments"][slot["name"]][slot["attachment"]]
        if att.get("type") != "mesh":
            continue
        n, e = slot["attachment"], entries[slot["attachment"]]
        uv = np.reshape(att["uvs"], (-1, 2))
        tri = np.reshape(att["triangles"], (-1, 3))
        v = uv * [e["w"], e["h"]]
        if tri.min() < 0 or tri.max() >= len(uv) or not 3 <= att["hull"] <= len(uv):
            problems.append(f"{n}：三角形索引或 hull 超出頂點範圍")
            continue
        a, b, c = v[tri[:, 0]], v[tri[:, 1]], v[tri[:, 2]]
        area = np.abs((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]))
        bad = {"退化三角形": int((area < 1e-6).sum()), "重複三角形": len(tri) - len({tuple(sorted(t)) for t in tri.tolist()}),
               "UV 超出 0～1": int(((uv < 0) | (uv > 1)).any(axis=1).sum())}
        parsed = weighted(att)
        if parsed is not None:
            cnt, vid, bone, _, w = parsed
            sums = np.bincount(vid, w, cnt)
            bad["權重和不為 1 的頂點"] = int((np.abs(sums - 1) >= 1e-3).sum())
            bad[f"骨骼數超過 {MAX_BONES_PER_VERTEX} 的頂點"] = int((np.bincount(vid, minlength=cnt) > MAX_BONES_PER_VERTEX).sum())
        world = deform(att, slot["bone"], setup, names, parsed)
        expect = np.c_[e["x"] + v[:, 0] - ox, oy - (e["y"] + v[:, 1])]
        bad["初始姿勢偏離 region 位置 0.05 px 以上的頂點"] = int((np.abs(world - expect).max(axis=1) > 0.05).sum())
        margin = (rig["attachments"].get(n, {}).get("mesh") or {}).get("margin", LADDER[-1][0])
        alpha = np.array(Image.open(wd / "spine" / "images" / f"{n}.png").convert("RGBA"))[..., 3]
        allowed = cv2.dilate((alpha > 0).astype(np.uint8), np.ones((2 * margin + 3,) * 2, np.uint8)) == 0
        stray = 0
        for t in tri:
            m = np.zeros(alpha.shape, np.uint8)
            cv2.fillConvexPoly(m, np.round(v[t] * 16).astype(np.int32), 1, shift=4)
            stray += int((m.astype(bool) & allowed).any())
        bad["落在透明區的三角形"] = stray
        problems += [f"{n}：{k} {x} 個" for k, x in bad.items() if x]
    problems += [f"{n}：動畫中有 {k} 個三角形翻面" for n, k in flips(skel).items() if k]
    return problems


# ---------- 變形後的覆蓋（露出範圍用，tasks 5.6） ----------

def weighted(att):
    """3.8 加權頂點 → (頂點數, 每列的頂點索引, 骨骼索引, 本地 xy, 權重)；不加權時為 None。只解析一次，每一格共用。"""
    vs, uvs = att["vertices"], att["uvs"]
    if len(vs) == len(uvs):
        return None
    vid, rows, i, n = [], [], 0, 0
    while i < len(vs):
        k = int(vs[i])
        rows += [vs[i + 1 + 4 * j: i + 5 + 4 * j] for j in range(k)]
        vid += [n] * k
        i += 1 + 4 * k
        n += 1
    r = np.array(rows, np.float64)
    return n, np.array(vid), r[:, 0].astype(int), r[:, 1:3], r[:, 3]


def deform(att, slot_bone, world, names, parsed=None):
    """mesh 頂點在某一姿勢（preview.world_matrices 的結果）的世界座標。parsed：weighted(att) 的結果（省略時現算）。"""
    parsed = weighted(att) if parsed is None else parsed
    if parsed is None:
        return (world[slot_bone] @ np.c_[np.reshape(att["vertices"], (-1, 2)), np.ones(len(att["vertices"]) // 2)].T)[:2].T
    n, vid, bone, xy, w = parsed
    mats = np.stack([world[x] for x in names])[bone]
    p = np.einsum("rij,rj->ri", mats[:, :2, :2], xy) + mats[:, :2, 2]
    out = np.zeros((n, 2))
    np.add.at(out, vid, w[:, None] * p)
    return out


def canvas_points(att, slot_bone, world, names, origin, scale, parsed=None):
    """mesh 頂點在某一姿勢的畫布座標。"""
    p = deform(att, slot_bone, world, names, parsed)
    return np.c_[origin[0] + scale * p[:, 0], origin[1] - scale * p[:, 1]]


def affines(src, dst, tris):
    """每個三角形從 src 到 dst 的 2x3 仿射矩陣。src 退化（變形後壓扁）的三角形不蓋任何像素，矩陣給 0。"""
    s = np.concatenate([src[tris].transpose(0, 2, 1), np.ones((len(tris), 1, 3))], axis=1)
    ok = np.abs(np.linalg.det(s)) > 1e-9
    out = np.zeros((len(tris), 2, 3))
    out[ok] = dst[tris][ok].transpose(0, 2, 1) @ np.linalg.inv(s[ok])
    return out


def _index(pts, tris, shape):
    """每個像素屬於哪個三角形（-1：不在網格內）。像素座標＝像素索引，與 preview.image_to_canvas 的慣例相同。"""
    idx = np.full(shape, -1, np.int32)
    q = np.round(pts * 16).astype(np.int32)
    for k, t in enumerate(tris):
        cv2.fillConvexPoly(idx, q[t], int(k), lineType=cv2.LINE_8, shift=4)
    return idx


def _remap(img, shape, pix, mats, ox=0, oy=0):
    """pix＝(列, 欄, 三角形)：只算網格內的像素，其餘取樣到圖外（0）。"""
    mx = np.full(shape, -10, np.float32)
    my = np.full(shape, -10, np.float32)
    ys, xs, k = pix
    m = mats[k]
    X, Y = xs + ox, ys + oy
    mx[ys, xs] = m[:, 0, 0] * X + m[:, 0, 1] * Y + m[:, 0, 2]
    my[ys, xs] = m[:, 1, 0] * X + m[:, 1, 1] * Y + m[:, 1, 2]
    return cv2.remap(img, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)


def _pixels(idx, roi=None):
    inside = idx >= 0 if roi is None else (idx >= 0) & roi
    ys, xs = np.nonzero(inside)
    return ys, xs, idx[ys, xs]


def layer_index(att, iw, ih, roi=None):
    """圖層像素屬於哪個三角形（靜態，只算一次）。roi：只需要這些像素的取樣結果（例如被擋住的範圍）。
    回傳 (src, tris, (列, 欄, 三角形), 外框)；列、欄是相對外框左上角的座標。"""
    src = np.reshape(att["uvs"], (-1, 2)) * [iw, ih]
    tris = np.reshape(att["triangles"], (-1, 3))
    ys, xs, k = _pixels(_index(src, tris, (ih, iw)), roi)
    if not len(ys):
        return src, tris, (ys, xs, k), (0, 0, 0, 0)
    y0, x0 = int(ys.min()), int(xs.min())
    return src, tris, (ys - y0, xs - x0, k), (x0, y0, int(xs.max()) + 1, int(ys.max()) + 1)


def to_layer(canvas_img, src, dst, tris, pix, box, shape):
    """畫布影像依網格變形取樣回圖層座標（剛性時的 warpAffine(WARP_INVERSE_MAP)），只算 box 內。pix、box 來自 layer_index。"""
    out = np.zeros(shape, canvas_img.dtype)
    x0, y0, x1, y1 = box
    if x1 > x0:
        out[y0:y1, x0:x1] = _remap(canvas_img, (y1 - y0, x1 - x0), pix, affines(src, dst, tris), x0, y0)
    return out


def to_canvas(layer_img, src, dst, tris, box):
    """圖層影像依網格變形畫到畫布的 box=(x0, y0, x1, y1) 範圍（剛性時的 warpAffine）。"""
    x0, y0, x1, y1 = box
    shape = (y1 - y0, x1 - x0)
    return _remap(layer_img, shape, _pixels(_index(dst - [x0, y0], tris, shape)), affines(dst, src, tris), x0, y0)


# ---------- 設定、套用、狀態 ----------

def _settings(wd):
    return load_json(Path(wd) / "parts.json").get("mesh") or {}


def _target(settings):
    """舊專案可能存了超過上限的目標值（上限曾是 10000）：照上限做，不讓開啟、驗證、refine 出錯。"""
    return min(settings.get("target", DEFAULT_TARGET), MAX_TARGET)


def _clamp_note(settings):
    t = settings.get("target", DEFAULT_TARGET)
    return [f"專案存的目標 {t} 面超過上限 {MAX_TARGET}，照 {MAX_TARGET} 面產生（重新設定面數即可，例如 c2s mesh --target {MAX_TARGET}）"] \
        if t > MAX_TARGET else []


def _validate(enabled, target, mode, per_part):
    if not isinstance(target, int) or isinstance(target, bool) or not MIN_TARGET <= target <= MAX_TARGET:
        raise NeedsInput(f"Mesh 目標面數必須是 {MIN_TARGET}～{MAX_TARGET} 的整數，收到 {target!r}")
    if mode not in MODES:
        raise NeedsInput(f"Mesh 配置必須是 {' 或 '.join(MODES)}，收到 {mode!r}")
    for name, cfg in (per_part or {}).items():
        d = cfg.get("density", 1.0)
        if not isinstance(d, (int, float)) or not 0 < d <= 10:
            raise NeedsInput(f"部件 {name} 的 Mesh 密度必須在 0～10 之間（不含 0），收到 {d!r}")


def attach(wd, rig, settings):
    """依 settings 在 rig（dict，就地修改）的 attachments 加上 mesh 欄位；回傳 warnings。停用時只移除欄位。"""
    for att in rig["attachments"].values():
        att.pop("mesh", None)
    rig.pop("mesh_warnings", None)
    rig.pop("mesh_repair", None)
    if not settings.get("enabled"):
        return []
    wd = Path(wd)
    meta = load_json(wd / "metadata.json")
    entries = {e["name"]: e for e in meta["parts"] if "file" in e and e["name"] in rig["attachments"]}
    per_part = settings.get("per_part") or {}
    target, mode = _target(settings), settings.get("mode", "adaptive")
    world = _world(rig)
    origin = rig["origin"]
    roles = rig.get("roles", {})
    parents = {b["name"]: b.get("parent") for b in rig["bones"]}
    warnings, plan = _clamp_note(settings), {}
    for name, e in entries.items():
        cfg = per_part.get(name, {})
        on = cfg.get("enabled", roles.get(name) not in RIGID_ROLES)
        if not on:
            continue
        alpha = np.array(Image.open(wd / e["file"]).convert("RGBA"))[..., 3]
        deform = 1.0 if (parents.get(name) not in (None, "root") or name in parents.values()) else 0.5
        perim = sum(cv2.arcLength(c, True) for c in cv2.findContours((alpha > 0).astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)[0])
        area = float((alpha > 0).sum())
        weight = deform * area * (1 + perim / max(1.0, math.sqrt(area)) / 8) * cfg.get("density", 1.0)
        plan[name] = (alpha, weight)
    regions = len(entries) - len(plan)
    budget = target - 2 * regions  # region 也是兩個三角形
    total_w = sum(w for _, w in plan.values()) or 1
    spare = budget - 2 * len(plan)  # 每個部件先留 2 面：網格做不出來退回 region 時總數仍不超過目標
    if spare < 0:
        warnings.append(f"目標 {target} 面少於全部 {len(entries)} 個部件都用 region 的 {2 * len(entries)} 面，實際面數會超過目標")
    for name, (alpha, weight) in plan.items():
        e = entries[name]
        share = 2 + max(0, int(spare * weight / total_w))
        cap = max_triangles(alpha)
        if share > cap:
            warnings.append(f"{name}：分到 {share} 面，但頂點間距不小於 {MIN_SPACING:g} px 時最多約 {cap} 面，再多是無意義的細分")
        # 關節點（部件圖片座標）：自適應在這裡加密
        joints = []
        for bone in [parents.get(name)] + [c for c, p in parents.items() if p == name]:
            if bone in world and bone != "root":
                wx, wy = (world[name] if bone == parents.get(name) else world[bone])[:2, 2]
                jx, jy = wx + origin[0] - e["x"], origin[1] - wy - e["y"]
                if 0 <= jx < e["w"] and 0 <= jy < e["h"]:
                    joints.append((jx, jy))
        m = build_part(alpha, max(share, 0), mode, joints)
        if m is None:
            warnings.append(f"{name}：分到 {share} 面不足以產生貼合輪廓的合法網格，維持 region（提高目標面數或這個部件的密度）")
            continue
        vw = _to_world(e, origin, m["vertices"])
        m["weights"] = _weights(name, e, vw.tolist(), rig, world)
        m["world"] = np.round(vw, 4).tolist()
        rig["attachments"][name]["mesh"] = m
    if warnings:
        rig["mesh_warnings"] = warnings
    return warnings


def flips(skel, fps=30):
    """{slot: 動畫中三角形面積正負號相對初始姿勢反轉的最大個數}，以 3.8 JSON 的骨骼取樣（preview.world_matrices）。"""
    from .preview import world_matrices
    from .exposure import _times
    names = [b["name"] for b in skel["bones"]]
    out = {}
    meshes = {s["name"]: skel["skins"][0]["attachments"][s["name"]][s["attachment"]] for s in skel["slots"]}
    meshes = {n: a for n, a in meshes.items() if a.get("type") == "mesh" and len(a["vertices"]) > len(a["uvs"])}
    if not meshes:
        return out
    tri = {n: np.array(a["triangles"]).reshape(-1, 3) for n, a in meshes.items()}

    parsed = {n: weighted(a) for n, a in meshes.items()}

    def areas(n, world):
        v = deform(meshes[n], None, world, names, parsed[n])
        a, b, c = v[tri[n][:, 0]], v[tri[n][:, 1]], v[tri[n][:, 2]]
        return (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])

    setup = world_matrices(skel)
    base = {n: np.sign(areas(n, setup)) for n in meshes}
    for anim, data in skel["animations"].items():
        for t in _times(data):
            world = world_matrices(skel, anim, t)
            for n in meshes:
                out[n] = max(out.get(n, 0), int((np.sign(areas(n, world)) * base[n] < 0).sum()))
    return out


def _unflip(wd, rig):
    """動畫中會翻面的加權網格改為只綁自己的骨骼（剛性），並列入 warnings。"""
    if not any("mesh" in a for a in rig["attachments"].values()) or not (Path(wd) / "animations.json").exists():
        return
    from .spine_exporter import build_skeleton
    for n, k in flips(build_skeleton(wd, rig=rig)).items():
        if not k:
            continue
        m = rig["attachments"][n]["mesh"]
        m["weights"] = [[[n, 1.0]] for _ in m["weights"]]
        rig.setdefault("mesh_warnings", []).append(f"{n}：加權後動畫中有 {k} 個三角形翻面，改為只綁自己的骨骼（不變形）")


def _summary(wd, rig, settings):
    parts, tris, verts = {}, 0, 0
    for name, att in rig["attachments"].items():
        m = att.get("mesh")
        p = ({"triangles": len(m["triangles"]) // 3, "vertices": len(m["vertices"]), "type": "mesh"} if m
             else {"triangles": 2, "vertices": 4, "type": "region"})
        parts[name] = p
        tris += p["triangles"]
        verts += p["vertices"]
    enabled = bool(settings.get("enabled"))
    return {"status": "ok", "enabled": enabled, "target": _target(settings),
            "mode": settings.get("mode", MODES[0]), "per_part": dict(settings.get("per_part") or {}),
            "triangles": tris, "vertices": verts, "parts": parts,
            "warnings": list(dict.fromkeys([*_clamp_note(settings), *rig.get("mesh_warnings", [])])),
            "repair_needed": dict(rig.get("mesh_repair", {}))}


def rebuild(workdir, settings):
    """圖層定案之後（expose 之後、輸出之前）依設定重建 rig.json 的網格：建在最後的圖層上，再處理動畫中會翻面的三角形。
    spine_exporter.export 每次輸出前呼叫，所以完整重跑、增量更新、換圖層與 configure 用的是同一段。回傳 rig。"""
    from . import incremental
    from .exposure import CODE_ID
    wd = Path(workdir)
    old = load_json(wd / "rig.json")
    # 網格的全部輸入（寧可多放：漏一項就會沿用舊網格）。鍵存在 rig.json，跟著交易還原，build_rig 重寫時自然失效
    key = incremental._json([settings, incremental._rigid(wd), CODE_ID, incremental._files(wd, (
        "layers", "masks", "animations.json", "tuning.json", "metadata.json", "parts.json", "source_rgba.png", "seethrough_candidates"))])
    if old.get("mesh_key") == key:
        return old
    rig = json.loads(json.dumps(old))
    rig["mesh_key"] = key
    attach(wd, rig, settings)
    _unflip(wd, rig)
    if rig != old:
        save_json(wd / "rig.json", rig)
    if settings.get("enabled") and (wd / "animations.json").exists():
        # 變形後才露出、圖層沒有內容的範圍：列出來，不自己改圖層（tasks 5.6）
        from .exposure import mesh_gaps
        gaps = mesh_gaps(wd)
        if gaps:
            rig["mesh_repair"] = gaps
            rig.setdefault("mesh_warnings", []).extend(
                f"{n}：網格變形後露出 {g['px']} 像素沒有內容（原圖範圍 x={g['bbox'][0]} y={g['bbox'][1]} "
                f"寬 {g['bbox'][2]} 高 {g['bbox'][3]}），需要補圖或降低這個部件的變形" for n, g in gaps.items())
            save_json(wd / "rig.json", rig)  # 上面已存過沒有提醒的版本：這裡一定要存（內容相同時 save_json 自己不寫）
    return rig


def configure(workdir, enabled, target=DEFAULT_TARGET, mode="adaptive", per_part=None):
    """寫入 parts.json 的 mesh 設定、更新 rig.json 的 mesh 欄位並重新匯出 spine/。回傳 status() 的形狀。
    任何一步失敗：交易範圍內的檔案回到呼叫前（workdir_snapshot.restore_on_error），再拋出原本的錯誤。"""
    from . import spine_exporter
    from .workdir_snapshot import restore_on_error
    wd = Path(workdir)
    _validate(enabled, target, mode, per_part)
    for needed in ("parts.json", "rig.json", "metadata.json"):
        if not (wd / needed).exists():
            raise NeedsInput(f"{wd} 缺少 {needed}，請先完成拆圖與綁骨架（c2s run）")
    unknown = sorted(set(per_part or {}) - set(load_json(wd / "rig.json")["attachments"]))
    if unknown:
        raise NeedsInput("per_part 有不存在的部件：" + ", ".join(unknown))
    # enabled 沒寫就不存：照 attach 的預設（道具類維持 region），只調密度不會把部件固定成開或關
    settings = {"enabled": bool(enabled), "target": target, "mode": mode,
                "per_part": {n: {**({"enabled": bool(c["enabled"])} if "enabled" in c else {}), "density": float(c.get("density", 1.0))}
                             for n, c in (per_part or {}).items()}}
    with restore_on_error(wd):
        save_json(wd / "parts.json", {**load_json(wd / "parts.json"), "mesh": settings})
        if (wd / "animations.json").exists():
            spine_exporter.export(wd)  # 輸出前依設定重建網格（rebuild）
        else:
            rebuild(wd, settings)
    return _summary(wd, load_json(wd / "rig.json"), settings)


def status(workdir):
    wd = Path(workdir)
    return _summary(wd, load_json(wd / "rig.json"), _settings(wd))


def preview(workdir):
    """{部件: {"vertices": [[x, y]…], "triangles": [i…]}}：原圖（整張角色圖片）的像素座標，供介面畫網格線。停用時為 {}。"""
    wd = Path(workdir)
    rig = load_json(wd / "rig.json")
    entries = {e["name"]: e for e in load_json(wd / "metadata.json")["parts"]}
    out = {}
    for name, att in rig["attachments"].items():
        m = att.get("mesh")
        if m:
            e = entries[name]
            out[name] = {"vertices": [[round(x + e["x"], 3), round(y + e["y"], 3)] for x, y in m["vertices"]],
                         "triangles": list(m["triangles"])}
    return out
