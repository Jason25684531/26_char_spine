"""scripts/release 的 v1.5.0 驗收腳本：純函式行為（不需 Java、不開 Viewer 視窗）。

涵蓋 baseline、parity、render_compare、migrate、viewer_evidence、viewer_sync_test、assistant_evidence。
"""
import copy
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts" / "release"))
import baseline  # noqa: E402
import migrate  # noqa: E402
import parity  # noqa: E402
import render_compare  # noqa: E402

BONES = ["root", "body"]
SKEL = {"slots": [{"name": "body", "bone": "body", "attachment": "body"}],
        "skins": [{"attachments": {"body": {"body": {"x": 10, "y": 0, "width": 4, "height": 2}}}}]}
IDENT = [0, 0, 1, 0, 0, 1]


def test_baseline_corners_translate_and_rotate():
    moved = baseline.corners(SKEL, [IDENT, [100, 50, 1, 0, 0, 1]], BONES)
    assert moved == [[[108, 49], [112, 49], [112, 51], [108, 51]]]
    # 骨頭轉 90 度：本地 (x, y) → 世界 (-y, x)
    rotated = baseline.corners(SKEL, [IDENT, [0, 0, 0, -1, 1, 0]], BONES)
    assert np.allclose(rotated, [[[1, 8], [1, 12], [-1, 12], [-1, 8]]])


def _samples(frames):
    return {"bones": BONES, "slots": SKEL["slots"],
            "setup": [{"name": b, "parent": None, "x": 0, "y": 0, "rotation": 0, "scaleX": 1, "scaleY": 1} for b in BONES],
            "animations": {"idle": {"duration": 1.0, "times": [0, 0.5, 1.0], "frames": frames}}}


def test_parity_identical_samples_pass_and_offset_fails():
    frames = [[IDENT, [0, y, 1, 0, 0, 1]] for y in (0, 1, 0)]
    old = _samples(frames)
    rows, errs = parity.compare("c", old, copy.deepcopy(old), SKEL, SKEL)
    assert errs == [] and [r["status"] for r in rows] == ["PASS"]

    shifted = copy.deepcopy(old)
    shifted["animations"]["idle"]["frames"][1][1][0] += 1.0  # 中間格 body 偏 1 px（> 0.5 px 門檻）
    rows, errs = parity.compare("c", old, shifted, SKEL, SKEL)
    assert errs == [] and rows[0]["status"] == "FAIL"
    assert rows[0]["pos_px"] == pytest.approx(1.0) and rows[0]["pos_at"] == ("body", 0.5)
    assert rows[0]["corner_px"] == pytest.approx(1.0)


def test_parity_structure_reports_renamed_bone():
    old = _samples([[IDENT, IDENT]])
    new = copy.deepcopy(old)
    new["bones"] = ["root", "torso"]
    assert any("骨頭名稱不同" in e for e in parity.structure(old, new))


def test_render_compare_frame_diff_ratio_over_covered_pixels():
    img = np.full((10, 10, 3), 200, np.uint8)
    alpha = np.zeros((10, 10))
    alpha[:5] = 1  # 50 個像素有畫到
    other = img.copy()
    other[0, 0] = 230  # 差 30 > 24
    other[0, 1] = 210  # 差 10，不算
    peak, ratio, _ = render_compare.frame_diff(img, alpha, other, alpha)
    assert peak == 30 and ratio == pytest.approx(1 / 50)
    assert ratio > render_compare.RATIO
    assert render_compare.frame_diff(img, alpha, img, alpha)[:2] == (0, 0.0)


def test_migrate_hashes_detect_changed_source(tmp_path):
    (tmp_path / "layers").mkdir()
    (tmp_path / "parts.json").write_text("{}", encoding="utf-8")
    (tmp_path / "layers" / "a.png").write_bytes(b"one")
    (tmp_path / "spine").mkdir()
    (tmp_path / "spine" / "character.json").write_text("{}", encoding="utf-8")  # 輸出物，不在核對範圍
    before = migrate.hashes(tmp_path)
    assert set(before) == {"parts.json", "layers/a.png"}

    (tmp_path / "spine" / "character.json").write_text('{"x": 1}', encoding="utf-8")
    assert migrate.hashes(tmp_path) == before
    (tmp_path / "layers" / "a.png").write_bytes(b"two")
    after = migrate.hashes(tmp_path)
    assert [k for k in before if before[k] != after[k]] == ["layers/a.png"]


