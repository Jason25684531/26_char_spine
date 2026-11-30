"""Assistant 服務層：UI 與核心之間唯一的一層（不含 Qt）。介面見 API.md。每個函式回傳 dict，不把例外丟給 UI。"""
import functools
import hashlib
import json
import os
import shutil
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

from character_to_spine import C2SError, NeedsInput, exclusive, load_json, pipeline, save_json, spine38_runtime, viewer_bridge
from character_to_spine.animation_builder import MOTIONS, build_animations
from character_to_spine.doctor import doctor, shared_runtime
from character_to_spine.exposure import expose
from character_to_spine.image_processor import composite, prepare
from character_to_spine.spine_exporter import export
from character_to_spine.validator import validate

STAGES = ("analyze", "prepare", "rig", "animate", "expose", "export", "validate")
OUTPUTS = {"analyze": "analysis.json", "prepare": "metadata.json", "rig": "rig.json", "animate": "animations.json",
           "expose": "expose/state.json", "export": "spine/character.json", "validate": "validation_report.json"}
PARAMS = {"energy": {"label": "動作幅度", "min": 0.0, "max": 2.5, "default": 1.0},
          "hair": {"label": "頭髮擺動", "min": 0.0, "max": 2.5, "default": 1.0},
          "body": {"label": "身體彈性", "min": 0.0, "max": 2.5, "default": 1.0},
          "speed": {"label": "動畫速度", "min": 0.5, "max": 2.0, "default": 1.0}}
BUSY = "這個專案正在執行另一個工作"
HISTORY = "assistant_history.json"  # 每個 Viewer 發佈版本對應的 motion_overrides（還原時參數跟著回去）
# 與 install.ps1 相同的釘選值
VIEWER_URL = "https://esotericsoftware.com/files/sv/skeletonViewer-3.8.99.jar"
JRE_NAME = "jdk-17.0.21.1+2-jre"
JRE_URL = ("https://github.com/adoptium/temurin17-binaries/releases/download/jdk-17.0.21.1%2B2/"
           "OpenJDK17U-jre_x64_windows_hotspot_17.0.21.1_2.zip")
JRE_SHA256 = "739d8f2fd286dc2736d55cc8c9260980baefd275ad48cda242335bb0f08e0795"


class _Busy(Exception):
    pass


def _safe(fn):
    """邊界：核心的例外一律轉成 dict。"""
    @functools.wraps(fn)
    def wrap(*a, **k):
        try:
            return fn(*a, **k)
        except _Busy:
            return {"status": "BLOCKED", "message": BUSY, "next": "等目前的工作完成後再試"}
        except NeedsInput as e:
            return {"status": "needs_input", "message": str(e), "next": "依訊息補上資料後再執行"}
        except C2SError as e:
            return {"status": "FAIL", "message": str(e), "next": "依訊息修正後再試"}
        except Exception as e:  # noqa: BLE001 — UI 不能因為未預期的錯誤當掉
            return {"status": "FAIL", "message": f"未預期的錯誤：{e}", "next": "把 detail 的內容回報給開發者",
                    "detail": traceback.format_exc()}
    return wrap


class _lock:
    """同一工作目錄同時只允許一個會寫入的操作（跨行程）。"""
    def __init__(self, wd):
        self.cm = exclusive(Path(wd) / ".assistant.lock", "這個專案")

    def __enter__(self):
        try:
            self.cm.__enter__()
        except C2SError:
            raise _Busy() from None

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
    if progress:
        progress("done", 1.0, "完成")
    return out, None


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
    return [r for r in rows if isinstance(rows, list) and isinstance(r, dict) and isinstance(r.get("workdir"), str)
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


def _apply_tools():
    for key, env in (("java", "C2S_JAVA"), ("viewer_jar", "C2S_SKELETON_VIEWER")):
        v = _config().get("tools", {}).get(key)
        if v and Path(v).is_file():
            os.environ[env] = v


@_safe
def set_tool_paths(java=None, viewer_jar=None):
    if java and not Path(java).is_file():
        return {"status": "FAIL", "message": f"找不到 Java：{java}", "next": "指定 java.exe 或 javaw.exe 的完整路徑"}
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


def out_root(path=None):
    """新專案的輸出位置（使用者在介面選的）。給 path 時記下來；回傳目前的值（None＝./output）。"""
    cfg = _config()
    if path:
        cfg["out_root"] = str(Path(path).resolve())
        save_json(_config_path(), cfg)
    return cfg.get("out_root")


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
    wd = Path(out_root).resolve() / image.stem if out_root else pipeline.resolve_workdir(image)
    wd.mkdir(parents=True, exist_ok=True)
    remember(wd, image.resolve())
    return {"status": "ok", "message": f"工作目錄：{wd}", "workdir": str(wd), "image": str(image.resolve())}


def stages(workdir):
    wd = Path(workdir)
    return {s: (wd / OUTPUTS[s]).exists() for s in STAGES}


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
            "params": get_params(wd), "viewer": viewer_status(wd), "has_parts_json": (wd / "parts.json").exists()}


