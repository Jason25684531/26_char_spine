"""Assistant 服務層：UI 與核心之間唯一的一層（不含 Qt）。介面見 API.md。每個函式回傳 dict，不把例外丟給 UI。"""
import filecmp
import functools
import hashlib
import json
import os
import re
import ssl
import subprocess
import tempfile
import traceback
import urllib.error
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image

from character_to_spine import (C2SError, NeedsInput, ProjectBusy, __version__, incremental, load_json, pipeline,
                                project_lock, save_json, seethrough, spine38_runtime, viewer_bridge)
from character_to_spine.animation_builder import MOTIONS, duration
from character_to_spine.deliver import deliver
from character_to_spine.doctor import doctor, shared_runtime
from character_to_spine.exposure import SOURCE_LABELS
from character_to_spine.image_processor import _apply_override, _only_these, composite, finished, prepare
from character_to_spine.quality import check as quality_check
from character_to_spine.spine_exporter import export
from character_to_spine.validator import HAPPY_MIN_SECONDS, validate
from character_to_spine.workdir_snapshot import in_scope, outside_overrides, rollback as _rollback, snapshot as _snapshot

try:
    from character_to_spine import mesh as _mesh
except ImportError:  # 核心還沒有網格功能：介面停用網格區並說明原因
    _mesh = None

STAGES = ("analyze", "prepare", "rig", "animate", "expose", "export", "validate")
OUTPUTS = {"analyze": "analysis.json", "prepare": "metadata.json", "rig": "rig.json", "animate": "animations.json",
           "expose": "expose/state.json", "export": "spine/character.json", "validate": "validation_report.json"}
PARAMS = {"energy": {"label": "動作幅度", "min": 0.0, "max": 2.5, "default": 1.0},
          "hair": {"label": "頭髮擺動", "min": 0.0, "max": 2.5, "default": 1.0},
          "body": {"label": "身體彈性", "min": 0.0, "max": 2.5, "default": 1.0},
          "speed": {"label": "動畫速度", "min": 0.5, "max": 2.0, "default": 1.0}}
BUSY = "這個專案正在執行另一個工作"
NO_TOOLS = "這台電腦缺少可用的 Java 或 Skeleton Viewer"
TOOLS_NEXT = "到「環境設定」按「下載並安裝 Viewer／Java」，裝好後再按「開啟 Viewer」"
# 核心訊息裡給命令列的做法會被 plain() 拿掉：這些錯誤改給主畫面上做得到的下一步
NEXT_FOR = {"（改過了）": "按「一鍵生成角色」重新拆圖，改過的部件設定才會生效",
            "3.8 曲線": "把剛才調大的參數調小一點後再套用"}
HISTORY = "assistant_history.json"  # 每個 Viewer 發佈版本對應的 motion_overrides（還原時參數跟著回去）
# 與 install.ps1 相同的釘選值
VIEWER_URL = "https://esotericsoftware.com/files/sv/skeletonViewer-3.8.99.jar"
JRE_NAME = "jdk-17.0.21.1+2-jre"
JRE_URL = ("https://github.com/adoptium/temurin17-binaries/releases/download/jdk-17.0.21.1%2B2/"
           "OpenJDK17U-jre_x64_windows_hotspot_17.0.21.1_2.zip")
JRE_SHA256 = "739d8f2fd286dc2736d55cc8c9260980baefd275ad48cda242335bb0f08e0795"


class _Busy(Exception):
    pass


class _Cancelled(Exception):
    """一鍵生成在這個階段開始前被取消。"""


def _next(e, default):
    return next((step for key, step in NEXT_FOR.items() if key in str(e)), default)


def _safe(fn):
    """邊界：核心的例外一律轉成 dict。"""
    @functools.wraps(fn)
    def wrap(*a, **k):
        try:
            return fn(*a, **k)
        except (_Busy, ProjectBusy) as e:  # ProjectBusy：Viewer 同步鎖（spine/.viewer.lock）被占用
            return {"status": "BLOCKED", "message": str(e) or BUSY, "next": "等目前的工作完成後再試"}
        except NeedsInput as e:
            return {"status": "needs_input", "message": str(e), "next": _next(e, "依訊息補上資料後再執行")}
        except C2SError as e:
            return {"status": "FAIL", "message": str(e), "next": _next(e, "依訊息修正後再試")}
        except Exception as e:  # noqa: BLE001 — UI 不能因為未預期的錯誤當掉
            return {"status": "FAIL", "message": f"未預期的錯誤：{e}", "next": "把 detail 的內容回報給開發者",
                    "detail": traceback.format_exc()}
    return wrap


class _lock:
    """同一工作目錄同時只允許一個寫入者：與 CLI、Agent 共用核心的專案鎖（跨行程）。"""
    def __init__(self, wd):
        self.cm = project_lock(wd, "Assistant")

    def __enter__(self):
        try:
            self.cm.__enter__()
        except ProjectBusy as e:
            raise _Busy(str(e)) from None

    def __exit__(self, *exc):
        return self.cm.__exit__(*exc)


def _steps(plan, progress, cancelled):
    """plan：[(階段, 訊息, 函式)]。每個階段開始前檢查取消。回傳 (結果 dict, 取消時的回傳或 None)。"""
    out = {}
    for i, (name, msg, call) in enumerate(plan):
        if cancelled and cancelled():
            return out, {"status": "cancelled", "message": f"已取消：{name} 之前停下，已完成 {len(out)} 個階段",
                         "done": list(out), "steps": out}
        if progress:
            progress(name, i / len(plan), msg)
        out[name] = call()
        if isinstance(out[name], dict) and out[name].get("status") == "cancelled":  # 階段自己在內部的階段之間停下
            return out, {"status": "cancelled", "message": "已取消：在階段之間停下", "done": list(out), "steps": out}
    if progress:
        progress("done", 1.0, "完成")
    return out, None


ROLLED_BACK = "已還原到操作前"
WD_SAVED, WD_CREATED, OV_SAVED = "assistant_workdir", "assistant_created.json", "assistant_overrides"


def _keep_workdir(wd, snap, keep):
    """這次操作改到的檔案（spine/ 以外，例如 layers/、metadata.json、圖片旁的 overrides/）把舊版存進這次發佈的 history 資料夾
    （跟著 history 的 20 份上限清理），還原那一版時一起放回：工作目錄的圖層＝Viewer 顯示的版本。"""
    wd, keep = Path(wd), Path(keep)
    odir = outside_overrides(wd)
    where = lambda p: (WD_SAVED, p.relative_to(wd)) if p.is_relative_to(wd) else (OV_SAVED, p.relative_to(odir))
    for p, data in snap.items():
        if p.is_relative_to(wd / "spine") or (odir is None and not p.is_relative_to(wd)):
            continue
        if not p.is_file() or p.read_bytes() != data:
            tag, rel = where(p)
            (keep / tag / rel).parent.mkdir(parents=True, exist_ok=True)
            (keep / tag / rel).write_bytes(data)
    created = {WD_SAVED: [], OV_SAVED: []}
    for p in in_scope(wd):
        if p not in snap and not p.is_relative_to(wd / "spine"):
            tag, rel = where(p)
            created[tag].append(rel.as_posix())
    save_json(keep / WD_CREATED, created)


def _transaction(wd, plan, ok_msg, progress, cancelled):
    """依序執行 plan；任何階段失敗或取消，就把工作目錄還原到開始前，回傳 FAIL／cancelled。
    Viewer 同步成功時，把這次改到的工作目錄檔案舊版存進這次的 history（_keep_workdir）。"""
    snap = _snapshot(wd)
    try:
        steps, stop = _steps(plan, progress, cancelled)
        r = stop or _result(steps, ok_msg)
    except Exception as e:  # noqa: BLE001 — 先還原再回報
        r = {"status": "FAIL", "message": str(e) if isinstance(e, C2SError) else f"未預期的錯誤：{e}",
             "next": _next(e, "依訊息修正後再試"), **({} if isinstance(e, C2SError) else {"detail": traceback.format_exc()})}
    if r["status"] in ("FAIL", "cancelled"):
        failed = _rollback(wd, snap)
        if failed:
            r["status"] = "FAIL"
            r["message"] = (f"{r['message']}；還原時這些檔案沒有還原成功（可能被其他程式開著）：{'、'.join(failed)}。"
                            "其餘檔案已還原，Viewer 仍顯示上一版")
            r["next"] = "關閉開著這些檔案的程式（例如影像編輯器）後，重新執行剛才的操作"
        else:
            r["message"] = f"{r['message']}；{ROLLED_BACK}，Viewer 仍顯示上一版"
    elif r.get("steps", {}).get("viewer", {}).get("status") == "PASS" and r["steps"]["viewer"].get("history"):
        _keep_workdir(wd, snap, r["steps"]["viewer"]["history"])
    return r


