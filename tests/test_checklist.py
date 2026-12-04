"""工項清單：更新保留未給的欄位；沒有證據的 PASS 降為 NOT_TESTED；有未定狀態時不產生報告。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts" / "release"))
import checklist  # noqa: E402


def row(md, iid):
    return next(line for line in md.splitlines() if line.startswith(f"| {iid} |"))


def test_set_keeps_fields_not_given(tmp_path):
    data = tmp_path / "checklist.json"
    checklist.set_item(data, "1.4", "IN_PROGRESS", "工項清單工具", ["a.log"], "開始")
    item = checklist.set_item(data, "1.4", status="FAIL")
    assert item == {"title": "工項清單工具", "status": "FAIL", "evidence": ["a.log"], "note": "開始"}
    assert checklist.load(data)["items"]["1.4"] == item


def test_pass_without_evidence_is_not_tested(tmp_path):
    data = tmp_path / "checklist.json"
    (tmp_path / "ok.log").write_text("x", encoding="utf-8")
    checklist.set_item(data, "a", "PASS", "有證據", ["ok.log"])
    checklist.set_item(data, "b", "PASS", "沒列證據")
    checklist.set_item(data, "c", "PASS", "證據不存在", ["ok.log", "gone.log"])
    checklist.set_item(data, "d", "BLOCKED", "沒有完整版 Spine")
    pending, md = checklist.report(data, root=tmp_path)
    assert pending == []
    assert "**PASS**" in row(md, "a") and "**BLOCKED**" in row(md, "d")
    assert "**NOT_TESTED**" in row(md, "b") and "沒有列出證據" in row(md, "b")
    assert "**NOT_TESTED**" in row(md, "c") and "gone.log" in row(md, "c")
    assert "PASS 1、FAIL 0、BLOCKED 1、NOT_TESTED 2" in md


def test_report_fails_on_undecided_status(tmp_path, capsys):
    data, out = tmp_path / "checklist.json", tmp_path / "report.md"
    checklist.set_item(data, "done", "FAIL", "已結案")
    checklist.set_item(data, "running", "IN_PROGRESS", "還在跑")
    checklist.set_item(data, "blank", title="沒有狀態")
    assert checklist.main(["--data", str(data), "report", "--out", str(out)]) != 0
    err = capsys.readouterr().err
    assert "running" in err and "blank" in err and "done" not in err
    assert not out.exists()
