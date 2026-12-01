"""由圖層 metadata 建立骨架。座標一律從 metadata 推算，沒有任何寫死的角色座標。"""
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from . import C2SError, NeedsInput, load_json, save_json

PRESETS = {
    "humanoid-chibi": {
        # 骨頭: 父骨頭（順序即建立順序）。hip 是虛擬骨頭，位置取 body 的 pivot。
        "bones": {"hip": "root", "body": "hip", "head": "body", "arm_l": "body", "arm_r": "body",
                  "leg_l": "hip", "leg_r": "hip"},
        "required": ["head", "body", "arm_l", "arm_r", "leg_l", "leg_r"],
        # 預設關節位置：圖層外框內的比例 (fx, fy)，y 向下。_l/_r 指畫面左／右。parts.json 的 pivot 可覆寫。
        "anchors": {"body": (0.5, 0.95), "head": (0.5, 0.9), "arm_l": (0.8, 0.12), "arm_r": (0.2, 0.12),
                    "leg_l": (0.5, 0.08), "leg_r": (0.5, 0.08)},
    },
    # 半身與截切式構圖（腰或大腿以下不在畫面內）：不建腿、不跳躍。畫面上看得到的腿（截切式）是一般部件，跟著身體
    "humanoid-bust": {
        "bones": {"hip": "root", "body": "hip", "head": "body", "arm_l": "body", "arm_r": "body"},
        "required": ["head", "body", "arm_l", "arm_r"],
        "anchors": {"body": (0.5, 0.95), "head": (0.5, 0.9), "arm_l": (0.8, 0.12), "arm_r": (0.2, 0.12)},
    },
}
DEFAULT_PRESET = "humanoid-chibi"
BUST = "humanoid-bust"
# 動畫依 role 決定套用哪一組動作；必要部件的 role 由名稱推得，其餘部件預設 accessory
# ground 是地面影子：掛在 root、不跟著跳，也不算角色身體（品質檢查的破洞、縫隙、穿插都排除）
# effect 是 prepare 自動產生的 fx 圖層（散落的特效）：掛在 hip，跟著跳但不轉動，同樣不算角色身體
ROLES = ("head", "body", "arm", "leg", "hair", "skirt", "prop", "accessory", "ground", "effect")
NON_BODY = ("ground", "effect")
FX = "fx"
RESERVED_BONES = ("root", "hip", FX)
NEVER_ABSENT = ("head", "body")  # 骨架的根，畫面上一定看得到；看不到就不是本 preset 能處理的角色


def required_parts(preset, absent=()):
    """必要部件，扣掉 parts.json 宣告「畫面上完全看不到」的部件（absent 的部件不建骨頭、不出動畫）。"""
    return [n for n in PRESETS[preset]["required"] if n not in absent]


def default_role(name):
    base = name.rsplit("_", 1)[0] if name.endswith(("_l", "_r")) else name
    if base == "shadow":
        return "ground"
    return base if base in ("head", "body", "arm", "leg") else "accessory"


def _rot(vec, deg):
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return vec[0] * c - vec[1] * s, vec[0] * s + vec[1] * c


def _sole(alpha, e, world, joint):
    """腿部圖層每一欄最下面不透明像素的兩個下角，取下凸包，換成骨頭本地座標（關節為原點）。
    腿繞關節怎麼轉，最低的點都在這幾個點裡：walk 用它讓支撐腳的最低點剛好在地面上。"""
    cols = np.nonzero(alpha.any(axis=0))[0]
    bottom = alpha.shape[0] - np.argmax(alpha[::-1, cols], axis=0)
    hull = []
    for p in sorted({world(e["x"] + c + d, e["y"] + b) for c, b in zip(cols.tolist(), bottom.tolist()) for d in (0, 1)}):
        while len(hull) > 1 and ((hull[-1][0] - hull[-2][0]) * (p[1] - hull[-2][1])
                                 - (hull[-1][1] - hull[-2][1]) * (p[0] - hull[-2][0])) <= 0:
            hull.pop()
        hull.append(p)
    x, y, rot = joint
    return [[round(v, 2) for v in _rot((px - x, py - y), -rot)] for px, py in hull]


