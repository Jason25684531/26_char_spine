"""Walk 步態（v1.5.1 重建）：用專案自己的 3.8 取樣器量腳底在畫面上的位置，檢查看得出是走路，而不是原地搖擺。

腳底＝腿部圖層外框的下緣中點（圖層在世界座標中正立）。前後＝畫面水平方向，相對腿自己的關節。
"""
import hashlib
import json
import math

import numpy as np
from PIL import Image

from character_to_spine import load_json
from character_to_spine import animation_builder as ab
from character_to_spine.preview import _matrix, world_matrices
from character_to_spine.spine_exporter import convert_animations

LEGS = ("leg_l", "leg_r")
FPS = 120


def _build(wd, overrides=None):
    if overrides is not None:
        doc = load_json(wd / "parts.json")
        doc["motion_overrides"] = overrides
        (wd / "parts.json").write_text(json.dumps(doc), encoding="utf-8")
    ab.build_animations(wd, "happy,walk,shake")
    return load_json(wd / "animations.json")


def _gait(wd, anims):
    """一個週期內每 1/FPS 秒：兩隻腳底 (x, y)、腳相對自己關節的 x、hip 的世界 y。"""
    rig = load_json(wd / "rig.json")
    skel = {"skeleton": {"spine": "3.8.99"}, "bones": rig["bones"], "animations": convert_animations(anims)[0]}
    period = ab.duration(anims["walk"]) / ab.TEMPLATES["walk"][2]
    local = {}
    for leg in LEGS:
        a = rig["attachments"][leg]
        r = math.radians(a["rotation"])
        local[leg] = np.array([a["x"] + a["height"] / 2 * math.sin(r), a["y"] - a["height"] / 2 * math.cos(r), 1])
    ts = np.arange(int(round(period * FPS)) + 1) / FPS
    foot, rel, hip, joint = {leg: [] for leg in LEGS}, {leg: [] for leg in LEGS}, [], {leg: [] for leg in LEGS}
    for t in ts:
        w = world_matrices(skel, "walk", float(t))
        for leg in LEGS:
            p = w[leg] @ local[leg]
            foot[leg].append(p[:2])
            rel[leg].append(p[0] - w[leg][0, 2])
            joint[leg].append(w[leg][1, 2])
        hip.append(w["hip"][1, 2])
    return {"t": ts, "period": period, "h": rig["height"], "foot": {k: np.array(v) for k, v in foot.items()},
            "rel": {k: np.array(v) for k, v in rel.items()}, "hip": np.array(hip), "skel": skel,
            "joint": {k: np.array(v) for k, v in joint.items()}}


def _stance(g):
    """地面＝整段最低的腳底高度。回傳每格 (支撐腳, 擺動腳)，以及往後（支撐腳移動）的方向 ±1。"""
    ground = min(g["foot"][leg][:, 1].min() for leg in LEGS)
    low = [min(LEGS, key=lambda leg: g["foot"][leg][i, 1]) for i in range(len(g["t"]))]
    vx = {leg: np.gradient(g["foot"][leg][:, 0]) for leg in LEGS}
    back = np.sign(sum(vx[low[i]][i] for i in range(len(low))))
    return ground, low, vx, back


