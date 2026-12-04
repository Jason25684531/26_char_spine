"""spec（skill-v1-4-0-exposure-driven-pipeline）：exposure-driven-repair、repair-risk（修改）"""
import numpy as np
import pytest
from PIL import Image

from character_to_spine import exposure, load_json, pipeline, quality, save_json
from character_to_spine.animation_builder import build_animations
from character_to_spine.preview import PREVIEW_MAX_SIDE, framing
from character_to_spine.validator import validate


def _two_layers(dx):
    """後面一塊 100x100、前面一塊 100x60 蓋住它的上半；前面那塊的骨頭在動畫中往右移 dx。"""
    skel = {
        "bones": [{"name": "root"}, {"name": "back", "parent": "root"}, {"name": "front", "parent": "root", "y": 20}],
        "slots": [{"name": "back", "bone": "back", "attachment": "back"}, {"name": "front", "bone": "front", "attachment": "front"}],
        "skins": [{"name": "default", "attachments": {"back": {"back": {}}, "front": {"front": {}}}}],
        "animations": {"move": {"bones": {"front": {"translate": [{"x": 0, "y": 0}, {"time": 1.0, "x": dx, "y": 0}]}}}},
    }
    back = np.zeros((100, 100, 4), np.uint8)
    back[...] = (40, 90, 200, 255)
    front = np.zeros((60, 100, 4), np.uint8)
    front[...] = (200, 60, 60, 255)
    hidden = np.zeros((100, 100), bool)
    hidden[:60] = True  # 被前面那塊蓋住的範圍
    return skel, {"back": back, "front": front}, {"back": hidden}


def test_ring_matches_the_geometry_of_the_motion():
    skel, layers, hidden = _two_layers(dx=20)
    ring, raw = exposure.rings(skel, layers, hidden, canvas=(300, 300), origin=(150, 150), scale=1.0, margin=0)
    assert set(ring) == {"back"}
    # 前面那塊往右移 20px：後面那塊左邊露出 20x60 的直條
    assert abs(int(raw["back"].sum()) - 20 * 60) <= 2 * 60
    assert raw["back"][:60, :18].all() and not raw["back"][:60, 24:].any()
    assert not (ring["back"] & ~hidden["back"]).any()


def test_margin_grows_the_ring_but_stays_inside_the_hidden_region():
    skel, layers, hidden = _two_layers(dx=20)
    ring, raw = exposure.rings(skel, layers, hidden, canvas=(300, 300), origin=(150, 150), scale=1.0, margin=5)
    assert ring["back"].sum() > raw["back"].sum() and ring["back"][:60, 23].all()
    assert not (ring["back"] & ~hidden["back"]).any()


def test_no_motion_exposes_nothing():
    skel, layers, hidden = _two_layers(dx=0)
    ring, _ = exposure.rings(skel, layers, hidden, canvas=(300, 300), origin=(150, 150), scale=1.0, margin=0)
    assert not ring["back"].any()


def test_a_filled_middle_layer_keeps_the_back_layer_hidden():
    """三層：最上層移開後露出的是中間那層補上的圈，最後一層仍被中間那層擋著，不算露出。"""
    skel, layers, hidden = _two_layers(dx=0)
    skel["bones"].append({"name": "top", "parent": "root", "y": 20})
    skel["slots"].append({"name": "top", "bone": "top", "attachment": "top"})
    skel["skins"][0]["attachments"]["top"] = {"top": {}}
    skel["animations"]["move"]["bones"] = {"top": {"translate": [{"x": 0, "y": 0}, {"time": 1.0, "x": 30, "y": 0}]}}
    layers["top"] = layers["front"].copy()
    front_hidden = np.ones((60, 100), bool)  # 中間那層整塊都是補的，被最上層蓋住
    ring, _ = exposure.rings(skel, layers, {"back": hidden["back"], "front": front_hidden},
                             canvas=(300, 300), origin=(150, 150), scale=1.0, margin=0)
    assert ring["front"][:, :28].all() and not ring["front"][:, 34:].any()
    assert not ring["back"].any()