# ---------- 設定檔 ----------

def _config_path():
    return Path(os.environ.get("C2S_ASSISTANT_CONFIG") or
                Path(os.environ.get("APPDATA", Path.home())) / "character-to-spine" / "assistant.json")


def _config():
    p = _config_path()
    try:
        return load_json(p)
    except (OSError, ValueError):
        return {}


def recent():
    """設定檔是外部資料：缺 workdir、格式不對或資料夾已不存在的項目略過。"""
    rows = _config().get("recent", [])
    if not isinstance(rows, list):
        return []
    return [r for r in rows if isinstance(r, dict) and isinstance(r.get("workdir"), str)
            and r["workdir"] and Path(r["workdir"]).is_dir()]


@_safe
def remember(workdir, image=None):
    cfg = _config()
    wd = str(Path(workdir).resolve())
    image = image or _image(Path(wd))
    rows = [r for r in recent() if r["workdir"] != wd]
    cfg["recent"] = [{"workdir": wd, "image": str(image) if image else None,
                      "time": datetime.now().isoformat(timespec="seconds")}, *rows][:20]
    save_json(_config_path(), cfg)
    return {"status": "ok", "message": "已加入最近專案"}


def window_layout():
    """主視窗的分隔條位置（APP 存的內容由 APP 自己檢查）；不是物件就當作沒有。"""
    raw = _config().get("layout")
    return raw if isinstance(raw, dict) else {}


@_safe
def save_window_layout(layout):
    cfg = _config()
    cfg["layout"] = layout
    save_json(_config_path(), cfg)
    return {"status": "ok", "message": "已記住版面"}


def _apply_tools():
    for key, env in (("java", "C2S_JAVA"), ("viewer_jar", "C2S_SKELETON_VIEWER")):
        v = _config().get("tools", {}).get(key)
        if v and Path(v).is_file():
            os.environ[env] = v


@_safe
def set_tool_paths(java=None, viewer_jar=None):
    if java and not Path(java).is_file():
        return {"status": "FAIL", "message": f"找不到 Java：{java}", "next": "指定 java.exe 或 javaw.exe 的完整路徑"}
    if viewer_jar and not Path(viewer_jar).is_file():
        return {"status": "FAIL", "message": f"找不到這個檔案：{Path(viewer_jar).name}", "next": "重新選擇官方 skeletonViewer-3.8.99.jar，或按「下載並安裝 Viewer／Java」"}
    if viewer_jar and spine38_runtime._sha256(viewer_jar) != spine38_runtime.VIEWER_SHA256:
        return {"status": "FAIL", "message": f"{viewer_jar} 不是官方 Skeleton Viewer 3.8.99（SHA-256 不符）",
                "next": "改用官方原始檔，或按「下載並安裝」"}
    cfg = _config()
    tools = cfg.setdefault("tools", {})
    for k, v in (("java", java), ("viewer_jar", viewer_jar)):
        if v:
            tools[k] = str(Path(v).resolve())
    save_json(_config_path(), cfg)
    _apply_tools()
    return {"status": "ok", "message": "已設定工具路徑", "tools": tools}


def _output_root():
    """沒選過時固定在使用者的「文件」底下，不隨 Assistant 啟動時的目前資料夾改變。"""
    return Path(_config().get("out_root") or Path.home() / "Documents" / "Character-to-Spine")


def out_root(path=None):
    """新專案的輸出位置（使用者在介面選的）。給 path 時記下來；回傳目前的值。"""
    if path:
        cfg = _config()
        cfg["out_root"] = str(Path(path).resolve())
        save_json(_config_path(), cfg)
    return str(_output_root())


# ---------- 專案 ----------

def _image(wd):
    """工作目錄對應的原圖：parts.json 記的來源旁、metadata 的檔名。"""
    for r in recent():  # 匯入時記下的原圖（專案搬移、原圖不在工作目錄旁時用）
        if r["workdir"] == str(wd.resolve()) and r.get("image") and Path(r["image"]).is_file():
            return Path(r["image"])
    for name in ("parts.json", "metadata.json", "analysis.json"):
        p = wd / name
        if p.exists():
            doc = load_json(p)
            src = doc.get("source")
            if name == "parts.json" and src and doc.get("image"):
                cand = Path(src).parent / doc["image"]
                if cand.is_file():
                    return cand
            img = doc.get("image")
            if img and Path(img).is_file():
                return Path(img)
    return None


@_safe
def new_project(image, out_root=None):
    image = Path(image)
    if not image.is_file():
        return {"status": "FAIL", "message": f"找不到圖片：{image}", "next": "選擇 PNG 或 JPG 角色圖"}
    root = Path(out_root or _output_root()).resolve()
    wd, n = root / image.stem, 2
    # 同檔名的另一張圖（美術常用 hero.png）：舊資料夾是別的角色，改用 hero-2、hero-3…，不覆蓋它。
    # 舊專案的原圖被搬走時認不出是哪張圖，也不沿用
    while wd.is_dir() and any(wd.iterdir()) and not ((old := _image(wd)) and filecmp.cmp(old, image, shallow=False)):
        wd, n = root / f"{image.stem}-{n}", n + 1
    wd.mkdir(parents=True, exist_ok=True)
    remember(wd, image.resolve())
    return {"status": "ok", "message": f"工作目錄：{wd}", "workdir": str(wd), "image": str(image.resolve())}


def stages(workdir):
    return {s: stage_output(workdir, s) is not None for s in STAGES}


def stage_output(workdir, stage):
    """階段的完成標記（不存在時 None）。High Quality 發佈時刪掉 expose/state.json，改認 hq/report.json。"""
    names = (OUTPUTS[stage], "hq/report.json") if stage == "expose" else (OUTPUTS[stage],)
    return next((Path(workdir) / n for n in names if (Path(workdir) / n).exists()), None)


def can_run(workdir, stage):
    wd = Path(workdir)
    if stage not in STAGES:
        return False, f"沒有這個階段：{stage}"
    if stage == "analyze":
        return (True, "") if _image(wd) or (wd / "source_rgba.png").exists() else (False, "找不到原圖")
    if stage == "prepare" and not (wd / "parts.json").exists():
        return False, "還沒有 parts.json：請用 Agent 產生或提供 parts.json"
    prev = STAGES[STAGES.index(stage) - 1]
    return (True, "") if stages(wd)[prev] else (False, f"需要先完成 {prev}")


def _motions(wd):
    p = wd / "animations.json"
    return list(load_json(p)) if p.exists() else []


@_safe
def open_project(workdir):
    wd = Path(workdir).resolve()
    if not wd.is_dir():
        return {"status": "FAIL", "message": f"找不到工作目錄：{wd}", "next": "重新選擇圖片建立專案"}
    meta = load_json(wd / "metadata.json") if (wd / "metadata.json").exists() else {}
    image = _image(wd)
    remember(wd, image)
    return {"status": "ok", "message": f"已開啟 {wd.name}", "workdir": str(wd), "image": str(image) if image else None,
            "name": wd.name, "stages": stages(wd), "motions": _motions(wd),
            "parts": [p["name"] for p in sorted(meta.get("parts", []), key=lambda p: p["z"])],
            "params": get_params(wd), "viewer": viewer_status(wd), "has_parts_json": (wd / "parts.json").exists(),
            "defects": defects(wd)}


