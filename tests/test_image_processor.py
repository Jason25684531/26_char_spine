"""spec: image-processor"""
import hashlib
import json

import numpy as np
import pytest
from PIL import Image, ImageDraw

from character_to_spine import C2SError, load_json
from character_to_spine.analyzer import analyze
from character_to_spine.image_processor import MAX_AUTO_HIDDEN_RATIO, prepare


def meta_parts(wd):
    return {e["name"]: e for e in load_json(wd / "metadata.json")["parts"]}


def test_enclosed_region_owned_by_a_part_behind_is_only_warned(tmp_path):
    """spec（skill-v1-4-1-delivery-quality）ring-repair-fallbacks：臉上的眼睛被歸給後髮、身體上的鏤空孔露出腿，
    都列在 metadata 與 repair_tasks.md，但歸屬不變（幾何上分不出鏤空與歸屬錯誤）。"""
    from synthetic import make
    img, _ = make("synth_a", tmp_path / "src")
    masks = img.parent / "synth_a_masks"
    hair = Image.new("L", Image.open(img).size, 0)
    ImageDraw.Draw(hair).ellipse([80, 45, 220, 185], fill=255)
    hair.save(masks / "hair_back.png")
    head = Image.open(masks / "head.png")
    ImageDraw.Draw(head).ellipse([124, 109, 136, 121], fill=0)  # 左眼歸給後髮
    head.save(masks / "head.png")
    body, im = Image.open(masks / "body.png"), Image.open(img)
    for x, leg in ((120, (60, 80, 160)), (132, (60, 80, 160)), (164, (70, 90, 175)), (172, (70, 90, 175))):
        ImageDraw.Draw(body).rectangle([x, 288, x + 5, 293], fill=0)  # 身體下緣蓋在腿上的地方挖鏤空孔
        ImageDraw.Draw(im).rectangle([x, 288, x + 5, 293], fill=(*leg, 255))  # 孔裡看得到的是腿
    body.save(masks / "body.png")
    im.save(img)
    doc = json.loads(img.with_suffix(".parts.json").read_text(encoding="utf-8"))
    doc["parts"].append({"name": "hair_back", "z": 0, "mask": "synth_a_masks/hair_back.png", "parent": "head", "role": "hair"})
    img.with_suffix(".parts.json").write_text(json.dumps(doc), encoding="utf-8")
    wd = tmp_path / "w"
    analyze(img, wd)
    prepare(wd)
    found = {(r["part"], r["owner"]) for r in load_json(wd / "metadata.json")["enclosed_behind"]}
    assert found == {("head", "hair_back"), ("body", "leg_l"), ("body", "leg_r")}
    tasks = (wd / "repair_tasks.md").read_text(encoding="utf-8")
    assert "`head` 內" in tasks and "歸給 `hair_back`" in tasks and "`body` 內" in tasks
    eye, lace = np.s_[112:119, 127:134], np.s_[289:293, 121:125]
    assert (np.array(Image.open(wd / "masks" / "head.visible.png"))[eye] == 0).all()
    assert (np.array(Image.open(wd / "masks" / "hair_back.visible.png"))[eye] > 0).all()
    assert (np.array(Image.open(wd / "masks" / "leg_l.visible.png"))[lace] > 0).all()


@pytest.mark.parametrize("name", ["synth_a", "synth_b"])
def test_layer_positions_match_truth(built, synth, name):
    _, truth = synth(name)
    parts = meta_parts(built(name))
    for part, (x, y, w, h) in truth.items():
        e = parts[part]
        assert max(abs(e["x"] - x), abs(e["y"] - y), abs(e["w"] - w), abs(e["h"] - h)) <= 2, (part, e, truth[part])


@pytest.mark.parametrize("name", ["synth_a", "synth_b"])
def test_recompose_matches_source(built, name):
    assert load_json(built(name) / "metadata.json")["recompose_mae"] < 0.02


