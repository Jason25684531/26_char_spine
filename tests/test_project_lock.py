"""spec: project-lock。持鎖的一方一律是另一個真的行程（subprocess）。"""
import hashlib
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

import character_to_spine
from character_to_spine import C2SError, cli, project_lock
from character_to_spine_assistant import service

SRC = str(Path(character_to_spine.__file__).parents[1])


def _tree(wd):
    return {p.relative_to(wd).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in sorted(Path(wd).rglob("*")) if p.is_file()}


def _holder(code, wd):
    """在另一個行程持鎖；印出 locked 後一直睡到被結束。"""
    env = {**os.environ, "PYTHONPATH": SRC + os.pathsep + os.environ.get("PYTHONPATH", "")}
    p = subprocess.Popen([sys.executable, "-c", code, str(wd)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, encoding="utf-8", env=env)
    line = p.stdout.readline()
    if "locked" not in line:
        p.kill()
        pytest.fail(f"持鎖行程沒有啟動：{line} {p.stderr.read()}")
    p.holder = int(line.split()[1])  # venv 的 python.exe 是轉發器：真正持鎖的是它的子行程
    return p


ASSISTANT = ("import os, sys, time\nfrom character_to_spine_assistant import service\n"
             "with service._lock(sys.argv[1]):\n    print('locked', os.getpid(), flush=True)\n    time.sleep(300)\n")
CLI_EXPOSE = ("import os, sys, time\nfrom character_to_spine import cli\n"
              "cli.expose = lambda wd, **k: (print('locked', os.getpid(), flush=True), time.sleep(300))\n"
              "sys.exit(cli.main(['expose', '-w', sys.argv[1]]))\n")
CORE = ("import os, sys, time\nfrom character_to_spine import project_lock\n"
        "with project_lock(sys.argv[1], 'test'):\n    print('locked', os.getpid(), flush=True)\n    time.sleep(300)\n")


def _stop(p):
    """強制結束真正持鎖的行程（Windows 上 os.kill＝TerminateProcess，不給它任何清理的機會）。"""
    import signal
    try:
        os.kill(p.holder, signal.SIGTERM)
    except OSError:
        pass
    p.kill()
    p.wait(30)
    if sys.platform == "win32":  # 等持鎖行程真的結束：系統在那之後才放鎖，負載高時不是立刻
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x00100000, False, p.holder)  # SYNCHRONIZE
        if h:
            ctypes.windll.kernel32.WaitForSingleObject(h, 30000)
            ctypes.windll.kernel32.CloseHandle(h)


