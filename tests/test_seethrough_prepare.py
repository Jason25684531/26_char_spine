"""spec: layer-conversion、prepare-engine-selection（以假的 See-through 圖層測試 Prepare 整合；不是真實模型）"""
import json
import shutil

import numpy as np
import pytest
from PIL import Image, ImageDraw

from character_to_spine import gen_repair, load_json, save_json
from character_to_spine.analyzer import analyze
from character_to_spine.image_processor import prepare
from synthetic import circle, make_custom, rect

SIZE = (200, 200)
BODY = rect(60, 60, 140, 190)
GUITAR = rect(50, 90, 150, 170)  # 蓋住身體 80x80／80x130 ≈ 61%：原有引擎只能列人工
PARTS = [
    ("body", BODY, "stripes", 1, {}),
    ("head", circle(100, 35, 28), (250, 215, 180), 2, {}),
    ("arm_l", rect(30, 70, 62, 150), (240, 200, 170), 3, {}),
    ("arm_r", rect(138, 70, 170, 150), (235, 195, 160), 4, {}),
    ("guitar", GUITAR, (150, 90, 40), 5, {"role": "prop"}),
]


def _layer(poly, fill):
    img = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    mask = Image.new("L", SIZE, 0)
    ImageDraw.Draw(mask).polygon([tuple(p) for p in poly], fill=255)
    img.paste(fill, (0, 0), mask)
    return img


def _stripes(dark=20, light=240):
    fill = Image.new("RGBA", SIZE)
    d = ImageDraw.Draw(fill)
    for x in range(0, SIZE[0], 6):
        d.rectangle([x, 0, x + 2, SIZE[1]], fill=(dark, dark, dark, 255))
        d.rectangle([x + 3, 0, x + 5, SIZE[1]], fill=(light, light, light, 255))
    return fill


@pytest.fixture
def scene(tmp_path):
    img = make_custom(tmp_path, "g", SIZE, PARTS)
    doc = json.loads(img.with_suffix(".parts.json").read_text(encoding="utf-8"))
    doc["preset"] = "humanoid-bust"
    img.with_suffix(".parts.json").write_text(json.dumps(doc), encoding="utf-8")
    layers = tmp_path / "st"
    layers.mkdir()
    _layer(BODY, _stripes(22, 238)).save(layers / "topwear.png")  # 完整的身體，包含吉他後面（模型重畫，顏色差一點）
    _layer(GUITAR, Image.new("RGBA", SIZE, (150, 90, 40, 255))).save(layers / "objects.png")
    _layer(circle(100, 35, 28), Image.new("RGBA", SIZE, (250, 215, 180, 255))).save(layers / "face.png")
    wd = tmp_path / "w"
    analyze(img, wd)
    a = load_json(wd / "analysis.json")
    a["seethrough"] = {"status": "ok", "dir": str(layers), "config": {"name": "fake", "resolution": 200}}
    save_json(wd / "analysis.json", a)
    return img, wd


def _status(wd):
    return {e["name"]: e["status"] for e in load_json(wd / "metadata.json")["parts"]}


def _draft(wd, name):
    e = next(e for e in load_json(wd / "metadata.json")["parts"] if e["name"] == name)
    return e["status"] == "auto_repaired" and e["repair_reliable"] is False and e["hidden_ratio"] > 0.35


def _canvas(wd, name):
    e = next(e for e in load_json(wd / "metadata.json")["parts"] if e["name"] == name)
    out = np.zeros((SIZE[1], SIZE[0], 4), np.uint8)
    out[e["y"]:e["y"] + e["h"], e["x"]:e["x"] + e["w"]] = np.array(Image.open(wd / e["file"]))
    return out


def test_legacy_engine_lists_occluded_body_as_manual(scene):
    _, wd = scene
    prepare(wd, engine="legacy")
    assert _draft(wd, "body")  # 被遮超過 35%：整塊補的只是草稿，之後由 expose 裁成露出圈再判定
    assert "seethrough" not in load_json(wd / "metadata.json")