def _seam_found(origin_x, side):
    """畫面最長邊 2000 px（角色高 1250、上下各留 30%）：後面一整塊被左右兩塊前景蓋住，右邊那塊往右移 3 px，中間裂開一條 3 px 的縫。
    回傳縫所在的列有幾成被算進露出範圍；縫以外（圖層邊緣的取樣誤差除外）不得有露出。"""
    bone = lambda n, x: {"name": n, "parent": "root", "x": x, "y": 625}
    skel = {
        "bones": [{"name": "root"}, bone("back", 0), bone("left", -50), bone("right", 50)],
        "slots": [{"name": n, "bone": n, "attachment": n} for n in ("back", "left", "right")],
        "skins": [{"name": "default", "attachments": {n: {n: {}} for n in ("back", "left", "right")}}],
        "animations": {"open": {"bones": {"right": {"translate": [{"x": 0, "y": 0}, {"time": 0.1, "x": 3, "y": 0}]}}}},
    }
    layers = {"back": np.full((1250, 200, 4), 255, np.uint8), "left": np.full((1250, 100, 4), 255, np.uint8),
              "right": np.full((1250, 100, 4), 255, np.uint8)}
    canvas, origin, scale = framing({"bbox": [0, 0, 200, 1250], "origin": [origin_x, 1250]}, side)
    raw = exposure.rings(skel, layers, {"back": np.ones((1250, 200), bool)}, canvas, origin, scale, margin=0)[1]["back"]
    assert not raw[5:-5, 5:95].any() and not raw[5:-5, 110:-5].any()
    return raw[100:1150, 98:106].any(axis=1).mean()


def test_a_3px_seam_on_a_2000px_canvas_is_in_the_ring():
    """露出計算用最長邊 MAX_SIDE 的畫面：3 px 的縫不論落在取樣點的哪個位置都算得到。
    改動前用預覽的 480（取樣間隔約 4 px），同樣的縫在部分位置整條漏掉。"""
    shifts = [100 + k / 2 for k in range(9)]  # 角色在畫面上平移 0～4 px，取樣點與縫的相對位置跟著變
    assert all(_seam_found(x, exposure.MAX_SIDE) > 0.95 for x in shifts)
    assert any(_seam_found(x, PREVIEW_MAX_SIDE) == 0 for x in shifts)


def test_ring_memory_does_not_grow_with_frame_count():
    """動畫拉長四倍（影格數四倍），計算時的記憶體高峰不變：畫面大小的暫存圖只留一張。"""
    import tracemalloc

    def peak(seconds):
        skel, layers, hidden = _two_layers(dx=20)
        skel["animations"]["move"]["bones"]["front"]["translate"][1]["time"] = seconds
        tracemalloc.start()
        exposure.rings(skel, layers, hidden, canvas=(300, 300), origin=(150, 150), scale=1.0, margin=0)
        used = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        return used
    assert peak(4.0) < 1.2 * peak(1.0)


def _reference_rings(skel, layers, hidden, canvas, origin, scale, margin):
    """v1.5.0 的 rings 原樣（整張畫面計算）：優化後的結果必須與它逐位元相同。"""
    import cv2
    from character_to_spine.animation_builder import duration
    from character_to_spine.preview import image_to_canvas, slot_frames
    w, h = canvas
    alpha = {n: img[..., 3].astype(np.float32) / 255 for n, img in layers.items()}
    seen = {n: np.zeros(hid.shape, np.float32) for n, hid in hidden.items() if hid is not None and hid.any()}
    for name, data in skel["animations"].items():
        keys = {k.get("time", 0) for tls in data["bones"].values() for ks in tls.values() for k in ks}
        for t in sorted({round(i / exposure.FPS, 4) for i in range(round(duration(data) * exposure.FPS) + 1)} | keys):
            through = np.full((h, w), 255, np.uint8)
            for _, n, frame in reversed(list(slot_frames(skel, origin, name, t, scale))):
                ih, iw = alpha[n].shape
                m = image_to_canvas(frame, iw, ih)
                if n in seen:
                    seen[n] = np.maximum(seen[n], cv2.warpAffine(through, m, (iw, ih), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP))
                through = (through * (1 - cv2.warpAffine(alpha[n], m, (w, h), flags=cv2.INTER_LINEAR))).astype(np.uint8)
    raw = {n: (s > 127) & hidden[n] for n, s in seen.items()}
    return {n: exposure._grow(r, margin) & hidden[n] for n, r in raw.items()}, raw


