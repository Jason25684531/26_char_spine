"""spec（skill-v1-4-0-exposure-driven-pipeline）：reference-driven-motions；（skill-v1-4-1-delivery-quality）：expressive-motion"""
import json
import math

import numpy as np
import pytest

from character_to_spine import C2SError, load_json
from character_to_spine import animation_builder as ab
from character_to_spine.analyzer import check_motion_overrides
from character_to_spine.preview import _sample, world_matrices
from character_to_spine.spine_exporter import convert_animations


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
    # 兩腳著地（0.28）時一前一後：腿相對原圖姿勢的轉向相反（支撐期比擺動期長，兩隻腳此時不在同一個相位上，幅度不必相等）
    left, right = (_sample(walk[leg]["rotate"], "rotate", 0.28)["value"] for leg in ("leg_l", "leg_r"))
    assert left * right < 0
    # 抬腳也是輪流：一隻腳抬到最高時，另一隻沒有抬
    h = load_json(wd / "rig.json")["height"]
    lift = lambda leg, t: _sample(walk[leg]["translate"], "translate", t)["y"] + _sample(walk["hip"]["translate"], "translate", t)["y"]
    assert lift("leg_r", 0.0) > 0.02 * h and abs(lift("leg_l", 0.0)) < 0.002 * h
    assert lift("leg_l", 0.56) > 0.02 * h and abs(lift("leg_r", 0.56)) < 0.002 * h


def test_walk_keeps_the_standing_foot_on_the_ground(workcopy):
    """沒輪到的那隻腳：hip 下沉多少，腳就往上抵銷多少，不跟著 hip 左右滑、關節不低於原位（角色高度的 0.2% 以內）。
    腿轉開時關節可以略為抬起，讓腳的最低點剛好在地面（量腳底：test_walk_gait.py::check_contact）。"""
    wd, _, anims = _anims(workcopy, "walk")
    walk, h = anims["walk"]["bones"], load_json(wd / "rig.json")["height"]
    for i in range(0, 105):  # leg_r 在每個週期的頭尾抬起，0.30～0.82 秒之間是站著的
        t = 0.30 + i * 0.005
        hip, leg = _sample(walk["hip"]["translate"], "translate", t), _sample(walk["leg_r"]["translate"], "translate", t)
        assert hip["y"] + leg["y"] > -0.002 * h and abs(hip["x"] + leg["x"]) < 0.002 * h, t


def test_walk_shifts_weight_onto_the_standing_leg(workcopy):
    """單腳支撐（另一隻腳抬到最高）時 hip 移向支撐腳、身體往支撐腳傾斜；兩腳著地時 hip 最低、回到中間、身體直立。"""
    wd, _, anims = _anims(workcopy, "walk")
    walk, rig = anims["walk"]["bones"], load_json(wd / "rig.json")
    h = rig["height"]
    x = {b["name"]: b["world"][0] for b in rig["bones"] if b["name"] in ("leg_l", "leg_r")}
    hip = lambda t: _sample(walk["hip"]["translate"], "translate", t)  # noqa: E731
    lean = lambda t: _sample(walk["body"]["rotate"], "rotate", t)["value"]  # noqa: E731
    lift = lambda leg, t: _sample(walk[leg]["translate"], "translate", t)["y"] + hip(t)["y"]  # noqa: E731
    for t in (0.0, 0.56, 1.12, 1.68):
        stand = min(x, key=lambda leg: lift(leg, t))
        toward = 1 if x[stand] > min(x.values()) else -1  # 支撐腳在畫面右（+1）或左（-1）
        assert hip(t)["x"] * toward >= 0.008 * h, t
        assert lean(t) * -toward >= 3, t  # 旋轉為正＝上身往畫面左倒
    lowest = min(hip(i / 100)["y"] for i in range(225))
    for t in (0.28, 0.84):
        assert hip(t)["y"] == pytest.approx(lowest, abs=1e-6) and abs(hip(t)["x"]) < 0.002 * h and abs(lean(t)) < 0.5


def test_walk_head_and_hair_follow_the_body_late(workcopy):
    """畫面上：頭反向補償（傾斜比身體小）、比身體晚；頭髮擺得比頭大、比頭晚（follow-through）。"""
    wd, _, anims = _anims(workcopy, "walk")
    skel = _skel(wd, anims)
    ts = np.arange(56) / 50  # 一個週期 1.12 秒
    ang = {b: np.array([math.degrees(math.atan2(*world_matrices(skel, "walk", t)[b][[1, 0], 0])) for t in ts])
           for b in ("body", "head", "hair_back")}

    def late(follower, leader):  # 循環互相關：follower 晚幾格
        a, b = ang[follower] - ang[follower].mean(), ang[leader] - ang[leader].mean()
        return max(range(-14, 15), key=lambda k: float((np.roll(a, -k) * b).sum()))
    assert np.ptp(ang["body"]) >= 6
    assert np.ptp(ang["head"]) < np.ptp(ang["body"]) and late("head", "body") > 0
    assert np.ptp(ang["hair_back"]) > np.ptp(ang["head"]) and late("hair_back", "head") > 0


