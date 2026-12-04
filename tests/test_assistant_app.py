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
from PySide6 import QtCore  # noqa: E402

from character_to_spine_assistant import agent, app, service  # noqa: E402

WD = "C:/fake/project"
DEFAULTS = {k: 1.0 for k in service.PARAMS}
MESH_OFF = {"status": "ok", "enabled": False, "target": 2000, "triangles": 0, "vertices": 0,
            "parts": {"head": {"triangles": 0, "vertices": 0, "type": "region"},
                      "body": {"triangles": 0, "vertices": 0, "type": "region"}}, "warnings": []}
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

    def apply_params(wd, progress=None, cancelled=None, changes=None, mesh=None):
        if changes:  # 參數在 apply_params 的交易裡一次寫入
            log["set_param"] += [(wd, m, k, v) for m, t in changes.items() for k, v in t.items()]
            log.setdefault("writes", []).append(changes)
        if mesh:
            log.setdefault("mesh", []).append(mesh)
        log["apply_params"] += 1
        gate = log.get("apply_gate")
        if gate:
            gate.wait(5)
        out = {"status": "ok", "message": "已套用參數"}
        if mesh:
            out["mesh"] = {**MESH_OFF, **mesh, "status": "ok", "triangles": 1874, "vertices": 1020,
                           "parts": {"head": {"triangles": 1200, "vertices": 640, "type": "mesh"},
                                     "body": {"triangles": 674, "vertices": 380, "type": "mesh"}},
                           "warnings": ["頭髮的面數低於目標：部件太小"]}
        return out

    monkeypatch.setattr(service, "set_param", lambda *a, **k: pytest.fail("批次套用只寫一次：交給 apply_params"))
    monkeypatch.setattr(service, "apply_params", apply_params)
    monkeypatch.setattr(service, "mesh_status", lambda wd: dict(MESH_OFF))
    monkeypatch.setattr(service, "mesh_preview", lambda wd: {
        "head": {"vertices": [[0, 0], [30, 0], [0, 20]], "triangles": [0, 1, 2]}})
    monkeypatch.setattr(agent, "detect", lambda: {"claude": {"available": False, "detail": "找不到 claude"},
                                                  "codex": {"available": False, "detail": "找不到 codex"}})
    return log


@pytest.fixture
def win(calls, monkeypatch):
    w = app.MainWindow()
    w.debounce.setInterval(30)
    w._ask = lambda *a: pytest.fail(f"沒有預期的對話框：{a[:2]}")  # 測試要回答對話框時自己換掉；不會卡在看不見的視窗
    # 工作目錄上的參數：預設＝視窗載入的值（沒有外部更新）；calls["disk"] 模擬別的程式改過
    monkeypatch.setattr(service, "get_params", lambda wd: calls.get("disk") or w.params)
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
    assert win.btnGenerate.isEnabled() and win.btnExport.isEnabled()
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
    monkeypatch.setattr(service, "_open_viewer", lambda wd, desktop=None: {"status": "FAIL", "detail": (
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
    dlg.comboModel.setEditText("gpt-5")
    dlg.accept()
    assert service.provider_settings() == {"provider": "codex", "timeout": 120, "retries": 2, "model": "gpt-5"}
    dlg = app.ProviderDialog(None, found)
    dlg.comboModel.setEditText("bad & model")
    dlg.accept()
    assert dlg.result() != QtWidgets.QDialog.Accepted and "模型名稱" in dlg.labelSaveError.text()
    dlg.comboModel.setEditText("gpt-5")  # 改了就不再顯示舊的錯誤
    assert dlg.labelSaveError.text() == ""


DEFAULT_MODEL = "預設（由該 AI 決定）"


def test_provider_dialog_model_list_follows_the_chosen_ai(calls, qapp):
    found = {"claude": {"available": True, "detail": "可以使用", "models": ["fable", "opus", "sonnet"]},
             "codex": {"available": True, "detail": "可以使用", "models": ["gpt-a", "gpt-b"]}}
    dlg = app.ProviderDialog(None, found)
    combo = dlg.comboModel

    def items():
        return [combo.itemText(i) for i in range(combo.count())]
    assert items() == [DEFAULT_MODEL] and not combo.isEnabled() and "預設模型" in combo.toolTip()  # 自動選擇
    dlg.comboProvider.setCurrentIndex(dlg.comboProvider.findData("codex"))
    assert items() == [DEFAULT_MODEL, "gpt-a", "gpt-b"] and combo.isEnabled() and combo.isEditable()
    combo.setCurrentIndex(2)
    dlg.comboProvider.setCurrentIndex(dlg.comboProvider.findData("claude"))
    assert items() == [DEFAULT_MODEL, "fable", "opus", "sonnet"] and combo.currentText() == DEFAULT_MODEL  # 不帶到另一家
    combo.setCurrentIndex(2)
    dlg.accept()
    assert service.provider_settings()["model"] == "opus"

    service.save_provider_settings("codex", 600, 1, "my-model")
    dlg = app.ProviderDialog(None, found)
    assert dlg.comboModel.currentText() == "my-model"  # 清單外的舊設定照樣顯示
    dlg.refresh()  # 重新檢查也不會清掉
    assert dlg.comboModel.currentText() == "my-model"
    dlg.accept()
    assert service.provider_settings()["model"] == "my-model"
    dlg = app.ProviderDialog(None, found)
    dlg.comboModel.setCurrentIndex(0)
    dlg.accept()
    assert service.provider_settings()["model"] == ""

    dlg = app.ProviderDialog(None, {**found, "codex": {"available": True, "detail": "可以使用"}})  # 偵測不到清單
    dlg.comboProvider.setCurrentIndex(dlg.comboProvider.findData("codex"))
    assert [dlg.comboModel.itemText(i) for i in range(dlg.comboModel.count())] == [DEFAULT_MODEL]
    dlg.comboModel.setEditText("gpt-typed")  # 還是可以自己輸入
    dlg.accept()
    assert service.provider_settings() == {"provider": "codex", "timeout": 600, "retries": 1, "model": "gpt-typed"}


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
    monkeypatch.setattr(service, "replace_part", lambda wd, part, png, progress=None, cancelled=None, expand=False, **k:
                        seen.append((part, png, expand)) or {"status": "ok", "message": "已替換", "affected": [] if expand else ["hair"]})
    monkeypatch.setattr(QtWidgets.QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: ("C:/fix/head.png", "")))
    asked = []
    monkeypatch.setattr(win, "_ask", lambda title, text, yes, no: asked.append((text, yes)) or True)
    win.listParts.setCurrentRow(1)
    win.replace_part()  # 按鈕尚未開放：流程本身仍保留測試
    assert wait(lambda: win.job is None and len(seen) == 2)
    assert "頭髮" in asked[0][0] and asked[0][1] == "一併更新相鄰部件"
    assert seen == [("head", "C:/fix/head.png", False), ("head", "C:/fix/head.png", True)]


def test_replace_part_without_affected_key_does_not_ask(win, monkeypatch):
    monkeypatch.setattr(service, "replace_part", lambda wd, part, png, **k: {"status": "ok", "message": "已替換"})
    monkeypatch.setattr(QtWidgets.QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: ("C:/fix/head.png", "")))
    monkeypatch.setattr(win, "_ask", lambda *a: pytest.fail("沒有受影響的部件不需要詢問"))
    win.listParts.setCurrentRow(1)
    win.replace_part()
    assert wait(lambda: win.job is None)


def test_open_folder_shows_deliver_folder_when_it_exists(win, monkeypatch, tmp_path):
    # 使用者只需要交付內容：有 deliver/ 就開它，工作目錄的中間檔不擺在眼前；還沒交付過才開專案資料夾
    opened = []
    monkeypatch.setattr(app.QtGui.QDesktopServices, "openUrl", lambda url: opened.append(Path(url.toLocalFile())) or True)
    win.workdir = str(tmp_path)
    win.btnFolder.click()
    (tmp_path / "deliver").mkdir()
    win.btnFolder.click()
    assert opened == [tmp_path, tmp_path / "deliver"]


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
    for name in ("viewer_open", "check"):
        monkeypatch.setattr(service, name, lambda wd, n=name, **k: ran.append(n) or {"status": "ok", "message": "ok", "checks": []})
    monkeypatch.setattr(service, "export_assets", lambda wd, dest: ran.append("export") or {"status": "ok", "message": "ok", "path": str(tmp_path)})
    monkeypatch.setattr(service, "generate", lambda *a, **k: ran.append("generate") or {"status": "PASS", "message": "生成完成"})
    monkeypatch.setattr(QtWidgets.QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(tmp_path)))
    monkeypatch.setattr(win, "_ask", lambda *a: True)
    assert not win.btnReanalyze.isEnabled() and not win.btnPrompt.isEnabled()  # 只有 AI 功能停用
    for b in (win.btnViewer, win.btnCheck, win.btnExport, win.btnGenerate):
        assert b.isEnabled(), b.objectName()
        b.click()
        assert wait(lambda: win.job is None)
    drag(win.sliders["energy"], 150)
    win.btnApply.click()
    assert wait(lambda: win.job is None and calls["apply_params"] == 1)
    assert ran == ["viewer_open", "check", "export", "generate"]


