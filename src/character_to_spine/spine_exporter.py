"""組出 Spine 3.8.99 JSON，並在有完整版 Spine CLI 時匯入成可編輯的 .spine 專案。

設計來源 animations.json 是 4.x 語意（rotate 用 value、每個 channel 一條絕對座標 bezier），只在這裡轉成 3.8：
rotate 鍵名 angle、曲線為正規化的 curve/c2/c3/c4（x、y 共用一條）。無法用一條曲線表示的區段在中點細分，
直到 3.8 runtime 的取樣（preview.curve38）與原曲線的差在 TOLERANCE 內（design D2、D3）。
"""
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np

from . import C2SError, NeedsInput, atlas, load_json, save_json, spine_bridge
from .preview import _bezier, _solve, curve38, wrap180
from .spine_bridge import _is_trial

DEFAULT_SPINE_VERSION = "3.8.99"  # 官方 Skeleton Viewer 3.8.99 能讀的格式；只接受 3.8.x
TRIAL_NOTE = ("偵測到的是 Spine 試用版：2026-11-23 實測 SpineTrial.com（Launcher 4.3.08，Editor 4.3.26）的 CLI 沒有 -i/-o/-r/-e 參數，"
              "官方也說明試用版不能儲存專案與匯出資料，無法產生 .spine")
CHANNELS = {"rotate": ("value",), "translate": ("x", "y"), "scale": ("x", "y")}
OUT_KEYS = {"rotate": ("angle",), "translate": ("x", "y"), "scale": ("x", "y")}
# 細分門檻（°／px／倍率）：D3 的 0.05／0.05／0.001 沿骨頭階層累積後，一張驗收圖的 happy 附件角點差 0.68px 超過世界門檻，收緊到使世界門檻成立
TOLERANCE = {"rotate": 0.01, "translate": 0.01, "scale": 0.0002}
MAX_SPLITS = 8  # 每個原始區段最多對半切幾層（1/256）。用層數不用秒數：動畫加速（motion_overrides.speed）後同一條曲線需要的層數不變
_S = np.linspace(0, 1, 121)  # 比對誤差用的曲線參數取樣點


def _check_version(spine_version):
    if not str(spine_version).startswith("3.8."):
        raise C2SError(f"只支援 Spine 3.8.x 輸出（例如 3.8.99），收到 {spine_version}")


def _split(seg, tm):
    """把 4.x 區段 (t0, t1, [(v0, c1t, c1v, c2t, c2v, v1)…]) 在時間 tm 以 de Casteljau 切成兩段。"""
    t0, t1, chans = seg
    left, right = [], []
    for v0, c1t, c1v, c2t, c2v, v1 in chans:
        s = _solve(t0, c1t, c2t, t1, tm)
        lerp = lambda a, b: a + (b - a) * s  # noqa: E731
        (a1t, a1v), (b1t, b1v), (c1t_, c1v_) = (lerp(t0, c1t), lerp(v0, c1v)), (lerp(c1t, c2t), lerp(c1v, c2v)), (lerp(c2t, t1), lerp(c2v, v1))
        (a2t, a2v), (b2t, b2v) = (lerp(a1t, b1t), lerp(a1v, b1v)), (lerp(b1t, c1t_), lerp(b1v, c1v_))
        vm = _bezier(s, v0, c1v, c2v, v1)
        left.append((v0, a1t, a1v, a2t, a2v, vm))
        right.append((vm, b2t, b2v, c1t_, c1v_, v1))
    return (t0, tm, left), (tm, t1, right)


def _fit(seg, kind):
    """3.8 只有一條正規化曲線：試 x、y 兩條正規化曲線之間的 11 個混合，回傳 3.8 取樣誤差最小的 (曲線, 誤差)。
    可精確表示時兩條曲線相同（或其一 channel 不變、誤差為 0），誤差只剩 3.8 10 段折線的近似。"""
    t0, t1, chans = seg
    norm = [[(c1t - t0) / (t1 - t0), (c1v - v0) / ((v1 - v0) or 1.0), (c2t - t0) / (t1 - t0), (c2v - v0) / ((v1 - v0) or 1.0)]
            for v0, c1t, c1v, c2t, c2v, v1 in chans]
    cands = [[a + (b - a) * w for a, b in zip(norm[0], norm[-1])] for w in np.linspace(0, 1, 11 if len(norm) > 1 else 1)]
    samples = _samples(seg, kind)  # 與候選曲線無關：11 個候選共用
    return min(((c, _max_error(samples, c)) for c in cands), key=lambda ce: ce[1])