# ---------- 參數（單一事實來源：parts.json 的 motion_overrides） ----------

def get_params(workdir):
    wd = Path(workdir)
    ov = load_json(wd / "parts.json").get("motion_overrides", {}) if (wd / "parts.json").exists() else {}
    return {m: {k: float(ov.get(m, {}).get(k, spec["default"])) for k, spec in PARAMS.items()}
            for m in (_motions(wd) or ["idle", "happy"])}


def _write_overrides(wd, ov):
    """只寫工作目錄內的 parts.json，並讓它比 source 記的來源新（prepare 才不會要求重跑 analyze）。
    不寫 source：專案被複製或搬移後它是別的專案的絕對路徑，寫進去會改到原專案。"""
    doc = load_json(wd / "parts.json")
    src = Path(doc["source"]) if doc.get("source") else None
    t = src.stat().st_mtime if src and src.exists() and src.resolve() != (wd / "parts.json").resolve() else None
    doc["motion_overrides"] = ov
    save_json(wd / "parts.json", doc)
    if t is not None and (wd / "parts.json").stat().st_mtime <= t:  # 檔案系統時間解析度不足時明確拉開
        os.utime(wd / "parts.json", (t + 1, t + 1))


@_safe
def set_param(workdir, motion, name, value):
    wd = Path(workdir)
    if motion not in MOTIONS or name not in PARAMS:
        return {"status": "FAIL", "message": f"不支援的參數 {motion}.{name}", "next": f"動作：{'、'.join(MOTIONS)}；參數：{'、'.join(PARAMS)}"}
    if not (wd / "parts.json").exists():
        return {"status": "needs_input", "message": "還沒有 parts.json，無法調整參數", "next": "先執行一鍵生成"}
    with _lock(wd):
        ov = load_json(wd / "parts.json").get("motion_overrides", {})
        table = ov.setdefault(motion, {})
        spec = PARAMS[name]
        if value is None:
            table.pop(name, None)
        else:
            table[name] = round(min(spec["max"], max(spec["min"], float(value))), 3)
        if not table:
            ov.pop(motion)
        _write_overrides(wd, ov)
    return {"status": "ok", "message": f"{motion} 的{spec['label']}" + ("已還原預設" if value is None else f"設為 {table[name]}"),
            "params": get_params(wd)}


# ---------- 工作 ----------

def _sync(wd):
    r = viewer_bridge.sync(wd)
    hist = Path(wd) / HISTORY
    if r.get("status") == "PASS":  # 這次發佈前的版本存到 r["history"]：記下它當時的參數，還原時用
        h = load_json(hist) if hist.exists() else {}
        h.setdefault("by_history", {})[Path(r["history"]).name] = h.get("published")
        h["published"] = load_json(Path(wd) / "parts.json").get("motion_overrides", {})
        save_json(hist, h)
    return r


def _result(steps, ok_msg):
    v = steps.get("viewer", {})
    st = v.get("status", "ok")
    if st in ("PASS", "unchanged", "ok"):
        return {"status": "ok", "message": ok_msg, "steps": steps}
    if st == "BLOCKED":
        return {"status": "ok", "message": ok_msg + f"（Viewer 未更新：{v.get('detail', '')}）", "steps": steps}
    return {"status": "FAIL", "message": f"Viewer 同步失敗：{v.get('detail', st)}", "next": "按「品質檢查」查看原因；Viewer 仍顯示上一版",
            "steps": steps}


