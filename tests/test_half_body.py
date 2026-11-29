"""spec: half-body-template（半身與截切式構圖的骨架與動畫）"""
import json
import math

import numpy as np
import pytest

from character_to_spine import load_json, pipeline
from character_to_spine.animation_builder import duration
from character_to_spine.preview import world_matrices
from synthetic import circle, make_custom, rect

BUST_PARTS = [  # 胸像：身體一路畫到畫面下緣附近，沒有腿
    ("body", rect(90, 190, 210, 318), (80, 120, 200), 1, {}),
    ("head", circle(150, 120, 65), (250, 215, 180), 2, {}),
    ("arm_l", rect(52, 195, 92, 290), (240, 200, 170), 3, {}),
    ("arm_r", rect(208, 195, 248, 290), (235, 195, 160), 4, {}),
]


@pytest.fixture(scope="module")
def bust(tmp_path_factory):
    d = tmp_path_factory.mktemp("bust")
    img = make_custom(d, "bust", (300, 320), BUST_PARTS)
    doc = json.loads(img.with_suffix(".parts.json").read_text(encoding="utf-8"))
    doc["absent"] = ["leg_l", "leg_r"]  # Agent 依圖片判斷：兩腳不在畫面內
    img.with_suffix(".parts.json").write_text(json.dumps(doc), encoding="utf-8")
    result = pipeline.run(img, "happy", workdir=d / "w")
    return d / "w", result


def _bottom_corners(skel, anim, t):
    """body 附件下緣兩角的世界座標（y 向上）。"""
    w = world_matrices(skel, anim, t)["body"]
    a = skel["skins"][0]["attachments"]["body"]["body"]
    r = math.radians(a.get("rotation", 0))
    out = []
    for dx in (-a["width"] / 2, a["width"] / 2):
        dy = -a["height"] / 2
        lx = a.get("x", 0) + dx * math.cos(r) - dy * math.sin(r)
        ly = a.get("y", 0) + dx * math.sin(r) + dy * math.cos(r)
        out.append(w @ np.array([lx, ly, 1.0]))
    return out


def test_half_body_uses_bust_preset_without_legs(bust):
    wd, result = bust
    assert result["status"] != "needs_input", result
    assert load_json(wd / "analysis.json")["preset"] == "humanoid-bust"
    skel = load_json(wd / "spine" / "character.json")
    names = {b["name"] for b in skel["bones"]}
    assert {"head", "body", "arm_l", "arm_r"} <= names and not {"leg_l", "leg_r"} & names
    assert not {"leg_l", "leg_r"} & {s["name"] for s in skel["slots"]}
    checks = {c["check"]: c for c in load_json(wd / "validation_report.json")["checks"]}
    assert checks.get("absent_parts", {}).get("status") != "BLOCKED"  # 半身本來就沒有腿，不是缺件


@pytest.mark.parametrize("anim", ["idle", "happy"])
def test_cut_edge_never_rises(bust, anim):
    skel = load_json(bust[0] / "spine" / "character.json")
    setup = [c[1] for c in _bottom_corners(skel, None, 0)]
    end = duration(skel["animations"][anim])
    for t in np.arange(0, end + 1e-9, 1 / 30):
        for y0, c in zip(setup, _bottom_corners(skel, anim, t)):
            assert c[1] <= y0 + 0.5, f"{anim} t={t:.2f} 下緣上升 {c[1] - y0:.2f}px"


def test_bust_happy_is_lively_and_loops(bust):
    skel = load_json(bust[0] / "spine" / "character.json")
    end = duration(skel["animations"]["happy"])
    ts = np.arange(0, end + 1e-9, 1 / 30)
    head = [math.degrees(math.atan2(world_matrices(skel, "happy", t)["head"][1, 0],
                                    world_matrices(skel, "happy", t)["head"][0, 0])) for t in ts]
    assert max(head) - min(head) >= 8  # 頭有明顯的擺動
    for anim in ("idle", "happy"):
        a, b = world_matrices(skel, anim, 0), world_matrices(skel, anim, duration(skel["animations"][anim]))
        assert all(np.allclose(a[k], b[k], atol=1e-3) for k in a)


def test_bust_arm_actually_waves(bust):
    skel = load_json(bust[0] / "spine" / "character.json")
    tl = skel["animations"]["happy"]["bones"]
    peaks = [max(abs(k.get("value", 0)) for k in tl[a]["rotate"]) for a in ("arm_l", "arm_r") if "rotate" in tl.get(a, {})]
    assert peaks and max(peaks) >= 30
