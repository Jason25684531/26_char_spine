import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from character_to_spine import spine_exporter, viewer_bridge as vb

OK = {"java": "C:/java/bin/java.exe", "java_version": "17", "jar": "C:/v/skeletonViewer-3.8.99.jar", "jar_ok": True}


def _skeleton(wd, *a, **k):
    names = sorted(p.stem for p in (wd / "layers").glob("*.png"))
    att = {n: {n: {"width": Image.open(wd / "layers" / f"{n}.png").width,
                   "height": Image.open(wd / "layers" / f"{n}.png").height}} for n in names}
    return {"skeleton": {"spine": "3.8.99"}, "bones": [{"name": "root"}],
            "slots": [{"name": n, "bone": "root", "attachment": n} for n in names],
            "skins": [{"name": "default", "attachments": att}],
            "animations": json.loads((wd / "animations.json").read_text(encoding="utf-8"))}


@pytest.fixture
def wd(tmp_path, monkeypatch):
    w = tmp_path / "人物 拷贝"
    (w / "layers").mkdir(parents=True)
    (w / "spine").mkdir()
    (w / "rig.json").write_text("{}", encoding="utf-8")
    (w / "animations.json").write_text('{"idle": {}}', encoding="utf-8")
    for i, c in enumerate([(255, 0, 0, 255), (0, 255, 0, 128)]):
        Image.new("RGBA", (20 + i, 30), c).save(w / "layers" / f"p{i}.png")
    monkeypatch.setattr(spine_exporter, "build_skeleton", _skeleton)
    monkeypatch.setattr(vb, "sample", lambda path, fps=60, env=None: {"animations": {}})
    monkeypatch.setattr(vb, "detect", lambda: dict(OK))
    monkeypatch.setenv("C2S_RUNTIME", str(tmp_path / "c2s" / "runtime"))
    monkeypatch.delenv("JAVA_TOOL_OPTIONS", raising=False)
    return w


def _digest(spine):
    return {p.relative_to(spine).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(spine.rglob("*")) if p.is_file() and "history" not in p.parts and p.name != "viewer_state.json"}


def test_blocked_without_components(wd, monkeypatch):
    monkeypatch.setattr(vb, "detect", lambda: {"java": None, "java_version": None, "jar": None, "jar_ok": False})
    r = vb.open_viewer(wd)
    assert r["status"] == "BLOCKED" and "install.ps1 -Viewer" in r["detail"]
    monkeypatch.setattr(vb, "detect", lambda: {**OK, "jar_ok": False})
    assert vb.open_viewer(wd)["status"] == "FAIL"


def test_first_sync_then_unchanged(wd):
    r = vb.sync(wd)
    assert r["status"] == "PASS" and r["published"][-1] == "character.json"
    spine = wd / "spine"
    assert {"character.json", "character.atlas", "character.png"} <= {p.name for p in spine.iterdir()}
    before = {p: os.stat(spine / p).st_mtime_ns for p in ("character.json", "character.atlas", "character.png")}
    assert vb.sync(wd)["status"] == "unchanged"
    assert before == {p: os.stat(spine / p).st_mtime_ns for p in before}
    assert vb.validate(wd)["status"] == "PASS"


def test_image_change_republishes_atlas_and_touches_json(wd):
    vb.sync(wd)
    spine = wd / "spine"
    j0 = os.stat(spine / "character.json").st_mtime_ns
    atlas_mtime = os.stat(spine / "character.atlas").st_mtime
    p1 = (spine / "images" / "p1.png").read_bytes()
    Image.new("RGBA", (20, 30), (255, 0, 255, 255)).save(wd / "layers" / "p0.png")
    r = vb.sync(wd)
    assert r["status"] == "PASS" and r["changes"] == ["layers/p0.png"]
    assert "images/p0.png" in r["published"] and "images/p1.png" not in r["published"]
    assert os.stat(spine / "character.json").st_mtime_ns > j0
    assert os.stat(spine / "character.atlas").st_mtime == atlas_mtime  # 只讓 JSON 觸發重新載入
    assert (spine / "images" / "p1.png").read_bytes() == p1
    page = np.asarray(Image.open(spine / "character.png"))
    assert ((page[..., 0] == 255) & (page[..., 1] == 0) & (page[..., 2] == 255)).any()