# ---------- 部件檢視與修復（Final Consolidation 8.1～8.6） ----------

def _solid(w, h, rgba):
    from PIL import Image
    return Image.new("RGBA", (w, h), rgba)


def _pixel(label, x, y):
    return label.pixmap().toImage().pixelColor(x, y).name()


def _centre(label):
    return _pixel(label, label.pixmap().width() // 2, label.pixmap().height() // 2)


@pytest.fixture
def views(monkeypatch, tmp_path):
    """原圖藍、合成紅、單一部件綠（左上角一個透明像素看背景）。"""
    src = tmp_path / "src.png"
    _solid(40, 30, (0, 0, 255, 255)).save(src)
    part = _solid(10, 8, (0, 255, 0, 255))
    part.putpixel((0, 0), (0, 0, 0, 0))
    monkeypatch.setattr(service, "layer_preview", lambda wd, hidden=(), highlight=None: _solid(40, 30, (255, 0, 0, 255)))
    monkeypatch.setattr(service, "part_image", lambda wd, p: (part, (5, 6)) if p == "head" else (None, (0, 0)))
    return src


def test_source_composite_and_single_part_views_zoom_and_three_backgrounds(win, views):
    win.image = str(views)
    win.btnShowLayers.click()
    win.btnShowSource.click()
    p = win.preview
    assert _centre(p) == "#0000ff"
    win.listParts.setCurrentRow(1)  # head
    assert win.btnShowLayers.isChecked() and _centre(p) == "#ff0000"
    win.btnShowPart.click()
    assert _centre(p) == "#00ff00"
    win.comboZoom.setCurrentIndex(win.comboZoom.findData(4))
    assert (p.pixmap().width(), p.pixmap().height()) == (40, 32)  # 10×8 放大 4 倍
    for bg, want in (("white", "#ffffff"), ("dark", "#3a3a3a"), ("checker", "#9a9a9a")):
        win.comboBg.setCurrentIndex(win.comboBg.findData(bg))
        assert _pixel(p, 1, 1) == want, bg  # 透明像素透出背景
    assert _pixel(p, 1, 1) != _pixel(p, 9, 1)  # 棋盤格：相鄰格子顏色不同
    win.listParts.setCurrentRow(0)  # body 沒有圖層
    assert p.text() == "這個部件沒有圖層"


FOREIGN = {"kind": "foreign", "part": "head", "from": "weapon", "basis": ["ownership", "seethrough"], "px": 812,
           "bbox": [7, 8, 4, 2]}


def _open_with(win, monkeypatch, **extra):
    base = service.open_project(WD)
    monkeypatch.setattr(service, "open_project", lambda wd: {**base, **extra})
    win.open_project(WD)


def test_part_with_foreign_pixels_is_marked_framed_and_explained_plainly(win, monkeypatch, views):
    _open_with(win, monkeypatch, defects=[FOREIGN])
    head, body = win.listParts.item(1), win.listParts.item(0)
    assert not head.icon().isNull() and body.icon().isNull()
    assert "武器" in head.toolTip()
    win.listParts.setCurrentRow(1)
    assert win.preview.boxes == [[7, 8, 4, 2]]  # 合成圖上框出位置（原圖座標）
    win.btnShowPart.click()
    assert win.preview.boxes == [(2, 2, 4, 2)]  # 單一部件：換成部件圖層的座標
    issue = win.labelPartIssue.text()
    assert "武器" in issue and "混進" in issue
    shown = " ".join(_screen_texts(win))
    for raw in ("foreign", "812", "ownership", "seethrough", "bbox", "px"):
        assert raw not in shown, raw
    assert win.textAdvanced.isHidden() and "foreign" in win.textAdvanced.toPlainText()  # 工程資訊預設收合
    win.btnAdvanced.click()
    assert not win.textAdvanced.isHidden()


def test_quality_check_result_updates_problem_markers(win, monkeypatch):
    monkeypatch.setattr(service, "check", lambda wd: {"status": "FAIL", "message": "有未通過的項目", "checks": [],
                                                      "defects": [{**FOREIGN, "part": "body"}]})
    assert win.listParts.item(0).icon().isNull()
    win.btnCheck.click()
    assert wait(lambda: win.job is None)
    assert not win.listParts.item(0).icon().isNull() and win.listParts.item(1).icon().isNull()


def test_quality_findings_read_as_to_optimize_with_a_suggestion_each(win, monkeypatch):
    """品質檢查找到要改善的地方不是程式失敗：顯示「待優化」（提醒色，不是錯誤紅），每一項附建議；真正的工作失敗仍是「失敗」。"""
    checks = [{"name": "animations", "status": "FAIL", "detail": "happy 長度 1.2 秒"},
              {"name": "spine_import", "status": "BLOCKED", "detail": "試用版"},
              {"name": "seams", "status": "NOT_TESTED", "detail": ""}]
    monkeypatch.setattr(service, "check", lambda wd: {"status": "FAIL", "message": "有待優化的項目", "checks": checks})
    win.btnCheck.click()
    assert wait(lambda: win.job is None)
    assert win.labelResult.text() == "待優化" and "#ffb74d" in win.labelResult.styleSheet()
    text = win.labelError.text()
    assert text.startswith("待優化 1 項、待處理 1 項") and "另有 1 項尚未檢查" in text, text
    assert not [w for w in ("失敗", "未通過", "不通過", "沒有通過") if w in text], text
    bullets = [ln for ln in text.splitlines() if ln.startswith("・")]
    assert len(bullets) == 2 and all("建議：" in ln for ln in bullets) and "（待處理）" in bullets[1], bullets
    assert "#ffb74d" in win.labelError.styleSheet()
    assert win.stage_marks["validate"][1].text() == "待優化" and win.btnRetry.isHidden()
    win._start("viewer", lambda p, c: 1 / 0)  # 真正的工作失敗：照舊是錯誤紅與原因
    assert wait(lambda: win.job is None)
    assert win.labelResult.text() == "失敗" and "#ff8a80" in win.labelResult.styleSheet()
    assert "未預期" in win.labelError.text() and "#ffb74d" not in win.labelError.styleSheet()
    assert not win.btnRetry.isHidden()


def test_check_that_crashed_is_still_a_failure(win, monkeypatch):
    """品質檢查本身當掉（沒有 checks）不是「待優化」。"""
    monkeypatch.setattr(service, "check", lambda wd: {"status": "FAIL", "message": service.UNEXPECTED,
                                                      "next": service.UNEXPECTED_NEXT})
    win.btnCheck.click()
    assert wait(lambda: win.job is None)
    assert win.labelResult.text() == "失敗" and "未預期" in win.labelError.text()


def _part_calls(monkeypatch, gate=None):
    seen = []

    def fake(name):
        def call(wd, part, progress=None, cancelled=None, expand=False, quality="standard", **kw):
            seen.append((name, part, quality, expand, kw.get("png")))
            progress("prepare", 0.1, "處理中")
            if gate is not None:
                gate.wait(5)
            if cancelled():
                return {"status": "cancelled", "message": "已取消；已還原到操作前"}
            return {"status": "ok", "message": "完成"}
        return call
    for name in ("resplit_part", "repair_part", "replace_part"):
        monkeypatch.setattr(service, name, fake(name))
    return seen


def test_resplit_and_repair_only_the_selected_part(win, monkeypatch):
    seen = _part_calls(monkeypatch)
    assert not win.btnResplit.isEnabled() and not win.btnRepair.isEnabled()  # 還沒選部件
    win.listParts.setCurrentRow(1)
    win.btnResplit.click()
    assert wait(lambda: win.job is None and seen)
    win.comboSource.setCurrentIndex(win.comboSource.findData("local"))
    win.repair_part()
    assert wait(lambda: win.job is None and len(seen) == 2)
    assert [(n, p) for n, p, *_ in seen] == [("resplit_part", "head"), ("repair_part", "head")]


def test_quality_mode_reaches_the_core_and_is_independent_of_source(win, monkeypatch):
    seen = _part_calls(monkeypatch)
    win.listParts.setCurrentRow(1)
    assert win.comboQuality.currentData() == "standard"
    win.comboQuality.setCurrentIndex(win.comboQuality.findData("high"))
    win.comboSource.setCurrentIndex(win.comboSource.findData("manual"))
    win.comboSource.setCurrentIndex(win.comboSource.findData("local"))
    assert win.comboQuality.currentData() == "high"  # 換來源不影響品質模式
    win.repair_part()
    assert wait(lambda: win.job is None and seen)
    win.comboQuality.setCurrentIndex(win.comboQuality.findData("standard"))
    assert win.comboSource.currentData() == "local"  # 換品質模式不影響來源
    win.btnResplit.click()
    assert wait(lambda: win.job is None and len(seen) == 2)
    assert [s[:3] for s in seen] == [("repair_part", "head", "high"), ("resplit_part", "head", "standard")]


def test_repair_sources_are_local_and_manual_only_with_no_cloud_option_or_note(win, monkeypatch):
    """雲端產圖（進階 AI）已拿掉：補圖來源只有本機與人工替換，畫面上也沒有它不能用的提示。"""
    seen = _part_calls(monkeypatch)
    assert [win.comboSource.itemText(i) for i in range(win.comboSource.count())] == ["本機", "人工替換"]
    win.listParts.setCurrentRow(1)
    win.comboSource.setCurrentIndex(win.comboSource.findData("manual"))
    win.comboSource.setCurrentIndex(win.comboSource.findData("local"))
    win.repair_part()
    assert wait(lambda: win.job is None and seen)
    texts = _screen_texts(win) + [w.toolTip() for w in win.findChildren(QtWidgets.QWidget)]
    assert not [t for t in texts if "進階 AI" in t or "雲端影像" in t]


def test_part_job_shows_progress_elapsed_cancel_and_retry(win, monkeypatch):
    gate = threading.Event()
    seen = _part_calls(monkeypatch, gate)
    win.listParts.setCurrentRow(1)
    win.btnResplit.click()
    assert wait(lambda: "正在處理部件" in win.labelStatus.text())
    assert win.labelElapsed.text().startswith("已等") and win.btnCancel.isEnabled()
    win.btnCancel.click()
    gate.set()
    assert wait(lambda: win.job is None)
    assert win.labelResult.text() == "已取消" and not win.btnRetry.isHidden()
    win.btnRetry.click()
    assert wait(lambda: win.job is None and len(seen) == 2)
    assert seen[1][:2] == ("resplit_part", "head")


def test_candidates_side_by_side_blocked_shows_reason_and_cannot_apply(win, monkeypatch, views, tmp_path):
    seen = _part_calls(monkeypatch)
    good, bad = tmp_path / "good.png", tmp_path / "bad.png"
    _solid(10, 8, (255, 255, 0, 255)).save(good)
    _solid(10, 8, (255, 0, 255, 255)).save(bad)
    monkeypatch.setattr(service, "part_candidates", lambda wd, p: [
        {"label": "本機補圖模型（MI-GAN）", "ok": False, "reason": "補出的輪廓露出太多", "raw": {}}])
    monkeypatch.setattr(service, "check_candidate", lambda wd, p, png: (True, "") if Path(png) == good else
                        (False, "這張圖的尺寸無法定位"))
    monkeypatch.setattr(QtWidgets.QFileDialog, "getOpenFileNames", staticmethod(lambda *a, **k: ([str(good), str(bad)], "")))
    win.listParts.setCurrentRow(1)
    win.comboSource.setCurrentIndex(win.comboSource.findData("manual"))
    win.repair_part()
    assert not seen  # 人工替換先成為候選，不直接改寫
    assert win.listCandidates.count() == 3
    for row, reason in ((1, "尺寸無法定位"), (2, "輪廓露出太多")):
        win.listCandidates.setCurrentRow(row)
        assert reason in win.labelCandidate.text() and not win.btnApplyCandidate.isEnabled()
        assert reason in win.listCandidates.item(row).text()
        win.apply_candidate()  # 就算繞過停用的按鈕也不會套用
        assert not seen
    win.listCandidates.setCurrentRow(0)
    assert win.btnApplyCandidate.isEnabled()
    assert _centre(win.previewAfter) == "#ffff00" and _centre(win.previewBefore) == "#00ff00"  # 之前＝目前圖層，之後＝候選
    win.btnApplyCandidate.click()
    assert wait(lambda: win.job is None and seen)
    assert seen[0][0] == "replace_part" and seen[0][1] == "head" and seen[0][4] == str(good)
    assert "已套用" in win.labelCandidate.text() and _centre(win.previewBefore) == "#00ff00"


# ---------- 8.5 待套用參數與外部更新 ----------

def test_pending_survives_external_update_and_overlap_is_asked_not_overwritten(win, calls, monkeypatch):
    win.comboAnim.setCurrentIndex(win.comboAnim.findData("happy"))
    drag(win.sliders["energy"], 150)
    drag(win.sliders["hair"], 120)
    calls["disk"] = {"idle": dict(DEFAULTS), "happy": {**DEFAULTS, "energy": 1.3}}  # 別的程式（AI／命令列）改了幅度
    win._reload()
    assert win.pending == {("happy", "energy"): 1.5, ("happy", "hair"): 1.2}  # 重新載入後仍保留
    asked = []
    monkeypatch.setattr(win, "_ask", lambda title, text, yes, no: asked.append(text) or False)
    win.btnApply.click()
    assert wait(lambda: win.job is None and calls["apply_params"] == 1)
    assert len(asked) == 1 and "動作幅度" in asked[0] and "頭髮" not in asked[0]
    assert calls["writes"] == [{"happy": {"hair": 1.2}}]  # 重疊的鍵沒有被覆蓋
    assert win.sliders["energy"].value() == 130


def test_overlap_overwritten_only_when_artist_agrees(win, calls, monkeypatch):
    win.comboAnim.setCurrentIndex(win.comboAnim.findData("happy"))
    drag(win.sliders["energy"], 150)
    calls["disk"] = {"idle": dict(DEFAULTS), "happy": {**DEFAULTS, "energy": 1.3}}
    monkeypatch.setattr(win, "_ask", lambda *a: True)
    win.btnApply.click()
    assert wait(lambda: win.job is None and calls["apply_params"] == 1)
    assert calls["writes"] == [{"happy": {"energy": 1.5}}]


def test_four_params_apply_in_one_transaction(win, calls):
    win.comboAnim.setCurrentIndex(win.comboAnim.findData("happy"))
    for key, v in (("energy", 150), ("speed", 120), ("hair", 80), ("body", 130)):
        drag(win.sliders[key], v)
    win.btnApply.click()
    assert wait(lambda: win.job is None and calls["apply_params"] == 1)
    assert calls["writes"] == [{"happy": {"energy": 1.5, "speed": 1.2, "hair": 0.8, "body": 1.3}}]


# ---------- 8.6 逐一觸發每個控制項：每個都呼叫到後端或改變了檢視 ----------

def _controls(root):
    """畫面上可以操作的控制項：有名稱的按鈕、下拉、滑桿、數字框、輸入框、清單，加上對話框按鈕列的按鈕（以文字命名）。"""
    kinds = (QtWidgets.QAbstractButton, QtWidgets.QComboBox, QtWidgets.QSlider, QtWidgets.QAbstractSpinBox,
             QtWidgets.QLineEdit, QtWidgets.QListWidget)
    out = {}
    for w in root.findChildren(QtWidgets.QWidget):
        if not isinstance(w, kinds) or w.objectName().startswith("qt_"):
            continue
        if w.objectName():
            out[w.objectName()] = w
        elif isinstance(w.parent(), QtWidgets.QDialogButtonBox):
            out[f"box:{w.text()}"] = w
    return out


def _view(root):
    """檢視狀態：每個子元件的可見、啟用、文字、勾選、選取、數值與圖片（狀態列訊息也算）。"""
    out = [root.isVisible(), root.statusBar().currentMessage() if isinstance(root, QtWidgets.QMainWindow) else ""]
    for w in root.findChildren(QtWidgets.QWidget):
        row = [w.objectName(), w.isVisibleTo(root), w.isEnabled()]
        for attr in ("text", "isChecked", "currentIndex", "value", "toPlainText", "currentRow", "count"):
            f = getattr(w, attr, None)
            if callable(f):
                try:
                    v = f()
                except TypeError:
                    continue
                row.append((v.row(), v.column()) if isinstance(v, app.QtCore.QModelIndex) else v)  # repr 帶記憶體位址
        if isinstance(w, QtWidgets.QLabel):
            row.append(w.pixmap().cacheKey())
        if isinstance(w, QtWidgets.QListWidget):
            row += [w.item(i).checkState() for i in range(w.count())]
        out.append(repr(row))
    return out


def _fire(w):
    if isinstance(w, QtWidgets.QAbstractButton):
        w.click()
    elif isinstance(w, QtWidgets.QComboBox):
        model = w.model()
        i = next(i for i in range(w.count()) if i != w.currentIndex() and model.item(i).isEnabled())
        w.setCurrentIndex(i)
        w.activated.emit(i)
    elif isinstance(w, QtWidgets.QSlider):
        drag(w, w.value() + 10 if w.value() + 10 <= w.maximum() else w.value() - 10)
    elif isinstance(w, QtWidgets.QAbstractSpinBox):
        w.stepUp()
    elif isinstance(w, QtWidgets.QLineEdit):
        w.setText("讓角色更活潑")
        w.returnPressed.emit()
    elif isinstance(w, QtWidgets.QListWidget):
        w.setCurrentRow((w.currentRow() + 1) % w.count())
        item = w.currentItem()
        if item.flags() & app.Qt.ItemIsUserCheckable:
            item.setCheckState(app.Qt.Unchecked if item.checkState() == app.Qt.Checked else app.Qt.Checked)


@pytest.fixture
def backend(calls, monkeypatch, tmp_path):
    """所有會做事的後端換成記錄呼叫的假物件；檔案對話框回固定的路徑，對話框一律回答「是」。"""
    log = []
    png = tmp_path / "fix.png"
    from PIL import Image
    Image.new("RGBA", (4, 4), (255, 0, 0, 255)).save(png)
    (tmp_path / "java.exe").write_bytes(b"")
    done = {"status": "ok", "message": "完成", "checks": [], "defects": [], "path": str(tmp_path)}
    gate = threading.Event()
    gate.set()

    def rec(name, result=done):
        def call(*a, **k):
            log.append(name)
            if not gate.is_set():
                gate.wait(5)
            return dict(result)
        return call
    for name in ("viewer_open", "check", "restore", "export_assets", "generate", "replace_part", "resplit_part",
                 "repair_part", "install_viewer", "set_tool_paths", "save_provider_settings", "out_root", "new_project"):
        monkeypatch.setattr(service, name, rec(name))
    monkeypatch.setattr(service, "new_project", rec("new_project", {**done, "workdir": WD, "image": str(png)}))
    monkeypatch.setattr(service, "out_root", lambda path=None: (log.append("out_root") if path else None) or str(tmp_path))
    orig_apply, orig_open = service.apply_params, service.open_project
    monkeypatch.setattr(service, "apply_params", lambda *a, **k: log.append("apply_params") or orig_apply(*a, **k))
    monkeypatch.setattr(service, "open_project", lambda wd: log.append("open_project") or orig_open(wd))
    monkeypatch.setattr(service, "check_candidate", lambda wd, p, f: log.append("check_candidate") or (True, ""))
    monkeypatch.setattr(service, "part_candidates", lambda wd, p: [{"label": "邊緣延伸", "ok": False, "reason": "輪廓不合", "raw": {}}])
    monkeypatch.setattr(service, "recent", lambda: [{"workdir": str(tmp_path)}])
    monkeypatch.setattr(service, "environment", lambda out_root=None: [{"name": "Java", "status": "PASS", "detail": "ok"}])
    monkeypatch.setattr(agent, "detect", lambda: log.append("detect") or {"claude": {"available": True, "detail": "可用"},
                                                                          "codex": {"available": False, "detail": "找不到 codex"}})
    monkeypatch.setattr(agent, "make_parts", rec("make_parts", {"status": "FAIL", "message": "AI 沒有回應"}))
    monkeypatch.setattr(agent, "adjust_motion", rec("adjust_motion", {"status": "FAIL", "message": "AI 沒有回應"}))
    for dlg in (app.EnvDialog, app.ProviderDialog):
        monkeypatch.setattr(dlg, "exec", lambda self, n=dlg.__name__: log.append(n) or 0)
    monkeypatch.setattr(QtWidgets.QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(png), "")))
    monkeypatch.setattr(QtWidgets.QFileDialog, "getOpenFileNames", staticmethod(lambda *a, **k: ([str(png)], "")))
    monkeypatch.setattr(QtWidgets.QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(tmp_path)))
    monkeypatch.setattr(app.QtGui.QDesktopServices, "openUrl", lambda url: log.append("openUrl") or True)
    return {"log": log, "gate": gate, "png": png, "fail": rec("failing", {"status": "FAIL", "message": "壞了"})}


