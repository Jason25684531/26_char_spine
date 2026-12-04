"""spec（skill-v1-4-0-exposure-driven-pipeline）：reference-motion-check"""
import importlib.util
import math
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("motion_compare", ROOT / "scripts" / "dev" / "motion_compare.py")
mc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mc)

HEIGHT = 400.0
ROLES = {"body": "body", "head": "head", "hair": "hair", "leg_l": "leg", "leg_r": "leg", "prop": "prop"}
BUST_ROLES = {"body": "body", "head": "head", "hair": "hair"}


def _wave(amplitude, period, length, shift=0.0, steps=48):
    """正弦波的關鍵影格（線性內插已夠密）。"""
    return [{"time": round(i * length / steps, 4), "value": round(amplitude * math.sin(2 * math.pi * (i * length / steps - shift) / period), 4)}
            for i in range(steps + 1)]


def _skeleton(bones, roles=ROLES):
    names = ["root", "hip", *roles]
    parent = {"hip": "root", "body": "hip", "leg_l": "hip", "leg_r": "hip", "head": "body", "prop": "body", "hair": "head"}
    return {"bones": [{"name": n, **({"parent": parent[n]} if n in parent else {})} for n in names],
            "animations": {"walk": {"bones": bones}, "idle": {"bones": bones}, "happy": {"bones": bones}, "shake": {"bones": bones}}}


def _walk(bob=0.025, hair_shift=0.08, prop=1.0, leg_r_sign=-1):
    length, period = 2.24, 1.12
    y = [{"time": k["time"], "x": round(0.0065 * HEIGHT * math.sin(2 * math.pi * k["time"] / period), 4),
          "y": round(-bob * HEIGHT * abs(math.sin(2 * math.pi * k["time"] / period)), 4)} for k in _wave(1, period, length)]
    return {"hip": {"translate": y}, "head": {"rotate": _wave(1.5, period, length)},
            "hair": {"rotate": _wave(6, period, length, hair_shift)}, "prop": {"rotate": _wave(prop, period, length)},
            "leg_l": {"rotate": _wave(12, period, length)}, "leg_r": {"rotate": _wave(12 * leg_r_sign, period, length)}}


def _rows(motion, bones, roles=ROLES):
    ranges = mc.load_json(mc.RANGES)
    return {label: verdict for label, _, _, verdict in mc.judge(motion, mc.measure(_skeleton(bones, roles), motion, roles, HEIGHT), ranges)}


def _find(rows, word):
    return next(v for k, v in rows.items() if word in k)


def test_walk_that_matches_the_reference_passes_every_item():
    rows = _rows("walk", _walk())
    assert set(rows.values()) == {mc.PASS}, rows


def test_measured_values_are_what_was_animated():
    m = mc.measure(_skeleton(_walk()), "walk", ROLES, HEIGHT)
    assert m["period"] == pytest.approx(1.12, abs=0.04)
    assert m["bob"] == pytest.approx(0.025, abs=0.001) and m["sway"] == pytest.approx(0.013, abs=0.001)
    assert m["hair_lag"] == pytest.approx(0.08, abs=0.04) and m["feet_corr"] < -0.9


def test_too_shallow_a_step_is_reported():
    assert _find(_rows("walk", _walk(bob=0.008)), "下沉") == mc.FAIL


def test_hair_that_moves_before_the_head_is_reported():
    assert _find(_rows("walk", _walk(hair_shift=-0.1)), "頭髮") == mc.FAIL


def test_a_prop_that_swings_on_its_own_is_reported():
    assert _find(_rows("walk", _walk(prop=6.0)), "道具") == mc.FAIL


def test_feet_moving_together_are_reported():
    assert _find(_rows("walk", _walk(leg_r_sign=1)), "交替") == mc.FAIL


def test_a_skipped_frame_is_reported():
    bones = _walk()
    keys = bones["hip"]["translate"]
    keys[20] = {**keys[20], "x": keys[20]["x"] + 0.06 * HEIGHT}  # 中間有一格突然跳開 6%
    assert _find(_rows("walk", bones), "流暢") == mc.FAIL


def test_a_skipped_frame_reports_when_and_which_bone():
    """跳格要指出動畫裡的時間與骨頭，才找得到是哪一格、哪根骨頭；子骨頭跟著父骨頭跳的那一格也列出。"""
    bones = _walk()
    keys = bones["hip"]["translate"]
    keys[20] = {**keys[20], "x": keys[20]["x"] + 0.06 * HEIGHT}  # 第 20 個關鍵影格（0.93 秒）突然跳開
    m = mc.measure(_skeleton(bones), "walk", ROLES, HEIGHT)
    assert {(round(t, 2), b) for t, b in m["skip_at"]} >= {(0.93, "hip"), (0.93, "head")}
    assert len(m["skip_at"]) == m["skips"]
    text = next(got for label, got, _, _ in mc.judge("walk", m, mc.load_json(mc.RANGES)) if "流暢" in label)
    assert "0.93" in text and "hip" in text


def test_a_loop_that_does_not_close_is_reported():
    bones = _walk()
    bones["hip"]["translate"][-1] = {**bones["hip"]["translate"][-1], "y": -0.05 * HEIGHT}
    assert _find(_rows("walk", bones), "流暢") == mc.FAIL


def test_items_that_need_legs_are_not_applicable_to_a_half_body():
    bones = {k: v for k, v in _walk().items() if k in ("hip", "head", "hair")}
    rows = _rows("happy", bones, BUST_ROLES)
    assert _find(rows, "跳起") == mc.NA and _find(rows, "下蹲") == mc.NA
    assert mc.NA not in (_find(rows, "頭部"), _find(rows, "流暢"))


def test_report_lists_what_is_not_covered():
    ranges = mc.load_json(mc.RANGES)
    assert any("表情" in x for x in ranges["not_covered"]) and any("關節" in x for x in ranges["not_covered"])
    assert all("reference" in ranges[m] and "checks" in ranges[m] for m in ("idle", "happy", "walk", "shake"))
