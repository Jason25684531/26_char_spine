"""Assistant 介面：service／agent 以假物件替換，只驗證 UI 看得到的行為（不跑核心運算）。"""
import json
import os
import re
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from character_to_spine_assistant import agent, app, service  # noqa: E402

WD = "C:/fake/project"
DEFAULTS = {k: 1.0 for k in service.PARAMS}
REAL_RECENT = service.recent


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture(autouse=True)
def own_config(monkeypatch, tmp_path):
    """設定檔、解析快取與預設輸出位置都在這個測試的暫存資料夾，不碰使用者真正的設定。"""
    monkeypatch.setenv("C2S_ASSISTANT_CONFIG", str(tmp_path / "cfg" / "assistant.json"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))


def wait(cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        QtWidgets.QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def calls(monkeypatch, qapp):
    log = {"set_param": [], "apply_params": 0, "generate": 0}
    stages = {"analyze": True, "prepare": True, "rig": False, "animate": False, "expose": False, "export": False,
              "validate": False}
    monkeypatch.setattr(service, "recent", lambda: [])
    monkeypatch.setattr(service, "stages", lambda wd: dict(stages))
    monkeypatch.setattr(service, "can_run", lambda wd, s: (True, "") if s in ("analyze", "prepare", "rig")
                        else (False, "需要先完成 rig"))
    monkeypatch.setattr(service, "viewer_status", lambda wd: {"status": "ok", "running": True, "pid": 4321,
                                                              "last_sync": "2026-11-30T10:00:00", "reload": "hot"})
    monkeypatch.setattr(service, "layer_preview", lambda wd, hidden=(), highlight=None: None)
    monkeypatch.setattr(service, "open_project", lambda wd: {
        "status": "ok", "message": "已開啟", "workdir": WD, "image": None, "name": "project", "stages": dict(stages),
        "motions": ["idle", "happy"], "parts": ["body", "head"], "has_parts_json": True,
        "params": {"idle": dict(DEFAULTS), "happy": dict(DEFAULTS)},
        "viewer": {"running": True, "pid": 4321, "last_sync": "2026-11-30T10:00:00", "reload": "hot"}})

    def apply_params(wd, progress=None, cancelled=None, changes=None):
        if changes:  # 參數在 apply_params 的交易裡一次寫入
            log["set_param"] += [(wd, m, k, v) for m, t in changes.items() for k, v in t.items()]
            log.setdefault("writes", []).append(changes)
        log["apply_params"] += 1
        gate = log.get("apply_gate")
        if gate:
            gate.wait(5)
        return {"status": "ok", "message": "已套用參數"}

    monkeypatch.setattr(service, "set_param", lambda *a, **k: pytest.fail("批次套用只寫一次：交給 apply_params"))
    monkeypatch.setattr(service, "set_params", lambda *a, **k: pytest.fail("在交易外寫參數，失敗或取消時還原不了"))
    monkeypatch.setattr(service, "apply_params", apply_params)
    monkeypatch.setattr(agent, "detect", lambda: {"claude": {"available": False, "detail": "找不到 claude"},
                                                  "codex": {"available": False, "detail": "找不到 codex"}})
    return log


@pytest.fixture
def win(calls):
    w = app.MainWindow()
    w.debounce.setInterval(30)
    assert wait(lambda: w.agent_info is not None)
    w.open_project(WD)
    yield w
    if w.job is not None:
        w.job.wait(5000)
    w.close()


def drag(slider, *values):
    slider.setSliderDown(True)
    for v in values:
        slider.setValue(v)
    slider.setSliderDown(False)  # 發出 sliderReleased


def test_open_project_shows_stages_motions_and_viewer(win):
    assert win.findChild(QtWidgets.QLabel, "labelStageState_analyze").text() == "已完成"
    assert win.findChild(QtWidgets.QLabel, "labelStageState_rig").text() == "未完成"
    assert win.anim_buttons["happy"].isChecked() and not win.anim_buttons["walk"].isChecked()
    assert win.anim_buttons["idle"].isChecked()
    assert [win.comboAnim.itemData(i) for i in range(win.comboAnim.count())] == ["idle", "happy"]
    assert win.listParts.count() == 2
    assert "執行中" in win.labelViewer.text() and "4321" in win.labelViewer.toolTip() and "自動更新" in win.labelReload.text()
    assert win.findChild(QtWidgets.QSlider, "sliderEnergy").value() == 100


def test_stage_without_prerequisite_cannot_run(win, calls, monkeypatch):
    monkeypatch.setattr(service, "check", lambda wd: pytest.fail("前置未完成不該執行"))
    btn = win.findChild(QtWidgets.QPushButton, "btnStage_animate")
    assert not btn.isEnabled() and "需要先完成 rig" in btn.toolTip()
    win.run_stage("validate")
    assert win.job is None and calls["apply_params"] == 0
    assert "需要先完成 rig" in win.statusBar().currentMessage()


def settle(seconds=0.2):
    wait(lambda: False, timeout=seconds)


def state(win, key):
    return win.findChild(QtWidgets.QLabel, f"labelState{app._cap(key)}").text()


def test_sliders_only_change_pending_until_apply_runs_one_job(win, calls):
    for key, v in (("energy", 130), ("speed", 80), ("hair", 150), ("body", 60)):
        drag(win.sliders[key], v - 10, v)
    settle(0.3)
    assert win.job is None and calls["set_param"] == [] and calls["apply_params"] == 0  # 沒寫檔、沒開工作
    assert all(state(win, k) == "尚未套用" for k in win.sliders) and "4 項" in win.labelPending.text()
    assert win.btnApply.text() == "套用參數並同步 Viewer" and win.btnApply.isEnabled()
    win.btnApply.click()
    assert wait(lambda: win.job is None and calls["apply_params"] == 1)
    assert calls["writes"] == [{"happy": {"energy": 1.3, "speed": 0.8, "hair": 1.5, "body": 0.6}}]  # 一次寫入
    assert all(state(win, k) == "已套用" for k in win.sliders) and not win.pending
    assert not win.btnApply.isEnabled()


def test_discard_returns_to_applied_and_defaults_resets(win, calls):
    win.params["happy"]["energy"] = 1.2
    win._load_params()
    drag(win.sliders["energy"], 200)
    drag(win.sliders["hair"], 50)
    win.btnDiscard.click()
    assert win.sliders["energy"].value() == 120 and win.sliders["hair"].value() == 100 and not win.pending
    assert state(win, "energy") == ""
    win.btnDefaults.click()
    assert win.sliders["energy"].value() == 100 and win.pending == {("happy", "energy"): 1.0}
    win.btnApply.click()
    assert wait(lambda: win.job is None and calls["apply_params"] == 1)
    assert calls["writes"] == [{"happy": {"energy": None}}]  # 回到預設＝移除覆寫
    assert calls["set_param"] and win.job is None


def test_failed_apply_keeps_pending_for_retry(win, calls, monkeypatch):
    back = {"idle": dict(DEFAULTS), "happy": {**DEFAULTS, "energy": 1.2}}
    results = [{"status": "FAIL", "message": "export 壞了；已還原到操作前", "params": back},
               {"status": "ok", "message": "已套用參數"}]
    monkeypatch.setattr(service, "apply_params", lambda wd, progress=None, cancelled=None, changes=None:
                        calls["set_param"].append(changes) or results.pop(0))
    drag(win.sliders["energy"], 200)
    win.btnApply.click()
    assert wait(lambda: win.job is None and calls["set_param"])
    assert win.sliders["energy"].value() == 200 and state(win, "energy") == "失敗"  # 暫存值保留
    assert win.params["happy"]["energy"] == 1.2  # 已套用的值回到 Viewer 顯示的那一版
    assert "已還原到操作前" in win.labelError.text() and not win.btnRetry.isHidden()
    win.btnRetry.click()
    assert wait(lambda: win.job is None and not results)
    assert state(win, "energy") == "已套用" and not win.pending and win.btnRetry.isHidden()


def test_auto_sync_waits_for_pause_never_while_dragging_and_merges(win, calls):
    win.checkAuto.setChecked(True)
    win.debounce.setInterval(100)
    s = win.sliders["energy"]
    s.setSliderDown(True)
    s.setValue(120)
    settle(0.3)  # 拖曳中超過等待時間：不啟動
    assert win.job is None and calls["apply_params"] == 0
    s.setValue(140)
    s.setSliderDown(False)
    drag(win.sliders["hair"], 160)
    assert wait(lambda: calls["apply_params"] == 1 and win.job is None)
    settle(0.3)
    assert calls["apply_params"] == 1 and calls["writes"] == [{"happy": {"energy": 1.4, "hair": 1.6}}]


def test_auto_sync_during_job_runs_one_followup_with_latest(win, calls):
    calls["apply_gate"] = gate = threading.Event()
    win.checkAuto.setChecked(True)
    win.debounce.setInterval(50)
    drag(win.sliders["hair"], 120)
    assert wait(lambda: win.job is not None)
    for v in (140, 160, 180):
        drag(win.sliders["hair"], v)
        settle(0.1)
    assert win.sliders["hair"].isEnabled() and state(win, "hair") == "尚未套用"  # 同步中仍可調
    assert calls["apply_params"] == 1  # 不同時跑兩個
    gate.set()
    assert wait(lambda: calls["apply_params"] == 2 and win.job is None)
    settle(0.3)
    assert calls["apply_params"] == 2
    assert [w["happy"]["hair"] for w in calls["writes"]] == [1.2, 1.8]


def test_manual_mode_edits_during_job_stay_pending(win, calls):
    calls["apply_gate"] = gate = threading.Event()
    drag(win.sliders["body"], 120)
    win.btnApply.click()
    assert wait(lambda: win.job is not None)
    drag(win.sliders["body"], 150)
    assert not win.btnApply.isEnabled() and state(win, "body") == "尚未套用"
    gate.set()
    assert wait(lambda: win.job is None)
    settle(0.2)
    assert calls["apply_params"] == 1 and win.pending == {("happy", "body"): 1.5} and state(win, "body") == "尚未套用"


def test_batch_being_applied_is_processing_not_pending(win, calls):
    calls["apply_gate"] = gate = threading.Event()
    drag(win.sliders["energy"], 130)
    win.btnApply.click()
    assert wait(lambda: win.job is not None)
    assert state(win, "energy") == "處理中" and win.labelPending.text() == "" and not win.btnDiscard.isEnabled()
    drag(win.sliders["hair"], 150)  # 送出之後才改的才算尚未套用，也只有它能放棄
    assert "1 項" in win.labelPending.text() and win.btnDiscard.isEnabled()
    win.btnDiscard.click()
    assert win.sliders["hair"].value() == 100 and win.sliders["energy"].value() == 130 and state(win, "energy") == "處理中"
    gate.set()
    assert wait(lambda: win.job is None)
    assert state(win, "energy") == "已套用" and not win.pending


def test_cancelled_apply_returns_sliders_to_restored_values(win, monkeypatch):
    back = {"idle": dict(DEFAULTS), "happy": {**DEFAULTS, "energy": 1.2}}
    monkeypatch.setattr(service, "apply_params", lambda wd, progress=None, cancelled=None, changes=None: {
        "status": "cancelled", "message": "已取消：在階段之間停下；已還原到操作前，Viewer 仍顯示上一版", "params": back})
    drag(win.sliders["energy"], 200)
    win.btnApply.click()
    assert wait(lambda: win.job is None)
    assert win.sliders["energy"].value() == 120 and state(win, "energy") == "已取消" and not win.pending
    assert win.labelResult.text() == "已取消" and win.labelPending.text() == ""


def test_apply_without_viewer_marks_params_applied(win, monkeypatch):
    """缺 Java／Viewer：參數與 spine/ 都已更新（service 回的 params 就是這批值），只是 Viewer 沒更新。"""
    now = {"idle": dict(DEFAULTS), "happy": {**DEFAULTS, "speed": 1.5}}
    monkeypatch.setattr(service, "apply_params", lambda wd, progress=None, cancelled=None, changes=None: {
        "status": "BLOCKED", "message": "已套用參數，輸出的 Spine 檔已更新；但這台電腦缺少可用的 Java 或 Skeleton Viewer",
        "params": now})
    drag(win.sliders["speed"], 150)
    win.btnApply.click()
    assert wait(lambda: win.job is None)
    assert state(win, "speed") == "已套用" and not win.pending and win.params["happy"]["speed"] == 1.5


def test_generate_progress_marks_finished_stages(win, tmp_path):
    win.workdir = str(tmp_path)
    win._t0 = time.time() - 1
    for s in ("analyze", "prepare", "rig"):
        (tmp_path / service.OUTPUTS[s]).write_text("{}", encoding="utf-8")
    win._poll_stages()
    marks = {k: win.findChild(QtWidgets.QLabel, f"labelStageState_{k}").text() for k, _ in app.STAGE_ACTIONS}
    assert marks == {"analyze": "已完成", "prepare": "已完成", "rig": "已完成", "animate": "未完成", "validate": "未完成"}
    assert "第 4/7 步" in win.labelStatus.text()


def test_speed_note_warns_below_quality_minimum(win, monkeypatch):
    monkeypatch.setattr(service, "speed_note", lambda wd, m, v: "此速度下 Happy 為 1.2 秒，低於品質檢查的 2.0 秒" if v > 1.6 else "")
    note = win.findChild(QtWidgets.QLabel, "labelSpeedNote")
    win.findChild(QtWidgets.QSlider, "sliderSpeed").setValue(200)
    assert not note.isHidden() and "1.2 秒" in note.text()
    win.findChild(QtWidgets.QSlider, "sliderSpeed").setValue(100)
    assert note.isHidden()


def test_generate_while_running_does_not_start_second(win, calls, monkeypatch):
    gate = threading.Event()

    def generate(target, motions, progress=None, cancelled=None, image=None):
        calls["generate"] += 1
        calls["generate_args"] = (target, image)
        gate.wait(5)
        return {"status": "PASS", "message": "生成完成"}
    monkeypatch.setattr(service, "generate", generate)
    win.btnGenerate.click()
    assert wait(lambda: calls["generate"] == 1)
    assert not win.btnGenerate.isEnabled()
    assert win.btnCancel.isEnabled()  # 一鍵生成在階段之間可以取消
    win.btnGenerate.click()
    win.generate()
    gate.set()
    assert wait(lambda: win.job is None)
    assert calls["generate"] == 1


def test_failed_job_shows_reason_and_restores_buttons(win, monkeypatch):
    monkeypatch.setattr(service, "generate", lambda *a, **k: {"status": "FAIL", "message": "匯出失敗：磁碟已滿",
                                                               "next": "清出空間後再試"})
    win.btnGenerate.click()
    assert wait(lambda: win.job is None and win.labelResult.text() == "失敗")
    assert win.btnGenerate.isEnabled() and win.btnRestore.isEnabled()
    assert not win.labelError.isHidden()
    assert "磁碟已滿" in win.labelError.text() and "清出空間後再試" in win.labelError.text()


def test_reset_puts_default_in_pending(win, calls):
    win.params["happy"]["speed"] = 1.5
    win._load_params()
    win.findChild(QtWidgets.QPushButton, "btnResetSpeed").click()
    assert win.findChild(QtWidgets.QSlider, "sliderSpeed").value() == 100 and calls["apply_params"] == 0
    win.btnApply.click()
    assert wait(lambda: calls["apply_params"] == 1 and win.job is None)
    assert calls["set_param"][-1] == (WD, "happy", "speed", None)


def test_new_image_without_agent_explains_next_step(win, monkeypatch):
    monkeypatch.setattr(service, "generate", lambda *a, **k: {"status": "needs_input", "message": "沒有 parts.json"})
    monkeypatch.setattr(agent, "make_parts", lambda *a, **k: pytest.fail("沒有 Agent 不該呼叫"))
    win.btnGenerate.click()
    assert wait(lambda: win.job is None and not win.labelError.isHidden())
    assert "Claude Code" in win.labelError.text() and "parts.json" in win.labelError.text()
    assert not win.editPrompt.isEnabled()


def test_recent_list_tolerates_bad_entries(calls, monkeypatch, tmp_path):
    monkeypatch.setattr(service, "recent", lambda: [
        {"workdir": str(tmp_path), "image": None, "time": "2026-11-30T10:00:00"}, {"image": None}, {"workdir": None},
        {"workdir": str(tmp_path / "moved-away")}, "garbage"])
    w = app.MainWindow()
    assert w.comboRecent.count() == 2 and w.comboRecent.itemData(1) == str(tmp_path)
    w.close()


def test_startup_survives_broken_config(calls, monkeypatch):
    def broken():
        raise ValueError("設定檔損毀")
    monkeypatch.setattr(service, "recent", broken)
    monkeypatch.setattr(service, "environment", broken)
    w = app.MainWindow()
    assert w.comboRecent.count() == 1
    w.close()
    assert app._environment()[0]["status"] == "FAIL"


def test_main_starts_with_recent_entry_without_image(calls, monkeypatch, tmp_path):
    """打包後實測的當機：設定檔裡最近專案的 image 為 null 時，整個程式開不起來。走真正的 service.recent 讀設定檔。"""
    cfg = tmp_path / "assistant.json"
    cfg.write_text('{"recent": [{"workdir": "%s", "image": null, "time": "t"}, {"image": null}]}'
                   % tmp_path.as_posix(), encoding="utf-8")
    monkeypatch.setenv("C2S_ASSISTANT_CONFIG", str(cfg))
    monkeypatch.setattr(service, "recent", REAL_RECENT)  # calls 夾具換掉了 recent；這裡要讀真的設定檔
    monkeypatch.setattr(service, "environment", lambda out_root=None: [])
    shot = tmp_path / "ui.png"
    assert app.main(["--screenshot", str(shot)]) == 0
    assert shot.stat().st_size > 0



def test_generate_passes_workdir_and_image_and_every_job_reports_progress(win, calls, monkeypatch):
    seen = []
    monkeypatch.setattr(service, "generate", lambda target, motions, image=None, **k: seen.append((target, image)) or
                        {"status": "PASS", "message": "生成完成"})
    monkeypatch.setattr(service, "check", lambda wd: {"status": "PASS", "message": "全部通過", "checks": []})
    win.image = "C:/art/角色 a.png"
    win.btnGenerate.click()
    assert wait(lambda: win.job is None and seen)
    assert seen == [(WD, "C:/art/角色 a.png")]
    win.textLog.clear()
    win.btnCheck.click()
    assert wait(lambda: win.job is None)
    log = win.textLog.toPlainText()
    assert "品質檢查：開始" in log and "品質檢查：結束" in log


def test_prompt_sends_selected_motion(win, calls, monkeypatch):
    got = {}
    win._set_agent({"claude": {"available": True, "path": "claude"}})
    monkeypatch.setattr(agent, "adjust_motion", lambda wd, text, which=None, motion=None, **k: got.update(motion=motion) or
                        {"status": "FAIL", "message": "x"})
    win.comboAnim.setCurrentIndex(win.comboAnim.findData("idle"))
    win.editPrompt.setText("更活潑")
    win.btnPrompt.click()
    assert wait(lambda: win.job is None and got)
    assert got["motion"] == "idle"


def test_prompt_params_are_written_inside_the_apply(win, calls, monkeypatch):
    """AI 換出的參數不先寫檔：交給 apply_params 在同一個交易裡寫，取消或失敗時一起還原。"""
    win._set_agent({"claude": {"available": True, "path": "claude"}})
    monkeypatch.setattr(agent, "adjust_motion", lambda *a, **k: {"status": "ok", "message": "已更新 1 個參數", "agent_calls": 1,
                                                                 "updates": {"happy": {"energy": 1.4}}})
    win.editPrompt.setText("更活潑")
    win.btnPrompt.click()
    assert wait(lambda: win.job is None and calls["apply_params"] == 1)
    assert calls["writes"] == [{"happy": {"energy": 1.4}}]


DENIED = ("Permission allow rule (--allowed-tools): Write(x) is not matched by file permission checks — "
          "only Edit(path) rules are. Use Edit(...) instead")


def _parts_call(monkeypatch, tmp_path, stderr=DENIED):
    """假的 subprocess.run：--version 回版本；其他呼叫結束碼 0 但不寫檔（真機上 Write(路徑) 規則被忽略時的樣子）。"""
    import subprocess

    from PIL import Image
    img = tmp_path / "hero.png"
    Image.new("RGBA", (37, 53)).save(img)
    monkeypatch.setattr(agent.shutil, "which", lambda n: f"C:/bin/{n}.exe")
    log = []
    service.give_consent(["claude"])  # 送圖前一定要有同意

    def run(cmd, **k):
        log.append((cmd, k))
        out = "9.9.9 (fake)\n" if cmd[-1] == "--version" else ""
        return subprocess.CompletedProcess(cmd, 0, out, "" if out else "line1\n" + stderr)
    return agent.make_parts(img, tmp_path / "wd", which="claude", run=run), log


def test_agent_claude_may_only_read(tmp_path):
    """Agent 不拿寫入權限：parts.json 從標準輸出讀回，由本機程式驗證後寫檔。"""
    cmd = agent.command("claude", "claude", tmp_path, tmp_path / "a.png")
    assert cmd[cmd.index("--allowedTools") + 1:cmd.index("--disallowedTools")] == ["Read(./**)"]
    assert {"Bash", "Edit", "Write", "NotebookEdit"} <= set(cmd[cmd.index("--disallowedTools") + 1:cmd.index("--permission-mode")])


def test_agent_make_parts_without_output_fails_with_stderr_in_detail(monkeypatch, tmp_path):
    r, _ = _parts_call(monkeypatch, tmp_path)
    assert r["status"] == "FAIL" and "沒有輸出可用的部件設定" in r["message"]
    assert "Use Edit(...) instead" in r["detail"] and "Use Edit" not in r["message"]  # 技術細節只進進階紀錄


def test_agent_subprocess_never_inherits_stdin(monkeypatch, tmp_path):
    import subprocess
    _, log = _parts_call(monkeypatch, tmp_path)
    # --version 不接 stdin；呼叫 Agent 時提示從 stdin 送入後關閉，同樣不會等主控台輸入
    assert len(log) == 3 and all(k.get("stdin") is subprocess.DEVNULL for _, k in log[:2]) and log[-1][1]["input"]


def test_agent_parts_prompt_states_real_image_size(monkeypatch, tmp_path):
    _, log = _parts_call(monkeypatch, tmp_path)
    assert "寬 37、高 53 像素" in log[-1][1]["input"]


def _busy_job(win, kind):
    job = app.Job(kind, lambda p, c: next(({"status": "cancelled"} for _ in iter(int, 1) if c() or time.sleep(0.01)), None))
    win.job = job
    job.start()
    return job


@pytest.mark.parametrize("answer", ["no", "yes"])
def test_close_while_job_running_asks_first(win, monkeypatch, answer):
    asked = []
    yes, no = app.QtWidgets.QMessageBox.Yes, app.QtWidgets.QMessageBox.No
    monkeypatch.setattr(app.QtWidgets.QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or (yes if answer == "yes" else no))
    job = _busy_job(win, "animate")
    closed = win.close()
    assert asked and "工作進行中" in asked[0]
    if answer == "no":
        assert not closed and not job.cancelled()
        job.cancel()
    else:
        assert closed and job.cancelled() and job.isFinished()
    job.wait(5000)
    win.job = None


def test_reset_button_says_reset_and_status_hides_pid(win):
    btn = win.findChild(app.QtWidgets.QPushButton, "btnResetEnergy")
    assert btn is not None and btn.text() == "重設"
    assert "4321" not in win.labelViewer.text() and "4321" in win.labelViewer.toolTip()


# ---------- 進度區 ----------

def _gated_job(win, steps, gate):
    def work(p, c):
        for args, kw in steps:
            p(*args, **kw)
        gate.wait(5)
        return {"status": "ok", "message": "完成"}
    assert win._start("animate", work)


def test_progress_shows_plain_stage_elapsed_and_reused(win):
    gate = threading.Event()
    _gated_job(win, [(("expose", 0.5, "重算露出範圍"), {})], gate)
    assert wait(lambda: win.labelStatus.text() == "正在修復細節" and win.progress.value() == 50)
    assert wait(lambda: re.fullmatch(r"已等 [1-9]\d* 秒", win.labelElapsed.text()), 5)  # 秒數持續更新（機器忙時可能已超過 1 秒）
    assert not win.btnCancel.isHidden() and win.btnCancel.isEnabled()
    gate.set()
    assert wait(lambda: win.job is None)
    gate = threading.Event()
    _gated_job(win, [(("export", 0.8, "輸出"), {"reused": True}), (("viewer", None, "同步"), {})], gate)
    assert wait(lambda: win.labelStatus.text() == "正在同步預覽" and win.progress.maximum() == 0)  # 不確定進度
    gate.set()
    assert wait(lambda: win.job is None)
    assert "沿用" in win.textLog.toPlainText()


def test_reused_stage_is_marked(win):
    gate = threading.Event()
    _gated_job(win, [(("expose", 0.6, "露出範圍"), {"reused": True})], gate)
    assert wait(lambda: win.labelStatus.text() == "正在修復細節（沿用既有結果）")
    gate.set()
    assert wait(lambda: win.job is None)


# ---------- 主畫面不出現工程資訊 ----------

# 命令列指令、安裝腳本、環境變數、行程編號、鎖檔、Traceback、例外類別、路徑、原始量測值（=0.1977、t=1.08s）
FORBIDDEN = re.compile(r"(?i:c2s)|\.ps1|PID|\.lock|Traceback|[A-Z]\w*(Error|Exception)\b|[A-Za-z]:[\\/]|=\s*-?\d*\.\d")


def _screen_texts(win):
    out = []
    for w in win.findChildren(QtWidgets.QWidget):
        if w is win.textLog:
            continue
        for attr in ("text", "placeholderText"):
            fn = getattr(w, attr, None)
            if callable(fn) and isinstance(fn(), str):
                out.append(fn())
    return out + [win.statusBar().currentMessage()]


def test_main_window_never_shows_commands_paths_or_exception_names(win, monkeypatch):
    monkeypatch.setattr(service, "check", lambda wd: {
        "status": "FAIL", "message": "有未通過的項目", "next": "seams：品質報告沒有細縫量測，請執行 c2s refine",
        "checks": [{"name": "seams", "status": "NOT_TESTED", "detail": "請執行 c2s refine"},
                   {"name": "animations", "status": "FAIL", "detail": "happy 長度 1.2 秒，不足 2.0 秒"}]})
    win.btnCheck.click()
    assert wait(lambda: win.job is None)
    assert "Happy 太短" in win.labelError.text() and "「動畫速度」" in win.labelError.text()
    texts = _screen_texts(win)
    assert not [t for t in texts if FORBIDDEN.search(t)], [t for t in texts if FORBIDDEN.search(t)]
    win._start("viewer", lambda p, c: {"status": "FAIL", "message": "未預期的錯誤：FileNotFoundError: C:\\Users\\me\\x.jar",
                                       "next": "把 detail 的內容回報給開發者", "detail": "Traceback (most recent call last):\n..."})
    assert wait(lambda: win.job is None)
    win._start("viewer", lambda p, c: 1 / 0)
    assert wait(lambda: win.job is None)
    texts = _screen_texts(win)
    assert not [t for t in texts if FORBIDDEN.search(t)], [t for t in texts if FORBIDDEN.search(t)]
    assert "未預期" in win.labelError.text() and "Traceback" in win.textLog.toPlainText()  # 細節在進階紀錄
    assert win.textLog.isHidden() and "進階紀錄" in win.btnLog.text()  # 預設收合


def _service_results(monkeypatch, tmp_path):
    """真的 service 函式在缺工具、專案被占用、生成有未通過項目、品質檢查受限時回傳的結果（核心的部分換成固定的原始訊息）。"""
    import threading
    from character_to_spine import exclusive, project_lock, seethrough
    from character_to_spine.viewer_bridge import INSTALL_HINT
    wd = tmp_path / "角色"
    (wd / "spine").mkdir(parents=True)
    out = []
    monkeypatch.setattr(service.viewer_bridge, "detect", lambda env=None: {"java": None, "jar": None})
    out.append(service.viewer_open(wd))  # 缺 Java／Viewer
    viewer_bad = {"status": "BLOCKED", "detail": "暫存輸出沒有通過驗證，沒有發佈任何檔案；Viewer 仍顯示上一個版本"}
    out.append(service._result({"export": {"status": "ok"}, "viewer": viewer_bad}, "已套用參數"))  # 套用參數時缺工具
    for lock, fn in ((lambda: project_lock(wd, "c2s update"), service.viewer_open),
                     (lambda: project_lock(wd, "Assistant"), service.viewer_open),
                     (lambda: exclusive(wd / "spine" / ".viewer.lock", "Viewer 同步"), service.restore)):
        with lock():  # 另一個執行緒持有（跨行程同樣的訊息，見 test_project_lock.py）
            t = threading.Thread(target=lambda: out.append(fn(wd)))
            t.start()
            t.join()
    raw = INSTALL_HINT.format(what="Java")
    checks = [{"check": "seams", "status": "FAIL",
               "detail": "沿部件交界出現細縫：arm_l+body=0.1977（門檻 0.15，happy t=1.08s，quality/seams/happy.png）"},
              {"check": "spine_import", "status": "BLOCKED", "detail": "偵測到的是 Spine 試用版（Launcher 4.3.08）的 CLI"},
              {"check": "animations", "status": "PASS"}]
    (wd / "validation_report.json").write_text(json.dumps({"checks": checks}, ensure_ascii=False), encoding="utf-8")
    (wd / "parts.json").write_text("{}", encoding="utf-8")
    img = tmp_path / "a.png"
    img.write_bytes(b"")
    engines = []

    def run(image, motions, workdir, engine, **k):
        engines.append(engine)
        if engine == "auto":
            raise seethrough.ResourceShort("可用記憶體不足：實體 1630 MB，commit 5144 MB（需要 4000 MB）")
        return {"status": "BLOCKED", "steps": {}}
    monkeypatch.setattr(service.pipeline, "run", run)
    out.append(service.generate(wd, image=img, viewer=False))  # 生成：只有圖層沒有 spine/ → 生成失敗
    (wd / "spine" / "character.json").write_text("{}", encoding="utf-8")
    out.append(service.generate(wd, image=img, viewer=False))  # 生成：可預覽，但有未通過項目
    monkeypatch.setattr(service, "validate", lambda wd, save=False: {"checks": checks})
    monkeypatch.setattr(service, "quality_check", lambda wd, parts=None, motions=None: {
        "mode": "full", "anomalies": [], "seams": {"found": []}, "defects": []})
    monkeypatch.setattr(service.viewer_bridge, "validate", lambda wd: {"checks": {
        "viewer": {"status": "BLOCKED", "detail": raw}, "runtime_parse": {"status": "BLOCKED", "detail": "找不到 Java（設定 C2S_JAVA）"}}})
    out.append(service.check(wd))  # 品質檢查：缺工具＋未通過
    # 審查實例：括號裡的小數被逗號切開只剩「門檻 0.005）」；給命令列的指示被拿掉後，下一步只剩「依訊息修正後再試」
    fail_with = lambda e: service._transaction(wd, [("export", "", lambda: (_ for _ in ()).throw(e))], "完成", None, None)
    out.append(fail_with(service.C2SError("idle/arm_l/rotate 在 t=0.1000～0.2000s 細分 6 層仍無法以 3.8 曲線表示（差 0.0100，門檻 0.005）")))
    out.append(fail_with(service.NeedsInput(
        r"C:\pics\a.parts.json 比工作目錄內的複本新（改過了），請重新執行 c2s analyze 或 c2s run，修改才會生效")))
    monkeypatch.setattr(service, "_open_viewer", lambda wd: {"status": "FAIL", "detail": (
        r"C:\tools\skeletonViewer-3.8.99.jar 的 SHA-256 不是官方 Skeleton Viewer 3.8.99，請重新執行 install.ps1 -Viewer")})
    out.append(service.viewer_open(wd))
    return out


def test_main_screen_never_shows_tool_names_pids_locks_or_raw_metrics(win, monkeypatch, tmp_path):
    results = _service_results(monkeypatch, tmp_path)
    for r in results:
        assert r.get("message"), r
        for text in (r["message"], r.get("next", "")):
            shown = service.plain(text)
            assert not FORBIDDEN.search(shown) and "）" not in shown.split("（")[0], (text, shown)
        win._show_result(r)
        if "checks" in r:
            win._after_check(r)
        texts = _screen_texts(win)
        assert not [t for t in texts if FORBIDDEN.search(t)], [t for t in texts if FORBIDDEN.search(t)]
    for r in results[-3:]:  # 曲線、parts.json 改過、Viewer 檔案不是官方的：要有主畫面上做得到的下一步
        assert r["next"] not in ("依訊息修正後再試", "依訊息補上資料後再執行"), r
    win.btnLog.setChecked(True)
    assert "install.ps1" in win.textLog.toPlainText() and "0.1977" in win.textLog.toPlainText()  # 原文在進階紀錄


def test_missing_tools_point_at_the_install_button(win, monkeypatch, tmp_path):
    opened, applied = _service_results(monkeypatch, tmp_path)[:2]
    for r in (opened, applied):
        win._show_result(r)
        text = win.labelError.text()
        assert "Java" in text and "「環境設定」" in text and "「下載並安裝 Viewer／Java」" in text, text
    assert "輸出的 Spine 檔已更新" in text and "沒有發佈任何檔案" not in text  # 套用參數：spine/ 確實改了，只是 Viewer 沒更新


def test_busy_project_says_who_in_plain_words(win, monkeypatch, tmp_path):
    cli, assistant, viewer = _service_results(monkeypatch, tmp_path)[2:5]
    win._show_result(cli)
    assert "命令列或 AI Agent" in win.labelError.text() and "完成後再試" in win.labelError.text(), win.labelError.text()
    win._show_result(assistant)
    assert "Assistant" in win.labelError.text()
    win._show_result(viewer)
    assert viewer["status"] == "BLOCKED" and "另一個程式正在處理這個角色" in win.labelError.text()


def test_generate_with_unmet_checks_says_generated_and_what_to_press(win, monkeypatch, tmp_path):
    failed, generated = _service_results(monkeypatch, tmp_path)[5:7]
    win._show_result(generated)
    assert win.labelResult.text() == "完成，但有提醒"
    text = win.labelError.text()
    assert "角色已生成" in text and "部件交界處有細縫" in text and "按「品質檢查」查看逐項結果" in text, text
    assert "記憶體不足" in text and "MB" not in text
    win._show_result(failed)
    assert win.labelResult.text() == "失敗" and "生成失敗" in win.labelError.text()


def test_check_suggestions_point_at_buttons_that_exist(win):
    names = {b.text() for b in win.findChildren(QtWidgets.QAbstractButton)} | {s["label"] for s in service.PARAMS.values()}
    names |= {"環境設定"}  # 頂端工具列
    wanted = {m for _w, _p, action in service.CHECK_TEXT.values() for m in re.findall(r"「([^」]+)」", action)}
    assert wanted and not [w for w in wanted if not any(n.startswith(w) for n in names)], wanted - names


# ---------- AI 設定與送圖同意 ----------

def test_provider_dialog_saves_choice_and_shows_status(calls, qapp):
    found = {"claude": {"installed": True, "available": True, "detail": "Claude Code（1.0）：可以使用"},
             "codex": {"installed": False, "available": False, "detail": "Codex 未安裝：到 Codex 官網安裝並登入後，按「重新檢查」"}}
    dlg = app.ProviderDialog(None, found)
    assert "未安裝" in dlg.findChild(QtWidgets.QLabel, "labelProvider_codex").text()
    assert "可以使用" in dlg.findChild(QtWidgets.QLabel, "labelProvider_claude").text()
    dlg.comboProvider.setCurrentIndex(dlg.comboProvider.findData("codex"))
    dlg.spinTimeout.setValue(120)
    dlg.spinRetries.setValue(2)
    dlg.editModel.setText("gpt-5")
    dlg.accept()
    assert service.provider_settings() == {"provider": "codex", "timeout": 120, "retries": 2, "model": "gpt-5"}
    dlg = app.ProviderDialog(None, found)
    dlg.editModel.setText("bad & model")
    dlg.accept()
    assert dlg.result() != QtWidgets.QDialog.Accepted and "模型名稱" in dlg.labelSaveError.text()
    dlg.editModel.setText("gpt-5")  # 改了就不再顯示舊的錯誤
    assert dlg.labelSaveError.text() == ""


def _needs_parts(monkeypatch, calls):
    monkeypatch.setattr(service, "generate", lambda *a, **k: calls.__setitem__("generate", calls["generate"] + 1) or (
        {"status": "needs_input", "message": "沒有 parts.json"} if calls["generate"] == 1 else {"status": "PASS", "message": "生成完成"}))


def test_chosen_provider_unavailable_never_uses_the_other(win, calls, monkeypatch):
    service.save_provider_settings("codex", 600, 1, "")
    win.ai = service.provider_settings()
    win._set_agent({"claude": {"available": True}, "codex": {"available": False}})
    win.image = "C:/art/hero.png"
    _needs_parts(monkeypatch, calls)
    monkeypatch.setattr(agent, "make_parts", lambda *a, **k: pytest.fail("不該呼叫任何 Agent"))
    win.btnGenerate.click()
    assert wait(lambda: win.job is None and calls["generate"] == 1 and not win.labelError.isHidden())
    assert "Codex" in win.labelError.text() and "AI 設定" in win.labelError.text()


def test_consent_declined_calls_no_agent(win, calls, monkeypatch):
    win._set_agent({"claude": {"available": True}, "codex": {"available": True}})
    win.image = "C:/art/hero.png"
    _needs_parts(monkeypatch, calls)
    asked = []
    monkeypatch.setattr(win, "_ask", lambda title, text, yes, no: asked.append(text) or False)
    monkeypatch.setattr(agent, "make_parts", lambda *a, **k: pytest.fail("不同意就不能呼叫 Agent"))
    win.btnGenerate.click()
    assert wait(lambda: win.job is None and asked)
    assert "Claude Code" in asked[0] and "Codex" in asked[0] and "雲端" in asked[0]
    assert "parts.json" in win.labelError.text() and not service.consented(["claude"])


def test_consent_asked_once_then_agent_gets_settings(win, calls, monkeypatch):
    service.save_provider_settings("claude", 300, 2, "sonnet")
    win.ai = service.provider_settings()
    win._set_agent({"claude": {"available": True}, "codex": {"available": False}})
    win.image = "C:/art/hero.png"
    asked, made = [], []
    monkeypatch.setattr(win, "_ask", lambda *a: asked.append(a) or True)
    monkeypatch.setattr(agent, "make_parts", lambda image, wd, **k: made.append(k) or
                        {"status": "ok", "message": "已分析", "agent": "claude", "agent_calls": 1, "cache": "miss"})
    for _ in range(2):
        calls["generate"] = 0
        _needs_parts(monkeypatch, calls)
        win.btnGenerate.click()
        assert wait(lambda: win.job is None and calls["generate"] == 2)
    assert len(asked) == 1 and service.consented(["claude"])
    assert made[0] == {"which": "claude", "timeout": 300, "retries": 2, "model": "sonnet", "refresh": False}
    assert "呼叫 AI 1 次" in win.textLog.toPlainText()


def test_reanalyze_bypasses_cache(win, calls, monkeypatch):
    win._set_agent({"claude": {"available": True}})
    win.image = "C:/art/hero.png"
    service.give_consent(["claude", "codex"])
    made = []
    monkeypatch.setattr(win, "_ask", lambda *a: True)
    monkeypatch.setattr(agent, "make_parts", lambda image, wd, **k: made.append(k) or
                        {"status": "ok", "message": "ok", "agent": "claude", "agent_calls": 1, "cache": "miss"})
    monkeypatch.setattr(service, "generate", lambda *a, **k: {"status": "PASS", "message": "生成完成"})
    assert win.btnReanalyze.isEnabled()
    win.btnReanalyze.click()
    assert wait(lambda: win.job is None and made)
    assert made[0]["refresh"] is True


# ---------- 局部補圖的影響範圍、匯出、沒有 Agent ----------

def test_replace_part_offers_to_update_neighbours(win, calls, monkeypatch):
    seen = []
    monkeypatch.setattr(service, "replace_part", lambda wd, part, png, progress=None, cancelled=None, expand=False:
                        seen.append((part, png, expand)) or {"status": "ok", "message": "已替換", "affected": [] if expand else ["hair"]})
    monkeypatch.setattr(QtWidgets.QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: ("C:/fix/head.png", "")))
    asked = []
    monkeypatch.setattr(win, "_ask", lambda title, text, yes, no: asked.append((text, yes)) or True)
    win.listParts.setCurrentRow(1)
    win.btnPart.click()
    assert wait(lambda: win.job is None and len(seen) == 2)
    assert "頭髮" in asked[0][0] and asked[0][1] == "一併更新相鄰部件"
    assert seen == [("head", "C:/fix/head.png", False), ("head", "C:/fix/head.png", True)]


