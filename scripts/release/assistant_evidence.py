"""v1.5.1 Assistant 真實視窗驗收：同一行程建立真的 MainWindow（真的 service、viewer_bridge、官方 Skeleton Viewer 3.8.99），
以程式操作控制項（按鈕 click、滑桿按下／放開），每一步存 Assistant 視窗（QWidget.grab）與 Viewer 視窗（PrintWindow）畫面。

用法（三種情境，依序跑）：
  python scripts/release/assistant_evidence.py --src <角色工作目錄> --work <私有複本根目錄> [--globals]
  python scripts/release/assistant_evidence.py --mode no-ai    --work <根目錄> --name <已複製的角色>
  python scripts/release/assistant_evidence.py --mode no-tools --work <根目錄> --name <已複製的角色>
  python scripts/release/assistant_evidence.py --summarize
結果：docs/acceptance/v1.5.1_final/ui/runs/<標籤>.json、screenshots/<標籤>/；--summarize 彙整成 acceptance.json／acceptance.md。

- 只操作 --work 內的私有複本：複製時把檔案內指向來源（與 v1.4.1）的絕對路徑改指複本，補圖紀錄與人工修補圖都落在複本裡。
- 使用者設定改用 <work>/settings_<標籤>/assistant.json（C2S_ASSISTANT_CONFIG），不動真正的設定檔。
- Viewer 只開在 c2s_test 隔離桌面（Mesa 軟體 OpenGL），放進本腳本的 Job Object；找視窗與擷取都在附加到該桌面的執行緒上做。
  Assistant 視窗放在第二螢幕、Z 序最底層、不啟用。結束時先呼叫產品的 viewer_close，再結束 Job Object 裡的 Viewer。
- no-ai：PATH 拿掉 claude／codex；no-tools：另外讓 Java 與 Viewer 都找不到（C2S_RUNTIME、ProgramFiles 指向空資料夾）。
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts" / "release"), str(ROOT / "tests")]
OUT = ROOT / "docs" / "acceptance" / "v1.5.1_final" / "ui"
PROTECTED = ("output\\v1.4.1", "output\\v1.5.0", "output\\v1.5.1\\characters")

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

import viewer_evidence as ve  # noqa: E402  （設定 DPI awareness，要在 Qt 之前）

u32 = ctypes.windll.user32
# 第二螢幕（直立 1080×1920，實體座標）：上半放 Assistant、下半放 Viewer
ve.WIN_W, ve.WIN_H, ve.VIEW = 1064, 840, (330, 45, 1052, 780)
WIN_POS, WIN_SIZE = (-1076, 0), (1064, 960)
DESKTOP = "c2s_test"  # Viewer 只開在這個隔離桌面，使用者桌面不會出現 Viewer 視窗


def sha_tree(d, skip=()):
    d = Path(d)
    return {p.relative_to(d).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(d.rglob("*")) if p.is_file() and not any(s in p.parts for s in skip)}


def happy_stats(character_json, anim="happy"):
    """(旋轉峰值＝所有骨頭 rotate 關鍵影格 |angle| 的最大值, 動畫長度＝所有骨頭關鍵影格的最大 time)。"""
    data = json.loads(Path(character_json).read_text(encoding="utf-8"))
    bones = data.get("animations", {}).get(anim, {}).get("bones", {})
    peak = max((abs(k.get("angle", 0)) for b in bones.values() for k in b.get("rotate", [])), default=0.0)
    length = max((k.get("time", 0) for b in bones.values() for tl in b.values() for k in tl), default=0.0)
    return round(float(peak), 3), round(float(length), 4)


def published_consistent(wd):
    """viewer_state 記的每個發佈檔都存在且雜湊相符，且 JSON／Atlas／至少一張貼圖頁都在。"""
    spine = Path(wd) / "spine"
    files = json.loads((spine / "viewer_state.json").read_text(encoding="utf-8")).get("published", {}).get("files", {})
    ok = all((spine / r).is_file() and hashlib.sha256((spine / r).read_bytes()).hexdigest() == h for r, h in files.items())
    return ok and {"character.json", "character.atlas"} <= set(files) and any(r.endswith(".png") and "/" not in r for r in files)


def alive(pid):
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
    return str(pid) in out


def color_px(frame, rgb, tol=60):
    return int((np.abs(frame.astype(int) - np.array(rgb)).sum(-1) < tol).sum())


def pink_px(frame):
    """偏洋紅的像素（局部補圖用的染色）：R、B 高、G 低。"""
    f = frame.astype(int)
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    return int(((r > 120) & (b > 120) & ((r + b) // 2 - g > 90)).sum())


def _swap(v, pairs):
    if isinstance(v, str):
        for old, new in pairs:
            v = v.replace(old, new)
        return v
    if isinstance(v, list):
        return [_swap(x, pairs) for x in v]
    if isinstance(v, dict):
        return {k: _swap(x, pairs) for k, x in v.items()}
    return v


def protected_refs(d):
    """複本內仍指向受保護輸出資料夾（v1.4.1、v1.5.0、v1.5.1/characters）的文字檔。"""
    hits = []
    for f in Path(d).rglob("*"):
        if f.is_file() and f.suffix in (".json", ".md", ".txt"):
            text = f.read_text(encoding="utf-8", errors="replace").replace("\\\\", "\\").replace("/", "\\")
            hits += [f"{f.relative_to(d).as_posix()}：{p}" for p in PROTECTED if p in text]
    return hits


def private_copy(src, dest):
    """複製角色工作目錄並把檔案內的絕對路徑改指複本（parts.json 的 source、圖片旁的 overrides、補圖紀錄），
    之後的補圖、還原都只寫複本。expose/cache、Viewer 狀態、歷史與鎖不複製。回傳仍指向受保護資料夾的項目（應為空）。"""
    src, dest = Path(src).resolve(), Path(dest).resolve()
    shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns("viewer_state.json", ".c2s.lock", ".viewer.lock", "history",
                                                             ".staging", "cache"))
    out = ROOT / "output"
    pairs = [(str(src), str(dest)), (str(out / "v1.4.1" / "acceptance" / src.name), str(dest)),
             (str(out / "v1.4.1" / "src"), str(dest / "src")), ("output\\v1.4.1\\src", str(dest / "src"))]
    for f in dest.rglob("*"):
        if not f.is_file() or f.suffix not in (".json", ".md", ".txt"):
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        if not any(o in text.replace("\\\\", "\\") for o, _ in pairs):
            continue
        new = (json.dumps(_swap(json.loads(text), pairs), ensure_ascii=False, indent=2) if f.suffix == ".json"
               else _swap(text, pairs))
        f.write_text(new, encoding="utf-8")
    # 正式 parts.json（source）要比工作目錄的舊：prepare 會把「來源比複本新」當成要重做
    source = Path(json.loads((dest / "parts.json").read_text(encoding="utf-8")).get("source") or "")
    if source.is_file() and source.is_relative_to(dest):
        t = (dest / "parts.json").stat().st_mtime - 60
        os.utime(source, (t, t))
    return protected_refs(dest)


def strip_path(names):
    """PATH 拿掉含這些執行檔的資料夾（只影響本行程與子行程）。"""
    keep = []
    for d in os.environ.get("PATH", "").split(os.pathsep):
        if d and not any(Path(d, n).is_file() for n in names):
            keep.append(d)
    os.environ["PATH"] = os.pathsep.join(keep)


def edited_layer(src_png, dst):
    """美術「小修」一張圖層：外緣往內修掉 3 px（外框四邊各留原本最外的一列，外框不變、不觸發重建骨架），
    下層部件因此多露出一點；整體染成偏洋紅（60%），在 Viewer 裡看得出換了圖。"""
    import cv2
    a = np.array(Image.open(src_png).convert("RGBA")).astype(np.float32)
    op = a[..., 3] > 0
    ys, xs = np.nonzero(op)
    keep = cv2.erode(op.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    for edge in (ys == ys.min(), ys == ys.max(), xs == xs.min(), xs == xs.max()):
        keep[ys[edge], xs[edge]] = True
    a[..., 3][op & ~keep] = 0
    op = a[..., 3] > 0
    a[..., :3][op] = a[..., :3][op] * 0.4 + np.array([255, 0, 255]) * 0.6
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(a.clip(0, 255).astype(np.uint8), "RGBA").save(dst)
    return str(dst)


# 命令列文字、腳本、環境變數、程式碼、完整路徑、行程編號
PLAIN_BAD = re.compile(r"c2s |python|--\w|\.py\b|\.ps1|C2S_[A-Z_]+|環境變數|Traceback|[A-Za-z]:\\|PID \d+")


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", help="來源角色工作目錄（只讀；full 模式複製一份私有複本）")
    ap.add_argument("--work", default=str(ROOT / "output" / "work" / "ui_work"))
    ap.add_argument("--name", help="no-ai／no-tools：沿用 <work>/<name> 這份複本")
    ap.add_argument("--mode", choices=("full", "no-ai", "no-tools", "generate"), default="full")
    ap.add_argument("--part", help="局部補圖的部件（預設 hat，沒有就用 head）")
    ap.add_argument("--globals", action="store_true", help="另外驗環境設定、AI 設定與送圖同意（只需跑一次）")
    ap.add_argument("--summarize", action="store_true")
    a = ap.parse_args(argv)
    if a.summarize:
        return summarize()
    work = Path(a.work).resolve()
    if a.mode == "full":
        src = Path(a.src).resolve()
        src_hash = sha_tree(src, skip=("history", "cache", ".staging"))
        wd = work / src.name
        left = private_copy(src, wd)
    elif a.mode == "generate":  # 合成角色（彩色色塊＋部件設定檔）從匯入到一鍵生成；新專案建在 <work>/generate_out
        src, src_hash, wd, left = None, None, work / "generate_out" / "synth_a", []
        shutil.rmtree(wd.parent, ignore_errors=True)
    else:
        src, src_hash, wd, left = None, None, work / a.name, protected_refs(work / a.name)
    label = f"{a.mode}_{wd.name}"
    shots = OUT / "screenshots" / label
    shutil.rmtree(shots, ignore_errors=True)
    shots.mkdir(parents=True)
    (OUT / "runs").mkdir(parents=True, exist_ok=True)
    settings = work / f"settings_{label}"
    shutil.rmtree(settings, ignore_errors=True)
    os.environ["C2S_ASSISTANT_CONFIG"] = str(settings / "assistant.json")
    for k in ("C2S_JAVA", "C2S_SKELETON_VIEWER"):
        os.environ.pop(k, None)
    if a.mode != "no-tools":  # 隔離桌面上的顯示卡 OpenGL 畫不出畫面，改用 Mesa 軟體 OpenGL 的 Java 複本
        os.environ["C2S_JAVA"] = str(ve.swgl_java())
    if a.mode in ("no-ai", "no-tools"):
        strip_path(("claude.exe", "claude.cmd", "claude", "codex.exe", "codex.cmd", "codex"))
    if a.mode == "no-tools":
        empty = work / "empty_tools"
        (empty / "runtime").mkdir(parents=True, exist_ok=True)
        (empty / "ProgramFiles").mkdir(exist_ok=True)
        os.environ["C2S_RUNTIME"] = str(empty / "runtime")
        os.environ["ProgramFiles"] = os.environ["PROGRAMFILES"] = str(empty / "ProgramFiles")
        strip_path(("java.exe", "javaw.exe"))

    from PySide6 import QtWidgets
    from PySide6.QtCore import Qt
    from character_to_spine import project_lock, viewer_bridge as vb  # noqa: F401
    from character_to_spine_assistant import agent, app as ui, service

    qapp = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    qapp.setStyle("Fusion")
    qapp.setStyleSheet(ui.QSS)
    T0 = time.time()
    ev = {"label": label, "mode": a.mode, "src": str(src) if src else None, "work": str(wd), "settings": str(settings),
          "started": datetime.now().isoformat(timespec="seconds"), "copy_protected_refs": left, "steps": [],
          "commit": subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()}
    ev_path = OUT / "runs" / f"{label}.json"

    def save():
        ev_path.write_text(json.dumps(ev, ensure_ascii=False, indent=1), encoding="utf-8")

    # ---------- Viewer：隔離的偏好檔（播 Happy）、出現就移到第二螢幕最底層、記錄有沒有搶到前景 ----------
    home = work / "viewer_home"
    orig_open = vb.open_viewer
    job = ve.viewer_job()  # 只含本腳本啟動的 Viewer；腳本怎麼結束，Viewer 都跟著結束

    def open_isolated(w):
        data = json.loads((Path(w) / "spine" / "character.json").read_text(encoding="utf-8"))
        anim = "happy" if "happy" in data.get("animations", {}) else next(iter(data.get("animations", {})), "")
        (home / ".prefs").mkdir(parents=True, exist_ok=True)
        (home / ".prefs" / "spine-skeletonviewer").write_text(
            vb.PREFS.format(zoom=vb.zoom_for(data.get("skeleton", {})), anim=anim), encoding="utf-8")
        os.environ["JAVA_TOOL_OPTIONS"] = f"-Duser.home={home}"
        try:
            return orig_open(w, desktop=DESKTOP, job=job)
        finally:
            os.environ.pop("JAVA_TOOL_OPTIONS", None)
    vb.open_viewer = open_isolated

    vstate = {"pid": None, "h": None, "placed": {}, "first_rect": {}, "fg_hits": [], "stop": False}

    def vstatus():
        """隔離桌面上的 Viewer 在產品的 viewer_status 是 not_running（只算使用者桌面）；這裡改看本腳本開的那一個。"""
        s = vb._state(wd)
        running = s.get("desktop") == DESKTOP and bool(s.get("pid")) and vb._alive(s["pid"])
        return {"running": running, "pid": s["pid"] if running else None}

    def find_place(pid):
        """在隔離桌面的執行緒上找 pid 的視窗、記下初始位置並移到 (0, 0)。"""
        h = ve._find(pid)
        if h:
            r = wt.RECT()
            u32.GetWindowRect(h, ctypes.byref(r))
            vstate["first_rect"][pid] = [r.left, r.top, r.right, r.bottom]
            ve.place(h, (0, 0))
        return h

    def keeper():
        """背景執行緒：Viewer 視窗一出現就移到第二螢幕最底層（不啟用）；每 50 ms 看前景是不是 Viewer。"""
        while not vstate["stop"]:
            try:
                pid = vb._state(wd).get("pid")
            except Exception:  # noqa: BLE001 — 狀態檔正在被改寫
                pid = None
            if pid:
                if pid not in vstate["placed"]:
                    h = ve.on_desktop(DESKTOP, find_place, pid)
                    if h:
                        vstate["placed"][pid] = h
                fg = u32.GetForegroundWindow()
                p = wt.DWORD()
                u32.GetWindowThreadProcessId(fg, ctypes.byref(p))
                if p.value == pid and len(vstate["fg_hits"]) < 50:
                    vstate["fg_hits"].append({"t": round(time.time() - T0, 2), "pid": pid})
            time.sleep(0.05)
    threading.Thread(target=keeper, daemon=True).start()

    own_fg = []

    def watch():
        fg = u32.GetForegroundWindow()
        p = wt.DWORD()
        u32.GetWindowThreadProcessId(fg, ctypes.byref(p))
        if p.value == os.getpid() and len(own_fg) < 50:
            own_fg.append(round(time.time() - T0, 2))
        j = wd / "spine" / "character.json"
        m = j.stat().st_mtime_ns if j.exists() else 0
        if m != mt["last"]:
            mt["last"], mt["changes"] = m, mt["changes"] + 1
    mt = {"last": None, "changes": -1}

    def wait(cond, timeout=180.0, during=None):
        end = time.time() + timeout
        while time.time() < end:
            qapp.processEvents()
            watch()
            if during and win.job is not None:
                during()
            if cond():
                return True
            time.sleep(0.02)
        return False

    def pump(seconds):
        wait(lambda: False, seconds)

    def to_bottom(w):
        u32.SetWindowPos(int(w.winId()), 1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)  # HWND_BOTTOM，不移動、不改大小、不啟用

    def show(w):
        w.setAttribute(Qt.WA_ShowWithoutActivating)
        w.show()
        to_bottom(w)
        qapp.processEvents()

    def shot(w, name):
        qapp.processEvents()
        w.grab().save(str(shots / name))
        return f"screenshots/{label}/{name}"

    def vshot(name, seconds=0.5):
        if not vstate["h"]:
            return None, None
        frames = ve.on_desktop(DESKTOP, ve.capture, vstate["h"], seconds)
        Image.fromarray(frames[-1]).save(shots / name)
        return f"screenshots/{label}/{name}", frames

    # ---------- 對話框：不 exec（會搶焦點）；顯示在最底層、截圖、照計畫按鈕 ----------
    dlg_plan, dlg_seen = [], []

    def fake_exec(box):
        choice, name = dlg_plan.pop(0) if dlg_plan else (None, None)
        show(box)
        rec = {"title": box.windowTitle(), "text": box.text(), "buttons": [b.text() for b in box.buttons()]}
        if name:
            rec["screenshot"] = shot(box, name)
        btn = next((b for b in box.buttons() if b.text() == choice), None) or \
            next(b for b in box.buttons() if box.buttonRole(b) == QtWidgets.QMessageBox.RejectRole)
        rec["clicked"] = btn.text()
        btn.click()
        qapp.processEvents()
        dlg_seen.append(rec)
        return 0
    QtWidgets.QMessageBox.exec = fake_exec

    def patched_dialog(attr, value):
        orig = getattr(QtWidgets.QFileDialog, attr)
        setattr(QtWidgets.QFileDialog, attr, staticmethod(lambda *x, **k: value))
        return lambda: setattr(QtWidgets.QFileDialog, attr, orig)

    # ---------- 主視窗：記錄每個開始的工作、每個結果、進度回報 ----------
    jobs, progress_log, captured = [], [], {}

    def make_window():
        w = ui.MainWindow()
        w.automated = True
        w.setMinimumSize(1000, 700)
        w.resize(*WIN_SIZE)
        w.move(*WIN_POS)
        orig_start, orig_done, orig_prog = w._start, w._on_done, w._on_progress

        def start(kind, fn, after=None):
            ok = orig_start(kind, fn, after)
            if ok:
                jobs.append({"kind": kind, "t": round(time.time() - T0, 2)})
            return ok

        def done(result, after):
            if jobs:
                jobs[-1].update(end=round(time.time() - T0, 2), status=result.get("status"),
                                message=str(result.get("message", ""))[:300], affected=result.get("affected"))
            orig_done(result, after)

        def prog(stage, fraction, message, reused=False):
            orig_prog(stage, fraction, message, reused)
            progress_log.append({"t": round(time.time() - T0, 2), "stage": stage, "message": message, "reused": reused,
                                 "label": w.labelStatus.text()})
            if reused and "reused" not in captured:  # 不先 processEvents：排隊中的下一個階段會蓋掉這一刻的文字
                w.grab().save(str(shots / "progress_reused.png"))
                captured["reused"] = f"screenshots/{label}/progress_reused.png"
        w._start, w._on_done, w._on_progress = start, done, prog
        show(w)
        return w

    win = make_window()

    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)

    def step(item, name, fn):
        rec = {"item": item, "step": name, "start": datetime.now().isoformat(timespec="seconds")}
        t0, j0 = time.time(), len(jobs)
        try:
            rec.update(fn() or {})
            rec.setdefault("result", "PASS")
        except Exception as e:  # noqa: BLE001 — 記錄失敗、繼續下一步
            rec.update(result="FAIL", error=f"{type(e).__name__}: {e}", trace=traceback.format_exc()[-1500:])
            try:
                rec["screenshot_on_fail"] = shot(win, f"fail_{item}.png")
            except Exception:  # noqa: BLE001
                pass
        rec.update(seconds=round(time.time() - t0, 2), jobs=jobs[j0:])
        ev["steps"].append(rec)
        save()
        print(f"[{rec['result']}] {item} {name} ({rec['seconds']}s) {rec.get('error', '')}", flush=True)
        return rec

    def idle():
        return win.job is None and not win.debounce.isActive() and not win.followup

    def run_job(click, timeout=900, during=None):
        n0 = len(jobs)
        click()
        check(wait(lambda: len(jobs) > n0, 15), "工作沒有開始")
        check(wait(idle, timeout, during), "工作逾時")
        return win.labelResult.text()

    def history():
        h = wd / "spine" / "history"
        return sorted(p.name for p in h.iterdir()) if h.is_dir() else []

    def slide(key, value):
        """像美術拖滑桿：按下、移到 value、放開。"""
        s = win.sliders[key]
        s.setSliderDown(True)
        s.setValue(value)
        s.setSliderDown(False)

    def states():
        return {k: lab.text() for k, lab in win.state_labels.items()}

    def happy():
        win.comboAnim.setCurrentIndex(win.comboAnim.findData("happy"))

    def overrides():
        return json.loads((wd / "parts.json").read_text(encoding="utf-8")).get("motion_overrides", {})

    def mtimes():
        return {n: (wd / n).stat().st_mtime_ns for n in ("parts.json", "spine/character.json")}

    SKIP = ("history", "cache", ".staging", ".c2s.lock", ".viewer.lock")
    part = a.part

    # ===================== 各步驟 =====================
    def s_env():
        dlg = ui.EnvDialog(win)
        dlg.resize(1000, 640)
        show(dlg)
        rows = [{"name": dlg.tree.topLevelItem(i).text(0), "status": dlg.tree.topLevelItem(i).text(1),
                 "detail": dlg.tree.topLevelItem(i).text(2)[:200]} for i in range(dlg.tree.topLevelItemCount())]
        rec = {"rows": rows, "agent_text": dlg.labelAgent.text(), "screenshot": shot(dlg, "environment.png")}
        dlg.close()
        need = {r["name"]: r["status"] for r in rows}
        if a.mode == "no-tools":
            check(need.get("Java") != "通過" and need.get("Skeleton Viewer") != "通過", f"Java／Viewer 應該找不到：{need}")
            check(all(not PLAIN_BAD.search(r["detail"]) or r["name"] not in ("Java", "Skeleton Viewer") for r in rows),
                  "缺元件的說明含命令列文字")
        else:
            check(need.get("Java") == "通過" and need.get("Skeleton Viewer") == "通過", f"Java／Viewer 未就緒：{need}")
        return rec

    def s_open():
        undo = patched_dialog("getExistingDirectory", str(wd))
        try:
            win.btnOpen.click()
        finally:
            undo()
        stages = {k: m.text() for k, (m, _s) in win.stage_marks.items()}
        parts = [win.listParts.item(i).text() for i in range(win.listParts.count())]
        check(win.workdir and Path(win.workdir) == wd and parts, "專案沒有開啟")
        return {"stages": stages, "parts": parts, "anims": [k for k, b in win.anim_buttons.items() if b.isChecked()],
                "params": service.get_params(str(wd)), "screenshot": shot(win, "open_project.png")}

    def s_layers():
        win.btnShowLayers.setChecked(True)
        pump(0.3)
        r = {"layers": shot(win, "layer_preview.png")}
        names = [win.listParts.item(i).text() for i in range(win.listParts.count())]
        pick = part if part in names else names[len(names) // 2]
        win.listParts.setCurrentRow(names.index(pick))
        pump(0.3)
        r["highlight"] = shot(win, "layer_highlight.png")
        item = win.listParts.item(names.index(pick))
        item.setCheckState(Qt.Unchecked)
        pump(0.3)
        r["hidden"] = shot(win, "layer_hidden.png")
        hidden = sorted(win.hidden_parts)
        item.setCheckState(Qt.Checked)
        check(not win.preview._pix.isNull() and hidden == [pick], f"預覽是空的或隱藏清單不對：{hidden}")
        return {**r, "part": pick, "hidden_while_unchecked": hidden}

    def s_viewer():
        fg_before = u32.GetForegroundWindow()
        res = run_job(win.btnViewer.click, 180)
        st = vstatus()
        check(st["running"], f"Viewer 沒有開啟：{win.labelError.text()}")
        vstate["pid"] = st["pid"]
        check(wait(lambda: st["pid"] in vstate["placed"], 30), "找不到 Viewer 視窗")
        vstate["h"] = vstate["placed"][st["pid"]]
        pump(2.0)
        name, frames = vshot("viewer_opened.png", 2.0)
        fg = float(np.mean([ve.foreground(f).mean() for f in frames]))
        change = float(max(np.abs(frames[i].astype(int) - frames[0].astype(int)).mean() for i in range(1, len(frames))))
        r = wt.RECT()
        u32.GetWindowRect(vstate["h"], ctypes.byref(r))
        check(fg > 0.01 and change > 0.05, f"Viewer 畫面不符：前景 {fg:.3f}、變化 {change:.3f}")
        check(u32.GetForegroundWindow() != vstate["h"], "Viewer 成了前景視窗")
        return {"result_label": res, "pid": st["pid"], "foreground_ratio": round(fg, 4), "mean_change": round(change, 3),
                "viewer_rect_after_place": [r.left, r.top, r.right, r.bottom], "viewer_rect_first_seen": vstate["first_rect"].get(st["pid"]),
                "foreground_window_same": u32.GetForegroundWindow() == fg_before, "viewer_label": win.labelViewer.text(),
                "viewer_shot": name, "screenshot": shot(win, "viewer_status.png")}

    def s_batch():
        """四個滑桿改完先不動；按「套用」才一次重算、一次同步。"""
        happy()
        n0, h0, m0, ov0 = len(jobs), history(), mtimes(), overrides()
        before = happy_stats(wd / "spine" / "character.json")
        values = {"energy": 140, "hair": 160, "body": 70, "speed": 110}
        for k, v in values.items():
            slide(k, v)
            pump(0.4)
        pump(3.0)  # 停手 3 秒（自動同步沒勾）：不應有任何工作
        quiet = {"jobs_started": len(jobs) - n0, "history_added": len(history()) - len(h0), "files_changed": mtimes() != m0,
                 "overrides_changed": overrides() != ov0, "states": states(), "pending_label": win.labelPending.text()}
        pend = shot(win, "params_pending.png")
        check(quiet["jobs_started"] == 0 and not quiet["files_changed"] and quiet["history_added"] == 0,
              f"按套用前就開始工作：{quiet}")
        check(set(quiet["states"].values()) == {"尚未套用"}, f"狀態不是尚未套用：{quiet['states']}")
        seen = {}
        c0, t0 = mt["changes"], time.time()

        def during():
            el = re.search(r"\d+", win.labelElapsed.text() or "")
            if "processing" not in seen and el and int(el.group()) >= 3 and win.labelStatus.text() != "就緒":
                seen["processing"] = shot(win, "progress_processing.png")
                seen["states"] = states()
                seen["status_label"] = win.labelStatus.text()
                seen["elapsed_label"] = win.labelElapsed.text()
                seen["apply_enabled"] = win.btnApply.isEnabled()
                seen["cancel_enabled"] = win.btnCancel.isEnabled()
        res = run_job(win.btnApply.click, 900, during)
        secs = round(time.time() - t0, 2)
        after = happy_stats(wd / "spine" / "character.json")
        rec = {"values": values, "before_press": quiet, "pending_shot": pend, "during": seen, "result_label": res,
               "seconds": secs, "jobs_started": len(jobs) - n0, "history_added": len(history()) - len(h0),
               "character_json_changes": mt["changes"] - c0, "overrides_after": overrides(), "states_after": states(),
               "happy_peak_len_before": before, "happy_peak_len_after": after,
               "viewer_pid_same": vstatus()["pid"] == vstate["pid"],
               "applied_shot": shot(win, "params_applied.png")}
        pump(1.5)
        rec["viewer_shot"] = vshot("params_applied_viewer.png")[0]
        check(res == "成功", f"套用失敗：{res} {win.labelError.text()}")
        check(rec["jobs_started"] == 1 and rec["history_added"] == 1 and rec["character_json_changes"] == 1,
              f"工作 {rec['jobs_started']}、history +{rec['history_added']}、JSON 換了 {rec['character_json_changes']} 次")
        check(set(rec["states_after"].values()) == {"已套用"} and seen.get("states") and set(seen["states"].values()) == {"處理中"},
              f"狀態：處理中 {seen.get('states')}、之後 {rec['states_after']}")
        check(rec["overrides_after"].get("happy") == {"energy": 1.4, "hair": 1.6, "body": 0.7, "speed": 1.1}, rec["overrides_after"])
        check(rec["viewer_pid_same"], "Viewer pid 改變")
        return rec

    def s_reused():
        """只改速度：露出範圍沿用，進度區標出「沿用既有結果」。"""
        happy()
        n0 = len(jobs)
        p0 = len(progress_log)
        slide("speed", 100)
        t0 = time.time()
        res = run_job(win.btnApply.click, 600)
        secs = round(time.time() - t0, 2)
        log = progress_log[p0:]
        win.btnLog.setChecked(True)
        pump(0.3)
        log_shot = shot(win, "progress_log_reused.png")
        win.btnLog.setChecked(False)
        reused = [x["stage"] for x in log if x["reused"]]
        check(res == "成功" and "expose" in reused and len(jobs) - n0 == 1, f"{res} 沿用的階段 {reused}")
        return {"result_label": res, "seconds": secs, "reused_stages": reused, "progress": log,
                "label_shot": captured.get("reused"), "log_shot": log_shot, "elapsed_label": win.labelElapsed.text()}

    def s_discard():
        happy()
        applied = {k: s.value() for k, s in win.sliders.items()}
        n0 = len(jobs)
        slide("energy", 220)
        slide("hair", 30)
        pump(0.3)
        pend = shot(win, "discard_before.png")
        pending = dict(win.pending)
        win.btnDiscard.click()
        pump(1.0)
        now = {k: s.value() for k, s in win.sliders.items()}
        check(now == applied and not win.pending and len(jobs) == n0, f"放棄後 {now} ≠ {applied}，pending {win.pending}")
        return {"pending_before": {f"{m}.{k}": v for (m, k), v in pending.items()}, "sliders_after": now, "jobs_started": len(jobs) - n0,
                "before_shot": pend, "screenshot": shot(win, "discard_after.png")}

    def s_defaults():
        happy()
        n0, h0 = len(jobs), history()
        win.btnDefaults.click()
        pump(1.0)
        vals = {k: s.value() for k, s in win.sliders.items()}
        pend = {f"{m}.{k}": v for (m, k), v in win.pending.items()}
        sh = shot(win, "defaults_pending.png")
        check(set(vals.values()) == {100} and len(jobs) == n0, f"恢復預設後 {vals}，工作 {len(jobs) - n0}")
        res = run_job(win.btnApply.click, 900)
        ov = overrides()
        check(res == "成功" and not ov.get("happy") and len(jobs) - n0 == 1, f"{res} {ov}")
        return {"sliders": vals, "pending": pend, "jobs_started": len(jobs) - n0, "history_added": len(history()) - len(h0),
                "overrides_after": ov, "result_label": res, "pending_shot": sh, "screenshot": shot(win, "defaults_applied.png")}

    def s_failed():
        """另一個程序（模擬 CLI）正在用這個專案：套用失敗、狀態「失敗」、修改保留；它結束後按「重試」成功。"""
        happy()
        code = ("import sys, time\nsys.path.insert(0, sys.argv[3])\nfrom character_to_spine import project_lock\n"
                "with project_lock(sys.argv[1], '驗收：模擬另一個程序'):\n    print('locked', flush=True)\n    time.sleep(float(sys.argv[2]))\n")
        holder = subprocess.Popen([sys.executable, "-c", code, str(wd), "20", str(ROOT / "src")], stdout=subprocess.PIPE, text=True)
        check(holder.stdout.readline().strip() == "locked", "鎖沒有拿到")
        n0 = len(jobs)
        slide("energy", 130)
        res = run_job(win.btnApply.click, 120)
        failed = {"result_label": res, "states": states(), "error": win.labelError.text(), "pending": len(win.pending),
                  "retry_visible": win.btnRetry.isVisible(), "screenshot": shot(win, "params_failed.png")}
        holder.wait(60)  # 它自己睡完 20 秒就結束；不強制結束
        res2 = run_job(win.btnRetry.click, 900)
        ok = {"result_label": res2, "states": states(), "overrides": overrides(), "screenshot": shot(win, "params_retry_ok.png")}
        failed["technical_text"] = PLAIN_BAD.findall(failed["error"]) + re.findall(r"\S*\.lock", failed["error"])  # 照實記錄，不據此判 FAIL
        check(failed["states"].get("energy") == "失敗" and failed["pending"] == 1 and failed["retry_visible"], f"失敗狀態不對：{failed}")
        check(res2 == "成功" and ok["states"].get("energy") == "已套用" and ok["overrides"].get("happy", {}).get("energy") == 1.3, f"重試：{ok}")
        return {"failed": failed, "retry": ok, "jobs_started": len(jobs) - n0, "holder_exit": holder.returncode}

    def s_auto():
        happy()
        win.checkAuto.setChecked(True)
        n0, h0 = len(jobs), history()
        s = win.sliders["energy"]
        s.setSliderDown(True)
        drag = []
        for v in (110, 115, 120, 125):
            s.setValue(v)
            pump(0.6)
            drag.append({"value": v, "job": win.job is not None, "debounce": win.debounce.isActive(), "jobs": len(jobs) - n0})
        drag_shot = shot(win, "auto_dragging.png")
        t_rel = time.time()
        s.setSliderDown(False)
        check(wait(lambda: len(jobs) > n0, 10), "放開後沒有自動開始")
        delay = round(jobs[n0]["t"] - (t_rel - T0), 2)
        # 一個工作在 magician 約 6 秒：開始後 0.3 秒改頭髮（1.8 秒時計時到、工作還在跑 → 記一次後續），
        # 2.0 秒再改身體（3.5 秒時又到、工作仍在跑 → 仍只記一次）
        pump(0.3)
        slide("hair", 120)
        pump(1.7)
        mid1 = {"job_running": win.job is not None, "followup": win.followup, "jobs": len(jobs) - n0}
        slide("body", 90)
        pump(1.6)
        mid2 = {"job_running": win.job is not None, "followup": win.followup, "jobs": len(jobs) - n0}
        fshot = shot(win, "auto_followup_pending.png")
        check(wait(lambda: idle() and not win.pending, 1800), "自動同步沒有結束")
        ov = overrides().get("happy", {})
        win.checkAuto.setChecked(False)
        rec = {"drag": drag, "release_to_start_s": delay, "during_sync_1": mid1, "during_sync_2": mid2,
               "jobs_started": len(jobs) - n0, "history_added": len(history()) - len(h0), "overrides_after": ov,
               "drag_shot": drag_shot, "followup_shot": fshot, "screenshot": shot(win, "auto_done.png")}
        check(not any(d["job"] or d["debounce"] or d["jobs"] for d in drag), f"拖曳中開始了工作或計時：{drag}")
        check(1.3 <= delay <= 2.5, f"放開到開始 {delay} 秒")
        check(mid1["job_running"] and mid1["followup"] and mid1["jobs"] == 1 and mid2["jobs"] == 1, f"同步中又改：{mid1} {mid2}")
        check(rec["jobs_started"] == 2 and ov.get("energy") == 1.25 and ov.get("hair") == 1.2 and ov.get("body") == 0.9,
              f"工作 {rec['jobs_started']} 次、參數 {ov}")
        return rec

    def s_cancel():
        happy()
        before, p_before, h0 = sha_tree(wd, SKIP), service.get_params(str(wd)), history()
        sliders0 = {k: s.value() for k, s in win.sliders.items()}
        n0 = len(jobs)
        slide("energy", 175)
        info = {}

        def during():
            if "clicked" not in info and win.labelStatus.text().startswith("正在修復細節"):
                win.btnCancel.click()
                info.update(clicked=round(time.time() - T0, 2), status_label=win.labelStatus.text(),
                            screenshot_requested=shot(win, "cancel_requested.png"))
        res = run_job(win.btnApply.click, 900, during)
        after = sha_tree(wd, SKIP)
        diff = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
        rec = {"cancel": info, "result_label": res, "message": win.labelError.text(), "changed_files": diff,
               "files_compared": len(before), "params_same": service.get_params(str(wd)) == p_before,
               "sliders_after": {k: s.value() for k, s in win.sliders.items()}, "sliders_before": sliders0,
               "states": states(), "history_added": len(history()) - len(h0), "jobs_started": len(jobs) - n0,
               "viewer_pid_same": vstatus()["pid"] == vstate["pid"], "screenshot": shot(win, "cancel_done.png")}
        win.btnDiscard.click()  # 取消後滑桿留著沒套用的值：放棄它，後面的步驟從已套用的值開始
        rec["sliders_after_discard"] = {k: s.value() for k, s in win.sliders.items()}
        check(info.get("clicked"), "沒有在「正在修復細節」時按到取消")
        check(res == "已取消" and not diff and rec["params_same"] and rec["history_added"] == 0, f"{res} 改變的檔案 {diff}")
        return rec

    def s_check():
        res = run_job(win.btnCheck.click, 1800)
        text = win.labelError.text() if not win.labelError.isHidden() else win.statusBar().currentMessage()
        rec = {"result_label": res, "shown": text, "stage_mark": win.stage_marks["validate"][0].text(),
               "command_line_text": PLAIN_BAD.findall(text), "screenshot": shot(win, "quality_check.png")}
        win.btnLog.setChecked(True)
        pump(0.3)
        rec["log_shot"] = shot(win, "quality_check_log.png")
        win.btnLog.setChecked(False)
        check(res in ("成功", "失敗", "無法執行", "完成，但有提醒") and text and not rec["command_line_text"], f"{res} {rec['command_line_text']}")
        return rec

    def s_part():
        names = [win.listParts.item(i).text() for i in range(win.listParts.count())]
        pick = part if part in names else ("hat" if "hat" in names else "head")
        state = {"part": pick}
        edited = edited_layer(wd / "layers" / f"{pick}.png", work / f"{wd.name}_edits" / f"{pick}_小修.png")
        imgs, lay = wd / "spine" / "images", wd / "layers"
        state["before_images"], state["before_layers"] = sha_tree(imgs), sha_tree(lay)
        ev["_before_part"] = {"images": state["before_images"], "layers": state["before_layers"]}
        p0 = pink_px(vshot("replace_before_viewer.png")[1][-1])
        win.listParts.setCurrentRow(names.index(pick))
        dlg_plan[:] = [("一併更新相鄰部件", "replace_neighbours_prompt.png")]
        d0, n0 = len(dlg_seen), len(jobs)
        undo = patched_dialog("getOpenFileName", (edited, "PNG (*.png)"))
        try:
            res = run_job(win.btnPart.click, 2400)
            check(wait(idle, 2400), "相鄰部件更新逾時")
        finally:
            undo()
        after_i, after_l = sha_tree(imgs), sha_tree(lay)
        pump(1.5)
        vname, frames = vshot("replace_part_viewer.png", 1.0)
        p1 = pink_px(frames[-1])
        rec = {"part": pick, "edited_png": edited, "jobs": jobs[n0:], "dialogs": dlg_seen[d0:], "result_label": res,
               "images_changed": sorted(k for k in after_i if after_i[k] != state["before_images"].get(k)),
               "layers_changed": sorted(k for k in after_l if after_l[k] != state["before_layers"].get(k)),
               "pink_px_viewer_before": p0, "pink_px_viewer_after": p1, "viewer_shot": vname,
               "viewer_pid_same": vstatus()["pid"] == vstate["pid"], "screenshot": shot(win, "replace_part.png")}
        win.btnShowLayers.setChecked(True)
        pump(0.3)
        rec["layers_shot"] = shot(win, "replace_part_layers.png")
        ev["_restores"] = max(1, sum(j.get("status") in ("ok", "warning") for j in rec["jobs"]))  # 每次成功的替換各還原一次
        prompt = [d for d in rec["dialogs"] if d["title"] == "相鄰部件"]
        check(rec["jobs"] and rec["jobs"][0].get("status") in ("ok", "warning"), f"替換失敗：{rec['jobs'][:1]} {win.labelError.text()}")
        check(f"{pick}.png" in rec["images_changed"] and p1 > p0 + 500, f"Viewer 沒有換上新圖（洋紅 {p0} → {p1}）")
        check(prompt and len(rec["jobs"]) == 2 and rec["jobs"][1].get("status") in ("ok", "warning"),
              f"相鄰部件提示 {prompt}、工作 {rec['jobs']}")
        return rec

    def s_restore():
        bi, bl = ev["_before_part"]["images"], ev["_before_part"]["layers"]
        rows = []
        for i in range(1, ev.get("_restores", 1) + 1):
            res = run_job(win.btnRestore.click, 300)
            pump(1.5)
            vname, frames = vshot(f"restore_{i}_viewer.png", 1.0)
            rows.append({"result_label": res, "message": win.statusBar().currentMessage() or win.labelError.text(),
                         "images_back": sha_tree(wd / "spine" / "images") == bi, "layers_back": sha_tree(wd / "layers") == bl,
                         "pink_px_viewer": pink_px(frames[-1]), "viewer_shot": vname, "screenshot": shot(win, f"restore_{i}.png")})
        win.btnShowLayers.setChecked(True)
        pump(0.3)
        rows[-1]["layers_shot"] = shot(win, "restore_layers.png")
        last = rows[-1]
        check(all(r["result_label"].startswith("成功") for r in rows) and last["images_back"] and last["layers_back"],
              f"兩次還原後貼圖／圖層沒回到補圖前：{rows}")
        return {"restores": rows}

    def s_export():
        dest = work / "export" / label / "含 中文 空白"
        shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir(parents=True)
        dlg_plan[:] = [("關閉", "export_done_dialog.png")]
        d0 = len(dlg_seen)
        undo = patched_dialog("getExistingDirectory", str(dest))
        try:
            res = run_job(win.btnExport.click, 600)
        finally:
            undo()
        root = dest / wd.name
        files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
        size = sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
        ver = json.loads((root / "spine" / "character.json").read_text(encoding="utf-8"))["skeleton"].get("spine")
        extra = [f for f in files if re.search(r"history|viewer_state|incremental|expose/|cache|\.lock|parts\.json|metadata|rig\.json", f)]
        tops = sorted({f.split("/")[0] for f in files})
        rec = {"path": str(root), "spine_version": ver, "files": len(files), "bytes": size, "top_level": tops,
               "unexpected": extra, "dialogs": dlg_seen[d0:], "result_label": res, "screenshot": shot(win, "export.png"),
               "file_list": files}
        check(res == "成功" and ver == "3.8.99" and "spine/character.atlas" in files and not extra, f"{res} {ver} {extra}")
        return rec

    def s_provider():
        dlg = ui.ProviderDialog(win, win.agent_info)
        dlg.resize(640, 420)
        show(dlg)
        r = {"initial": shot(dlg, "provider_settings.png"), "status_text": {k: lab.text() for k, lab in dlg.status.items()}}
        t0 = time.time()
        dlg.btnRecheck.click()
        r["recheck_seconds"] = round(time.time() - t0, 2)
        r["after_recheck"] = {k: lab.text() for k, lab in dlg.status.items()}
        r["choices"] = [dlg.comboProvider.itemText(i) for i in range(dlg.comboProvider.count())]
        dlg.comboProvider.setCurrentIndex(dlg.comboProvider.findData("claude"))
        dlg.spinTimeout.setValue(300)
        dlg.spinRetries.setValue(2)
        dlg.comboModel.setEditText("bad model!")
        dlg.accept()  # 不合法的模型名稱：不儲存、留在對話框並顯示原因
        r["invalid_model_error"] = dlg.labelSaveError.text()
        r["invalid_shot"] = shot(dlg, "provider_invalid_model.png")
        r["saved_after_invalid"] = service.provider_settings()
        dlg.comboModel.setEditText("sonnet")
        r["edit_shot"] = shot(dlg, "provider_edit.png")
        dlg.accept()
        r["saved"] = service.provider_settings()
        win.ai = service.provider_settings()
        win._set_agent(dlg.found())
        dlg2 = ui.ProviderDialog(win, win.agent_info)
        dlg2.resize(640, 420)
        show(dlg2)
        r["reopened"] = {"provider": dlg2.comboProvider.currentData(), "timeout": dlg2.spinTimeout.value(),
                         "retries": dlg2.spinRetries.value(), "model": dlg2.comboModel.currentText(), "screenshot": shot(dlg2, "provider_reopened.png")}
        r["config_file"] = json.loads(Path(os.environ["C2S_ASSISTANT_CONFIG"]).read_text(encoding="utf-8")).get("ai")
        dlg2.comboProvider.setCurrentIndex(dlg2.comboProvider.findData("auto"))
        dlg2.spinTimeout.setValue(600)
        dlg2.spinRetries.setValue(1)
        dlg2.comboModel.setEditText("")
        dlg2.accept()
        win.ai = service.provider_settings()
        win._set_agent(dlg2.found())
        r["reset_to"] = service.provider_settings()
        check(r["invalid_model_error"] and r["saved_after_invalid"]["model"] != "bad model!", "不合法的模型名稱被存下")
        check(r["saved"] == {"provider": "claude", "timeout": 300, "retries": 2, "model": "sonnet"}, r["saved"])
        check(r["reopened"]["provider"] == "claude" and r["reopened"]["model"] == "sonnet", r["reopened"])
        return r

    def bare_image(name):
        """合成角色圖（彩色色塊；只有圖，沒有部件設定檔）。"""
        import synthetic
        tmp = work / f"合成_{label}"
        shutil.rmtree(tmp, ignore_errors=True)
        img, _ = synthetic.make("synth_a", tmp)
        only = work / f"新圖片_{label}" / f"{name}.png"
        only.parent.mkdir(exist_ok=True)
        shutil.copyfile(img, only)
        for f in only.parent.glob("*.parts.json"):
            f.unlink()
        return only

    def s_consent():
        """新圖片要交給 AI 前先問；按「不同意」：不呼叫任何 AI、不記同意。make_parts 換成記錄器，保證不會送出。"""
        check(wait(lambda: win.agent_info is not None, 120), "Agent 偵測沒有完成")
        usable = ui._usable(win.agent_info, win.ai["provider"])
        if not usable:
            return {"result": "BLOCKED", "reason": "這台電腦偵測不到可用的 Claude Code／Codex，同意對話框不會出現", "agent_info": win.agent_info}
        calls = []
        orig = agent.make_parts
        agent.make_parts = lambda *x, **k: calls.append(1) or {"status": "FAIL", "message": "驗收：不應呼叫"}
        img = bare_image("新角色")
        win.out_root = str(work / f"新專案_{label}")
        undo = patched_dialog("getOpenFileName", (str(img), ""))
        try:
            win.btnImport.click()
            pump(0.5)
            r = {"import_shot": shot(win, "import_image.png")}
            dlg_plan[:] = [("不同意", "consent_dialog.png")]
            d0 = len(dlg_seen)
            res = run_job(win.btnGenerate.click, 120)
        finally:
            undo()
            agent.make_parts = orig
        cfg = json.loads(Path(os.environ["C2S_ASSISTANT_CONFIG"]).read_text(encoding="utf-8"))
        r.update(usable=usable, dialogs=dlg_seen[d0:], result_label=res, error=win.labelError.text(), agent_calls=len(calls),
                 consent_saved=cfg.get("image_consent"), screenshot=shot(win, "consent_declined.png"))
        check(r["dialogs"] and r["dialogs"][0]["title"] == "把圖片交給 AI 分析" and r["dialogs"][0]["clicked"] == "不同意",
              f"沒有出現同意對話框：{r['dialogs']}")
        check(not calls and not r["consent_saved"] and res == "已取消", f"呼叫 {len(calls)} 次、同意 {r['consent_saved']}、{res}")
        return r

    def s_no_agent():
        img = bare_image("沒有AI的新角色")
        win.out_root = str(work / f"新專案_{label}")
        undo = patched_dialog("getOpenFileName", (str(img), ""))
        try:
            win.btnImport.click()
            pump(0.5)
            res = run_job(win.btnGenerate.click, 120)
        finally:
            undo()
        text = win.labelError.text()
        check(not win.labelError.isHidden() and "AI 設定" in text and not PLAIN_BAD.search(text), f"{res} {text}")
        return {"result_label": res, "error_text": text, "screenshot": shot(win, "no_agent_new_image.png")}

    def s_no_ai_state():
        check(wait(lambda: win.agent_info is not None, 120), "Agent 偵測沒有完成")
        dlg = ui.ProviderDialog(win, win.agent_info)
        dlg.resize(640, 420)
        show(dlg)
        r = {"provider_status": {k: lab.text() for k, lab in dlg.status.items()}, "provider_shot": shot(dlg, "provider_no_ai.png"),
             "prompt_hint": win.labelPromptHint.text(), "prompt_enabled": win.editPrompt.isEnabled(),
             "reanalyze_enabled": win.btnReanalyze.isEnabled(), "agent_info": win.agent_info,
             "screenshot": shot(win, "no_ai_main.png")}
        dlg.close()
        check(not ui._usable(win.agent_info) and not r["prompt_enabled"] and not r["reanalyze_enabled"], f"仍偵測到 AI：{r}")
        return r

    def s_tune_quick():
        """沒有 AI（或沒有 Viewer）時照樣調參數：速度 90% 套用。"""
        happy()
        n0 = len(jobs)
        slide("speed", 90 if win.sliders["speed"].value() != 90 else 100)
        res = run_job(win.btnApply.click, 900)
        rec = {"result_label": res, "error": win.labelError.text(), "overrides": overrides(), "states": states(),
               "jobs_started": len(jobs) - n0, "screenshot": shot(win, "tune.png")}
        if vstate["h"]:
            pump(1.5)
            rec["viewer_shot"] = vshot("tune_viewer.png")[0]
        if a.mode == "no-tools":
            check(res in ("無法執行", "失敗") and not PLAIN_BAD.search(rec["error"]), f"{res} {rec['error']}")
        else:
            check(res == "成功", f"{res} {rec['error']}")
        return rec

    def s_viewer_blocked():
        res = run_job(win.btnViewer.click, 120)
        text = win.labelError.text()
        rec = {"result_label": res, "error_text": text, "command_line_text": PLAIN_BAD.findall(text),
               "screenshot": shot(win, "viewer_blocked.png")}
        check(res == "無法執行" and not vstatus()["running"], f"{res} {text}")
        check(not rec["command_line_text"], f"主畫面出現命令列文字：{rec['command_line_text']}")
        return rec

    def s_generate():
        import synthetic
        src_dir = work / "generate_src"
        shutil.rmtree(src_dir, ignore_errors=True)
        img, _ = synthetic.make("synth_a", src_dir)
        win.out_root = str(wd.parent)
        undo = patched_dialog("getOpenFileName", (str(img), ""))
        try:
            win.btnImport.click()
        finally:
            undo()
        pump(0.5)
        check(win.workdir and Path(win.workdir) == wd, f"新專案位置 {win.workdir}")
        r = {"import_shot": shot(win, "generate_import.png")}
        seen = {}

        def during():
            el = re.search(r"\d+", win.labelElapsed.text() or "")
            if "progress" not in seen and el and int(el.group()) >= 15:
                seen.update(progress=shot(win, "generate_progress.png"), label=win.labelStatus.text())
        t0 = time.time()
        res = run_job(win.btnGenerate.click, 2400, during)
        st = vstatus()
        r.update(result_label=res, seconds=round(time.time() - t0, 1), during=seen, viewer_running=st["running"],
                 message=win.labelError.text() if not win.labelError.isHidden() else win.statusBar().currentMessage(),
                 stages={k: m.text() for k, (m, _s) in win.stage_marks.items()}, screenshot=shot(win, "generate_done.png"))
        if st["running"]:
            vstate["pid"] = st["pid"]
            if wait(lambda: st["pid"] in vstate["placed"], 30):
                vstate["h"] = vstate["placed"][st["pid"]]
                pump(2.0)
                r["viewer_shot"] = vshot("generate_viewer.png", 1.0)[0]
        check((wd / "spine" / "character.json").is_file() and st["running"], f"{res} {r['message']}")
        return r

    def s_close():
        pid = vstate["pid"]
        r = service.viewer_close(str(wd)) if pid else {"status": "skipped"}
        ve.end_viewers(job)  # viewer_close 只關使用者桌面上的 Viewer；隔離桌面的由 Job Object 結束
        pump(1.5)
        left = bool(pid) and alive(pid)
        now = sha_tree(src, skip=("history", "cache", ".staging")) if src_hash is not None else None
        changed = sorted(k for k in set(now or {}) | set(src_hash or {}) if (now or {}).get(k) != (src_hash or {}).get(k))
        refs = protected_refs(wd)
        # 來源角色同時被另一個代理重建（不是本腳本寫的）：來源雜湊只照實記錄改了哪些檔與修改時間，隔離改以複本內沒有任何指回來源的路徑判定
        src_changes = {k: datetime.fromtimestamp((src / k).stat().st_mtime).isoformat(timespec="seconds") if (src / k).exists() else "deleted"
                       for k in changed}
        check(not left and not refs, f"Viewer 殘留 {left}、受保護路徑 {refs}")
        return {"viewer_close": r.get("status"), "viewer_close_message": r.get("message"), "viewer_left": left,
                "src_unchanged": not changed if src_hash is not None else None, "src_changed_files": src_changes,
                "run_window": [ev["started"], datetime.now().isoformat(timespec="seconds")],
                "protected_refs": refs, "viewer_foreground_hits": vstate["fg_hits"], "assistant_foreground_hits": own_fg}

    full = [("G01", "環境設定（Java／Viewer 就緒）", s_env, a.globals), ("U01", "開啟既有專案", s_open, True),
            ("U02", "分層預覽", s_layers, True), ("U03", "開啟 Viewer（背景）", s_viewer, True),
            ("U04", "四個滑桿＋套用一次", s_batch, True), ("U09", "進度區：沿用既有結果", s_reused, True),
            ("U06", "放棄修改", s_discard, True), ("U07", "恢復預設", s_defaults, True), ("U05", "狀態：失敗與重試", s_failed, True),
            ("U08", "自動同步", s_auto, True), ("U10", "取消並還原", s_cancel, True), ("U12", "品質檢查", s_check, True),
            ("U11", "局部補圖＋相鄰部件", s_part, True), ("U13", "版本還原", s_restore, True), ("U14", "匯出", s_export, True),
            ("G02", "AI 設定頁", s_provider, a.globals), ("G03", "送圖同意（不同意）", s_consent, a.globals)]
    plans = {"full": [(i, n, f) for i, n, f, on in full if on],
             "no-ai": [("G05", "沒有 AI：狀態", s_no_ai_state), ("G05", "沒有 AI：開啟專案", s_open), ("G05", "沒有 AI：分層預覽", s_layers),
                       ("G05", "沒有 AI：開啟 Viewer", s_viewer), ("G05", "沒有 AI：調參數", s_tune_quick),
                       ("G05", "沒有 AI：匯出", s_export), ("G05", "沒有 AI：新圖片的說明", s_no_agent)],
             "generate": [("G06", "匯入新圖片並一鍵生成", s_generate)],
             "no-tools": [("G04", "缺 Java／Viewer：環境設定", s_env), ("G04", "缺 Java／Viewer：開啟專案", s_open),
                          ("G04", "缺 Java／Viewer：開啟 Viewer", s_viewer_blocked), ("G04", "缺 Java／Viewer：調參數", s_tune_quick)]}
    for item, name, fn in plans[a.mode]:
        if item in ("U04", "U05", "U06", "U07", "U08", "U09", "U10", "U11", "U13") and not vstate["h"]:
            ev["steps"].append({"item": item, "step": name, "result": "BLOCKED", "error": "Viewer 沒有開啟，略過"})
            continue
        step(item, name, fn)
    step("U15", "關閉 Viewer 並核對", s_close)
    vstate["stop"] = True
    ev.pop("_before_part", None)
    ev.pop("_restores", None)
    ev.update(finished=datetime.now().isoformat(timespec="seconds"), all_jobs=jobs, dialogs=dlg_seen,
              log=win.textLog.toPlainText().splitlines()[-400:], summary={f"{r['item']} {r['step']}": r["result"] for r in ev["steps"]})
    save()
    win.close()
    return 0 if all(r["result"] == "PASS" for r in ev["steps"]) else 1


def summarize():
    """runs/*.json → acceptance.json／acceptance.md：每個情境每一步一列。"""
    def shots(v):
        if isinstance(v, str):
            return {v} if v.startswith("screenshots/") else set()
        items = v.values() if isinstance(v, dict) else v if isinstance(v, list) else ()
        return set().union(*map(shots, items)) if items else set()
    rows = []
    for f in sorted((OUT / "runs").glob("*.json")):
        run = json.loads(f.read_text(encoding="utf-8"))
        for s in run["steps"]:
            files = sorted(shots({k: v for k, v in s.items() if k != "jobs"}))
            rows.append({"item": s["item"], "run": run["label"], "step": s["step"], "status": s["result"],
                         "reason": "" if s["result"] == "PASS" else s.get("error") or s.get("reason") or "",
                         "evidence": [f"runs/{f.name}", *files],
                         "seconds": s.get("seconds")})
    (OUT / "acceptance.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    counts = {s: sum(r["status"] == s for r in rows) for s in ("PASS", "FAIL", "BLOCKED", "NOT_TESTED")}
    lines = ["| 項目 | 情境 | 步驟 | 結果 | 原因 | 證據 |", "|---|---|---|---|---|---|"]
    for r in rows:
        ev_links = "<br>".join(f"[{Path(e).name}]({e})" for e in r["evidence"])
        lines.append(f"| {r['item']} | {r['run']} | {r['step']} | {r['status']} | {r['reason'].replace('|', '／')[:300]} | {ev_links} |")
    table = "\n".join(lines)
    # acceptance.md：標記以上是人寫的發現與說明（保留），以下每次重新產生
    md, mark = OUT / "acceptance.md", "<!-- 以下由 assistant_evidence.py --summarize 產生 -->"
    head = md.read_text(encoding="utf-8").split(mark)[0] if md.exists() else "# v1.5.1 Assistant 真實視窗驗收\n\n"
    md.write_text(f"{head}{mark}\n\n## 逐列結果\n\n結果：PASS {counts['PASS']}、FAIL {counts['FAIL']}、BLOCKED {counts['BLOCKED']}、"
                  f"NOT_TESTED {counts['NOT_TESTED']}（共 {len(rows)} 列）\n\n{table}\n", encoding="utf-8")
    print(counts)
    return 0


if __name__ == "__main__":
    sys.exit(main())