def test_auto_repairs_from_layers_and_keeps_visible_pixels(scene):
    img, wd = scene
    prepare(wd)
    assert _status(wd)["body"] == "st_repaired"
    src = np.array(Image.open(wd / "source_rgba.png"))
    body = _canvas(wd, "body")
    vis = np.zeros(SIZE[::-1], bool)
    vis[64:90, 64:136] = True  # 吉他上方看得見的身體
    assert (body[vis] == src[vis]).all()
    hid = (slice(100, 160), slice(70, 130))
    want = np.array(_stripes())[hid]
    assert np.abs(body[hid][..., :3].astype(int) - want[..., :3]).mean() < 8  # 補出來的是條紋，不是吉他
    att = load_json(img.with_name("g.overrides") / "provenance.json")["parts"]["body"]["attempts"][-1]
    assert att["source"] == "seethrough" and att["raw_source"] is None and "topwear" in att["prompt"]
    assert (wd / "visual_review" / "body.png").exists()


def test_legacy_after_auto_still_equals_v121(scene):
    _, wd = scene
    prepare(wd, engine="legacy")
    before = {p.name: p.read_bytes() for p in (wd / "layers").glob("*.png")}
    prepare(wd)  # auto 採用了 See-through 的身體
    assert _status(wd)["body"] == "st_repaired"
    prepare(wd, engine="legacy")
    assert _draft(wd, "body")
    assert {p.name: p.read_bytes() for p in (wd / "layers").glob("*.png")} == before


def test_unreviewed_seethrough_repair_is_not_a_pass(scene):
    from character_to_spine.animation_builder import build_animations
    from character_to_spine.quality import refine
    from character_to_spine.rig_builder import build_rig
    from character_to_spine.validator import validate
    _, wd = scene
    prepare(wd)
    build_rig(wd)
    build_animations(wd, "happy")
    refine(wd, "happy")
    report = validate(wd)
    checks = {c["check"]: c for c in load_json(wd / "validation_report.json")["checks"]}
    assert checks["visual_review"]["status"] == "NOT_TESTED" and "body" in checks["visual_review"]["detail"]
    assert report["status"] != "PASS"


def test_visual_fail_is_not_revived_by_the_next_prepare(scene):
    _, wd = scene
    prepare(wd)
    gen_repair.review(wd, "body", "fail", "吉他的邊緣殘留在身體上", "test")
    prepare(wd)
    assert _status(wd)["body"] != "st_repaired"


def test_manual_override_wins(scene):
    img, wd = scene
    prepare(wd, engine="legacy")
    manual = _canvas(wd, "body")
    manual[..., :3] = (10, 200, 10)
    manual[..., 3] = np.where(manual[..., 3] > 0, 255, 0)
    path = wd / "manual_body.png"
    Image.fromarray(manual).save(path)
    prepare(wd, replace={"body": path}, engine="legacy")
    prepare(wd, engine="seethrough")
    assert _status(wd)["body"] == "replaced"


def test_single_part_redo_leaves_other_layers_untouched(scene):
    img, wd = scene
    prepare(wd)
    before = {p.name: p.read_bytes() for p in (wd / "layers").glob("*.png")}
    gen_repair.review(wd, "body", "fail", "假設美術判定不通過", "test")  # 撤回 body，只重做這一個部件
    prepare(wd, only="body", engine="seethrough")
    after = {p.name: p.read_bytes() for p in (wd / "layers").glob("*.png")}
    assert after["body.png"] != before["body.png"]
    assert all(after[n] == before[n] for n in before if n != "body.png")


def _finished(wd):
    """做到已完成的專案（裁過露出圈），回傳 (其他部件的圖層雜湊, See-through 候選紀錄) 的讀取函式。"""
    from character_to_spine.animation_builder import build_animations
    from character_to_spine.exposure import expose
    from character_to_spine.rig_builder import build_rig
    prepare(wd)
    build_rig(wd)
    build_animations(wd, "happy")
    expose(wd)
    return lambda: ({p.name: p.read_bytes() for p in (wd / "layers").glob("*.png") if p.stem != "arm_l"},
                    {n: r for n, r in load_json(wd / "metadata.json")["seethrough"]["parts"].items() if n != "arm_l"})


