"""官方 Skeleton Viewer 3.8.99 橋接：開啟、同步（staging → 驗證 → 保存 → 發佈 → 回復）、驗證、關閉。

Viewer 每 0.25 秒檢查 JSON 與 Atlas 的修改時間，任一改變就重新載入 JSON、Atlas 與全部貼圖頁並保留目前的動畫名稱；
只改貼圖頁不會觸發（docs/DECISIONS.md v1.5.0 原型）。所以發佈順序是圖片 → 貼圖頁 → Atlas → JSON，
Atlas 沿用舊的修改時間，只讓最後寫入的 JSON 觸發一次重新載入，Viewer 不會讀到新 Atlas 配舊 JSON。
"""
import ctypes
import hashlib
import html
import os
import re
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

from PIL import Image

from . import _alive, exclusive, load_json, save_json
from . import atlas
from .spine38_runtime import detect, sample

INSTALL_HINT = ("缺少{what}。執行 install.ps1 -Viewer 安裝 Java 與 Skeleton Viewer 3.8.99"
                "（或設定環境變數 C2S_JAVA、C2S_SKELETON_VIEWER 指向既有的檔案）")
HISTORY_KEEP = 20  # spine/history/ 只留最近的份數（含 .restored、.before-restore）
# Viewer 的偏好檔（libgdx Preferences，位置跟著 user.home）：載入後依 animationName 自動播放
PREFS = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE properties SYSTEM "http://java.sun.com/dtd/properties.dtd">
<properties>
<entry key="premultiplied">true</entry>
<entry key="debugBones">false</entry><entry key="debugPoints">false</entry><entry key="debugPaths">false</entry>
<entry key="debugClipping">false</entry><entry key="debugRegions">false</entry>
<entry key="speed">1.0</entry><entry key="loop">true</entry><entry key="scale">1.0</entry>
<entry key="zoom">{zoom}</entry><entry key="animationName">{anim}</entry>
</properties>
"""


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _inputs(wd):
    files = [wd / "rig.json", wd / "animations.json", *sorted((wd / "layers").glob("*.png"))]
    return {f.relative_to(wd).as_posix(): _sha(f) for f in files if f.is_file()}


def _state_path(wd):
    return Path(wd) / "spine" / "viewer_state.json"


def _state(wd):
    p = _state_path(wd)
    return load_json(p) if p.exists() else {}


def _proc_image(pid):
    """回傳 (執行檔路徑, 建立時間)；行程不存在回 (None, None)。用來確認 PID 沒有被別的程式重用。"""
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, pid)
    if not h:
        return None, None
    try:
        buf, n = ctypes.create_unicode_buffer(1024), ctypes.c_ulong(1024)
        k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))
        t = [ctypes.c_ulonglong() for _ in range(4)]
        k32.GetProcessTimes(h, *(ctypes.byref(x) for x in t))
        return buf.value, t[0].value
    finally:
        k32.CloseHandle(h)


SESSION = ("pid", "exe", "created", "started", "java", "jar", "file", "desktop", "managed")  # 工作階段欄位；其餘是發佈紀錄


def _ours(state):
    """紀錄的行程還在，而且就是本程式啟動的那一個（執行檔與建立時間相符：PID 沒有被別的程式重用）。"""
    pid = state.get("pid")
    if not (state.get("managed") and pid and _alive(pid)):
        return False
    return list(_proc_image(pid)) == [state.get("exe"), state.get("created")]


def _running(state):
    """本程式啟動、在使用者桌面、看得到視窗。沿用、狀態與 close 只認這一種：隔離桌面上的 Viewer 使用者看不到，不算開著。"""
    return _ours(state) and not state.get("desktop") and bool(_window(state["pid"]))


def _forget(wd, state):
    """清除工作階段紀錄（發佈紀錄留著），不碰紀錄裡的行程。"""
    for k in SESSION:
        state.pop(k, None)
    if _state_path(wd).exists():
        save_json(_state_path(wd), state)


def _components():
    """回傳 (detect 結果, 問題 dict 或 None)。"""
    info = detect()
    missing = [w for w, k in (("Java", "java"), ("Skeleton Viewer 3.8.99 jar", "jar")) if not info.get(k)]
    if missing:
        return info, {"status": "BLOCKED", "detail": INSTALL_HINT.format(what="、".join(missing))}
    if not info.get("jar_ok"):
        return info, {"status": "FAIL", "detail": f"{info['jar']} 的 SHA-256 不是官方 Skeleton Viewer 3.8.99，請重新執行 install.ps1 -Viewer"}
    return info, None


def _check(spine_dir):
    """逐項檢查一組 JSON＋Atlas＋貼圖頁：{項目: {"status", "detail"}}。"""
    spine_dir = Path(spine_dir)
    items = {}
    j = spine_dir / "character.json"
    try:
        data = load_json(j)
        ver = str(data.get("skeleton", {}).get("spine", ""))
        items["json_3_8"] = {"status": "PASS" if ver.startswith("3.8") else "FAIL", "detail": f"spine 版本 {ver or '（無）'}"}
    except (OSError, ValueError) as e:
        return {"json_3_8": {"status": "FAIL", "detail": f"{j.name} 無法讀取：{e}"}}
    r = sample(j, fps=10)
    st = r.get("status", "PASS") if isinstance(r, dict) else "PASS"
    items["runtime_parse"] = {"status": st, "detail": r.get("detail", "官方 3.8 runtime 解析成功") if isinstance(r, dict) else ""}
    want = {n: (a.get("width"), a.get("height")) for skin in data.get("skins", []) for slot in skin.get("attachments", {}).values()
            for n, a in slot.items()}
    try:
        regions = atlas.read(spine_dir / "character.atlas")
    except OSError as e:
        regions, items["atlas"] = {}, {"status": "FAIL", "detail": f"Atlas 無法讀取：{e}"}
    if "atlas" not in items:
        bad = [f"缺 {n}" for n in want if n not in regions] + [f"多出 {n}" for n in regions if n not in want]
        bad += [f"{n} 尺寸 {regions[n].get('size')} ≠ 附件 {want[n]}" for n in want if n in regions and regions[n].get("size") != want[n]]
        items["atlas"] = {"status": "FAIL" if bad else "PASS", "detail": "；".join(bad) or f"{len(want)} 個附件都有同尺寸的 region"}
    bad = []
    for page in sorted({r["page"] for r in regions.values()}):
        try:
            with Image.open(spine_dir / page) as im:
                im.load()
        except Exception as e:  # 解碼失敗的種類很多（截斷、不是 PNG、不存在），全部視為壞頁
            bad.append(f"{page}：{e}")
    items["pages"] = {"status": "FAIL" if bad or not regions else "PASS", "detail": "；".join(bad) or "貼圖頁可解碼"}
    return items


def _overall(items):
    sts = [v["status"] for v in items.values()]
    return "FAIL" if "FAIL" in sts else "BLOCKED" if "BLOCKED" in sts else "PASS"


def _replace(src, dst, tries=20):
    for i in range(tries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:  # Viewer 正在讀檔時 Windows 會短暫拒絕替換
            if i == tries - 1:
                raise
            time.sleep(0.05)


def _save_old(src, dst):
    """把現行檔存進 keep：先寫暫存檔再改名。存到一半被關掉時 keep 裡沒有這個檔，_recover 不會拿半個檔蓋掉還完整的現行檔。"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".c2s-tmp")
    shutil.copy2(src, tmp)
    os.replace(tmp, dst)


