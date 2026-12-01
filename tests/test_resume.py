"""c2s run --resume：中斷後只做還沒完成或輸入變了的階段，結果與一次跑完相同。"""
import json

import pytest

from character_to_spine import load_json, pipeline

OUTPUTS = ("animations.json", "rig.json", "metadata.json", "spine/character.json", "validation_report.json")


class Stop(Exception):
    pass


def count_calls(monkeypatch, names):
    calls = {n: 0 for n in names}
    for n in names:
        real = getattr(pipeline, n)

        def wrapped(*a, _real=real, _n=n, **k):
            calls[_n] += 1
            return _real(*a, **k)
        monkeypatch.setattr(pipeline, n, wrapped)
    return calls


def snapshot(wd):
    return {f: (wd / f).read_bytes() for f in OUTPUTS}


def test_resume_after_interruption_matches_full_run(synth, tmp_path, monkeypatch):
    img = synth("synth_a")[0]
    full = tmp_path / "full"
    pipeline.run(img, "happy", workdir=full)

    wd = tmp_path / "resumed"
    real_animate = pipeline.build_animations

    def die(*a, **k):
        raise Stop("被終止")
    monkeypatch.setattr(pipeline, "build_animations", die)
    with pytest.raises(Stop):
        pipeline.run(img, "happy", workdir=wd, resume=True)
    monkeypatch.setattr(pipeline, "build_animations", real_animate)

    calls = count_calls(monkeypatch, ["analyze", "prepare", "build_rig", "build_animations", "refine"])
    result = pipeline.run(img, "happy", workdir=wd, resume=True)
    assert calls == {"analyze": 0, "prepare": 0, "build_rig": 0, "build_animations": 1, "refine": 1}
    assert result["status"] == load_json(full / "validation_report.json")["status"]
    assert sorted(result["skipped"]) == ["analyze", "prepare", "rig"]
    ours, theirs = snapshot(wd), snapshot(full)
    for f in ("animations.json", "rig.json"):
        assert ours[f] == theirs[f], f


def test_resume_reruns_from_the_stage_whose_input_changed(synth, tmp_path, monkeypatch):
    img = synth("synth_b")[0]
    wd = tmp_path / "w"
    pipeline.run(img, "happy", workdir=wd, resume=True)
    calls = count_calls(monkeypatch, ["analyze", "prepare", "build_rig", "refine"])
    pipeline.run(img, "happy", workdir=wd, resume=True)  # 什麼都沒變：全部跳過
    assert calls == {"analyze": 0, "prepare": 0, "build_rig": 0, "refine": 0}

    sidecar = img.with_suffix(".parts.json")
    doc = json.loads(sidecar.read_text(encoding="utf-8"))
    doc["parts"][0]["motion"] = 0.5  # 改 parts.json：從分析開始重做
    sidecar.write_text(json.dumps(doc), encoding="utf-8")
    try:
        pipeline.run(img, "happy", workdir=wd, resume=True)
        assert calls == {"analyze": 1, "prepare": 1, "build_rig": 1, "refine": 1}
    finally:
        doc["parts"][0].pop("motion")
        sidecar.write_text(json.dumps(doc), encoding="utf-8")


def test_resume_reruns_when_an_output_was_deleted(synth, tmp_path, monkeypatch):
    img = synth("synth_a")[0]
    wd = tmp_path / "w"
    pipeline.run(img, "happy", workdir=wd, resume=True)
    (wd / "rig.json").unlink()
    calls = count_calls(monkeypatch, ["prepare", "build_rig", "build_animations"])
    pipeline.run(img, "happy", workdir=wd, resume=True)
    assert calls == {"prepare": 0, "build_rig": 1, "build_animations": 1}


def test_without_resume_everything_runs(synth, tmp_path, monkeypatch):
    img = synth("synth_a")[0]
    wd = tmp_path / "w"
    pipeline.run(img, "happy", workdir=wd, resume=True)
    calls = count_calls(monkeypatch, ["analyze", "prepare"])
    pipeline.run(img, "happy", workdir=wd)
    assert calls == {"analyze": 1, "prepare": 1}


def test_resume_reruns_everything_when_the_code_changed(synth, tmp_path, monkeypatch):
    """同版本號但程式改了（開發中、或重新打包的安裝包）：舊成果是舊程式算的，續跑不能沿用。"""
    img = synth("synth_a")[0]
    wd = tmp_path / "w"
    pipeline.run(img, "happy", workdir=wd, resume=True)
    monkeypatch.setattr(pipeline, "CODE_ID", "some-other-build")
    calls = count_calls(monkeypatch, ["analyze", "prepare"])
    pipeline.run(img, "happy", workdir=wd, resume=True)
    assert calls == {"analyze": 1, "prepare": 1}


def test_code_fingerprint_covers_compiled_modules(tmp_path):
    """編譯版核心只有 .pyd：程式指紋也要涵蓋它，否則換了核心仍沿用舊成果（C2 線）。"""
    (tmp_path / "pipeline.pyd").write_bytes(b"build 1")
    first = pipeline._code_id(tmp_path)
    (tmp_path / "pipeline.pyd").write_bytes(b"build 2")
    assert pipeline._code_id(tmp_path) != first
