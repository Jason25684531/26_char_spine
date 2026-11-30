"""Assistant 介面：service／agent 以假物件替換，只驗證 UI 看得到的行為（不跑核心運算）。"""
import os
import threading
import time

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

    def set_param(wd, motion, name, value):
        log["set_param"].append((wd, motion, name, value))
        return {"status": "ok", "message": "ok", "params": {"idle": dict(DEFAULTS), "happy": dict(DEFAULTS)}}

    def apply_params(wd, progress=None, cancelled=None):
        log["apply_params"] += 1
        gate = log.get("apply_gate")
        if gate:
            gate.wait(5)
        return {"status": "ok", "message": "已套用參數"}

    monkeypatch.setattr(service, "set_param", set_param)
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
    assert "4321" in win.labelViewer.text() and "熱更新" in win.labelReload.text()
    assert win.findChild(QtWidgets.QSlider, "sliderEnergy").value() == 100


def test_stage_without_prerequisite_cannot_run(win, calls, monkeypatch):
    monkeypatch.setattr(service, "check", lambda wd: pytest.fail("前置未完成不該執行"))
    btn = win.findChild(QtWidgets.QPushButton, "btnStage_animate")
    assert not btn.isEnabled() and "需要先完成 rig" in btn.toolTip()
    win.run_stage("validate")
    assert win.job is None and calls["apply_params"] == 0
    assert "需要先完成 rig" in win.statusBar().currentMessage()


def test_slider_release_sends_last_value_once(win, calls):
    slider = win.findChild(QtWidgets.QSlider, "sliderEnergy")
    slider.setSliderDown(True)
    slider.setValue(110)
    wait(lambda: False, timeout=0.15)  # 按住超過 debounce：還沒放開就不送
    assert calls["set_param"] == [] and win.job is None
    slider.setValue(130)
    slider.setSliderDown(False)
    drag(slider, 140, 150)  # debounce 內再拖一次：只送最後值
    assert calls["set_param"] == []  # 放開後還在 debounce 中
    assert wait(lambda: calls["apply_params"] == 1 and win.job is None)
    time.sleep(0.1)
    QtWidgets.QApplication.processEvents()
    assert calls["set_param"] == [(WD, "happy", "energy", 1.5)]
    assert calls["apply_params"] == 1


def test_adjust_during_job_keeps_only_last_and_reruns_after(win, calls):
    calls["apply_gate"] = gate = threading.Event()
    slider = win.findChild(QtWidgets.QSlider, "sliderHair")
    drag(slider, 120)
    assert wait(lambda: win.job is not None)
    assert win.btnCancel.isEnabled()
    drag(slider, 160)
    drag(slider, 180)
    QtWidgets.QApplication.processEvents()
    time.sleep(0.1)
    QtWidgets.QApplication.processEvents()
    assert calls["apply_params"] == 1  # 進行中不啟動第二個
    gate.set()
    assert wait(lambda: calls["apply_params"] == 2 and win.job is None)
    assert calls["set_param"] == [(WD, "happy", "hair", 1.2), (WD, "happy", "hair", 1.8)]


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
    assert not win.btnCancel.isEnabled()  # 一鍵生成開始後無法中途取消，按鈕據實停用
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


def test_reset_removes_override(win, calls):
    win.findChild(QtWidgets.QSlider, "sliderSpeed").setValue(150)
    win.findChild(QtWidgets.QPushButton, "btnResetSpeed").click()
    assert wait(lambda: calls["apply_params"] == 1 and win.job is None)
    assert calls["set_param"][-1] == (WD, "happy", "speed", None)
    assert win.findChild(QtWidgets.QSlider, "sliderSpeed").value() == 100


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