def test_replace_on_a_finished_project_does_not_refuse_the_other_parts(scene, monkeypatch):
    """spec partial-repair-isolation：替換一個部件時不重做其他部件的候選融合，它們的圖層與補圖來源紀錄不變。"""
    from character_to_spine.image_processor import finished
    _, wd = scene
    others = _finished(wd)
    before = others()
    assert finished(wd) and "body" in before[1]
    arm = _canvas(wd, "arm_l")
    arm[..., :3] = np.where(arm[..., 3:] > 0, (10, 200, 10), arm[..., :3])
    Image.fromarray(arm).save(wd / "manual_arm.png")
    calls = []
    real = gen_repair.fuse
    monkeypatch.setattr(gen_repair, "fuse", lambda *a: calls.append(1) or real(*a))
    prepare(wd, replace={"arm_l": wd / "manual_arm.png"})
    assert calls == [] and others() == before
    assert _status(wd)["arm_l"] == "replaced"


def test_single_part_resplit_keeps_the_other_parts_candidate_records(scene):
    """APP 的重新拆圖（only＋_only_these）：其他部件的 See-through 候選紀錄不能從 metadata 消失，否則露出圈補圖與純度檢查找不到候選。"""
    from character_to_spine.image_processor import _only_these
    _, wd = scene
    others = _finished(wd)
    before = others()
    with _only_these(wd, {"arm_l"}):
        prepare(wd, only="arm_l")
    assert others()[1] == before[1]


def test_engine_seethrough_without_result_is_an_error(tmp_path):
    img = make_custom(tmp_path, "g", SIZE, PARTS)
    wd = tmp_path / "w"
    analyze(img, wd)
    from character_to_spine import C2SError
    with pytest.raises(C2SError, match="See-through"):
        prepare(wd, engine="seethrough")


def test_review_follows_the_fused_layer_not_the_polygon(scene):
    """新路徑（像素歸屬）：部件範圍由圖層證據決定，只改多邊形、融合出來的圖層沒變，判定沿用。"""
    _, wd = scene
    prepare(wd)
    gen_repair.review(wd, "body", "pass", "條紋接得上，沒有吉他殘留", "test")
    doc = load_json(wd / "parts.json")
    b = next(p for p in doc["parts"] if p["name"] == "body")
    before = (wd / "layers" / "body.png").read_bytes()
    b["polygon"] = rect(60, 60, 140, 150)
    save_json(wd / "parts.json", doc)
    prepare(wd)
    body = next(e for e in load_json(wd / "metadata.json")["parts"] if e["name"] == "body")
    if (wd / "layers" / "body.png").read_bytes() == before:
        assert body["status"] == "st_repaired" and body["review"]["verdict"] == "pass"
    else:
        assert body.get("review") is None


def test_failed_local_attempts_never_make_a_part_worse_than_legacy(tmp_path):
    """See-through 的候選圖都不通過時，部件維持原有引擎的狀態（不會因為「次數用盡」變成需人工）。"""
    parts = [("body", BODY, (80, 120, 200), 1, {}), ("head", circle(100, 35, 28), (250, 215, 180), 2, {}),
             ("arm_l", rect(30, 70, 62, 150), (240, 200, 170), 3, {}), ("arm_r", rect(138, 70, 170, 150), (235, 195, 160), 4, {}),
             ("badge", rect(80, 90, 120, 120), (150, 90, 40), 5, {})]  # 單色身體上的小徽章：原有引擎可以自動填補
    img = make_custom(tmp_path, "s", SIZE, parts)
    doc = json.loads(img.with_suffix(".parts.json").read_text(encoding="utf-8"))
    doc["preset"] = "humanoid-bust"
    img.with_suffix(".parts.json").write_text(json.dumps(doc), encoding="utf-8")
    layers = tmp_path / "st"
    layers.mkdir()
    for i in range(4):  # 每次都是不同的、不能用的候選：看得見的地方相符（會被挑中），被遮住的地方沒有內容（覆蓋率不足）
        cand = _layer(BODY, Image.new("RGBA", SIZE, (80 + i, 120, 200, 255)))
        ImageDraw.Draw(cand).rectangle([62, 70, 138, 150], fill=(0, 0, 0, 0))
        cand.save(layers / "topwear.png")
        if i == 0:
            wd = tmp_path / "w"
            analyze(img, wd)
            a = load_json(wd / "analysis.json")
            a["seethrough"] = {"status": "ok", "dir": str(layers), "config": {"name": "fake", "resolution": 200}}
            save_json(wd / "analysis.json", a)
            prepare(wd, engine="legacy")
            legacy = _status(wd)["body"]
        prepare(wd, engine="seethrough")
        assert _status(wd)["body"] == legacy
    assert load_json(wd / "metadata.json")["seethrough"]["parts"]["body"]["result"] != "pass"


