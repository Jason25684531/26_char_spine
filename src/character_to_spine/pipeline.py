"""共用流程：CLI 與 Skill 都走這裡。"""
from pathlib import Path

import hashlib

from . import C2SError, NeedsInput, __version__, load_json, save_json
from .analyzer import analyze
from .animation_builder import build_animations
from .exposure import expose
from .image_processor import prepare
from .preview import write_previews
from .quality import refine
from .report import report
from .rig_builder import build_rig
from .spine_exporter import DEFAULT_SPINE_VERSION
from .validator import validate


def resolve_workdir(image=None, workdir=None):
    """工作目錄：明確指定 > ./output/<圖片檔名> > 上一次使用的（絕對路徑記在 ./output/.current）。"""
    root = Path("output").resolve()
    current = root / ".current"
    if workdir:
        wd = Path(workdir).resolve()
    elif image:
        wd = root / Path(image).stem
    elif current.exists():
        return Path(current.read_text(encoding="utf-8").strip())
    else:
        raise C2SError("不知道要處理哪個工作目錄：請用 --workdir 指定，或先執行 c2s analyze <圖片>")
    root.mkdir(exist_ok=True)
    current.write_text(str(wd), encoding="utf-8")
    return wd


# 階段：(名稱, 函式名稱, 完成後一定存在的輸出)。續跑時指紋相同且輸出還在才跳過
STAGES = (("analyze", "analysis.json"), ("prepare", "metadata.json"), ("rig", "rig.json"), ("animate", "animations.json"),
          ("expose", "expose/state.json"), ("refine", "quality/quality_report.json"), ("validate", "validation_report.json"),
          ("preview", "preview"), ("report", "report/visual_check.png"))


def _code_id():
    """程式本身的指紋：同版本號但程式改了（開發中、重新打包）時，舊成果不能沿用。"""
    h = hashlib.sha256()
    for f in sorted(Path(__file__).parent.rglob("*.py")):
        h.update(f.read_bytes())
    return h.hexdigest()[:16]


CODE_ID = _code_id()


def _digest(*parts):
    h = hashlib.sha256()
    for p in parts:
        h.update(p if isinstance(p, bytes) else str(p).encode("utf-8"))
        h.update(b"|")
    return h.hexdigest()


def _files(*paths):
    """檔案或資料夾的內容指紋（不存在也算一種狀態）。"""
    out = []
    for p in map(Path, paths):
        if p.is_dir():
            out += [f"{f.relative_to(p).as_posix()}:{hashlib.sha256(f.read_bytes()).hexdigest()}" for f in sorted(p.rglob("*")) if f.is_file()]
        else:
            out.append(hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "-")
    return out


