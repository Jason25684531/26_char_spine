"""v1.5.1 Assistant 真實流程驗收：同一行程建立真的 MainWindow（真的 service、viewer_bridge、官方 Skeleton Viewer 3.8.99），
以程式操作控制項，每一步存 Assistant 視窗（QWidget.grab）與 Viewer 視窗（PrintWindow）畫面，結果寫進 evidence.json。

用法：python scripts/release/assistant_evidence.py --src <角色工作目錄> --work <複本位置> [--out output/v1.5.1/evidence]
只操作 --work 內的複本；--src 不會被寫入（結束時核對雜湊）。Viewer 以不啟用、最底層方式開在第二螢幕，不搶焦點。
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts" / "release"), str(ROOT / "tests")]
os.environ["C2S_VIEWER_BACKGROUND"] = "1"
JAVA = r"C:\Program Files\Eclipse Adoptium\jdk-17.0.21.10002-hotspot\bin\javaw.exe"
FALLBACK_JAR = r"C:\Software\spine\skeletonViewer-3.8.99\skeletonViewer-3.8.99.jar"

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

import viewer_evidence as ve  # noqa: E402  （設定 DPI awareness，要在 Qt 之前）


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


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", default=str(ROOT / "output" / "v1.5.1" / "evidence"))
    ap.add_argument("--syncs", type=int, default=10, help="步驟 6 連續同步次數（慢的角色可縮短，次數會寫進證據）")
    a = ap.parse_args(argv)
    src, work, out = Path(a.src).resolve(), Path(a.work).resolve(), Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("C2S_ASSISTANT_CONFIG", str(work / "assistant.json"))
    if Path(JAVA).is_file():
        os.environ.setdefault("C2S_JAVA", JAVA)
    src_hash = sha_tree(src)
    wd = work / src.name
    shutil.rmtree(wd, ignore_errors=True)
    # 複本不帶來源的 Viewer 狀態（pid 屬於來源的 Viewer）與鎖
    shutil.copytree(src, wd, ignore=shutil.ignore_patterns("viewer_state.json", ".c2s.lock", "history", ".staging"))

    from PySide6 import QtCore, QtWidgets
    from PySide6.QtCore import Qt
    from character_to_spine.doctor import shared_runtime
    from character_to_spine import spine38_runtime
    from character_to_spine_assistant import agent, app as ui, service

    qapp = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    qapp.setStyle("Fusion")
    qapp.setStyleSheet(ui.QSS)
    ev = {"src": str(src), "work": str(wd), "started": datetime.now().isoformat(timespec="seconds"), "syncs": a.syncs, "steps": []}

    def save():
        (out / "evidence.json").write_text(json.dumps(ev, ensure_ascii=False, indent=1), encoding="utf-8")

    def wait(cond, timeout=180.0):
        end = time.time() + timeout
        while time.time() < end:
            qapp.processEvents()
            if cond():
                return True
            time.sleep(0.02)
        return False

    def shot(widget, name):
        qapp.processEvents()
        widget.grab().save(str(out / name))
        return name

    def show(widget):
        widget.setAttribute(Qt.WA_ShowWithoutActivating)
        widget.show()
        qapp.processEvents()

    state = {"pid": None, "h": None}

    def viewer_frames(seconds=2.0, name=None):
        frames = ve.capture(state["h"], seconds)
        if name:
            Image.fromarray(frames[-1]).save(out / name)
        return frames

    def step(name, fn):
        rec = {"step": name, "start": datetime.now().isoformat(timespec="seconds")}
        t0 = time.time()
        try:
            rec.update(fn())
            rec.setdefault("result", "PASS")
        except Exception as e:  # noqa: BLE001 — 記錄失敗、繼續下一步
            rec.update(result="FAIL", error=f"{type(e).__name__}: {e}", trace=traceback.format_exc()[-1500:])
        rec.update(end=datetime.now().isoformat(timespec="seconds"), seconds=round(time.time() - t0, 2))
        ev["steps"].append(rec)
        save()
        print(f"[{rec['result']}] {name} ({rec['seconds']}s) {rec.get('error', '')}", flush=True)
        return rec

    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)

    timing = []  # 每次 apply_params／replace_part 的分段耗時（包住 service 模組上的同一批函式，流程不變）

    def timed(name, fn):
        def run(*a, **k):
            t0 = time.time()
            try:
                return fn(*a, **k)
            finally:
                timing.append((name, round(time.time() - t0, 2)))
        return run
    inc = service.incremental  # apply_params 的階段由 incremental 呼叫（v1.5.1）
    for owner, fn_name, label in ((inc, "build_animations", "animate"), (inc.exposure, "expose", "expose"),
                                  (inc.spine_exporter, "export", "export"), (service, "export", "export"), (service, "_sync", "sync"),
                                  (service, "prepare", "prepare")):
        setattr(owner, fn_name, timed(label, getattr(owner, fn_name)))

    def take_timing():
        out_t = {}
        for n, t in timing:
            out_t[n] = round(out_t.get(n, 0) + t, 2)
        timing.clear()
        return out_t

    win = ui.MainWindow()
    win.resize(1300, 860)
    win.move(-1330, 1050)
    show(win)

    def run_job(click, timeout=300):
        click()
        check(wait(lambda: win.job is not None or win.pending or win.debounce.isActive(), 10), "工作沒有開始")
        check(wait(lambda: win.job is None and not win.pending and not win.debounce.isActive(), timeout), "工作逾時")
        if not win.labelError.isHidden():  # 失敗時把畫面上的原因與下一步記進證據
            state.setdefault("errors", []).append(win.labelError.text())
        return win.labelResult.text()

    # 1 環境
    def s_env():
        jar = shared_runtime().parent / "viewer" / spine38_runtime.VIEWER_JAR
        rec = {"jar": str(jar)}
        dlg = ui.EnvDialog(win)
        dlg.resize(900, 600)
        show(dlg)
        if jar.is_file():
            rec["install"] = "共用位置已有 Viewer jar，略過下載"
        else:
            dlg.btnInstall.click()
            wait(lambda: dlg._job is None, 600)
            rec["install"] = dlg.labelInstall.text()
            if not jar.is_file():
                r = service.set_tool_paths(viewer_jar=FALLBACK_JAR)
                rec["fallback"] = f"下載失敗，改用 set_tool_paths 指到 {FALLBACK_JAR}：{r['status']}"
                dlg.refresh()
        rows = [{"name": dlg.tree.topLevelItem(i).text(0), "status": dlg.tree.topLevelItem(i).text(1)}
                for i in range(dlg.tree.topLevelItemCount())]
        rec.update(rows=rows, screenshot=shot(dlg, "environment.png"))
        dlg.close()
        need = {r["name"]: r["status"] for r in rows}
        check(need.get("Java") == "通過" and need.get("Skeleton Viewer") == "通過", f"Java／Viewer 未就緒：{need}")
        return rec

    # 2 開啟既有角色
    def s_open():
        win.open_project(str(wd))
        stages = {k: m.text() for k, (m, _s) in win.stage_marks.items()}
        parts = [win.listParts.item(i).text() for i in range(win.listParts.count())]
        anims = [k for k, b in win.anim_buttons.items() if b.isChecked()]
        check(win.workdir and parts and "happy" in anims, "專案沒有開啟")
        return {"stages": stages, "parts": parts, "anims": anims, "screenshot": shot(win, "main_window.png")}

    # 3 開啟 Viewer
    def s_viewer():
        res = run_job(win.btnViewer.click, 120)
        st = service.viewer_status(str(wd))
        check(st["running"], f"Viewer 沒有開啟：{win.labelError.text()}")
        state["pid"] = st["pid"]
        state["h"] = ve.window(st["pid"], 30)
        check(state["h"], "找不到 Viewer 視窗")
        ve.place(state["h"])
        time.sleep(2.0)
        frames = viewer_frames(2.0, "generate_done_viewer.png")
        fg = float(np.mean([ve.foreground(f).mean() for f in frames]))
        change = float(max(np.abs(frames[i].astype(int) - frames[0].astype(int)).mean() for i in range(1, len(frames))))
        white = any(ve.white_block(f) for f in frames)
        check(fg > 0.01 and change > 0.05 and not white, f"畫面不符：前景 {fg:.3f}、變化 {change:.3f}、白塊 {white}")
        return {"result_label": res, "pid": st["pid"], "frames": len(frames), "foreground_ratio": round(fg, 4),
                "mean_change": round(change, 3), "white_block": white, "viewer_label": win.labelViewer.text(),
                "screenshot": shot(win, "viewer_status.png")}

    def slider(key, value):
        win.comboAnim.setCurrentIndex(win.comboAnim.findData("happy"))
        s = win.sliders[key]
        take_timing()
        t0 = time.time()

        def go():
            s.setSliderDown(True)
            s.setValue(value)
            s.setSliderDown(False)  # 發出 sliderReleased → debounce → set_param → apply_params
        res = run_job(go)
        ov = json.loads((wd / "parts.json").read_text(encoding="utf-8")).get("motion_overrides", {})
        st = service.viewer_status(str(wd))
        return res, ov, st, round(time.time() - t0, 2)

    # 4 幅度 100 → 150
    def s_energy():
        before = happy_stats(wd / "spine" / "character.json")
        res, ov, st, secs = slider("energy", 150)
        after = happy_stats(wd / "spine" / "character.json")
        sh = shot(win, "params_sliders.png")
        time.sleep(1.5)
        viewer_frames(0.3, "params_synced_viewer.png")
        check(res == "成功" and ov.get("happy", {}).get("energy") == 1.5, f"{res} {ov}")
        check(after[0] > before[0], f"峰值沒有變大 {before} → {after}")
        check(st["pid"] == state["pid"], f"pid 改變 {state['pid']} → {st['pid']}")
        return {"peak_before": before[0], "peak_after": after[0], "pid": st["pid"], "sync_seconds": secs, "stages": take_timing(),
                "labels": [win.labelSync.text(), win.labelReload.text(), win.statusBar().currentMessage()], "screenshot": sh}

    # 5 速度 200%
    def s_speed():
        before = happy_stats(wd / "spine" / "character.json")
        res, ov, st, secs = slider("speed", 200)
        after = happy_stats(wd / "spine" / "character.json")
        check(res == "成功" and abs(after[1] - before[1] / 2) < 0.02, f"長度 {before[1]} → {after[1]}")
        check(st["pid"] == state["pid"], "pid 改變")
        return {"length_before": before[1], "length_after": after[1], "pid": st["pid"], "sync_seconds": secs,
                "stages": take_timing(), "speed_note": win.labelSpeedNote.text(), "screenshot": shot(win, "speed_note.png")}

    # 6 連續同步
    def s_many():
        rows = []
        for i in range(a.syncs):
            key, val = ("energy", 120 + 10 * i) if i % 2 == 0 else ("hair", 60 + 20 * i)
            res, ov, st, secs = slider(key, val)
            ok = res == "成功" and st["pid"] == state["pid"] and published_consistent(wd)
            rows.append({"i": i + 1, "param": key, "value": val, "result": res, "pid": st["pid"], "seconds": secs, "stages": take_timing(),
                         "consistent": ok, "error": None if ok else (state.get("errors") or [""])[-1]})
        state["rows"] = rows
        check(all(r["consistent"] for r in rows), f"{sum(not r['consistent'] for r in rows)} 次同步失敗或不一致：{rows}")
        return {"syncs": rows, "mean_seconds": round(float(np.mean([r["seconds"] for r in rows])), 2)}

    # 7 局部補圖（洋紅色）
    def s_part():
        imgs = wd / "spine" / "images"
        sizes = {p.stem: Image.open(p).size[0] * Image.open(p).size[1] for p in imgs.glob("*.png")}
        part = max(sizes, key=sizes.get)
        layer = Image.open(wd / "layers" / f"{part}.png").convert("RGBA")
        arr = np.array(layer)
        arr[..., :3] = np.where(arr[..., 3:] > 0, [255, 0, 255], arr[..., :3])
        tint = work / "補圖 素材" / f"{part}.png"
        tint.parent.mkdir(exist_ok=True)
        Image.fromarray(arr.astype(np.uint8), "RGBA").save(tint)
        before = sha_tree(imgs)
        state["before_part"] = before
        state["frame_before_part"] = color_px(viewer_frames(0.3)[-1], (255, 0, 255))
        items = [win.listParts.item(i).text() for i in range(win.listParts.count())]
        win.listParts.setCurrentRow(items.index(part))
        orig = QtWidgets.QFileDialog.getOpenFileName
        QtWidgets.QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (str(tint), "PNG (*.png)"))
        try:
            res = run_job(win.btnPart.click)
        finally:
            QtWidgets.QFileDialog.getOpenFileName = orig
        after = sha_tree(imgs)
        changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
        time.sleep(1.5)
        px = color_px(viewer_frames(0.5, "replace_part_viewer.png")[-1], (255, 0, 255))
        st = service.viewer_status(str(wd))
        # 核心 prepare --replace 重算露出範圍：相鄰、被它遮住的部件補圖圈也可能改變 → 照實記錄，不據此判 FAIL
        check(res == "成功" and f"{part}.png" in changed, f"{res} 改變的檔案：{changed} {state.get('errors', [''])[-1:]}")
        check(px > 500 and st["pid"] == state["pid"], f"Viewer 洋紅像素 {px}、pid {st['pid']}")
        return {"part": part, "changed": changed, "other_parts_changed": [c for c in changed if c != f"{part}.png"],
                "magenta_px_before": state["frame_before_part"], "magenta_px_after": px, "stages": take_timing(),
                "pid": st["pid"], "screenshot": shot(win, "replace_part.png")}

    # 8 版本還原
    def s_restore():
        params_before = service.get_params(str(wd))
        res = run_job(win.btnRestore.click)
        time.sleep(1.5)
        px = color_px(viewer_frames(0.5, "restore_viewer.png")[-1], (255, 0, 255))
        same = sha_tree(wd / "spine" / "images") == state["before_part"]
        params_after = service.get_params(str(wd))
        check(res == "成功" and same and px < 100, f"{res} 貼圖回到補圖前 {same}、洋紅像素 {px}")
        return {"images_back": same, "magenta_px": px, "params_same": params_before == params_after,
                "pid": service.viewer_status(str(wd))["pid"], "screenshot": shot(win, "restore.png")}

    # 9 品質檢查
    def s_check():
        reset = slider("speed", 100)[0]  # 前面步驟的 200% 會讓 Happy 短於下限；檢查前還原 100% 並同步
        direct = service.check(str(wd))
        res = run_job(win.btnCheck.click)
        win.btnLog.setChecked(True)
        lines = [ln for ln in win.textLog.toPlainText().splitlines()[-40:] if "：" in ln]
        r = shot(win, "quality_check.png")
        win.btnLog.setChecked(False)
        items = {c["name"]: c["status"] for c in direct.get("checks", [])}
        shown = all(any(f"{n}：{st}" in ln for ln in lines) for n, st in items.items())
        check(items and shown, f"逐項結果沒有顯示：{items}")
        return {"speed_reset": reset, "result_label": res, "overall": direct.get("status"), "items": items,
                "not_pass": {n: st for n, st in items.items() if st != "PASS"}, "log_tail": lines, "screenshot": r,
                "note": "本步驟驗功能可用並顯示逐項結果；角色品質的實際狀態照列於 items／not_pass"}

    # 10 匯出到含中文空白的資料夾
    def s_export():
        dest = out / "exported" / "含 中文 空白"
        shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir(parents=True)
        orig = QtWidgets.QFileDialog.getExistingDirectory
        QtWidgets.QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: str(dest))
        try:
            res = run_job(win.btnExport.click)
        finally:
            QtWidgets.QFileDialog.getExistingDirectory = orig
        root = dest / wd.name
        files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
        ver = json.loads((root / "character.json").read_text(encoding="utf-8"))["skeleton"].get("spine")
        check(res == "成功" and ver == "3.8.99" and "character.atlas" in files and "validation_report.json" in files
              and any(f.startswith("images/") for f in files) and any(f.startswith("layers/") for f in files)
              and any(f.endswith(".png") and "/" not in f for f in files)
              and not any("history" in f or "viewer_state" in f for f in files), f"{res} {ver} {files[:8]}")
        return {"path": str(root), "spine_version": ver, "files": len(files), "screenshot": shot(win, "export.png")}

    # 11 新圖片、沒有 Agent
    def s_no_agent():
        import synthetic
        tmp = work / "合成 新圖"
        img, _ = synthetic.make("synth_a", tmp)
        only = work / "新圖片 空白" / "新角色.png"
        only.parent.mkdir(exist_ok=True)
        shutil.copyfile(img, only)
        win.out_root = str(work / "新專案 輸出")
        orig = agent.detect
        agent.detect = lambda *a, **k: {}
        try:
            win._set_agent({})
            win.import_image(str(only))
            r1 = shot(win, "import_image.png")
            res = run_job(win.btnGenerate.click, 600)
        finally:
            agent.detect = orig
        text = win.labelError.text()
        check(not win.labelError.isHidden() and "Claude Code" in text and "parts.json" in text, f"{res} {text}")
        return {"workdir": win.workdir, "result_label": res, "error_text": text, "screenshots": [r1, shot(win, "no_agent_guidance.png")]}

    # 11b 新圖片帶 parts.json：UI 一鍵生成完整流程
    def s_generate():
        import synthetic
        folder = work / "合成 角色 含空白"
        shutil.rmtree(folder, ignore_errors=True)
        img, _ = synthetic.make("synth_a", folder)
        win.out_root = str(work / "一鍵生成 輸出")
        win.import_image(str(img))
        t0 = time.time()
        win.btnGenerate.click()
        check(wait(lambda: win.job is not None, 10), "一鍵生成沒有開始")
        wait(lambda: win.job is None, 8)
        prog = shot(win, "generate_progress.png") if win.job is not None else None
        check(wait(lambda: win.job is None, 1200), "一鍵生成逾時")
        secs = round(time.time() - t0, 1)
        gwd = Path(win.workdir)
        ver = json.loads((gwd / "spine" / "character.json").read_text(encoding="utf-8"))["skeleton"].get("spine")
        st = service.viewer_status(str(gwd))
        rec = {"workdir": str(gwd), "seconds": secs, "result_label": win.labelResult.text(), "spine": ver,
               "viewer_running": st["running"], "viewer_pid": st["pid"], "progress_screenshot": prog,
               "status_message": win.statusBar().currentMessage() or win.labelError.text()}
        if st["running"]:
            h = ve.window(st["pid"], 30)
            if h:
                ve.place(h)
                time.sleep(2.0)
                frames = ve.capture(h, 2.0)
                Image.fromarray(frames[-1]).save(out / "generate_viewer.png")
                rec["mean_change"] = round(float(max(np.abs(frames[i].astype(int) - frames[0].astype(int)).mean()
                                                     for i in range(1, len(frames)))), 3)
        rec["screenshot"] = shot(win, "generate_done.png")
        service.viewer_close(str(gwd))
        check(ver == "3.8.99" and st["running"] and rec.get("mean_change", 0) > 0.05, f"{rec}")
        return rec

    # 13 機器較空閒時單獨量一次「改幅度 → Viewer 更新」
    def s_measure():
        nonlocal win
        win.open_project(str(wd))
        res, ov, st, secs = slider("energy", 110)
        check(res == "成功", res)
        return {"sync_seconds": secs, "stages": take_timing(), "pid": st["pid"]}

    # 12 關閉後重新開啟
    def s_reopen():
        nonlocal win
        params = service.get_params(str(wd))
        win.close()
        win = ui.MainWindow()
        win.resize(1300, 860)
        win.move(-1330, 1050)
        show(win)
        win.open_project(str(wd))
        ui_params = {k: s.value() for k, s in win.sliders.items()}
        stages = {k: m.text() for k, (m, _s) in win.stage_marks.items()}
        check(params["happy"]["speed"] == 1.0 and ui_params["speed"] == 100 and all(v == "✔" for v in stages.values()),
              f"{params} {ui_params} {stages}")
        return {"params": params, "slider_values": ui_params, "stages": stages, "screenshot": shot(win, "reopen.png")}

    for name, fn in (("1 環境設定", s_env), ("2 開啟既有角色", s_open), ("3 開啟 Viewer", s_viewer), ("4 幅度 150%", s_energy),
                     ("5 速度 200%", s_speed), (f"6 連續同步 {a.syncs} 次", s_many), ("7 局部補圖", s_part), ("8 版本還原", s_restore),
                     ("9 品質檢查", s_check), ("10 匯出", s_export), ("11 新圖片沒有 Agent", s_no_agent),
                     ("11b 新圖片帶 parts.json 一鍵生成", s_generate), ("12 重新開啟", s_reopen), ("13 單獨量測同步耗時", s_measure)):
        if name.startswith(("4", "5", "6", "7", "8", "13")) and not state["h"]:
            ev["steps"].append({"step": name, "result": "FAIL", "error": "Viewer 沒有開啟，略過"})
            continue
        step(name, fn)

    def s_close():
        r = service.viewer_close(str(wd))
        win.close()
        time.sleep(1.0)
        left = state["pid"] and alive(state["pid"])
        same = sha_tree(src) == src_hash
        check(not left and same, f"Viewer 殘留 {left}、來源雜湊相同 {same}")
        return {"viewer_close": r.get("status"), "viewer_left": bool(left), "src_unchanged": same}
    step("結束：關閉並核對", s_close)
    ev["finished"] = datetime.now().isoformat(timespec="seconds")
    ev["summary"] = {r["step"]: r["result"] for r in ev["steps"]}
    save()
    return 0 if all(r["result"] == "PASS" for r in ev["steps"]) else 1


if __name__ == "__main__":
    sys.exit(main())
