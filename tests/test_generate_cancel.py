"""一鍵生成可以在階段之間取消，並回到生成前（tasks 3.10）。"""
import hashlib
from pathlib import Path

from character_to_spine import pipeline
from character_to_spine_assistant import service


def _tree(wd):
    return {p.relative_to(wd).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(wd).rglob("*")) if p.is_file()}


def test_generate_cancelled_after_a_stage_rolls_back_to_before(workcopy, synth, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    wd = workcopy("synth_a")
    before, anims = _tree(wd), (wd / "animations.json").read_bytes()
    stages = []
    real = pipeline.run

    def spy(*a, before_stage=None, **k):
        return real(*a, before_stage=lambda name: stages.append(name) or before_stage(name), **k)
    monkeypatch.setattr(service.pipeline, "run", spy)
    # Walk 是新動作：animate 會重寫 animations.json；寫完之後的下一個階段開始前按取消
    r = service.generate(wd, motions=("happy", "walk"), viewer=False, image=synth("synth_a")[0],
                         cancelled=lambda: (wd / "animations.json").read_bytes() != anims)
    assert r["status"] == "cancelled" and "已還原到操作前" in r["message"], r
    assert stages[-1] == "expose" and "animate" in stages
    assert _tree(wd) == before


def test_pipeline_reports_each_stage_before_running_it(synth, tmp_path):
    seen = []
    pipeline.run(synth("synth_a")[0], "happy", workdir=tmp_path / "w", before_stage=seen.append)
    assert seen == [n for n, _ in pipeline.STAGES]
