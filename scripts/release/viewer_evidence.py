"""官方 Skeleton Viewer 3.8.99 的真實視窗證據：逐角色逐動畫開 Viewer、擷取連續畫面、自動檢查。

用法：python scripts/release/viewer_evidence.py --chars <工作目錄…> --out docs/acceptance/v1.5.0/viewer
需要 C2S_JAVA、C2S_SKELETON_VIEWER（或已安裝的共用執行環境）。結束時關閉所有它開的 Viewer。

- 動畫切換：Viewer 把「上次的動畫名稱」存在偏好檔（~/.prefs/spine-skeletonviewer 的 animationName），
  載入時依名稱播放。這裡用 JAVA_TOOL_OPTIONS=-Duser.home=<out>/.viewer_home 給 Viewer 一份獨立的偏好檔，
  每段動畫寫入 animationName 後以 c2s viewer open 啟動；不動使用者自己的偏好、不改角色檔案的動畫順序。
- 獨立偏好檔同時關掉骨頭除錯線、速度 1.0×、依角色高度設縮放。
- 背景執行：Viewer 以 SW_SHOWNOACTIVATE 啟動，Guard 執行緒每 50 ms 檢查，視窗一出現就移到 C2S_VIEWER_POS（預設第二螢幕）的
  Z 序最底層；Viewer 取得前景時試著還給原視窗（Windows 前景鎖下常失敗）。每段記錄視窗第一次出現的位置、多久移開、
  有沒有成為前景視窗（evidence.json 的 window）。
- 隔離桌面（--desktop <名稱>，建議）：Viewer 開在 CreateDesktopW 建立的另一個桌面（從不 SwitchDesktop），它的視窗不可能成為
  使用者的前景視窗；尋找視窗與擷取都在附加到那個桌面的執行緒上做。那個桌面上顯示卡的 OpenGL 不出畫面，所以改用 Mesa 軟體
  OpenGL（swgl_java）。每段從啟動前到關閉後每 10 ms 取樣使用者桌面的前景視窗，Viewer 一次都不能是前景（checks 的
  user_foreground_untouched，取樣數在 window）。
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from character_to_spine import load_json, save_json, viewer_bridge as vb  # noqa: E402

u32 = ctypes.windll.user32
# 每螢幕 DPI：GetWindowRect 與視窗 DC 都用實體像素，第二螢幕縮放不同時才對得上
if not u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
    u32.SetProcessDPIAware()
WIN_W, WIN_H = 1280, 960
VIEW = (330, 45, 1268, 900)  # 視窗內的骨架畫面（左側是 Viewer 的控制面板）
FPS = 10
PREFS, zoom_for = vb.PREFS, vb.zoom_for


def _find(pid):
    """pid 的第一個可見、有標題的視窗 handle（沒有就 None）。"""
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(h, _):
        p = wt.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and u32.IsWindowVisible(h) and u32.GetWindowTextLengthW(h):
            found.append(h)
        return True
    u32.EnumWindows(cb, 0)
    return found[0] if found else None


def window(pid, timeout=20):
    """回傳 pid 的第一個可見視窗 handle。"""
    end = time.time() + timeout
    while time.time() < end:
        h = _find(pid)
        if h:
            return h
        time.sleep(0.2)
    return None


def _fg_pid():
    p = wt.DWORD()
    u32.GetWindowThreadProcessId(u32.GetForegroundWindow(), ctypes.byref(p))
    return p.value


class Guard:
    """背景執行緒：從 Popen 那一刻起每 50 ms 找這次啟動的 Viewer（只認自己啟動的 pid），視窗一出現就 place()；
    記錄視窗第一次出現的位置、多久後移開，以及 Viewer 有沒有成為前景視窗。open_viewer 內部要等 1 秒才回傳 pid，
    所以暫時包住 subprocess.Popen 在啟動當下拿到 pid。"""

    def __init__(self, prev):
        self.prev, self.pid, self.h, self.t0, self.stop = prev, None, None, time.time(), False
        p = wt.DWORD()
        u32.GetWindowThreadProcessId(prev, ctypes.byref(p))
        self.log = {"first_rect": None, "first_seen_s": None, "placed_s": None, "foreground_hits": [],
                    "prev_foreground": {"hwnd": prev or None, "pid": p.value or None}}  # Viewer 搶到前景時要還給這個視窗
        self.thread = threading.Thread(target=self._run, daemon=True)

    def open(self, wd):
        orig, guard = subprocess.Popen, self

        class Popen(orig):
            def __init__(self, args, *a, **k):
                super().__init__(args, *a, **k)
                if isinstance(args, list) and "-jar" in args:
                    guard.pid, guard.t0 = self.pid, time.time()
        subprocess.Popen = Popen
        self.thread.start()
        try:
            return vb.open_viewer(wd)
        finally:
            subprocess.Popen = orig

    def _run(self):
        while not self.stop:
            pid = self.pid
            if pid and not self.h:
                h = _find(pid)
                if h:
                    r = wt.RECT()
                    u32.GetWindowRect(h, ctypes.byref(r))
                    self.log["first_rect"] = [r.left, r.top, r.right, r.bottom]
                    self.log["first_seen_s"] = round(time.time() - self.t0, 3)
                    place(h, self.prev)
                    self.h, self.log["placed_s"] = h, round(time.time() - self.t0, 3)
            if pid and _fg_pid() == pid and len(self.log["foreground_hits"]) < 50:
                # 前景可能是 Viewer 還沒有標題的另一個視窗（不等於 self.h），所以直接把前景還給啟動前的視窗
                back = bool(self.prev and u32.SetForegroundWindow(self.prev))
                self.log["foreground_hits"].append({"t": round(time.time() - self.t0, 2), "returned": back})
            time.sleep(0.05)

    def done(self):
        self.stop = True
        if self.thread.ident:
            self.thread.join(1)
        return {**self.log, "viewer_was_foreground": bool(self.log["foreground_hits"])}


class FgSampler:
    """隔離桌面模式：從 Viewer 啟動前到關閉後，每 10 ms 記一次使用者桌面的前景視窗屬於哪個行程。"""

    def __init__(self):
        self.count, self.stop, self.pid, self.t0 = Counter(), False, None, time.time()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        while not self.stop:
            self.count[_fg_pid()] += 1
            time.sleep(0.01)

    def open(self, wd):
        r = vb.open_viewer(wd)
        self.pid = r.get("pid")
        return r

    def done(self):
        self.stop = True
        self.thread.join(1)
        return {"isolated_desktop": os.environ["C2S_VIEWER_DESKTOP"], "foreground_samples": sum(self.count.values()),
                "sampled_s": round(time.time() - self.t0, 2), "viewer_foreground_hits": self.count[self.pid] if self.pid else 0,
                "viewer_was_foreground": bool(self.pid and self.count[self.pid])}


def on_desktop(name, fn, *args):
    """在附加到桌面 name 的新執行緒上執行 fn(*args)：EnumWindows、PrintWindow 都只看得到執行緒所在桌面的視窗。"""
    box = {}

    def run():
        u32.OpenDesktopW.restype = wt.HANDLE
        if not u32.SetThreadDesktop(wt.HANDLE(u32.OpenDesktopW(name, 0, False, 0x10000000))):  # GENERIC_ALL
            box["e"] = ctypes.WinError()
            return
        try:
            box["r"] = fn(*args)
        except BaseException as e:  # 交回呼叫的執行緒拋出
            box["e"] = e
    t = threading.Thread(target=run)
    t.start()
    t.join()
    if "e" in box:
        raise box["e"]
    return box["r"]


def swgl_java():
    """隔離桌面上的顯示卡 OpenGL 不畫出畫面（實測 PrintWindow／BitBlt 都只拿到空白框），改用 Mesa 軟體 OpenGL：
    把偵測到的 Java 複製一份到共用執行環境旁，bin/ 放 PySide6 附的 opengl32sw.dll（Mesa llvmpipe）並改名 opengl32.dll，
    javaw 會先載入自己資料夾裡的那一份。Viewer jar 與原本的 Java 都不動。"""
    import shutil
    import PySide6
    from character_to_spine.doctor import shared_runtime
    home = Path(vb.detect()["java"]).parents[1]
    dst = shared_runtime().parent / "viewer_swgl" / home.name
    if not (dst / "bin" / "opengl32.dll").is_file():  # 最後才放 dll：複製到一半中斷時下次重來
        shutil.copytree(home, dst, ignore=shutil.ignore_patterns("jmods", "include", "src.zip"), dirs_exist_ok=True)
        shutil.copy2(Path(PySide6.__file__).parent / "opengl32sw.dll", dst / "bin" / "opengl32.dll")
    return dst / "bin" / "java.exe"


POS = tuple(int(v) for v in os.environ.get("C2S_VIEWER_POS", "-1320,40").split(","))  # 預設放第二螢幕（主螢幕給使用者）


def place(h, prev=None, pos=POS):
    """移到 pos、固定大小並送到 Z 序最底層；不啟用、不最小化（最小化後 OpenGL 不繪製）。prev：啟動前的前景視窗，焦點還給它。"""
    u32.SetWindowPos(h, 1, pos[0], pos[1], WIN_W, WIN_H, 0x0010)  # HWND_BOTTOM, SWP_NOACTIVATE
    if prev and u32.GetForegroundWindow() == h:
        u32.SetForegroundWindow(prev)


gdi = ctypes.windll.gdi32


def grab(h):
    """PrintWindow(PW_RENDERFULLCONTENT) 擷取 Viewer 視窗自己的內容（被其他視窗蓋住也可以），回傳骨架畫面區域（RGB uint8）。"""
    r = wt.RECT()
    u32.GetWindowRect(h, ctypes.byref(r))
    w, hh = r.right - r.left, r.bottom - r.top
    wdc = u32.GetWindowDC(h)
    mdc = gdi.CreateCompatibleDC(wdc)
    bmp = gdi.CreateCompatibleBitmap(wdc, w, hh)
    old = gdi.SelectObject(mdc, bmp)
    try:
        u32.PrintWindow(h, mdc, 2)
        bi = (ctypes.c_int32 * 10)(40, w, -hh, 1 | (32 << 16), 0, 0, 0, 0, 0, 0)  # BITMAPINFOHEADER，由上而下 32bpp
        buf = ctypes.create_string_buffer(w * hh * 4)
        gdi.GetDIBits(mdc, bmp, 0, hh, buf, bi, 0)
    finally:
        gdi.SelectObject(mdc, old)
        gdi.DeleteObject(bmp)
        gdi.DeleteDC(mdc)
        u32.ReleaseDC(h, wdc)
    img = np.frombuffer(buf, np.uint8).reshape(hh, w, 4)[..., 2::-1]  # BGRA → RGB
    x0, y0, x1, y1 = VIEW
    return np.ascontiguousarray(img[y0:y1, x0:x1])


def foreground(frame):
    """與背景色差異明顯的像素遮罩（背景取畫面右下角）。"""
    bg = np.median(frame[-20:, -60:].reshape(-1, 3), axis=0)
    return np.abs(frame.astype(int) - bg).sum(-1) > 40


def white_block(frame, k=32):
    """有沒有 k×k 的純白方塊（貼圖沒載入時 libgdx 畫出的樣子）。"""
    w = (frame == 255).all(-1).astype(np.int32)
    s = np.pad(w.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    box = s[k:, k:] - s[:-k, k:] - s[k:, :-k] + s[:-k, :-k]
    return bool((box == k * k).any())


def capture(h, seconds):
    frames, t0 = [], time.time()
    while time.time() - t0 < seconds:
        frames.append(grab(h))
        time.sleep(max(0, len(frames) / FPS - (time.time() - t0)))
    return frames


def period(frames, fps, expect):
    """畫面週期（秒）：所有相隔 L 格的畫面平均距離最小的 L，L 在 0.75～1.25 倍預期內（排除 walk 左右步的半週期）。"""
    s = np.array([np.asarray(Image.fromarray(f).convert("L").resize((128, 128)), float).ravel() for f in frames])
    lags = range(max(1, int(0.75 * expect * fps)), min(len(frames) - 2, int(np.ceil(1.25 * expect * fps))) + 1)
    if not lags:
        return None
    best = min(lags, key=lambda L: np.abs(s[:-L] - s[L:]).mean())
    return round(best / fps, 2)


def checks(frames, alive, expect, fps=FPS):
    fg = [foreground(f).mean() for f in frames]
    motion = max(float(np.abs(frames[0].astype(int) - f.astype(int)).mean()) for f in frames[1:])
    per = period(frames, fps, expect)
    c = {"non_empty": bool(min(fg) > 0.01), "no_white_block": not any(white_block(f) for f in frames[::3]),
         "moving": motion > 0.3, "process_alive": bool(alive),
         "period_matches": per is not None and abs(per - expect) <= max(0.15, 0.1 * expect)}  # 約 10 fps 抽樣，容差 1.5 格或 10%
    return c, {"capture_fps": round(fps, 2), "foreground_min": round(float(min(fg)), 4), "motion": round(motion, 3), "frames": len(frames),
               "period_s": per, "expected_period_s": round(expect, 3)}


def save_zoom(frames, d):
    """角色上半身 2× 放大（前景框的上半部），供目視檢查邊緣與貼圖。"""
    f = frames[len(frames) // 2]
    m = foreground(f)[:-30]  # 去掉底部狀態列
    m[:, m.mean(0) > 0.8] = False  # 十字基準線橫跨整個畫面，角色不會
    m[m.mean(1) > 0.8, :] = False
    ys, xs = np.nonzero(m)
    if not len(ys):
        return None
    y0, y1, x0, x1 = ys.min(), ys.min() + (ys.max() - ys.min()) // 2 + 1, xs.min(), xs.max() + 1
    im = Image.fromarray(f[y0:y1, x0:x1])
    im = im.resize((im.width * 2, im.height * 2), Image.LANCZOS)
    im.save(d / "zoom_upper_2x.png")
    return str(d / "zoom_upper_2x.png")


def save_frames(frames, d):
    d.mkdir(parents=True, exist_ok=True)
    for old in d.glob("frame_*.png"):
        old.unlink()
    small = [Image.fromarray(f).resize((f.shape[1] // 2, f.shape[0] // 2), Image.BILINEAR) for f in frames]
    for i, im in enumerate(small):
        im.save(d / f"frame_{i:03d}.png")
    pick = [small[i] for i in np.linspace(0, len(small) - 1, 8).astype(int)]
    w, hh = pick[0].size
    sheet = Image.new("RGB", (w * 4, hh * 2))
    for i, im in enumerate(pick):
        sheet.paste(im, ((i % 4) * w, (i // 4) * hh))
    sheet.save(d / "contact_sheet.png")
    return d / "contact_sheet.png"


def duration(anim):
    return max([k.get("time", 0) for tl in anim.values() for item in tl.values()
                for keys in item.values() for k in (keys if isinstance(keys, list) else [])] + [0.5])


def content_period(anim, dur):
    """動畫內容本身的週期：關鍵格在 dur/k 後完全重複（例如 2.0 秒的 shake 是兩段相同的 1.0 秒）就回傳 dur/k，否則 dur。
    shortcut: 以線性內插比對關鍵格，不看曲線；遇到關鍵格相同但曲線不同的動畫才需要升級。"""
    tls = []
    for tl in anim.values():
        for item in tl.values():
            for keys in item.values():
                if isinstance(keys, list) and keys:
                    T = [k.get("time", 0) for k in keys]
                    for f in ("angle", "x", "y", "value"):
                        if all(f in k for k in keys):
                            tls.append((T, [k[f] for k in keys]))
    for k in (4, 3, 2):
        P = dur / k
        ts = np.linspace(0, dur - P, 60)
        if tls and all(np.allclose(np.interp(ts, T, V), np.interp(ts + P, T, V), atol=1e-3) for T, V in tls):
            return P
    return dur


def run_segment(wd, anim, length, home, zoom, out, cycle=None):
    (home / ".prefs").mkdir(parents=True, exist_ok=True)
    (home / ".prefs" / "spine-skeletonviewer").write_text(PREFS.format(zoom=zoom, anim=anim), encoding="utf-8")
    vb.close(wd)
    desktop = os.environ.get("C2S_VIEWER_DESKTOP")
    guard = FgSampler() if desktop else Guard(u32.GetForegroundWindow())
    seg = {}
    try:
        r = guard.open(wd)
        if r["status"] != "PASS":
            seg = {"status": "FAIL", "detail": f"open_viewer：{r}"}
        else:
            seg = on_desktop(desktop, shoot, r["pid"], length, out, cycle, None, (0, 0)) if desktop else \
                shoot(r["pid"], length, out, cycle, guard.prev, POS)
    finally:
        vb.close(wd)
        seg["window"] = {**guard.done(), **seg.get("window", {})}  # 隔離桌面模式的前景取樣涵蓋到 Viewer 結束之後
    if desktop:
        seg.setdefault("checks", {})["user_foreground_untouched"] = not seg["window"]["viewer_was_foreground"]
        seg["status"] = "PASS" if seg["status"] == "PASS" and all(seg["checks"].values()) else "FAIL"
    return seg


def shoot(pid, length, out, cycle, prev, pos):
    """找到 pid 的視窗、擷取兩輪動畫並檢查。隔離桌面模式在附加到那個桌面的執行緒上執行（prev=None：沒有前景要還）。"""
    h = window(pid)
    if not h:
        return {"status": "FAIL", "detail": "找不到 Viewer 視窗", "pid": pid}
    place(h, prev, pos)
    time.sleep(1.2)
    t0 = time.time()
    frames = capture(h, 2 * length + 0.4)
    fps = len(frames) / (time.time() - t0)  # 實際擷取速率（PrintWindow 慢時低於 FPS）
    alive = vb._alive(pid)
    c, m = checks(frames, alive, cycle or length, fps)
    sheet = save_frames(frames, out)
    zoom_png = save_zoom(frames, out)
    rect = wt.RECT()
    u32.GetWindowRect(h, ctypes.byref(rect))
    return {"status": "PASS" if all(c.values()) else "FAIL", "pid": pid, "checks": c, "metrics": m,
            "seconds": round(2 * length + 0.4, 2), "loops": 2, "frames_dir": str(out), "contact_sheet": str(sheet), "zoom_upper_2x": zoom_png,
            "window": {"capture_rect": [rect.left, rect.top, rect.right, rect.bottom]}}


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):  # 角色資料夾有 cp950 無法表示的簡體字
        stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--chars", nargs="+", required=True)
    ap.add_argument("--out", default=str(ROOT / "docs" / "acceptance" / "v1.5.0" / "viewer"))
    ap.add_argument("--anims", nargs="*", help="只擷取這些動畫（預設全部）")
    ap.add_argument("--desktop", help="在這個名稱的隔離桌面上開 Viewer（Mesa 軟體 OpenGL）；使用者桌面不會出現 Viewer 視窗")
    a = ap.parse_args(argv)
    out = Path(a.out).resolve()  # user.home 必須是絕對路徑：Viewer 的 cwd 是角色的 spine/
    home = out / ".viewer_home"
    os.environ["JAVA_TOOL_OPTIONS"] = f"-Duser.home={home}"
    if a.desktop:
        os.environ.update(C2S_VIEWER_DESKTOP=a.desktop, C2S_JAVA=str(swgl_java()))
        how = f"隔離桌面 WinSta0\\{a.desktop}、Mesa 軟體 OpenGL，使用者桌面每 10 ms 取樣前景視窗"
    else:
        os.environ["C2S_VIEWER_BACKGROUND"] = "1"
        how = "Viewer 在背景最底層"
    result, t0 = {"note": f"官方 Skeleton Viewer 3.8.99 真實視窗擷取（非 Python 模擬預覽；PrintWindow PW_RENDERFULLCONTENT，{how}）；動畫以 Viewer 偏好檔的 animationName 切換，"
                          "偏好檔獨立（速度 1.0×、關閉除錯線）", "segments": []}, time.time()
    for wd in map(Path, a.chars):
        vb.sync(wd)  # 確保發佈檔存在且是目前的內容，下面讀的就是 Viewer 會載入的 JSON
        data = load_json(wd / "spine" / "character.json")
        zoom = zoom_for(data.get("skeleton", {}))
        for anim, body in data["animations"].items():
            if a.anims and anim not in a.anims:
                continue
            seg = run_segment(wd, anim, duration(body), home, zoom, out / wd.name / anim, content_period(body, duration(body)))
            seg.update({"character": wd.name, "animation": anim, "animation_duration_s": round(duration(body), 3)})
            result["segments"].append(seg)
            print(f"{seg['status']}  {wd.name}/{anim}  {seg.get('metrics', seg.get('detail'))}", flush=True)
    if a.anims and (out / "evidence.json").exists():  # 只重跑部分動畫：其他段沿用上一次的結果
        new = {(x["character"], x["animation"]) for x in result["segments"]}
        result["segments"] = [x for x in load_json(out / "evidence.json")["segments"]
                              if (x["character"], x["animation"]) not in new] + result["segments"]
    result["elapsed_s"] = round(time.time() - t0, 1)
    result["status"] = "PASS" if result["segments"] and all(s["status"] == "PASS" for s in result["segments"]) else "FAIL"
    save_json(out / "evidence.json", result)
    print(result["status"], f"{len(result['segments'])} 段，{result['elapsed_s']} 秒 → {out / 'evidence.json'}")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