def _main(backend, monkeypatch):
    w = app.MainWindow()
    w.debounce.setInterval(30)
    monkeypatch.setattr(service, "get_params", lambda wd: w.params)
    w._ask = lambda *a: backend["log"].append("ask") or True
    assert wait(lambda: w.agent_info is not None)
    w.open_project(WD)
    w.listParts.setCurrentRow(1)
    w.candidates["head"] = [{"label": "人工替換：fix.png", "ok": True, "reason": "", "png": str(backend["png"])}]
    w._show_part_info()
    return w


def _prep_main(w, name, backend):
    """有些控制項要在特定狀態才有作用（例如有尚未套用的修改、有工作在跑、上一個工作失敗）：先把畫面帶到那個狀態。"""
    if "Mesh" in name and name != "btnMeshToggle":  # 進階網格設定預設收合：先展開
        w.btnMeshToggle.setChecked(True)
    if name.startswith("btnMeshPreset"):  # 目前就是這個面數時按了不會變：先換成別的值
        w.spinMeshTarget.setValue(700)
    if name in ("btnApply", "btnDiscard", "btnDefaults") or name.startswith("btnReset"):
        key = name[len("btnReset"):].lower() if name.startswith("btnReset") else "energy"
        drag(w.sliders[key], w.sliders[key].value() + 7)
    elif name == "btnApplyCandidate":
        w.listCandidates.setCurrentRow(0)
    elif name == "btnCancel":
        backend["gate"].clear()
        w.resplit_part()
        assert wait(lambda: w.job is not None and w.btnCancel.isEnabled())
    elif name == "btnRetry":
        w._start("part", backend["fail"])
        assert wait(lambda: w.job is None and not w.btnRetry.isHidden())
    elif name == "btnPrompt":
        w.editPrompt.setText("讓角色更活潑")
    elif name == "comboSource":
        w.comboSource.setCurrentIndex(w.comboSource.findData("manual"))


