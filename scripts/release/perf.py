"""v1.5.1 效能基準：分階段計時 Assistant 參數同步、局部補圖、完整本機流程，並以 cProfile 找出熱點。

    python scripts/release/perf.py --src <src 路徑> --label <名稱> --out <json> [--runs 10] [--force]
                                   [--chars 01_magician,...] [--skip-pipeline] [--skip-profile]

量測對象是 --src 指向的程式（PYTHONPATH 由本腳本設定），不修改它：計時以替換模組函式（包一層 perf_counter）完成。
每個角色在獨立子程序執行（行程冷啟動＝第一次執行、每個角色各自的峰值記憶體），並只操作 --work 下的副本：
output/v1.5.0/acceptance/<角色> 複製到 <work>/<label>/<角色>，output/v1.4.1/src 的原圖、parts.json、.overrides
複製到 <work>/<label>/_src/<角色>/，副本內 JSON 的絕對路徑改指向副本（否則 replace_part 會寫進 v1.4.1 的 .overrides）。
不開 Skeleton Viewer、不呼叫 AI Agent；Viewer 同步走「發佈到資料夾、沒有開著的 Viewer」路徑。
可續跑：輸出 JSON 已有的角色跳過（--force 重跑）。

同一組效能工具：perf_ab.py（優化前後對照）→ perf_final.py（PERFORMANCE_FINAL.json）→ perf_report.py（報告，敘述在
perf_report_template.md）與 perf_charts.py（圖）；增量與完整重做的逐位元一致性 Gate 是 incremental_gate.py；
報告引用的 3.8 關鍵格簡化原型是 keyframe_prototype.py。
"""
import argparse
import cProfile
import ctypes
import functools
import hashlib
import importlib
import io
import json
import os
import pstats
import shutil
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(os.environ.get("C2S_PERF_ROOT") or Path(__file__).resolve().parents[2])  # 工作樹沒有 output/：指向主檢出
ACCEPT = ROOT / "output" / "v1.5.0" / "acceptance"
ORIG_SRC = ROOT / "output" / "v1.4.1" / "src"
CHARS = ("人", "人物 拷贝", "转场2", "预中奖", "01_magician", "02_cat_girl", "03_cyber_gambler")
PROFILE_CHARS = ("01_magician", "人物 拷贝")
SLOW = 60.0  # 第一次超過這麼多秒的情境改為最多 5 次
DELTA = 0.2
FOUR = ("energy", "hair", "body", "speed")
# 套用參數的情境：energy/speed/four 在兩個值之間來回（第二次起是回到算過的值），energy_new 每次都是新值
SCENARIOS = (("energy", ("energy",)), ("speed", ("speed",)), ("four", FOUR), ("energy_new", ("energy",)))
DEFAULT_SCENARIOS = "energy,speed,four,check,replace"

# (模組, 函式, 標籤)：每個函式在所有已載入的 c2s 模組（含 dict 註冊表）裡換成計時版本
TARGETS = [
    ("character_to_spine_assistant.service", "_snapshot", "snapshot"),
    ("character_to_spine_assistant.service", "_rollback", "rollback"),
    ("character_to_spine_assistant.service", "_keep_workdir", "fix_history"),
    ("character_to_spine_assistant.service", "_mark_published", "mark_published"),
    ("character_to_spine.animation_builder", "build_animations", "animate"),
    ("character_to_spine.exposure", "expose", "expose"),
    ("character_to_spine.exposure", "rings", "rings"),
    ("character_to_spine.exposure", "fill_ring", "fill_ring"),
    ("character_to_spine.inpaint", "repair", "migan"),
    ("character_to_spine.providers", "opencv_repair", "opencv_inpaint"),
    ("character_to_spine.image_processor", "_repair_risk", "repair_risk"),
    ("character_to_spine.image_processor", "write_reports", "write_reports"),
    ("character_to_spine.cleanliness", "measure", "noise_measure"),
    ("character_to_spine.fusion", "fuse", "fuse"),
    ("character_to_spine.reference", "candidate", "mirror_align"),
    ("character_to_spine.spine_exporter", "export", "export"),
    ("character_to_spine.spine_exporter", "build_skeleton", "build_skeleton"),
    ("character_to_spine.spine_exporter", "convert_animations", "convert_curves"),
    ("character_to_spine.spine_exporter", "import_to_spine", "spine_cli"),
    ("character_to_spine.atlas", "pack", "atlas.pack"),
    ("character_to_spine.viewer_bridge", "sync", "viewer.sync"),
    ("character_to_spine.viewer_bridge", "_check", "viewer._check"),
    ("character_to_spine.viewer_bridge", "_publish", "publish_files"),
    ("character_to_spine.viewer_bridge", "_inputs", "hash_inputs"),
    ("character_to_spine.viewer_bridge", "_components", "viewer_components"),
    ("character_to_spine.spine38_runtime", "sample", "java_sampler"),
    ("character_to_spine.spine38_runtime", "detect", "java_detect"),
    ("character_to_spine.image_processor", "prepare", "prepare"),
    ("character_to_spine.analyzer", "analyze", "analyze"),
    ("character_to_spine.seethrough", "decompose", "seethrough"),
    ("character_to_spine.rig_builder", "build_rig", "rig"),
    ("character_to_spine.quality", "refine", "refine"),
    ("character_to_spine.quality", "assess", "assess"),
    ("character_to_spine.quality", "seams", "seams"),
    ("character_to_spine.validator", "validate", "validate"),
    ("character_to_spine.preview", "write_previews", "preview"),
    ("character_to_spine.report", "report", "report"),
    ("character_to_spine.incremental", "_components", "stage_inputs"),  # 增量更新比對各階段輸入
    ("character_to_spine.incremental", "_predicted_animations", "stage_inputs"),
]
# 使用者看的階段：路徑上第一個符合的標籤決定歸屬（以獨占時間加總，總和＝總時間）
BUCKETS = (("repair_inpaint", {"fill_ring", "migan"}), ("atlas_pack", {"atlas.pack"}), ("quality_check", {"viewer._check"}),
           ("animate", {"animate"}), ("expose", {"expose"}), ("export_json", {"export"}), ("viewer_publish", {"viewer.sync"}),
           ("prepare", {"prepare"}), ("transaction", {"snapshot", "fix_history", "rollback", "mark_published"}),
           ("stage_inputs", {"stage_inputs"}), ("fast_check", {"assess", "seams"}))  # fast_check：局部補圖後的唯讀快速驗證