# ---------- 參數（單一事實來源：parts.json 的 motion_overrides） ----------

def get_params(workdir):
    wd = Path(workdir)
    ov = load_json(wd / "parts.json").get("motion_overrides", {}) if (wd / "parts.json").exists() else {}
    return {m: {k: float(ov.get(m, {}).get(k, spec["default"])) for k, spec in PARAMS.items()}
            for m in (_motions(wd) or ["idle", "happy"])}


_write_overrides = incremental.write_overrides


@_safe
def set_param(workdir, motion, name, value):
    wd = Path(workdir)
    if motion not in MOTIONS or name not in PARAMS:
        return {"status": "FAIL", "message": f"不支援的參數 {motion}.{name}", "next": f"動作：{'、'.join(MOTIONS)}；參數：{'、'.join(PARAMS)}"}
    if not (wd / "parts.json").exists():
        return {"status": "needs_input", "message": "還沒有 parts.json，無法調整參數", "next": "先執行一鍵生成"}
    with _lock(wd):
        _write_params(wd, {motion: {name: value}})
    return {"status": "ok", "message": f"{motion} 的{PARAMS[name]['label']}" + ("已還原預設" if value is None else f"設為 {clamp(name, value)}"),
            "params": get_params(wd)}


def _refuse_params(wd, changes):
    """changes 不能寫入時回結果 dict，可以時回 None。"""
    bad = [f"{m}.{n}" for m, t in changes.items() for n in t if m not in MOTIONS or n not in PARAMS]
    if bad:
        return {"status": "FAIL", "message": f"不支援的參數：{'、'.join(bad)}", "next": "重新開啟專案後再調整"}
    if not (wd / "parts.json").exists():
        return {"status": "needs_input", "message": "還沒有部件設定，無法調整參數", "next": "先按「一鍵生成角色」"}
    return None


def clamp(name, value):
    spec = PARAMS[name]
    return round(min(spec["max"], max(spec["min"], float(value))), 3)


def _write_params(wd, changes):
    """changes 夾在範圍內合併進 parts.json 的 motion_overrides，一次寫入。呼叫者持有專案鎖。"""
    ov = load_json(wd / "parts.json").get("motion_overrides", {})
    for motion, table in changes.items():
        cur = ov.setdefault(motion, {})
        for name, value in table.items():
            if value is None:
                cur.pop(name, None)
            else:
                cur[name] = clamp(name, value)
        if not cur:
            ov.pop(motion)
    _write_overrides(wd, ov)


# ---------- 工作 ----------

def _mark_published(wd, history=None):
    """記下 Viewer 目前顯示那一版的參數；history＝這次發佈前被存起來的版本，記下它當時的參數，還原時用。"""
    hist = Path(wd) / HISTORY
    h = load_json(hist) if hist.exists() else {}
    if history:
        h.setdefault("by_history", {})[Path(history).name] = h.get("published")
    # history 只留最近幾份（viewer_bridge._prune_history）：已刪掉的版本不再記
    h["by_history"] = {k: v for k, v in h.get("by_history", {}).items() if (Path(wd) / "spine" / "history" / k).is_dir()}
    pj = Path(wd) / "parts.json"
    h["published"] = load_json(pj).get("motion_overrides", {}) if pj.exists() else {}
    save_json(hist, h)


def _open_viewer(wd, desktop=None):
    r = viewer_bridge.open_viewer(wd, desktop=desktop)
    if r.get("status") == "PASS" and Path(wd).is_dir():  # 開啟時發佈的就是目前參數：第一次同步後的還原才回得去
        _mark_published(wd)
    return r


def _sync(wd):
    r = viewer_bridge.sync(wd)
    if r.get("status") == "PASS":
        _mark_published(wd, r["history"])
    return r


def _result(steps, ok_msg):
    v = steps.get("viewer", {})
    st = v.get("status", "ok")
    if st in ("PASS", "unchanged", "ok"):
        return {"status": "ok", "message": ok_msg, "steps": steps}
    if st == "BLOCKED":  # export 已把新結果寫進 spine/（同步只是沒有發佈、沒存 history）：匯出拿到的與目前參數一致，只是 Viewer 沒更新
        return {"status": "BLOCKED", "message": f"{ok_msg}，輸出的 Spine 檔已更新；但{NO_TOOLS}，Viewer 沒有更新",
                "next": TOOLS_NEXT, "steps": steps}
    return {"status": "FAIL", "message": f"Viewer 同步失敗：{v.get('detail', st)}", "next": "按「品質檢查」查看原因；Viewer 仍顯示上一版",
            "steps": steps}


@_safe
def generate(workdir_or_image, motions=("happy",), engine="auto", viewer=True, progress=None, cancelled=None, image=None):
    """傳工作目錄（可另給 image＝原圖，例如使用者自選輸出位置的新專案）或圖片（工作目錄用預設的 ./output/<圖檔名>）。"""
    p = Path(workdir_or_image)
    wd, image = (p.resolve(), Path(image) if image else _image(p)) if p.is_dir() else (None, p)
    if image is None or not image.is_file():
        return {"status": "FAIL", "message": "找不到這個專案的原圖", "next": "用「匯入角色圖片」重新選擇這張圖"}
    if not (image.with_name(image.stem + ".parts.json").is_file() or (wd and (wd / "parts.json").is_file())):
        return {"status": "needs_input", "workdir": str(wd) if wd else None,
                "message": "這張新圖片還沒有部件設定（parts.json）：需要 Agent（Claude Code／Codex）分析圖片，或提供 parts.json",
                "next": "用「Agent 產生 parts.json」，或把 <圖片>.parts.json 放在圖片旁後重試"}
    wd = wd or Path(new_project(image)["workdir"])
    if cancelled and cancelled():
        return {"status": "cancelled", "message": "已取消，尚未開始", "done": []}
    note = ""
    names = [n for n, _ in pipeline.STAGES]

    def before_stage(name):  # 階段之間：回報進度、檢查取消
        if cancelled and cancelled():
            raise _Cancelled(name)
        if progress:
            progress(name, 0.95 * names.index(name) / len(names), f"產生中：{name}")
    with _lock(wd):
        snap = _snapshot(wd)  # 取消時還原；同步後把改到的工作目錄檔案舊版存進 history（_keep_workdir）
        try:
            run = lambda eng: pipeline.run(image, ",".join(motions), workdir=wd, resume=True, engine=eng, viewer=False,
                                           before_stage=before_stage)
            try:
                r = run(engine)
            except seethrough.ResourceShort as e:
                if engine != "auto":
                    raise
                # 核心 auto 遇到記憶體不足刻意不退回（不把暫時狀況當成做完）；Assistant 改用基本引擎並在訊息說明
                note = "（電腦記憶體不足，這次使用基本拆圖引擎）"
                if progress:
                    progress("analyze", 0.0, f"See-through 記憶體不足（{e}），這次使用基本拆圖引擎")
                r = run("legacy")
        except _Cancelled as e:
            failed = _rollback(wd, snap)
            return {"status": "FAIL" if failed else "cancelled", "done": names[:names.index(str(e))],
                    "message": f"已取消：{e} 之前停下；" + (f"這些檔案沒有還原成功：{'、'.join(failed)}" if failed else ROLLED_BACK)}
        if r["status"] == "needs_input":
            return {**r, "message": r["message"], "next": "用「Agent 產生 parts.json」，或把 <圖片>.parts.json 放在圖片旁後重試"}
        if r["status"] == "unsupported":
            return {**r, "status": "FAIL", "message": f"這張圖超出支援範圍：{r['reason']}", "next": "換一張人形或 Q 版角色圖"}
        if viewer:
            if progress:
                progress("viewer", 0.95, "同步到 Skeleton Viewer")
            running = viewer_bridge._running(viewer_bridge._state(wd))
            v = _sync(wd)  # 先同步（Viewer 沒開也可以）：拿到 history 才能存進操作前的工作目錄檔案
            if v.get("status") == "PASS" and v.get("history"):
                _keep_workdir(wd, snap, v["history"])
            if not running and v.get("status") != "FAIL":
                v = _open_viewer(wd)
            r.setdefault("steps", {})["viewer"] = v
        if progress:
            progress("done", 1.0, "完成")
    if r["status"] == "PASS":
        return {**r, "message": "生成完成，驗收全部通過" + note}
    vr = load_json(wd / "validation_report.json") if (wd / "validation_report.json").exists() else {}
    bad = [c for c in vr.get("checks", []) if c.get("status") in ("FAIL", "BLOCKED")]
    raw = "；".join(f"{c['check']}：{c['status']}" + (f"（{c['detail']}）" if c.get("detail") else "") for c in bad)
    problems = "、".join(dict.fromkeys(e["problem"] for e in explain_checks([{**c, "name": c["check"]} for c in bad])))
    if (wd / "spine" / "character.json").exists():
        issue = f"有 {len(bad)} 項待優化或待處理：{problems}" if bad else "驗收尚未完成"
        return {**r, "status": "warning", "message": f"角色已生成，{issue}{note}", "next": "按「品質檢查」查看逐項結果",
                "detail": raw}
    return {**r, "status": "FAIL", "message": "生成失敗：" + (problems or str(r.get("message", r["status"]))) + note,
            "next": "按「品質檢查」查看原因", "detail": raw}


