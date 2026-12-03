"""Mesh（mesh-attachment 規格）：網格合法、面數控制、權重、Spine 3.8 匯出與關閉時不變。
期望值從規格推：檢查函式寫在這裡，不呼叫被測程式自己的驗收。"""
import hashlib
import json

import cv2
import numpy as np
import pytest

from character_to_spine import C2SError, NeedsInput, load_json, mesh, spine38_runtime


# ---- 與被測程式無關的網格檢查 ----

S = 4  # 檢查用的超取樣倍率


def raster_hi(tri_pts, shape):
    """一個三角形畫在 S 倍解析度上（子像素中心在三角形內）。"""
    h, w = shape
    big = np.zeros((h * S, w * S), np.uint8)
    cv2.fillPoly(big, [np.round(np.array(tri_pts) * S * 16 - 8).astype(np.int32)], 1, shift=4)
    return big


def raster(tri_pts, shape):
    """三角形蓋到超過四分之一的像素（原解析度）。"""
    h, w = shape
    return cv2.resize(raster_hi(tri_pts, shape), (w, h), interpolation=cv2.INTER_AREA) > 0.25


def topology(m, alpha):
    """回傳各種問題的數量：退化、重複、越界、UV 錯、三角形碰到離不透明像素超過 margin 的地方、沒被覆蓋的不透明像素。"""
    h, w = alpha.shape
    v = np.array(m["vertices"], float)
    uv = np.array(m["uvs"], float)
    tri = np.array(m["triangles"]).reshape(-1, 3)
    a, b, c = v[tri[:, 0]], v[tri[:, 1]], v[tri[:, 2]]
    area = np.abs((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])) / 2
    keys = {tuple(sorted(t)) for t in tri.tolist()}
    allowed = cv2.dilate((alpha > 0).astype(np.uint8), np.ones((2 * m["margin"] + 3,) * 2, np.uint8))
    allowed = cv2.resize(allowed, (w * S, h * S), interpolation=cv2.INTER_NEAREST) > 0
    union = np.zeros((h * S, w * S), np.uint8)
    outside = 0
    for t in tri:
        hi = raster_hi(v[t], alpha.shape)
        union |= hi
        outside += int((hi.astype(bool) & ~allowed).any())
    covered = cv2.resize(union, (w, h), interpolation=cv2.INTER_AREA) > 0.5
    return {
        "degenerate": int((area < 1e-6).sum()),
        "duplicate": len(tri) - len(keys),
        "out_of_bounds": int(((v < 0) | (v > [w, h])).any(axis=1).sum()),
        "bad_uv": int((np.abs(uv - v / [w, h]) > 1e-4).any(axis=1).sum() + ((uv < 0) | (uv > 1)).any(axis=1).sum()),
        "transparent": outside,
        "uncovered": int(((alpha > 127) & ~covered).sum()),
        "unused_vertex": len(v) - len(set(tri.ravel().tolist())),
    }


def clean(m, alpha):
    problems = topology(m, alpha)
    assert problems == dict.fromkeys(problems, 0), problems


def canvas(w, h):
    return np.zeros((h, w), np.uint8)


def hull_ok(m, alpha):
    """hull 個頂點在最前面，依序連起來是一個不自交、包住最大連通塊的多邊形。"""
    hull = np.array(m["vertices"][:m["hull"]], np.float32)
    assert m["hull"] >= 3
    n, labels, stats, _ = cv2.connectedComponentsWithStats((alpha > 127).astype(np.uint8))
    biggest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    ys, xs = np.nonzero(labels == biggest)
    inside = [cv2.pointPolygonTest(hull, (float(x) + 0.5, float(y) + 0.5), False) >= 0 for x, y in zip(xs[::7], ys[::7])]
    assert all(inside)


SHAPES = {}


def shape(fn):
    SHAPES[fn.__name__] = fn
    return fn