def test_animation_only_change_publishes_only_json_and_keeps_pages(wd):
    """只改動畫：貼圖頁、Atlas、images 內容相同不重寫（修改時間不變），也不能被當成多出來的舊頁刪掉。"""
    vb.sync(wd)
    spine = wd / "spine"
    keep = {p: os.stat(spine / p).st_mtime_ns for p in ("character.png", "character.atlas", "images/p0.png")}
    (wd / "animations.json").write_text('{"idle": {}, "happy": {}}', encoding="utf-8")
    r = vb.sync(wd)
    assert r["status"] == "PASS" and r["published"] == ["character.json"], r
    assert keep == {p: os.stat(spine / p).st_mtime_ns for p in keep}
    assert vb.validate(wd)["status"] == "PASS"


def test_validation_failure_publishes_nothing(wd, monkeypatch):
    vb.sync(wd)
    before = _digest(wd / "spine")
    (wd / "animations.json").write_text('{"idle": {}, "happy": {}}', encoding="utf-8")
    monkeypatch.setattr(vb, "sample", lambda path, fps=60, env=None: {"status": "FAIL", "detail": "bad"})
    r = vb.sync(wd)
    assert r["status"] == "FAIL" and r["checks"]["runtime_parse"]["status"] == "FAIL"
    assert _digest(wd / "spine") == before


def test_publish_failure_midway_rolls_back(wd, monkeypatch):
    vb.sync(wd)
    before = _digest(wd / "spine")
    Image.new("RGBA", (20, 30), (0, 0, 255, 255)).save(wd / "layers" / "p0.png")
    (wd / "animations.json").write_text('{"idle": {}, "x": {}}', encoding="utf-8")
    real = vb._replace

    def flaky(src, dst, tries=20):
        if dst.name == "character.json" and ".c2s-tmp" not in src.name:
            raise PermissionError("locked")
        real(src, dst, tries)
    monkeypatch.setattr(vb, "_replace", flaky)
    r = vb.sync(wd)
    assert r["status"] == "FAIL"
    assert _digest(wd / "spine") == before


def test_restore_previous_version(wd):
    vb.sync(wd)
    v1 = _digest(wd / "spine")
    (wd / "animations.json").write_text('{"idle": {}, "walk": {}}', encoding="utf-8")
    assert vb.sync(wd)["status"] == "PASS"
    assert _digest(wd / "spine") != v1
    r = vb.sync(wd, restore=True)
    assert r["status"] == "PASS"
    assert _digest(wd / "spine") == v1
    assert (wd / "animations.json").read_text(encoding="utf-8") == '{"idle": {}}'  # 輸入也回到那一版
    assert vb.sync(wd)["status"] == "unchanged"  # 之後的匯出、同步都是還原的那一版


class FakeProc:
    returncode = None

    def __init__(self, pid=4242):
        self.pid = pid

    def poll(self):
        return None


def test_open_reuses_running_viewer(wd, monkeypatch):
    launched = []
    monkeypatch.setattr(vb.subprocess, "Popen", lambda *a, **k: launched.append(a) or FakeProc())
    monkeypatch.setattr(vb.time, "sleep", lambda s: None)
    monkeypatch.setattr(vb, "_alive", lambda pid: pid == 4242)
    monkeypatch.setattr(vb, "_proc_image", lambda pid: ("C:/java/bin/javaw.exe", 123) if pid == 4242 else (None, None))
    monkeypatch.setattr(vb, "_window", lambda pid, desktop=None: 1 if (pid, desktop) == (4242, None) else None)
    r = vb.open_viewer(wd)
    assert r["status"] == "PASS" and r["reused"] is False and len(launched) == 1
    assert launched[0][0][-1] == "character.json"
    r = vb.open_viewer(wd)
    assert r["reused"] is True and r["pid"] == 4242 and r["status"] == "unchanged" and len(launched) == 1
    # PID 被別的程式重用：不視為同一個 Viewer
    monkeypatch.setattr(vb, "_proc_image", lambda pid: ("C:/other.exe", 999))
    killed = []
    monkeypatch.setattr(vb.subprocess, "run", lambda *a, **k: killed.append(a))
    assert vb.close(wd)["closed"] is None and not killed
    assert "pid" not in json.loads((wd / "spine" / "viewer_state.json").read_text(encoding="utf-8"))


