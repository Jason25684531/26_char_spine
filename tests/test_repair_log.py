"""spec（skill-v1-5-1-full-optimization）：incremental-repair"""
import pytest

from character_to_spine import C2SError, repair_log
from character_to_spine.incremental import ROOT_CAUSES


def _d(i, **k):
    base = {"id": f"d{i}", "character": "c", "animation": "happy", "part": "sleeve_l", "t": i / 30, "bbox": [10, 20, 5, 5],
            "type": "separation", "severity": "high", "root_cause": "mask", "evidence": [f"frames/{i}.png"]}
    return repair_log.defect(**{**base, **k})


def test_a_defect_without_location_is_refused():
    with pytest.raises(C2SError, match="bbox"):
        repair_log.defect(id="x", character="c", animation="happy", part="p", t=0, type="hole", severity="low",
                          root_cause="mask", evidence=[])
    with pytest.raises(C2SError, match="不在清單"):
        _d(1, type="品質不佳")


def test_root_cause_maps_to_the_smallest_stages():
    hair = _d(1, type="hair_fragment", root_cause="layer_fragment")["stages"]
    assert not {"analyze", "rig", "animate"} & set(hair) and {"layer", "export"} <= set(hair)
    timing = _d(2, type="jitter", root_cause="timing")["stages"]
    assert not {"prepare", "layer", "expose"} & set(timing) and "animate" in timing
    assert all(s[-1] == "check" for s in ROOT_CAUSES.values())


def test_same_part_and_cause_in_20_frames_is_one_repair(tmp_path):
    defects = [_d(i) for i in range(20)] + [_d(99, part="hair", root_cause="layer_fragment", type="hair_fragment")]
    repair_log.save_defects(tmp_path, defects)
    jobs = repair_log.jobs(repair_log.load_defects(tmp_path))
    assert len(jobs) == 2
    sleeve = next(j for j in jobs if j["part"] == "sleeve_l")
    assert len(sleeve["defects"]) == 20 and len(sleeve["frames"]) == 20


def test_failed_strategy_with_same_input_is_not_retried_and_budget_keeps_best(tmp_path):
    key = "sleeve_l:mask"
    repair_log.record(tmp_path, key, "grow_mask", "h1", before=5.0, after=4.0, seconds=30, adopted=False)
    h = repair_log.record(tmp_path, key, "grow_mask", "h2", before=5.0, after=2.0, seconds=40, adopted=False)
    assert repair_log.failed_before(h, key, "grow_mask", "h1")
    assert not repair_log.failed_before(h, key, "grow_mask", "h3") and not repair_log.failed_before(h, key, "redraw", "h1")
    assert repair_log.budget_left(h, key, 2, 600) == (0, 530)
    assert repair_log.best(h, key)["input"] == "h2"


def test_resume_skips_finished_repairs(tmp_path):
    defects = [_d(1), _d(2, part="hair", root_cause="layer_fragment", type="hair_fragment")]
    job = next(j for j in repair_log.jobs(defects) if j["part"] == "sleeve_l")
    repair_log.save_defects(tmp_path, repair_log.close(defects, job, "unresolved", ["best.png"]))
    again = repair_log.load_defects(tmp_path)
    assert [j["part"] for j in repair_log.jobs(again)] == ["hair"]
    assert again[0]["status"] == "unresolved" and "best.png" in again[0]["evidence"]