def _exercise(make, prep, backend, skip=()):
    """每個控制項都在新開的畫面上觸發一次：呼叫了後端或檢視狀態改變才算有作用。回傳 (沒作用的, 停用的)。"""
    first = make()
    names = sorted(_controls(first))
    first.close()
    idle, disabled = [], {}
    for name in names:
        root = make()
        prep(root, name)
        w = _controls(root)[name]
        if not w.isVisibleTo(root) or name in skip:
            continue
        if not w.isEnabled():
            disabled[name] = w.toolTip()
            continue
        if isinstance(w, QtWidgets.QAbstractButton) and w.isChecked() and w.group() and w.group().exclusive():
            next(b for b in w.group().buttons() if b is not w and b.isEnabled()).click()  # 已選的那一個：先選別的
        before, calls_before = _view(root), len(backend["log"])
        _fire(w)
        backend["gate"].set()
        assert wait(lambda: getattr(root, "job", None) is None and getattr(root, "_job", None) is None)
        QtWidgets.QApplication.processEvents()
        if len(backend["log"]) == calls_before and _view(root) == before:
            idle.append(name)
        root.close()
    return names, idle, disabled


def test_every_main_window_control_reaches_the_backend_or_changes_the_view(backend, monkeypatch):
    names, idle, disabled = _exercise(lambda: _main(backend, monkeypatch),
                                      lambda w, n: _prep_main(w, n, backend), backend)
    assert {"btnResplit", "btnRepair", "btnApplyCandidate", "comboZoom", "comboBg", "comboQuality", "comboSource",
            "btnShowPart", "btnAdvanced", "listCandidates", "btnCancel", "btnRetry"} <= set(names)
    assert set(MESH_CONTROLS) <= set(names)
    assert idle == []
    assert all(disabled.values()), disabled  # 停用的控制項都說明原因
    assert set(disabled) <= {"btnAnim_idle", "btnStage_animate", "btnStage_validate", *app.LOCKED}, disabled  # 停用原因都在提示裡
    assert all(disabled[n].startswith("尚未開放") for n in app.LOCKED if n in disabled), disabled