def _publish(spine, staged, keep):
    """staged：[(暫存檔, 發佈相對路徑)] 依序發佈；先把現行檔存到 keep。失敗時還原已替換的檔案後重新拋出。"""
    done = []
    try:
        for src, rel in staged:
            dst = spine / rel
            if dst.exists():
                _save_old(dst, keep / rel)
            dst.parent.mkdir(parents=True, exist_ok=True)
            _replace(src, dst)
            done.append(rel)
    except Exception:
        for rel in reversed(done):
            if (keep / rel).exists():
                tmp = spine / f".{Path(rel).name}.c2s-tmp"
                shutil.copy2(keep / rel, tmp)
                _replace(tmp, spine / rel)
            else:
                (spine / rel).unlink(missing_ok=True)
        raise


def _pages(spine_dir):
    """貼圖頁只有 character.png、character2.png…；character_ref.png 之類的使用者檔案不算。"""
    return sorted((p.name for p in Path(spine_dir).glob("character*.png") if re.fullmatch(r"character\d*\.png", p.name)),
                  key=lambda n: (len(n), n))


def _order(spine_dir, names):
    """發佈順序：images 中有變的 PNG → 貼圖頁 → Atlas → JSON。"""
    return [f"images/{n}.png" for n in names] + _pages(spine_dir) + ["character.atlas", "character.json"]