@shape
def concave():  # U 形
    a = canvas(120, 100)
    a[10:90, 10:40] = 255
    a[10:90, 80:110] = 255
    a[60:90, 10:110] = 255
    return a


@shape
def hole():  # 甜甜圈：中間的洞不可被覆蓋
    a = canvas(120, 120)
    cv2.circle(a, (60, 60), 50, 255, -1)
    cv2.circle(a, (60, 60), 22, 0, -1)
    return a


@shape
def islands():  # 兩塊不相連
    a = canvas(160, 80)
    a[10:70, 5:60] = 255
    cv2.circle(a, (125, 40), 28, 255, -1)
    return a


@shape
def strands():  # 細長髮束，間隔 12 px
    a = canvas(140, 160)
    a[5:25, 5:135] = 255
    for x in range(10, 135, 17):
        cv2.line(a, (x, 20), (x + 8, 150), 255, 4)
    return a


@pytest.mark.parametrize("name", sorted(SHAPES))
@pytest.mark.parametrize("mode", ["adaptive", "uniform"])
def test_part_mesh_is_valid(name, mode):
    alpha = SHAPES[name]()
    m = mesh.build_part(alpha, 300, mode)
    assert 0 < len(m["triangles"]) // 3 <= 300
    clean(m, alpha)
    hull_ok(m, alpha)


def test_hole_and_gaps_stay_empty():
    alpha = hole()
    m = mesh.build_part(alpha, 400, "adaptive")
    v = np.array(m["vertices"])
    covered = np.zeros(alpha.shape, bool)
    for t in np.array(m["triangles"]).reshape(-1, 3):
        covered |= raster(v[t], alpha.shape)
    assert not covered[50:70, 50:70].any()  # 洞的中央
    alpha = strands()
    m = mesh.build_part(alpha, 400, "adaptive")
    v = np.array(m["vertices"])
    covered = np.zeros(alpha.shape, bool)
    for t in np.array(m["triangles"]).reshape(-1, 3):
        covered |= raster(v[t], alpha.shape)
    assert not covered[120:140, 24:27].any()  # 第一、二束之間的空隙（下段）


def test_budget_is_respected_and_more_budget_means_more_triangles():
    alpha = concave()
    counts = [len(mesh.build_part(alpha, n, "adaptive")["triangles"]) // 3 for n in (40, 150, 600)]
    assert counts[0] <= 40 and counts[1] <= 150 and counts[2] <= 600
    assert counts[0] < counts[1] < counts[2]


# ---- 整個角色 ----

def spine_hashes(wd):
    out = wd / "spine"
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(out.iterdir()) if p.suffix in (".json", ".atlas", ".png")}


@pytest.mark.parametrize("target", [99, 10001, 0])
def test_out_of_range_target_rejected(workcopy, target):
    wd = workcopy("synth_a")
    before = (wd / "parts.json").read_bytes()
    with pytest.raises(C2SError):
        mesh.configure(wd, True, target)
    assert (wd / "parts.json").read_bytes() == before


def test_bad_mode_rejected(workcopy):
    wd = workcopy("synth_a")
    with pytest.raises(NeedsInput):
        mesh.configure(wd, True, 2000, mode="spiral")


def weighted_world(attachment, bones_world):
    """Spine 3.8 加權頂點：骨骼數, (骨骼索引, x, y, 權重)… → 初始姿勢的世界座標與各頂點權重和、骨骼數。"""
    vs, out, sums, counts, i = attachment["vertices"], [], [], [], 0
    while i < len(vs):
        n = int(vs[i]); i += 1
        x = y = s = 0.0
        for _ in range(n):
            b, bx, by, wt = int(vs[i]), vs[i + 1], vs[i + 2], vs[i + 3]; i += 4
            px, py, rot = bones_world[b]
            r = np.radians(rot)
            x += wt * (px + bx * np.cos(r) - by * np.sin(r))
            y += wt * (py + bx * np.sin(r) + by * np.cos(r))
            s += wt
        out.append((x, y)); sums.append(s); counts.append(n)
    return np.array(out), np.array(sums), np.array(counts)