def test_open_on_isolated_desktop_records_it_and_close_leaves_it_to_its_job(wd, monkeypatch):
    """隔離桌面的 Viewer 記下所在桌面與 managed；c2s viewer close 只作用於使用者桌面，不結束它（由啟動它的腳本的 Job Object 收）。"""
    jobs = []
    monkeypatch.setattr(vb.subprocess, "Popen", lambda *a, **k: pytest.fail("隔離桌面模式不可用 Popen 開在使用者桌面"))
    monkeypatch.setattr(vb, "_start_on_desktop", lambda cmd, cwd, env, desk, job=None: jobs.append(job) or 4242)
    monkeypatch.setattr(vb, "_window", lambda pid, desktop=None: 1 if desktop == "c2s_test" else None)
    monkeypatch.setattr(vb, "_alive", lambda pid: pid == 4242)
    monkeypatch.setattr(vb, "_proc_image", lambda pid: ("C:/java/bin/javaw.exe", 123))
    assert vb.open_viewer(wd, desktop="c2s_test", job=99)["status"] == "PASS" and jobs == [99]
    state = vb._state(wd)
    assert state["desktop"] == "c2s_test" and state["managed"] is True and state["pid"] == 4242
    killed = []
    monkeypatch.setattr(vb.subprocess, "run", lambda *a, **k: killed.append(a))
    assert vb.close(wd)["closed"] is None and not killed and "desktop" not in vb._state(wd)


def _launch(wd, monkeypatch):
    calls = []
    monkeypatch.setattr(vb.subprocess, "Popen", lambda *a, **k: calls.append(k) or FakeProc())
    monkeypatch.setattr(vb.time, "sleep", lambda s: None)
    monkeypatch.setattr(vb, "_alive", lambda pid: True)
    monkeypatch.setattr(vb, "_window", lambda pid, desktop=None: 1)
    monkeypatch.setattr(vb, "_proc_image", lambda pid: ("C:/java/bin/javaw.exe", 123))
    assert vb.open_viewer(wd)["status"] == "PASS"
    (wd / "spine" / "viewer_state.json").unlink()  # 下一次 open 重新啟動
    return calls[0]


def test_open_autoplays_with_own_prefs(wd, tmp_path, monkeypatch):
    (wd / "animations.json").write_text('{"idle": {}, "happy": {}}', encoding="utf-8")
    home = tmp_path / "c2s" / "viewer_home"
    pref = home / ".prefs" / "spine-skeletonviewer"
    k = _launch(wd, monkeypatch)
    assert k["env"]["JAVA_TOOL_OPTIONS"] == f'"-Duser.home={home}"'
    text = pref.read_text(encoding="utf-8")
    for e in ('"animationName">idle<', '"speed">1.0<', '"debugBones">false<', '"loop">true<'):
        assert e in text
    # 既有偏好檔的動畫是這個角色有的 → 保留；沒有的 → 換成第一段
    pref.write_text(text.replace(">idle<", ">happy<").replace('"speed">1.0<', '"speed">0.3<'), encoding="utf-8")
    _launch(wd, monkeypatch)
    text = pref.read_text(encoding="utf-8")
    assert '"animationName">happy<' in text and '"speed">1.0<' in text
    pref.write_text(text.replace(">happy<", ">walk<"), encoding="utf-8")
    _launch(wd, monkeypatch)
    assert '"animationName">idle<' in pref.read_text(encoding="utf-8")


def test_open_respects_caller_user_home(wd, tmp_path, monkeypatch):
    monkeypatch.setenv("JAVA_TOOL_OPTIONS", f"-Duser.home={tmp_path / 'caller'}")
    k = _launch(wd, monkeypatch)
    assert k["env"] is None  # 繼承呼叫者的環境
    assert not (tmp_path / "c2s" / "viewer_home").exists()


def test_overwritten_published_file_is_republished(wd):
    vb.sync(wd)
    target = wd / "spine" / "character.json"
    good = target.read_bytes()
    target.write_text("{}", encoding="utf-8")  # 別的指令改寫了發佈位置，輸入沒有變
    assert vb.sync(wd)["status"] == "PASS"
    assert target.read_bytes() == good


