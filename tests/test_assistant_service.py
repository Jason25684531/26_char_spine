import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from character_to_spine import load_json, project_lock
from character_to_spine.animation_builder import duration
from character_to_spine_assistant import agent, service


@pytest.fixture(autouse=True)
def own_config(monkeypatch, tmp_path):
    """設定檔、解析快取與預設輸出位置都在這個測試的暫存資料夾，不碰使用者真正的設定。"""
    monkeypatch.setenv("C2S_ASSISTANT_CONFIG", str(tmp_path / "cfg" / "assistant.json"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))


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


def test_apply_params_speed_only_reuses_exposure_and_cancel_stops(workcopy, monkeypatch):
    """incremental-update：只改速度時露出範圍沿用（進度回報 reused），圖層與貼圖不變、長度變短；取消回到操作前。"""
    wd = workcopy("synth_a")
    calls, seen = [], []
    _fake_sync(monkeypatch, calls)
    progress = lambda stage, f, msg, reused=False: seen.append((stage, reused))
    assert service.apply_params(wd)["status"] == "ok"  # 沒有紀錄：全部重做並建立紀錄
    before = {d: _sha_dir(wd / d) for d in ("layers", "spine/images", "spine", "masks")}
    service.set_param(wd, "happy", "speed", 2.0)
    r = service.apply_params(wd, progress=progress)
    assert r["status"] == "ok", r
    assert [s for s, _ in seen if s in ("animate", "expose", "export", "viewer")] == ["animate", "expose", "export", "viewer"]
    assert [s for s, reused in seen if reused] == ["expose"] and r["steps"]["expose"] == {"status": "reused"}
    assert {d: _sha_dir(wd / d) for d in before} == before  # spine/ 的 *.png 是貼圖頁
    assert abs(duration(load_json(wd / "animations.json")["happy"]) - 1.2) < 1e-6
    assert calls == ["sync", "sync"]
    seen.clear()
    tree = _tree(wd)
    service.set_param(wd, "happy", "energy", 1.6)
    r = service.apply_params(wd, progress=progress, cancelled=lambda: any(s == "animate" for s, _ in seen))
    assert r["status"] == "cancelled" and r["done"] == ["animate"], r
    assert {k: v for k, v in _tree(wd).items() if k != "parts.json"} == {k: v for k, v in tree.items() if k != "parts.json"}


def test_project_lock_blocks_a_second_job(workcopy):
    wd = workcopy("synth_a")
    import threading
    out = []
    with project_lock(wd, "c2s run"):  # 另一個執行緒持有（跨行程見 test_project_lock.py）
        t = threading.Thread(target=lambda: out.append(service.apply_params(wd)))
        t.start()
        t.join()
    assert out[0]["status"] == "BLOCKED" and "c2s run" in out[0]["message"] and out[0]["next"] == "等目前的工作完成後再試"
    assert not (wd / ".assistant.lock").exists()


def test_viewer_open_and_close_wait_for_the_project_lock(workcopy, monkeypatch):
    """Agent 的 c2s update 在 animate 與 export 之間時按「開啟 Viewer」：不能發佈一半更新的輸出、不能改寫 Viewer 的紀錄。"""
    wd = workcopy("synth_a")
    import threading
    touched = []
    monkeypatch.setattr(service.viewer_bridge, "open_viewer", lambda wd, **k: touched.append("open") or {"status": "PASS"})
    monkeypatch.setattr(service.viewer_bridge, "close", lambda wd: touched.append("close") or {"status": "ok", "detail": "x"})
    out = []
    with project_lock(wd, "c2s update"):
        for fn in (service.viewer_open, service.viewer_close):
            t = threading.Thread(target=lambda fn=fn: out.append(fn(wd)))
            t.start()
            t.join()
    assert not touched and not (wd / service.HISTORY).exists()
    assert all(r["status"] == "BLOCKED" and "c2s update" in r["message"] and r["next"] == "等目前的工作完成後再試" for r in out), out
    assert service.viewer_open(wd)["status"] == "PASS" and service.viewer_close(wd)["status"] == "ok"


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
    assert {"spine/character.json", "spine/character.atlas", "驗收摘要.md"} <= files
    assert any(f.startswith("spine/images/") for f in files) and any(f.startswith("layers/") for f in files)
    assert not any("history" in f or "viewer_state" in f or ".staging" in f for f in files)


@pytest.mark.parametrize("core", [
    {"status": "ok", "path": "D:/交付/a", "files": ["spine/character.json"], "kept": ["a.spine"],
     "message": "資料夾裡原本就有、不是交付產生的 1 個檔案沒有動：a.spine"},
    {"status": "ok", "path": "D:/交付/a", "files": ["spine/character.json"], "kept": ["a.spine"]},  # 只有 kept
    {"status": "ok", "path": "D:/交付/a", "files": ["spine/character.json"]}])  # 舊版核心：沒有 kept
