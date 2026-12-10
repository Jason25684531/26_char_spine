"""共用流程：CLI 與 Skill 都走這裡。"""
from pathlib import Path

import hashlib
import math
import shutil
import time

from . import C2SError, NeedsInput, __version__, load_json, save_json
from .analyzer import analyze
from .deliver import deliver
from .animation_builder import build_animations
from . import hq
from . import incremental
from .exposure import expose
from .gen_repair import overrides_dir
from .image_processor import finished, prepare
from .preview import write_previews
from .quality import BLOCKING, PURITY_KINDS, check, refine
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


def _code_id(root=Path(__file__).parent):
    """程式本身的指紋：同版本號但程式改了（開發中、重新打包）時，舊成果不能沿用。編譯版核心是 .pyd，一併涵蓋。"""
    h = hashlib.sha256()
    for f in sorted(f for pattern in ("*.py", "*.pyd") for f in root.rglob(pattern)):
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


def has_results(wd):
    """工作目錄已有不能無聲覆寫的東西：骨架、圖層、metadata／rig，或 run_state 記過 analyze 之後的階段
    （只做過 analyze 的 unsupported 專案沒有成果，可以直接重跑）。只有原圖與 parts.json 的資料夾不算。"""
    wd = Path(wd)
    state = load_json(wd / "run_state.json") if (wd / "run_state.json").is_file() else {}
    return (any((wd / f).is_file() for f in ("spine/character.json", "metadata.json", "rig.json"))
            or any(f.is_file() for f in (wd / "layers").rglob("*")) or bool(set(state) - {"analyze"}))


