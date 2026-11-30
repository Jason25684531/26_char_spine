import hashlib
import json
import subprocess
from pathlib import Path

from character_to_spine import exclusive, load_json
from character_to_spine.animation_builder import duration
from character_to_spine_assistant import agent, service


def _sha_dir(d):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path(d).glob("*.png"))}


def _fake_sync(monkeypatch, calls):
    monkeypatch.setattr(service.viewer_bridge, "sync", lambda wd, restore=False: calls.append("sync") or {"status": "unchanged"})


def test_open_project_reports_stages_params_and_parts(workcopy, monkeypatch, tmp_path):
    monkeypatch.setenv("C2S_ASSISTANT_CONFIG", str(tmp_path / "cfg.json"))
    wd = workcopy("synth_a")
    r = service.open_project(wd)
    assert r["status"] == "ok" and r["stages"]["animate"] and r["has_parts_json"]
    assert "head" in r["parts"] and r["params"]["happy"] == {"energy": 1.0, "hair": 1.0, "body": 1.0, "speed": 1.0}
    assert service.recent()[0]["workdir"] == str(Path(wd).resolve())
    assert service.can_run(wd, "export")[0]


def test_set_param_writes_clamps_and_restores_without_rerunning_analyze(workcopy):
    wd = workcopy("synth_a")
    assert service.set_param(wd, "happy", "speed", 9)["params"]["happy"]["speed"] == 2.0
    assert load_json(wd / "parts.json")["motion_overrides"] == {"happy": {"speed": 2.0}}
    service.prepare(wd)  # 圖片旁與工作目錄兩份一致、複本較新：不會要求重跑 analyze
    service.set_param(wd, "happy", "speed", None)
    assert load_json(wd / "parts.json")["motion_overrides"] == {}


def test_apply_params_order_keeps_images_and_cancel_stops(workcopy, monkeypatch):
    wd = workcopy("synth_a")
    calls = []
    for name in ("build_animations", "expose", "export"):
        real = getattr(service, name)
        monkeypatch.setattr(service, name, lambda *a, _n=name, _r=real, **k: calls.append(_n) or _r(*a, **k))
    _fake_sync(monkeypatch, calls)
    before = _sha_dir(wd / "spine" / "images")
    service.set_param(wd, "happy", "speed", 2.0)
    r = service.apply_params(wd)
    assert r["status"] == "ok", r
    assert calls == ["build_animations", "expose", "export", "sync"]
    assert _sha_dir(wd / "spine" / "images") == before
    assert abs(duration(load_json(wd / "animations.json")["happy"]) - 1.2) < 1e-6
    calls.clear()
    r = service.apply_params(wd, cancelled=lambda: len(calls) >= 1)
    assert r["status"] == "cancelled" and calls == ["build_animations"]


def test_project_lock_blocks_a_second_job(workcopy):
    wd = workcopy("synth_a")
    with exclusive(wd / ".assistant.lock", "x"):
        r = service.apply_params(wd)
    assert r == {"status": "BLOCKED", "message": service.BUSY, "next": "等目前的工作完成後再試"}