def test_export_assets_tells_which_own_files_were_left_alone(monkeypatch, tmp_path, core):
    (tmp_path / "spine").mkdir()
    (tmp_path / "spine" / "character.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(service, "deliver", lambda wd, out: core)
    r = service.export_assets(tmp_path, tmp_path / "out")
    assert r["status"] == "ok" and r["path"] == core["path"]
    if core.get("kept"):
        assert "a.spine" in r["note"] and "沒有動" in r["note"] and r["note"] in r["message"], r
    else:
        assert r["note"] == "" and r["message"] == "已匯出到 D:/交付/a", r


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
        if cmd[-1] in ("--version", "status"):  # 版本與登入檢查
            return subprocess.CompletedProcess(cmd, 0, "9.9.9 (fake)\n", "")
        out = outputs.pop(0)
        if isinstance(out, Exception):
            raise out
        return out(cmd) if callable(out) else subprocess.CompletedProcess(cmd, 0, out, "")
    return run


def test_agent_detect_and_make_parts(monkeypatch, synth, tmp_path):
    service.give_consent(agent.AGENTS)  # 送圖前一定要有同意
    monkeypatch.setattr(agent.shutil, "which", lambda n: f"C:/bin/{n}.exe")
    calls = []
    found = agent.detect(_fake_run([], calls), which=lambda n: f"C:/bin/{n}.exe" if n == "claude" else None)
    assert found["claude"]["available"] and not found["codex"]["available"]

    image, _ = synth("synth_b")
    src = image.with_name(image.stem + ".parts.json")
    img = tmp_path / image.name
    img.write_bytes(image.read_bytes())

    calls.clear()
    r = agent.make_parts(img, tmp_path / "wd", which="claude", run=_fake_run([src.read_text(encoding="utf-8")], calls))
    assert r["status"] == "ok", r
    assert (tmp_path / src.name).is_file()  # 由本機程式寫出
    cmd = calls[-1]
    assert cmd[1] == "-p" and "--allowedTools" in cmd and "bypassPermissions" not in cmd
    assert not any(c.startswith("Edit(") for c in cmd)

    (tmp_path / src.name).unlink()
    r = agent.make_parts(img, tmp_path / "wd", which="codex", retries=0, run=_fake_run([json.dumps({"parts": []})], []))
    assert r["status"] == "FAIL" and "沒有通過檢查" in r["message"] and not (tmp_path / src.name).exists()
    r = agent.make_parts(img, tmp_path / "wd", which="codex",
                         run=_fake_run([subprocess.TimeoutExpired("codex", 1)], []), timeout=1)
    assert r["status"] == "FAIL" and "超過" in r["message"]


def test_agent_adjust_motion_clamps_into_parts_json(workcopy, monkeypatch):
    wd = workcopy("synth_a")
    monkeypatch.setattr(agent.shutil, "which", lambda n: f"C:/bin/{n}.exe")
    r = agent.adjust_motion(wd, "更活潑", which="codex",
                            run=_fake_run(['好的：{"happy": {"energy": 9, "speed": 1.5}, "nope": {}}'], []))
    assert r["status"] == "ok", r
    assert {(c["name"], c["value"]) for c in r["changes"] if c["motion"] == "happy"} == {("energy", 2.5), ("speed", 1.5)}
    assert "nope" not in r["updates"] and not load_json(wd / "parts.json").get("motion_overrides")  # 套用時才寫


def test_recent_skips_entries_without_workdir(monkeypatch, tmp_path):
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"recent": [{"image": None}, "garbage", {"workdir": 3}, {"workdir": str(tmp_path)}]}),
                   encoding="utf-8")
    monkeypatch.setenv("C2S_ASSISTANT_CONFIG", str(cfg))
    assert [r["workdir"] for r in service.recent()] == [str(tmp_path)]
    assert service.remember(tmp_path)["status"] == "ok"


def test_moved_project_with_cjk_space_path_still_applies_without_touching_original(workcopy, monkeypatch, tmp_path):
    monkeypatch.setenv("C2S_ASSISTANT_CONFIG", str(tmp_path / "cfg.json"))
    orig = workcopy("synth_a")
    side = orig / "parts.json"  # 搬移前 source 指向這裡（＝原專案的檔案）
    moved = tmp_path / "含 中文 空白" / "角色 a"
    moved.parent.mkdir()
    import shutil
    shutil.copytree(orig, moved)
    before = side.read_bytes()
    _fake_sync(monkeypatch, [])
    assert service.open_project(moved)["status"] == "ok"
    assert service.set_param(moved, "happy", "energy", 1.5)["status"] == "ok"
    assert service.apply_params(moved)["status"] == "ok"
    assert side.read_bytes() == before  # 原專案沒被改
    assert load_json(moved / "parts.json")["motion_overrides"] == {"happy": {"energy": 1.5}}


def test_new_project_in_chosen_out_root_and_generate_uses_it(synth, monkeypatch, tmp_path):
    monkeypatch.setenv("C2S_ASSISTANT_CONFIG", str(tmp_path / "cfg.json"))
    image, _ = synth("synth_a")
    root = tmp_path / "我的 輸出"
    assert service.out_root(root) == str(root.resolve()) and service.out_root() == str(root.resolve())
    r = service.new_project(image, service.out_root())
    assert Path(r["workdir"]).parent == root.resolve()
    seen = {}
    monkeypatch.setattr(service.pipeline, "run", lambda img, m, workdir, **k: seen.update(img=img, wd=workdir) or
                        {"status": "needs_input", "message": "x"})
    assert service.generate(r["workdir"], viewer=False)["status"] == "needs_input"  # 原圖由 new_project 記下
    assert seen == {"img": image.resolve(), "wd": Path(r["workdir"])}


def test_importing_another_image_with_the_same_name_does_not_touch_the_first_project(synth, monkeypatch, tmp_path):
    """先匯入並生成 A/hero.png，再匯入內容不同的 B/hero.png：第二個專案在另一個資料夾，第一個專案的檔案不變。"""
    import shutil
    _fake_sync(monkeypatch, [])
    service.out_root(tmp_path / "out")
    images = []
    for folder, name in (("A", "synth_a"), ("B", "synth_b")):
        src = synth(name)[0]
        shutil.copytree(src.parent, tmp_path / folder)
        (tmp_path / folder / f"{name}.png").rename(tmp_path / folder / "hero.png")
        (tmp_path / folder / f"{name}.parts.json").rename(tmp_path / folder / "hero.parts.json")
        images.append(tmp_path / folder / "hero.png")
    first = Path(service.new_project(images[0], service.out_root())["workdir"])
    assert service.generate(first, viewer=False)["status"] not in ("FAIL", "needs_input")
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in first.rglob("*") if p.is_file()}
    second = Path(service.new_project(images[1], service.out_root())["workdir"])
    service.generate(second, viewer=False)
    after = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in first.rglob("*") if p.is_file()}
    assert sorted(p.relative_to(first).as_posix() for p in before if after.get(p) != before[p]) == []
    assert second != first