def _drop_stale_pages(spine, rels, keep):
    """頁數變少時移除多出來的舊頁，先存進 keep，還原那一版時才有完整的貼圖頁。"""
    for stale in set(_pages(spine)) - set(rels):
        _save_old(spine / stale, keep / stale)
        (spine / stale).unlink()


JOURNAL = ".publishing.json"  # 發佈進行中的紀錄：程式在發佈中途被關掉時，下一次同步先依它放回完整的上一版


def _commit(spine, staged, keep, rels):
    """發佈 staged 並移除新版不再用到的貼圖頁。先記下要動的檔案與哪些原本就存在；中途被終止（關掉程式、強制結束）時
    _recover 依紀錄回到上一版，Viewer 不會看到新舊混合的 JSON、Atlas 與貼圖頁。"""
    files = [r for _, r in staged] + sorted(set(_pages(spine)) - set(rels))
    save_json(spine / JOURNAL, {"keep": keep.name, "files": files, "existed": [r for r in files if (spine / r).exists()]})
    try:
        _publish(spine, staged, keep)
        _drop_stale_pages(spine, rels, keep)
    except Exception:
        _recover(spine)
        raise
    (spine / JOURNAL).unlink()


def _recover(spine):
    j = spine / JOURNAL
    if not j.exists():
        return
    doc = load_json(j)
    keep = spine / "history" / doc["keep"]
    for rel in sorted(doc["files"], key=lambda r: r == "character.json"):  # JSON 最後：只觸發一次重新載入
        if rel not in doc["existed"]:
            (spine / rel).unlink(missing_ok=True)
        elif (keep / rel).exists():  # 已被替換或刪除（替換前一定先存進 keep）；沒有存的表示還沒輪到它
            tmp = spine / f".{Path(rel).name}.c2s-tmp"
            shutil.copy2(keep / rel, tmp)
            _replace(tmp, spine / rel)
    j.unlink()


PUBLISHED = ".published"  # Viewer 目前顯示那一版的副本：c2s export 直接改寫 spine/ 後，下一次同步仍拿得到真正的上一版


def _matches(folder, files):
    return bool(files) and all((folder / r).is_file() and _sha(folder / r) == h for r, h in files.items())


def _save_published(spine, rels):
    pub = spine / PUBLISHED
    shutil.rmtree(pub, ignore_errors=True)
    for r in rels:
        (pub / r).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(spine / r, pub / r)


INPUTS = "inputs"  # 這一版的輸入（rig.json、animations.json、layers/）：還原時一起放回，之後 c2s export 才匯出還原的那一版


def _copy_inputs(src, dst, rels):
    for r in rels:
        (dst / r).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / r, dst / r)


_DESKTOPS = {}  # 桌面名稱 → handle；不關閉：Viewer 還沒連上桌面前 handle 關掉，桌面就會被系統回收
WINDOW_WAIT = 30  # 秒：等 Viewer 視窗出現的上限（JVM 冷啟動、隔離桌面的軟體 OpenGL）；視窗一出現就回傳


def _desktop(name):
    """隔離桌面 WinSta0\\<name> 的 handle（沒有就建立）。它不是使用者的輸入桌面；從不呼叫 SwitchDesktop。"""
    if name not in _DESKTOPS:
        import ctypes.wintypes as wt
        u = ctypes.windll.user32
        u.CreateDesktopW.restype = wt.HANDLE
        h = u.CreateDesktopW(name, None, None, 0, 0x10000000, None)  # GENERIC_ALL；已存在時開啟既有的
        if not h:
            raise ctypes.WinError()
        _DESKTOPS[name] = h
    return _DESKTOPS[name]


def _window(pid, desktop=None):
    """pid 在 desktop（None：呼叫者所在的桌面，也就是使用者桌面）上第一個看得到的頂層視窗；沒有回 None。"""
    import ctypes.wintypes as wt
    u, found = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def each(h, _):
        owner = wt.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(owner))
        if owner.value == pid and u.IsWindowVisible(h):
            found.append(h)
        return not found
    u.EnumDesktopWindows(wt.HANDLE(_desktop(desktop)) if desktop else None, each, 0)
    return found[0] if found else None


