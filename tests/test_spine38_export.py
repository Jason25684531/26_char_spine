"""spec: spine-exporter（3.8.99 輸出與曲線轉換）"""
import hashlib

import numpy as np
import pytest

from character_to_spine import C2SError, load_json, save_json, spine_exporter
from character_to_spine.preview import _sample, _sample38
from character_to_spine.spine_exporter import TOLERANCE, build_skeleton, export

RIG = {"bbox": [0, 0, 10, 10], "origin": [5, 10], "bones": [{"name": "root"}, {"name": "b", "parent": "root"}],
       "slots": [], "attachments": {}}


def make(tmp_path, timelines):
    save_json(tmp_path / "rig.json", RIG)
    save_json(tmp_path / "animations.json", {"idle": {"bones": {"b": timelines}}})
    return tmp_path


def convert(tmp_path, timelines):
    stats = {}
    (kind,) = timelines
    out = build_skeleton(make(tmp_path, timelines), stats=stats)["animations"]["idle"]["bones"]["b"][kind]
    return out, stats


def max_diff(src, out, kind, end):
    """3.8 取樣（輸出）與 4.x 三次曲線（來源）在 1/600 秒間隔上的最大差。"""
    chans = [("value", "angle")] if kind == "rotate" else [("x", "x"), ("y", "y")]
    return max(abs(_sample(src, kind, t)[a] - _sample38(out, kind, t)[b])
               for t in np.linspace(0, end, 601) for a, b in chans)


def test_rotate_exact_conversion(tmp_path):
    src = [{"value": 0, "curve": [0.25, 0, 0.75, 1]}, {"time": 1.0, "value": 1, "curve": [1.1, 1, 1.4, 0.4]},
           {"time": 1.5, "value": 0.4}]
    out, stats = convert(tmp_path, {"rotate": src})
    assert [k.get("time", 0) for k in out] == [0, 1.0, 1.5] and [k["angle"] for k in out] == [0, 1, 0.4]
    assert stats["added_keys"] == 0
    assert [out[0][c] for c in ("curve", "c2", "c3", "c4")] == pytest.approx([0.25, 0, 0.75, 1])
    assert [out[1][c] for c in ("curve", "c2", "c3", "c4")] == pytest.approx([0.2, 0, 0.8, 1])
    assert all("value" not in k and not isinstance(k.get("curve"), list) for k in out)
    assert max_diff(src, out, "rotate", 1.5) <= TOLERANCE["rotate"]


def test_single_channel_polyline_error_is_subdivided(tmp_path):
    """3.8 以 10 段折線近似曲線：幅度大時單 channel 也要細分，原關鍵格保留、仍是 bezier。"""
    src = [{"value": 0, "curve": [0.25, 0, 0.75, 30]}, {"time": 1.0, "value": 30}]
    out, stats = convert(tmp_path, {"rotate": src})
    assert stats["added_keys"] > 0 and out[0]["angle"] == 0 and out[-1] == {"time": 1.0, "angle": 30}
    assert all(isinstance(k["curve"], float) for k in out[:-1])
    assert max_diff(src, out, "rotate", 1.0) <= TOLERANCE["rotate"] + 1e-9


def test_proportional_and_constant_channels_are_exact(tmp_path):
    same = [{"x": 0, "y": 0, "curve": [0.3, 0, 0.6, 0.5, 0.3, 0, 0.6, -1]}, {"time": 0.9, "x": 0.5, "y": -1}]
    flat = [{"x": 0, "y": 5, "curve": [0.3, 0, 0.6, 1, 0.1, 5, 0.2, 5]}, {"time": 0.9, "x": 1, "y": 5}]
    for src in (same, flat):
        out, stats = convert(tmp_path, {"translate": src})
        assert len(out) == 2 and stats["added_keys"] == 0
        assert out[0]["curve"] == pytest.approx(1 / 3) and out[0]["c3"] == pytest.approx(2 / 3)
        assert max_diff(src, out, "translate", 0.9) <= TOLERANCE["translate"]


def test_xy_different_curves_are_subdivided_within_threshold(tmp_path):
    """x 先快後慢、y 先慢後快：3.8 一條曲線表示不了，要細分；原關鍵格保留，誤差在凍結門檻內。"""
    src = [{"x": 0, "y": 0, "curve": [0.1, 2.67, 0.2, 8, 0.1, 0, 0.2, -30]},
           {"time": 0.3, "x": 8, "y": -30, "curve": [0.4, 8, 0.5, 0, 0.4, -30, 0.5, 0]},
           {"time": 0.6, "x": 0, "y": 0}]
    out, stats = convert(tmp_path, {"translate": src})
    assert stats["added_keys"] > 0 and len(out) == 3 + stats["added_keys"]
    kept = {k.get("time", 0): (k["x"], k["y"]) for k in out}
    assert all(kept[k.get("time", 0)] == (k["x"], k["y"]) for k in src)
    assert all(isinstance(k["curve"], float) for k in out[:-1])  # 細分後每段仍是 bezier，不是線性
    assert max_diff(src, out, "translate", 0.6) <= TOLERANCE["translate"] + 1e-9
    assert stats["max_error"]["translate"] <= TOLERANCE["translate"]