def _samples(seg, kind):
    t0, t1, chans = seg
    out = []
    for v0, c1t, c1v, c2t, c2v, v1 in chans:
        t, v = _bezier(_S, t0, c1t, c2t, t1), _bezier(_S, v0, c1v, c2v, v1)
        out.append((v0, wrap180(v1 - v0) if kind == "rotate" else v1 - v0, (t - t0) / (t1 - t0), v))
    return out


def _max_error(samples, curve):
    err = 0.0
    for v0, dv, p, v in samples:
        err = max(err, float(np.abs(v0 + dv * curve38(curve, p) - v).max()))
    return err


def _error(seg, curve, kind):
    """3.8 取樣（10 段折線、rotate 走最短路徑）與原 4.x 三次曲線的最大差。"""
    return _max_error(_samples(seg, kind), curve)


def _convert_timeline(keys, kind, where):
    """4.x 關鍵格 → 3.8 關鍵格，回傳 (關鍵格, 新增數, 最大誤差)。"""
    chans, out_names, tol = CHANNELS[kind], OUT_KEYS[kind], TOLERANCE[kind]
    default = 1.0 if kind == "scale" else 0.0
    pts = [(k.get("time", 0), [k.get(c, default) for c in chans], k.get("curve")) for k in keys]
    out, added, worst = [], 0, 0.0

    def emit(t, vals, curve=None):
        key = ({"time": t} if t else {}) | dict(zip(out_names, vals))
        if curve == "stepped":
            key["curve"] = "stepped"
        elif curve is not None:
            key.update(zip(("curve", "c2", "c3", "c4"), curve))
        out.append(key)

    def linear(t0, v0, t1, v1):  # 線性區段只在 rotate 差 >=180° 時對半切（3.8 會走最短路徑而反向）
        nonlocal added
        if kind == "rotate" and abs(v1[0] - v0[0]) >= 180:
            tm, vm = (t0 + t1) / 2, [(v0[0] + v1[0]) / 2]
            added += 1
            linear(t0, v0, tm, vm)
            linear(tm, vm, t1, v1)
        else:
            emit(t0, v0)

    def bezier(seg, depth=0):
        nonlocal added, worst
        curve, err = _fit(seg, kind)
        if err <= tol:
            worst = max(worst, err)
            emit(seg[0], [c[0] for c in seg[2]], curve)
            return
        tm = (seg[0] + seg[1]) / 2
        if depth >= MAX_SPLITS:
            raise C2SError(f"{where}/{kind} 在 t={seg[0]:.4f}～{seg[1]:.4f}s 細分 {MAX_SPLITS} 層仍無法以 3.8 曲線表示"
                           f"（差 {err:.4f}，門檻 {tol}）")
        added += 1
        for half in _split(seg, tm):
            bezier(half, depth + 1)

    for i, (t0, v0, c) in enumerate(pts):
        if i == len(pts) - 1 or c == "stepped":
            emit(t0, v0, c)
        elif c is None:
            linear(t0, v0, pts[i + 1][0], pts[i + 1][1])
        else:
            t1, v1 = pts[i + 1][:2]
            bezier((t0, t1, [(v0[j], *c[4 * j:4 * j + 4], v1[j]) for j in range(len(chans))]))
    return out, added, worst


_CONVERTED = {}  # (動畫名稱, 內容雜湊) → 轉換結果的 JSON 字串。一次套用中 expose、export、Viewer 同步都要同一份轉換
_CONVERTED_MAX = 64


def _convert_one(an, anim):
    key = (an, hashlib.sha256(json.dumps(anim, sort_keys=True).encode()).hexdigest())
    hit = _CONVERTED.get(key)
    if hit is None:
        bones, added, worst = {}, 0, {k: 0.0 for k in TOLERANCE}
        for bone, tls in anim["bones"].items():
            bones[bone] = {}
            for kind, keys in tls.items():
                bones[bone][kind], n, w = _convert_timeline(keys, kind, f"{an}/{bone}")
                added += n
                worst[kind] = max(worst[kind], round(w, 6))
        hit = _CONVERTED[key] = json.dumps([{**anim, "bones": bones}, added, worst])
        while len(_CONVERTED) > _CONVERTED_MAX:
            del _CONVERTED[next(iter(_CONVERTED))]
    return json.loads(hit)  # 每次給新的物件：呼叫者改了也不會汙染快取


