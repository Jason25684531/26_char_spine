"""spec（skill-v1-4-1-delivery-quality）：skill-packaging — 確定性操作由腳本完成（scripts/summary.py）"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUMMARY = ROOT / "skills" / "character-to-spine" / "scripts" / "summary.py"


def summary(wd):
    r = subprocess.run([sys.executable, str(SUMMARY), str(wd)], capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout


def test_summary_matches_validation_report(workcopy):
    wd = workcopy("synth_a")
    report = json.loads((wd / "validation_report.json").read_text(encoding="utf-8"))
    meta = json.loads((wd / "metadata.json").read_text(encoding="utf-8"))
    manual = json.loads((wd / "missing_parts.json").read_text(encoding="utf-8"))["needs_manual"]
    code, out = summary(wd)
    assert code == 0
    assert f"整體狀態：{report['status']}" in out
    for c in report["checks"]:
        assert f"- [{c['status']}] {c['check']}：" in out
    for m in manual:
        assert f"- {m['name']}：{m['reason']}" in out
    assert "、".join(sorted(meta["exposure_scope"])) in out
    assert "沒有逐動作結論" in out or "animations" in report

    report["animations"] = {"idle": {"status": "PASS"}, "happy": {"status": "FAIL", "reasons": ["arm_r 露出破洞", "白縫"]}}
    (wd / "validation_report.json").write_text(json.dumps(report), encoding="utf-8")
    out = summary(wd)[1]
    assert "- idle：PASS\n" in out and "- happy：FAIL（arm_r 露出破洞；白縫）" in out


def test_summary_of_empty_folder_reports_not_tested(tmp_path):
    code, out = summary(tmp_path)
    assert code == 0
    assert "整體狀態：NOT_TESTED" in out and "（不存在）" in out


def test_summary_reports_viewer_state(tmp_path):
    assert "NOT_TESTED：尚未在 Skeleton Viewer 開啟" in summary(tmp_path)[1]
    (tmp_path / "spine").mkdir()
    state = {"pid": 4321, "started": "2026-11-30T10:00:00", "published": {"time": "2026-11-30T10:00:01", "files": {"character.json": "x"}}}
    (tmp_path / "spine" / "viewer_state.json").write_text(json.dumps(state), encoding="utf-8")
    out = summary(tmp_path)[1]
    assert "最後發佈：2026-11-30T10:00:01（1 個檔案）" in out and "PID 4321" in out and "c2s viewer validate" in out