def apply_params(workdir, progress=None, cancelled=None, no_cache=False, changes=None, mesh=None):
    """改過的參數一次套用：一個交易、一次匯出、一次 Viewer 同步。輸入沒變的階段沿用（incremental）；no_cache＝全部重做。
    changes＝{motion: {name: 數值或 None（回到預設）}}，數值夾在範圍內，在交易裡寫入 parts.json：失敗或取消時 parts.json 跟著快照回到操作前。
    mesh＝mesh.configure 的參數 {enabled, target, mode, per_part}：在同一個交易與專案鎖裡、動畫參數寫入之後執行。"""
    refused = (_refuse_params(Path(workdir), changes) if changes else None) or (_refuse_mesh(mesh) if mesh else None)
    if refused:
        return refused
    r = _apply_params(workdir, progress, cancelled, no_cache, changes, mesh)
    if r["status"] == "FAIL" and "steps" not in r:  # 重算本身失敗（實測：Happy 速度 200% 時 3.8 曲線無法表示某段位移）
        r["next"] = "這組參數目前做不出來：把剛調整的滑桿調小一點，或按滑桿旁的「還原」。Viewer 仍顯示上一版"
    if Path(workdir).is_dir():
        r["params"] = get_params(workdir)  # 操作後（失敗或取消時是還原後）的參數：UI 依此判斷這批值是否已寫入、把滑桿移回
        if _mesh is not None:
            r["mesh"] = mesh_status(workdir)
    return r


# 範圍以核心為準；核心沒有網格功能時這個範圍用不到（網格區整個停用）
MESH_RANGE = (_mesh.MIN_TARGET, _mesh.MAX_TARGET) if _mesh is not None else (100, 3000)
NO_MESH = "這個版本的核心還沒有網格功能"


def _refuse_mesh(mesh):
    if _mesh is None:
        return {"status": "needs_input", "message": NO_MESH, "next": "更新到含網格功能的版本；其他功能照常可用"}
    target = mesh.get("target", 2000)
    if not MESH_RANGE[0] <= target <= MESH_RANGE[1]:
        return {"status": "needs_input", "message": f"網格面數要在 {MESH_RANGE[0]:,}～{MESH_RANGE[1]:,} 之間（目前是 {target}）",
                "next": "把面數調回範圍內再套用"}
    return None


@_safe
def mesh_status(workdir):
    """目前的網格設定與實際面數（唯讀）；核心沒有網格功能時 status＝unavailable。
    核心的 status 停用時 target 為 None、也不帶 mode／per_part：設定取自 parts.json 的 mesh（設計 D5），介面才有值可顯示。"""
    if _mesh is None:
        return {"status": "unavailable", "message": NO_MESH, "next": "更新到含網格功能的版本；其他功能照常可用"}
    wd = Path(workdir)
    pj = wd / "parts.json"
    cfg = {"target": 2000, "mode": "adaptive", "per_part": {},
           **((load_json(pj).get("mesh") or {}) if pj.exists() else {})}
    return {**_mesh.status(wd), **{k: cfg[k] for k in ("target", "mode", "per_part")}}


@_safe
def mesh_preview(workdir):
    """{部件: {vertices, triangles}}（原圖座標），給預覽畫網格線。"""
    return _mesh.preview(Path(workdir)) if _mesh is not None else {}


@_safe
def _apply_params(workdir, progress, cancelled, no_cache=False, changes=None, mesh=None):
    wd = Path(workdir)
    with _lock(wd):
        motions = ",".join(_motions(wd)) or "happy"

        def update():
            if changes:  # 快照之後才寫：還原時 parts.json 回到操作前
                _write_params(wd, changes)
            if mesh:
                _mesh.configure(wd, **mesh)
            return incremental.update(wd, progress, cancelled, no_cache, motions)

        def viewer():
            if progress:
                progress("viewer", 0.95, "同步到 Viewer")
            return _sync(wd)
        r = _transaction(wd, [("update", "", update), ("viewer", "", viewer)], "已套用參數", None, cancelled)
    steps = r.get("steps") or {}
    if "update" in steps:  # 各階段（重做或沿用）攤平成 animate／expose／export，與 viewer 並列
        inner = steps.pop("update")
        r["steps"] = {**inner.get("steps", {}), **steps}
        if r["status"] == "cancelled":
            r["done"] = inner.get("done", [])
    if progress and r["status"] not in ("FAIL", "cancelled"):
        progress("done", 1.0, "完成")
    return r


def speed_note(workdir, motion, speed):
    """這個速度會讓動畫短於品質檢查下限時的提示；下限取自 validator（目前只有 happy 有下限）。"""
    wd = Path(workdir)
    if motion != "happy" or not speed or not (wd / "animations.json").exists():
        return ""
    anim = load_json(wd / "animations.json").get(motion)
    if not anim:
        return ""
    length = duration(anim) * get_params(wd).get(motion, {}).get("speed", 1.0) / speed
    return (f"此速度下 Happy 為 {length:.1f} 秒，低於品質檢查的 {HAPPY_MIN_SECONDS} 秒（品質檢查會列為待優化，請把速度調低）"
            if length < HAPPY_MIN_SECONDS - 1e-6 else "")


QUALITY_MODES = {"standard": "Standard", "high": "High Quality"}  # 核心 quality 參數（設計 D8）


def _part_job(wd, part, first, ok_msg, progress, cancelled, expand=False, quality="standard"):
    """局部操作共用的交易：first＝[(階段, 訊息, 函式)] → 露出圈 → 匯出 → 同步；只改寫這個部件（設計 D4），
    全部重算會改變的相鄰部件列在 affected，expand＝「一併更新相鄰部件」才改寫它們。失敗、取消或被品質檢查擋下時回到操作前。"""
    blocked = {}

    def expose():
        try:
            return pipeline.expose_part(wd, [part], expand, quality=quality)
        except pipeline.Blocked as e:  # 有必要缺陷：核心不發布，交易把這次改的檔案還原
            blocked.update(e.result)
            raise
    with _lock(wd):
        r = _transaction(wd, [*first, ("expose", "重算露出範圍", expose),
                              ("export", "輸出 Spine 3.8", lambda: export(wd)),
                              ("viewer", "同步到 Viewer", lambda: _sync(wd))], ok_msg, progress, cancelled)
    ex = r.get("steps", {}).get("expose", {})
    r["affected"] = ex.get("affected", [])
    if blocked and ROLLED_BACK in r["message"]:  # 還原失敗時保留 FAIL 與沒還原的檔案清單
        bad = blocked.get("defects", [])
        layer = Path(wd) / blocked["candidates"] / "layers" / f"{part}.png" if blocked.get("candidates") else None
        r.update(status="BLOCKED", defects=bad, affected=blocked.get("affected", []),
                 candidate=str(layer) if layer and layer.is_file() else None,
                 message="沒有套用，Viewer 與部件維持上一版：" + "；".join(
                     f"{part_label(d['part'])}：{explain_defect(d)}" for d in bad),
                 next="一併更新相鄰部件後再做一次" if all(d["kind"] == "uncovered" for d in bad)
                 else "換一個補圖來源或修正後的圖再試；問題位置已在預覽中框出")
    elif r["status"] == "ok" and r["affected"]:
        r["message"] += f"（相鄰部件 {'、'.join(r['affected'])} 的補圖圈沒有更新，需要時勾選「一併更新相鄰部件」）"
    return r


