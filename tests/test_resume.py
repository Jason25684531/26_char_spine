"""c2s run --resume：中斷後只做還沒完成或輸入變了的階段，結果與一次跑完相同。"""
import json
import shutil

import numpy as np
import pytest
from PIL import Image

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


def _layer_hashes(wd):
    return {f.name: f.read_bytes() for f in sorted((wd / "layers").rglob("*.png"))}


@pytest.mark.parametrize("again", ["high", "standard"])
def test_finished_high_project_resumes_without_rewriting(synth, tmp_path, monkeypatch, again):
    """做完的 High 專案再 --resume（帶或不帶 --quality high）：全部跳過，圖層不變，也不被降成 Standard。"""
    img = synth("synth_a")[0]
    wd = tmp_path / "w"
    pipeline.run(img, "happy", workdir=wd, resume=True, quality="high")
    before = _layer_hashes(wd)
    calls = count_calls(monkeypatch, ["prepare", "expose"])
    result = pipeline.run(img, "happy", workdir=wd, resume=True, quality=again, guard=True)
    assert calls == {"prepare": 0, "expose": 0}
    assert sorted(result["skipped"]) == sorted(n for n, _ in pipeline.STAGES)
    assert _layer_hashes(wd) == before
    assert load_json(wd / "metadata.json")["quality"] == "high"


def test_resume_sees_repairs_in_the_overrides_next_to_parts_elsewhere(synth, tmp_path, monkeypatch):
    """--parts 在別的資料夾：人工修補圖放在那裡的 <圖名>.overrides/（流程實際讀的位置），--resume 要重做拆圖並用上它。"""
    img = synth("synth_a")[0]
    parts = tmp_path / "p" / f"{img.stem}.parts.json"
    parts.parent.mkdir()
    parts.write_bytes(img.with_suffix(".parts.json").read_bytes())
    shutil.copytree(img.with_name(f"{img.stem}_masks"), parts.with_name(f"{img.stem}_masks"))  # 部件遮罩以 parts.json 所在處為準
    wd = tmp_path / "w"
    pipeline.run(img, "happy", workdir=wd, parts=parts, resume=True)
    e = next(e for e in load_json(wd / "metadata.json")["parts"] if "file" in e and e.get("role") not in ("ground", "effect"))
    layer = np.array(Image.open(wd / e["file"]).convert("RGBA"))
    layer[layer[..., 3] > 0, :3] = (255, 0, 255)
    (tmp_path / "p" / f"{img.stem}.overrides").mkdir()
    Image.fromarray(layer).save(tmp_path / "p" / f"{img.stem}.overrides" / f"{e['name']}.png")
    calls = count_calls(monkeypatch, ["prepare"])
    pipeline.run(img, "happy", workdir=wd, parts=parts, resume=True)
    assert calls == {"prepare": 1}
    after = np.array(Image.open(wd / e["file"]).convert("RGBA"))
    assert (after[after[..., 3] > 0, :3] == (255, 0, 255)).all(-1).any()


def test_code_fingerprint_covers_compiled_modules(tmp_path):
    """編譯版核心只有 .pyd：程式指紋也要涵蓋它，否則換了核心仍沿用舊成果（C2 線）。"""
    (tmp_path / "pipeline.pyd").write_bytes(b"build 1")
    first = pipeline._code_id(tmp_path)
    (tmp_path / "pipeline.pyd").write_bytes(b"build 2")
    assert pipeline._code_id(tmp_path) != first