def test_sync_reports_viewer_and_reload(wd, monkeypatch):
    r = vb.sync(wd)
    assert r["viewer"] == "not_running" and r["reload"] == "none" and "pid" not in r
    (wd / "spine" / "viewer_state.json").write_text(json.dumps({**json.loads(
        (wd / "spine" / "viewer_state.json").read_text(encoding="utf-8")), "pid": 4242, "exe": "j", "created": 1, "managed": True}),
        encoding="utf-8")
    monkeypatch.setattr(vb, "_alive", lambda pid: True)
    monkeypatch.setattr(vb, "_proc_image", lambda pid: ("j", 1))
    monkeypatch.setattr(vb, "_window", lambda pid, desktop=None: 1)
    r = vb.sync(wd)
    assert r["status"] == "unchanged" and r["viewer"] == "running" and r["pid"] == 4242 and r["reload"] == "none"
    (wd / "animations.json").write_text('{"idle": {}, "walk": {}}', encoding="utf-8")
    r = vb.sync(wd)
    assert r["status"] == "PASS" and r["reload"] == "hot" and r["pid"] == 4242


def test_zoom_keeps_tall_character_inside_window():
    z = vb.zoom_for({"x": -250, "y": -10, "width": 500, "height": 720})
    assert 710 * z <= 300 * 0.9 and 250 * z <= 400 * 0.9  # 原點在 800×600 視窗正中央
    assert vb.zoom_for({"x": -50, "y": 0, "width": 100, "height": 120}) == 1.0


def test_restores_walk_back_v3_v2_v1(wd):
    vb.sync(wd)
    target = wd / "spine" / "character.json"
    versions = [target.read_bytes()]
    for extra in ("a", "b", "c"):
        (wd / "animations.json").write_text(json.dumps({"idle": {}, extra: {}}), encoding="utf-8")
        assert vb.sync(wd)["status"] == "PASS"
        versions.append(target.read_bytes())
    assert len(set(versions)) == 4
    for want in (2, 1, 0):  # 不會跳回還原前的那一版
        assert vb.sync(wd, restore=True)["status"] == "PASS"
        assert target.read_bytes() == versions[want]


def _atlas_pages_exist(spine):
    pages = {r["page"] for r in vb.atlas.read(spine / "character.atlas").values()}
    return pages and all((spine / p).is_file() for p in pages)


def test_restore_brings_back_removed_pages(wd, monkeypatch):
    monkeypatch.setattr(vb.atlas, "MAX_PAGE", 40)  # 兩張 20×30 的圖層放不進同一頁
    vb.sync(wd)
    spine = wd / "spine"
    assert (spine / "character2.png").exists()
    v1 = _digest(spine)
    monkeypatch.setattr(vb.atlas, "MAX_PAGE", 2048)
    (wd / "animations.json").write_text('{"idle": {}, "walk": {}}', encoding="utf-8")
    assert vb.sync(wd)["status"] == "PASS"
    assert not (spine / "character2.png").exists() and _atlas_pages_exist(spine)
    assert vb.sync(wd, restore=True)["status"] == "PASS"
    assert _atlas_pages_exist(spine) and _digest(spine) == v1


@pytest.mark.parametrize("killed_at", ["character.png", "character.atlas", "character.json", "drop"])
def test_publish_killed_midway_reopens_as_a_complete_version(wd, monkeypatch, killed_at):
    """兩頁變一頁的發佈寫到一半程式被關掉（BaseException：發佈自己的錯誤處理不會執行）。
    重新開啟（下一次同步）時先回到完整的上一版，再發佈新版；之後還原拿到的也是完整的上一版。"""
    monkeypatch.setattr(vb.atlas, "MAX_PAGE", 40)
    vb.sync(wd)
    spine = wd / "spine"
    v1 = _digest(spine)
    assert (spine / "character2.png").exists()
    monkeypatch.setattr(vb.atlas, "MAX_PAGE", 2048)
    Image.new("RGBA", (20, 30), (0, 0, 255, 255)).save(wd / "layers" / "p0.png")
    real_replace, real_drop = vb._replace, vb._drop_stale_pages

    def kill(src, dst, tries=20):
        if dst.name == killed_at:
            raise SystemExit("程式被關掉")
        real_replace(src, dst, tries)

    def kill_drop(*a):
        raise SystemExit("程式被關掉")
    monkeypatch.setattr(vb, "_replace", kill)
    if killed_at == "drop":
        monkeypatch.setattr(vb, "_drop_stale_pages", kill_drop)
    with pytest.raises(SystemExit):
        vb.sync(wd)
    monkeypatch.setattr(vb, "_replace", real_replace)
    monkeypatch.setattr(vb, "_drop_stale_pages", real_drop)
    assert vb.sync(wd)["status"] == "PASS"  # 重新開啟
    assert _atlas_pages_exist(spine) and not (spine / "character2.png").exists()
    assert vb.validate(wd)["status"] == "PASS"
    assert vb.sync(wd, restore=True)["status"] == "PASS"
    assert _atlas_pages_exist(spine) and _digest(spine) == v1