def _busy_scene():
    """三層半透明、旋轉＋縮放＋位移，其中一塊會移出畫面：涵蓋外框計算的邊界情況。"""
    rng = np.random.default_rng(3)
    skel = {
        "bones": [{"name": "root"}, {"name": "a", "parent": "root", "x": 5}, {"name": "b", "parent": "root", "y": 30, "rotation": 17},
                  {"name": "c", "parent": "b", "x": 40, "scaleX": 1.3}],
        "slots": [{"name": n, "bone": n, "attachment": n} for n in "abc"],
        "skins": [{"name": "default", "attachments": {n: {n: {}} for n in "abc"}}],
        "animations": {
            "spin": {"bones": {"b": {"rotate": [{"angle": 0}, {"time": 0.7, "angle": 80, "curve": 0.3, "c2": 0, "c3": 0.6, "c4": 1}]}}},
            "slide": {"bones": {"c": {"translate": [{"x": 0, "y": 0}, {"time": 0.5, "x": 260, "y": -40}],
                                      "scale": [{"x": 1, "y": 1}, {"time": 0.5, "x": 0.6, "y": 1.4}]}}},
        },
    }
    layers = {}
    for n, (lh, lw) in zip("abc", ((120, 90), (70, 110), (50, 64))):
        img = rng.integers(0, 256, (lh, lw, 4), dtype=np.uint8)
        img[..., 3] = np.where(rng.random((lh, lw)) < 0.8, 255, rng.integers(0, 256, (lh, lw)))
        layers[n] = img
    hidden = {"a": rng.random((120, 90)) < 0.6, "b": rng.random((70, 110)) < 0.5}
    return skel, layers, hidden


def test_rings_are_bit_identical_to_the_full_canvas_computation(tmp_path):
    skel, layers, hidden = _busy_scene()
    want = _reference_rings(skel, layers, hidden, (260, 200), (120, 150), 0.9, 3)
    for cache in (None, tmp_path / "c", tmp_path / "c"):  # 不用快取、寫入快取、讀快取
        got = exposure.rings(skel, layers, hidden, (260, 200), (120, 150), 0.9, 3, cache)
        for a, b in zip(want, got):
            assert set(a) == set(b) and all(np.array_equal(a[n], b[n]) for n in a)
    assert len(list((tmp_path / "c").glob("*.npz"))) == 2  # 每段動畫一個


def test_ring_cache_recomputes_only_the_changed_animation_and_any_changed_input(tmp_path, monkeypatch):
    skel, layers, hidden = _busy_scene()
    calls = []
    real = exposure._seen
    monkeypatch.setattr(exposure, "_seen", lambda s, anim, *a: calls.append(anim) or real(s, anim, *a))
    run = lambda: exposure.rings(skel, layers, hidden, (260, 200), (120, 150), 0.9, 3, tmp_path)
    run()
    assert sorted(calls) == ["slide", "spin"]
    calls.clear()
    run()
    assert calls == []
    skel["animations"]["spin"]["bones"]["b"]["rotate"][1]["angle"] = 95  # 只改一段動畫
    run()
    assert calls == ["spin"]
    calls.clear()
    layers["c"][0, 0, 3] ^= 1  # 圖層內容
    run()
    assert sorted(calls) == ["slide", "spin"]
    calls.clear()
    monkeypatch.setattr(exposure, "ALGO", exposure.ALGO + "-next")  # 演算法版本
    run()
    assert sorted(calls) == ["slide", "spin"]


def part(wd, name):
    return next(e for e in load_json(wd / "metadata.json")["parts"] if e["name"] == name)


def _layer(wd, name):
    e = part(wd, name)
    return np.array(Image.open(wd / e["file"]).convert("RGBA")), e


def _canvas_mask(wd, name, kind):
    return np.array(Image.open(wd / "masks" / f"{name}.{kind}.png")) > 0


def test_layers_keep_only_visible_pixels_and_the_exposed_ring(built):
    """synth_b 的後髮有六成以上被頭擋住：圖層只留看得見的像素與露出圈，其餘被遮區是透明。"""
    wd = built("synth_b")
    layer, e = _layer(wd, "hair_back")
    assert e["hidden_ratio"] > 0.35
    box = np.s_[e["y"]:e["y"] + e["h"], e["x"]:e["x"] + e["w"]]
    visible, ring = _canvas_mask(wd, "hair_back", "visible")[box], _canvas_mask(wd, "hair_back", "exposed")[box]
    opaque = layer[..., 3] > 0
    assert not (opaque & ~(visible | ring)).any()
    assert (~opaque & _canvas_mask(wd, "hair_back", "repair")[box]).sum() > 0.5 * e["w"] * e["h"] * 0.3  # 大部分被遮區是透明


def test_visible_pixels_are_untouched(built):
    wd = built("synth_b")
    src = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))
    for name in ("hair_back", "body", "leg_l"):
        layer, e = _layer(wd, name)
        box = np.s_[e["y"]:e["y"] + e["h"], e["x"]:e["x"] + e["w"]]
        visible = _canvas_mask(wd, name, "visible")[box]
        assert (layer[visible] == src[box][visible]).all(), name


