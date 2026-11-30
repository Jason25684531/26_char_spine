"""v1.5.0 不可變基準：v1.4.1 commit、output/v1.4.1/ 的 SHA-256 清單、角色×動畫矩陣、v1.4.1 解法的 60 fps 取樣。

    python scripts/release/baseline.py                 建立基準（已存在的清單不覆寫）
    python scripts/release/baseline.py --verify        重新核對 output/v1.4.1/ 與清單，不同即 exit 1
    python scripts/release/baseline.py --convention    以官方 3.8 runtime 核對基準取樣的座標慣例

取樣時間為 60 fps 格點 ∪ 全部原關鍵格時間 ∪ 動畫結尾（frame_times）。
取樣邏輯複製自 `git show 8e0f33e:src/character_to_spine/preview.py`（_sample/_bezier/_solve/_matrix/world_matrices），
刻意不 import 現行 preview.py（它已改為 3.8 解法）。
"""
import argparse
import copy
import hashlib
import json
import math
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "output" / "v1.4.1"
OUT = ROOT / "docs" / "acceptance" / "v1.5.0" / "baseline"
COMMIT = "8e0f33e"
FPS = 60

# ---- v1.4.1 preview.py（8e0f33e）原樣複製 ----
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
            out = {}
            for j, c in enumerate(base):
                c1t, c1v, c2t, c2v = curve[4 * j:4 * j + 4]
                out[c] = _bezier(_solve(times[i], c1t, c2t, times[i + 1], t), vals[i][c], c1v, c2v, vals[i + 1][c])
            return out
    return vals[-1]


def _bezier(s, p0, p1, p2, p3):
    return (1 - s) ** 3 * p0 + 3 * (1 - s) ** 2 * s * p1 + 3 * (1 - s) * s * s * p2 + s ** 3 * p3


def _solve(t0, t1, t2, t3, t):
    lo, hi = 0.0, 1.0
    for _ in range(30):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if _bezier(mid, t0, t1, t2, t3) < t else (lo, mid)
    return (lo + hi) / 2


def _matrix(x, y, rotation, sx=1.0, sy=1.0):
    r = math.radians(rotation)
    c, s = math.cos(r), math.sin(r)
    return np.array([[c * sx, -s * sy, x], [s * sx, c * sy, y], [0, 0, 1]])


def world_matrices(skel, animation=None, t=0.0):
    timelines = skel["animations"][animation]["bones"] if animation else {}
    world = {}
    for b in skel["bones"]:
        tl = timelines.get(b["name"], {})
        rot = _sample(tl["rotate"], "rotate", t)["value"] if "rotate" in tl else 0
        tr = _sample(tl["translate"], "translate", t) if "translate" in tl else {"x": 0, "y": 0}
        sc = _sample(tl["scale"], "scale", t) if "scale" in tl else {"x": 1, "y": 1}
        local = _matrix(b.get("x", 0) + tr["x"], b.get("y", 0) + tr["y"], b.get("rotation", 0) + rot,
                        b.get("scaleX", 1) * sc["x"], b.get("scaleY", 1) * sc["y"])
        world[b["name"]] = world[b["parent"]] @ local if "parent" in b else local
    return world


def duration(animation):  # animation_builder.duration（8e0f33e）
    return max((k.get("time", 0) for tls in animation.get("bones", {}).values() for keys in tls.values() for k in keys), default=0)
# ---- 複製結束 ----


def frame_times(d, fps=FPS, keys=()):
    """取樣時間 = 每 1/fps 格點（含 0）∪ 全部原關鍵格時間 ∪ 動畫結尾，排序、去重（相差 < 1e-6 視為同一點）。"""
    times = []
    for t in sorted([f / fps for f in range(math.floor(d * fps + 1e-4) + 1)] + [float(k) for k in keys] + [d]):
        if not times or t - times[-1] >= 1e-6:
            times.append(t)
    return times


def key_times(animation):
    return {k.get("time", 0) for tls in animation.get("bones", {}).values() for keys in tls.values() for k in keys}


def corners(skel, frame, bones):
    """各插槽附件（region）四角世界座標 [[x,y]×4]：骨頭世界矩陣 [wx,wy,a,b,c,d] × 附件本地變換（RegionAttachment.updateOffset）。"""
    skin, idx, out = skel["skins"][0]["attachments"], {b: i for i, b in enumerate(bones)}, []
    for slot in skel["slots"]:
        att = skin[slot["name"]][slot["attachment"]]
        wx, wy, a, b, c, d = frame[idx[slot["bone"]]]
        r = math.radians(att.get("rotation", 0))
        cos, sin = math.cos(r), math.sin(r)
        hw, hh = att["width"] / 2 * att.get("scaleX", 1), att["height"] / 2 * att.get("scaleY", 1)
        pts = []
        for lx, ly in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)):
            x, y = att.get("x", 0) + lx * cos - ly * sin, att.get("y", 0) + lx * sin + ly * cos
            pts.append([wx + a * x + b * y, wy + c * x + d * y])
        out.append(pts)
    return out