def test_same_name_import_after_the_old_original_moved_does_not_touch_the_old_project(synth, monkeypatch, tmp_path):
    """舊專案的原圖被搬走後，再匯入另一張同檔名的圖：認不出舊資料夾是哪張圖，就不能沿用它。"""
    import shutil
    _fake_sync(monkeypatch, [])
    service.out_root(tmp_path / "out")
    images = []
    for folder, name in (("A", "synth_a"), ("B", "synth_b")):
        src = synth(name)[0]
        shutil.copytree(src.parent, tmp_path / folder)
        (tmp_path / folder / f"{name}.png").rename(tmp_path / folder / "hero.png")
        (tmp_path / folder / f"{name}.parts.json").rename(tmp_path / folder / "hero.parts.json")
        images.append(tmp_path / folder / "hero.png")
    first = Path(service.new_project(images[0], service.out_root())["workdir"])
    assert service.generate(first, viewer=False)["status"] not in ("FAIL", "needs_input")
    images[0].rename(tmp_path / "A" / "moved_away.png")
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in first.rglob("*") if p.is_file()}
    second = Path(service.new_project(images[1], service.out_root())["workdir"])
    assert second != first
    after = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in first.rglob("*") if p.is_file()}
    assert sorted(p.relative_to(first).as_posix() for p in before if after.get(p) != before[p]) == []


def test_environment_fixes_never_ask_for_command_line(monkeypatch, tmp_path):
    rows = [{"name": n, "status": "BLOCKED", "detail": "", "fix": "執行 install.ps1 -Viewer"}
            for n in ("Java", "Skeleton Viewer", "套件", "Codex", "未知項目")]
    monkeypatch.setattr(service, "doctor", lambda: rows)
    for c in service.environment(tmp_path):
        assert "install.ps1" not in c["fix"] and "命令列" not in c["fix"] and "終端機" not in c["fix"]
    assert "下載並安裝" in service.environment(tmp_path)[0]["fix"]


def test_environment_missing_viewer_row_has_a_plain_description(monkeypatch, tmp_path):
    from character_to_spine.doctor import viewer_checks
    monkeypatch.setattr(service, "doctor", lambda: viewer_checks({"java": None, "jar": None}))
    rows = {c["name"]: c for c in service.environment(tmp_path)}
    for name in ("Java", "Skeleton Viewer"):
        shown = service.plain(rows[name]["detail"])
        assert shown and "c2s" not in shown and "找不到" in shown, rows[name]
        assert "「下載並安裝 Viewer／Java」" in rows[name]["fix"]


def test_part_label_names_card_and_petals():
    assert [service.part_label(n) for n in ("card", "petals", "loose_petals")] == [
        "卡片（card）", "花瓣（petals）", "飄落的花瓣（loose_petals）"]


def test_agent_adjust_motion_names_selected_motion(workcopy, monkeypatch):
    wd = workcopy("synth_a")
    monkeypatch.setattr(agent.shutil, "which", lambda n: f"C:/bin/{n}.exe")
    inputs = []
    fake = _fake_run(['{"idle": {"energy": 1.2}}'], [])
    agent.adjust_motion(wd, "更活潑", which="codex", motion="idle", run=lambda cmd, **k: inputs.append(k.get("input")) or fake(cmd, **k))
    assert "目前選取的動畫：idle" in inputs[-1]  # 提示走 stdin


def test_download_falls_back_to_system_curl_on_cert_error(monkeypatch, tmp_path):
    import ssl
    import urllib.error

    def bad(*a, **k):
        raise urllib.error.URLError(ssl.SSLCertVerificationError("certificate has expired"))
    monkeypatch.setattr(service.urllib.request, "urlopen", bad)
    seen = []
    monkeypatch.setattr(service.subprocess, "run", lambda cmd, **k: seen.append(cmd) or Path(cmd[cmd.index("-o") + 1]).write_bytes(b"jar")
                        and subprocess.CompletedProcess(cmd, 0))
    sha = hashlib.sha256(b"jar").hexdigest()
    assert service._fetch_verified("https://x/v.jar", sha, tmp_path / "v.jar", None, "viewer") is None
    assert (tmp_path / "v.jar").read_bytes() == b"jar" and seen[0][0] == "curl.exe"


def test_apply_params_failure_tells_artist_to_lower_or_reset(workcopy, monkeypatch):
    wd = workcopy("synth_a")

    def boom(_wd, **_):
        raise service.C2SError("happy/hip/translate 無法以 3.8 曲線表示")
    monkeypatch.setattr(service.incremental.exposure, "expose", boom)
    r = service.apply_params(wd)
    assert r["status"] == "FAIL" and "3.8 曲線" in r["message"] and "還原" in r["next"]


def _tree(wd):
    skip = {"history", ".staging", ".c2s.lock", ".viewer.lock"}
    return {p.relative_to(wd).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(wd).rglob("*")) if p.is_file() and not skip & set(p.relative_to(wd).parts)}


