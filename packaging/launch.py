import subprocess
import sys

if sys.platform == "win32":
    # 視窗程式（console=False）啟動 claude／codex、java、git、nvidia-smi、taskkill 時，Windows 會替每個子程式開一個看得見的
    # 命令列視窗，關掉它就中斷工作（稽核 #4）。這裡讓所有子程式都不開視窗；GUI 子程式（javaw 的 Viewer）照常顯示。
    # 不用 AllocConsole＋隱藏：預設終端機是 Windows Terminal 時，那個視窗藏不起來。
    _popen_init = subprocess.Popen.__init__

    def _no_console_window(self, *args, creationflags=0, **kwargs):
        _popen_init(self, *args, creationflags=creationflags | subprocess.CREATE_NO_WINDOW, **kwargs)

    subprocess.Popen.__init__ = _no_console_window

from character_to_spine_assistant.app import main  # noqa: E402

raise SystemExit(main())