def convert_animations(anims):
    """animations.json（4.x）→ 3.8 animations，回傳 (animations, {"added_keys", "max_error"})。"""
    out, stats = {}, {"added_keys": 0, "max_error": {k: 0.0 for k in TOLERANCE}}
    for an, anim in anims.items():
        out[an], added, worst = _convert_one(an, anim)
        stats["added_keys"] += added
        for kind, w in worst.items():
            stats["max_error"][kind] = max(stats["max_error"][kind], w)
    return out, stats


def build_skeleton(workdir, spine_version=DEFAULT_SPINE_VERSION, stats=None, animations=None, rig=None):
    """stats：傳入 dict 時填入曲線轉換的新增關鍵格數與最大誤差。animations：用這份 4.x 動畫代替 animations.json（露出範圍用去掉速度的動畫）。
    rig：用這份骨架代替 rig.json（還沒寫入的網格先驗翻面）。"""
    _check_version(spine_version)
    wd = Path(workdir)
    for needed, cmd in (("rig.json", "c2s rig"), ("animations.json", "c2s animate")):
        if not (wd / needed).exists():
            raise NeedsInput(f"{wd} 缺少 {needed}，請先執行 {cmd}")
    rig = load_json(wd / "rig.json") if rig is None else rig
    anims = load_json(wd / "animations.json") if animations is None else animations
    bx, by, bw, bh = rig["bbox"]
    ox, oy = rig["origin"]
    bones = [{k: v for k, v in b.items() if k != "world" and (k in ("name", "parent") or v)} for b in rig["bones"]]
    animations, conv = convert_animations(anims)
    if stats is not None:
        stats.update(conv)
    return {
        "skeleton": {"spine": spine_version, "x": round(bx - ox, 2), "y": round(oy - (by + bh), 2),
                     "width": bw, "height": bh, "images": "./images/", "audio": ""},
        "bones": bones,
        "slots": rig["slots"],
        "skins": [{"name": "default", "attachments": {
            s["name"]: {s["attachment"]: _attachment(rig["attachments"][s["attachment"]], rig)} for s in rig["slots"]}}],
        "animations": animations,
    }


def _attachment(att, rig):
    if "mesh" in att:
        from . import mesh
        return mesh.to_spine(att, rig)
    return {k: v for k, v in att.items() if v or k in ("width", "height")}


def find_spine():
    """回傳 (執行檔路徑或 None, 是否為試用版)。偵測順序見 spine_bridge.detect。"""
    d = spine_bridge.detect()
    return d["exe"], d["trial"]


def _run(cmd, log, timeout=300):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace")
    except subprocess.TimeoutExpired:
        log.write_text(f"$ {subprocess.list2cmdline(cmd)}\nTIMEOUT after {timeout}s", encoding="utf-8")
        return None, f"逾時（{timeout} 秒）"
    except OSError as e:
        log.write_text(f"$ {subprocess.list2cmdline(cmd)}\n無法執行：{e}", encoding="utf-8")
        return None, f"無法執行 {cmd[0]}：{e}"
    log.write_text(f"$ {subprocess.list2cmdline(cmd)}\nexit={r.returncode}\n--- stdout ---\n{r.stdout}\n--- stderr ---\n{r.stderr}", encoding="utf-8")
    return r.returncode, (r.stdout + r.stderr).strip()[-600:]


