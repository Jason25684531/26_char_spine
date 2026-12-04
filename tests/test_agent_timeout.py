"""AI 呼叫的等待上限與暫存路徑檢查（審查第二輪 S1、S7）。"""
import subprocess
import sys
import tempfile
import time

import pytest
from PIL import Image

from character_to_spine_assistant import agent, service


@pytest.mark.skipif(sys.platform != "win32", reason=".cmd 只在 Windows")
def test_timeout_stops_a_cmd_installed_cli_within_the_limit(tmp_path):
    """.cmd 再啟動的子行程握著輸出管線：只結束 cmd.exe 的話要等它自己跑完（12 秒）才回來。"""
    shim = tmp_path / "claude.cmd"
    shim.write_text('@echo off\r\n"%s" -c "import time; time.sleep(12)"\r\n' % sys.executable)
    t = time.time()
    with pytest.raises(agent._Timeout):
        agent._call("claude", str(shim), "x", 2, subprocess.run)
    assert time.time() - t < 7


def test_temp_copy_path_with_shell_characters_is_refused_before_calling_codex(tmp_path, monkeypatch):
    """帳號名稱含 &：TEMP 裡的複本路徑會被 cmd.exe 當成另一個指令，不能交給 codex.cmd。"""
    monkeypatch.setattr(service, "consented", lambda names: True)
    image = tmp_path / "hero.png"
    Image.new("RGBA", (4, 4)).save(image)
    temp = tmp_path / "R&D"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    out, problem, _ = agent._call("codex", "codex.cmd", "x", 5, lambda *a, **k: pytest.fail("不該呼叫"), image=image)
    assert out == "" and "暫存資料夾" in problem