def test_large_hidden_part_with_a_good_ring_is_not_manual(built):
    """repair-risk（修改）：被遮超過 35%，但露出圈補得好 → 不是 needs_manual，紀錄保留 hidden_ratio 與不可靠標記。"""
    hair = part(built("synth_b"), "hair_back")
    assert hair["hidden_ratio"] > 0.35 and hair["status"] == "auto_repaired"
    assert hair["repair_reliable"] is False and hair["exposed"]["reliable"] is True
    assert set(hair["exposed"]["animations"]) == {"idle", "happy"}


def test_large_hidden_part_with_a_bad_ring_is_manual(tmp_path):
    """露出圈裡是補不回來的細條紋，而且動畫中露出超過門檻 → needs_manual，補畫範圍是露出圈。"""
    wd = _striped_hair(tmp_path)
    hair = part(wd, "hair_back")
    assert hair["exposed"]["reliable"] is False and hair["exposed"]["px"] > 0
    assert hair["status"] == "needs_manual" and "露出" in hair["reason"]
    kit = wd / "manual" / "hair_back"
    assert kit.is_dir()


def _striped_hair(tmp_path):
    from synthetic import circle, make_custom, rect
    parts = [("hair_back", circle(200, 110, 95), "stripes", 0, {"parent": "head", "role": "hair"}),
             ("leg_l", rect(165, 270, 195, 340), (50, 50, 60), 1, {}), ("leg_r", rect(215, 270, 245, 340), (55, 55, 70), 2, {}),
             ("body", rect(150, 190, 260, 290), (80, 120, 200), 3, {}), ("head", circle(205, 115, 70), (250, 215, 180), 4, {}),
             ("arm_l", rect(110, 195, 152, 265), (240, 200, 170), 5, {}), ("arm_r", rect(258, 195, 300, 265), (235, 195, 160), 6, {})]
    img = make_custom(tmp_path / "src", "striped", (420, 360), parts)
    wd = tmp_path / "w"
    assert pipeline.run(img, "happy", workdir=wd)["status"] != "needs_input"
    return wd


def test_exposure_does_not_shrink_the_motion(tmp_path):
    """exposure-driven-repair：不得以縮小動作來避免露出。後髮的露出超過門檻，但負責它的骨頭幅度沒有被縮小。"""
    wd = _striped_hair(tmp_path)
    q = load_json(wd / "quality" / "quality_report.json")
    assert any(a["kind"] == "exposure" and a["subject"] == "hair_back" for a in q["rounds"][0]["anomalies"])
    assert all("hair_back" not in bones for bones in q["tuning"].values())


def test_changed_animation_invalidates_the_repair(workcopy):
    """動畫改了：補圖的驗收失效，驗證不得回報通過，並指出要重算露出範圍。"""
    wd = workcopy("synth_b")
    ok = {c["check"]: c for c in validate(wd)["checks"]}["exposure_scope"]
    assert ok["status"] == "PASS"
    anims = load_json(wd / "animations.json")
    anims["happy"]["bones"]["hair_back"]["rotate"][1]["value"] = 55  # 後髮甩得更大，露出更多
    save_json(wd / "animations.json", anims)
    stale = {c["check"]: c for c in validate(wd)["checks"]}["exposure_scope"]
    assert stale["status"] == "FAIL" and "重算" in stale["detail"]


def test_expose_is_repeatable(workcopy):
    """重跑 expose 得到相同的圖層（從草稿重算，不是從已裁過的圖層再裁一次）。"""
    wd = workcopy("synth_b")
    first = (wd / "layers" / "hair_back.png").read_bytes()
    exposure.expose(wd)
    assert (wd / "layers" / "hair_back.png").read_bytes() == first


def test_bigger_motion_grows_the_ring(workcopy):
    wd = workcopy("synth_b")
    before = part(wd, "hair_back")["exposed"]["px"]
    anims = load_json(wd / "animations.json")
    for k in anims["happy"]["bones"]["hair_back"]["rotate"]:  # 後髮相對於頭甩得更大
        k["value"] = k.get("value", 0) * 3
    save_json(wd / "animations.json", anims)
    exposure.expose(wd)
    assert part(wd, "hair_back")["exposed"]["px"] > before