def test_stray_pixels_do_not_move_origin(synth, built, tmp_path):
    img, _ = synth("synth_a")
    noisy = tmp_path / "synth_a.png"
    im = Image.open(img)
    ImageDraw.Draw(im).ellipse([5, 5, 40, 40], fill=(255, 200, 0, 255))  # 散落的特效
    im.save(noisy)
    (tmp_path / "synth_a.parts.json").write_text(
        img.with_suffix(".parts.json").read_text(encoding="utf-8").replace('"synth_a_masks/', f'"{(img.parent / "synth_a_masks").as_posix()}/'),
        encoding="utf-8")
    analyze(noisy, tmp_path / "w")
    prepare(tmp_path / "w")
    clean, dirty = load_json(built("synth_a") / "metadata.json"), load_json(tmp_path / "w" / "metadata.json")
    assert dirty["origin"] == clean["origin"] and dirty["bbox"] == clean["bbox"]
    assert dirty["unassigned_ratio"] > 0
    for e in dirty["parts"]:
        if e["name"] == "fx":  # 特效收進 fx 圖層，不屬於任何角色部件
            continue
        layer = np.array(Image.open(tmp_path / "w" / e["file"]))
        assert e["x"] > 40 or e["y"] > 40 or layer[..., 3].max() == 0
    fx = next(e for e in dirty["parts"] if e["name"] == "fx")
    assert (fx["x"], fx["y"]) == (5, 5) and fx["role"] == "effect"


def test_small_occlusion_auto_repaired(built, synth):
    wd = built("synth_b")
    body = meta_parts(wd)["body"]
    assert body["status"] == "auto_repaired" and 0 < body["hidden_ratio"] <= MAX_AUTO_HIDDEN_RATIO
    ax, ay, aw, ah = synth("synth_b")[1]["arm_l"]
    # arm_l 蓋住 body 左緣：那裡的 body 圖層要有不透明的填補像素
    layer = np.array(Image.open(wd / body["file"]))
    assert layer[ay + ah // 2 - body["y"], ax + aw - 1 - body["x"], 3] == 255


def test_large_occlusion_is_a_draft_until_the_exposed_ring_is_judged(tmp_path, synth, built):
    """v1.4.0：被遮超過 35% 不再直接列人工。切圖後是不可靠的草稿；跑完流程後看動畫露出的那一圈補得好不好。"""
    wd = tmp_path / "w"
    analyze(synth("synth_b")[0], wd)
    prepare(wd)
    hair = meta_parts(wd)["hair_back"]
    assert hair["status"] == "auto_repaired" and hair["repair_reliable"] is False and hair["hidden_ratio"] > MAX_AUTO_HIDDEN_RATIO
    assert (wd / hair["file"]).exists()
    done = meta_parts(built("synth_b"))["hair_back"]
    assert done["status"] == "auto_repaired" and done["exposed"]["reliable"] is True
    assert load_json(built("synth_b") / "missing_parts.json")["needs_manual"] == []
    tasks = (built("synth_b") / "repair_tasks.md").read_text(encoding="utf-8")
    assert "只保留動畫會露出的一圈" in tasks and "換動作要重算" in tasks


def test_fully_hidden_part(synth, tmp_path):
    img, _ = synth("synth_a")
    doc = json.loads(img.with_suffix(".parts.json").read_text(encoding="utf-8"))
    for p in doc["parts"]:
        p["mask"] = str(img.parent / p["mask"])
    doc["parts"].append({"name": "badge", "polygon": [[130, 220], [170, 220], [170, 260], [130, 260]], "z": 2.5})
    path = tmp_path / "p.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    analyze(img, tmp_path / "w", parts_path=path)
    r = prepare(tmp_path / "w")
    badge = meta_parts(tmp_path / "w")["badge"]
    assert badge["status"] == "needs_manual" and "file" not in badge and "badge" in r["needs_manual"]
    assert not (tmp_path / "w" / "layers" / "badge.png").exists()
    assert "整張重畫" in (tmp_path / "w" / "repair_tasks.md").read_text(encoding="utf-8")


def test_layer_preview(built):
    wd = built("synth_b")
    assert Image.open(wd / "layer_preview.png").size == (420 * 3 + 20, 360)


def _hashes(wd):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (wd / "layers").glob("*.png")}


def test_only_one_part(workcopy):
    wd = workcopy("synth_b")
    prepare(wd)  # 回到切圖後的狀態（跑完整流程後，圖層已被 expose 裁成露出圈）
    before = _hashes(wd)
    mtimes = {p.name: p.stat().st_mtime_ns for p in (wd / "layers").glob("*.png")}
    r = prepare(wd, only="head")
    assert r["written"] == ["head"]
    assert _hashes(wd) == before
    assert all(p.stat().st_mtime_ns == mtimes[p.name] for p in (wd / "layers").glob("*.png") if p.name != "head.png")
    assert len(meta_parts(wd)) == 8