@pytest.mark.parametrize("killed_at", ["save:character.png", "save:images/p0.png", "replace:images/p0.png",
                                       "replace:character.png", "replace:character.json", "drop"])
def test_killed_publish_recovers_to_exactly_the_old_version(wd, monkeypatch, killed_at):
    """發佈到一半程式被關掉（含正在把舊檔存進 history 的時候）：重新開啟時先做的回復要讓 spine/ 整個是上一版，
    不能留下新舊混合或寫到一半的檔案。"""
    monkeypatch.setattr(vb.atlas, "MAX_PAGE", 40)
    vb.sync(wd)
    spine = wd / "spine"
    v1 = _digest(spine)
    monkeypatch.setattr(vb.atlas, "MAX_PAGE", 2048)
    Image.new("RGBA", (20, 30), (0, 0, 255, 255)).save(wd / "layers" / "p0.png")
    kind, _, rel = killed_at.partition(":")
    real_copy, real_replace = vb.shutil.copy2, vb._replace

    def copy(src, dst, *a, **k):
        dst = os.fspath(dst)
        if kind == "save" and (spine / vb.JOURNAL).exists() and ("/" + rel) in dst.replace("\\", "/") and "history" in dst:
            with open(dst, "wb") as f:  # 寫到一半
                f.write(open(src, "rb").read()[:40])
            raise SystemExit("程式被關掉")
        return real_copy(src, dst, *a, **k)

    def replace(src, dst, tries=20):
        if kind == "replace" and dst == spine / rel:
            raise SystemExit("程式被關掉")
        real_replace(src, dst, tries)

    def drop(*a):
        raise SystemExit("程式被關掉")
    monkeypatch.setattr(vb.shutil, "copy2", copy)
    monkeypatch.setattr(vb, "_replace", replace)
    if kind == "drop":
        monkeypatch.setattr(vb, "_drop_stale_pages", drop)
    with pytest.raises(SystemExit):
        vb.sync(wd)
    monkeypatch.undo()
    vb._recover(spine)  # 重新開啟後的第一次同步先做這一步
    assert _digest(spine) == v1 and not (spine / vb.JOURNAL).exists()


def test_restore_after_cli_publish_returns_the_previous_version(workcopy, monkeypatch, capsys):
    """c2s update 的 export 直接改寫 spine/：之後的同步要把原本發佈的那一版存進 history，c2s viewer sync --restore
    才真的回到上一版（c2s update --viewer 也一樣）。"""
    from character_to_spine import cli, incremental
    wd = workcopy("synth_a")
    monkeypatch.setattr(vb, "sample", lambda path, fps=60, env=None: {"animations": {}})
    monkeypatch.setattr(vb, "detect", lambda: dict(OK))
    out = wd / "spine" / "character.json"

    def c2s(*args):
        rc = cli.main([*args, "-w", str(wd)])
        capsys.readouterr()
        return rc

    def speed(v):
        incremental.write_overrides(wd, {"happy": {"speed": v}})
    assert c2s("viewer", "sync") == 0
    v1 = out.read_bytes()
    shutil.rmtree(wd / "spine" / vb.PUBLISHED)  # 舊版程式發佈的專案：還沒有上一版的副本
    speed(1.5)
    assert c2s("update") == 0 and c2s("viewer", "sync") == 0
    v2 = out.read_bytes()
    assert v2 != v1
    assert c2s("viewer", "sync", "--restore") == 0
    assert out.read_bytes() == v1
    assert c2s("viewer", "sync") == 0 and out.read_bytes() == v2  # 輸入仍是新版：再同步回到 v2
    state = json.loads((wd / "spine" / "viewer_state.json").read_text(encoding="utf-8"))
    (wd / "spine" / "viewer_state.json").write_text(json.dumps({**state, "pid": 4242}), encoding="utf-8")
    monkeypatch.setattr(vb, "_running", lambda s: True)  # Viewer 開著：c2s update --viewer 直接同步
    speed(0.8)
    assert c2s("update", "--viewer") == 0 and out.read_bytes() not in (v1, v2)
    assert c2s("viewer", "sync", "--restore") == 0
    assert out.read_bytes() == v2