@_safe
def generate(workdir_or_image, motions=("happy",), engine="auto", viewer=True, progress=None, cancelled=None, image=None):
    """傳工作目錄（可另給 image＝原圖，例如使用者自選輸出位置的新專案）或圖片（工作目錄用預設的 ./output/<圖檔名>）。"""
    p = Path(workdir_or_image)
    wd, image = (p.resolve(), Path(image) if image else _image(p)) if p.is_dir() else (None, p)
    if image is None or not image.is_file():
        return {"status": "FAIL", "message": "找不到這個專案的原圖", "next": "用「匯入角色圖片」重新選擇這張圖"}
    wd = wd or Path(new_project(image)["workdir"])
    if cancelled and cancelled():
        return {"status": "cancelled", "message": "已取消，尚未開始", "done": []}
    with _lock(wd):
        if progress:
            progress("analyze", 0.0, "產生中：分析、拆圖、骨架、動畫、輸出、驗證")
        # shortcut: pipeline.run 是一次呼叫，取消只在開始前生效；要逐階段取消需 pipeline 提供階段回呼
        r = pipeline.run(image, ",".join(motions), workdir=wd, resume=True, engine=engine, viewer=False)
        if r["status"] == "needs_input":
            return {**r, "message": r["message"], "next": "用「Agent 產生 parts.json」，或把 <圖片>.parts.json 放在圖片旁後重試"}
        if r["status"] == "unsupported":
            return {**r, "status": "FAIL", "message": f"這張圖超出支援範圍：{r['reason']}", "next": "換一張人形或 Q 版角色圖"}
        if viewer:
            if progress:
                progress("viewer", 0.95, "同步到 Skeleton Viewer")
            r["steps"]["viewer"] = _sync(wd) if viewer_bridge._running(viewer_bridge._state(wd)) else viewer_bridge.open_viewer(wd)
        if progress:
            progress("done", 1.0, "完成")
    ok = r["status"] in ("PASS", "BLOCKED")
    return {**r, "message": "生成完成" if ok else "生成完成但驗證未通過",
            **({} if ok else {"next": "按「品質檢查」查看未通過的項目"})}


def apply_params(workdir, progress=None, cancelled=None):
    r = _apply_params(workdir, progress, cancelled)
    if r["status"] == "FAIL" and "steps" not in r:  # 重算本身失敗（實測：Happy 速度 200% 時 3.8 曲線無法表示某段位移）
        r["next"] = "這組參數目前做不出來：把剛調整的滑桿調小一點，或按滑桿旁的「還原」。Viewer 仍顯示上一版"
    return r


@_safe
def _apply_params(workdir, progress, cancelled):
    wd = Path(workdir)
    with _lock(wd):
        motions = ",".join(_motions(wd)) or "happy"
        steps, stop = _steps([("animate", "重算動畫", lambda: build_animations(wd, motions)),
                              ("expose", "重算露出範圍", lambda: expose(wd)),
                              ("export", "輸出 Spine 3.8", lambda: export(wd)),
                              ("viewer", "同步到 Viewer", lambda: _sync(wd))], progress, cancelled)
    return stop or _result(steps, "已套用參數")


@_safe
def replace_part(workdir, part, png, progress=None, cancelled=None):
    wd = Path(workdir)
    with _lock(wd):
        steps, stop = _steps([("prepare", f"替換部件 {part}", lambda: prepare(wd, replace={part: str(png)})),
                              ("expose", "重算露出範圍", lambda: expose(wd)),
                              ("export", "輸出 Spine 3.8", lambda: export(wd)),
                              ("viewer", "同步到 Viewer", lambda: _sync(wd))], progress, cancelled)
    return stop or _result(steps, f"已替換部件 {part}")


@_safe
def check(workdir):
    wd = Path(workdir)
    v = validate(wd)
    vv = viewer_bridge.validate(wd)
    checks = [{"name": c["check"], "status": c["status"], "detail": c.get("detail", "")} for c in v.get("checks", [])]
    checks += [{"name": f"viewer.{k}", "status": c["status"], "detail": c.get("detail", "")} for k, c in vv["checks"].items()]
    sts = [c["status"] for c in checks]
    status = "FAIL" if "FAIL" in sts else "BLOCKED" if "BLOCKED" in sts else "PASS"
    out = {"status": status, "message": {"PASS": "全部通過", "BLOCKED": "部分項目無法檢查", "FAIL": "有未通過的項目"}[status],
           "checks": checks}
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
    return {**r, "status": "ok", "message": "已還原到上一個版本" + ("" if ov is not None else "（這一版沒有參數紀錄，參數維持現狀）"),
            "params": get_params(wd)}


