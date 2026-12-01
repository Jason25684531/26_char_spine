"""部件的 mesh attachment（design D5）：網格產生、全角色面數分配、骨架權重、Spine 3.8 mesh 格式。

資料形狀：
- parts.json 的 `mesh`：{enabled, target, mode, per_part: {部件: {enabled, density}}}
- rig.json 的 attachments[部件]["mesh"]：{vertices: [[x, y]…], uvs: [[u, v]…], triangles: [i…],
  weights: [[[骨骼, 權重]…]…], hull: n, margin: px}，座標在部件圖片空間（像素，y 向下）。沒有這個欄位就是 region。

網格：alpha 外擴 margin 後的輪廓（含洞、多個連通塊）簡化成多邊形 → 內部三角格點 → Delaunay（cv2.Subdiv2D）→
缺少的輪廓邊在中點細分後重做，直到每條輪廓邊都是三角形的邊（conforming Delaunay）→ 以奇偶規則保留多邊形內的三角形。
每條輪廓邊都在網格裡，三角形不是整個在多邊形內就是整個在外，所以三角形與它的邊都不會穿過透明區。
"""
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from . import NeedsInput, load_json, save_json

MIN_TARGET, MAX_TARGET = 100, 10000  # 全角色三角面數（proposal 2026-12-01 17:50 修訂）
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
    nb = len(pts)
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
    del nb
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
            "triangles": tri.ravel().tolist(), "hull": int(hull), "margin": int(margin),
            "spacing": round(spacing, 2) if spacing else None}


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
    不往子骨骼混：手臂抬到頭頂時，身體肩膀處的頂點會被拉過去翻面（synth_b 的 happy 實測 42 個三角形翻面）。"""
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


# ---------- 設定、套用、狀態 ----------

def _settings(wd):
    return load_json(Path(wd) / "parts.json").get("mesh") or {}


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
    if not settings.get("enabled"):
        return []
    wd = Path(wd)
    meta = load_json(wd / "metadata.json")
    entries = {e["name"]: e for e in meta["parts"] if "file" in e and e["name"] in rig["attachments"]}
    per_part = settings.get("per_part") or {}
    target, mode = settings["target"], settings.get("mode", "adaptive")
    world = _world(rig)
    origin = rig["origin"]
    roles = rig.get("roles", {})
    parents = {b["name"]: b.get("parent") for b in rig["bones"]}
    warnings, plan = [], {}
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
    for name, (alpha, weight) in plan.items():
        e = entries[name]
        share = int(budget * weight / total_w)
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

    def areas(n, world):
        vs, pts, i = meshes[n]["vertices"], [], 0
        while i < len(vs):
            k, p = int(vs[i]), np.zeros(2)
            for j in range(k):
                b, x, y, w = vs[i + 1 + 4 * j: i + 5 + 4 * j]
                p += w * (world[names[int(b)]] @ [x, y, 1])[:2]
            pts.append(p)
            i += 1 + 4 * k
        v = np.array(pts)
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
    tmp = Path(wd) / "rig.json"
    old = tmp.read_bytes()
    save_json(tmp, rig)  # build_skeleton 讀 rig.json
    try:
        bad = {n: k for n, k in flips(build_skeleton(wd)).items() if k}
    finally:
        tmp.write_bytes(old)
    for n, k in bad.items():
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
    return {"status": "ok", "enabled": enabled, "target": settings.get("target") if enabled else None,
            "triangles": tris, "vertices": verts, "parts": parts, "warnings": list(rig.get("mesh_warnings", []))}


def configure(workdir, enabled, target=2000, mode="adaptive", per_part=None):
    """寫入 parts.json 的 mesh 設定、更新 rig.json 的 mesh 欄位並重新匯出 spine/。回傳 status() 的形狀。"""
    from . import spine_exporter
    wd = Path(workdir)
    _validate(enabled, target, mode, per_part)
    for needed in ("parts.json", "rig.json", "metadata.json"):
        if not (wd / needed).exists():
            raise NeedsInput(f"{wd} 缺少 {needed}，請先完成拆圖與綁骨架（c2s run）")
    rig = load_json(wd / "rig.json")
    unknown = sorted(set(per_part or {}) - set(rig["attachments"]))
    if unknown:
        raise NeedsInput("per_part 有不存在的部件：" + ", ".join(unknown))
    settings = {"enabled": bool(enabled), "target": target, "mode": mode,
                "per_part": {n: {"enabled": bool(c.get("enabled", True)), "density": float(c.get("density", 1.0))}
                             for n, c in (per_part or {}).items()}}
    attach(wd, rig, settings)
    _unflip(wd, rig)
    doc = load_json(wd / "parts.json")
    doc["mesh"] = settings
    save_json(wd / "parts.json", doc)
    save_json(wd / "rig.json", rig)
    if (wd / "animations.json").exists():
        spine_exporter.export(wd)
    return _summary(wd, rig, settings)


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