def run(image, motion="happy", workdir=None, parts=None, preset=None,
        spine_exe=None, resume=False, engine="auto", references=(), viewer=False,
        before_stage=None, no_cache=False, quality="standard", guard=False):
    """analyze → prepare → rig → animate → expose → refine（含 export）→ validate → preview → report。缺資料時停在那一步並回報接續方式。
    viewer：流程完成後開啟官方 Skeleton Viewer（已開啟則同步）；結果放在 steps["viewer"]，失敗或 BLOCKED 不影響整體狀態。
    resume：讀 run_state.json，跳過指紋相同（輸入與參數都沒變）而且輸出還在的階段；中斷後接續用。
    每個階段的指紋＝前一階段的指紋＋它自己的外部輸入，所以上游改了，下游一定重做。
    before_stage(名稱)：每個階段開始前呼叫（進度回報；丟出例外＝在階段之間取消，已完成的階段不受影響）。
    quality：standard／high（設計 D8），決定純度檢查的目標輪廓。
    guard：CLI 用（設計 D6）。已有發布成果時不重新生成：沒有 resume 就拒絕；resume 只能接續中斷的專案，
    已完整的專案有階段要重做時也拒絕。拒絕時丟出 Blocked、不寫任何檔案。Assistant 的一鍵生成不帶 guard。"""
    wd = resolve_workdir(image, workdir)
    image = Path(image)
    state_path = wd / "run_state.json"
    saved = load_json(state_path) if state_path.exists() else {}
    state = saved if resume else {}
    meta_path = wd / "metadata.json"
    if resume and quality == "standard" and meta_path.is_file() and load_json(meta_path).get("quality") == "high":
        quality = "high"  # CLI 的預設是 standard：續跑沒帶 --quality 的 High 專案沿用 High，不重畫成草稿
    # High 的 expose 不留 expose/state.json（hq._publish 會刪），完成標記是 hq/report.json
    outputs = {n: "hq/report.json" if n == "expose" and quality == "high" else out for n, out in STAGES}
    # 沒做完：run_state 只記到一半（中斷），或某個階段的輸出被刪了（c2s prepare 換圖或 High Quality 會清掉驗收報告與品質報告，
    # 等 --resume 接續）。沒有 run_state 但有成果（逐步指令做的專案）視為已完整
    interrupted = bool(saved) and not all(n in saved and (wd / out).exists() for n, out in outputs.items())
    guarded = guard and has_results(wd)
    if guarded and not resume:
        why = ("；它上一次中斷了，要接續請加 --resume" if any(n not in saved for n, _ in STAGES) else
               "；它完成後被改動過（換圖或 High Quality 會清掉部分輸出），只補做被清掉的階段請加 --resume，整個重做請加 --regenerate（會先備份）"
               if interrupted else "")
        raise Blocked(_refusal(wd, image, "這個工作目錄已有成果，c2s run 不會覆寫" + why))
    sidecar = image.with_name(image.stem + ".parts.json")
    extra = {  # 各階段在前一階段之外，還會讀到的外部輸入。輪到該階段時才計算（前面的階段會寫出它們）
        # 工作目錄的 parts.json 是 analyze 寫出的正規化複本；只有沒有其他來源時它才是輸入
        "analyze": lambda: [__version__, CODE_ID, preset, engine, *_files(image, parts or (sidecar if sidecar.exists() else wd / "parts.json"))],
        # 品質模式只有非 Standard 才進指紋：既有 Standard 專案續跑時不會重做
        "prepare": lambda: [*([quality] if quality != "standard" else []),
                            *_files(wd / "parts.json", overrides_dir(wd, load_json(wd / "parts.json")), wd / "overrides",
                                    *[Path(r) / "masks" for r in references])],
        # refine 的指紋保留輸出版本（已固定 3.8.99）：既有專案續跑時不會因為拿掉 --spine-version 而重做
        "rig": lambda: [preset], "animate": lambda: [motion], "refine": lambda: [motion, DEFAULT_SPINE_VERSION, spine_exe or ""],
    }
    steps, skipped, fp = {}, [], ""

    def stage(name, output, call):
        nonlocal fp
        if before_stage:
            before_stage(name)
        fp = _digest(fp, name, *extra.get(name, list)())
        done = state.get(name)
        if resume and done and done["fingerprint"] == fp and (wd / output).exists():
            steps[name] = done["result"]
            skipped.append(name)
            return steps[name]
        if guarded and not interrupted:
            raise Blocked(_refusal(wd, image, f"這個工作目錄已有完整成果，但「{name}」階段的輸入或程式變了，"
                                              "--resume 會重新生成之後的所有階段，所以沒有執行"))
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
        stage("expose", outputs["expose"], lambda: _exposed(wd, quality, cache=not no_cache))  # Standard 只留露出圈；High 另重建完整部件
        stage("refine", "quality/quality_report.json", lambda: refine(wd, motion, spine_exe, cache=not no_cache, quality=quality))  # 品質檢查與自我修正，結束時 export
        stage("validate", "validation_report.json", lambda: validate(wd))
        stage("preview", "preview", lambda: write_previews(wd))
        stage("report", "report/visual_check.png", lambda: str(report(wd)))  # 修補優先順序、三格對照、視覺驗收總覽
    except NeedsInput as e:
        return {"status": "needs_input", "workdir": str(wd), "stopped_after": list(steps), "message": str(e), "steps": steps}
    if quality != "high":  # 增量紀錄：生成後第一次調參不重做補圖。High 不寫，因為增量更新的 expose 走 Standard
        motions = incremental._motions(wd, None)
        save_json(wd / incremental.RECORD, {**incremental._doc(wd), "stages": {
            s: incremental._components(wd, s, motions) for s in incremental.STAGES}})
    if viewer:  # 不是階段：每次都要讓 Viewer 顯示最新結果，不跳過
        steps["viewer"] = _open_viewer(wd)
    # 圖層純度（foreign／overfill／review）在 refine 最後的唯讀檢查裡，validate 不看它：有缺陷時整體狀態是 FAIL（tasks 2.5）
    q = wd / "quality" / "quality_report.json"
    purity = [d for d in (load_json(q).get("check") or {}).get("defects", []) if d["kind"] in PURITY_KINDS] if q.exists() else []
    out = {"status": "FAIL" if purity else steps["validate"]["status"], "workdir": str(wd), "steps": steps, "deliver": deliver(wd)}
    if purity:
        out["purity"] = purity
    if steps["expose"].get("needs_generation"):  # 本機來源都沒補好、可以由 Agent 雲端生圖的部件與輸入圖；匯入後 --resume
        out["needs_generation"] = steps["expose"]["needs_generation"]
    if resume:
        out["skipped"] = skipped
    return out