def test_enable_mesh_exports_valid_spine_mesh(workcopy):
    wd = workcopy("synth_b")
    r = mesh.configure(wd, True, 2000)
    assert r["status"] == "ok" and r["enabled"] and r["target"] == 2000
    assert 0 < r["triangles"] <= 2000
    assert r["triangles"] == sum(p["triangles"] for p in r["parts"].values())
    assert r["parts"]["flag"]["type"] == "region"  # 剛性道具預設維持 region
    assert r["parts"]["body"]["type"] == "mesh"
    assert load_json(wd / "parts.json")["mesh"] == {"enabled": True, "target": 2000, "mode": "adaptive", "per_part": {}}

    skel = load_json(wd / "spine" / "character.json")
    rig = load_json(wd / "rig.json")
    meta = load_json(wd / "metadata.json")
    ox, oy = meta["origin"]
    bones_world = [b.get("world", [0, 0, 0]) for b in rig["bones"]]
    atts = skel["skins"][0]["attachments"]
    entries = {e["name"]: e for e in meta["parts"]}
    for name, p in r["parts"].items():
        att = atts[name][name]
        if p["type"] == "region":
            assert "type" not in att
            continue
        assert att["type"] == "mesh" and att["width"] == entries[name]["w"] and att["height"] == entries[name]["h"]
        assert len(att["uvs"]) == 2 * p["vertices"] and len(att["triangles"]) == 3 * p["triangles"]
        assert 3 <= att["hull"] <= p["vertices"]
        # 權重：和為 1、骨骼數 1～4；初始姿勢的世界座標＝部件圖片座標換到世界（與 region 同一個位置）
        uv = np.array(att["uvs"]).reshape(-1, 2)
        e = entries[name]
        expect = np.c_[e["x"] + uv[:, 0] * e["w"] - ox, oy - (e["y"] + uv[:, 1] * e["h"])]
        if len(att["vertices"]) == len(att["uvs"]):  # 不加權：座標在 slot 骨骼的本地座標
            bx, by, rot = bones_world[[b["name"] for b in rig["bones"]].index(name)]
            local = np.array(att["vertices"]).reshape(-1, 2)
            rr = np.radians(rot)
            world = np.c_[bx + local[:, 0] * np.cos(rr) - local[:, 1] * np.sin(rr), by + local[:, 0] * np.sin(rr) + local[:, 1] * np.cos(rr)]
        else:
            world, sums, counts = weighted_world(att, bones_world)
            assert np.abs(sums - 1).max() < 1e-3
            assert counts.min() >= 1 and counts.max() <= mesh.MAX_BONES_PER_VERTEX
        assert np.abs(world - expect).max() < 0.05, name
    # Atlas：mesh 的 region 不旋轉、不裁邊
    text = (wd / "spine" / "character.atlas").read_text(encoding="utf-8")
    for name, p in r["parts"].items():
        block = text.split(f"\n{name}\n", 1)[1].split("\n  index")[0]
        assert "rotate: false" in block and "offset: 0, 0" in block
        size = block.split("size: ")[1].split("\n")[0]
        assert f"orig: {size}" in block


def test_deforming_part_is_weighted_and_rigid_part_single_bone(workcopy):
    wd = workcopy("synth_b")
    mesh.configure(wd, True, 2000, per_part={"flag": {"enabled": True, "density": 1.0}})
    atts = load_json(wd / "spine" / "character.json")["skins"][0]["attachments"]
    assert len(atts["body"]["body"]["vertices"]) > len(atts["body"]["body"]["uvs"])  # 身體連著手腳：加權
    assert atts["flag"]["flag"]["type"] == "mesh"  # 明確啟用才變 mesh