def test_replace_part_without_affected_key_does_not_ask(win, monkeypatch):
    monkeypatch.setattr(service, "replace_part", lambda wd, part, png, **k: {"status": "ok", "message": "已替換"})
    monkeypatch.setattr(QtWidgets.QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: ("C:/fix/head.png", "")))
    monkeypatch.setattr(win, "_ask", lambda *a: pytest.fail("沒有受影響的部件不需要詢問"))
    win.listParts.setCurrentRow(1)
    win.btnPart.click()
    assert wait(lambda: win.job is None)


def test_export_shows_folder_and_offers_to_open_it(win, monkeypatch, tmp_path):
    monkeypatch.setattr(QtWidgets.QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(tmp_path)))
    monkeypatch.setattr(service, "export_assets", lambda wd, dest: {"status": "ok", "message": "已匯出", "path": str(tmp_path / "project"),
                                                                     "files": ["character.json"]})
    asked, opened = [], []
    monkeypatch.setattr(win, "_ask", lambda title, text, yes, no: asked.append((text, yes)) or True)
    monkeypatch.setattr(app.QtGui.QDesktopServices, "openUrl", lambda url: opened.append(url.toLocalFile()) or True)
    win.btnExport.click()
    assert wait(lambda: win.job is None and asked)
    assert str(tmp_path / "project") in asked[0][0] and asked[0][1] == "開啟資料夾"
    assert opened and Path(opened[0]) == tmp_path / "project"
    note = "資料夾裡原本就有、不是交付產生的 1 個檔案沒有動：a.spine"
    monkeypatch.setattr(service, "export_assets", lambda wd, dest: {"status": "ok", "message": f"已匯出；{note}", "note": note,
                                                                     "path": str(tmp_path / "project"), "files": []})
    asked.clear()
    win.btnExport.click()
    assert wait(lambda: win.job is None and asked)
    assert note in asked[0][0]  # 完成視窗說出美術自己放的檔案沒被動


