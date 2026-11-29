"""同角色參考圖對位（reference.py）：合成的部件在參考圖裡轉了角度、縮放、移位，可以對回來；對錯或不同部件會被拒絕。"""
import socket

import cv2
import numpy as np
import pytest

from character_to_spine import reference

H = W = 240


def textured(seed=0):
    """一個有結構的部件：圓角方塊裡有隨機色塊與線條（讓 SIFT 找得到特徵）。回傳 (RGBA, 部件範圍 bool)。"""
    rng = np.random.default_rng(seed)
    img = np.zeros((H, W, 4), np.uint8)
    mask = np.zeros((H, W), np.uint8)
    cv2.rectangle(mask, (60, 50), (180, 190), 1, -1)
    base = np.full((H, W, 3), (150, 60, 40), np.uint8)
    for _ in range(60):
        c = tuple(int(v) for v in rng.integers(40, 230, 3))
        cv2.circle(base, tuple(int(v) for v in rng.integers(60, 180, 2)), int(rng.integers(3, 12)), c, -1)
        cv2.line(base, tuple(int(v) for v in rng.integers(60, 180, 2)), tuple(int(v) for v in rng.integers(60, 180, 2)), c, 2)
    img[..., :3] = base
    img[..., 3] = mask * 255
    img[mask == 0] = 0
    return img, mask.astype(bool)


def transform(img, angle, scale, dx, dy):
    M = cv2.getRotationMatrix2D((W / 2, H / 2), angle, scale)
    M[:, 2] += (dx, dy)
    return cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0, 0))


@pytest.fixture
def scene():
    truth, part = textured()
    cur = truth.copy()
    hidden = np.zeros((H, W), bool)
    hidden[100:140, 60:181] = True  # 被別的部件擋住的一條
    cur[hidden & part, :3] = (30, 60, 200)  # 原圖在那裡畫的是遮擋物
    ref = transform(truth, 17, 1.15, 12, -8)  # 參考圖：同一個部件，完整露出，但轉了角度、大一點、移了位置
    return truth, cur, part & ~hidden, hidden & part, ref


def test_similarity_transform_recovers_the_hidden_strip(scene):
    truth, cur, vis, hidden, ref = scene
    cand, m = reference.candidate(cur, vis, ref, ref[..., 3])
    assert cand is not None, m
    assert abs(m["scale"] - 1 / 1.15) < 0.03 and abs(abs(m["angle"]) - 17) < 1.5
    inner = cv2.erode(hidden.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool)
    err = np.abs(cand[..., :3].astype(int) - truth[..., :3]).mean(-1)[inner & (cand[..., 3] > 128)]
    assert err.mean() < 25 and (cand[..., 3] > 128)[inner].mean() > 0.95


def test_a_different_part_is_rejected(scene):
    _, cur, vis, _, _ = scene
    other, _ = textured(seed=5)
    cand, m = reference.candidate(cur, vis, transform(other, 10, 1.0, 0, 0), other[..., 3])
    assert cand is None and "reason" in m


def test_reference_of_another_color_scheme_fails_material(scene):
    truth, cur, vis, _, ref = scene
    recolored = ref.copy()
    recolored[..., :3] = 255 - recolored[..., :3]  # 結構一樣、配色完全不同（換了衣服）
    cand, m = reference.candidate(cur, vis, recolored, recolored[..., 3])
    assert cand is None


def test_blurred_reference_fails_material(scene):
    _, cur, vis, _, ref = scene
    blurred = ref.copy()
    blurred[..., :3] = cv2.GaussianBlur(ref[..., :3], (0, 0), 1.5)  # 還對得上，但糊了
    cand, m = reference.candidate(cur, vis, blurred, ref[..., 3])
    assert cand is None and m.get("material", 1) < reference.SHARP_MIN, m


def test_alignment_never_touches_the_network(scene, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("參考圖對位不可以連網")
    monkeypatch.setattr(socket, "socket", boom)
    _, cur, vis, _, ref = scene
    reference.candidate(cur, vis, ref, ref[..., 3])