def test_assistant_holds_cli_write_is_blocked_and_writes_nothing(workcopy, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    wd = workcopy("synth_a")
    p = _holder(ASSISTANT, wd)
    try:
        before = _tree(wd)
        capsys.readouterr()
        assert cli.main(["expose", "-w", str(wd)]) != 0
        out = json.loads(capsys.readouterr().out)
        assert out["status"] == "BLOCKED" and f"PID {p.holder}" in out["message"] and "Assistant" in out["message"], out
        assert _tree(wd) == before
    finally:
        _stop(p)


def test_cli_holds_assistant_is_blocked_then_killed_holder_frees_the_lock(workcopy, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    wd = workcopy("synth_a")
    p = _holder(CLI_EXPOSE, wd)
    try:
        before = _tree(wd)
        r = service.set_param(wd, "happy", "energy", 1.5)
        assert r["status"] == "BLOCKED" and f"PID {p.holder}" in r["message"] and "c2s expose" in r["message"], r
        r = service.apply_params(wd)
        assert r["status"] == "BLOCKED", r
        assert _tree(wd) == before
    finally:
        _stop(p)
    # 持鎖行程被強制結束：不需要刪任何檔案，下一個操作立即取得鎖
    assert service.set_param(wd, "happy", "energy", 1.5)["status"] == "ok"


def test_export_while_another_process_writes_is_blocked_and_writes_nothing(workcopy, tmp_path, monkeypatch):
    """c2s 正在改寫 spine/ 時按匯出：交付可能拿到新 JSON 配舊 Atlas。匯出要取專案鎖，被擋下時不產生交付資料夾。"""
    monkeypatch.chdir(tmp_path)
    wd = workcopy("synth_a")
    p = _holder(CORE, wd)
    try:
        r = service.export_assets(wd, tmp_path / "out")
        assert r["status"] == "BLOCKED", r
        assert not (tmp_path / "out").exists()
    finally:
        _stop(p)


def test_different_projects_do_not_block_each_other(workcopy, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    a, b = workcopy("synth_a"), tmp_path / "other"
    import shutil
    shutil.copytree(a, b)
    p = _holder(CORE, a)
    try:
        assert cli.main(["rig", "-w", str(b)]) == 0
    finally:
        _stop(p)


def test_read_only_commands_run_while_locked(workcopy, tmp_path, monkeypatch, capsys):
    """c2s check 唯讀，不需要鎖。c2s validate 會寫 validation_report.json、刪 c2s_error.log，所以要取鎖
    （以前列在唯讀指令裡，會在別人寫入時改檔案）：被擋下時一個檔案都不動。"""
    monkeypatch.chdir(tmp_path)
    wd = workcopy("synth_a")
    p = _holder(CORE, wd)
    try:
        capsys.readouterr()
        assert cli.main(["check", "-w", str(wd), "--part", "arm_l"]) in (0, 1)
        assert "正被另一個程序使用" not in capsys.readouterr().out
        assert "正被另一個程序使用" not in service.check(wd)["message"]
        before = _tree(wd)
        assert cli.main(["validate", "-w", str(wd)]) == 4
        # repair-log 的 list／allowed 只讀：Agent 的自行修正迴圈在 Assistant 忙碌時不會被擋；add 會寫紀錄，要取鎖
        attempt = ["-w", str(wd), "--key", "seams", "--strategy", "s", "--input", "h"]
        assert cli.main(["repair-log", "list", "-w", str(wd)]) == 0
        assert cli.main(["repair-log", "allowed", *attempt]) == 0
        assert cli.main(["repair-log", "add", *attempt, "--before", "1", "--after", "0.5", "--seconds", "3"]) == 4
        assert _tree(wd) == before
    finally:
        _stop(p)


def test_same_thread_reenters_other_thread_is_blocked(tmp_path):
    seen = []
    with project_lock(tmp_path, "外層"):
        with project_lock(tmp_path, "內層"):  # 服務層持鎖時在同一行程呼叫核心：不能自己擋自己
            seen.append("inner")

        def other():
            try:
                with project_lock(tmp_path, "另一個執行緒"):
                    seen.append("other-got-it")
            except C2SError as e:
                seen.append(str(e))
        t = threading.Thread(target=other)
        t.start()
        t.join()
    assert seen[0] == "inner" and "外層" in seen[1], seen
    with project_lock(tmp_path, "之後"):  # 外層結束後真的放掉了
        pass


EMPTY = ("import os, sys, time\nfrom character_to_spine import exclusive\n"
         "with exclusive(sys.argv[1], 'x'):\n    open(sys.argv[1], 'w').close()\n"
         "    print('locked', os.getpid(), flush=True)\n    time.sleep(300)\n")


def test_exclusive_held_by_another_process_with_empty_lock_file_still_blocks(tmp_path):
    """舊版把「還沒寫入 PID」的空鎖檔當成廢棄鎖接手，兩個程序同時持有（v1.5.1 稽核 #3）。"""
    from character_to_spine import exclusive
    lock = tmp_path / "x.lock"
    p = _holder(EMPTY, lock)
    try:
        with pytest.raises(C2SError, match="另一個程序"):
            with exclusive(lock, "Viewer 同步"):
                pass
    finally:
        _stop(p)
    with exclusive(lock, "Viewer 同步"):
        pass


def test_imagegen_prepare_and_apply_are_blocked(workcopy, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("C2S_IMAGEGEN_HOME", str(tmp_path / "iso_root"))
    wd = workcopy("synth_b")
    from character_to_spine import gen_repair
    gen_repair.grant_consent(wd)
    p = _holder(ASSISTANT, wd)
    try:
        before = _tree(wd)
        capsys.readouterr()
        assert cli.main(["imagegen", "prepare", str(wd), "--part", "hair_back"]) == 4
        assert json.loads(capsys.readouterr().out)["status"] == "BLOCKED"
        assert cli.main(["imagegen", "apply", str(wd), "--part", "hair_back", "--image", str(wd / "source_rgba.png")]) == 4
        assert _tree(wd) == before and not (tmp_path / "iso_root").exists()
    finally:
        _stop(p)


def test_agent_provenance_commands_are_blocked_too(workcopy, tmp_path, monkeypatch, capsys):
    """consent／review／prepare --begin 等只改補圖紀錄的指令也是寫入（v1.5.1 稽核 #2）。"""
    monkeypatch.chdir(tmp_path)
    wd = workcopy("synth_a")
    p = _holder(ASSISTANT, wd)
    try:
        before = _tree(wd)
        assert cli.main(["consent", "-w", str(wd)]) == 4
        assert cli.main(["prepare", "-w", str(wd), "--unavailable", "arm_l", "--reason", "x"]) == 4
        assert _tree(wd) == before
    finally:
        _stop(p)