def _wait_window(pid, desktop):
    """等到視窗出現（True），或行程結束、逾時（False）。輪詢的是視窗本身，沒有固定等待。"""
    end = time.monotonic() + WINDOW_WAIT
    while _alive(pid):
        if _window(pid, desktop):
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(0.05)
    return False


def _start_on_desktop(cmd, cwd, env, desktop, job=None):
    """在隔離桌面 WinSta0\\<desktop> 啟動 cmd，回傳 pid。Viewer 的視窗不會成為使用者的前景視窗。
    subprocess 不能指定 lpDesktop，所以用 CreateProcessW。job：Windows Job Object handle；行程以暫停狀態建立、
    放進 job 後才開始執行，所以它之後建立的子行程也都在 job 裡。"""
    import ctypes.wintypes as wt
    k = ctypes.windll.kernel32
    _desktop(desktop)

    class STARTUPINFOW(ctypes.Structure):
        _fields_ = [("cb", wt.DWORD), ("lpReserved", wt.LPWSTR), ("lpDesktop", wt.LPWSTR), ("lpTitle", wt.LPWSTR)] + [
            (n, wt.DWORD) for n in ("dwX", "dwY", "dwXSize", "dwYSize", "dwXCountChars", "dwYCountChars", "dwFillAttribute", "dwFlags")] + [
            ("wShowWindow", wt.WORD), ("cbReserved2", wt.WORD), ("lpReserved2", ctypes.c_void_p),
            ("hStdInput", wt.HANDLE), ("hStdOutput", wt.HANDLE), ("hStdError", wt.HANDLE)]

    class PROCESS_INFORMATION(ctypes.Structure):
        _fields_ = [("hProcess", wt.HANDLE), ("hThread", wt.HANDLE), ("dwProcessId", wt.DWORD), ("dwThreadId", wt.DWORD)]
    si, pi = STARTUPINFOW(cb=ctypes.sizeof(STARTUPINFOW), lpDesktop=f"WinSta0\\{desktop}"), PROCESS_INFORMATION()
    block = ctypes.create_unicode_buffer("".join(f"{a}={b}\0" for a, b in (env or os.environ).items()) + "\0")
    line = ctypes.create_unicode_buffer(subprocess.list2cmdline(cmd))
    # 不繼承任何 handle（同 Popen 的 DEVNULL＋close_fds）；0x400 = CREATE_UNICODE_ENVIRONMENT，0x4 = CREATE_SUSPENDED
    flags = 0x400 | (0x4 if job else 0)
    if not k.CreateProcessW(None, line, None, None, False, flags, block, str(cwd), ctypes.byref(si), ctypes.byref(pi)):
        raise ctypes.WinError()
    try:
        if job:
            if not k.AssignProcessToJobObject(wt.HANDLE(job), wt.HANDLE(pi.hProcess)):
                err = ctypes.WinError()
                k.TerminateProcess(wt.HANDLE(pi.hProcess), 1)  # 沒進群組就不讓它跑：呼叫端結束後會留下孤兒
                raise err
            k.ResumeThread(wt.HANDLE(pi.hThread))
    finally:
        k.CloseHandle(wt.HANDLE(pi.hThread))
        k.CloseHandle(wt.HANDLE(pi.hProcess))
    return pi.dwProcessId


def remember(wd):
    """舊版程式發佈的專案還沒有 .published：spine/ 仍是 Viewer 顯示的那一版時存一份。要改寫 spine/ 的操作（export）前呼叫。"""
    wd = Path(wd)
    spine = wd / "spine"
    published = _state(wd).get("published", {})
    files = published.get("files", {})
    if not (spine / PUBLISHED).is_dir() and _matches(spine, files):
        _save_published(spine, files)
        if _inputs(wd) == published.get("inputs"):  # 輸入已被改過就不存：存了會是別一版的輸入
            _copy_inputs(wd, spine / PUBLISHED / INPUTS, published["inputs"])


