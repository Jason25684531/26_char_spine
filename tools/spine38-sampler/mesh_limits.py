"""以官方 Spine 3.8.99 runtime（使用者的 Skeleton Viewer jar，經 spine38_runtime 偵測）實測 mesh attachment 的格式與上限（tasks 5.1）。

用法：python mesh_limits.py <輸出 JSON>
1. 不加權格式：type、uvs、triangles、vertices、hull、edges、width、height 能否解析，初始姿勢世界頂點＝骨骼矩陣 × 本地座標。
2. 加權格式：每頂點「骨骼數, (骨骼索引, x, y, 權重)…」，x、y 是該骨骼的本地座標；1、2、4、8 根骨骼。
3. 單一 attachment 的頂點數：格點網格 1,000～40,000 頂點，runtime 讀回的頂點數、三角形數與最大索引（short 溢位會變負數）。
"""
import json
import math
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

from character_to_spine import spine38_runtime

BONES = [{"name": "root"}, {"name": "a", "parent": "root", "x": 10, "y": 20, "rotation": 30},
         {"name": "b", "parent": "a", "x": 50, "y": 0, "rotation": 45}, {"name": "c", "parent": "b", "x": 30, "rotation": -20},
         {"name": "d", "parent": "c", "x": 20, "rotation": 10}]


def world(bones):
    out = {}
    for b in bones:
        r = math.radians(b.get("rotation", 0))
        m = np.array([[math.cos(r), -math.sin(r), b.get("x", 0)], [math.sin(r), math.cos(r), b.get("y", 0)], [0, 0, 1]])
        out[b["name"]] = out[b["parent"]] @ m if "parent" in b else m
    return out


def grid(n):
    side = max(2, int(math.isqrt(n)))
    xs, ys = np.meshgrid(np.linspace(0, 100, side), np.linspace(0, 100, side))
    v = np.c_[xs.ravel(), ys.ravel()]
    tris = []
    for r in range(side - 1):
        for c in range(side - 1):
            i = r * side + c
            tris += [i, i + 1, i + side, i + 1, i + side + 1, i + side]
    return v, tris, side


def skeleton(att, bones=BONES, slot_bone="a"):
    return {"skeleton": {"spine": "3.8.99", "width": 100, "height": 100}, "bones": bones,
            "slots": [{"name": "s", "bone": slot_bone, "attachment": "m"}],
            "skins": [{"name": "default", "attachments": {"s": {"m": att}}}],
            "animations": {"idle": {"bones": {"b": {"rotate": [{"angle": 0}, {"time": 1, "angle": 30}]}}}}}


def load(doc, tmp):
    path = Path(tmp) / "m.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    t0 = time.perf_counter()
    got = spine38_runtime.sample(path, fps=10)
    return got, round(time.perf_counter() - t0, 2), path.stat().st_size


def main(out):
    res = {"runtime": spine38_runtime.detect(), "format": {}, "weighted": {}, "vertex_limit": []}
    res["runtime"] = {k: v for k, v in res["runtime"].items() if k in ("java_version", "jar_ok")}
    w = world(BONES)
    with tempfile.TemporaryDirectory() as tmp:
        # 1. 不加權，含選用欄位 edges、width、height
        v, tris, side = grid(16)
        uv = (v / 100).ravel().tolist()
        att = {"type": "mesh", "uvs": uv, "triangles": tris, "vertices": v.ravel().tolist(), "hull": 4 * (side - 1),
               "edges": [0, 2, 2, 4], "width": 100, "height": 100}
        got, sec, _ = load(skeleton(att), tmp)
        expect = (w["a"] @ np.c_[v, np.ones(len(v))].T)[:2].T
        m = got["meshes"][0]
        res["format"] = {"status": got.get("status", "PASS"), "vertices": m["vertices"], "triangles": m["triangles"], "hull": m["hull"],
                         "weighted": m["weighted"], "setup_max_error": float(np.abs(np.array(m["setup"]).reshape(-1, 2) - expect).max()),
                         "note": "vertices 為 slot 骨骼的本地座標；hull 是頂點數（runtime 存成 hull*2）；uvs 為 region 內 0～1"}
        # 2. 加權：k 根骨骼，每根給本地座標使世界座標都是同一點，權重平均
        for k in (1, 2, 4, 8):
            bones = BONES + [{"name": f"e{i}", "parent": "d", "x": 5 * i, "rotation": 7 * i} for i in range(max(0, k - 4))]
            ww, nm = world(bones), [b["name"] for b in bones]
            use = nm[1:1 + k]
            verts, pts = [], []
            for x, y in v:
                verts.append(k)
                for b in use:
                    lx, ly, _ = np.linalg.inv(ww[b]) @ [x, y, 1]
                    verts += [nm.index(b), float(lx), float(ly), 1 / k]
                pts.append((x, y))
            att = {"type": "mesh", "uvs": uv, "triangles": tris, "vertices": verts, "hull": 4 * (side - 1)}
            got, sec, _ = load(skeleton(att, bones), tmp)
            if got.get("status") in ("FAIL", "BLOCKED"):
                res["weighted"][k] = {"status": got["status"], "detail": got["detail"]}
                continue
            m = got["meshes"][0]
            res["weighted"][k] = {"status": "PASS", "weighted": m["weighted"],
                                  "setup_max_error": float(np.abs(np.array(m["setup"]).reshape(-1, 2) - np.array(pts)).max())}
        # 3. 頂點數上限
        for n in (1000, 5000, 10000, 20000, 32761, 33124, 40000):
            v, tris, side = grid(n)
            att = {"type": "mesh", "uvs": (v / 100).ravel().tolist(), "triangles": tris, "vertices": v.ravel().tolist(),
                   "hull": 4 * (side - 1), "width": 100, "height": 100}
            got, sec, size = load(skeleton(att), tmp)
            row = {"vertices": len(v), "triangles": len(tris) // 3, "json_bytes": size, "seconds": sec, "status": got.get("status", "PASS")}
            if row["status"] == "PASS":
                m = got["meshes"][0]
                row.update(read_vertices=m["vertices"], read_triangles=m["triangles"], max_index=m["max_index"],
                           index_ok=m["max_index"] == len(v) - 1)
            else:
                row["detail"] = got.get("detail")
            res["vertex_limit"].append(row)
            print(row, flush=True)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