@pytest.mark.skipif(sys.platform != "win32", reason="viewer_evidence 載入 user32")
def test_viewer_evidence_white_block_and_checks():
    import viewer_evidence as ve

    def frame(dx, white=0):
        f = np.full((100, 100, 3), 128, np.uint8)
        f[10:30, 10 + dx:30 + dx] = 0
        if white:
            f[50:50 + white, 50:50 + white] = 255
        return f

    assert ve.white_block(frame(0, 32)) and not ve.white_block(frame(0, 31))
    ok, stats = ve.checks([frame(dx) for dx in (0, 10, 20)], alive=True, expect=1.0)
    ok.pop("period_matches")  # 三格不足以量週期；週期判定由真實擷取驗證
    assert ok == {"non_empty": True, "no_white_block": True, "moving": True, "process_alive": True}
    assert stats["frames"] == 3
    bad, _ = ve.checks([frame(0, 40)] * 3, alive=False, expect=1.0)
    bad.pop("period_matches")
    assert bad == {"non_empty": True, "no_white_block": False, "moving": False, "process_alive": False}


@pytest.mark.skipif(sys.platform != "win32", reason="viewer_sync_test 經 viewer_evidence 載入 user32")
def test_viewer_sync_test_measurements():
    import viewer_sync_test as vst

    def frame(size, mark=False):
        f = np.full((100, 100, 3), 128, np.uint8)
        f[10:10 + size, 10:10 + size] = vst.MARK if mark else 0
        return f

    assert vst.marker_count([frame(5), frame(4, mark=True)]) == 16  # 只看最後一格
    assert vst.marker_count([frame(4, mark=True), frame(5)]) == 0
    assert vst.envelope([frame(10), frame(20)]) > vst.envelope([frame(10), frame(10)])

    anims = {"idle": {"bones": {"body": {"rotate": [{"time": 0.5, "value": 10, "curve": [0.1, 2, 0.2, 4]}],
                                         "scale": [{"time": 1.0, "x": 1.1, "y": 1.1}]}}}}
    vst.scale_anim(anims, "idle", amp=2, slow=3)
    rot, scale = anims["idle"]["bones"]["body"]["rotate"][0], anims["idle"]["bones"]["body"]["scale"][0]
    assert rot["time"] == 1.5 and rot["value"] == 20
    assert rot["curve"] == pytest.approx([0.3, 4, 0.6, 8])
    assert scale == {"time": 3.0, "x": 1.1, "y": 1.1}  # 縮放不放大幅度


@pytest.mark.skipif(sys.platform != "win32", reason="assistant_evidence 經 viewer_evidence 載入 user32")
def test_assistant_evidence_stats_and_consistency(tmp_path):
    import hashlib
    import json

    import assistant_evidence as ae
    anim = {"bones": {"a": {"rotate": [{"time": 0, "angle": 3}, {"time": 1.2, "angle": -7.5}]},
                      "b": {"translate": [{"time": 2.4, "x": 1}]}}}
    (tmp_path / "c.json").write_text(json.dumps({"animations": {"happy": anim}}), encoding="utf-8")
    assert ae.happy_stats(tmp_path / "c.json") == (7.5, 2.4)
    spine = tmp_path / "wd" / "spine"
    spine.mkdir(parents=True)
    files = {}
    for name in ("character.json", "character.atlas", "character.png"):
        (spine / name).write_bytes(name.encode())
        files[name] = hashlib.sha256(name.encode()).hexdigest()
    (spine / "viewer_state.json").write_text(json.dumps({"published": {"files": files}}), encoding="utf-8")
    assert ae.published_consistent(tmp_path / "wd")
    (spine / "character.png").write_bytes(b"changed")
    assert not ae.published_consistent(tmp_path / "wd")
    f = np.zeros((4, 4, 3), np.uint8)
    f[0, :2] = (250, 5, 250)
    assert ae.color_px(f, (255, 0, 255)) == 2