def test_every_dialog_control_reaches_the_backend_or_changes_the_view(backend, monkeypatch):
    def env():
        d = app.EnvDialog(None, found={})
        d.show()
        return d

    def env_prep(d, name):
        if name == "btnCancelInstall":
            backend["gate"].clear()
            d.btnInstall.click()
            assert wait(lambda: d._job is not None and not d.btnCancelInstall.isHidden())

    def provider():
        d = app.ProviderDialog(None, found={})
        d.show()
        return d
    for make, prep in ((env, env_prep), (provider, lambda d, n: None)):
        names, idle, disabled = _exercise(make, prep, backend)
        # 「自動選擇」時模型固定用各 AI 的預設：停用並在提示裡說明
        assert names and idle == [] and set(disabled) <= {"comboModel"} and all(disabled.values()), (make.__name__, idle, disabled)


def test_blocked_repair_result_becomes_a_candidate_that_cannot_be_applied(win, monkeypatch, views, tmp_path):
    layer = tmp_path / "blocked.png"
    _solid(10, 8, (0, 255, 255, 255)).save(layer)
    seen = []
    monkeypatch.setattr(service, "repair_part", lambda wd, part, **k: seen.append(part) or {
        "status": "BLOCKED", "message": "沒有套用", "candidate": str(layer), "affected": [],
        "defects": [{"kind": "overfill", "part": "head", "from": None, "basis": ["outside_target:standard"], "px": 30,
                     "bbox": [5, 6, 3, 3]}]})
    win.listParts.setCurrentRow(1)
    win.repair_part()
    assert wait(lambda: win.job is None and seen)
    assert win.listCandidates.count() == 1
    win.listCandidates.setCurrentRow(0)
    assert "超出" in win.labelCandidate.text() and not win.btnApplyCandidate.isEnabled()
    assert _centre(win.previewAfter) == "#00ffff"  # 被擋下的結果與目前版本並排
    assert "overfill" not in win.labelCandidate.text() and "outside_target" not in win.labelError.text()