MIN_CONTACT_PX = 30  # attach 的兩個部件在初始姿勢至少要重疊（或相距 3px 內）這麼多像素，否則是宣告錯誤


def _contacts(wd, meta, parts, world):
    """parts.json 的 attach → 接觸點。兩個圖層在畫布上各膨脹 3px 後取重疊區，記錄重心（世界座標）與面積。"""
    w, h = meta["canvas"]
    kernel = np.ones((7, 7), np.uint8)

    def alpha(e):
        m = np.zeros((h, w), np.uint8)
        a = np.array(Image.open(wd / e["file"]))[..., 3] > 127
        m[e["y"]:e["y"] + e["h"], e["x"]:e["x"] + e["w"]] = a
        return cv2.dilate(m, kernel).astype(bool)

    pairs = sorted({tuple(sorted((n, t))) for n, e in parts.items() for t in e.get("attach") or []})
    out = []
    for a, b in pairs:
        missing = [n for n in (a, b) if n not in parts]
        if missing:
            raise NeedsInput(f"attach 的部件 {', '.join(missing)} 沒有圖層，請先補上（見 repair_tasks.md）")
        overlap = alpha(parts[a]) & alpha(parts[b])
        if overlap.sum() < MIN_CONTACT_PX:
            raise NeedsInput(f"attach {a} ↔ {b}：初始姿勢只重疊 {int(overlap.sum())} 像素（至少 {MIN_CONTACT_PX}），"
                             "兩者沒有接觸，請修正 parts.json 的 attach 或範圍")
        ys, xs = np.nonzero(overlap)
        out.append({"a": a, "b": b, "point": [round(v, 2) for v in world(xs.mean(), ys.mean())], "area": int(overlap.sum())})
    return out