def test_restore_after_cli_export_returns_the_previous_version(workcopy, monkeypatch, capsys):
    """審查情境：舊版程式發佈的專案（沒有 .published）改了一個圖層後 c2s export，再同步、--restore 要回到原本那一版。"""
    from character_to_spine import cli
    wd = workcopy("synth_a")
    monkeypatch.setattr(vb, "sample", lambda path, fps=60, env=None: {"animations": {}})
    monkeypatch.setattr(vb, "detect", lambda: dict(OK))
    out = wd / "spine" / "character.png"

    def c2s(*args):
        rc = cli.main([*args, "-w", str(wd)])
        capsys.readouterr()
        return rc
    assert c2s("viewer", "sync") == 0
    v1 = out.read_bytes()
    shutil.rmtree(wd / "spine" / vb.PUBLISHED)
    layer = sorted((wd / "layers").glob("*.png"))[0]
    im = Image.open(layer).convert("RGBA")
    im.paste((255, 0, 255, 255), (0, 0, im.width, im.height), im)
    im.save(layer)
    assert c2s("export") == 0 and c2s("viewer", "sync") == 0
    assert out.read_bytes() != v1
    assert c2s("viewer", "sync", "--restore") == 0
    assert out.read_bytes() == v1


def test_sync_leaves_non_page_png_alone(wd):
    ref = wd / "spine" / "character_ref.png"
    Image.new("RGBA", (5, 5), (1, 2, 3, 255)).save(ref)
    data = ref.read_bytes()
    vb.sync(wd)
    (wd / "animations.json").write_text('{"idle": {}, "walk": {}}', encoding="utf-8")
    vb.sync(wd)
    assert ref.read_bytes() == data
    assert "character_ref.png" not in json.loads((wd / "spine" / "viewer_state.json").read_text(encoding="utf-8"))["published"]["files"]


def test_history_keeps_latest_20(wd):
    target = wd / "spine" / "character.json"
    for i in range(30):
        (wd / "animations.json").write_text(json.dumps({"idle": {}, f"a{i}": {}}), encoding="utf-8")
        assert vb.sync(wd)["status"] == "PASS"
        if i == 28:
            prev = target.read_bytes()
    history = wd / "spine" / "history"
    assert len([d for d in history.iterdir() if d.is_dir()]) <= 20
    assert vb.sync(wd, restore=True)["status"] == "PASS"
    assert target.read_bytes() == prev
    assert len([d for d in history.iterdir() if d.is_dir()]) <= 20


def test_user_home_with_spaces_is_one_value(wd, tmp_path, monkeypatch):
    monkeypatch.setenv("C2S_RUNTIME", str(tmp_path / "John Smith" / "runtime"))
    k = _launch(wd, monkeypatch)
    home = tmp_path / "John Smith" / "viewer_home"
    assert k["env"]["JAVA_TOOL_OPTIONS"] == f'"-Duser.home={home}"'