def run(image, motion="happy", workdir=None, parts=None, preset=None,
        spine_version=DEFAULT_SPINE_VERSION, spine_exe=None, resume=False, engine="auto", references=(), viewer=False):
    """analyze → prepare → rig → animate → expose → refine（含 export）→ validate → preview → report。缺資料時停在那一步並回報接續方式。
    viewer：流程完成後開啟官方 Skeleton Viewer（已開啟則同步）；結果放在 steps["viewer"]，失敗或 BLOCKED 不影響整體狀態。
    resume：讀 run_state.json，跳過指紋相同（輸入與參數都沒變）而且輸出還在的階段；中斷後接續用。
    每個階段的指紋＝前一階段的指紋＋它自己的外部輸入，所以上游改了，下游一定重做。"""
    wd = resolve_workdir(image, workdir)
    image = Path(image)
    state_path = wd / "run_state.json"
    state = load_json(state_path) if resume and state_path.exists() else {}
    sidecar = image.with_name(image.stem + ".parts.json")
    extra = {  # 各階段在前一階段之外，還會讀到的外部輸入。輪到該階段時才計算（前面的階段會寫出它們）
        # 工作目錄的 parts.json 是 analyze 寫出的正規化複本；只有沒有其他來源時它才是輸入
        "analyze": lambda: [__version__, CODE_ID, preset, engine, *_files(image, parts or (sidecar if sidecar.exists() else wd / "parts.json"))],
        "prepare": lambda: _files(wd / "parts.json", sidecar.with_name(image.stem + ".overrides"), wd / "overrides",
                                  *[Path(r) / "masks" for r in references]),
        "rig": lambda: [preset], "animate": lambda: [motion], "refine": lambda: [motion, spine_version, spine_exe or ""],
    }
    steps, skipped, fp = {}, [], ""

    def stage(name, output, call):
        nonlocal fp
        fp = _digest(fp, name, *extra.get(name, list)())
        done = state.get(name)
        if resume and done and done["fingerprint"] == fp and (wd / output).exists():
            steps[name] = done["result"]
            skipped.append(name)
            return steps[name]
        for later in [n for n, _ in STAGES][[n for n, _ in STAGES].index(name):]:
            state.pop(later, None)  # 這一階段與之後的都要重做；中斷在這裡時，續跑會從這裡開始
        steps[name] = call()
        state[name] = {"fingerprint": fp, "result": steps[name]}
        save_json(state_path, state)
        return steps[name]
    try:
        a = stage("analyze", "analysis.json", lambda: analyze(image, wd, parts, preset, engine=engine))
        if a["status"] == "unsupported":
            return {"status": "unsupported", "workdir": str(wd), "reason": a["reason"], "steps": steps}
        if a["status"] != "ok":
            state.pop("analyze", None)  # 缺資料不算完成
            save_json(state_path, state)
            reasons = a["parts_errors"] or [f"缺少必要部件：{', '.join(a['missing_required'])}"]
            raise NeedsInput("parts.json 尚未就緒：" + "；".join(reasons) + "。" + " → ".join(a["next_steps"]))
        stage("prepare", "metadata.json", lambda: prepare(wd, engine=engine, references=references))
        stage("rig", "rig.json", lambda: build_rig(wd, preset))
        stage("animate", "animations.json", lambda: build_animations(wd, motion))
        stage("expose", "expose/state.json", lambda: expose(wd))  # 被遮區只留動畫會露出的那一圈
        stage("refine", "quality/quality_report.json", lambda: refine(wd, motion, spine_version, spine_exe))  # 品質檢查與自我修正，結束時 export
        stage("validate", "validation_report.json", lambda: validate(wd))
        stage("preview", "preview", lambda: write_previews(wd))
        stage("report", "report/visual_check.png", lambda: str(report(wd)))  # 修補優先順序、三格對照、視覺驗收總覽
    except NeedsInput as e:
        return {"status": "needs_input", "workdir": str(wd), "stopped_after": list(steps), "message": str(e), "steps": steps}
    if viewer:  # 不是階段：每次都要讓 Viewer 顯示最新結果，不跳過
        steps["viewer"] = _open_viewer(wd)
    out = {"status": steps["validate"]["status"], "workdir": str(wd), "steps": steps}
    if steps["expose"].get("needs_generation"):  # 本機來源都沒補好、可以由 Agent 雲端生圖的部件與輸入圖；匯入後 --resume
        out["needs_generation"] = steps["expose"]["needs_generation"]
    if resume:
        out["skipped"] = skipped
    return out


def _open_viewer(wd):
    """Viewer 是選用元件：缺 Java／Viewer 或開啟失敗只記在這一步，不讓整個流程失敗。"""
    try:
        from . import viewer_bridge
        return viewer_bridge.open_viewer(wd)
    except Exception as e:  # noqa: BLE001 — 包含 viewer_bridge 本身載入失敗
        return {"status": "BLOCKED", "detail": f"無法開啟 Skeleton Viewer：{e}",
                "fix": "執行 Skill 資料夾內的 install.ps1 -Viewer 後再執行 c2s viewer open"}