@_safe
def export_assets(workdir, dest):
    wd = Path(workdir)
    spine = wd / "spine"
    if not (spine / "character.json").exists():
        return {"status": "FAIL", "message": "還沒有輸出", "next": "先執行一鍵生成"}
    out = Path(dest) / wd.name
    out.mkdir(parents=True, exist_ok=True)
    files = [spine / "character.json", spine / "character.atlas", *spine.glob("character*.png")]
    for f in files:
        shutil.copy2(f, out / f.name)
    for sub, dst in ((spine / "images", out / "images"), (wd / "layers", out / "layers")):
        if sub.is_dir():
            shutil.copytree(sub, dst, dirs_exist_ok=True)
    if (wd / "validation_report.json").exists():
        shutil.copy2(wd / "validation_report.json", out / "validation_report.json")
    names = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
    return {"status": "ok", "message": f"已匯出到 {out}", "path": str(out), "files": names}


# ---------- Viewer ----------

@_safe
def viewer_open(workdir):
    r = viewer_bridge.open_viewer(Path(workdir))
    return {**r, "message": r.get("detail") or ("Viewer 已開啟" if r["status"] == "PASS" else r["status"]),
            **({"next": "到「環境」頁安裝 Skeleton Viewer 與 Java"} if r["status"] == "BLOCKED" else {})}


@_safe
def viewer_close(workdir):
    r = viewer_bridge.close(Path(workdir))
    return {**r, "message": r["detail"]}


def viewer_status(workdir):
    state = viewer_bridge._state(Path(workdir))
    running = viewer_bridge._running(state)
    return {"status": "ok", "running": running, "pid": state.get("pid") if running else None,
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


# ---------- 環境 ----------

# Assistant 內的處理方式：不要求使用者開命令列（doctor 的 fix 是給 CLI 用的）
APP_FIX = {"Java": "按「下載並安裝 Viewer／Java」，或按「指定既有 Java…」選 java.exe／javaw.exe",
           "Skeleton Viewer": "按「下載並安裝 Viewer／Java」，或按「指定既有 Viewer…」選官方 skeletonViewer-3.8.99.jar",
           "Python": "重新安裝 Character-to-Spine Assistant", "套件": "重新安裝 Character-to-Spine Assistant",
           "執行環境": "重新安裝 Character-to-Spine Assistant",
           "Codex": "需要時安裝並登入 Codex，再回到這裡按「重新檢查」；不影響拆圖、骨架、動畫",
           "image_generation": "需要時安裝並登入 Codex，再回到這裡按「重新檢查」",
           "Skill 安裝位置": "Assistant 不需要這一項；只有在 Claude Code／Codex 裡直接使用 Skill 時才需要",
           "Spine": "需要 .spine 專案時安裝 Spine 正式版；Assistant 照常輸出 Spine JSON 與圖片",
           "GPU": "不需處理：沒有 GPU 時以 CPU 執行，速度較慢",
           "See-through": "不需處理：使用原有拆補圖引擎", "本機補圖模型": "不需處理：露出圈補圖跳過這個來源"}


def environment(out_root=None):
    _apply_tools()
    checks = [{**c, "fix": APP_FIX.get(c["name"], "請先安裝並登入 Claude Code，再回到這裡按「重新檢查」") if c.get("fix") else ""}
              for c in doctor()]
    root = Path(out_root or "output").resolve()
    try:
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=root):
            pass
        checks.append({"name": "輸出位置", "status": "PASS", "detail": f"{root} 可寫入", "fix": ""})
    except OSError as e:
        checks.append({"name": "輸出位置", "status": "FAIL", "detail": f"{root} 無法寫入：{e}", "fix": "改選其他輸出資料夾"})
    return checks


def _download(url, dest, progress=None, stage="download"):
    try:
        _urlopen_to(url, dest, progress, stage)
    except urllib.error.URLError as e:
        if not isinstance(e.reason, ssl.SSLCertVerificationError):
            raise
        # Python 內建的憑證庫在部分機器上判定官方網站憑證過期（實測 OpenSSL 3.0.16）；改用 Windows 內建 curl（系統憑證庫）。
        # 檔案完整性仍由呼叫端的釘選 SHA-256 把關。
        if progress:
            progress(stage, None, "改用 Windows 系統憑證下載中")
        subprocess.run(["curl.exe", "-sSfL", "--max-time", "600", "-o", str(dest), url], check=True,
                       capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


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