@_safe
def replace_part(workdir, part, png, progress=None, cancelled=None, expand=False, quality="standard"):
    """人工替換：以修好的 PNG 取代這個部件。"""
    wd = Path(workdir)
    return _part_job(wd, part, [("prepare", f"替換部件 {part}", lambda: prepare(wd, replace={part: str(png)}))],
                     f"已替換部件 {part}", progress, cancelled, expand, quality)


@_safe
def resplit_part(workdir, part, progress=None, cancelled=None, expand=False, quality="standard"):
    """重新拆圖：核心 prepare 強制重切這個部件；其他部件的圖層與紀錄用與局部替換相同的機制（_only_these）放回原樣。"""
    wd = Path(workdir)

    def cut():
        if not finished(wd):
            return prepare(wd, only=part)
        with _only_these(wd, {part}):
            return prepare(wd, only=part)
    return _part_job(wd, part, [("prepare", f"重新拆圖 {part}", cut)], f"已重新拆圖 {part}", progress, cancelled, expand, quality)


@_safe
def repair_part(workdir, part, progress=None, cancelled=None, expand=False, quality="standard"):
    """重新補圖（本機來源）：只重算這個部件的露出圈補圖，再匯出、同步。"""
    wd = Path(workdir)
    layer = wd / "layers" / f"{part}.png"
    before = layer.read_bytes() if layer.is_file() else None
    r = _part_job(wd, part, [], f"已重新補圖 {part}", progress, cancelled, expand, quality)
    if r["status"] == "ok" and before is not None and layer.is_file() and layer.read_bytes() == before:
        r.update(status="unchanged", message=f"重新補圖的結果與目前相同：{part_label(part)}沒有變化")
    return r


def check_candidate(workdir, part, png):
    """(能不能套用, 原因)：用核心放人工修補圖的同一個檢查（讀得到、不是全透明、尺寸能定位）。"""
    wd = Path(workdir)
    try:
        meta = load_json(wd / "metadata.json")
        entry = dict(next(e for e in meta["parts"] if e["name"] == part))
        _apply_override(Path(png), entry, tuple(meta["canvas"]))
    except StopIteration:
        return False, f"找不到部件 {part}"
    except (C2SError, OSError, ValueError) as e:
        return False, plain(str(e)) or "這張圖無法放到這個部件的位置"
    return True, ""


def part_candidates(workdir, part):
    """自動補圖替這個部件試過的來源（metadata 露出圈紀錄）：[{label, ok, reason}]；第一個通過的是目前採用的。"""
    meta = load_json(Path(workdir) / "metadata.json") if (Path(workdir) / "metadata.json").exists() else {}
    entry = next((e for e in meta.get("parts", []) if e["name"] == part), {})
    out = []
    for s in (entry.get("exposed") or {}).get("sources", []):
        if s.get("result") in ("pass", "fail"):
            why = s.get("reason") or "；".join(s.get("reasons") or [])
            out.append({"label": SOURCE_LABELS.get(s.get("source"), s.get("source", "")), "ok": s["result"] == "pass",
                        "reason": plain(why) if why else ("" if s["result"] == "pass" else "沒有通過品質門檻"), "raw": s})
    return out


def _where(item):
    """品質檢查的一個問題 → 「部件、動畫、時間、位置」。"""
    box = item.get("bbox")
    return "、".join(filter(None, [item.get("part") or item.get("subject"), item.get("animation") or item.get("anim"),
                                   item.get("t") is not None and f"{item['t']} 秒",
                                   box and f"原圖位置 x={box[0]} y={box[1]}（{box[2]}×{box[3]} px）"]))


@_safe
def check(workdir, parts=None, motions=None):
    """唯讀：不寫入工作目錄任何檔案（validate 不存報告、quality.check、Viewer 驗證）。"""
    wd = Path(workdir)
    v = validate(wd, save=False)
    q = quality_check(wd, parts, motions)
    vv = viewer_bridge.validate(wd)
    checks = [{"name": c["check"], "status": c["status"], "detail": c.get("detail", "")} for c in v.get("checks", [])]
    checks += [{"name": f"{i.get('kind')}", "status": "FAIL", "detail": _where(i)}
               for i in q["anomalies"] + q["seams"]["found"] + q["defects"]]
    checks += [{"name": f"viewer.{k}", "status": c["status"], "detail": c.get("detail", "")} for k, c in vv["checks"].items()]
    sts = [c["status"] for c in checks]
    status = "FAIL" if "FAIL" in sts else "BLOCKED" if "BLOCKED" in sts else "PASS"
    out = {"status": status, "message": {"PASS": "全部通過", "BLOCKED": "有待處理的項目（缺工具或需要人工確認）", "FAIL": "有待優化的項目"}[status],
           "checks": checks, "mode": q["mode"], "defects": q["defects"]}
    if status != "PASS":
        out["next"] = "；".join(f"{c['name']}：{c['detail']}" for c in checks if c["status"] != "PASS")
    return out


@_safe
def restore(workdir):
    wd = Path(workdir)
    with _lock(wd):
        r = viewer_bridge.sync(wd, restore=True)
        if r["status"] != "PASS":
            return {**r, "message": r.get("detail", "無法還原"), "next": "沒有上一版可還原時，直接調整參數"}
        hist = wd / HISTORY
        h = load_json(hist) if hist.exists() else {}
        ov = h.get("by_history", {}).pop(r["restored_from"], None)
        if ov is not None:
            _write_overrides(wd, ov)
            h["published"] = ov
            save_json(hist, h)
        src = wd / "spine" / "history" / (r["restored_from"] + ".restored")
        # 同步基準跟正式檔走、不跟版本走：還原後工作目錄與基準不同，下次 update 才認得是使用者改的而不是把正式檔的值帶回來
        record = wd / incremental.RECORD
        baseline = load_json(record).get("source_overrides") if record.is_file() else None
        roots = {WD_SAVED: wd, OV_SAVED: outside_overrides(wd)}
        for tag, base in roots.items():  # 這一版的圖層、metadata 與圖片旁的人工修補圖一起放回
            for f in (src / tag).rglob("*") if base and (src / tag).is_dir() else []:
                if f.is_file():
                    (base / f.relative_to(src / tag)).parent.mkdir(parents=True, exist_ok=True)
                    (base / f.relative_to(src / tag)).write_bytes(f.read_bytes())
        created = load_json(src / WD_CREATED) if (src / WD_CREATED).is_file() else []
        for tag, rels in (created.items() if isinstance(created, dict) else [(WD_SAVED, created)]):  # 舊版紀錄是清單
            for rel in rels if roots.get(tag) else []:
                (roots[tag] / rel).unlink(missing_ok=True)
        if baseline is not None and record.is_file():
            save_json(record, {**load_json(record), "source_overrides": baseline})
        stale = _stale_layers(wd)
    out = {**r, "status": "ok", "message": "已還原到上一個版本" + ("" if ov is not None else "（這一版沒有參數紀錄，參數維持現狀）"),
           "params": get_params(wd)}
    if stale:
        out.update(status="warning", message=f"只還原了 Viewer 顯示，圖層仍是新版：{'、'.join(stale)}",
                   next="這一版沒有圖層紀錄；要撤回部件圖請選取它後按「重新拆圖」，否則下次套用參數會發佈目前的圖層")
    return out