def test_partial_rerun_equals_full(workcopy):
    """改了一個部件，被它遮住的其他部件也要跟著重算（審查發現：舊版會沿用過期的結果）。"""
    wd = workcopy("synth_b")
    doc = load_json(wd / "parts.json")
    for p in doc["parts"]:
        if p["name"] == "arm_l":
            p["polygon"] = [[110, 195], [130, 195], [130, 265], [110, 265]]  # 手臂縮小，不再蓋住身體
    (wd / "parts.json").write_text(json.dumps(doc), encoding="utf-8")
    r = prepare(wd, only="arm_l")
    assert "body" in r["written"] and meta_parts(wd)["body"]["hidden_ratio"] < 0.1


def test_replace_canvas_size_and_persist(workcopy, tmp_path):
    wd = workcopy("synth_a")
    fixed = tmp_path / "fixed.png"
    canvas = Image.new("RGBA", (300, 420), (0, 0, 0, 0))
    ImageDraw.Draw(canvas).rectangle([60, 170, 112, 290], fill=(0, 255, 0, 255))
    canvas.save(fixed)
    prepare(wd, replace={"arm_l": fixed})
    e = meta_parts(wd)["arm_l"]
    assert e["status"] == "replaced" and (e["x"], e["y"], e["w"], e["h"]) == (60, 170, 53, 121)
    prepare(wd)  # 重跑仍保留
    e = meta_parts(wd)["arm_l"]
    assert e["status"] == "replaced"
    assert tuple(np.array(Image.open(wd / e["file"]))[5, 5]) == (0, 255, 0, 255)


def test_replace_layer_size(workcopy, tmp_path):
    wd = workcopy("synth_a")
    e = meta_parts(wd)["head"]
    fixed = tmp_path / "head.png"
    Image.new("RGBA", (e["w"], e["h"]), (9, 9, 9, 255)).save(fixed)
    prepare(wd, replace={"head": fixed})
    e2 = meta_parts(wd)["head"]
    assert e2["status"] == "replaced" and (e2["x"], e2["y"]) == (e["x"], e["y"])


def test_replace_wrong_size(workcopy, tmp_path):
    wd = workcopy("synth_a")
    before = (wd / "layers" / "head.png").read_bytes()
    bad = tmp_path / "bad.png"
    Image.new("RGBA", (7, 7), (9, 9, 9, 255)).save(bad)
    with pytest.raises(C2SError, match="300x420"):
        prepare(wd, replace={"head": bad})
    assert (wd / "layers" / "head.png").read_bytes() == before
    prepare(wd)  # 錯誤的替換圖不能殘留下來害之後每次都失敗
    assert meta_parts(wd)["head"]["status"] == "ok"


def test_removed_part_leaves_no_stale_layer(workcopy):
    wd = workcopy("synth_b")
    doc = load_json(wd / "parts.json")
    doc["parts"] = [p for p in doc["parts"] if p["name"] != "flag"]
    (wd / "parts.json").write_text(json.dumps(doc), encoding="utf-8")
    prepare(wd)
    assert not (wd / "layers" / "flag.png").exists()


def test_replace_with_non_image(workcopy, tmp_path):
    wd = workcopy("synth_a")
    bad = tmp_path / "notes.png"
    bad.write_text("not an image", encoding="utf-8")
    with pytest.raises(C2SError, match="不是可讀取的圖片"):
        prepare(wd, replace={"head": bad})
    assert not (wd / "overrides" / "head.png").exists()