def test_jvm_reads_quoted_user_home_with_spaces(tmp_path, monkeypatch):
    import subprocess
    from character_to_spine.spine38_runtime import detect
    java = detect().get("java")
    if not java:
        pytest.skip("沒有 Java")
    home = tmp_path / "John Smith" / "viewer_home"
    monkeypatch.setenv("C2S_RUNTIME", str(tmp_path / "John Smith" / "runtime"))
    monkeypatch.delenv("JAVA_TOOL_OPTIONS", raising=False)
    monkeypatch.setattr(vb, "load_json", lambda p: {"animations": {}})
    env = vb._viewer_env(tmp_path)
    out = subprocess.run([java, "-XshowSettings:properties", "-version"], env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert f"user.home = {home}" in [line.strip() for line in out.stderr.splitlines()], out.stderr


# ---------- 前景與工作階段（v1.5.1 Final Consolidation，審查第 2、4 項） ----------

ROOT = Path(__file__).resolve().parents[1]
JAVAW = "C:/java/bin/javaw.exe"


def _record(wd, **session):
    """寫一筆 Viewer 工作階段紀錄（保留已有的發佈紀錄）。"""
    vb.save_json(vb._state_path(wd), {**vb._state(wd), "pid": 4242, "exe": JAVAW, "created": 123, **session})


def test_background_open_runs_on_the_given_isolated_desktop_and_returns_when_the_window_shows(wd, monkeypatch):
    """背景（自動化）開啟：Viewer 只開在呼叫端以參數指定的隔離桌面，不在使用者桌面啟動；視窗一出現就回傳，沒有固定等待。"""
    started, slept = [], []
    monkeypatch.setattr(vb.subprocess, "Popen", lambda *a, **k: pytest.fail("背景模式不可在使用者桌面啟動 Viewer"))
    monkeypatch.setattr(vb, "_start_on_desktop", lambda cmd, cwd, env, desk, job=None: started.append((cmd[-1], cwd, desk)) or 4242)
    monkeypatch.setattr(vb, "_window", lambda pid, desktop=None: 77 if (pid, desktop) == (4242, "c2s_test") else None)
    monkeypatch.setattr(vb.time, "sleep", slept.append)
    monkeypatch.setattr(vb, "_alive", lambda pid: pid == 4242)
    monkeypatch.setattr(vb, "_proc_image", lambda pid: (JAVAW, 123))
    r = vb.open_viewer(wd, desktop="c2s_test")
    assert r["status"] == "PASS" and r["pid"] == 4242 and r["desktop"] == "c2s_test"
    assert started == [("character.json", wd / "spine", "c2s_test")]
    assert not slept


def test_src_never_calls_foreground_switching_apis():
    """使用者明確禁止「前景被搶走再切回去」：src 裡不能有改變前景視窗的系統功能。"""
    src = Path(vb.__file__).resolve().parents[1]
    hits = [f"{p.relative_to(src)}：{name}" for p in sorted(src.rglob("*.py"))
            for name in ("SetForegroundWindow", "AttachThreadInput") if name in p.read_text(encoding="utf-8")]
    assert not hits


def test_isolated_viewer_is_not_reported_open_on_the_user_desktop(wd, monkeypatch):
    """擷取腳本在隔離桌面開著同一專案的 Viewer：使用者按開啟時不回報「已開啟」，而是在使用者桌面開一個看得到的。"""
    vb.sync(wd)
    _record(wd, desktop="c2s_test", managed=True)
    launched = []
    monkeypatch.setattr(vb.subprocess, "Popen", lambda *a, **k: launched.append(a) or FakeProc(5151))
    monkeypatch.setattr(vb.time, "sleep", lambda s: None)
    monkeypatch.setattr(vb, "_alive", lambda pid: pid in (4242, 5151))
    monkeypatch.setattr(vb, "_proc_image", lambda pid: (JAVAW, {4242: 123, 5151: 456}[pid]))
    monkeypatch.setattr(vb, "_window", lambda pid, desktop=None: 1 if (pid, desktop) == (5151, None) else None)
    r = vb.sync(wd)
    assert r["viewer"] != "running" and r.get("desktop") == "c2s_test"
    r = vb.open_viewer(wd)
    assert r["status"] == "PASS" and r["reused"] is False and r["pid"] == 5151 and len(launched) == 1
    assert vb.sync(wd)["viewer"] == "running" and vb._state(wd)["desktop"] is None


def test_reused_pid_reports_not_open_and_clears_the_record_without_touching_the_process(wd, monkeypatch):
    vb.sync(wd)
    _record(wd, desktop=None, managed=True)
    monkeypatch.setattr(vb, "_alive", lambda pid: True)
    monkeypatch.setattr(vb, "_proc_image", lambda pid: ("C:/other.exe", 999))  # 4242 現在是別的程式
    monkeypatch.setattr(vb, "_window", lambda pid, desktop=None: 1)
    touched = []
    monkeypatch.setattr(vb.subprocess, "run", lambda *a, **k: touched.append(a))
    r = vb.sync(wd)
    assert r["viewer"] == "not_running" and "pid" not in r
    state = vb._state(wd)
    assert "pid" not in state and state["published"]["files"]  # 只清工作階段，發佈紀錄留著
    assert vb.close(wd)["closed"] is None and not touched


@pytest.mark.parametrize("alive, why", [(False, "結束"), (True, "視窗")])
def test_open_without_a_window_is_not_a_pass(wd, monkeypatch, alive, why):
    """行程在視窗出現前結束，或等不到視窗：回報非通過與原因，不回報已開啟。"""
    monkeypatch.setattr(vb.subprocess, "Popen", lambda *a, **k: FakeProc())
    monkeypatch.setattr(vb, "_alive", lambda pid: alive)
    monkeypatch.setattr(vb, "_proc_image", lambda pid: (JAVAW, 123) if alive else (None, None))
    monkeypatch.setattr(vb, "_window", lambda pid, desktop=None: None)
    monkeypatch.setattr(vb, "WINDOW_WAIT", 0)
    monkeypatch.setattr(vb.time, "sleep", lambda s: None)
    r = vb.open_viewer(wd)
    assert r["status"] not in ("PASS", "unchanged") and why in r["detail"]
    assert vb.sync(wd)["viewer"] == "not_running"


def test_close_leaves_a_viewer_this_program_did_not_start(wd, monkeypatch):
    """紀錄裡的行程不是本程式啟動的（沒有 managed：舊版紀錄或使用者自己開的）：close 不結束它，open 也不沿用它。"""
    vb.sync(wd)
    _record(wd, desktop=None)
    monkeypatch.setattr(vb, "_alive", lambda pid: True)
    monkeypatch.setattr(vb, "_proc_image", lambda pid: (JAVAW, 123))
    monkeypatch.setattr(vb, "_window", lambda pid, desktop=None: 1)
    killed = []
    monkeypatch.setattr(vb.subprocess, "run", lambda *a, **k: killed.append(a))
    assert vb.close(wd)["closed"] is None and not killed


def _kill_if(pid, ident):
    """只結束身分（執行檔＋建立時間）相符的那一個行程：測試自己開的，不碰別人的。"""
    if pid and ident[0] and vb._proc_image(pid) == ident:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)


