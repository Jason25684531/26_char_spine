import json
from pathlib import Path

import pytest

from character_to_spine import spine38_runtime as rt


def _touch(p):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x")
    return p


def test_detect_prefers_env_then_portable_then_program_files(tmp_path, monkeypatch):
    monkeypatch.setenv("C2S_RUNTIME", str(tmp_path / "c2s" / "runtime"))
    env_java = _touch(tmp_path / "envjava" / "java.exe")
    portable = _touch(tmp_path / "c2s" / "java" / "jdk8" / "bin" / "java.exe")
    pf = _touch(tmp_path / "pf" / "Eclipse Adoptium" / "jdk-17" / "bin" / "java.exe")
    monkeypatch.setattr(rt, "_java_version", lambda j: "fake")
    base = {"PATH": "", "ProgramFiles": str(tmp_path / "pf")}
    assert rt.detect({**base, "C2S_JAVA": str(env_java)})["java"] == str(env_java)
    assert rt.detect(base)["java"] == str(portable)
    portable.unlink()
    assert Path(rt.detect(base)["java"]) == pf


def test_detect_jar_env_then_shared_runtime_and_hash(tmp_path, monkeypatch):
    monkeypatch.setenv("C2S_RUNTIME", str(tmp_path / "c2s" / "runtime"))
    monkeypatch.setattr(rt, "_find_java", lambda env: None)
    shared = _touch(tmp_path / "c2s" / "viewer" / rt.VIEWER_JAR)
    other = _touch(tmp_path / "other.jar")
    got = rt.detect({"C2S_SKELETON_VIEWER": str(other)})
    assert got["jar"] == str(other) and got["jar_ok"] is False
    assert rt.detect({})["jar"] == str(shared)


def test_sample_blocked_without_java_or_jar(tmp_path, monkeypatch):
    monkeypatch.setattr(rt, "detect", lambda env=None: {"java": None, "java_version": None, "jar": None, "jar_ok": False})
    got = rt.sample(tmp_path / "character.json")
    assert got["status"] == "BLOCKED" and "Java" in got["detail"]


MINI = {
    "skeleton": {"spine": "3.8.99"},
    "bones": [{"name": "root"}, {"name": "arm", "parent": "root", "x": 10, "y": 5, "rotation": 30},
              {"name": "hand", "parent": "arm", "x": 50}],
    "slots": [{"name": "arm", "bone": "arm", "attachment": "arm"}],
    "skins": [{"name": "default", "attachments": {"arm": {"arm": {"width": 10, "height": 10}}}}],
    "animations": {"wave": {"bones": {"arm": {
        "rotate": [{"time": 0, "angle": 0, "curve": 0.25, "c2": 0, "c3": 0.75, "c4": 1}, {"time": 1, "angle": 90}],
        "translate": [{"time": 0, "x": 0, "y": 0}, {"time": 0.5, "x": 20, "y": -10, "curve": "stepped"},
                      {"time": 1, "x": 0, "y": 0}]}}}},
}


def test_official_runtime_samples_keyframes(tmp_path):
    info = rt.detect()
    if not (info["java"] and info["jar_ok"]):
        pytest.skip("沒有 Java 或 Skeleton Viewer 3.8.99 jar")
    folder = tmp_path / "转场2"  # cp950 無法表示的路徑
    folder.mkdir()
    (folder / "character.json").write_text(json.dumps(MINI), encoding="utf-8")
    got = rt.sample(folder / "character.json", fps=4)
    anim = got["animations"]["wave"]
    assert got["bones"] == ["root", "arm", "hand"] and anim["duration"] == 1.0
    assert anim["times"] == [0.0, 0.25, 0.5, 0.75, 1.0]
    import math
    for i, (rot, x, y) in {0: (30, 10, 5), 2: (75, 30, -5), 4: (120, 10, 5)}.items():
        wx, wy, a, b, c, d = anim["frames"][i][1]
        assert (wx, wy) == pytest.approx((x, y), abs=1e-3)
        assert (a, c) == pytest.approx((math.cos(math.radians(rot)), math.sin(math.radians(rot))), abs=1e-3)
    hx, hy = anim["frames"][0][2][:2]  # hand = arm 沿 30° 走 50
    assert (hx, hy) == pytest.approx((10 + 50 * math.cos(math.radians(30)), 5 + 50 * math.sin(math.radians(30))), abs=1e-3)


def test_official_runtime_samples_given_times(tmp_path):
    info = rt.detect()
    if not (info["java"] and info["jar_ok"]):
        pytest.skip("沒有 Java 或 Skeleton Viewer 3.8.99 jar")
    (tmp_path / "character.json").write_text(json.dumps(MINI), encoding="utf-8")
    anim = rt.sample(tmp_path / "character.json", fps=4, times={"wave": [0.0, 0.37, 1.0]})["animations"]["wave"]
    assert anim["times"] == pytest.approx([0.0, 0.37, 1.0]) and len(anim["frames"]) == 3