# ---------- 計時 ----------

class Timer:
    def __init__(self):
        self.stack, self.rec = [], {}

    def wrap(self, label, fn):
        @functools.wraps(fn)
        def timed(*a, **k):
            self.stack.append(label)
            key = ">".join(self.stack)
            t = time.perf_counter()
            try:
                return fn(*a, **k)
            finally:
                r = self.rec.setdefault(key, [0.0, 0])
                r[0] += time.perf_counter() - t
                r[1] += 1
                self.stack.pop()
        return timed

    def take(self):
        out = {k: {"s": round(v[0], 4), "n": v[1]} for k, v in self.rec.items()}
        self.rec = {}
        return out


def _replace_everywhere(orig, new):
    for name, mod in list(sys.modules.items()):
        if not name.startswith("character_to_spine") or mod is None:
            continue
        for k, v in list(vars(mod).items()):
            if v is orig:
                setattr(mod, k, new)
            elif isinstance(v, dict) and not k.startswith("__"):
                for dk, dv in list(v.items()):
                    if dv is orig:
                        v[dk] = new


def _mask_sha(m):
    import numpy as np
    return hashlib.sha1(np.packbits(np.ascontiguousarray(m)).tobytes() + str(m.shape).encode()).hexdigest()[:12]


def instrument(timer, capture_dir):
    """回傳 ev：每次執行前清空；migan＝每次補圖模型呼叫的 [寬, 高, 洞像素]，rings＝每個部件露出圈的雜湊，
    fills＝每次 fill_ring 的部件、露出圈雜湊、秒數與各來源結果（判斷以部件為單位快取會不會命中）。"""
    for m in {t[0] for t in TARGETS} | {"character_to_spine.pipeline"}:
        try:
            importlib.import_module(m)
        except ImportError:
            pass
    ev = {"migan": [], "rings": [], "fills": []}
    exp = importlib.import_module("character_to_spine.exposure")
    o_rings, o_fill = exp.rings, exp.fill_ring

    def rings(*a, **k):
        ring, raw = o_rings(*a, **k)
        ev["rings"].append({n: [_mask_sha(r), int(r.sum())] for n, r in ring.items()})
        return ring, raw

    def fill_ring(c):
        t = time.perf_counter()
        out = o_fill(c)
        ev["fills"].append({"part": c["name"], "ring": _mask_sha(c["ring"]), "ring_px": int(c["ring"].sum()),
                            "s": round(time.perf_counter() - t, 3),
                            "trail": [[x["source"], x["result"]] for x in out[1]]})
        return out
    _replace_everywhere(o_rings, rings)
    _replace_everywhere(o_fill, fill_ring)
    inp = importlib.import_module("character_to_spine.inpaint")
    orig, calls = inp.repair, ev["migan"]

    @functools.wraps(orig)  # 補圖快取鍵含函式的模組名：不包起來的話，直接執行與被匯入時鍵不同，量到的是「沒命中」
    def capture(rgb, unknown):  # MI-GAN 的輸入存一份給模型載入／推論拆開計時用
        calls.append([int(rgb.shape[1]), int(rgb.shape[0]), int(unknown.sum())])
        if capture_dir and not (capture_dir / "image.png").exists():
            from PIL import Image
            import numpy as np
            capture_dir.mkdir(parents=True, exist_ok=True)
            Image.fromarray(np.ascontiguousarray(rgb)).save(capture_dir / "image.png")
            Image.fromarray(unknown.astype("uint8") * 255).save(capture_dir / "mask.png")
        return orig(rgb, unknown)
    _replace_everywhere(orig, capture)
    for mod, attr, label in TARGETS:
        try:
            f = getattr(importlib.import_module(mod), attr)
        except (ImportError, AttributeError):  # 基準版本沒有的函式（例如 incremental）
            continue
        _replace_everywhere(f, timer.wrap(label, f))
    return ev