def test_killed_capture_takes_its_viewer_down_but_not_the_users(workcopy, tmp_path):
    """真實行程、隔離桌面（不在使用者桌面開任何視窗）：擷取腳本被強制結束時，它開的 Viewer 跟著結束；
    使用者自己開的 Viewer（同一個執行檔、不是擷取腳本啟動的）不受影響；之後查詢狀態為未開啟。"""
    info = vb.detect()
    if not (info.get("java") and info.get("jar_ok")):
        pytest.skip("沒有 Java 或官方 Skeleton Viewer 3.8.99")
    pytest.importorskip("PySide6")  # 隔離桌面用 PySide6 附的 Mesa 軟體 OpenGL
    desk = "c2s_test"
    wd = workcopy("synth_a")
    env = {**os.environ, "JAVA_TOOL_OPTIONS": f'"-Duser.home={tmp_path / "home"}"'}  # 不動使用者的 Viewer 偏好檔
    javaw = str(Path(info["java"]).with_name("javaw.exe"))
    users = vb._start_on_desktop([javaw, "-jar", info["jar"]], tmp_path, env, desk)
    users_id, viewer = vb._proc_image(users), (None, (None, None))
    cap = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "release" / "viewer_evidence.py"), "--chars", str(wd),
                            "--out", str(tmp_path / "ev"), "--desktop", desk], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        end = time.time() + 180
        while time.time() < end and cap.poll() is None and not viewer[0]:
            st = vb._state(wd)
            if st.get("pid") and st.get("desktop") == desk and vb._alive(st["pid"]):
                viewer = (st["pid"], vb._proc_image(st["pid"]))
            time.sleep(0.2)
        assert viewer[0], f"擷取腳本沒有開出 Viewer（exit={cap.poll()}）"
        cap.kill()  # 強制結束：腳本自己的清理程式碼一行都不會執行
        cap.wait()
        end = time.time() + 15
        while time.time() < end and vb._proc_image(viewer[0]) == viewer[1]:
            time.sleep(0.2)
        assert vb._proc_image(viewer[0]) != viewer[1], "擷取腳本被強制結束後，它開的 Viewer 還在"
        assert vb._proc_image(users) == users_id, "使用者自己開的 Viewer 被結束了"
        assert vb.sync(wd)["viewer"] == "not_running" and "pid" not in vb._state(wd)
    finally:
        cap.kill()
        _kill_if(*viewer)
        _kill_if(users, users_id)
