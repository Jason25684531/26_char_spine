"""spec: cross-character-acceptance（批次依試點的實際目視判定啟動、可續跑）"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import v130_batch  # noqa: E402

from character_to_spine import save_json


def pilot(tmp_path, name, review):
    wd = tmp_path / name
    wd.mkdir()
    save_json(wd / "parts.json", {"parts": []})  # source 不在別處：overrides 在工作目錄內
    att = {"source": "seethrough", "verdict": "pass", "strategy": "seethrough"}
    if review:
        att["review"] = {"verdict": review}
    save_json(wd / "overrides" / "provenance.json", {"parts": {"skirt": {"attempts": [att], "accepted": 0}}})
    return wd


def test_refuses_when_a_pilot_was_not_looked_at(tmp_path):
    p = [pilot(tmp_path, "a", "fail"), pilot(tmp_path, "b", None)]
    calls = []
    code = v130_batch.main(["x.png", "--pilots", *map(str, p), "--out", str(tmp_path / "o")], runner=lambda i, w: calls.append(i))
    assert code == 2 and calls == []


def test_a_failed_pilot_style_does_not_stop_the_batch_and_resume_skips_done(tmp_path):
    p = [pilot(tmp_path, "a", "fail"), pilot(tmp_path, "b", "pass")]
    calls = []

    def runner(img, wd):
        calls.append(img)
        return {"exit": 4 if img == "bad.png" and len(calls) < 3 else 0, "seconds": 0.1, "tail": ""}
    args = ["one.png", "bad.png", "--pilots", *map(str, p), "--out", str(tmp_path / "o")]
    assert v130_batch.main(args, runner=runner) == 0
    assert calls == ["one.png", "bad.png"]
    v130_batch.main(args, runner=runner)  # 續跑：只重跑沒完成的那張
    assert calls == ["one.png", "bad.png", "bad.png"]
    state = json.loads((tmp_path / "o" / "batch_state.json").read_text(encoding="utf-8"))
    assert state["pilots"][str(p[0])] == {"skirt": "fail"}


def test_review_on_the_adopted_attempt_counts_even_if_a_later_attempt_also_passed(tmp_path):
    wd = pilot(tmp_path, "a", "fail")
    prov = json.loads((wd / "overrides" / "provenance.json").read_text(encoding="utf-8"))
    prov["parts"]["skirt"]["attempts"].append({"source": "seethrough", "verdict": "pass", "strategy": "seethrough-best"})
    (wd / "overrides" / "provenance.json").write_text(json.dumps(prov), encoding="utf-8")
    assert v130_batch.pilot_verdicts(wd) == {"skirt": "fail"}