def test_manual_candidate_blocked_on_apply_is_marked_with_reason(win, monkeypatch, views, tmp_path):
    good = tmp_path / "good.png"
    _solid(10, 8, (255, 255, 0, 255)).save(good)
    monkeypatch.setattr(service, "check_candidate", lambda wd, p, png: (True, ""))
    monkeypatch.setattr(QtWidgets.QFileDialog, "getOpenFileNames", staticmethod(lambda *a, **k: ([str(good)], "")))
    monkeypatch.setattr(service, "replace_part", lambda wd, part, png, **k: {
        "status": "BLOCKED", "message": "沒有套用", "affected": [],
        "defects": [{"kind": "foreign", "part": "head", "from": "weapon", "basis": ["ownership"], "px": 9, "bbox": [5, 6, 2, 2]}]})
    win.listParts.setCurrentRow(1)
    win.comboSource.setCurrentIndex(win.comboSource.findData("manual"))
    win.repair_part()
    win.listCandidates.setCurrentRow(0)
    win.btnApplyCandidate.click()
    assert wait(lambda: win.job is None)
    win.listCandidates.setCurrentRow(0)
    assert "武器" in win.labelCandidate.text() and not win.btnApplyCandidate.isEnabled()


def test_selftest_opens_viewer_on_isolated_desktop_but_user_click_opens_normally(win, monkeypatch, tmp_path):
    """自我測試（automated）按「開啟 Viewer」只開在隔離桌面、不搶使用者前景；使用者自己按時一般開啟。"""
    desks = []
    monkeypatch.setattr(service.viewer_bridge, "open_viewer",
                        lambda wd, desktop=None, job=None: desks.append(desktop) or {"status": "PASS"})
    win.workdir = str(tmp_path)
    for automated in (True, False):
        win.automated = automated
        win.btnViewer.click()
        assert wait(lambda: win.job is None and len(desks) == [True, False].index(automated) + 1)
    assert desks[0] and desks[1] is None, desks


# ---------- 5.8 進階網格設定 ----------

MESH_CONTROLS = ("btnMeshToggle", "checkMeshEnabled", "sliderMeshTarget", "spinMeshTarget", "btnMeshPreset500",
                 "btnMeshPreset1000", "btnMeshPreset2000", "btnMeshPreset3000", "comboMeshMode",
                 "checkMeshLines", "checkMeshPart", "spinMeshDensity", "btnMeshRegen", "btnMeshRestore")


def test_mesh_settings_start_collapsed_and_off(win):
    assert not win.btnMeshToggle.isChecked() and not win.boxMesh.isVisibleTo(win)
    win.btnMeshToggle.click()
    assert win.boxMesh.isVisibleTo(win) and not win.checkMeshEnabled.isChecked()
    assert win.spinMeshTarget.value() == 2000 and win.sliderMeshTarget.value() == 2000


def test_dragging_mesh_slider_starts_no_job_only_pending(win, calls):
    win.btnMeshToggle.click()
    drag(win.sliderMeshTarget, 1000, 2500, 2800)
    settle(0.3)
    assert win.job is None and calls["apply_params"] == 0
    assert win.spinMeshTarget.value() == 2800 and "1 項" in win.labelPending.text() and win.btnApply.isEnabled()


def test_mesh_target_out_of_range_is_held_at_the_limits(win):
    from PySide6.QtTest import QTest
    win.btnMeshToggle.click()
    seen = []
    win.spinMeshTarget.valueChanged.connect(seen.append)
    for typed in ("50", "20000", "0", "-300"):
        win.spinMeshTarget.selectAll()
        QTest.keyClicks(win.spinMeshTarget, typed)
        QTest.keyClick(win.spinMeshTarget, app.Qt.Key_Return)
    assert all(100 <= v <= 3000 for v in seen), seen  # 範圍外的數字打不進去，也不會進到待套用
    assert 100 <= win.mesh_pending.get("target", 2000) <= 3000
    win.spinMeshTarget.setValue(20000)
    assert win.spinMeshTarget.value() == 3000 and win.mesh_pending["target"] == 3000
    win.sliderMeshTarget.setValue(50)
    assert win.spinMeshTarget.value() == 100 and win.mesh_pending["target"] == 100
    assert (win.sliderMeshTarget.minimum(), win.sliderMeshTarget.maximum()) == (100, 3000)
    assert service.MESH_RANGE == (100, 3000) and "3,000" in win.spinMeshTarget.toolTip()