def test_fallback_keeps_edge_pixels_outside_the_polygon(scene, monkeypatch):
    """沒採用圖層候選、退回 v1.2.1 範圍時，零碎邊緣歸屬（多邊形外貼著部件的像素）不能被蓋掉，否則邊緣從圖層消失。"""
    from character_to_spine import image_processor
    monkeypatch.setattr(image_processor, "refine_masks", lambda rgba, parts, masks: {})  # 不貼齊：讓多邊形外留下邊緣像素
    _, wd = scene
    doc = load_json(wd / "parts.json")
    arm = next(p for p in doc["parts"] if p["name"] == "arm_r")
    arm["polygon"] = rect(138, 70, 166, 150)  # 多邊形比手臂窄 4px（外側，不和其他部件重疊）
    save_json(wd / "parts.json", doc)
    prepare(wd)
    meta = load_json(wd / "metadata.json")
    assert meta["unassigned_ratio"] == 0
    src = np.array(Image.open(wd / "source_rgba.png"))
    union = np.zeros(src.shape[:2], bool)
    for e in meta["parts"]:
        union |= _canvas(wd, e["name"])[..., 3] > 0
    assert union[src[..., 3] > 8].all()  # 沒有任何前景像素從所有圖層中消失
    assert (_canvas(wd, "arm_r")[70:150, 166:170, 3] > 0).all()  # 外側邊緣仍在手臂圖層上


def test_cloud_import_uses_the_region_shown_in_its_input(scene, monkeypatch, tmp_path):
    from character_to_spine import image_processor
    from character_to_spine.fusion import MARKER

    img, wd = scene
    layer = _layer(BODY, _stripes(22, 238))
    ImageDraw.Draw(layer).rectangle((60, 93, 140, 165), fill=(0, 0, 0, 0))
    layer.save(tmp_path / "st" / "topwear.png")
    monkeypatch.setattr(image_processor, "_seethrough_repairs", lambda *args: None)
    prepare(wd)
    gen_repair.grant_consent(wd)
    request = gen_repair.begin(wd, "body", "完整身體", "mask-local")
    marked = np.array(Image.open(request["input"]))
    hidden = (marked[..., :3] == MARKER).all(axis=-1)
    x0, y0, x1, y1 = load_json(wd / "gen_inputs" / "body_local.json")["box"]
    assert hidden.sum() > 4000

    path = tmp_path / "output.png"
    truth = _layer(BODY, _stripes(22, 238)).crop((x0, y0, x1, y1))
    truth.resize((truth.width * 2, truth.height * 2), Image.NEAREST).save(path)
    prepare(wd, generated=("body", path, None))

    record = gen_repair.load_provenance(img.with_name("g.overrides"))["parts"]["body"]
    attempt = record["attempts"][0]
    assert attempt["metrics"]["hidden_px"] == hidden.sum()
    assert (np.array(Image.open(request["input"])) == marked).all()
    assert _status(wd)["body"] == "ai_repaired"


def test_reference_that_does_not_align_leaves_no_trace(scene, tmp_path):
    """參考圖對不上：不算一次嘗試，也不能重開補圖次數（雲端生成的上限不能被悄悄重設）。"""
    _, wd = scene
    prepare(wd)
    ref = tmp_path / "ref"
    (ref / "masks").mkdir(parents=True)
    Image.new("RGBA", SIZE, (9, 9, 9, 255)).save(ref / "source_rgba.png")  # 完全不同的圖：對不上
    Image.new("L", SIZE, 255).save(ref / "masks" / "body.visible.png")
    before = load_json(wd / "parts.json")
    from character_to_spine.gen_repair import load_provenance, overrides_dir
    prov0 = load_provenance(overrides_dir(wd, before))
    prepare(wd, references=[ref])
    prov = load_provenance(overrides_dir(wd, before))
    assert prov == prov0
    log = load_json(wd / "metadata.json")["reference"]["parts"]
    assert all(a["result"] != "pass" for p in log.values() for a in p["attempts"])