def _events(ev):
    out = {"migan_calls": [list(c) for c in ev["migan"]], "rings": list(ev["rings"]), "fills": list(ev["fills"])}
    for v in ev.values():
        v.clear()
    return out


def peak_rss_mb():
    class PMC(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong)] + \
                   [(n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                                   "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                                                   "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
    pmc = PMC()
    pmc.cb = ctypes.sizeof(pmc)
    k32 = ctypes.windll.kernel32
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(k32.GetCurrentProcess()), ctypes.byref(pmc), pmc.cb)
    return round(pmc.PeakWorkingSetSize / 2**20, 1)


# ---------- 副本 ----------

def _rewrite(obj, pairs):
    if isinstance(obj, dict):
        return {k: _rewrite(v, pairs) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_rewrite(v, pairs) for v in obj]
    if isinstance(obj, str):
        for old, new in pairs:
            if obj.lower().startswith(old.lower()):
                return new + obj[len(old):]
    return obj


def make_copy(name, dest, srcdir, sidecar_from_workdir=False):
    """dest＝角色工作目錄副本；srcdir＝原圖、parts.json、.overrides 的副本。回傳 (原圖副本, 工作目錄副本)。"""
    for d in (dest, srcdir):
        shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(ACCEPT / name, dest)
    srcdir.mkdir(parents=True)
    stem = json.loads((ACCEPT / name / "parts.json").read_text(encoding="utf-8"))["image"].rsplit(".", 1)[0]
    for f in ORIG_SRC.glob(f"{stem}.*"):
        (shutil.copytree if f.is_dir() else shutil.copy2)(f, srcdir / f.name)
    pairs = [(str(ORIG_SRC), str(srcdir)), (str(ACCEPT / name), str(dest)),
             (str(ROOT / "output" / "v1.4.1" / "acceptance" / name), str(dest))]
    sidecar = srcdir / f"{stem}.parts.json"
    if sidecar_from_workdir:  # 完整流程：以工作目錄現有的 parts.json 當正式來源
        sidecar.write_text((ACCEPT / name / "parts.json").read_text(encoding="utf-8"), encoding="utf-8")
    sidecar.write_text(json.dumps(_rewrite(json.loads(sidecar.read_text(encoding="utf-8")), pairs), ensure_ascii=False, indent=2),
                       encoding="utf-8")
    old = time.time() - 60
    os.utime(sidecar, (old, old))  # prepare 要求工作目錄的 parts.json 比來源新
    for f in [*dest.glob("*.json"), dest / "spine" / "viewer_state.json"]:
        if f.is_file():
            doc = _rewrite(json.loads(f.read_text(encoding="utf-8")), pairs)
            if f.name == "viewer_state.json":
                for k in ("pid", "exe", "created", "started"):  # 這個副本沒有開著的 Viewer
                    doc.pop(k, None)
            f.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return srcdir / f"{stem}.png", dest


def tree_sig(*paths):
    """大小＋修改時間的清單雜湊：確認 output/v1.5.0、output/v1.4.1 沒被寫到。"""
    h = hashlib.sha256()
    for p in paths:
        for f in sorted(Path(p).rglob("*")) if Path(p).is_dir() else [Path(p)]:
            if f.is_file():
                st = f.stat()
                h.update(f"{f}|{st.st_size}|{st.st_mtime_ns}\n".encode("utf-8", "replace"))
    return h.hexdigest()[:16]


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest() if Path(p).is_file() else None


# ---------- 子程序：一個角色 ----------

def _values(svc, wd, names):
    cur = svc.get_params(wd)["happy"]
    out = {}
    for n in names:
        spec = svc.PARAMS[n]
        b = cur[n] + DELTA if cur[n] + DELTA <= spec["max"] else cur[n] - DELTA
        out[n] = (cur[n], round(b, 3))
    return out


def _one_apply(svc, timer, wd, vals, use_b):
    t = time.perf_counter()
    for n, (a, b) in vals.items():
        r = svc.set_param(wd, "happy", n, b if use_b else a)
        if r.get("status") != "ok":
            return {"ok": False, "error": f"set_param {n}: {r.get('message')}"}
    t_set = time.perf_counter() - t
    timer.take()
    before = _sha(wd / "spine" / "character.json")
    t = time.perf_counter()
    try:
        r = timer.wrap("apply", svc.apply_params)(wd)
    except Exception as e:  # noqa: BLE001 — apply_params 本身不拋，保險
        r = {"status": "FAIL", "message": repr(e)}
    total = time.perf_counter() - t
    paths = timer.take()
    viewer = (r.get("steps") or {}).get("viewer", {}).get("status")
    changed = _sha(wd / "spine" / "character.json") != before
    ok = r.get("status") == "ok" and viewer == "PASS" and changed
    return {"ok": ok, "total_s": round(total, 4), "set_param_s": round(t_set, 4), "status": r.get("status"), "viewer": viewer,
            "json_changed": changed, "message": None if ok else str(r.get("message"))[:400], "paths": paths}


def child_assistant(a):
    timer = Timer()
    t = time.perf_counter()
    from character_to_spine_assistant import service as svc
    import_s = time.perf_counter() - t
    ev = instrument(timer, Path(a.work) / "_migan" / a.child)
    work = Path(a.work)
    _, wd = make_copy(a.child, work / a.child, work / "_src" / a.child)
    out = {"import_s": round(import_s, 3), "workdir": str(wd), "motions": svc._motions(wd), "scenarios": {}}
    if "warmup" in a.scenarios.split(","):  # 不改參數套用一次（不計入情境）：新副本沒有增量紀錄，這一次是冷啟動
        timer.take()
        t = time.perf_counter()
        r = timer.wrap("apply", svc.apply_params)(wd)
        out["warmup"] = {"total_s": round(time.perf_counter() - t, 4), "status": r.get("status"), "paths": timer.take(), **_events(ev)}
        print(f"[{a.child}] warmup: {out['warmup']['total_s']} s status={r.get('status')}", flush=True)
    for scen, names in [s for s in SCENARIOS if s[0] in a.scenarios.split(",")]:
        vals = _values(svc, wd, names)
        start = svc.get_params(wd)["happy"]["energy"]
        runs, n = [], a.runs
        i = 0
        while i < n:
            _events(ev)
            if scen == "energy_new":  # 每次都是沒算過的幅度（快取不會命中）：幅度調整最壞的情況
                vals = {"energy": (start, round(start + 0.07 * (i + 1), 3))}
            r = _one_apply(svc, timer, wd, vals, use_b=(i % 2 == 0) or scen == "energy_new")
            r.update(_events(ev))
            runs.append(r)
            if i == 0 and r.get("total_s", 0) > SLOW:
                n = min(n, 5)
            i += 1
            print(f"[{a.child}] {scen} run {i}/{n}: {r.get('total_s')} s ok={r['ok']}", flush=True)
        out["scenarios"][scen] = {"values": vals, "requested": a.runs, "done": len(runs), "capped": n < a.runs,
                                  "failures": sum(not r["ok"] for r in runs), "runs": runs}
    out["peak_rss_mb_after_apply"] = peak_rss_mb()
    # service.check（品質檢查按鈕）
    checks = []
    for _ in range(3 if "check" in a.scenarios.split(",") else 0):
        timer.take()
        t = time.perf_counter()
        r = timer.wrap("check", svc.check)(wd)
        checks.append({"total_s": round(time.perf_counter() - t, 4), "status": r.get("status"), "ok": r.get("status") in ("PASS", "FAIL", "BLOCKED") and bool(r.get("checks")),
                       "paths": timer.take()})
    out["check"] = {"runs": checks, "failures": sum(not c["ok"] for c in checks)}
    # replace_part：部件自己的 PNG 重新送一次
    meta = json.loads((wd / "metadata.json").read_text(encoding="utf-8"))
    names = [e["name"] for e in meta["parts"] if "file" in e]
    part = "body" if "body" in names else max(names, key=lambda n: (wd / "layers" / f"{n}.png").stat().st_size)
    png = work / "_src" / a.child / f"replace_{part}.png"
    # 整張畫布大小、貼在 metadata 的 (x, y)：人工修補過的圖層尺寸和自動圖層不同，原檔直接送會被 prepare 拒絕
    from PIL import Image
    e = next(e for e in meta["parts"] if e["name"] == part)
    with Image.open(wd / "layers" / f"{part}.png") as lay:
        full = Image.new("RGBA", tuple(meta["canvas"]), (0, 0, 0, 0))
        full.paste(lay.convert("RGBA"), (e["x"], e["y"]))
    full.save(png)
    reps = []
    for i in range(a.replace_runs if "replace" in a.scenarios.split(",") else 0):
        timer.take()
        _events(ev)
        before = _sha(wd / "spine" / "character.json")
        t = time.perf_counter()
        r = timer.wrap("replace", svc.replace_part)(wd, part, png)
        total = time.perf_counter() - t
        viewer = (r.get("steps") or {}).get("viewer", {}).get("status")
        bad = {k: v for k, v in ((r.get("steps") or {}).get("viewer", {}).get("checks") or {}).items() if v.get("status") != "PASS"}
        reps.append({"ok": r.get("status") == "ok", "total_s": round(total, 4), "status": r.get("status"), "viewer": viewer, "viewer_failed": bad,
                     "json_changed": _sha(wd / "spine" / "character.json") != before, **_events(ev),
                     "message": None if r.get("status") == "ok" else str(r.get("message"))[:400], "paths": timer.take()})
        print(f"[{a.child}] replace {part} run {i + 1}/{a.replace_runs}: {round(total, 2)} s status={r.get('status')} viewer={viewer}", flush=True)
    out["replace"] = {"part": part, "runs": reps, "failures": sum(not r["ok"] for r in reps)}
    out["peak_rss_mb"] = peak_rss_mb()
    return out


def child_pipeline(a):
    timer = Timer()
    from character_to_spine import load_json, pipeline
    ev = instrument(timer, None)
    work = Path(a.work)
    image, wd = make_copy(a.child, work / f"{a.child}.pipeline", work / "_src" / f"{a.child}.pipeline", sidecar_from_workdir=True)
    engine = load_json(wd / "metadata.json").get("engine", "auto")
    motions = ",".join(load_json(wd / "animations.json"))
    runs = []
    for i in range(a.pipeline_runs):
        _events(ev)
        timer.take()
        t = time.perf_counter()
        try:
            r = timer.wrap("pipeline", pipeline.run)(image, motions, workdir=wd, resume=False, engine=engine, viewer=False)
            err = None
        except Exception as e:  # noqa: BLE001
            r, err = {}, repr(e)[:400]
        total = time.perf_counter() - t
        ok = err is None and r.get("status") not in (None, "needs_input", "unsupported") and (wd / "spine" / "character.json").exists()
        runs.append({"ok": ok, "total_s": round(total, 4), "status": r.get("status"), "error": err,
                     "seethrough_cached": [x.get("cached") for x in (load_json(wd / "analysis.json").get("seethrough", {}).get("runs") or [])],
                     "failed_checks": [c["check"] + ":" + c["status"] for c in (load_json(wd / "validation_report.json").get("checks", []) if (wd / "validation_report.json").exists() else []) if c["status"] in ("FAIL", "BLOCKED")],
                     **_events(ev), "paths": timer.take()})
        print(f"[{a.child}] pipeline run {i + 1}/{a.pipeline_runs}: {round(total, 2)} s status={r.get('status')} err={err}", flush=True)
    return {"engine": engine, "motions": motions, "runs": runs, "failures": sum(not r["ok"] for r in runs), "peak_rss_mb": peak_rss_mb()}


def child_profile(a):
    from character_to_spine_assistant import service as svc
    work = Path(a.work)
    _, wd = make_copy(a.child, work / f"{a.child}.profile", work / "_src" / f"{a.child}.profile")
    vals = _values(svc, wd, ("energy",))
    svc.set_param(wd, "happy", "energy", vals["energy"][1])
    warm = svc.apply_params(wd)  # 暖身一次（不計），再剖析一次
    svc.set_param(wd, "happy", "energy", vals["energy"][0])
    prof = cProfile.Profile()
    t = time.perf_counter()
    r = prof.runcall(svc.apply_params, wd)
    total = time.perf_counter() - t
    prof.dump_stats(str(work / f"{a.child}.prof"))
    tops = {}
    for key in ("cumulative", "tottime"):
        s = io.StringIO()
        pstats.Stats(prof, stream=s).strip_dirs().sort_stats(key).print_stats(25)
        tops[key] = s.getvalue().splitlines()
    return {"status": r.get("status"), "warmup_status": warm.get("status"), "profiled_total_s": round(total, 3),
            "prof_file": str(work / f"{a.child}.prof"), "top": tops}


# ---------- MI-GAN 拆開計時（在補圖模型自己的 venv 執行） ----------

BENCH = r'''
import json, sys, time
t0 = time.perf_counter()
import numpy as np, onnxruntime as ort
from PIL import Image
t1 = time.perf_counter()
model, image, mask = sys.argv[1:4]
rgb = np.array(Image.open(image).convert("RGB")); hole = np.array(Image.open(mask).convert("L")) > 127
t2 = time.perf_counter()
s = ort.InferenceSession(model, providers=["CPUExecutionProvider"])
t3 = time.perf_counter()
a, b = (i.name for i in s.get_inputs())
inf = []
for _ in range(3):
    t = time.perf_counter(); s.run(None, {a: rgb.transpose(2, 0, 1)[None], b: np.where(hole, 0, 255).astype(np.uint8)[None, None]}); inf.append(time.perf_counter() - t)
print(json.dumps({"import_s": t1 - t0, "read_s": t2 - t1, "load_s": t3 - t2, "infer_s": inf, "size": list(rgb.shape[:2]), "ort": ort.__version__}))
'''


def migan_bench(src, work):
    sys.path.insert(0, str(src))
    from character_to_spine import inpaint
    caps = sorted(p for p in (Path(work) / "_migan").glob("*") if (p / "image.png").exists())
    if not caps or inpaint.missing():
        return {"skipped": "沒有 MI-GAN 呼叫可取樣" if not caps else f"補圖模型未安裝：{inpaint.missing()}"}
    h = inpaint.home()
    script = Path(work) / "_migan" / "bench.py"
    script.write_text(BENCH, encoding="utf-8")
    out = {}
    for cap in caps:
        r = subprocess.run([str(inpaint.python_exe(h)), "-I", str(script), str(h / inpaint.MODEL), str(cap / "image.png"), str(cap / "mask.png")],
                           capture_output=True, text=True, encoding="utf-8")
        walls = []
        for _ in range(3):  # 與正式路徑相同的整個子程序（啟動＋import＋載入＋推論＋寫檔）
            t = time.perf_counter()
            subprocess.run([str(inpaint.python_exe(h)), "-I", str(h / "run.py"), "--model", str(h / inpaint.MODEL), "--image", str(cap / "image.png"),
                            "--mask", str(cap / "mask.png"), "--out", str(cap / "out.png")], capture_output=True, check=True)
            walls.append(round(time.perf_counter() - t, 3))
        out[cap.name] = {**(json.loads(r.stdout) if r.returncode == 0 else {"error": r.stderr[-400:]}), "subprocess_wall_s": walls}
    return out


# ---------- 匯總 ----------

def _stats(xs):
    xs = sorted(xs)
    if not xs:
        return None
    p95 = xs[min(len(xs) - 1, max(0, -(-95 * len(xs) // 100) - 1))]  # nearest-rank
    return {"n": len(xs), "median": round(statistics.median(xs), 3), "p95": round(p95, 3), "max": round(xs[-1], 3),
            "min": round(xs[0], 3)}


def exclusive(paths):
    out = {}
    for k, v in paths.items():
        kids = sum(c["s"] for c2, c in paths.items() if c2.startswith(k + ">") and ">" not in c2[len(k) + 1:])
        out[k] = v["s"] - kids
    return out


def buckets(paths, pipeline=False):
    agg = {}
    for k, s in exclusive(paths).items():
        labels = k.split(">")
        if pipeline:
            b = labels[1] if len(labels) > 1 else "other"
        else:
            b = next((name for name, ls in BUCKETS if ls & set(labels)), "other")
        agg[b] = agg.get(b, 0.0) + s
    return agg


def by_label(paths):
    agg = {}
    for k, v in paths.items():
        lab = k.split(">")[-1]
        if lab in k.split(">")[:-1]:  # 遞迴呼叫不重複計
            continue
        a = agg.setdefault(lab, {"s": 0.0, "n": 0})
        a["s"] += v["s"]
        a["n"] += v["n"]
    return agg


def summarize(runs, pipeline=False):
    good = [r for r in runs if r.get("ok")]
    if not good:
        return {"failures": len(runs)}
    bs = [buckets(r["paths"], pipeline) for r in good]
    ls = [by_label(r["paths"]) for r in good]
    names = sorted({b for x in bs for b in x})
    labels = sorted({b for x in ls for b in x})
    return {"total": {**_stats([r["total_s"] for r in good]), "cold_first": runs[0].get("total_s"),
                      "warm_median": _stats([r["total_s"] for r in good[1:]])["median"] if len(good) > 1 else None},
            "stages": {b: _stats([x.get(b, 0.0) for x in bs]) for b in names},
            "labels": {lab: {"median_s": _stats([x.get(lab, {}).get("s", 0.0) for x in ls])["median"],
                             "calls_per_run": statistics.median([x.get(lab, {}).get("n", 0) for x in ls])} for lab in labels},
            "migan_calls_per_run": statistics.median([len(r.get("migan_calls", [])) for r in good]),
            "failures": len(runs) - len(good)}


def _selftest():
    p = {"apply": {"s": 10.0, "n": 1}, "apply>expose": {"s": 7.0, "n": 1}, "apply>expose>fill_ring": {"s": 4.0, "n": 2},
         "apply>expose>fill_ring>migan": {"s": 1.0, "n": 2}, "apply>export": {"s": 2.0, "n": 1}, "apply>export>atlas.pack": {"s": 0.5, "n": 1}}
    b = buckets(p)
    assert abs(sum(b.values()) - 10.0) < 1e-9, b  # 獨占時間加總＝總時間
    assert b == {"other": 1.0, "expose": 3.0, "repair_inpaint": 4.0, "export_json": 1.5, "atlas_pack": 0.5}, b
    assert by_label(p)["migan"] == {"s": 1.0, "n": 2}
    assert _stats([5, 1, 3])["median"] == 3 and _stats(list(range(1, 21)))["p95"] == 19
    print("selftest ok")


def summary(doc):
    out = {}
    for name, c in doc["characters"].items():
        s = {}
        a = c.get("assistant") or {}
        for scen, d in (a.get("scenarios") or {}).items():
            s[f"apply_{scen}"] = {**summarize(d["runs"]), "runs": d["done"], "capped": d["capped"]}
        if a.get("replace"):
            s["replace_part"] = {**summarize(a["replace"]["runs"]), "part": a["replace"]["part"]}
        if a.get("check"):
            s["check"] = summarize(a["check"]["runs"])
        if c.get("pipeline", {}).get("runs"):
            s["pipeline"] = summarize(c["pipeline"]["runs"], pipeline=True)
        out[name] = s
    return out


# ---------- 主程序 ----------

def hardware():
    ps = ("$p=Get-CimInstance Win32_Processor; $g=Get-CimInstance Win32_VideoController | Select Name,DriverVersion,AdapterRAM;"
          "$c=Get-CimInstance Win32_ComputerSystem; $t=Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor -Filter \"Name='_Total'\";"
          "$top=Get-CimInstance Win32_PerfFormattedData_PerfProc_Process | ? {$_.Name -notin '_Total','Idle'} | sort PercentProcessorTime -desc | select -first 5 Name,PercentProcessorTime;"
          "$o=Get-CimInstance Win32_OperatingSystem;"
          "@{cpu=$p.Name; cores=$p.NumberOfCores; threads=$p.NumberOfLogicalProcessors; max_mhz=$p.MaxClockSpeed; ram_gb=[math]::Round($c.TotalPhysicalMemory/1GB,1);"
          "free_ram_gb=[math]::Round($o.FreePhysicalMemory/1MB,1); gpu=$g; cpu_load_pct=$t.PercentProcessorTime; top_processes=$top; os=$o.Caption+' '+$o.BuildNumber;"
          "power_plan=(powercfg /getactivescheme | Out-String).Trim()} | ConvertTo-Json -Depth 4")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        hw = json.loads(r.stdout)
    except ValueError:
        hw = {"error": r.stderr[-300:]}
    hw["python"] = sys.version
    try:
        import psutil  # noqa: F401
        hw["psutil"] = True
    except ImportError:
        hw["psutil"] = False
        hw["rss_note"] = "psutil 未安裝：峰值記憶體改用 Windows GetProcessMemoryInfo 的 PeakWorkingSetSize（只含 Python 行程本身，不含 Java／MI-GAN 子程序）"
    return hw


def run_child(a, mode, name, part):
    env = {**os.environ, "PYTHONPATH": str(a.src), "PYTHONIOENCODING": "utf-8",
           "C2S_ASSISTANT_CONFIG": str(Path(a.work) / "assistant.json")}
    cmd = [sys.executable, str(Path(__file__).resolve()), "--src", str(a.src), "--label", a.label, "--out", str(part),
           "--runs", str(a.runs), "--work", str(a.work), "--scenarios", a.scenarios, "--replace-runs", str(a.replace_runs),
           "--pipeline-runs", str(a.pipeline_runs), f"--{mode}", name]
    hw = hardware()  # 背景負載：這台機器同時有其他程式在跑，每個子程序前記一次
    load = {"cpu_load_pct": hw.get("cpu_load_pct"), "free_ram_gb": hw.get("free_ram_gb"), "top_processes": hw.get("top_processes")}
    part.unlink(missing_ok=True)
    t = time.perf_counter()
    sig = tree_sig(ACCEPT / name, ORIG_SRC)
    r = subprocess.run(cmd, cwd=a.work, env=env)  # cwd＝副本根目錄：pipeline 會寫 ./output/.current
    wall = round(time.perf_counter() - t, 1)
    untouched = tree_sig(ACCEPT / name, ORIG_SRC) == sig
    if r.returncode or not part.exists():
        return {"error": f"子程序 exit {r.returncode}", "wall_s": wall, "source_untouched": untouched, "load_before": load}
    return {**json.loads(part.read_text(encoding="utf-8")), "wall_s": wall, "source_untouched": untouched, "load_before": load}


STAGE_ORDER = ("animate", "expose", "repair_inpaint", "quality_check", "export_json", "atlas_pack", "viewer_publish", "prepare",
               "transaction", "stage_inputs", "fast_check", "other")
PIPE_ORDER = ("analyze", "prepare", "rig", "animate", "expose", "refine", "validate", "preview", "report", "other")


def tables(doc):
    """Markdown 表格（中位數秒數）：每個角色一列；給 PERFORMANCE_BASELINE.md 與之後的優化對照用。"""
    lines = []
    for key, order, title in (("apply_energy", STAGE_ORDER, "套用參數：energy"), ("apply_speed", STAGE_ORDER, "套用參數：speed"),
                              ("apply_four", STAGE_ORDER, "套用參數：4 個一起"), ("replace_part", STAGE_ORDER, "局部補圖 replace_part"),
                              ("pipeline", PIPE_ORDER, "完整本機流程")):
        lines += [f"\n#### {title}（中位數秒）\n", "| 角色 | 次數 | 總計 中位 | P95 | 最大 | 冷（第 1 次） | 暖 中位 | " + " | ".join(order) + " | MI-GAN 次數 | 失敗 |",
                  "|" + "---|" * (len(order) + 9)]
        for name, s in doc.get("summary", {}).items():
            x = s.get(key)
            if not x or "total" not in x:
                lines.append(f"| {name} | – | 失敗 {x.get('failures') if x else '未量測'} |" + " |" * (len(order) + 6))
                continue
            t = x["total"]
            st = [f"{x['stages'][b]['median']:.2f}" if b in x["stages"] else "–" for b in order]
            warm = f"{t['warm_median']:.1f}" if t["warm_median"] is not None else "–"
            lines.append(f"| {name} | {t['n']} | {t['median']:.1f} | {t['p95']:.1f} | {t['max']:.1f} | {t['cold_first']:.1f} | {warm} | "
                         + " | ".join(st) + f" | {x['migan_calls_per_run']:g} | {x['failures']} |")
    return "\n".join(lines)


def main():
    if "--selftest" in sys.argv:
        return _selftest()
    if "--tables" in sys.argv:
        sys.stdout.reconfigure(encoding="utf-8")
        return print(tables(json.loads(Path(sys.argv[sys.argv.index("--tables") + 1]).read_text(encoding="utf-8"))))
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, type=Path)
    ap.add_argument("--label", required=True)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--work", type=Path, default=None)
    ap.add_argument("--chars", default=",".join(CHARS))
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--skip-pipeline", action="store_true")
    ap.add_argument("--skip-profile", action="store_true")
    ap.add_argument("--scenarios", default=DEFAULT_SCENARIOS, help="套用參數情境＋check、replace，逗號分隔")
    ap.add_argument("--replace-runs", type=int, default=3)
    ap.add_argument("--pipeline-runs", type=int, default=2)
    ap.add_argument("--child", help=argparse.SUPPRESS)
    ap.add_argument("--child-pipeline", help=argparse.SUPPRESS)
    ap.add_argument("--child-profile", help=argparse.SUPPRESS)
    a = ap.parse_args()
    a.src = a.src.resolve()
    a.work = (a.work or ROOT / "output" / "work" / "perf_work" / a.label).resolve()
    for mode, fn in (("child", child_assistant), ("child_pipeline", child_pipeline), ("child_profile", child_profile)):
        if getattr(a, mode):
            a.child = getattr(a, mode)
            a.out.write_text(json.dumps(fn(a), ensure_ascii=False), encoding="utf-8")
            return
    a.work.mkdir(parents=True, exist_ok=True)
    doc = json.loads(a.out.read_text(encoding="utf-8")) if a.out.exists() else {}
    commit = subprocess.run(["git", "-C", str(a.src), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    doc.update(label=a.label, src=str(a.src), commit=commit, runs_requested=a.runs)
    doc.setdefault("started", datetime.now().isoformat(timespec="seconds"))
    doc.setdefault("hardware", hardware())
    doc.setdefault("characters", {})
    doc.setdefault("profiles", {})

    def save():
        doc["summary"] = summary(doc)
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")

    parts = a.work / "_parts"
    parts.mkdir(exist_ok=True)
    for name in [c for c in a.chars.split(",") if c]:
        c = doc["characters"].get(name, {})
        if a.force or "assistant" not in c or "error" in c["assistant"]:
            c["assistant"] = run_child(a, "child", name, parts / f"{name}.assistant.json")
            doc["characters"][name] = c
            save()
        if not a.skip_pipeline and (a.force or "pipeline" not in c or "error" in c["pipeline"]):
            c["pipeline"] = run_child(a, "child-pipeline", name, parts / f"{name}.pipeline.json")
            doc["characters"][name] = c
            save()
    if not a.skip_profile:
        for name in PROFILE_CHARS:
            if a.force or name not in doc["profiles"] or "error" in doc["profiles"][name]:
                doc["profiles"][name] = run_child(a, "child-profile", name, parts / f"{name}.profile.json")
                save()
    if a.force or "migan_bench" not in doc:
        doc["migan_bench"] = migan_bench(a.src, a.work)
    doc["finished"] = datetime.now().isoformat(timespec="seconds")
    doc["hardware_end_load"] = hardware().get("cpu_load_pct")
    save()
    print(f"寫出 {a.out}")


if __name__ == "__main__":
    main()