ROUTES = {  # 既有角色的每種操作各用一個指令（spec skill-operation-routing）
    "調整動畫參數（速度、幅度，可一次多個）": "c2s update -w {wd}",
    "只重做或替換一個部件": "c2s prepare -w {wd} --replace 部件=修好的.png",
    "品質檢查（唯讀）": "c2s check -w {wd}",
    "還原上一個發布版本": "c2s viewer sync --restore -w {wd}",
    "匯出交付資料夾": "c2s export -w {wd} --to 資料夾",
    "Mesh 開關與密度": "c2s mesh -w {wd} --on --target 面數",
    "加動作或改了 parts.json：只重做受影響的階段（先備份現有成果）": "c2s run {image} -w {wd} --resume --regenerate --motion 動作",
    "整個重新生成（先備份現有成果）": "c2s run {image} -w {wd} --regenerate",
}


def _refusal(wd, image, why):
    return {"status": "refused", "workdir": str(wd), "message": why + "；沒有改動任何檔案",
            "commands": {k: v.format(wd=f'"{wd}"', image=f'"{image}"') for k, v in ROUTES.items()},
            "next": "依要做的事改用 commands 裡對應的指令"}


def backup(wd):
    """--regenerate 前把交易範圍內的檔案（與失敗還原同一個範圍）複製到 backups/<時間>/，回傳相對路徑。"""
    from .workdir_snapshot import in_scope, outside_overrides
    wd = Path(wd)
    out = wd / "backups" / time.strftime("%Y%m%d-%H%M%S")
    odir = outside_overrides(wd)
    for f in in_scope(wd):
        # 圖片旁的 overrides 也會被重新生成改寫（撤回採用、provenance）：放進 _overrides/
        rel = Path("_overrides") / f.relative_to(odir) if odir and f.is_relative_to(odir) else f.relative_to(wd)
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, out / rel)
    return out.relative_to(wd).as_posix()


class Blocked(C2SError):
    """換上的圖層有必要缺陷（quality.BLOCKING），不發布。result：缺陷清單與候選區位置。
    丟出例外讓呼叫端的交易（CLI 的 restore_on_error、Assistant 的 _transaction）把已發布的檔案還原。"""

    def __init__(self, result):
        super().__init__(f"{result['message']}。下一步：{result['next']}")
        self.result = result


def _high(wd):
    """High Quality（設計 D8）：在露出圈之後重建完整部件；外框變了就重建骨架。"""
    r = hq.reconstruct(wd)
    if r["resized"]:
        _rerig_if_resized(wd, r["resized"])
    return {k: r[k] for k in ("cloud", "manual", "review", "resized")}


def _exposed(wd, quality, cache=True):
    r = expose(wd, cache=cache)
    return {**r, "hq": _high(wd)} if quality == "high" else r


def expose_part(wd, names, expand=False, quality="standard"):
    """局部補圖（prepare --replace）之後的露出圈（設計 D4）：只改寫 names；全部重算會改變的其他部件列在 affected，
    expand 才一併改寫。接著對這些部件與相接的部件做快速驗證。有必要缺陷時丟出 Blocked（不發布）：
    任何部件「露出卻沒有內容」（不擴大會讓動畫露出空白），或寫到的部件有 foreign／overfill／review（設計 D5）。
    被擋下的圖層與缺陷標示圖先存到候選區 candidates/<時間>/（不在交易範圍內，還原時留著；交付不含它）。
    還沒裁過露出圈的專案（prepare 不是局部的）照全部重算。"""
    wd = Path(wd)
    if not finished(wd):
        return expose(wd)
    _rerig_if_resized(wd, names)
    if not (wd / "expose" / "state.json").exists():  # High 專案：沒有露出圈，完整輪廓就是成品，只檢查換上的部件
        r = {"status": "ok", "affected": []}
    else:
        r = expose(wd, only=names)
        if expand and r["affected"]:
            r = {**expose(wd, only=[*names, *r["affected"]]), "expanded": r["affected"]}
        if quality == "high":
            r["hq"] = _high(wd)
    r["check"] = check(wd, parts=[*names, *r["affected"]], quality=quality)
    written = {*names, *r.get("expanded", [])}
    # 露出卻沒有內容看所有相接的部件（沒擴大就會露出）；純度只看這次寫到的部件，沒動的鄰居原有的問題不擋這次替換
    bad = [d for d in r["check"]["defects"] if d["kind"] in BLOCKING and (d["kind"] == "uncovered" or d["part"] in written)]
    if bad:
        bare = [d for d in bad if d["kind"] == "uncovered"]
        r.update(status="BLOCKED", defects=bad, candidates=_keep_candidates(wd, sorted(written), bad),
                 message="沒有發布，已發布的版本不變。" + "；".join(
                     f"{d['part']}：{d['kind']}" + (f"（{d['animation']}）" if d.get("animation") else "")
                     + (f"，來自 {d['from']}" if d.get("from") else "") + f"，位置 {d['bbox']}" for d in bad),
                 next="重做這次替換並一併更新相鄰部件（CLI 加 --expand）" if len(bare) == len(bad)
                 else "修正候選區的圖層（缺陷標示圖 defects.png）後重新替換")
        raise Blocked(r)
    return r