def _keep_published(spine, keep, files):
    """history 要存 Viewer 原本顯示的那一版。發佈前 spine/ 已被 export 改寫時，keep 裡存到的是新檔：改放 .published 的副本。
    沒有完整副本（舊版程式發佈的專案、spine/ 也被改過）時維持原樣。"""
    if not _matches(spine / PUBLISHED, files):
        return
    for f in [f for f in keep.rglob("*") if f.is_file() and f.name != "inputs.json"]:
        f.unlink()
    for r in files:
        (keep / r).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(spine / PUBLISHED / r, keep / r)
    if (spine / PUBLISHED / INPUTS).is_dir():
        shutil.copytree(spine / PUBLISHED / INPUTS, keep / INPUTS)


def _prune_history(spine):
    for d in sorted(d for d in (spine / "history").iterdir() if d.is_dir())[:-HISTORY_KEEP]:
        shutil.rmtree(d, ignore_errors=True)


def sync(wd, restore=False):
    wd = Path(wd)
    spine = wd / "spine"
    with exclusive(spine / ".viewer.lock", "Viewer 同步"):
        _recover(spine)  # 上一次發佈被中斷：先回到完整的上一版
        state = _state(wd)
        ours = _ours(state)
        if not ours and "pid" in state:  # 行程已結束、PID 被別的程式重用或不是本程式啟動：清除紀錄，不碰那個行程
            _forget(wd, state)
        running = ours and _running(state)
        try:
            r = _restore(wd, state) if restore else _sync(wd, state)
        finally:
            shutil.rmtree(spine / ".staging", ignore_errors=True)
    # running 只指使用者桌面上看得到的 Viewer；hot：JSON 最後發佈、行程沒重啟，由 Viewer 自己重新載入
    r.update({"viewer": "running" if running else "not_running",
              "reload": "hot" if running and r["status"] == "PASS" else "none"})
    if ours:  # 也回報所在桌面：隔離桌面上的 Viewer 是 not_running＋desktop
        r.update(pid=state["pid"], desktop=state.get("desktop"))
    return r


def _sync(wd, state):
    from .spine_exporter import build_skeleton
    spine = wd / "spine"
    inputs = _inputs(wd)
    old = state.get("published", {}).get("inputs")
    files = state.get("published", {}).get("files", {})
    # 發佈位置被別的指令改寫（例如 c2s export）時也要重新發佈，否則 Viewer 會停在不是這次輸入產生的內容
    remember(wd)
    intact = _matches(spine, files)
    if old == inputs and intact:
        return {"status": "unchanged", "changes": [], "detail": "rig.json、animations.json、layers/ 都沒有變更，沒有改寫任何檔案"}
    changes = sorted(k for k in set(inputs) | set(old or {}) if (old or {}).get(k) != inputs.get(k)) if old else ["首次發佈"]
    stage = spine / ".staging"
    shutil.rmtree(stage, ignore_errors=True)
    (stage / "images").mkdir(parents=True)
    try:
        data = build_skeleton(wd)
        names = [s["attachment"] for s in data["slots"] if s.get("attachment")]
        for n in names:
            shutil.copyfile(wd / "layers" / f"{n}.png", stage / "images" / f"{n}.png")
        save_json(stage / "character.json", data)
        atlas.pack(stage, names)
    except Exception as e:  # 產生失敗時不發佈，原因原樣回報
        return {"status": "FAIL", "changes": changes, "detail": f"產生暫存輸出失敗：{e}"}
    items = _check(stage)
    if _overall(items) != "PASS":
        return {"status": "FAIL" if _overall(items) == "FAIL" else "BLOCKED", "changes": changes, "checks": items,
                "detail": "暫存輸出沒有通過驗證，沒有發佈任何檔案；Viewer 仍顯示上一個版本"}
    # 內容相同的檔案不發佈（修改時間不變）：export 已把同樣的 JSON 寫進 spine/ 時，Viewer 只重新載入那一次
    every = _order(stage, names)  # 新版本的完整檔案清單：不在其中的舊貼圖頁才移除
    rels = [r for r in every if not ((spine / r).exists() and _sha(spine / r) == _sha(stage / r))]
    if rels and "character.json" not in rels:  # 只有 JSON（與 Atlas）的修改時間會讓 Viewer 重新載入：貼圖變了也要換上 JSON
        rels.append("character.json")
    if (spine / "character.atlas").exists():  # 沿用舊修改時間：只讓 JSON 觸發重新載入
        mt = (spine / "character.atlas").stat().st_mtime
        os.utime(stage / "character.atlas", (mt, mt))
    keep = spine / "history" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    keep.mkdir(parents=True)
    save_json(keep / "inputs.json", old or {})
    for r in every:  # 沒換掉的檔案也存一份：history 每一版都是完整的上一版，還原時不缺貼圖頁
        if r not in rels and (spine / r).exists():
            (keep / r).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(spine / r, keep / r)
    try:
        _commit(spine, [(stage / r, r) for r in rels], keep, every)
    except Exception as e:  # 任何替換失敗都已還原，回報原因
        return {"status": "FAIL", "changes": changes, "detail": f"發佈中途失敗，已還原上一版：{e}", "history": str(keep)}
    _keep_published(spine, keep, files)
    _save_published(spine, _order(spine, names))
    _copy_inputs(wd, spine / PUBLISHED / INPUTS, inputs)
    _prune_history(spine)
    state["published"] = {"inputs": inputs, "time": datetime.now().isoformat(timespec="seconds"),
                          "files": {r: _sha(spine / r) for r in _order(spine, names)}}
    save_json(_state_path(wd), state)
    return {"status": "PASS", "changes": changes, "published": rels, "history": str(keep), "checks": items}