def test_walk_keeps_a_prop_held_in_one_hand_steady(workcopy):
    """手擺得像鐘擺，但單手拿著的東西（synth_b 的旗子）相對身體的轉動不超過 2°（參考影片 ±1°）。"""
    wd, _, anims = _anims(workcopy, "walk")
    skel = _skel(wd, anims)
    angle = lambda b, t: math.degrees(math.atan2(*world_matrices(skel, "walk", t)[b][[1, 0], 0]))  # noqa: E731
    turn = [angle("flag", t) - angle("body", t) for t in np.arange(56) / 50]
    assert np.ptp([angle("arm_l", t) - angle("body", t) for t in np.arange(56) / 50]) > 10  # 空著的手照樣擺
    assert np.ptp(turn) <= 2.0


# v1.5.0 walk 各 role、各 channel 的峰值（rotate 為度，translate 為角色高度的比例，scale 為偏離 1 的量）
V150_WALK_PEAKS = {("hip", "x"): 0.0065, ("hip", "y"): 0.025, ("body", "scale"): 0.012, ("head", "rotate"): 2,
                   ("arm", "rotate"): 3, ("leg", "rotate"): 12, ("hair", "rotate"): 8, ("skirt", "scale"): 0.02,
                   ("prop", "rotate"): 1, ("accessory", "rotate"): 3, ("ground", "scale"): 0.03}


def test_walk_peaks_are_not_lower_than_v1_5_0():
    """規格「幅度沒有被壓低」：加上重心轉移後，每個部位原有的動作峰值都不低於 v1.5.0，抬腳也不低於 3%。"""
    def peak(role, channel):
        tl = "translate" if channel in "xy" else channel
        vals = [f[1:] for s in (-1, 1) for f in ab.WALK[role][tl](s, 1, 1.0)]
        if tl == "translate":
            return max(abs(v["xy".index(channel)]) for v in vals)
        return max(abs(v - (1 if tl == "scale" else 0)) for vs in vals for v in vs)
    for (role, channel), before in V150_WALK_PEAKS.items():
        assert peak(role, channel) >= before - 1e-9, (role, channel)
    assert ab.WALK_LIFT >= 0.03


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


# ---- v1.4.1 擠壓伸展（expressive-motion） ----

def _skel(wd, anims):
    """匯出的骨架配上這次建的動畫（照匯出器轉成 3.8 格式）。"""
    skel = load_json(wd / "spine" / "character.json")
    skel["animations"] = convert_animations(anims)[0]
    return skel


def _screen(skel, anim, bone, t):
    """骨頭在畫面上相對初始姿勢的（寬, 高）倍率。"""
    d = world_matrices(skel, anim, t)[bone][:2, :2] @ np.linalg.inv(world_matrices(skel)[bone][:2, :2])
    return np.linalg.norm(d @ [1, 0]), np.linalg.norm(d @ [0, 1])


def _aspect(skel, anim, bone, t):
    w, h = _screen(skel, anim, bone, t)
    return h / w


def _with_overrides(wd, motion, overrides):
    doc = load_json(wd / "parts.json")
    doc["motion_overrides"] = overrides
    (wd / "parts.json").write_text(json.dumps(doc), encoding="utf-8")
    ab.build_animations(wd, motion)
    return load_json(wd / "animations.json")


def test_happy_head_stretches_at_launch_and_squashes_at_landing(workcopy):
    """頭本來就繼承身體的壓扁伸展；頭自己的擠壓伸展疊在上面：起跳時比身體更瘦高、落地時更矮胖，結束時回到原比例。"""
    wd, _, anims = _anims(workcopy, "happy")
    skel = _skel(wd, anims)
    ts = np.arange(0, 1.2, 1 / 60)
    launch, landing = ts[(ts > 0.13) & (ts <= 0.33)], ts[(ts >= 0.53) & (ts < 0.79)]  # 蹲到最低 → 頂點；著地 → 小彈跳頂點
    asp = lambda b, t: _aspect(skel, "happy", b, t)  # noqa: E731
    assert max(asp("head", t) for t in launch) > max(asp("body", t) for t in launch) + 0.02
    assert min(asp("head", t) for t in landing) < min(asp("body", t) for t in landing) - 0.02
    for window, taller in ((launch, True), (landing, False)):  # 一個方向放大時另一個方向縮小（體積感）
        t = (max if taller else min)(window, key=lambda t: asp("head", t) / asp("body", t))
        (hw, hh), (bw, bh) = _screen(skel, "happy", "head", t), _screen(skel, "happy", "body", t)
        assert (hh / bh > 1 > hw / bw) if taller else (hh / bh < 1 < hw / bw)
    end = ab.duration(anims["happy"])
    assert np.allclose(world_matrices(skel, "happy", end)["head"], world_matrices(skel)["head"], atol=1e-6)
    assert _loops(anims["happy"])