def test_presets_set_the_target_and_stay_within_the_limit(win):
    win.btnMeshToggle.click()
    presets = [b for b in win.boxMesh.findChildren(QtWidgets.QPushButton) if b.objectName().startswith("btnMeshPreset")]
    assert [b.text() for b in presets] == ["500", "1,000", "2,000", "3,000"]
    for b in presets:
        b.click()
        assert win.spinMeshTarget.value() == int(b.text().replace(",", ""))


def test_mesh_and_two_params_apply_in_one_transaction_then_show_actual_counts(win, calls):
    win.comboAnim.setCurrentIndex(win.comboAnim.findData("happy"))
    win.btnMeshToggle.click()
    win.checkMeshEnabled.click()
    win.comboMeshMode.setCurrentIndex(win.comboMeshMode.findData("uniform"))
    win.spinMeshTarget.setValue(2500)
    drag(win.sliders["energy"], 150)
    drag(win.sliders["hair"], 80)
    assert calls["apply_params"] == 0
    win.btnApply.click()
    assert wait(lambda: win.job is None and calls["apply_params"] == 1)
    assert calls["writes"] == [{"happy": {"energy": 1.5, "hair": 0.8}}]
    assert calls["mesh"] == [{"enabled": True, "target": 2500, "mode": "uniform", "per_part": {}}]
    text = win.labelMeshStats.text()
    assert all(s in text for s in ("2,500", "1,874", "1,020", "頭", "身體", "面數低於目標")), text
    assert not win.mesh_pending and not win.pending


def test_failed_mesh_apply_stays_pending_for_retry(win, calls, monkeypatch):
    monkeypatch.setattr(service, "apply_params", lambda wd, **k: calls.__setitem__("apply_params", 1) or
                        {"status": "FAIL", "message": "網格產生失敗", "mesh": dict(MESH_OFF)})
    win.btnMeshToggle.click()
    win.spinMeshTarget.setValue(500)
    win.btnApply.click()
    assert wait(lambda: win.job is None and calls["apply_params"] == 1)
    assert win.mesh_pending == {"target": 500} and win.spinMeshTarget.value() == 500


def test_per_part_mesh_and_density_are_sent(win, calls):
    win.btnMeshToggle.click()
    win.listParts.setCurrentRow(1)  # head
    win.checkMeshPart.click()
    win.spinMeshDensity.setValue(150)
    win.btnApply.click()
    assert wait(lambda: win.job is None and calls["apply_params"] == 1)
    assert calls["mesh"][0]["per_part"] == {"head": {"enabled": True, "density": 1.5}}


def test_density_alone_does_not_pin_the_part_to_no_mesh(win, calls):
    """Mesh 關著時勾選框顯示未勾選：只調密度不得送出 enabled=False（之後開 Mesh 這個部件會永遠是 region）。"""
    win.btnMeshToggle.click()
    win.listParts.setCurrentRow(1)  # head
    assert not win.checkMeshPart.isChecked()
    win.spinMeshDensity.setValue(150)
    win.btnApply.click()
    assert wait(lambda: win.job is None and calls["apply_params"] == 1)
    assert calls["mesh"][0]["per_part"] == {"head": {"density": 1.5}}


def test_regenerate_applies_current_settings(win, calls):
    win.btnMeshToggle.click()
    win.btnMeshRegen.click()
    assert wait(lambda: win.job is None and calls["apply_params"] == 1)
    assert calls["mesh"] == [{"enabled": False, "target": 2000, "mode": "adaptive", "per_part": {}}]


# ---------- 尚未開放的功能（面試前收斂：灰色、不能按、滑鼠移上去說明） ----------

def _hover_tip(win, w):
    """真的把滑鼠移到停用的控制項上，等 Qt 跳出提示：回傳提示文字（沒出現回傳 None）。"""
    from PySide6.QtTest import QTest
    QtWidgets.QToolTip.hideText()
    assert wait(lambda: not QtWidgets.QToolTip.isVisible(), 3)  # 上一個提示收掉後才量這一個
    for t in QtWidgets.QApplication.topLevelWidgets():  # 前面的測試可能留下開著的對話框，會擋住主視窗的滑鼠事件
        if isinstance(t, QtWidgets.QDialog) and t.isVisible():
            t.close()
    w.window().show()
    w.window().activateWindow()  # Qt 只在使用中的視窗跳提示
    assert wait(w.window().isActiveWindow, 3)
    for area in win.findChildren(QtWidgets.QScrollArea):
        if area.isAncestorOf(w):
            area.ensureWidgetVisible(w)
    QTest.mouseMove(w.window(), QtCore.QPoint(1, 1))
    QTest.mouseMove(w, w.rect().center())
    return QtWidgets.QToolTip.text() if wait(QtWidgets.QToolTip.isVisible, 3) else None


def test_unfinished_features_are_locked_with_a_hover_hint(win, calls, monkeypatch):
    assert set(app.LOCKED) == {"btnPart", "btnRepair", "btnRestore", "btnMeshRestore", "comboSource"}
    win.btnMeshToggle.setChecked(True)
    win.listParts.setCurrentRow(1)  # 有專案、選了部件、沒有工作：原本會全部打開的狀態
    win.open_project(WD)  # 重新載入專案也不會打開
    win.listParts.setCurrentRow(1)
    win._update_enabled()
    for name, tip in app.LOCKED.items():
        w = win.findChild(QtWidgets.QWidget, name)
        assert not w.isEnabled(), name
        assert tip.startswith("尚未開放。預計功能：") and w.toolTip() == tip, name
        shown = _hover_tip(win, w)
        assert shown == tip, (name, shown)
    assert win.comboSource.currentData() == "local"
    for b in (win.btnResplit, win.btnMeshRegen, win.btnCheck, win.btnExport, win.btnViewer, win.btnGenerate):
        assert b.isEnabled(), b.objectName()  # 其他功能照常可用