def _restore(wd, state):
    spine = wd / "spine"
    saved = sorted(d for d in (spine / "history").glob("*") if d.is_dir() and not d.name.endswith((".restored", ".before-restore"))
                   and (d / "character.json").exists())
    if not saved:
        return {"status": "BLOCKED", "detail": "沒有可還原的上一個發佈版本"}
    src = saved[-1]
    data = load_json(src / "character.json")
    names = [s["attachment"] for s in data["slots"] if s.get("attachment")]
    rels = [r for r in _order(src, names) if (src / r).exists()]
    keep = spine / "history" / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".before-restore")
    keep.mkdir(parents=True)
    save_json(keep / "inputs.json", state.get("published", {}).get("inputs", {}))
    stage = spine / ".staging"
    shutil.rmtree(stage, ignore_errors=True)
    for r in rels:
        (stage / r).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / r, stage / r)
    os.utime(stage / "character.json")  # 還原的 JSON 必須比現行的新，Viewer 才會重新載入
    try:
        _commit(spine, [(stage / r, r) for r in rels], keep, rels)
    except Exception as e:  # 已還原到還原前的狀態
        return {"status": "FAIL", "detail": f"還原中途失敗，已回到還原前：{e}"}
    saved_inputs = [p.relative_to(src / INPUTS).as_posix() for p in (src / INPUTS).rglob("*") if p.is_file()]
    _copy_inputs(src / INPUTS, wd, saved_inputs)  # 輸入也回到那一版：之後 c2s export 匯出的才是還原的版本
    os.replace(src, src.with_name(src.name + ".restored"))  # 下次還原取更早一版
    _save_published(spine, rels)
    _copy_inputs(wd, spine / PUBLISHED / INPUTS, saved_inputs)
    _prune_history(spine)
    state["published"] = {"inputs": load_json(src.with_name(src.name + ".restored") / "inputs.json"),
                          "time": datetime.now().isoformat(timespec="seconds"), "files": {r: _sha(spine / r) for r in rels}}
    save_json(_state_path(wd), state)
    return {"status": "PASS", "restored_from": src.name, "published": rels}


def zoom_for(skel):
    """Viewer 3.8.99 視窗 800×600、原點固定在畫面正中央，偏好檔沒有相機位置可設，只能縮小。
    原點上下各 300 px、左右各 400 px，取 85% 留邊給動作；角色多半全在原點上方（原點在腳底）。"""
    x, y = float(skel.get("x", 0)), float(skel.get("y", 0))
    w, h = float(skel.get("width", 400)), float(skel.get("height", 400))
    top, bottom, side = max(1.0, y + h), max(1.0, -y), max(1.0, -x, x + w)
    return round(min(1.0, 255.0 / top, 255.0 / bottom, 340.0 / side), 3)