def check_gait(g):
    h = g["h"]
    # (1) 每隻腳都從身體前面走到後面（相對自己的關節換號），兩腳相位相反
    for leg in LEGS:
        assert g["rel"][leg].min() < -0.02 * h and g["rel"][leg].max() > 0.02 * h, leg
    assert np.corrcoef(g["rel"]["leg_l"], g["rel"]["leg_r"])[0, 1] < -0.8
    # (2) 貼地的那隻往後移（不會倒著滑）。貼地與陷地以腳的最低不透明點量，見 check_contact
    ground, low, vx, back = _stance(g)
    eps = 0.0005 * h
    for i in range(len(g["t"])):
        assert vx[low[i]][i] * back > -eps, g["t"][i]
    # (3) 往前擺的腳比支撐腳高，且抬得看得出來
    lifted = 0.0
    fast = 0.3 * max(np.abs(vx[leg]).max() for leg in LEGS)
    for i in range(len(g["t"])):
        for leg in LEGS:
            other = LEGS[1 - LEGS.index(leg)]
            if vx[leg][i] * back < -fast:  # 往前擺
                gap = g["foot"][leg][i, 1] - g["foot"][other][i, 1]
                assert gap > -1e-6, (leg, g["t"][i])
                lifted = max(lifted, gap)
    assert lifted > 0.02 * h
    # (4) hip 每個週期下沉兩次，最低點在腳落地（腳往前到最遠）的時刻
    y = g["hip"][:-1]
    n = len(y)
    minima = [i for i in range(n) if y[i] < y[i - 1] and y[i] <= y[(i + 1) % n]]
    assert len(minima) == 2, minima
    contacts = [int(np.argmax(-back * g["rel"][leg][:-1])) for leg in LEGS]
    for m in minima:
        assert min(min(abs(m - c), n - abs(m - c)) for c in contacts) <= 0.06 * FPS, (m, contacts)
    # (5) 循環接得起來：最後一格的整副骨架等於第一格
    first = world_matrices(g["skel"], "walk", 0.0)
    for t in (g["period"], g["period"] * ab.TEMPLATES["walk"][2]):
        w = world_matrices(g["skel"], "walk", float(t))
        for b in first:
            assert np.allclose(first[b], w[b], atol=1e-3), (b, t)
    return {leg: float(np.ptp(g["foot"][leg][:, 0])) for leg in LEGS}


def test_walk_steps_front_to_back_with_a_planted_foot(workcopy):
    wd = workcopy("synth_b")
    check_gait(_gait(wd, _build(wd)))


def _soles(wd, rig):
    """每隻腿圖層每一欄最下面不透明像素的兩個下角（骨頭本地座標，3xN）：腿怎麼轉，最低點都在這裡面。"""
    out = {}
    for leg in LEGS:
        alpha = np.array(Image.open(wd / "layers" / f"{leg}.png"))[..., 3] > 8
        ih, iw = alpha.shape
        cols = np.nonzero(alpha.any(axis=0))[0]
        bottom = ih - np.argmax(alpha[::-1, cols], axis=0)
        x = np.concatenate([cols, cols + 1]) - iw / 2
        y = ih / 2 - np.concatenate([bottom, bottom])
        a = rig["attachments"][leg]
        out[leg] = _matrix(a["x"], a["y"], a["rotation"]) @ np.vstack([x, y, np.ones_like(x)])
    return out


SINK_MAX = 0.002  # 腳陷入地面的門檻（角色高度的比例；validator.FOOT_SINK_MAX 0.2%）


def check_contact(wd, anims):
    """官方 3.8 取樣規則下每 1/FPS 秒量：每隻腳的最低不透明點不低於自己原圖的著地高度超過 0.2%（陷地）、
    關節不低於初始位置超過 0.2%（validator 的量法），而且隨時有一隻腳的最低點在地面上 0.2% 以內（貼地）。"""
    rig = load_json(wd / "rig.json")
    h = rig["height"]
    skel = {"skeleton": {"spine": "3.8.99"}, "bones": rig["bones"], "animations": convert_animations(anims)[0]}
    soles = _soles(wd, rig)
    setup = world_matrices(skel)
    ground = {leg: (setup[leg] @ soles[leg])[1].min() for leg in LEGS}
    worst = {"sink": 0.0, "joint": 0.0, "float": 0.0}
    for t in np.arange(int(ab.duration(anims["walk"]) * FPS) + 1) / FPS:
        w = world_matrices(skel, "walk", float(t))
        gap = {leg: (w[leg] @ soles[leg])[1].min() - ground[leg] for leg in LEGS}
        worst["sink"] = max(worst["sink"], -min(gap.values()) / h)
        worst["joint"] = max(worst["joint"], max(setup[leg][1, 2] - w[leg][1, 2] for leg in LEGS) / h)
        worst["float"] = max(worst["float"], min(gap.values()) / h)
    assert max(worst.values()) <= SINK_MAX, worst
    return worst


