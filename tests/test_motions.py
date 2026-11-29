"""spec（skill-v1-4-0-exposure-driven-pipeline）：reference-driven-motions"""
import pytest

from character_to_spine import C2SError, load_json
from character_to_spine import animation_builder as ab
from character_to_spine.preview import _sample


def _anims(workcopy, motion):
    wd = workcopy("synth_b")
    result = ab.build_animations(wd, motion)
    return wd, result, load_json(wd / "animations.json")


def _loops(anim):
    """每條 timeline 的最後一格都回到第一格。"""
    return all({k: v for k, v in keys[0].items() if k not in ("time", "curve")}
               == {k: v for k, v in keys[-1].items() if k not in ("time", "curve")}
               for tls in anim["bones"].values() for keys in tls.values())


def test_default_is_idle_and_happy(workcopy):
    assert list(_anims(workcopy, "happy")[2]) == ["idle", "happy"]


def test_several_motions_in_one_run(workcopy):
    _, result, anims = _anims(workcopy, "happy,walk,shake")
    assert list(anims) == ["idle", "happy", "walk", "shake"] and result["not_applicable"] == []


def test_unknown_motion_is_rejected(workcopy):
    with pytest.raises(C2SError, match="未知的動作"):
        _anims(workcopy, "happy,moonwalk")


def test_walk_is_a_loop_with_alternating_feet(workcopy):
    wd, _, anims = _anims(workcopy, "walk")
    walk = anims["walk"]["bones"]
    assert _loops(anims["walk"])
    left, right = (_sample(walk[leg]["rotate"], "rotate", 0.28)["value"] for leg in ("leg_l", "leg_r"))
    assert left * right < 0 and abs(left) == pytest.approx(abs(right))
    # 抬腳也是輪流：一隻腳抬到最高時，另一隻沒有抬
    h = load_json(wd / "rig.json")["height"]
    lift = lambda leg, t: _sample(walk[leg]["translate"], "translate", t)["y"] + _sample(walk["hip"]["translate"], "translate", t)["y"]
    assert lift("leg_r", 0.0) > 0.02 * h and abs(lift("leg_l", 0.0)) < 0.002 * h
    assert lift("leg_l", 0.56) > 0.02 * h and abs(lift("leg_r", 0.56)) < 0.002 * h


def test_walk_keeps_the_standing_foot_on_the_ground(workcopy):
    """沒輪到的那隻腳：hip 下沉多少，腳就往上抵銷多少，整段都不離開原位（角色高度的 0.2% 以內）。"""
    wd, _, anims = _anims(workcopy, "walk")
    walk, h = anims["walk"]["bones"], load_json(wd / "rig.json")["height"]
    for i in range(0, 105):  # leg_r 在每個週期的頭尾抬起，0.30～0.82 秒之間是站著的
        t = 0.30 + i * 0.005
        hip, leg = _sample(walk["hip"]["translate"], "translate", t), _sample(walk["leg_r"]["translate"], "translate", t)
        assert abs(hip["y"] + leg["y"]) < 0.002 * h and abs(hip["x"] + leg["x"]) < 0.002 * h, t


def test_walk_keeps_what_is_carried_locked_to_the_body():
    peak = max(abs(v) for s in (-1, 1) for _, v in ab.WALK["prop"]["rotate"](s, 1, 1.0))
    assert peak <= 1.0  # 參考影片：捧著的東西 ±1°，不自己晃


def test_shake_is_a_loop_that_tilts_head_and_body(workcopy):
    _, _, anims = _anims(workcopy, "shake")
    shake = anims["shake"]["bones"]
    assert _loops(anims["shake"])
    head = [k["value"] for k in shake["head"]["rotate"]]
    assert 9 <= max(head) <= 10 and -10 <= min(head) <= -9  # 參考影片：-9..+10°
    assert max(k["value"] for k in shake["body"]["rotate"]) > 0 > min(k["value"] for k in shake["body"]["rotate"])
    assert "leg_l" not in shake or "rotate" not in shake["leg_l"]  # 腳留在原地


def test_half_body_does_not_walk_or_shake():
    bust = {"preset": "humanoid-bust"}
    assert ab.applicable(bust, "idle") and ab.applicable(bust, "happy")
    assert not ab.applicable(bust, "walk") and not ab.applicable(bust, "shake")


def test_a_hugged_prop_leans_with_the_body():
    """抱在身上的道具掛在身體下：身體傾斜時跟著傾斜，自己幾乎不轉（Shake 的道具 ±0.5°）。"""
    rig = {"preset": "humanoid-chibi", "height": 400.0, "motion": {}, "contacts": [],
           "roles": {"body": "body", "head": "head", "guitar": "prop"},
           "bones": [{"name": "root", "world": [0, 0, 0]}, {"name": "hip", "parent": "root", "world": [0, 100, 0]},
                     {"name": "body", "parent": "hip", "world": [0, 150, 90]}, {"name": "head", "parent": "body", "world": [0, 250, 90]},
                     {"name": "guitar", "parent": "body", "world": [20, 160, 0]}],
           "attachments": {}}
    bones = ab._animation(rig, "shake")["bones"]
    assert max(abs(k["value"]) for k in bones["body"]["rotate"]) == 5
    assert max(abs(k["value"]) for k in bones["guitar"]["rotate"]) <= 0.5
