"""Character-to-Spine：2D 角色圖片 → 分層 PNG → Spine 骨架與動畫。"""
import ctypes
import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path

__version__ = "1.5.1"


class C2SError(Exception):
    """流程失敗。"""


class NeedsInput(C2SError):
    """流程需要 Agent 或人工補資料後才能接續（不是程式錯誤）。"""


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _alive(pid):
    if pid <= 0:
        return False
    if sys.platform == "win32":  # os.kill 在 Windows 會直接結束程序，不能拿來探測
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


@contextmanager
def exclusive(path, what):
    """同一份共享狀態（分解快取、overrides 與 provenance.json）同時只讓一個程序寫。持有者已結束的舊鎖直接接手。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                pid = int(path.read_text(encoding="utf-8").strip() or 0)
            except (OSError, ValueError):
                pid = 0
            if _alive(pid):
                raise C2SError(f"{what}正在被另一個程序（PID {pid}）使用，請等它結束後再執行（鎖：{path}）")
            path.unlink(missing_ok=True)
    else:
        raise C2SError(f"無法取得 {what} 的鎖：{path}")
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.c2s-tmp")  # 先寫暫存檔再換上去：中途被中斷時原檔仍完整
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    os.replace(tmp, path)
    return path