def test_status_preview_and_disable_restores_exact_output(workcopy):
    wd = workcopy("synth_a")
    before = spine_hashes(wd)
    off = mesh.status(wd)
    assert off["enabled"] is False and all(p["type"] == "region" for p in off["parts"].values())
    on = mesh.configure(wd, True, 500, mode="uniform")
    assert mesh.status(wd) == {**on, "warnings": mesh.status(wd)["warnings"]}
    assert spine_hashes(wd) != before
    pv = mesh.preview(wd)
    rig = load_json(wd / "rig.json")
    for name, p in on["parts"].items():
        if p["type"] == "mesh":
            att = rig["attachments"][name]
            assert len(pv[name]["vertices"]) == p["vertices"] and len(pv[name]["triangles"]) == 3 * p["triangles"]
            e = {e["name"]: e for e in load_json(wd / "metadata.json")["parts"]}[name]
            xs = [v[0] for v in pv[name]["vertices"]]
            assert e["x"] <= min(xs) and max(xs) <= e["x"] + att["width"]  # 原圖座標
    off = mesh.configure(wd, False)
    assert off["enabled"] is False and mesh.preview(wd) == {}
    assert all("mesh" not in a for a in load_json(wd / "rig.json")["attachments"].values())
    assert spine_hashes(wd) == before


def test_unreachable_target_reports_actual_and_reason(workcopy):
    wd = workcopy("synth_a")
    r = mesh.configure(wd, True, mesh.MAX_TARGET)
    assert r["triangles"] < mesh.MAX_TARGET and r["warnings"]
    low = mesh.configure(wd, True, 100)
    assert low["triangles"] <= 100


def test_official_runtime_loads_mesh(workcopy):
    wd = workcopy("synth_b")
    r = mesh.configure(wd, True, 2000)
    got = spine38_runtime.sample(wd / "spine" / "character.json", fps=10)
    if got.get("status") == "BLOCKED":
        pytest.skip(got["detail"])
    assert got.get("status") != "FAIL", got
    meshes = {m["slot"]: m for m in got["meshes"]}
    for name, p in r["parts"].items():
        if p["type"] == "mesh":
            assert meshes[name]["vertices"] == p["vertices"] and meshes[name]["triangles"] == p["triangles"]
            assert sum(meshes[name]["flips"].values()) == 0  # 動畫中沒有三角形翻面
    # 官方 runtime 算出的初始姿勢頂點＝部件圖片座標換到世界座標
    meta = load_json(wd / "metadata.json")
    ox, oy = meta["origin"]
    entries = {e["name"]: e for e in meta["parts"]}
    atts = load_json(wd / "spine" / "character.json")["skins"][0]["attachments"]
    for name, m in meshes.items():
        uv = np.array(atts[name][name]["uvs"]).reshape(-1, 2)
        e = entries[name]
        expect = np.c_[e["x"] + uv[:, 0] * e["w"] - ox, oy - (e["y"] + uv[:, 1] * e["h"])]
        assert np.abs(np.array(m["setup"]).reshape(-1, 2) - expect).max() < 0.05, name


