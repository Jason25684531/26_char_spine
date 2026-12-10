"""Character-to-Spine：2D 角色圖片 → 分層 PNG → Spine 骨架與動畫。"""
import ctypes
import io
import json
import os
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

__version__ = "1.5.2.post2"


class C2SError(Exception):
    """流程失敗。"""


class NeedsInput(C2SError):
    """流程需要 Agent 或人工補資料後才能接續（不是程式錯誤）。"""


class BadJSON(C2SError, ValueError):
    """專案 JSON 格式異常：是 ValueError，既有呼叫端照「不是合法的 JSON」處理。"""


def load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except RecursionError:  # 惡意或損毀的超深巢狀：不讓它變成未預期的錯誤
        raise BadJSON(f"{path} 的巢狀層數過深，不是正常的專案檔") from None


def inside(root, path):
    """把 root 底下的相對路徑（或絕對路徑）解析成實際位置，連結與 Windows 重新解析點都先解析；落在 root 之外就拒絕。
    專案資料（JSON、Atlas、資料夾連結）帶來、會被讀寫的路徑都經過這裡。使用者自己選的圖片、匯出位置與安裝目錄不經過這裡。"""
    base = Path(root).resolve()
    real = (base / path).resolve()
    if not real.is_relative_to(base):
        raise C2SError(f"{path} 指向專案資料夾之外（{real}），拒絕讀寫：專案資料可能被改過或資料夾是連到外部的連結")
    return real


def check_project(workdir):
    """開始寫入前檢查專案資料夾：任何資料夾或檔案連結到專案外、metadata.json 的圖層路徑指到專案外，都拒絕。"""
    wd = Path(workdir)
    stack = [wd] if wd.is_dir() else []
    while stack:
        with os.scandir(stack.pop()) as entries:
            for e in entries:
                if e.is_symlink() or e.is_dir():  # junction 在 3.11 不算 symlink，但 resolve 會解析它
                    rel = Path(e.path).relative_to(wd)
                    if inside(wd, rel) == wd.resolve() / rel and not e.is_symlink():
                        stack.append(Path(e.path))  # 不是連結的一般資料夾才往下找
    meta = wd / "metadata.json"
    if meta.is_file():
        doc = load_json(meta)
        for e in doc.get("parts", []) if isinstance(doc, dict) else []:
            if isinstance(e, dict) and isinstance(e.get("file"), str):
                inside(wd, e["file"])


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


LOCK = ".c2s.lock"  # 專案鎖：<workdir>/.c2s.lock
_held = {}  # 本行程持有的鎖：{鎖檔: 執行緒}


class ProjectBusy(C2SError):
    """鎖正被另一個程序（或本行程的另一個執行緒）持有。"""


def _os_lock(fd, unlock=False):
    if sys.platform == "win32":
        import msvcrt
        os.lseek(fd, 1 << 20, 0)  # 鎖內容以外的位元組：取不到鎖的一方仍讀得到持有者寫的 PID 與操作
        msvcrt.locking(fd, msvcrt.LK_UNLCK if unlock else msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_UN if unlock else fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def exclusive(path, what, op=""):
    """跨行程獨占鎖（作業系統層級：Windows msvcrt.locking，其他平台 fcntl.flock）。持有的行程結束（含被強制結束）時
    作業系統自動放鎖，不會殘留，也沒有「讀 PID、判斷存活、刪檔接手」的競態。鎖檔內容只是持有者的 PID 與操作，供訊息使用。
    同一執行緒重入直接通過；取不到時丟 ProjectBusy，不等待。"""
    path = Path(path).resolve()
    if _held.get(path) == threading.get_ident():
        yield
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT)
    try:
        _os_lock(fd)
    except OSError:
        os.close(fd)
        try:
            who = path.read_text(encoding="utf-8").strip()
        except OSError:
            who = ""
        raise ProjectBusy(f"{what}正被另一個程序使用（{who or '持有者不明'}），請等它結束後再試（鎖：{path}）") from None
    try:
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, 0)
        os.write(fd, f"PID {os.getpid()}{'：' + op if op else ''}".encode("utf-8"))
        _held[path] = threading.get_ident()
        yield
    finally:
        _held.pop(path, None)
        os.ftruncate(fd, 0)
        _os_lock(fd, unlock=True)
        os.close(fd)
        if sys.platform == "win32":  # 別的程序還開著它時 Windows 拒絕刪除，所以刪得掉就代表沒人在等；其他平台刪了會有競態，留著
            try:
                path.unlink()
            except OSError:
                pass


@contextmanager
def project_lock(workdir, op):
    """同一專案同時只有一個寫入者：CLI 的寫入指令、Assistant 與經由 CLI 操作的 Agent 共用 <workdir>/.c2s.lock，不同專案互不影響。
    取得鎖後先做 check_project：所有寫入指令都經過這裡，越界的專案在寫任何檔案前就被拒絕。"""
    with exclusive(Path(workdir) / LOCK, "這個專案", op):
        check_project(workdir)
        yield


def _same_bytes(path, data):
    try:
        return path.is_file() and path.stat().st_size == len(data) and path.read_bytes() == data
    except OSError:
        return False


def write_if_changed(path, data):
    """寫入 bytes（或 str，UTF-8）；檔案已是同樣內容就不動。回傳 True＝真的寫了。"""
    path = Path(path)
    data = data.encode("utf-8") if isinstance(data, str) else data
    if _same_bytes(path, data):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return True


def save_image(img, path):
    """PIL 影像存成 PNG；編碼結果與現有檔案相同就不寫（重算出同樣像素時不重寫圖層、遮罩與素材包）。"""
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return write_if_changed(path, buf.getvalue())


def save_json(path, data, force=False):
    """force：內容相同也重寫（Viewer 只看修改時間，貼圖變了要靠重寫 JSON 通知它）。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    try:
        if not force and path.is_file() and path.read_text(encoding="utf-8") == text:  # 內容沒變就不寫：不換 mtime、不增加寫入量（讀取已統一換行）
            return path
    except (OSError, ValueError):
        pass
    # 先寫暫存檔再換上去：中途被中斷時原檔仍完整。唯一檔名：兩個程序同時寫同一檔不會寫進同一個暫存檔
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".c2s-tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        for i in range(20):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:  # 目標被防毒、索引或 Viewer 開著時 Windows 會短暫拒絕替換
                if i == 19:
                    raise
                time.sleep(0.05)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return path