def test_every_non_ai_feature_works_without_any_agent(win, calls, monkeypatch, tmp_path):
    for name in ("make_parts", "adjust_motion"):
        monkeypatch.setattr(agent, name, lambda *a, **k: pytest.fail("不需要 AI 的功能呼叫了 Agent"))
    ran = []
    for name in ("viewer_open", "check", "restore"):
        monkeypatch.setattr(service, name, lambda wd, n=name: ran.append(n) or {"status": "ok", "message": "ok", "checks": []})
    monkeypatch.setattr(service, "export_assets", lambda wd, dest: ran.append("export") or {"status": "ok", "message": "ok", "path": str(tmp_path)})
    monkeypatch.setattr(service, "generate", lambda *a, **k: ran.append("generate") or {"status": "PASS", "message": "生成完成"})
    monkeypatch.setattr(QtWidgets.QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(tmp_path)))
    monkeypatch.setattr(win, "_ask", lambda *a: True)
    assert not win.btnReanalyze.isEnabled() and not win.btnPrompt.isEnabled()  # 只有 AI 功能停用
    for b in (win.btnViewer, win.btnCheck, win.btnRestore, win.btnExport, win.btnGenerate):
        assert b.isEnabled(), b.objectName()
        b.click()
        assert wait(lambda: win.job is None)
    drag(win.sliders["energy"], 150)
    win.btnApply.click()
    assert wait(lambda: win.job is None and calls["apply_params"] == 1)
    assert ran == ["viewer_open", "check", "restore", "export", "generate"]