def test_replace_part_failure_restores_everything(workcopy, monkeypatch, tmp_path):
    wd = workcopy("synth_a")
    _fake_sync(monkeypatch, [])
    from PIL import Image
    im = Image.open(wd / "layers" / "arm_l.png").convert("RGBA")
    im.putpixel((im.width // 2, im.height // 2), (0, 255, 0, 255))
    png = tmp_path / "fixed.png"
    im.save(png)
    before = _tree(wd)

    def boom(_wd):
        raise service.C2SError("export 壞了")
    monkeypatch.setattr(service, "export", boom)
    r = service.replace_part(wd, "arm_l", png)
    assert r["status"] == "FAIL" and "已還原到操作前" in r["message"], r
    assert _tree(wd) == before


def test_apply_params_failure_rolls_back_to_previous_params(workcopy, monkeypatch):
    wd = workcopy("synth_a")
    service._write_overrides(wd, {"happy": {"energy": 1.2}})
    anims = (wd / "animations.json").read_bytes()
    monkeypatch.setattr(service.incremental.exposure, "expose", lambda _wd, **_: (_ for _ in ()).throw(service.C2SError("expose 壞了")))
    r = service.apply_params(wd, changes={"happy": {"energy": 2.0}})
    assert r["status"] == "FAIL" and "已還原到操作前" in r["message"], r
    assert (wd / "animations.json").read_bytes() == anims
    assert service.get_params(wd)["happy"]["energy"] == 1.2 and r["params"]["happy"]["energy"] == 1.2


def test_cancel_after_blocked_sync_keeps_the_params_that_were_there(workcopy, monkeypatch):
    """沒開 Viewer（同步 BLOCKED、沒有 assistant_history.json）時套用 1.5，再套用 2.0 並取消：
    parts.json 要留在 1.5（spine/ 的輸出也還是 1.5），下次套用才不會把沒人確認過的 2.0 偷偷發佈出去。"""
    wd = workcopy("synth_a")
    monkeypatch.setattr(service.viewer_bridge, "sync", lambda wd, restore=False: {"status": "BLOCKED", "detail": "沒有 Java"})
    assert service.apply_params(wd, changes={"happy": {"energy": 1.5}})["status"] == "BLOCKED"
    assert not (wd / service.HISTORY).exists()
    out = (wd / "spine" / "character.json").read_bytes()
    checks = iter(range(99))
    r = service.apply_params(wd, cancelled=lambda: next(checks) >= 2, changes={"happy": {"energy": 2.0}})
    assert r["status"] == "cancelled" and "已還原到操作前" in r["message"], r
    assert service.get_params(wd)["happy"]["energy"] == 1.5 and r["params"]["happy"]["energy"] == 1.5
    assert (wd / "spine" / "character.json").read_bytes() == out
    bad = service.apply_params(wd, changes={"happy": {"nope": 1}})
    assert bad["status"] == "FAIL" and service.get_params(wd)["happy"]["energy"] == 1.5


def test_generate_new_image_without_parts_json_needs_input_before_pipeline(monkeypatch, tmp_path):
    from PIL import Image
    img = tmp_path / "新 圖" / "a.png"
    img.parent.mkdir()
    Image.new("RGBA", (8, 8)).save(img)
    monkeypatch.setattr(service.pipeline, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("不該呼叫 pipeline")))
    r = service.generate(tmp_path / "wd" if False else img)
    assert r["status"] == "needs_input" and "parts.json" in r["message"] and "Agent" in r["message"], r


def test_generate_falls_back_to_legacy_when_seethrough_short_of_memory(monkeypatch, tmp_path):
    from PIL import Image
    from character_to_spine import seethrough
    img = tmp_path / "a.png"
    Image.new("RGBA", (8, 8)).save(img)
    (tmp_path / "a.parts.json").write_text("{}", encoding="utf-8")
    wd = tmp_path / "wd"
    wd.mkdir()
    engines = []

    def run(image, motions, workdir, resume, engine, viewer, **k):
        engines.append(engine)
        if engine != "legacy":
            raise seethrough.ResourceShort("可用記憶體不足")
        return {"status": "PASS", "steps": {}, "workdir": str(workdir)}
    monkeypatch.setattr(service.pipeline, "run", run)
    r = service.generate(wd, image=img, viewer=False)
    assert engines == ["auto", "legacy"] and r["status"] == "PASS" and "基本拆圖引擎" in r["message"], r


def test_generate_message_distinguishes_limited_result(monkeypatch, tmp_path):
    from PIL import Image
    img = tmp_path / "a.png"
    Image.new("RGBA", (8, 8)).save(img)
    (tmp_path / "a.parts.json").write_text("{}", encoding="utf-8")
    wd = tmp_path / "wd"
    wd.mkdir()
    (wd / "validation_report.json").write_text(json.dumps({"checks": [
        {"check": "bones", "status": "PASS"}, {"check": "spine_import", "status": "BLOCKED", "detail": "試用版"}]}), encoding="utf-8")
    (wd / "spine").mkdir()
    (wd / "spine" / "character.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(service.pipeline, "run", lambda *a, **k: {"status": "BLOCKED", "steps": {}})
    r = service.generate(wd, image=img, viewer=False)
    assert r["status"] == "warning" and r["next"] == "按「品質檢查」查看逐項結果", r
    assert "角色已生成" in r["message"] and "Spine 無法自動匯入" in r["message"] and "spine_import" not in r["message"], r
    assert "spine_import：BLOCKED（試用版）" in r["detail"]  # 原始項目進進階紀錄


def test_speed_note_uses_validator_minimum(workcopy):
    wd = workcopy("synth_a")
    from character_to_spine.validator import HAPPY_MIN_SECONDS
    length = duration(load_json(wd / "animations.json")["happy"])
    slow = length / (HAPPY_MIN_SECONDS - 0.1)
    assert service.speed_note(wd, "happy", 1.0) == ""
    note = service.speed_note(wd, "happy", slow)
    assert f"{HAPPY_MIN_SECONDS}" in note and "Happy" in note
    assert service.speed_note(wd, "idle", 2.0) == ""


def test_viewer_open_records_published_params_so_first_restore_reverts(workcopy, monkeypatch):
    wd = workcopy("synth_a")
    service._write_overrides(wd, {"happy": {"energy": 1.1}})
    monkeypatch.setattr(service.viewer_bridge, "open_viewer", lambda wd, **k: {"status": "PASS"})
    assert service.viewer_open(wd)["status"] == "PASS"
    assert load_json(wd / service.HISTORY)["published"] == {"happy": {"energy": 1.1}}


def _real_sync(monkeypatch):
    """真的 viewer_bridge.sync（history 與還原），只略過 Viewer 取樣。"""
    monkeypatch.setattr(service.viewer_bridge, "sample", lambda *a, **k: {"status": "PASS"})


def _green_arm(wd, tmp_path):
    from PIL import Image
    im = Image.open(wd / "layers" / "arm_l.png").convert("RGBA")
    im.putpixel((im.width // 2, im.height // 2), (0, 255, 0, 255))
    im.save(tmp_path / "green.png")
    return tmp_path / "green.png"


def test_generate_twice_then_restore_returns_first_result(workcopy, synth, monkeypatch, tmp_path):
    monkeypatch.setenv("C2S_ASSISTANT_CONFIG", str(tmp_path / "cfg.json"))
    wd = workcopy("synth_a")
    _real_sync(monkeypatch)
    service.save_json(service.viewer_bridge._state_path(wd), {"pid": 0})
    monkeypatch.setattr(service.viewer_bridge, "_running", lambda s: True)  # 不開真的 Viewer

    def run(image, motions, workdir, **k):  # 與 pipeline 一樣直接寫 spine/
        from character_to_spine.animation_builder import build_animations
        from character_to_spine.exposure import expose
        build_animations(workdir, motions)
        expose(workdir)
        service.export(workdir)
        return {"status": "PASS", "steps": {}}
    monkeypatch.setattr(service.pipeline, "run", run)
    img = synth("synth_a")[0]
    assert service.generate(wd, image=img)["status"] == "PASS"
    first = (wd / "spine" / "character.json").read_bytes()
    service.set_param(wd, "happy", "energy", 1.6)
    assert service.generate(wd, image=img)["status"] == "PASS"
    assert (wd / "spine" / "character.json").read_bytes() != first
    r = service.restore(wd)
    assert r["status"] == "ok", r
    assert (wd / "spine" / "character.json").read_bytes() == first
    assert r["params"]["happy"]["energy"] == 1.0


def test_rollback_continues_when_a_file_is_locked_and_names_it(workcopy, monkeypatch, tmp_path):
    wd = workcopy("synth_a")
    _fake_sync(monkeypatch, [])
    png = _green_arm(wd, tmp_path)
    before = _tree(wd)
    monkeypatch.setattr(service, "export", lambda _wd: (_ for _ in ()).throw(service.C2SError("export 壞了")))
    real = Path.write_bytes

    def locked(self, data):
        if self.name == "arm_l.png" and self.parent.name == "layers":
            raise PermissionError("被影像編輯器開著")
        return real(self, data)
    monkeypatch.setattr(Path, "write_bytes", locked)
    r = service.replace_part(wd, "arm_l", png)
    monkeypatch.setattr(Path, "write_bytes", real)
    assert r["status"] == "FAIL" and "layers/arm_l.png" in r["message"], r
    after = _tree(wd)
    assert [k for k in before if before[k] != after.get(k)] == ["layers/arm_l.png"]


def test_restore_after_replace_brings_layers_back_and_next_apply_keeps_them(workcopy, monkeypatch, tmp_path):
    wd = workcopy("synth_a")
    _real_sync(monkeypatch)
    assert service.apply_params(wd)["status"] == "ok"  # 首次發佈
    layers, meta = _sha_dir(wd / "layers"), (wd / "metadata.json").read_bytes()
    assert service.replace_part(wd, "arm_l", _green_arm(wd, tmp_path))["status"] == "ok"
    assert _sha_dir(wd / "layers") != layers
    r = service.restore(wd)
    assert r["status"] == "ok", r
    assert _sha_dir(wd / "layers") == layers and (wd / "metadata.json").read_bytes() == meta
    service.set_param(wd, "happy", "energy", 1.3)
    assert service.apply_params(wd)["status"] == "ok"
    # 補的圖沒有回來：arm_l 仍是補圖前，已發佈的圖層＝工作目錄的圖層（腿會隨動作幅度重算露出，不比）
    assert _sha_dir(wd / "layers")["arm_l.png"] == layers["arm_l.png"] and service._stale_layers(wd) == []


def test_restore_works_for_a_project_published_by_the_old_version(workcopy, monkeypatch):
    """舊版程式發佈過的專案（沒有 spine/.published）：第一次套用參數後還原，也要回到套用前那一版。"""
    import shutil
    wd = workcopy("synth_a")
    _real_sync(monkeypatch)
    assert service.apply_params(wd)["status"] == "ok"
    shutil.rmtree(wd / "spine" / service.viewer_bridge.PUBLISHED)
    out = wd / "spine" / "character.json"
    v1 = out.read_bytes()
    assert service.apply_params(wd, changes={"happy": {"energy": 1.4}})["status"] == "ok" and out.read_bytes() != v1
    assert service.restore(wd)["status"] == "ok" and out.read_bytes() == v1


def test_restore_warns_when_layers_differ_from_viewer(workcopy, monkeypatch, tmp_path):
    wd = workcopy("synth_a")
    monkeypatch.setattr(service.viewer_bridge, "sync", lambda wd, restore=False: {"status": "PASS", "restored_from": "x"})
    from PIL import Image
    (wd / "spine" / "images").mkdir(exist_ok=True)
    Image.open(_green_arm(wd, tmp_path)).save(wd / "spine" / "images" / "arm_l.png")
    r = service.restore(wd)
    assert r["status"] == "warning" and "圖層仍是新版" in r["message"] and "arm_l" in r["message"], r


def test_apply_params_viewer_blocked_is_not_success_but_spine_matches_params(workcopy, monkeypatch):
    wd = workcopy("synth_a")
    service.set_param(wd, "happy", "speed", 2.0)
    monkeypatch.setattr(service.viewer_bridge, "sync", lambda wd, restore=False: {"status": "BLOCKED", "detail": "找不到 Java"})
    r = service.apply_params(wd)
    assert r["status"] == "BLOCKED" and "Viewer 沒有更新" in r["message"] and "輸出的 Spine 檔已更新" in r["message"], r
    assert "「環境設定」" in r["next"] and service.get_params(wd)["happy"]["speed"] == 2.0 and r["params"]["happy"]["speed"] == 2.0
    assert r["steps"]["viewer"]["detail"] == "找不到 Java"  # 原因原樣留在 steps（進階紀錄）
    # 匯出拿到的 spine/ 是這組參數的結果（速度 2 倍：Happy 時長減半）
    happy = load_json(wd / "spine" / "character.json")["animations"]["happy"]
    assert abs(duration(load_json(wd / "animations.json")["happy"]) - 1.2) < 1e-6
    assert max(k.get("time", 0) for b in happy.get("bones", {}).values() for tl in b.values() for k in tl) <= 1.2 + 1e-6


def test_replace_part_publishes_new_image_without_reverting_spine_and_restore_goes_back_one_version(workcopy, monkeypatch, tmp_path):
    """真實視窗驗收：補圖後 Viewer 看不到新圖、還原多退一版。spine/ 在操作中途不能被放回舊檔（Viewer 會先載入舊版）。"""
    wd = workcopy("synth_a")
    _real_sync(monkeypatch)
    spine = wd / "spine"
    sha = lambda r: hashlib.sha256((spine / r).read_bytes()).hexdigest()
    pub = lambda: {r: sha(r) for r in ("character.png", "images/arm_l.png", "character.json")}
    service.set_param(wd, "happy", "energy", 1.2)
    assert service.apply_params(wd)["status"] == "ok"  # 補圖前那一版
    a, mt = pub(), (spine / "character.json").stat().st_mtime_ns
    seen = []
    real = service.viewer_bridge._publish
    monkeypatch.setattr(service.viewer_bridge, "_publish", lambda sp, st, kp: seen.append(sha("character.png")) or real(sp, st, kp))
    assert service.replace_part(wd, "arm_l", _green_arm(wd, tmp_path))["status"] == "ok"
    b = pub()
    assert seen and a["character.png"] not in seen  # 發佈前 spine/ 沒有被放回補圖前的貼圖頁
    assert b["images/arm_l.png"] != a["images/arm_l.png"] and b["character.png"] != a["character.png"]
    assert (spine / "character.json").stat().st_mtime_ns > mt
    files = service.viewer_bridge._state(wd)["published"]["files"]
    assert all(sha(r) == h for r, h in files.items())
    r = service.restore(wd)
    assert r["status"] == "ok", r
    assert pub() == a and r["params"]["happy"]["energy"] == 1.2


def test_agent_prompt_goes_through_stdin_and_unsafe_paths_are_refused(monkeypatch, synth, tmp_path):
    service.give_consent(agent.AGENTS)  # 送圖前一定要有同意
    monkeypatch.setattr(agent.shutil, "which", lambda n: f"C:/bin/{n}.cmd")
    image, _ = synth("synth_b")
    seen = []

    def run(cmd, **k):
        if cmd[-1] == "--version":
            return subprocess.CompletedProcess(cmd, 0, "1.0\n", "")
        seen.append((cmd, k))
        return subprocess.CompletedProcess(cmd, 0, "", "")
    for which in ("claude", "codex"):
        img = tmp_path / which / "a.png"
        img.parent.mkdir()
        img.write_bytes(image.read_bytes())
        agent.make_parts(img, tmp_path / "wd", hint="Tom & Jerry | 100%", which=which, run=run)
        cmd, k = seen[-1]
        assert "Tom & Jerry" in k["input"] and "格式說明" in k["input"] and "stdin" not in k
        assert not any("Tom" in c or "格式說明" in c or "\n" in c for c in cmd), cmd
    assert seen[-1][0][-1] == "-"
    bad = tmp_path / "Tom & Jerry" / "a.png"
    bad.parent.mkdir()
    bad.write_bytes(image.read_bytes())
    n = len(seen)
    r = agent.make_parts(bad, tmp_path / "wd", which="claude", run=run)
    assert r["status"] == "FAIL" and "移到" in r["message"] and len(seen) == n, r


def test_make_parts_fails_when_agent_leaves_old_parts_json_untouched(monkeypatch, synth, tmp_path):
    service.give_consent(agent.AGENTS)  # 送圖前一定要有同意
    monkeypatch.setattr(agent.shutil, "which", lambda n: f"C:/bin/{n}.exe")
    image, _ = synth("synth_b")
    img = tmp_path / image.name
    img.write_bytes(image.read_bytes())
    src = image.with_name(image.stem + ".parts.json")
    (tmp_path / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")  # 舊的、有效的 parts.json
    r = agent.make_parts(img, tmp_path / "wd", which="claude", run=_fake_run(["done"], []))
    assert r["status"] == "FAIL" and "沒有輸出可用的部件設定" in r["message"], r


def test_save_json_unique_temp_and_retries_locked_target(monkeypatch, tmp_path):
    import os
    from character_to_spine import save_json
    target = tmp_path / "a.json"
    save_json(target, {"v": 1})
    save_json(target, {"v": 2})
    assert load_json(target) == {"v": 2} and [p.name for p in tmp_path.iterdir()] == ["a.json"]
    real, tries = os.replace, []

    def flaky(src, dst):
        tries.append(src)
        if len(tries) == 1:
            raise PermissionError("Viewer 正在讀")
        return real(src, dst)
    monkeypatch.setattr(os, "replace", flaky)
    save_json(target, {"v": 3})
    assert load_json(target) == {"v": 3} and len(tries) == 2 and [p.name for p in tmp_path.iterdir()] == ["a.json"]


# ---------- 部件檢視與修復（Final Consolidation 8.2～8.4） ----------

def _paint(wd, part, color=(0, 255, 0, 255)):
    from PIL import Image
    f = wd / "layers" / f"{part}.png"
    im = Image.open(f).convert("RGBA")
    im.putpixel((im.width // 2, im.height // 2), color)
    im.save(f)


def _hq_done(wd):
    """High Quality 專案做完補圖：前四個階段的產物加 hq/report.json，沒有 expose/state.json（hq 發佈時刪掉）。"""
    for s in ("analyze", "prepare", "rig", "animate"):
        (wd / service.OUTPUTS[s]).write_text("{}", encoding="utf-8")
    (wd / "hq").mkdir()
    (wd / "hq" / "report.json").write_text("{}", encoding="utf-8")


def test_high_quality_report_marks_the_repair_stage_done(tmp_path):
    _hq_done(tmp_path)
    st = service.stages(tmp_path)
    assert st["expose"] and not st["export"], st
    assert service.can_run(tmp_path, "export") == (True, "")


def test_resplit_part_recuts_only_that_part(workcopy, monkeypatch):
    wd = workcopy("synth_a")
    _fake_sync(monkeypatch, [])
    clean = _sha_dir(wd / "layers")
    _paint(wd, "arm_l")  # 這個部件的圖層壞了：重新拆圖要從原圖切回來
    _paint(wd, "head")  # 別的部件的手動修改不能被一起蓋掉
    painted = _sha_dir(wd / "layers")
    r = service.resplit_part(wd, "arm_l")
    assert r["status"] in ("ok", "warning"), r
    after = _sha_dir(wd / "layers")
    assert after["arm_l.png"] == clean["arm_l.png"]
    assert {n: h for n, h in after.items() if n != "arm_l.png"} == {n: h for n, h in painted.items() if n != "arm_l.png"}


def test_resplit_part_on_high_quality_project_keeps_other_parts(workcopy, monkeypatch):
    """High 專案沒有 expose/state.json，也算已完成：重新拆圖不能整體重拆、蓋掉別的部件。"""
    wd = workcopy("synth_a")
    _fake_sync(monkeypatch, [])
    (wd / "expose" / "state.json").unlink()
    meta = load_json(wd / "metadata.json")
    service.save_json(wd / "metadata.json", {**meta, "quality": "high"})
    _paint(wd, "head")
    painted = _sha_dir(wd / "layers")["head.png"]
    r = service.resplit_part(wd, "arm_l", quality="high")
    assert r["status"] in ("ok", "warning"), r
    assert _sha_dir(wd / "layers")["head.png"] == painted


def test_repair_part_touches_only_that_part(workcopy, monkeypatch):
    wd = workcopy("synth_a")
    _fake_sync(monkeypatch, [])
    _paint(wd, "head")
    before = _sha_dir(wd / "layers")
    r = service.repair_part(wd, "arm_l")
    assert r["status"] in ("ok", "warning", "unchanged"), r
    after = _sha_dir(wd / "layers")
    assert [n for n in before if before[n] != after[n]] in ([], ["arm_l.png"])


def test_repair_part_with_identical_result_says_unchanged_and_publishes_nothing(workcopy, monkeypatch):
    wd = workcopy("synth_a")
    _real_sync(monkeypatch)
    service.repair_part(wd, "arm_l")  # 第一次可能真的改了圖層並發佈
    hist = lambda: sorted(p.name for p in (wd / "spine" / "history").glob("*"))
    before, layers = hist(), _sha_dir(wd / "layers")
    r = service.repair_part(wd, "arm_l")
    assert r["status"] == "unchanged" and "沒有變化" in r["message"], r
    assert hist() == before and _sha_dir(wd / "layers") == layers


def test_part_repair_cancelled_returns_to_before(workcopy, monkeypatch):
    wd = workcopy("synth_a")
    _fake_sync(monkeypatch, [])
    before = _tree(wd)
    seen = []
    r = service.resplit_part(wd, "arm_l", progress=lambda s, *a: seen.append(s), cancelled=lambda: "prepare" in seen)
    assert r["status"] == "cancelled" and "已還原到操作前" in r["message"], r
    assert _tree(wd) == before


def test_candidate_that_cannot_be_placed_is_refused_with_reason(workcopy, tmp_path):
    from PIL import Image
    wd = workcopy("synth_a")
    big = tmp_path / "big.png"
    Image.new("RGBA", (4000, 4000), (255, 0, 0, 255)).save(big)
    ok, why = service.check_candidate(wd, "arm_l", big)
    assert not ok and "比畫布大" in why
    good = tmp_path / "good.png"
    Image.open(wd / "layers" / "arm_l.png").save(good)
    assert service.check_candidate(wd, "arm_l", good) == (True, "")


def test_defect_explanation_is_plain_and_names_the_other_part():
    d = {"kind": "foreign", "part": "arm_l", "from": "weapon", "basis": ["ownership", "seethrough"], "px": 812,
         "bbox": [10, 20, 30, 40]}
    text = service.explain_defect(d)
    assert "武器" in text and "foreign" not in text and "812" not in text and "ownership" not in text


def test_open_project_reads_defects_of_last_full_check(workcopy):
    wd = workcopy("synth_a")
    rep = wd / "quality" / "quality_report.json"
    doc = json.loads(rep.read_text(encoding="utf-8")) if rep.exists() else {}
    doc["check"] = {"defects": [{"kind": "foreign", "part": "arm_l", "from": "body", "px": 9, "bbox": [1, 2, 3, 4]}]}
    rep.parent.mkdir(exist_ok=True)
    rep.write_text(json.dumps(doc), encoding="utf-8")
    assert [d["part"] for d in service.open_project(wd)["defects"]] == ["arm_l"]


def test_part_blocked_by_purity_rolls_back_and_explains_plainly(workcopy, monkeypatch):
    from character_to_spine import pipeline
    wd = workcopy("synth_a")
    _fake_sync(monkeypatch, [])
    real = pipeline.expose_part
    bad = [{"kind": "foreign", "part": "arm_l", "from": "body", "basis": ["ownership", "fill_range"], "px": 40,
            "bbox": [70, 180, 10, 10], "animation": None, "t": None}]

    def blocked(wd_, names, expand=False, quality="standard"):
        r = real(wd_, names, expand, quality=quality)
        keep = wd_ / "candidates" / "t1" / "layers"
        keep.mkdir(parents=True)
        (keep / "arm_l.png").write_bytes((wd_ / "layers" / "arm_l.png").read_bytes())
        raise pipeline.Blocked({**r, "status": "BLOCKED", "defects": bad, "candidates": "candidates/t1",
                                "message": "沒有發布", "next": "修正"})
    monkeypatch.setattr(service.pipeline, "expose_part", blocked)
    before = _tree(wd)
    r = service.resplit_part(wd, "arm_l", quality="high")
    assert r["status"] == "BLOCKED" and r["defects"] == bad, r
    assert "身體" in r["message"] and "foreign" not in r["message"] and "fill_range" not in r["message"]
    assert r["candidate"].endswith("arm_l.png") and Path(r["candidate"]).is_file()
    assert {k: v for k, v in _tree(wd).items() if not k.startswith("candidates/")} == before  # 已發布的版本不變


def test_viewer_status_reports_the_isolated_desktop_viewer(tmp_path, monkeypatch):
    """隔離桌面（自我測試）的 Viewer 使用者看不到、不算開著，但回報所在桌面與 PID，自我測試才找得到並結束它。"""
    monkeypatch.setattr(service.viewer_bridge, "_state", lambda wd: {"pid": 4321, "desktop": "c2s_selftest", "managed": True})
    monkeypatch.setattr(service.viewer_bridge, "_ours", lambda state: True)
    st = service.viewer_status(tmp_path)
    assert (st["running"], st["pid"], st["desktop"]) == (False, 4321, "c2s_selftest")


# ---------- 5.8 網格設定與動畫參數同一個交易 ----------

def _fake_mesh(monkeypatch, wd, seen, fail=False):
    import threading
    from types import SimpleNamespace

    def configure(workdir, enabled, target=2000, mode="adaptive", per_part=None):
        busy = []  # 交易持有專案鎖：別的執行緒拿不到
        t = threading.Thread(target=lambda: busy.append(_try_lock(workdir)))
        t.start()
        t.join()
        seen.append({"energy": service.get_params(workdir)["happy"]["energy"], "locked": busy == [False],
                     "args": (enabled, target, mode, per_part)})
        if fail:
            raise service.C2SError("網格產生失敗")
        return {"status": "ok"}
    status = {"status": "ok", "enabled": True, "target": 500, "triangles": 480, "vertices": 300, "parts": {}, "warnings": []}
    monkeypatch.setattr(service, "_mesh", SimpleNamespace(configure=configure, status=lambda w: dict(status),
                                                          preview=lambda w: {}))


def _try_lock(wd):
    try:
        with project_lock(wd, "test"):
            return True
    except service.ProjectBusy:
        return False


def test_apply_params_runs_mesh_and_params_in_one_transaction(workcopy, monkeypatch):
    wd = workcopy("synth_a")
    calls, seen = [], []
    _fake_sync(monkeypatch, calls)
    _fake_mesh(monkeypatch, wd, seen)
    r = service.apply_params(wd, changes={"happy": {"energy": 1.5}},
                             mesh={"enabled": True, "target": 500, "mode": "uniform", "per_part": {}})
    assert r["status"] == "ok", r
    assert seen == [{"energy": 1.5, "locked": True, "args": (True, 500, "uniform", {})}]  # 參數先寫入、在同一把鎖裡
    assert calls == ["sync"] and r["mesh"]["triangles"] == 480


def test_mesh_failure_rolls_back_params_too(workcopy, monkeypatch):
    wd = workcopy("synth_a")
    calls, seen = [], []
    _fake_sync(monkeypatch, calls)
    _fake_mesh(monkeypatch, wd, seen, fail=True)
    parts = (wd / "parts.json").read_bytes()
    r = service.apply_params(wd, changes={"happy": {"energy": 1.5}}, mesh={"enabled": True, "target": 500})
    assert r["status"] == "FAIL" and "已還原到操作前" in r["message"], r
    assert (wd / "parts.json").read_bytes() == parts and calls == []


def test_mesh_target_out_of_range_is_refused_before_any_work(workcopy, monkeypatch):
    wd = workcopy("synth_a")
    seen = []
    _fake_mesh(monkeypatch, wd, seen)
    for bad in (99, 3001):
        r = service.apply_params(wd, mesh={"enabled": True, "target": bad})
        assert r["status"] == "needs_input" and "100" in r["message"] and "3,000" in r["message"], r
    assert seen == []


def test_without_mesh_core_status_says_unavailable_and_apply_refuses(workcopy, monkeypatch):
    wd = workcopy("synth_a")
    monkeypatch.setattr(service, "_mesh", None)
    assert service.mesh_status(wd)["status"] == "unavailable" and service.mesh_preview(wd) == {}
    r = service.apply_params(wd, mesh={"enabled": True, "target": 500})
    assert r["status"] == "needs_input" and r["message"] == service.NO_MESH


def test_real_mesh_applies_with_params_status_keeps_settings_and_restore_goes_back(workcopy, monkeypatch):
    """真的 mesh 模組：與動畫參數一次套用；狀態帶回設定（停用時也有面數與配置可顯示）；版本還原回到套用前的輸出。"""
    wd = workcopy("synth_a")
    _real_sync(monkeypatch)
    assert service.apply_params(wd)["status"] == "ok"  # 首次發佈：沒有網格
    before = (wd / "spine" / "character.json").read_bytes()
    st = service.mesh_status(wd)
    assert st["status"] == "ok" and st["enabled"] is False and st["target"] == 2000 and st["mode"] == "adaptive"
    r = service.apply_params(wd, changes={"happy": {"energy": 1.3}},
                             mesh={"enabled": True, "target": 500, "mode": "uniform", "per_part": {}})
    assert r["status"] == "ok", r
    m = r["mesh"]
    assert m["enabled"] and m["target"] == 500 and m["mode"] == "uniform" and m["triangles"] > 0 and m["vertices"] > 0
    assert '"mesh"' in (wd / "spine" / "character.json").read_text(encoding="utf-8")
    assert r["params"]["happy"]["energy"] == 1.3 and service.mesh_preview(wd)
    back = service.restore(wd)
    assert back["status"] == "ok", back
    assert (wd / "spine" / "character.json").read_bytes() == before
    assert service.mesh_status(wd)["enabled"] is False and service.get_params(wd)["happy"]["energy"] == 1.0