def _stale_layers(wd):
    """已發佈的 spine/images 與工作目錄 layers/ 像素不同的部件（下次同步會把 layers/ 的版本發佈出去）。"""
    out = []
    for p in sorted((Path(wd) / "spine" / "images").glob("*.png")):
        lay = Path(wd) / "layers" / p.name
        if lay.is_file():
            with Image.open(p) as a, Image.open(lay) as b:
                if not np.array_equal(np.asarray(a.convert("RGBA")), np.asarray(b.convert("RGBA"))):
                    out.append(p.stem)
    return out


@_safe
def export_assets(workdir, dest):
    wd = Path(workdir)
    if not (wd / "spine" / "character.json").exists():
        return {"status": "FAIL", "message": "還沒有輸出", "next": "先執行一鍵生成"}
    with _lock(wd):  # c2s 正在改寫 spine/ 時匯出會拿到新 JSON 配舊 Atlas
        r = deliver(wd, Path(dest) / wd.name)  # 與 c2s export --to、c2s run 同一個交付匯出
    kept = r.get("kept") or []  # 交付資料夾裡美術自己放、沒被動的檔案（較舊的核心沒有這個鍵）
    note = r.get("message") or (f"資料夾裡原本就有、不是交付產生的 {len(kept)} 個檔案沒有動：{'、'.join(kept)}" if kept else "")
    return {"status": "ok", "message": f"已匯出到 {r['path']}" + (f"；{note}" if note else ""), "path": r["path"],
            "files": r["files"], "kept": kept, "note": note}


# ---------- Viewer ----------

@_safe
def viewer_open(workdir, desktop=None):
    """開啟時會發佈 spine/、寫 Viewer 與參數紀錄：拿專案鎖，CLI／Agent 正在更新時不會發佈一半的輸出。
    desktop：自我測試用的隔離桌面名稱（不搶使用者前景）；None＝使用者要求的一般開啟。"""
    with _lock(Path(workdir)):
        r = _open_viewer(Path(workdir), desktop)
    if r["status"] == "BLOCKED":  # 缺 Java／Viewer（核心的安裝指令留在 detail，進階紀錄看得到）
        return {**r, "message": f"{NO_TOOLS}，無法開啟 Viewer", "next": TOOLS_NEXT}
    if r["status"] == "FAIL" and "SHA-256" in r.get("detail", ""):  # Viewer 檔案損壞或不是官方版：重新安裝
        return {**r, "message": "Skeleton Viewer 的檔案不是官方版本（可能損壞），無法開啟 Viewer", "next": TOOLS_NEXT}
    return {**r, "message": r.get("detail") or ("Viewer 已開啟" if r["status"] == "PASS" else r["status"])}


@_safe
def viewer_close(workdir):
    with _lock(Path(workdir)):  # 改寫 viewer_state.json：不能蓋掉同時進行的同步寫下的發佈紀錄
        r = viewer_bridge.close(Path(workdir))
    return {**r, "message": r["detail"]}


def viewer_status(workdir):
    state = viewer_bridge._state(Path(workdir))
    running = viewer_bridge._running(state)
    desktop = state.get("desktop") if viewer_bridge._ours(state) else None  # 隔離桌面的 Viewer 不算開著，但回報在哪
    return {"status": "ok", "running": running, "pid": state.get("pid") if running or desktop else None, "desktop": desktop,
            "last_sync": state.get("published", {}).get("time"), "reload": "hot" if running else "none"}


# ---------- 圖層預覽 ----------

def layer_preview(workdir, hidden=(), highlight=None):
    wd = Path(workdir)
    if not (wd / "metadata.json").exists():
        return None
    meta = load_json(wd / "metadata.json")
    w, h = meta["canvas"]
    layers = []
    for e in sorted(meta["parts"], key=lambda e: e["z"]):
        f = wd / "layers" / f"{e['name']}.png"
        if e["name"] in hidden or not f.exists():
            continue
        arr = np.array(Image.open(f).convert("RGBA"))
        if highlight and e["name"] != highlight:
            arr[..., 3] = arr[..., 3] // 4
        layers.append((arr, e["x"], e["y"]))
    rgb, alpha = composite(layers, (w, h))
    return Image.fromarray(np.dstack([rgb, alpha * 255]).clip(0, 255).astype(np.uint8), "RGBA")


def part_image(workdir, part):
    """(單一部件的圖層, 它在原圖上的左上角)；沒有這個部件的圖層時是 (None, (0, 0))。"""
    wd = Path(workdir)
    meta = load_json(wd / "metadata.json") if (wd / "metadata.json").exists() else {}
    e = next((e for e in meta.get("parts", []) if e["name"] == part), None)
    f = wd / "layers" / f"{part}.png"
    if e is None or not f.is_file():
        return None, (0, 0)
    with Image.open(f) as im:
        return im.convert("RGBA"), (e["x"], e["y"])


# 品質檢查缺陷（quality.check 的 defects）→ 給美術看的說明；工程欄位（kind、px、bbox、from、basis）只放進階區
DEFECT_TEXT = {"foreign": "這個部件裡混進了別的部件的畫面", "overfill": "補上的畫面超出了這個部件應有的範圍",
               "review": "疑似混進了別的部件的畫面，需要人工確認", "uncovered": "動畫時會露出沒有畫面的空白",
               "fragment": "有沒連到主體的區塊", "residue": "邊緣有半透明的殘影",
               "protected": "原圖看得見的地方被改動了", "intrudes": "補上的畫面蓋到了別的部件"}


def defects(workdir):
    """上次完整品質檢查（quality_report.json 的 check）留下的缺陷；沒有或讀不到時是空清單。"""
    try:
        found = load_json(Path(workdir) / "quality" / "quality_report.json").get("check", {}).get("defects", [])
    except (OSError, ValueError, AttributeError):
        return []
    return [d for d in found if isinstance(d, dict) and isinstance(d.get("part"), str)] if isinstance(found, list) else []


def explain_defect(d):
    """一個缺陷 → 一句白話（不含類型代號與數值）。"""
    text = DEFECT_TEXT.get(d.get("kind"), "這個部件待優化")
    src = d.get("from")
    src = [src] if isinstance(src, str) else src if isinstance(src, list) else []
    if src:
        text += f"（看起來是{'、'.join(part_label(s) for s in src if isinstance(s, str))}）"
    if d.get("animation"):
        text += f"，出現在 {str(d['animation']).capitalize()} 動畫"
    return text


# ---------- 環境 ----------

# Assistant 內的處理方式：不要求使用者開命令列（doctor 的 fix 是給 CLI 用的）
APP_FIX = {"Java": "按「下載並安裝 Viewer／Java」，或按「指定既有 Java…」選 java.exe／javaw.exe",
           "Skeleton Viewer": "按「下載並安裝 Viewer／Java」，或按「指定既有 Viewer…」選官方 skeletonViewer-3.8.99.jar",
           "Python": "重新安裝 Character-to-Spine Assistant", "套件": "重新安裝 Character-to-Spine Assistant",
           "Codex": "需要時安裝並登入 Codex，再回到這裡按「重新檢查」；不影響拆圖、骨架、動畫",
           "image_generation": "需要時安裝並登入 Codex，再回到這裡按「重新檢查」",
           "Skill 安裝位置": "Assistant 不需要這一項；只有在 Claude Code／Codex 裡直接使用 Skill 時才需要",
           "Spine": "需要 .spine 專案時安裝 Spine 正式版；Assistant 照常輸出 Spine JSON 與圖片",
           "GPU": "不需處理：沒有 GPU 時以 CPU 執行，速度較慢",
           "See-through": "不需處理：使用原有拆補圖引擎", "本機補圖模型": "不需處理：露出圈補圖跳過這個來源"}


# doctor 的說明是給 CLI 用的，缺 Viewer 時整句都在講 c2s 指令：Assistant 換成白話
APP_DETAIL = {"Skeleton Viewer": "找不到 Skeleton Viewer（播放動畫預覽的程式）：無法開啟預覽（仍會輸出 Spine 檔）"}