def test_selftest_checks_restore_is_locked_instead_of_clicking_it(win, monkeypatch, tmp_path):
    clicked = []
    monkeypatch.setattr(service, "restore", lambda wd: clicked.append(wd) or {"status": "ok", "message": "已還原"})
    monkeypatch.setattr(service, "viewer_open", lambda wd, desktop=None: {"status": "ok", "message": "ok"})
    monkeypatch.setattr(service, "export_assets", lambda wd, dest: {"status": "ok", "message": "ok", "path": str(dest)})
    monkeypatch.setattr(service, "viewer_status", lambda wd: {"status": "ok", "running": True, "pid": None, "desktop": None})
    monkeypatch.setattr(app.subprocess, "run", lambda *a, **k: pytest.fail("自我檢查不該結束不是自己開的 Viewer"))
    app.selftest(win, WD, tmp_path)
    steps = {s["step"]: s for s in json.loads((tmp_path / "selftest.json").read_text(encoding="utf-8"))["steps"]}
    assert "版本還原" not in steps and not clicked
    assert steps["版本還原尚未開放"]["result"] == "PASS", steps["版本還原尚未開放"]
    assert list(steps)[-1] == "匯出"


def test_no_text_tells_the_user_to_press_a_locked_control(win, monkeypatch):
    locked = [win.findChild(QtWidgets.QWidget, n) for n in app.LOCKED]
    names = [w.text() for w in locked if isinstance(w, QtWidgets.QAbstractButton)] + ["人工替換"]
    monkeypatch.setattr(win, "_part_defects", lambda part: [{"kind": "overfill", "part": part, "px": 3, "bbox": [0, 0, 1, 1]}])
    win.listParts.setCurrentRow(1)
    win._show_part_info()
    texts = _screen_texts(win) + [w.toolTip() for w in win.findChildren(QtWidgets.QWidget) if w not in locked]
    texts += [hint for _, _, hint in service.CHECK_TEXT.values()]
    bad = [t for t in texts for n in names if f"「{n}」" in t]
    assert not bad, bad


def test_mesh_lines_drawn_on_preview(win, views):
    win.btnShowLayers.setChecked(True)
    before = win.preview.pixmap().toImage()
    win.btnMeshToggle.click()
    win.checkMeshLines.click()
    assert win.preview.pixmap().toImage() != before


def test_core_without_mesh_disables_the_section_and_says_why(calls, monkeypatch):
    monkeypatch.setattr(service, "mesh_status", lambda wd: {"status": "unavailable", "message": service.NO_MESH})
    monkeypatch.setattr(service, "get_params", lambda wd: {})
    w = app.MainWindow()
    assert wait(lambda: w.agent_info is not None)
    w.open_project(WD)
    w.btnMeshToggle.click()
    for name in MESH_CONTROLS[1:]:
        assert not w.findChild(QtWidgets.QWidget, name).isEnabled(), name
    assert w.labelMeshNote.isVisibleTo(w) and "網格" in w.labelMeshNote.text()
    w.close()


def test_blocked_part_repair_never_says_updated_when_asking_about_neighbours(win, monkeypatch):
    """獨立審查應修正第 6 項：被擋下且已還原時，問相鄰部件的對話框不能說「已更新」。"""
    monkeypatch.setattr(service, "repair_part", lambda wd, part, **k: {
        "status": "BLOCKED", "message": "沒有套用", "affected": ["hair"],
        "defects": [{"kind": "uncovered", "part": "head", "px": 30, "bbox": [5, 6, 3, 3]}]})
    asked = []
    monkeypatch.setattr(win, "_ask", lambda title, text, yes, no: asked.append(text) or False)
    win.listParts.setCurrentRow(1)
    win.repair_part()
    assert wait(lambda: win.job is None and asked)
    assert "已更新" not in asked[0] and "沒有套用" in asked[0], asked[0]


# ---------- 版面：分隔條 ----------

BLOCKS = ("scrollPreview", "listParts", "scrollRight", "btnGenerate", "scrollResult", "btnLog")  # 各區塊的代表元件
SPLITS = ("splitRoot", "splitMain", "splitLeft")


def _shown(win, size=(1440, 900)):  # 1440×900：一般啟動的預設大小
    win.resize(*size)
    win.show()
    settle()
    return win


def _blocks(win):
    """各區塊在主視窗上的位置與大小。"""
    out = {}
    for name in BLOCKS:
        w = win.findChild(QtWidgets.QWidget, name)
        out[name] = app.QtCore.QRect(w.mapTo(win, app.QtCore.QPoint(0, 0)), w.size())
    return out


def test_many_quality_check_results_scroll_in_place_without_squeezing_other_blocks(win, monkeypatch):
    checks = [{"name": "animations", "status": "FAIL", "detail": f"happy 長度 {i} 秒"} for i in range(40)]
    monkeypatch.setattr(service, "check", lambda wd: {"status": "FAIL", "message": "有未通過的項目", "checks": checks})
    before = _blocks(_shown(win))
    win.btnCheck.click()
    assert wait(lambda: win.job is None)
    settle()
    assert "待優化 40 項" in win.labelError.text() and not win.labelError.visibleRegion().isEmpty()
    assert _blocks(win) == before
    win.btnLog.click()  # 進階紀錄展開：與檢查結果分用同一個區塊，其他區塊不變
    settle()
    after = _blocks(win)
    assert not win.textLog.visibleRegion().isEmpty() and after.pop("scrollResult").height() >= 40
    assert after == {k: v for k, v in before.items() if k != "scrollResult"}


def test_splitter_positions_are_remembered_after_closing(calls, qapp):
    w = _shown(app.MainWindow())
    for name in SPLITS:
        s = w.findChild(QtWidgets.QSplitter, name)
        a, b = s.sizes()
        s.setSizes([a - 60, b + 60])
    moved = {n: w.findChild(QtWidgets.QSplitter, n).sizes() for n in SPLITS}
    w.close()
    w = _shown(app.MainWindow())
    assert {n: w.findChild(QtWidgets.QSplitter, n).sizes() for n in SPLITS} == moved
    w.close()


@pytest.mark.parametrize("layout", ["壞掉", {"version": 99, "splitRoot": [100, 100]},
                                    {"version": 1, "splitRoot": "AAAA/w==", "splitMain": [0, -5], "splitLeft": [1, 2, 3]},
                                    {"version": 1, "splitRoot": [True, 9], "splitMain": [1e9, 3], "splitLeft": None}])
@pytest.mark.parametrize("size", [(1440, 900), (1100, 720)])
def test_broken_saved_layout_opens_with_default_layout_and_every_block_visible(calls, qapp, layout, size):
    w = _shown(app.MainWindow(), size)
    want = _blocks(w)
    w.close()
    cfg = Path(os.environ["C2S_ASSISTANT_CONFIG"])
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(json.dumps({"layout": layout}, ensure_ascii=False), encoding="utf-8")
    w = _shown(app.MainWindow(), size)
    rects = list(_blocks(w).values())
    w.close()
    assert dict(zip(BLOCKS, rects)) == want
    assert all(r.width() >= 15 and r.height() >= 15 for r in rects), rects
    assert not [(a, b) for i, a in enumerate(rects) for b in rects[i + 1:] if a.intersects(b)]