def sample_v141(skel, fps=FPS):
    """格式同 Sampler 輸出；矩陣 [[a,b,worldX],[c,d,worldY]]，y 向上（與 Spine runtime 相同）。"""
    out = {"spine": skel["skeleton"].get("spine"), "bones": [b["name"] for b in skel["bones"]],
           "setup": [{"name": b["name"], "parent": b.get("parent"), "x": b.get("x", 0), "y": b.get("y", 0),
                      "rotation": b.get("rotation", 0), "scaleX": b.get("scaleX", 1), "scaleY": b.get("scaleY", 1),
                      "shearX": b.get("shearX", 0), "shearY": b.get("shearY", 0),
                      "transform": b.get("transform", "normal")} for b in skel["bones"]],
           "slots": [{"name": s["name"], "bone": s["bone"], "attachment": s.get("attachment")} for s in skel["slots"]],
           "animations": {}}
    for name, anim in skel["animations"].items():
        d = duration(anim)
        times = frame_times(d, fps, key_times(anim))
        frames = []
        for t in times:
            w = world_matrices(skel, name, t)
            frames.append([[m[0][2], m[1][2], m[0][0], m[0][1], m[1][0], m[1][1]] for m in (w[b] for b in out["bones"])])
        out["animations"][name] = {"duration": d, "times": times, "frames": frames}
    return out


def workdirs():
    return sorted(p.parent.parent for p in (SRC / "acceptance").glob("*/spine/character.json"))


def manifest():
    rows = {}
    for p in sorted(SRC.rglob("*")):
        if p.is_file():
            h = hashlib.sha256()
            with open(p, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            rows[p.relative_to(ROOT).as_posix()] = h.hexdigest()
    return rows


def build():
    OUT.mkdir(parents=True, exist_ok=True)
    mpath = OUT / "sha256.json"
    if mpath.exists():
        print(f"{mpath} 已存在，不覆寫（用 --verify 核對）")
    else:
        mpath.write_text(json.dumps(manifest(), ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "commit.txt").write_text(f"{COMMIT}\n", encoding="utf-8")
    matrix = []
    (OUT / "samples").mkdir(exist_ok=True)
    for wd in workdirs():
        skel = json.loads((wd / "spine" / "character.json").read_text(encoding="utf-8"))
        for name, anim in skel["animations"].items():
            matrix.append({"character": wd.name, "animation": name, "duration": duration(anim),
                           "bones": len(skel["bones"]), "slots": len(skel["slots"])})
        (OUT / "samples" / f"{wd.name}.json").write_text(json.dumps(sample_v141(skel)), encoding="utf-8")
    (OUT / "matrix.json").write_text(json.dumps(matrix, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(workdirs())} 個工作目錄、{len(matrix)} 段動畫 → {OUT}")


def verify():
    old = json.loads((OUT / "sha256.json").read_text(encoding="utf-8"))
    new = manifest()
    bad = sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
    for k in bad[:50]:
        print(f"不同：{k}")
    print(f"核對 {len(old)} 個檔案：{'PASS' if not bad else f'FAIL（{len(bad)} 個不同）'}")
    return 1 if bad else 0


def linearized(skel, to38):
    """只做線性關鍵格的最簡轉換（去掉曲線）；to38 時 rotate value→angle、版本 3.8.99。"""
    s = copy.deepcopy(skel)
    for anim in s["animations"].values():
        for tls in anim.get("bones", {}).values():
            for kind, keys in tls.items():
                for k in keys:
                    k.pop("curve", None)
                    if to38 and kind == "rotate" and "value" in k:
                        k["angle"] = k.pop("value")
    if to38:
        s["skeleton"]["spine"] = "3.8.99"
    return s


def convention():
    """座標慣例：官方 3.8 runtime（線性化 JSON）對 v1.4.1 解法。
    (a) 兩邊都線性化，全部 60fps 格比對；(b) 原曲線基準在「每條 timeline 都在關鍵格上」的時間點比對（與曲線無關）。"""
    sys.path.insert(0, str(ROOT / "src"))
    from character_to_spine import spine38_runtime
    report, worst = [], 0.0
    with tempfile.TemporaryDirectory() as tmp:
        for wd in workdirs():
            skel = json.loads((wd / "spine" / "character.json").read_text(encoding="utf-8"))
            p = Path(tmp) / "character.json"
            p.write_text(json.dumps(linearized(skel, True)), encoding="utf-8")
            lin = sample_v141(linearized(skel, False))
            got = spine38_runtime.sample(p, FPS, times={n: a["times"] for n, a in lin["animations"].items()})
            if "status" in got:
                print(got)
                return 2
            curved = json.loads((OUT / "samples" / f"{wd.name}.json").read_text(encoding="utf-8"))
            for name, anim in skel["animations"].items():
                g, l, c = got["animations"][name], lin["animations"][name], curved["animations"][name]
                da = max(abs(x - y) for fg, fl in zip(g["frames"], l["frames"]) for bg, bl in zip(fg, fl) for x, y in zip(bg, bl))
                key_sets = [{round(k.get("time", 0), 6) for k in keys} for tls in anim["bones"].values() for keys in tls.values()]
                common = set.intersection(*key_sets) if key_sets else set()
                db, nkeys = 0.0, 0
                for i, t in enumerate(c["times"]):
                    if round(t, 6) in common:
                        nkeys += 1
                        db = max(db, max(abs(x - y) for bg, bc in zip(g["frames"][i], c["frames"][i]) for x, y in zip(bg, bc)))
                worst = max(worst, da, db)
                report.append({"character": wd.name, "animation": name, "frames": len(g["frames"]),
                               "linear_all_frames_max_diff": da, "curved_baseline_common_key_times": sorted(common),
                               "curved_baseline_key_frames_checked": nkeys, "curved_baseline_key_max_diff": db})
    ok = worst <= 1e-3
    (OUT / "convention_check.json").write_text(json.dumps({"status": "PASS" if ok else "FAIL", "max_diff": worst,
                                                           "tolerance": 1e-3, "rows": report}, ensure_ascii=False, indent=1),
                                               encoding="utf-8")
    print(f"座標慣例核對：最大差 {worst:.3g}（門檻 1e-3）→ {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--convention", action="store_true")
    a = ap.parse_args()
    sys.exit(verify() if a.verify else convention() if a.convention else build())
