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


def test_cli_records_attempts_refuses_useless_retries_and_keeps_a_budget(tmp_path, monkeypatch, capsys):
    """Skill 的「自己檢查並修正」流程經由 c2s repair-log 使用這份紀錄：每次嘗試都記下，同方法同輸入沒採用過就不再試，
    同一個問題有次數與時間預算，紀錄存在工作目錄（中斷後接續）。"""
    import json
    from character_to_spine import cli
    monkeypatch.chdir(tmp_path)
    wd = tmp_path / "w"
    wd.mkdir()

    def c2s(*args):
        code = cli.main(["repair-log", "-w", str(wd), *args])
        return code, json.loads(capsys.readouterr().out or "{}")
    ask = lambda inp: c2s("allowed", "--key", "arm_l:mask", "--strategy", "parts_polygon", "--input", inp, "--max-attempts", "2")[1]
    assert ask("h1")["allowed"]
    assert c2s("add", "--key", "arm_l:mask", "--strategy", "parts_polygon", "--input", "h1", "--before", "5", "--after", "6",
               "--seconds", "30", "--changes", "arm_l 多邊形往外 4 px", "--new-issue", "seam:arm_l+body")[0] == 0
    no = ask("h1")
    assert not no["allowed"] and "同一份輸入" in no["reason"] and no["attempts_left"] == 1
    assert ask("h2")["allowed"]
    c2s("add", "--key", "arm_l:mask", "--strategy", "parts_polygon", "--input", "h2", "--before", "5", "--after", "2",
        "--seconds", "40", "--adopted")
    no = ask("h3")
    assert not no["allowed"] and "次數用完" in no["reason"] and no["best"]["input"] == "h2"
    listed = c2s("list", "--key", "arm_l:mask")[1]
    assert [a["input"] for a in listed["attempts"]] == ["h1", "h2"] and listed["attempts"][0]["new_issues"] == ["seam:arm_l+body"]
    assert c2s("add", "--key", "arm_l:mask")[0] == 1  # 缺欄位：不記
    assert len(c2s("list")[1]["attempts"]) == 2


# v1.5.1 美術回修腳本直接寫進 repair_history.json 的格式（沒有 key 與 input，以 defects 列出缺陷編號）
ART = {"id": "R1", "defects": ["D-01", "D-02"], "change": "重拆手臂", "strategy": "parts_polygon", "before": 3, "after": 1,
       "new_problems": [], "seconds": 120, "adopted": True}


def _tree(wd):
    import hashlib
    return {p.relative_to(wd).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(wd.rglob("*")) if p.is_file()}


def _history(tmp_path, monkeypatch, attempts=None, text=None):
    import json
    monkeypatch.chdir(tmp_path)
    wd = tmp_path / "w"
    wd.mkdir()
    (wd / repair_log.HISTORY).write_text(text or json.dumps(
        {"character": "w", "attempts": attempts, "total_attempts": len(attempts), "total_seconds": 1}, ensure_ascii=False), encoding="utf-8")
    (wd / "c2s_error.log").write_text("上一次別的指令失敗的紀錄", encoding="utf-8")  # list 不能刪也不能改寫它
    return wd


def test_list_reads_the_old_art_format_labels_it_and_writes_nothing(tmp_path, monkeypatch, capsys):
    """01_magician 的情境：紀錄是美術回修腳本寫的、沒有 key。照讀並標出格式，不補 key，不寫也不刪任何檔。"""
    import json
    from character_to_spine import cli
    now = {"key": "arm_l:mask", "strategy": "grow_mask", "input": "h1", "before": 5, "after": 6, "seconds": 30, "adopted": False,
           "changes": "", "new_issues": [], "time": "2026-12-01T10:00:00"}
    wd = _history(tmp_path, monkeypatch, [ART, {**ART, "id": "R2", "withdrawn": True}, now])
    before = _tree(wd)
    capsys.readouterr()
    assert cli.main(["repair-log", "list", "-w", str(wd)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert [a["format"] for a in out["attempts"]] == ["art_notes", "art_notes", "c2s"]
    assert {k: v for k, v in out["attempts"][1].items() if k != "format"} == {**ART, "id": "R2", "withdrawn": True}
    assert "key" not in out["attempts"][0]
    assert cli.main(["repair-log", "list", "-w", str(wd), "--key", "arm_l:mask"]) == 0
    assert [a["input"] for a in json.loads(capsys.readouterr().out)["attempts"]] == ["h1"]
    assert cli.main(["repair-log", "allowed", "-w", str(wd), "--key", "arm_l:mask", "--strategy", "grow_mask", "--input", "h2"]) == 0
    assert json.loads(capsys.readouterr().out)["attempts_left"] == 2  # 舊格式沒有 key，不算進任何問題的預算
    assert _tree(wd) == before


@pytest.mark.parametrize("bad, where", [
    ([ART, {"part": "arm_l", "note": "隨手寫的"}], "第 2 筆"),
    ([ART, "R3"], "第 2 筆"),
    (None, "JSON"),
])
def test_unrecognized_record_is_reported_with_file_and_index_and_nothing_is_written(tmp_path, monkeypatch, capsys, bad, where):
    from character_to_spine import cli
    wd = _history(tmp_path, monkeypatch, bad, text=None if bad else '{"attempts": [')
    before = _tree(wd)
    capsys.readouterr()
    assert cli.main(["repair-log", "list", "-w", str(wd)]) == 1
    err = capsys.readouterr().err
    assert str(wd / repair_log.HISTORY) in err.replace("\\\\", "\\") and where in err, err
    assert _tree(wd) == before
    # 寫入端：add 不在認不得的紀錄後面接一筆（以前會把整份檔重寫成只剩 attempts）
    assert cli.main(["repair-log", "add", "-w", str(wd), "--key", "arm_l:mask", "--strategy", "s", "--input", "h",
                     "--before", "1", "--after", "0", "--seconds", "1"]) == 1
    assert _tree(wd)[repair_log.HISTORY] == before[repair_log.HISTORY]