def _viewer_env(wd):
    """回傳 Viewer 子行程的 env：C2S 專用 user.home 與偏好檔（自動播放、1.0×、無骨頭線），不動使用者的 ~/.prefs。
    呼叫者已在 JAVA_TOOL_OPTIONS 指定 user.home 時照用（回 None＝繼承），也不覆寫它的偏好檔。"""
    opts = os.environ.get("JAVA_TOOL_OPTIONS", "")
    if "-Duser.home=" in opts:
        return None
    from .doctor import shared_runtime
    home = shared_runtime().parent / "viewer_home"
    pref = home / ".prefs" / "spine-skeletonviewer"
    data = load_json(wd / "spine" / "character.json")
    anims = list(data.get("animations", {}))
    m = re.search(r'key="animationName">([^<]*)<', pref.read_text(encoding="utf-8")) if pref.exists() else None
    anim = html.unescape(m.group(1)) if m and html.unescape(m.group(1)) in anims else (anims[0] if anims else "")
    pref.parent.mkdir(parents=True, exist_ok=True)
    pref.write_text(PREFS.format(zoom=zoom_for(data.get("skeleton", {})), anim=html.escape(anim)), encoding="utf-8")
    # 加引號：帳號名稱有空白時 JVM 才不會把路徑切成兩個選項（JDK 17 實測）
    return {**os.environ, "JAVA_TOOL_OPTIONS": f'{opts} "-Duser.home={home}"'.strip()}


def open_viewer(wd, desktop=None, job=None):
    """desktop：背景與自動化（測試、自我測試、擷取）用的隔離桌面名稱，Viewer 只開在那裡，使用者的前景視窗不變；
    None 是使用者要求的一般開啟（使用者桌面）。job：見 _start_on_desktop，只用在隔離桌面。"""
    wd = Path(wd)
    info, problem = _components()
    if problem:
        return problem
    state = _state(wd)
    shown = _running(state)
    if shown and not desktop:
        r = sync(wd)
        return {**r, "status": r["status"], "reused": True, "pid": state["pid"],
                "detail": f"Viewer 已開著（PID {state['pid']}），沿用並同步：{r.get('detail', r['status'])}"}
    r = sync(wd)
    if r["status"] not in ("PASS", "unchanged"):
        return r
    java = Path(info["java"])
    gui = java.with_name("javaw.exe")
    exe = str(gui if gui.is_file() else java)
    # 中文路徑不經過命令列：cwd = spine/、參數只傳檔名（cp950 無法表示簡體字）
    cmd, env = [exe, "-jar", info["jar"], "character.json"], _viewer_env(wd)
    if desktop:
        pid = _start_on_desktop(cmd, wd / "spine", env, desktop, job)
    else:
        pid = subprocess.Popen(cmd, cwd=wd / "spine", env=env, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True).pid
    seen = _wait_window(pid, desktop)
    if not _alive(pid):
        return {"status": "FAIL", "pid": pid, "desktop": desktop, "detail": f"Viewer（PID {pid}）啟動後在視窗出現前就結束了"}
    image, created = _proc_image(pid)
    session = {"pid": pid, "exe": image, "created": created, "started": datetime.now().isoformat(timespec="seconds"),
               "java": exe, "jar": info["jar"], "file": str(wd / "spine" / "character.json"), "desktop": desktop, "managed": True}
    if not (desktop and shown):  # 隔離桌面的 Viewer 不蓋掉使用者桌面上開著的那一筆：沿用與 close 仍找得到它
        state = _state(wd)
        state.update(session)
        save_json(_state_path(wd), state)
    if not seen:
        return {"status": "FAIL", "pid": pid, "desktop": desktop, "detail": f"Viewer（PID {pid}）啟動後 {WINDOW_WAIT} 秒內沒有出現視窗"}
    return {"status": "PASS", "reused": False, "pid": pid, "sync": r["status"], "file": session["file"], "desktop": desktop}


def close(wd):
    """只結束本程式啟動、在使用者桌面、看得到視窗的 Viewer；其他紀錄只清除，不碰那個行程。"""
    state = _state(wd)
    pid = state.get("pid")
    was = _running(state)
    if was:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
    _forget(wd, state)
    return {"status": "ok", "closed": pid if was else None,
            "detail": f"已結束 Viewer（PID {pid}）" if was else "使用者桌面上沒有本程式開的 Viewer，已清除狀態"}


def validate(wd):
    wd = Path(wd)
    items = _check(wd / "spine")
    _, problem = _components()
    items["viewer"] = problem or {"status": "PASS", "detail": "Java 與 Skeleton Viewer 3.8.99 可用"}
    return {"status": _overall(items), "checks": items}