def test_ground_shadow_keeps_only_shadow_pixels(tmp_path):
    """影子多邊形多畫到腳尖（腿的多邊形沒畫到）：那些不像影子的像素要歸給腿，否則跳起時腳尖會留在地上。"""
    from synthetic import make_custom, rect
    leg = (60, 80, 160)
    img = make_custom(tmp_path, "g", (300, 420), [
        ("shadow", [[80, 378], [220, 378], [220, 402], [80, 402]], (110, 110, 110), 0, {"role": "ground"}),
        ("leg_l", rect(115, 280, 143, 390), leg, 1, {}), ("leg_r", rect(157, 280, 185, 390), leg, 2, {}),
        ("body", rect(105, 175, 195, 300), (220, 80, 80), 3, {}), ("head", rect(100, 60, 200, 180), (250, 220, 190), 4, {}),
        ("arm_l", rect(72, 180, 110, 280), (235, 185, 145), 5, {}), ("arm_r", rect(190, 180, 228, 280), (240, 195, 155), 6, {})])
    doc = json.loads(img.with_suffix(".parts.json").read_text(encoding="utf-8"))
    for p in doc["parts"]:
        if p["name"].startswith("leg_"):
            p["polygon"] = [[x, min(y, 375)] for x, y in p["polygon"]]  # 腳尖 376–390 只落在影子的多邊形裡
    img.with_suffix(".parts.json").write_text(json.dumps(doc), encoding="utf-8")
    wd = tmp_path / "w"
    analyze(img, wd)
    prepare(wd)
    meta = {e["name"]: e for e in load_json(wd / "metadata.json")["parts"]}
    shadow = np.array(Image.open(wd / "layers" / "shadow.png").convert("RGBA")).astype(int)
    leg_like = (shadow[..., 3] > 0) & (np.abs(shadow[..., :3] - leg).sum(axis=2) < 30)
    assert leg_like.sum() == 0
    assert meta["leg_l"]["y"] + meta["leg_l"]["h"] >= 390  # 腳尖回到腿的圖層


def test_ground_shadow_behind_feet_stays_shadow(tmp_path):
    """影子被腳擋住的區域用影子本身的顏色與透明度平塗，不能補成不透明的腳形色塊（跳起時會留在地上）。"""
    from synthetic import make_custom, rect
    img = make_custom(tmp_path, "s", (300, 420), [
        ("shadow", [[80, 372], [220, 372], [220, 402], [80, 402]], (40, 40, 40), 0, {"role": "ground"}),
        ("leg_l", rect(115, 280, 143, 390), (150, 90, 40), 1, {}), ("leg_r", rect(157, 280, 185, 390), (150, 90, 40), 2, {}),
        ("body", rect(105, 175, 195, 300), (220, 80, 80), 3, {}), ("head", rect(100, 60, 200, 180), (250, 220, 190), 4, {}),
        ("arm_l", rect(72, 180, 110, 280), (235, 185, 145), 5, {}), ("arm_r", rect(190, 180, 228, 280), (240, 195, 155), 6, {})])
    rgba = np.array(Image.open(img).convert("RGBA"))
    shadow_px = (np.abs(rgba[..., :3].astype(int) - 40).sum(axis=2) < 5)
    rgba[shadow_px, 3] = 80  # 半透明的深色影子
    Image.fromarray(rgba).save(img)
    wd = tmp_path / "w"
    analyze(img, wd)
    prepare(wd)
    e = next(p for p in load_json(wd / "metadata.json")["parts"] if p["name"] == "shadow")
    layer = np.array(Image.open(wd / "layers" / "shadow.png").convert("RGBA")).astype(int)
    filled = np.array(Image.open(wd / "repair_masks" / "shadow.png")) > 127
    assert filled.any() and e["status"] == "auto_repaired"
    assert np.abs(layer[filled] - [40, 40, 40, 80]).max() <= 2