def _keep_candidates(wd, names, defects):
    """被擋下的圖層、缺陷清單與缺陷標示圖（原圖上框出位置）存到 candidates/<時間>/，回傳它相對工作目錄的路徑。"""
    from PIL import Image, ImageDraw
    out = wd / "candidates" / time.strftime("%Y%m%d-%H%M%S")
    (out / "layers").mkdir(parents=True, exist_ok=True)
    meta = {e["name"]: e for e in load_json(wd / "metadata.json")["parts"] if "file" in e}
    for n in names:
        if n in meta and (wd / meta[n]["file"]).exists():
            shutil.copyfile(wd / meta[n]["file"], out / "layers" / f"{n}.png")
    img = Image.open(wd / "source_rgba.png").convert("RGB")
    draw = ImageDraw.Draw(img)
    for d in defects:
        x, y, w, h = d["bbox"]
        draw.rectangle([x, y, x + w - 1, y + h - 1], outline=(255, 0, 0), width=2)
        draw.text((x + 2, y + 2), f"{d['part']}:{d['kind']}", fill=(255, 0, 0))
    img.save(out / "defects.png")
    save_json(out / "defects.json", defects)
    return out.relative_to(wd).as_posix()


def _rerig_if_resized(wd, names):
    """換上的圖層外框變了（prepare 依 alpha 重算外框）：骨架裡的附件尺寸與位置是照舊外框算的，要重建骨架與動畫，
    否則匯出的尺寸與圖片不符。外框沒變就不動 rig.json、animations.json（局部補圖只改指定部件）。"""
    rig, meta = load_json(wd / "rig.json"), load_json(wd / "metadata.json")
    ox, oy = meta["origin"]
    bones = {b["name"]: b["world"] for b in rig["bones"] if "world" in b}
    for e in meta["parts"]:
        a = rig["attachments"].get(e["name"])
        if e["name"] not in names or "w" not in e:
            continue
        if not a:  # parts.json 新增的部件：骨架裡還沒有它
            break
        x, y, rot = bones[e["name"]]
        c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        centre = (x + a["x"] * c - a["y"] * s, y + a["x"] * s + a["y"] * c)  # 附件中心的世界座標
        want = (e["x"] + e["w"] / 2 - ox, oy - e["y"] - e["h"] / 2)
        if (a["width"], a["height"]) != (e["w"], e["h"]) or math.dist(centre, want) > 0.1:
            break
    else:
        return
    motions = ",".join(load_json(wd / "animations.json"))
    build_rig(wd, rig["preset"])
    build_animations(wd, motions)


def _open_viewer(wd):
    """Viewer 是選用元件：缺 Java／Viewer 或開啟失敗只記在這一步，不讓整個流程失敗。"""
    try:
        from . import viewer_bridge
        return viewer_bridge.open_viewer(wd)
    except Exception as e:  # noqa: BLE001 — 包含 viewer_bridge 本身載入失敗
        return {"status": "BLOCKED", "detail": f"無法開啟 Skeleton Viewer：{e}",
                "fix": "執行 Skill 資料夾內的 install.ps1 -Viewer 後再執行 c2s viewer open"}
