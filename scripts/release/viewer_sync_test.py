"""Viewer 開著時的熱更新實測（獨立副本，不動正式工作目錄）。

用法：python scripts/release/viewer_sync_test.py --src <正式工作目錄> [--work output/v1.5.0/sync_test/<名稱>]
      [--out docs/acceptance/v1.5.0] [--cycles 10]
輸出 <out>/sync_test.json 與 <out>/sync_test/*.png。每一步記錄 PID、同步結果與畫面量測；
畫面沒有變化時關掉重開再量一次，重開才看到變化就記 fallback: restart 且該項 FAIL。
Viewer 開在隔離桌面（--desktop，預設 c2s_test；Mesa 軟體 OpenGL），整個實測在附加到那個桌面的執行緒上跑，使用者桌面不會出現
Viewer 視窗；Viewer 放進本腳本的 Job Object（viewer_evidence.viewer_job），腳本怎麼結束它都跟著結束。
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import viewer_evidence as ve  # noqa: E402
from viewer_evidence import ROOT, vb  # noqa: E402
from character_to_spine import load_json, save_json  # noqa: E402

MARK = np.array([255, 0, 255])
SETTLE = 3.0  # 同步後最多等這麼久讓 Viewer 的 0.25 秒檢查＋重新載入完成


def tree_hash(wd):
    return {p.relative_to(wd).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(wd).rglob("*")) if p.is_file()}


def scale_anim(anims, name, amp=1.0, slow=1.0):
    """幅度 ×amp（數值與曲線的值座標）、時間 ×slow（關鍵格時間與曲線的時間座標）。"""
    for bone in anims[name]["bones"].values():
        for tl, keys in bone.items():
            for k in keys:
                if "time" in k:
                    k["time"] = round(k["time"] * slow, 4)
                for f in ("value", "x", "y"):
                    if f in k and tl != "scale":
                        k[f] = k[f] * amp
                c = k.get("curve")
                if isinstance(c, list):
                    k["curve"] = [v * slow if i % 2 == 0 else (v * amp if tl != "scale" else v) for i, v in enumerate(c)]


def marker_count(frames):
    """最後一格的標記色像素數：重新載入可能落在擷取途中，只看擷取結束時的畫面。"""
    return int(((np.abs(frames[-1].astype(int) - MARK).sum(-1)) < 60).sum())


def envelope(frames):
    """連續畫面前景聯集的像素數：動作幅度越大越大（Viewer 的十字基準線每格都在，不影響比較）。"""
    return int(np.any([ve.foreground(f) for f in frames], axis=0).sum())


def period(frames, fps):
    """以畫面自相似估計循環週期（秒）：第一個明顯的距離低谷。"""
    s = np.array([np.asarray(Image.fromarray(f).convert("L").resize((96, 96)), float).ravel() for f in frames])
    n = len(s)
    d = np.array([np.abs(s[:n - L] - s[L:]).mean() for L in range(1, n // 2 + 1)])
    lo = max(3, int(0.3 * fps))
    return round((lo + int(np.argmin(d[lo - 1:]))) / fps, 3) if len(d) > lo else None


class Session:
    def __init__(self, wd, home, anim, out, desktop, job):
        self.wd, self.home, self.anim, self.out, self.desktop, self.job = wd, home, anim, out, desktop, job
        self.pid = self.h = None

    def open(self):
        (self.home / ".prefs").mkdir(parents=True, exist_ok=True)
        (self.home / ".prefs" / "spine-skeletonviewer").write_text(
            ve.PREFS.format(zoom=ve.zoom_for(load_json(self.wd / "spine" / "character.json")["skeleton"]) if
                            (self.wd / "spine" / "character.json").exists() else 0.5, anim=self.anim), encoding="utf-8")
        r = vb.open_viewer(self.wd, desktop=self.desktop, job=self.job)
        self.pid = r.get("pid")
        self.h = ve.window(self.pid) if r["status"] == "PASS" else None
        if not self.h:
            raise SystemExit(f"Viewer 沒有開起來：{r}")
        ve.place(self.h, (0, 0))
        time.sleep(1.5)
        return r

    def frames(self, seconds):
        return ve.capture(self.h, seconds)

    def shot(self, frames, name):
        self.out.mkdir(parents=True, exist_ok=True)
        Image.fromarray(frames[len(frames) // 2]).save(self.out / f"{name}.png")
        return str(self.out / f"{name}.png")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--work")
    ap.add_argument("--out", default=str(ROOT / "docs" / "acceptance" / "v1.5.0"))
    ap.add_argument("--cycles", type=int, default=10)
    ap.add_argument("--name", default="sync_test", help="輸出 <out>/<name>.json 與 <out>/<name>/*.png")
    ap.add_argument("--desktop", default="c2s_test", help="在這個名稱的隔離桌面上開 Viewer；使用者桌面不會出現 Viewer 視窗")
    a = ap.parse_args(argv)
    os.environ["C2S_JAVA"] = str(ve.swgl_java())
    return ve.on_desktop(a.desktop, run, a, ve.viewer_job())  # 找視窗、擺放、擷取都只看得到執行緒所在桌面的視窗


def run(a, job):
    src = Path(a.src)
    work = Path(a.work or ROOT / "output" / "v1.5.0" / "sync_test" / src.name)
    out = Path(a.out).resolve()  # user.home 必須是絕對路徑：Viewer 的 cwd 是角色的 spine/
    shots = out / a.name
    home = out / ".viewer_home"
    os.environ["JAVA_TOOL_OPTIONS"] = f"-Duser.home={home}"
    before = tree_hash(src)
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    for f in ("rig.json", "animations.json"):
        shutil.copy2(src / f, work / f)
    shutil.copytree(src / "layers", work / "layers")
    anims0 = load_json(work / "animations.json")
    anim = next(iter(anims0))
    length = max(k.get("time", 0) for b in anims0[anim]["bones"].values() for keys in b.values() for k in keys)
    rig = load_json(work / "rig.json")
    names = [s["attachment"] for s in rig["slots"] if s.get("attachment")]
    part = max(names, key=lambda n: (np.asarray(Image.open(work / "layers" / f"{n}.png"))[..., 3] > 0).sum())
    part_png = (work / "layers" / f"{part}.png").read_bytes()
    vb.sync(work)
    s = Session(work, home, anim, shots, a.desktop, job)
    opened = s.open()
    steps = []

    def settle(ready):
        """等 Viewer 重新載入：有可在單格判定的條件（標記色出現／消失）就輪詢到成立，否則固定等；最多 SETTLE 秒。回傳延遲秒數或 None。"""
        t0 = time.time()
        while time.time() - t0 < SETTLE:
            if ready and ready(int(((np.abs(ve.grab(s.h).astype(int) - MARK).sum(-1)) < 60).sum())):
                return round(time.time() - t0, 2)
            time.sleep(0.1)
        return None

    def step(name, mutate, expect, seconds=2 * length + 0.4, fps=ve.FPS, ready=None):
        pid0 = s.pid
        if mutate:
            mutate()
        jp = work / "spine" / "character.json"
        mt0 = jp.stat().st_mtime_ns if jp.exists() else None
        r = vb.sync(work)
        mt1 = jp.stat().st_mtime_ns
        lat = settle(ready)
        f = s.frames(seconds)
        m = measure(f, fps)
        ok, why = expect(m)
        rec = {"step": name, "sync": r["status"], "changes": r.get("changes"), "pid": s.pid,
               "json_mtime_advanced": mt0 is None or mt1 > mt0, "reload_latency_s": lat if ready else None,
               "pid_same": s.pid == pid0 and vb._alive(pid0), "metrics": m, "screenshot": s.shot(f, name)}
        if ok and rec["pid_same"]:
            rec.update(hot_reload="PASS", status="PASS")
        else:
            ve.end_viewers(job)  # 確認是不是要重開才生效
            s.open()
            m2 = measure(s.frames(seconds), fps)
            ok2, _ = expect(m2)
            rec.update(hot_reload="FAIL", status="FAIL", fallback="restart" if ok2 else None, after_restart=m2, detail=why)
        steps.append(rec)
        print(rec["status"], name, rec["sync"], m, flush=True)
        return m

    def measure(f, fps):
        return {"envelope": envelope(f), "period_s": period(f, fps), "marker_px": marker_count(f),
                "foreground_min": round(float(min(ve.foreground(x).mean() for x in f)), 4),
                "white_block": any(ve.white_block(x) for x in f[::4])}

    def write_anims(amp=1.0, slow=1.0):
        d = json.loads(json.dumps(anims0))
        scale_anim(d, anim, amp, slow)
        save_json(work / "animations.json", d)

    def set_marker(on):
        if on:
            im = np.asarray(Image.open(work / "layers" / f"{part}.png").convert("RGBA")).copy()
            im[..., :3] = MARK
            Image.fromarray(im).save(work / "layers" / f"{part}.png")
        else:
            (work / "layers" / f"{part}.png").write_bytes(part_png)

    base = step("baseline", None, lambda m: (m["foreground_min"] > 0.01 and not m["white_block"], "畫面空白或有白塊"),
                seconds=3 * length + 0.4)
    step("amplitude_x3", lambda: write_anims(amp=3.0),
         lambda m: (m["envelope"] > base["envelope"] * 1.03, f"包絡 {m['envelope']} 沒有大於基準 {base['envelope']}"))
    step("speed_half", lambda: write_anims(slow=2.0),
         lambda m: (m["period_s"] and base["period_s"] and m["period_s"] > base["period_s"] * 1.5,
                    f"週期 {m['period_s']} 對基準 {base['period_s']}"), seconds=5 * length + 0.4, fps=ve.FPS)
    step("marker_png", lambda: (write_anims(), set_marker(True)),
         lambda m: (m["marker_px"] > 200, f"標記色像素 {m['marker_px']}"), ready=lambda n: n > 200)
    pid0 = s.pid
    rr = vb.sync(work, restore=True)
    lat = settle(lambda n: n < 50)
    f = s.frames(1.0)
    steps.append({"step": "sync_restore", "sync": rr["status"], "pid": s.pid, "pid_same": vb._alive(pid0) and s.pid == pid0,
                  "metrics": {"marker_px": marker_count(f)}, "reload_latency_s": lat, "screenshot": s.shot(f, "sync_restore"),
                  "status": "PASS" if rr["status"] == "PASS" and marker_count(f) < 50 and s.pid == pid0 else "FAIL"})
    print(steps[-1]["status"], "sync_restore", steps[-1]["metrics"], flush=True)
    step("revert_inputs", lambda: set_marker(False),
         lambda m: (m["marker_px"] < 50 and m["foreground_min"] > 0.01, f"標記色像素 {m['marker_px']}"), ready=lambda n: n < 50)
    for i in range(a.cycles):
        if i % 2 == 0:
            step(f"cycle{i + 1:02d}_anim", lambda i=i: write_anims(amp=1.3 if i % 4 == 0 else 1.0),
                 lambda m: (m["foreground_min"] > 0.01 and not m["white_block"], "畫面空白或有白塊"), seconds=0.6)
        else:
            step(f"cycle{i + 1:02d}_png", lambda i=i: set_marker(i % 4 == 1),
                 lambda m, i=i: ((m["marker_px"] > 200) == (i % 4 == 1) and not m["white_block"],
                                 f"標記色像素 {m['marker_px']}"), seconds=0.6,
                 ready=lambda n, on=(i % 4 == 1): (n > 200) == on)
        st = load_json(work / "spine" / "viewer_state.json")["published"]["files"]
        steps[-1]["published_consistent"] = all(vb._sha(work / "spine" / r) == h for r, h in st.items())
        if not steps[-1]["published_consistent"]:
            steps[-1]["status"] = "FAIL"
    set_marker(False)
    write_anims()
    vb.sync(work)
    ve.end_viewers(job)
    after = tree_hash(src)
    result = {"src": str(src), "work": str(work), "animation": anim, "marker_part": part, "pid": opened.get("pid"), "final_pid": s.pid, "open": opened.get("status"),
              "steps": steps, "source_unchanged": before == after,
              "note": f"官方 Skeleton Viewer 3.8.99 真實視窗（隔離桌面 {a.desktop}、PrintWindow 擷取）；hot_reload PASS 表示 PID 不變且畫面出現預期變化；fallback: restart 表示需要重開，該項 FAIL"}
    result["status"] = "PASS" if result["source_unchanged"] and all(x["status"] == "PASS" for x in steps) else "FAIL"
    save_json(out / f"{a.name}.json", result)
    print(result["status"], f"source_unchanged={result['source_unchanged']}", out / f"{a.name}.json")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
