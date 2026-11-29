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


def _canvas(wd, name):
    e = next(e for e in load_json(wd / "metadata.json")["parts"] if e["name"] == name)
    out = np.zeros((SIZE[1], SIZE[0], 4), np.uint8)
    out[e["y"]:e["y"] + e["h"], e["x"]:e["x"] + e["w"]] = np.array(Image.open(wd / e["file"]))
    return out


def test_legacy_engine_lists_occluded_body_as_manual(scene):
    _, wd = scene
    prepare(wd, engine="legacy")
    assert _status(wd)["body"] == "needs_manual"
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
    assert _status(wd)["body"] == "needs_manual"
    assert {p.name: p.read_bytes() for p in (wd / "layers").glob("*.png")} == before


def test_unreviewed_seethrough_repair_is_not_a_pass(scene):
    from character_to_spine.animation_builder import build_animations
    from character_to_spine.quality import refine
    from character_to_spine.rig_builder import build_rig
    from character_to_spine.spine_exporter import DEFAULT_SPINE_VERSION
    from character_to_spine.validator import validate
    _, wd = scene
    prepare(wd)
    build_rig(wd)
    build_animations(wd, "happy")
    refine(wd, "happy", DEFAULT_SPINE_VERSION, None)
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


def test_engine_seethrough_without_result_is_an_error(tmp_path):
    img = make_custom(tmp_path, "g", SIZE, PARTS)
    wd = tmp_path / "w"
    analyze(img, wd)
    from character_to_spine import C2SError
    with pytest.raises(C2SError, match="See-through"):
        prepare(wd, engine="seethrough")


def test_review_does_not_carry_over_when_the_part_range_changes(scene):
    _, wd = scene
    prepare(wd)
    gen_repair.review(wd, "body", "pass", "條紋接得上，沒有吉他殘留", "test")
    prepare(wd)
    body = next(e for e in load_json(wd / "metadata.json")["parts"] if e["name"] == "body")
    assert body["status"] == "st_repaired" and body["review"]["verdict"] == "pass"  # 範圍沒變：判定沿用
    doc = load_json(wd / "parts.json")
    b = next(p for p in doc["parts"] if p["name"] == "body")
    b["polygon"] = rect(60, 60, 140, 150)  # 身體下緣大幅上移：部件範圍變了，融合出來的圖層不同
    save_json(wd / "parts.json", doc)
    prepare(wd)
    body = next(e for e in load_json(wd / "metadata.json")["parts"] if e["name"] == "body")
    assert body["status"] == "st_repaired" and body.get("review") is None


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