def test_replace_part_changes_only_that_layer(workcopy, monkeypatch, tmp_path):
    wd = workcopy("synth_a")
    _fake_sync(monkeypatch, [])
    before = _sha_dir(wd / "layers")
    from PIL import Image
    im = Image.open(wd / "layers" / "arm_l.png").convert("RGBA")
    im.putpixel((im.width // 2, im.height // 2), (0, 255, 0, 255))
    im.save(tmp_path / "fix.png")
    r = service.replace_part(wd, "arm_l", tmp_path / "fix.png")
    assert r["status"] == "ok", r
    after = _sha_dir(wd / "layers")
    assert [n for n in before if before[n] != after[n]] == ["arm_l.png"]


def test_restore_brings_params_back(workcopy, monkeypatch):
    wd = workcopy("synth_a")
    monkeypatch.setattr(service.spine38_runtime, "sample", lambda *a, **k: {"status": "PASS"}, raising=False)
    monkeypatch.setattr(service.viewer_bridge, "sample", lambda *a, **k: {"status": "PASS"})
    assert service.apply_params(wd)["status"] == "ok"
    service.set_param(wd, "happy", "energy", 1.5)
    assert service.apply_params(wd)["status"] == "ok"
    r = service.restore(wd)
    assert r["status"] == "ok", r
    assert r["params"]["happy"]["energy"] == 1.0


def test_export_assets_copies_delivery_only(workcopy, tmp_path):
    wd = workcopy("synth_a")
    (wd / "spine" / "history").mkdir(exist_ok=True)
    r = service.export_assets(wd, tmp_path / "out")
    assert r["status"] == "ok"
    files = set(r["files"])
    assert {"character.json", "character.atlas", "validation_report.json"} <= files
    assert any(f.startswith("images/") for f in files) and any(f.startswith("layers/") for f in files)
    assert not any("history" in f or "viewer_state" in f or ".staging" in f for f in files)


def test_environment_adds_output_check(monkeypatch, tmp_path):
    monkeypatch.setattr(service, "doctor", lambda: [{"name": "Python", "status": "PASS", "detail": "", "fix": ""}])
    checks = service.environment(tmp_path)
    assert [c["name"] for c in checks] == ["Python", "輸出位置"] and checks[1]["status"] == "PASS"


def test_install_viewer_rejects_bad_hash(monkeypatch, tmp_path):
    monkeypatch.setenv("C2S_RUNTIME", str(tmp_path / "rt" / "runtime"))
    monkeypatch.setattr(service, "_download", lambda url, dest, *a: Path(dest).write_bytes(b"not the jar"))
    r = service.install_viewer()
    assert r["status"] == "FAIL" and "SHA-256" in r["message"]
    assert not list((tmp_path / "rt" / "viewer").glob("*"))


def test_layer_preview_hides_parts(workcopy):
    wd = workcopy("synth_a")
    full, hidden = service.layer_preview(wd), service.layer_preview(wd, hidden=("head",))
    assert full.mode == "RGBA" and full.tobytes() != hidden.tobytes()


def _fake_run(outputs, calls):
    def run(cmd, **k):
        calls.append(cmd)
        if cmd[-1] == "--version":
            return subprocess.CompletedProcess(cmd, 0, "9.9.9 (fake)\n", "")
        out = outputs.pop(0)
        if isinstance(out, Exception):
            raise out
        return out(cmd) if callable(out) else subprocess.CompletedProcess(cmd, 0, out, "")
    return run


def test_agent_detect_and_make_parts(monkeypatch, synth, tmp_path):
    monkeypatch.setattr(agent.shutil, "which", lambda n: f"C:/bin/{n}.exe")
    calls = []
    found = agent.detect(_fake_run([], calls), which=lambda n: f"C:/bin/{n}.exe" if n == "claude" else None)
    assert found["claude"]["available"] and not found["codex"]["available"]

    image, _ = synth("synth_b")
    src = image.with_name(image.stem + ".parts.json")
    img = tmp_path / image.name
    img.write_bytes(image.read_bytes())

    def writes_parts(cmd):
        (tmp_path / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "done", "")
    calls.clear()
    r = agent.make_parts(img, tmp_path / "wd", which="claude", run=_fake_run([writes_parts], calls))
    assert r["status"] == "ok", r
    cmd = calls[-1]
    assert cmd[1] == "-p" and "--allowedTools" in cmd and "bypassPermissions" not in cmd
    assert any(c.startswith("Write(") and c.endswith(".parts.json)") for c in cmd)

    (tmp_path / src.name).write_text(json.dumps({"parts": []}), encoding="utf-8")
    r = agent.make_parts(img, tmp_path / "wd", which="codex", run=_fake_run([""], []))
    assert r["status"] == "FAIL" and "驗證失敗" in r["message"]
    r = agent.make_parts(img, tmp_path / "wd", which="codex",
                         run=_fake_run([subprocess.TimeoutExpired("codex", 1)], []), timeout=1)
    assert r["status"] == "FAIL" and "超過" in r["message"]


def test_agent_adjust_motion_clamps_into_parts_json(workcopy, monkeypatch):
    wd = workcopy("synth_a")
    monkeypatch.setattr(agent.shutil, "which", lambda n: f"C:/bin/{n}.exe")
    r = agent.adjust_motion(wd, "更活潑", which="codex",
                            run=_fake_run(['好的：{"happy": {"energy": 9, "speed": 1.5}, "nope": {}}'], []))
    assert r["status"] == "ok", r
    assert load_json(wd / "parts.json")["motion_overrides"]["happy"] == {"energy": 2.5, "speed": 1.5}