def test_walk_support_foot_stays_on_the_ground_without_sinking(workcopy):
    """FO 10.4 撤回原因：腿轉開後垂直投影變短，舊版把腿的關節往下拉 1.5% 去補，validator 量到腳沉 1.5%。
    支撐腳的最低點要剛好在地面（不陷、不浮），關節不能低於初始位置。"""
    wd = workcopy("synth_b")
    check_contact(wd, _build(wd))


def test_walk_from_a_mid_stride_pose_stays_on_the_ground(workcopy):
    wd = workcopy("synth_b")
    _pose(wd, {"leg_r": 20, "leg_l": -25})
    check_contact(wd, _build(wd))


def test_walk_swing_is_not_smaller_than_before(workcopy):
    """幅度峰值不低於修改前：腿偏離垂直的最大角度至少是舊模板的 ±12°（乘上幅度係數）。"""
    wd = workcopy("synth_b")
    for over, f in ((None, 1.0), ({"walk": {"leg": 1.4}}, 1.4)):
        g = _gait(wd, _build(wd, over))
        for leg in LEGS:
            tilt = np.degrees(np.abs(np.arctan2(g["rel"][leg], g["joint"][leg] - g["foot"][leg][:, 1])))
            assert tilt.max() >= 12 * f - 0.5, (leg, f, tilt.max())


def _pose(wd, turns):
    """原圖畫的是跨步中的腿（例如前腳踏出、後腳往後抬）：把腿的骨頭連同圖層繞關節轉 turns 度當作初始姿勢。"""
    rig = load_json(wd / "rig.json")
    for b in rig["bones"]:
        if b["name"] in turns:
            b["rotation"] += turns[b["name"]]
            b["world"][2] += turns[b["name"]]
    (wd / "rig.json").write_text(json.dumps(rig), encoding="utf-8")


def test_walk_from_a_mid_stride_pose_still_crosses_the_legs(workcopy):
    """審查：原圖已是跨步姿勢時，舊版的腿只繞著初始姿勢小幅擺動，同一隻腳永遠在前、腳底不動。
    新步態要以垂直為中心擺動，兩腳輪流在前。"""
    wd = workcopy("synth_b")
    _pose(wd, {"leg_r": 20, "leg_l": -25})
    check_gait(_gait(wd, _build(wd)))


def test_walk_overrides_still_scale_and_still_walk(workcopy):
    """energy、leg、speed 仍然有效（腳步更大、更快），步態條件照樣成立。"""
    wd = workcopy("synth_b")
    base = check_gait(_gait(wd, _build(wd)))
    anims = _build(wd, {"walk": {"energy": 1.2, "leg": 1.4, "speed": 1.25}})
    g = _gait(wd, anims)
    assert abs(g["period"] - ab.WALK_PERIOD / 1.25) < 1e-3
    big = check_gait(g)
    assert all(big[leg] > base[leg] * 1.2 for leg in LEGS)


# 改 walk 之前（feat/v1-5-1-full-optimization 23876c1）synth_b 的 idle／happy／shake：動作不可因 walk 重建而改變
BEFORE = {"idle": "b8348ad290f4ce3655dd8366761ab965da3dfda683d8bc362c63aca29e988801",
          "happy": "0e2a77436aef01df3fe1fd76217d4c54f88ca9d4557d6f8897d9409fe855b9d4",
          "shake": "6825f261794e4ebdedef38c346b57cb17b8d0eadd2c8fd2ce7ab6711011fc39e"}


def _digest(anim):
    return hashlib.sha256(json.dumps(anim, sort_keys=True).encode()).hexdigest()


def test_other_motions_are_unchanged(workcopy):
    wd = workcopy("synth_b")
    anims = _build(wd)
    assert {m: _digest(anims[m]) for m in BEFORE} == BEFORE