def test_effects_edges_and_mixed_cuts_settle_by_pixels(tmp_path):
    """多邊形是目測的：貼著部件的細邊（髮絲）併入部件；遠離角色的特效收進 fx 圖層而不是消失；
    與角色不相連、又被部件邊界切開的獨立區塊（多邊形順手包到的金幣）移出部件。"""
    from synthetic import make_custom
    r = lambda x0, y0, x1, y1: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    img = make_custom(tmp_path, "fxc", (300, 420), [
        ("leg_l", r(115, 280, 143, 390), (60, 80, 160), 1, {}),
        ("leg_r", r(157, 280, 185, 390), (70, 90, 175), 2, {}),
        ("body", r(105, 175, 195, 300), (220, 80, 80), 3, {}),
        ("head", r(100, 60, 200, 178), (250, 220, 190), 4, {}),
        ("arm_l", r(72, 180, 110, 280), (235, 185, 145), 5, {}),
        ("arm_r", r(190, 180, 228, 280), (240, 195, 155), 6, {}),
    ])
    doc = json.loads(img.with_suffix(".parts.json").read_text(encoding="utf-8"))
    body = next(p for p in doc["parts"] if p["name"] == "body")
    body["polygon"] = [[105, 175], [195, 175], [195, 290], [212, 290], [212, 312], [195, 312], [195, 300], [105, 300]]
    img.with_suffix(".parts.json").write_text(json.dumps(doc), encoding="utf-8")
    im = Image.open(img)
    d = ImageDraw.Draw(im)
    d.rectangle([148, 50, 151, 59], fill=(40, 20, 10, 255))   # 髮絲：貼著頭頂、在 head 多邊形外
    d.ellipse([5, 5, 30, 30], fill=(255, 210, 0, 255))        # 遠處的特效
    d.ellipse([200, 300, 224, 320], fill=(255, 210, 0, 255))  # 金幣：一半在 body 多邊形內，與角色不相連
    im.save(img)
    analyze(img, tmp_path / "w")
    prepare(tmp_path / "w")
    meta = load_json(tmp_path / "w" / "metadata.json")
    parts = {e["name"]: e for e in meta["parts"]}
    def canvas(name):
        m = np.zeros((420, 300), bool)
        a = np.array(Image.open(tmp_path / "w" / parts[name]["file"]))[..., 3] > 0
        m[parts[name]["y"]:parts[name]["y"] + a.shape[0], parts[name]["x"]:parts[name]["x"] + a.shape[1]] = a
        return m
    assert canvas("head")[50:60, 148:152].all(), "髮絲併入 head"
    assert not canvas("body")[300:312, 200:212].any(), "金幣移出 body"
    fx = canvas("fx")
    assert fx[17, 17] and fx[310, 212], "特效與金幣都留在 fx 圖層"
    assert not fx[55, 149], "髮絲不是特效"
    assert meta["recompose_mae"] < 0.01, "重組後與原圖一致：沒有任何前景消失"


def _figure(tmp_path, name):
    from synthetic import make_custom
    r = lambda x0, y0, x1, y1: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    return make_custom(tmp_path, name, (300, 420), [
        ("leg_l", r(115, 280, 143, 390), (60, 80, 160), 1, {}),
        ("leg_r", r(157, 280, 185, 390), (70, 90, 175), 2, {}),
        ("body", r(105, 175, 195, 300), (220, 80, 80), 3, {}),
        ("head", r(100, 60, 200, 178), (250, 220, 190), 4, {}),
        ("arm_l", r(72, 180, 110, 280), (235, 185, 145), 5, {}),
        ("arm_r", r(190, 180, 228, 280), (240, 195, 155), 6, {}),
    ])


def test_hair_coloured_piece_of_the_head_cut_off_by_bangs_goes_to_the_hair(tmp_path):
    """spec（v152v2-art-layer-quality）：頭的多邊形頂端多包了一段頭髮，被瀏海隔開而與臉不相連：整段歸頭髮，各圖層重組仍與原圖一致。"""
    from synthetic import make_custom
    r = lambda x0, y0, x1, y1: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    hair = (70, 40, 20)
    img = make_custom(tmp_path, "bangs", (300, 420), [
        ("leg_l", r(115, 280, 143, 390), (60, 80, 160), 1, {}),
        ("leg_r", r(157, 280, 185, 390), (70, 90, 175), 2, {}),
        ("body", r(105, 175, 195, 300), (220, 80, 80), 3, {}),
        ("head", r(100, 60, 200, 178), (250, 220, 190), 4, {}),
        ("arm_l", r(72, 180, 110, 280), (235, 185, 145), 5, {}),
        ("arm_r", r(190, 180, 228, 280), (240, 195, 155), 6, {}),
        ("hair", r(95, 82, 205, 96), hair, 7, {"role": "hair", "parent": "head"}),
    ])
    im = Image.open(img)
    ImageDraw.Draw(im).rectangle([100, 60, 200, 81], fill=(*hair, 255))  # 頭頂那段是頭髮
    im.save(img)
    wd = tmp_path / "w"
    analyze(img, wd)
    prepare(wd)
    meta = load_json(wd / "metadata.json")
    parts = {e["name"]: e for e in meta["parts"]}

    def canvas(name):
        m = np.zeros((420, 300), bool)
        a = np.array(Image.open(wd / parts[name]["file"]))[..., 3] > 0
        m[parts[name]["y"]:parts[name]["y"] + a.shape[0], parts[name]["x"]:parts[name]["x"] + a.shape[1]] = a
        return m
    top = np.s_[62:80, 103:198]
    assert canvas("hair")[top].all() and not canvas("head")[top].any()
    assert meta["recompose_mae"] < 0.01