def import_to_spine(json_path, spine_path, exe=None):
    """用 Spine CLI 匯入 JSON → .spine，再匯出回 JSON 比對。回傳 {status, detail, ...}。"""
    json_path, spine_path = Path(json_path), Path(spine_path)
    if exe is None:
        exe, _ = find_spine()
    if exe is None:
        return {"status": "BLOCKED", "detail": "找不到 Spine CLI。安裝並啟用完整版後，設定環境變數 SPINE_EXE 指向 Spine.com，或執行 c2s export --spine-exe <Spine.com 路徑>"}
    if _is_trial(exe):
        return {"status": "BLOCKED", "detail": TRIAL_NOTE, "exe": exe}
    out = spine_path.parent
    spine_path.unlink(missing_ok=True)
    cmd = [exe, "-i", str(json_path), "-o", str(spine_path), "-r", spine_path.stem]
    code, tail = _run(cmd, out / "spine_import.log")
    result = {"exe": exe, "command": subprocess.list2cmdline(cmd), "log": str(out / "spine_import.log")}
    if code != 0 or not spine_path.exists() or spine_path.stat().st_size == 0:
        return {**result, "status": "FAIL", "detail": f"Spine CLI 匯入失敗（exit={code}）：{tail}"}
    result.update(status="PASS", detail=f"已建立 {spine_path}（{spine_path.stat().st_size} bytes）")

    # 往返驗證：把 .spine 再匯出成 JSON，確認骨頭、插槽、動畫都還在
    rt = out / "roundtrip"
    shutil.rmtree(rt, ignore_errors=True)
    code, tail = _run([exe, "-i", str(spine_path), "-o", str(rt), "-e", "json"], out / "spine_roundtrip.log")
    exported = sorted(rt.glob("*.json")) if rt.exists() else []
    if code != 0 or not exported:
        result["roundtrip"] = {"status": "FAIL", "detail": f"重新匯出失敗（exit={code}）：{tail}"}
        return result
    a, b = load_json(json_path), load_json(exported[0])
    names = lambda d, k: sorted(x["name"] for x in d.get(k, []))
    diffs = [k for k in ("bones", "slots") if names(a, k) != names(b, k)]
    if sorted(a["animations"]) != sorted(b.get("animations", {})):
        diffs.append("animations")
    result["roundtrip"] = {"status": "FAIL" if diffs else "PASS",
                           "detail": ("不一致：" + ", ".join(diffs)) if diffs else "骨頭、插槽、動畫名稱與原始 JSON 一致"}
    return result


def export(workdir, spine_version=DEFAULT_SPINE_VERSION, spine_exe=None):
    wd = Path(workdir)
    try:  # 改寫 spine/ 之前存下 Viewer 顯示的那一版，之後 --restore 才回得去。Viewer 是選用元件，載入失敗不擋輸出
        from . import viewer_bridge
        viewer_bridge.remember(wd)
    except Exception:  # noqa: BLE001
        pass
    settings = load_json(wd / "parts.json").get("mesh") if (wd / "parts.json").exists() else None
    if settings:  # 沒設定過 Mesh 的專案不經過 mesh 模組。圖層到這裡才定案（expose 之後）：網格建在最後的圖層上
        from . import mesh
        mesh.rebuild(wd, settings)
    conv = {}
    data = build_skeleton(wd, spine_version, conv)
    out = wd / "spine"
    images = out / "images"
    images.mkdir(parents=True, exist_ok=True)
    names = [slot["attachment"] for slot in data["slots"]]
    for stale in [p for p in images.iterdir() if p.is_file() and p.stem not in names]:
        stale.unlink()
    written = False
    for n in names:  # 內容沒變的檔案不重寫（修改時間不變）
        written |= atlas.write_if_changed(images / f"{n}.png", (wd / "layers" / f"{n}.png").read_bytes())
    packed = atlas.pack(out, names)
    written |= packed["written"]
    pages = {Path(p).name for p in packed["pages"]}
    for stale in out.glob("character*.png"):  # 頁數變少：新 Atlas 不再列的舊貼圖頁不能留著被交付或發佈
        if re.fullmatch(r"character\d*\.png", stale.name) and stale.name not in pages:
            stale.unlink()
            written = True
    json_path = out / "character.json"  # 最後寫：開著的 Viewer 不會讀到新 JSON 配舊 Atlas
    # Viewer 只看 JSON／Atlas 的修改時間：貼圖變了 JSON 內容相同也要重寫，Viewer 才會重新載入
    if written or not (json_path.is_file() and json_path.read_text(encoding="utf-8") == json.dumps(data, ensure_ascii=False, indent=2)):
        save_json(json_path, data, force=True)
        # 輸出真的變了，舊的品質報告才失效；內容相同的重新匯出（例如 c2s export --to）不動它
        (wd / "quality" / "quality_report.json").unlink(missing_ok=True)
    report = {"json": str(json_path), "spine_version": spine_version, **conv,
              "spine_import": import_to_spine(json_path, out / "character.spine", spine_exe)}
    save_json(wd / "export_report.json", report)
    return {"status": "ok", **report}