def test_scale_threshold(tmp_path):
    src = [{"x": 1, "y": 1, "curve": [0.1, 1.2, 0.2, 1.3, 0.1, 1, 0.2, 0.7]}, {"time": 0.3, "x": 1.3, "y": 0.7}]
    out, stats = convert(tmp_path, {"scale": src})
    assert stats["added_keys"] > 0
    assert max_diff([dict(k) for k in src], out, "scale", 0.3) <= TOLERANCE["scale"] + 1e-9


def test_rotation_over_180_degrees_keeps_direction(tmp_path):
    """3.8 RotateTimeline 走最短路徑：0→270 不插關鍵格會變成 0→-90。"""
    for src in ([{"value": 0}, {"time": 1.0, "value": 270}],
                [{"value": 0, "curve": [0.3, 0, 0.6, 270]}, {"time": 1.0, "value": 270}],
                [{"value": 0}, {"time": 1.0, "value": 180}]):
        out, stats = convert(tmp_path, {"rotate": src})
        assert stats["added_keys"] > 0
        assert all(abs(b["angle"] - a["angle"]) < 180 for a, b in zip(out, out[1:]))
        assert ("curve" in out[0]) == ("curve" in src[0])  # 線性維持線性、bezier 維持 bezier
        assert max_diff(src, out, "rotate", 1.0) <= TOLERANCE["rotate"] + 1e-9


def rotate_diff(src, out, end):
    """世界朝向的差：以 360° 為模比較。"""
    return max(abs((_sample(src, "rotate", t)["value"] - _sample38(out, "rotate", t)["angle"] + 180) % 360 - 180)
               for t in np.linspace(0, end, 601))


@pytest.mark.parametrize("src", [
    [{"value": 0}, {"time": 1.0, "value": 180}],
    [{"value": 0, "curve": [0.3, 0, 0.6, 180]}, {"time": 1.0, "value": 180}],
    [{"value": 0}, {"time": 1.0, "value": 540}],
    [{"value": 0, "curve": [0.3, 0, 0.6, 540]}, {"time": 1.0, "value": 540}],
    [{"value": 30, "curve": [0.25, 50, 0.75, 10]}, {"time": 1.0, "value": 30}],
], ids=["linear180", "bezier180", "linear540", "bezier540", "same_ends_bump"])
def test_rotate_edge_cases_match_4x(tmp_path, src):
    out, _ = convert(tmp_path, {"rotate": src})
    assert rotate_diff(src, out, 1.0) <= TOLERANCE["rotate"] + 1e-9


def test_translate_same_ends_with_bump_is_subdivided(tmp_path):
    src = [{"x": 2, "y": -1, "curve": [0.2, 6, 0.4, -2, 0.2, 3, 0.4, -1]}, {"time": 0.6, "x": 2, "y": -1}]
    out, stats = convert(tmp_path, {"translate": src})
    assert stats["added_keys"] > 0
    assert max_diff(src, out, "translate", 0.6) <= TOLERANCE["translate"] + 1e-9


def test_export_writes_json_last(workcopy, monkeypatch):
    wd = workcopy("synth_b")
    monkeypatch.setattr(spine_exporter, "find_spine", lambda: (None, False))
    export(wd)
    spine = wd / "spine"
    j = (spine / "character.json").stat().st_mtime_ns
    assert all(j >= p.stat().st_mtime_ns for p in [spine / "character.atlas", *spine.glob("character*.png")])


def test_stepped_and_linear_kept(tmp_path):
    src = [{"x": 0, "y": 0, "curve": "stepped"}, {"time": 0.5, "x": 3, "y": 1}, {"time": 1.0, "x": 0, "y": 0}]
    out, stats = convert(tmp_path, {"translate": src})
    assert out == src and stats["added_keys"] == 0


def test_unrepresentable_segment_fails_with_location(tmp_path):
    src = [{"x": 0, "y": 0, "curve": [0.005, 300, 0.01, 300, 0.005, 0, 0.01, -300]}, {"time": 0.03, "x": 300, "y": -300}]
    with pytest.raises(C2SError, match=r"idle/b/translate.*t=0\.0000"):
        build_skeleton(make(tmp_path, {"translate": src}))


def test_rejects_4x_without_writing(workcopy, monkeypatch):
    wd = workcopy("synth_a")
    (wd / "spine" / "character.json").unlink()
    monkeypatch.setattr(spine_exporter, "find_spine", lambda: (None, False))
    with pytest.raises(C2SError, match="3.8.x"):
        export(wd, "4.3.26")
    assert not (wd / "spine" / "character.json").exists()


def test_export_is_38_and_keeps_sources(workcopy, monkeypatch):
    wd = workcopy("synth_b")
    monkeypatch.setattr(spine_exporter, "find_spine", lambda: (None, False))
    files = [wd / "rig.json", wd / "animations.json", *sorted((wd / "layers").glob("*.png"))]
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    r = export(wd)
    assert {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in files} == before
    s = load_json(wd / "spine" / "character.json")
    assert s["skeleton"]["spine"] == "3.8.99" and r["spine_version"] == "3.8.99"
    keys = [k for a in s["animations"].values() for tl in a["bones"].values() for ks in tl.values() for k in ks]
    assert keys and not any("value" in k or isinstance(k.get("curve"), list) for k in keys)
    assert load_json(wd / "export_report.json")["added_keys"] == r["added_keys"] >= 0
    assert (wd / "spine" / "character.atlas").exists()