def test_exposure_follows_mesh_deformation():
    """前方部件的上半截跟著子骨骼彎 90°：後方部件原本被擋住的那塊要列入露出；下半截沒動，仍擋著。
    若把前方部件當成剛性（只跟 b1，b1 不動），就不會有任何露出：這塊露出只有依變形後的覆蓋才算得到。"""
    from character_to_spine import exposure
    xs, ys = np.meshgrid(np.arange(0, 41, 10), np.arange(0, 101, 10))
    img = np.c_[xs.ravel(), ys.ravel()].astype(float)
    side = 5
    tris = []
    for r in range(10):
        for c in range(4):
            i = r * side + c
            tris += [i, i + side, i + 1, i + 1, i + side, i + side + 1]
    verts = []
    for x, y in img:
        wx, wy = x - 20, 100 - y
        verts += [1, 2, wx, wy - 50, 1] if wy > 50 else [1, 1, wx, wy, 1]
    skel = {"skeleton": {"spine": "3.8.99"},
            "bones": [{"name": "root"}, {"name": "b1", "parent": "root"}, {"name": "b2", "parent": "b1", "y": 50}],
            "slots": [{"name": "back", "bone": "b1", "attachment": "back"}, {"name": "front", "bone": "b1", "attachment": "front"}],
            "skins": [{"name": "default", "attachments": {
                "back": {"back": {"y": 50, "width": 120, "height": 120}},
                "front": {"front": {"type": "mesh", "uvs": (img / [40, 100]).ravel().tolist(), "triangles": tris,
                                    "vertices": verts, "hull": 4, "width": 40, "height": 100}}}}],
            "animations": {"bend": {"bones": {"b2": {"rotate": [{"angle": 0}, {"time": 1, "angle": 90}]}}}}}
    layers = {"back": np.full((120, 120, 4), 255, np.uint8), "front": np.full((100, 40, 4), 255, np.uint8)}
    hidden = {"back": np.zeros((120, 120), bool), "front": np.zeros((100, 40), bool)}
    hidden["back"][10:110, 40:80] = True  # 初始姿勢被前方部件擋住的範圍（back 圖層座標）
    _, raw = exposure.rings(skel, layers, hidden, (200, 200), (100, 150), 1.0, 0)
    assert raw["back"][12:38, 45:78].all()  # 上半截彎走後露出（彎到 90° 時關節附近被拉長的帶狀三角形另外會擋住 y 80～100）
    assert not raw["back"][65:105, 45:75].any()  # 下半截仍擋著
    still = {**skel, "animations": {"still": {"bones": {"b2": {"rotate": [{"angle": 0}, {"time": 1, "angle": 0}]}}}}}
    _, raw = exposure.rings(still, layers, hidden, (200, 200), (100, 150), 1.0, 0)
    assert not raw["back"].any()  # 不彎時網格與 region 同位置，完全擋住
    rigid = json.loads(json.dumps(skel))
    rigid["skins"][0]["attachments"]["front"]["front"] = {"y": 50, "width": 40, "height": 100}
    _, raw = exposure.rings(rigid, layers, hidden, (200, 200), (100, 150), 1.0, 0)
    assert not raw["back"].any()


def test_validator_checks_mesh(workcopy):
    from character_to_spine import save_json, validator
    wd = workcopy("synth_b")
    mesh.configure(wd, True, 2000)
    checks = {c["check"]: c for c in validator.validate(wd, save=False)["checks"]}
    assert checks["mesh"]["status"] == "PASS", checks["mesh"]
    assert checks["setup_pose"]["status"] == "PASS", checks["setup_pose"]
    path = wd / "spine" / "character.json"
    skel = load_json(path)
    att = skel["skins"][0]["attachments"]["body"]["body"]
    att["vertices"][4] = 0.9  # 第一個頂點的第一個權重：權重和不再是 1
    att["triangles"][:3] = att["triangles"][3:6]  # 重複三角形
    save_json(path, skel)
    checks = {c["check"]: c for c in validator.validate(wd, save=False)["checks"]}
    assert checks["mesh"]["status"] == "FAIL"
    assert "權重和" in checks["mesh"]["detail"] and "重複三角形" in checks["mesh"]["detail"]


def test_preview_of_a_meshed_character_matches_the_region_preview(workcopy):
    """有 mesh 的角色，初始姿勢的 Python 預覽要和沒有 mesh 時一樣（原本把 mesh 當成放在骨骼原點的 region，畫面會錯位）。"""
    from character_to_spine import mesh, preview
    wd = workcopy("synth_a")
    before = preview.render_setup_pose(wd)
    mesh.configure(wd, True, target=500)
    after = preview.render_setup_pose(wd)
    diff = max(float(np.abs(np.asarray(a, float) - np.asarray(b, float)).max()) for a, b in zip(before, after))
    assert diff <= 1.0, diff  # 骨骼本地座標四捨五入到 4 位，容許 1 個色階