def test_idle_head_breathes_and_loops(workcopy):
    """Idle 的頭有自己的週期起伏：可量測，但小到不改變輪廓（約 ±1%）；首尾相接。"""
    wd, _, anims = _anims(workcopy, "happy")
    skel = _skel(wd, anims)
    ts = np.arange(0, ab.duration(anims["idle"]) + 1e-9, 1 / 60)
    own = [_aspect(skel, "idle", "head", t) / _aspect(skel, "idle", "body", t) for t in ts]
    assert 0.01 < max(own) - min(own) <= 0.05
    assert own[0] == pytest.approx(own[-1], abs=1e-6) and _loops(anims["idle"])


def test_squash_override_scales_and_zero_restores_the_motion_without_it(workcopy):
    """motion_overrides 的 squash：頭部擠壓伸展的倍率。0 時頭沒有 scale 時間軸，其餘骨頭與時間軸和預設完全相同。"""
    wd, _, before = _anims(workcopy, "happy,walk,shake")
    motions = list(before)
    off = _with_overrides(wd, ",".join(motions), {m: {"squash": 0} for m in motions})
    for m in motions:
        assert "scale" not in off[m]["bones"].get("head", {}), m
        expect = json.loads(json.dumps(before[m]))
        expect["bones"].get("head", {}).pop("scale", None)
        assert off[m] == expect, m
    double = _with_overrides(wd, "happy", {"happy": {"squash": 2}})
    dev = lambda a: max(abs(k.get(c, 1) - 1) for k in a["happy"]["bones"]["head"]["scale"] for c in "xy")  # noqa: E731
    assert dev(double) == pytest.approx(2 * dev(before), rel=0.02)
    assert check_motion_overrides({"happy": {"squash": 0}, "idle": {"squash": 1.5}}) == []


def test_head_squash_stays_on_the_neck(workcopy):
    """頭以脖子為固定點縮放：頭部圖層的下緣跟著身體走，擠壓伸展造成的位移不到頭高的 1%（以中心縮放約 1.7%）。"""
    wd, _, on = _anims(workcopy, "happy")
    off = _with_overrides(wd, "happy", {"idle": {"squash": 0}, "happy": {"squash": 0}})
    a = load_json(wd / "spine" / "character.json")["skins"][0]["attachments"]["head"]["head"]
    r, dy = math.radians(a.get("rotation", 0)), -a["height"] / 2
    bottom = np.array([a.get("x", 0) - dy * math.sin(r), a.get("y", 0) + dy * math.cos(r), 1.0])  # 附件下緣中點（骨頭座標）
    skels = _skel(wd, on), _skel(wd, off)
    for anim in ("idle", "happy"):
        for t in np.arange(0, ab.duration(on[anim]) + 1e-9, 1 / 30):
            p_on, p_off = ((world_matrices(s, anim, t)["head"] @ bottom)[:2] for s in skels)
            assert np.linalg.norm(p_on - p_off) <= 0.01 * a["height"], (anim, round(t, 2))


BUST_RIG = {"preset": "humanoid-bust", "height": 300.0, "motion": {}, "contacts": [],
            "roles": {"body": "body", "head": "head", "hat": "accessory"},
            "bones": [{"name": "root", "world": [0, 0, 0]}, {"name": "hip", "parent": "root", "world": [0, 0, 0]},
                      {"name": "body", "parent": "hip", "world": [0, 0, 90]}, {"name": "head", "parent": "body", "world": [0, 120, 90]},
                      {"name": "hat", "parent": "head", "world": [0, 220, 90]}],
            "attachments": {"body": {"x": 60, "y": 0, "rotation": -90, "width": 160, "height": 130}}}


def test_bust_squash_moves_only_the_head():
    """半身只加頭部：身體、hip 與其他骨頭的時間軸和關閉擠壓伸展時完全相同，被切斷的下緣不受影響（不上移見 test_half_body）。"""
    on, off = (ab._animation(BUST_RIG, "happy", overrides=o)["bones"] for o in (None, {"happy": {"squash": 0}}))
    assert "scale" in on["head"] and "scale" not in off["head"]
    assert {b: v for b, v in on.items() if b != "head"} == {b: v for b, v in off.items() if b != "head"}