def build_rig(workdir, preset=None):
    wd = Path(workdir)
    if not (wd / "metadata.json").exists():
        raise NeedsInput(f"{wd} 尚未切圖，請先執行 c2s prepare")
    meta = load_json(wd / "metadata.json")
    (wd / "rig.json").unlink(missing_ok=True)  # 綁定失敗時不留下以舊圖層算出的骨架
    preset_name = preset or meta.get("preset", "humanoid-chibi")
    if preset_name not in PRESETS:
        raise C2SError(f"未知的 preset：{preset_name}")
    cfg = PRESETS[preset_name]
    parts = {e["name"]: e for e in meta["parts"] if "file" in e}
    missing = [n for n in required_parts(preset_name, meta.get("absent", [])) if n not in parts]
    if missing:
        raise NeedsInput("無法綁定骨架，缺少必要部件的圖層：" + ", ".join(missing) + f"。請依 {wd / 'repair_tasks.md'} 補齊後重新執行 c2s prepare")

    ox, oy = meta["origin"]
    world = lambda px, py: (px - ox, oy - py)  # 原圖像素（y 向下）→ Spine 世界座標（y 向上，原點在腳底）

    parents = dict(cfg["bones"])
    roles = {n: e.get("role") or default_role(n) for n, e in parts.items()}
    for name, e in parts.items():
        if name not in parents:
            parents[name] = e.get("parent") or ("root" if roles[name] == "ground" else "body")
    # 手 attach 道具時，由幾隻手握著決定誰帶誰：
    # - 兩隻以上（雙手抱樂器）：手掛在道具下，道具擺動帶著手，接觸處沒有相對移動，手後方的草稿也不會露出
    # - 只有一隻（拿著夾板、書、長杖）：道具掛在手下跟著手動；反過來掛會讓手臂繞著道具轉，骨架上下顛倒（K-28）
    holders = {}
    for name, e in parts.items():
        for t in e.get("attach") or []:
            if roles[name] == "arm" and roles.get(t) == "prop" and t in parts:
                holders.setdefault(t, []).append(name)
    for prop, arms in holders.items():
        if len(arms) == 1:
            parents[prop] = arms[0]
            continue
        if parents[prop] in arms:
            parents[prop] = "body"
        for arm in arms:
            parents[arm] = prop
    all_parts = {e["name"] for e in meta["parts"]}
    for name, parent in parents.items():
        if parent == "root" or parent in parents:
            continue
        if parent in all_parts:
            raise NeedsInput(f"部件 {name} 的 parent {parent} 還沒有圖層，請依 {wd / 'repair_tasks.md'} 補上後重新執行 c2s prepare")
        raise C2SError(f"部件 {name} 的 parent {parent!r} 不存在")

    pose = {"root": (0.0, 0.0, 0.0), "hip": (*world(*parts["body"]["pivot"]), 0.0)}  # 名稱: (世界 x, y, 旋轉)
    length, soles = {}, {}
    for name, e in parts.items():
        alpha = np.array(Image.open(wd / e["file"]))[..., 3] > 8
        ys, xs = np.nonzero(alpha)
        pos = world(*e["pivot"])
        cx, cy = world(e["x"] + xs.mean(), e["y"] + ys.mean())
        dist = math.hypot(cx - pos[0], cy - pos[1])
        # 骨頭從關節指向圖層重心，在 Spine 裡看起來才會順著肢體
        pose[name] = (*pos, math.degrees(math.atan2(cy - pos[1], cx - pos[0])) if dist >= 2 else 0.0)
        length[name] = round(dist * 2, 1)
        if roles[name] == "leg":
            soles[name] = _sole(alpha, e, world, pose[name])

    bones, placed, pending = [{"name": "root"}], {"root"}, [n for n in parents if n in pose]
    while pending:
        ready = [n for n in pending if parents[n] in placed]
        if not ready:
            raise C2SError("骨架 parent 關係有循環：" + ", ".join(pending))
        for n in ready:
            px, py, prot = pose[parents[n]]
            x, y, rot = pose[n]
            lx, ly = _rot((x - px, y - py), -prot)
            bones.append({"name": n, "parent": parents[n], "x": round(lx, 2), "y": round(ly, 2),
                          "rotation": round(rot - prot, 2), "length": length.get(n, 0),
                          "world": [round(x, 2), round(y, 2), round(rot, 2)]})
            placed.add(n)
            pending.remove(n)

    attachments = {}
    for name, e in parts.items():
        x, y, rot = pose[name]
        cx, cy = world(e["x"] + e["w"] / 2, e["y"] + e["h"] / 2)
        lx, ly = _rot((cx - x, cy - y), -rot)
        attachments[name] = {"x": round(lx, 2), "y": round(ly, 2), "rotation": round(-rot, 2),
                             "width": e["w"], "height": e["h"]}
    slots = [{"name": e["name"], "bone": e["name"], "attachment": e["name"]}
             for e in sorted(parts.values(), key=lambda e: e["z"])]  # 由後到前
    rig = {"preset": preset_name, "height": meta["bbox"][3], "bbox": meta["bbox"], "origin": meta["origin"],
           "bones": bones, "slots": slots, "attachments": attachments,
           "roles": roles,
           "motion": {n: e.get("motion", 1.0) for n, e in parts.items()},
           "contacts": _contacts(wd, meta, parts, world), "soles": soles}
    settings = load_json(wd / "parts.json").get("mesh") if (wd / "parts.json").exists() else None
    if settings and settings.get("enabled"):  # Mesh 停用時不經過 mesh 模組
        from . import mesh
        mesh.attach(wd, rig, settings)
    save_json(wd / "rig.json", rig)
    return {"status": "ok", "bones": [b["name"] for b in bones], "slots": [s["name"] for s in slots]}