def test_effects_without_visible_content_make_no_layer_or_slot(tmp_path):
    """spec（v152v2-art-layer-quality）layer-cleanliness：特效框裡只有兩個幾乎看不見的像素時，不產生 fx 圖層，也沒有插槽。"""
    from character_to_spine.animation_builder import build_animations
    from character_to_spine.rig_builder import build_rig
    from character_to_spine.spine_exporter import build_skeleton
    img = _figure(tmp_path, "faint")
    im = np.array(Image.open(img))
    im[10, 10:12] = (255, 255, 255, 9)  # 遠離角色、alpha 約 9 的兩個像素
    Image.fromarray(im).save(img)
    wd = tmp_path / "w"
    analyze(img, wd)
    prepare(wd)
    assert "fx" not in meta_parts(wd) and not (wd / "layers" / "fx.png").exists()
    build_rig(wd)
    build_animations(wd, "idle")
    assert "fx" not in {s["name"] for s in build_skeleton(wd)["slots"]}


@pytest.mark.parametrize("op", ["replace", "resplit"])
def test_partial_operation_leaves_an_existing_empty_effect_consistent(tmp_path, monkeypatch, op):
    """舊版留下的空 fx：替換或重拆另一個部件時，fx 的圖層檔、metadata 與骨架插槽維持原狀、三者一致。"""
    from character_to_spine import cleanliness
    from character_to_spine.animation_builder import build_animations
    from character_to_spine.exposure import expose
    from character_to_spine.image_processor import _only_these
    from character_to_spine.imagegen import _layer_canvas
    from character_to_spine.rig_builder import build_rig
    img, wd = _figure(tmp_path, "old"), tmp_path / "w"
    im = np.array(Image.open(img))
    im[10, 10:70:10] = (255, 255, 255, 10)
    Image.fromarray(im).save(img)
    analyze(img, wd)
    with monkeypatch.context() as m:
        m.setattr(cleanliness, "empty", lambda alpha: False)  # 舊版不移除空的 fx
        prepare(wd)
    build_rig(wd)
    build_animations(wd, "happy")
    expose(wd)
    assert (wd / "layers" / "fx.png").exists()
    if op == "replace":
        Image.fromarray(_layer_canvas(wd, "arm_l")).save(tmp_path / "arm_l.png")
        prepare(wd, replace={"arm_l": tmp_path / "arm_l.png"})
    else:
        with _only_these(wd, {"arm_l"}):
            prepare(wd, only="arm_l")
    has = [(wd / "layers" / "fx.png").exists(), "fx" in meta_parts(wd), "fx" in {s["name"] for s in load_json(wd / "rig.json")["slots"]}]
    assert has == [True, True, True]


def test_effect_left_with_only_dust_is_removed_from_an_existing_project(tmp_path):
    """特效框裡六個互不相連、幾乎看不見的點：去掉碎屑後只剩一點。既有專案帶著 fx 時，重新生成後
    圖層檔、metadata、插槽與匯出檔都不再有它。"""
    from character_to_spine.animation_builder import build_animations
    from character_to_spine.rig_builder import build_rig
    from character_to_spine.spine_exporter import export

    def build(im):
        Image.fromarray(im).save(img)
        analyze(img, wd)
        prepare(wd)
        build_rig(wd)
        build_animations(wd, "idle")
        export(wd, spine_exe=str(tmp_path / "NoSuchSpine.com"))

    img, wd = _figure(tmp_path, "dust"), tmp_path / "w"
    faint = np.array(Image.open(img))
    faint[10, 10:70:10] = (255, 255, 255, 10)
    first = faint.copy()
    first[20:40, 10:30] = (255, 255, 255, 255)  # 第一次有看得見的特效：既有專案帶著 fx
    build(first)
    assert (wd / "layers" / "fx.png").exists()
    build(faint)
    skeleton = load_json(wd / "spine" / "character.json")
    assert not (wd / "layers" / "fx.png").exists() and "fx" not in meta_parts(wd)
    assert "fx" not in {s["name"] for s in skeleton["slots"]} and not (wd / "spine" / "images" / "fx.png").exists()