def test_a_ring_only_manual_layer_fails_when_the_motion_needs_more(workcopy):
    """人工只補了當時露出的那一圈；之後動作變大，露出的地方圖層沒有內容 → exposure_scope 不通過，指出是哪個部件。"""
    wd = workcopy("synth_b")
    e = part(wd, "hair_back")
    fixed = wd / "hair_fixed.png"
    Image.open(wd / e["file"]).save(fixed)  # 目前的圖層：看得見的像素＋一圈，當成美術交回來的圖
    from character_to_spine.image_processor import prepare
    prepare(wd, replace={"hair_back": fixed})
    assert pipeline.run(wd / "source_rgba.png", "happy", workdir=wd, resume=True)["status"] != "needs_input"
    ok = {c["check"]: c for c in validate(wd)["checks"]}["exposure_scope"]
    assert ok["status"] == "PASS" and part(wd, "hair_back")["status"] == "replaced"
    anims = load_json(wd / "animations.json")
    # 後髮往旁邊甩出 30px（圓形的頭髮繞著頭轉不會多露出什麼，所以用位移）
    anims["happy"]["bones"]["hair_back"]["translate"] = [{"x": 0, "y": 0}, {"time": 1.0, "x": 30, "y": 0}, {"time": 2.4, "x": 0, "y": 0}]
    save_json(wd / "animations.json", anims)
    exposure.expose(wd)
    bad = {c["check"]: c for c in validate(wd)["checks"]}["exposure_scope"]
    assert bad["status"] == "FAIL" and "hair_back" in bad["detail"] and "需要再補" in bad["detail"]
    assert np.array_equal(np.array(Image.open(wd / e["file"])), np.array(Image.open(fixed)))


def test_changing_the_skeleton_invalidates_the_repair(workcopy):
    """改了樞軸（骨頭位置），旋轉中心不同、露出範圍也不同：補圖驗收失效。"""
    wd = workcopy("synth_b")
    rig = load_json(wd / "rig.json")
    next(b for b in rig["bones"] if b["name"] == "head")["y"] += 12
    save_json(wd / "rig.json", rig)
    stale = {c["check"]: c for c in validate(wd)["checks"]}["exposure_scope"]
    assert stale["status"] == "FAIL" and "重算" in stale["detail"]


def test_refine_measures_on_layers_cut_for_the_full_motion(workcopy):
    """上一輪把動作縮小過、圖層也照縮小的動作裁了：再跑 refine 時先照完整幅度重算露出圈，動作不會因此被縮得更小。"""
    wd = workcopy("synth_b")
    save_json(wd / "tuning.json", {"happy": {"hair_back": 0.5}})
    build_animations(wd, "happy")
    exposure.expose(wd)  # 照縮小的動作裁
    small = part(wd, "hair_back")["exposed"]["px"]
    quality.refine(wd)
    assert part(wd, "hair_back")["exposed"]["px"] > small
    assert load_json(wd / "metadata.json")["exposure_scope"] == exposure.scope_fingerprint(wd)
    assert "hair_back" not in load_json(wd / "quality" / "quality_report.json")["tuning"].get("happy", {})


def test_resume_skips_expose_until_the_motion_changes(synth, tmp_path):
    """露出範圍跟著動畫走：同樣的動作續跑時跳過 expose，換了動作就重算。"""
    img = synth("synth_b")[0]
    wd = tmp_path / "w"
    pipeline.run(img, "happy", workdir=wd)
    again = pipeline.run(img, "happy", workdir=wd, resume=True)
    assert "expose" in again["skipped"] and "animate" in again["skipped"]
    changed = pipeline.run(img, "happy,walk", workdir=wd, resume=True)
    assert "expose" not in changed["skipped"] and "prepare" in changed["skipped"]
    hair = part(wd, "hair_back")
    assert set(hair["exposed"]["animations"]) == {"idle", "happy", "walk"}


def test_expose_refuses_to_write_layer_outside_project(workcopy):
    """metadata.json 的圖層路徑被改成指到專案外：expose 不寫出去（S-02），外面的檔案不變。"""
    import shutil
    from character_to_spine import C2SError
    wd = workcopy("synth_b")
    meta = load_json(wd / "metadata.json")
    e = next(e for e in meta["parts"] if e["name"] == "body")  # 被頭與手擋住：expose 會改寫它
    outside = wd.parent / "outside_head.png"
    shutil.copy2(wd / e["file"], outside)
    before = outside.read_bytes()
    e["file"] = "../outside_head.png"
    save_json(wd / "metadata.json", meta)
    with pytest.raises(C2SError):
        exposure.expose(wd)
    assert outside.read_bytes() == before