def environment(out_root=None):
    _apply_tools()
    checks = [{**c, "fix": APP_FIX.get(c["name"], "請先安裝並登入 Claude Code，再回到這裡按「重新檢查」") if c.get("fix") else "",
               **({"detail": APP_DETAIL[c["name"]]} if c.get("status") == "BLOCKED" and c.get("name") in APP_DETAIL else {})}
              for c in doctor()]
    root = Path(out_root or _output_root()).resolve()
    try:
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=root):
            pass
        checks.append({"name": "輸出位置", "status": "PASS", "detail": f"{root} 可寫入", "fix": ""})
    except OSError as e:
        checks.append({"name": "輸出位置", "status": "FAIL", "detail": f"{root} 無法寫入：{e}", "fix": "改選其他輸出資料夾"})
    return checks


def _download(url, dest, progress=None, stage="download"):
    """沒有網路是常見的使用者狀況：一律轉成白話的 C2SError，不當成未預期的錯誤。"""
    try:
        _urlopen_to(url, dest, progress, stage)
    except urllib.error.URLError as e:
        if not isinstance(e.reason, ssl.SSLCertVerificationError):
            raise C2SError(NO_NETWORK) from None
        # Python 內建的憑證庫在部分機器上判定官方網站憑證過期（實測 OpenSSL 3.0.16）；改用 Windows 內建 curl（系統憑證庫）。
        # 檔案完整性仍由呼叫端的釘選 SHA-256 把關。
        if progress:
            progress(stage, None, "改用 Windows 系統憑證下載中")
        r = subprocess.run(["curl.exe", "-sSfL", "--max-time", "600", "-o", str(dest), url],
                           capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0:
            raise C2SError(NO_NETWORK) from None
    except (TimeoutError, ConnectionError):
        raise C2SError(NO_NETWORK) from None


def _urlopen_to(url, dest, progress, stage):
    with urllib.request.urlopen(url, timeout=60) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        got = 0
        while chunk := r.read(1 << 16):
            f.write(chunk)
            got += len(chunk)
            if progress and total:
                progress(stage, got / total, f"下載中 {got // 1024} / {total // 1024} KB")


def _fetch_verified(url, sha, dest, progress, stage):
    """下載到 .part、SHA-256 相符才改名成 dest；不符時刪掉 .part。"""
    part = dest.with_name(dest.name + ".part")
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        _download(url, part, progress, stage)
        got = hashlib.sha256(part.read_bytes()).hexdigest()
        if got != sha:
            return f"SHA-256 不符（{got}，應為 {sha}），已刪除下載的檔案"
        os.replace(part, dest)
        return None
    finally:
        part.unlink(missing_ok=True)


@_safe
def install_viewer(progress=None, cancelled=None):
    base = shared_runtime().parent
    jar = base / "viewer" / spine38_runtime.VIEWER_JAR
    done = []
    if not (jar.is_file() and spine38_runtime._sha256(jar) == spine38_runtime.VIEWER_SHA256):
        err = _fetch_verified(VIEWER_URL, spine38_runtime.VIEWER_SHA256, jar, progress, "viewer")
        if err:
            return {"status": "FAIL", "message": f"Skeleton Viewer 下載失敗：{err}", "next": "確認網路後重試，或指定已下載的官方 jar"}
        done.append(str(jar))
    if cancelled and cancelled():
        return {"status": "cancelled", "message": "已取消（Viewer 已安裝，Java 未安裝）", "done": done}
    if not spine38_runtime._find_java(os.environ):
        zpath = base / "java" / f"{JRE_NAME}.zip"
        err = _fetch_verified(JRE_URL, JRE_SHA256, zpath, progress, "java")
        if err:
            return {"status": "FAIL", "message": f"Java 下載失敗：{err}", "next": "確認網路後重試，或自行安裝 Java 後指定 java.exe"}
        with zipfile.ZipFile(zpath) as z:
            z.extractall(base / "java")
        zpath.unlink()
        done.append(str(base / "java" / JRE_NAME))
    return {"status": "ok", "message": "Skeleton Viewer 與 Java 已就緒", "installed": done}


# ---------- AI Provider 設定與送圖同意（只存選擇，不存任何憑證） ----------

PROVIDERS = {"auto": "自動選擇", "claude": "Claude Code", "codex": "Codex"}
AI_DEFAULTS = {"provider": "auto", "timeout": 600, "retries": 1, "model": ""}
AI_LIMITS = {"timeout": (30, 3600), "retries": (0, 5)}
MODEL_NAME = re.compile(r"[A-Za-z0-9._:\[\]-]{0,80}")  # 原樣放進 CLI 參數：只允許模型名稱會用到的字元


def _int_in(v, key):
    lo, hi = AI_LIMITS[key]
    return isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi


def provider_settings():
    """設定檔是外部資料：不合法的值改用預設。自動選擇會輪流用兩家，一家的模型名稱另一家不認得：一律用各 AI 的預設模型。"""
    raw = _config().get("ai")
    raw = raw if isinstance(raw, dict) else {}
    out = dict(AI_DEFAULTS)
    if raw.get("provider") in PROVIDERS:
        out["provider"] = raw["provider"]
    out.update({k: raw[k] for k in AI_LIMITS if _int_in(raw.get(k), k)})
    if out["provider"] != "auto" and isinstance(raw.get("model"), str) and MODEL_NAME.fullmatch(raw["model"]):
        out["model"] = raw["model"]
    return out


@_safe
def save_provider_settings(provider="auto", timeout=600, retries=1, model=""):
    model = (model or "").strip()
    if provider not in PROVIDERS:
        return {"status": "FAIL", "message": "請從清單選擇 AI", "next": "選「自動選擇」、Claude Code 或 Codex"}
    for key, v in (("timeout", timeout), ("retries", retries)):
        if not _int_in(v, key):
            lo, hi = AI_LIMITS[key]
            return {"status": "FAIL", "message": f"{'等待上限' if key == 'timeout' else '重試次數'}要在 {lo}～{hi} 之間",
                    "next": "修改後再儲存"}
    if not MODEL_NAME.fullmatch(model):
        return {"status": "FAIL", "message": "模型名稱只能有英文字母、數字與 . _ - : [ ]", "next": "留空即使用該 AI 的預設模型"}
    cfg = _config()
    cfg["ai"] = {"provider": provider, "timeout": timeout, "retries": retries, "model": model}
    save_json(_config_path(), cfg)
    return {"status": "ok", "message": "已儲存 AI 設定", "settings": provider_settings()}


def consented(agents):
    """使用者是否同意過把圖片交給這些 Agent（送往它們的雲端服務）。"""
    given = _config().get("image_consent")
    return set(agents) <= set(given if isinstance(given, list) else [])


def give_consent(agents):
    cfg = _config()
    given = cfg.get("image_consent")
    cfg["image_consent"] = sorted(set(given if isinstance(given, list) else []) | set(agents))
    save_json(_config_path(), cfg)


# ---------- 解析快取（只存通過核心驗證的 Agent 解析結果） ----------

PARTS_SCHEMA_VERSION = 1  # 與 analyzer 寫出的 parts.json "version" 相同


def _cache_file(key):
    return _config_path().parent / "analysis_cache" / f"{key}.json"


def analysis_key(image, provider, model, prompt_version, settings=""):
    """圖片內容 SHA-256＋寬高＋分析設定＋提示版本＋Provider＋模型＋parts.json 格式版本＋分析演算法版本（核心版本）。"""
    data = Path(image).read_bytes()
    with Image.open(image) as im:
        size = list(im.size)
    raw = json.dumps([hashlib.sha256(data).hexdigest(), size, settings, prompt_version, provider, model or "",
                      PARTS_SCHEMA_VERSION, __version__], ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def cache_get(key):
    try:
        doc = load_json(_cache_file(key)).get("parts")
    except (OSError, ValueError, AttributeError):
        return None
    return doc if isinstance(doc, dict) else None


def cache_put(key, doc):
    save_json(_cache_file(key), {"time": datetime.now().isoformat(timespec="seconds"), "parts": doc})


# ---------- 給美術看的白話訊息 ----------

UNEXPECTED = "發生未預期的問題，這次操作沒有完成"
UNEXPECTED_NEXT = "再試一次；一直發生時，展開「進階紀錄」把內容提供給技術人員"
NO_NETWORK = "無法連線到下載網站：請確認網路連線後，再按「下載並安裝 Viewer／Java」"
STATUS_WORD = {"FAIL": "待優化", "BLOCKED": "待處理", "NOT_TESTED": "尚未檢查", "PASS": "通過"}
REGEN = "按「一鍵生成角色」重新產生"
APPLY = "按「套用參數並同步 Viewer」"
# 品質檢查項目 → (部位, 問題, 建議怎麼做)；建議只指向介面上有的按鈕與滑桿
CHECK_TEXT = {
    "bones": ("骨架", "骨架結構不完整", REGEN),
    "slots": ("圖層", "有圖層沒有接到骨架上", REGEN),
    "image_references": ("部件圖片", "有部件圖片遺失、尺寸不符或是空白", "在部件清單選取它後按「重新拆圖」，或" + REGEN),
    "animations": ("動畫", "動畫長度不夠（例如 Happy 太短）", "把「動畫速度」調低後" + APPLY),
    "setup_pose": ("整體", "預設姿勢和原圖對不齊", REGEN),
    "manual_repairs": ("部件", "有部件需要人工補畫", "依人工補畫清單交給美術補畫"),
    "visual_review": ("補圖", "AI 補的圖還沒有人確認過", "在 Viewer 看一下補圖是否自然；不自然時記下部件交給美術補畫"),
    "exposure_scope": ("被遮住的地方", "動作改了以後，被遮住的地方露出來但還沒補好", APPLY + "重新計算"),
    "layer_cleanliness": ("部件邊緣", "邊緣有零碎雜點或半透明殘邊", "在部件清單選取它後按「重新拆圖」"),
    "absent_parts": ("部件", "畫面上看不到這些部位，它們不會動", "不需處理"),
    "animation_quality": ("動畫", "動作時出現破洞、縫隙或腳沉進地面", "把「動作幅度」調小後" + APPLY),
    "seams": ("部件交界", "部件交界處有細縫", "把「動作幅度」調小後" + APPLY),
    "spine_import": ("Spine 專案檔", "這台電腦的 Spine 無法自動匯入（例如試用版）", "不影響預覽與匯出；需要 .spine 檔時用 Spine 正式版開啟匯出的檔案"),
    "spine_roundtrip": ("Spine 專案檔", "沒有 .spine 檔可以來回比對", "不影響預覽與匯出"),
    "spine_editable": ("Spine 專案檔", "需要在 Spine 裡開啟確認可以編輯", "不影響預覽與匯出；交付前在 Spine 開啟看一次"),
    "viewer.json_3_8": ("輸出檔", "輸出的不是 Spine 3.8 格式", REGEN),
    "viewer.runtime_parse": ("輸出檔", "預覽程式讀不了輸出的檔案", REGEN),
    "viewer.atlas": ("貼圖", "貼圖和部件對不上", APPLY + "重新輸出"),
    "viewer.pages": ("貼圖", "貼圖檔損壞", APPLY + "重新輸出"),
    "viewer.viewer": ("預覽程式", "找不到 Java 或 Skeleton Viewer", "按「環境設定」下載安裝"),
}
PART_WORDS = {"head": "頭", "hair": "頭髮", "bang": "瀏海", "face": "臉", "eye": "眼睛", "ear": "耳朵", "neck": "脖子",
              "body": "身體", "torso": "身體", "chest": "胸口", "arm": "手臂", "hand": "手", "leg": "腿", "foot": "腳",
              "shoe": "鞋子", "hat": "帽子", "tail": "尾巴", "wing": "翅膀", "skirt": "裙子", "coat": "外套",
              "cape": "披風", "weapon": "武器", "staff": "法杖", "shadow": "影子", "card": "卡片", "petals": "花瓣",
              "loose_petals": "飄落的花瓣"}
# shortcut: 資料夾段可含空白，所以「C:\a\b.png 中文句子 logs\x.txt」仍會連中間句子一起縮掉，訊息常出現這種寫法時改成依已知路徑比對
_FOLDER = r"[^\s\\/:\r\n\t：；，。（）「」'\",()](?:[^\\/:\r\n\t：；，。（）「」'\",()]*[^\s\\/:\r\n\t：；，。（）「」'\",()])?\\"
_LAST_SEGMENT = r"[^\s：；，。（）「」'\",()]*"
_PATH = re.compile(rf"(?:[A-Za-z]:[\\/]|\\\\)(?:{_FOLDER})*{_LAST_SEGMENT}")
_EXC = re.compile(r"\b(?:[A-Za-z_]\w*\.)*[A-Z]\w*(?:Error|Exception)\b:?\s*")
# 主畫面不放的工程資訊：命令列指令、安裝腳本、環境變數（C2S_…）、行程編號、鎖檔、Traceback、原始量測值（=0.1977、t=1.08s）
_TECH = re.compile(r"(?i:c2s)|\.ps1|PID|\.lock|Traceback|=\s*-?\d*\.\d")
_BUSY_RAW = re.compile(r"[^；。，]*正被另一個程序使用（([^）]*)）[^；。]*")  # 核心 exclusive() 的 ProjectBusy 訊息


def _busy(m):
    who = m.group(1)  # 鎖檔內容：「PID 1234：c2s update」「PID 1234：Assistant」或只有 PID
    kind = "（另一個 Assistant 視窗）" if "Assistant" in who else "（命令列或 AI Agent 的工作）" if "c2s" in who else ""
    return f"另一個程式正在處理這個角色{kind}，請等它完成後再試"


def part_label(name):
    """arm_l → 左手臂（arm_l）；認不出來的部件名稱原樣回傳。"""
    words = name.lower().split("_")
    base = next((PART_WORDS[w] for w in (name.lower(), *words) if w in PART_WORDS), None)  # 整個名稱優先（loose_petals）
    side = {"l": "左", "r": "右"}.get(words[-1], "") if len(words) > 1 else ""
    return f"{side}{base}（{name}）" if base else name


def _code(code):
    return re.compile(rf"(?<![A-Za-z0-9_.]){re.escape(code)}(?![A-Za-z0-9_.])")


def plain(text):
    """主畫面的最後一道防線：專案被占用換成白話，路徑只留檔名，去掉含工程資訊（_TECH）的子句與例外名稱，檢查代號換成白話。"""
    text = _BUSY_RAW.sub(_busy, str(text or ""))
    text = _PATH.sub(lambda m: Path(m.group(0).rstrip("\\/")).name or m.group(0), text)  # 先縮路徑：路徑裡的字不連帶刪掉子句
    text = re.sub(r"（[^（）]*\d\.\d[^（）]*）", "", text)  # 原始量測值的括號整組拿掉：括號裡的逗號會把它切成兩半
    clauses = re.split(r"(?<=[；。，\n])", text)
    text = "".join(c for c in clauses if not _TECH.search(c)).rstrip("；，、 \n")
    text = _EXC.sub("", text)
    for code, (_where, problem, _do) in CHECK_TEXT.items():
        text = _code(code).sub(problem, text)
    for st, word in STATUS_WORD.items():
        text = _code(st).sub(word, text)
    return text


def explain_checks(checks, parts=()):
    """品質檢查中 FAIL／BLOCKED 的項目 → [{check, status, part, problem, action, text}]，text 是「哪個部位：什麼問題。建議：怎麼做」。"""
    out = []
    for c in checks:
        if c.get("status") not in ("FAIL", "BLOCKED"):
            continue
        where, problem, action = CHECK_TEXT.get(c.get("name"), ("整體", "有一項檢查待優化", REGEN))
        named = [p for p in parts if _code(p).search(str(c.get("detail", "")))]
        part = "、".join(map(part_label, named)) or where
        out.append({"check": c.get("name"), "status": c["status"], "part": part, "problem": problem, "action": action,
                    "text": f"{part}{'（待處理）' if c['status'] == 'BLOCKED' else ''}：{problem}。建議：{action}"})
    return out
