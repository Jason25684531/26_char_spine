"""c2s 命令列入口。結束碼：0 完成、1 失敗、2 需要補資料後接續、3 parts.json 宣告超出支援範圍、
4 專案正被另一個寫入者（Assistant、另一個 c2s）使用。"""
import argparse
import json
import sys
import traceback
from pathlib import Path

from . import C2SError, NeedsInput, ProjectBusy, __version__, load_json, pipeline, project_lock, save_json, spine_bridge
from .analyzer import analyze
from .doctor import doctor
from .animation_builder import MOTIONS, build_animations, parse_motions
from . import gen_repair, incremental, repair_log
from .image_processor import ENGINES, finished, prepare
from .preview import write_previews
from .deliver import deliver
from .exposure import expose
from .quality import check, refine
from .rig_builder import PRESETS, build_rig
from .spine_exporter import export
from .validator import validate
from .workdir_snapshot import restore_on_error


QUALITIES = ("standard", "high")  # 設計 D8
READ_ONLY = {"check"}  # 不取專案鎖：別的工作進行中也能檢查。validate 會寫 validation_report.json，要取鎖
READ_ONLY_ACTIONS = {("viewer", "validate"), ("repair-log", "list"), ("repair-log", "allowed"), ("mesh", "status")}
REPORT_HINT = ("照 SKILL.md 第 5～8 步檢查 layer_preview.png、report/visual_check.png 後回報；"
               "回報整份使用使用者提問的語言（中文提問就用中文），檔名與部件名稱是英文也一樣。")


def _parser():
    p = argparse.ArgumentParser(prog="c2s", description="Character-to-Spine：2D 角色圖片 → 分層 PNG → Spine 骨架與動畫")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)

    def cmd(name, help_, image=None):
        s = sub.add_parser(name, help=help_)
        if image:
            s.add_argument("image", nargs=None if image == "required" else "?", help="角色圖片（PNG/JPG）")
        s.add_argument("-w", "--workdir", help="工作目錄（預設 output/<圖片檔名>，或上一次使用的）")
        return s

    s = cmd("analyze", "讀圖、去背、檢查 parts.json", "required")
    s.add_argument("--parts", help="parts.json 路徑（預設找 <圖片>.parts.json 或工作目錄內的 parts.json）")
    s.add_argument("--preset", default=None, choices=list(PRESETS), help="預設依 parts.json 或圖片構圖決定")
    s.add_argument("--engine", default="auto", choices=list(ENGINES),
                   help="拆補圖引擎：auto（預設，See-through 結果較好的部件才採用）、legacy（v1.2.1 原有引擎）、seethrough（A/B 用）")

    s = cmd("prepare", "依 parts.json 切出透明分層 PNG", "optional")
    s.add_argument("--part", help="強制重寫這個部件的圖層（其他圖層只在內容有變時才重寫）")
    s.add_argument("--replace", action="append", default=[], metavar="NAME=PNG",
                   help="用人工修好的 PNG 取代某個部件（可重複）；已完成的專案只改寫這個部件並重新輸出，受影響的相鄰部件列在 affected")
    s.add_argument("--expand", action="store_true", help="--replace 時一併更新 affected 列出的相鄰部件")
    s.add_argument("--generated", metavar="NAME=PNG", help="生成圖：只取被遮住的像素融合進這個部件，原始看得見的像素不變")
    s.add_argument("--prompt", help="產生 --generated 這張圖用的 Prompt（寫入來源紀錄）")
    s.add_argument("--from-reference", metavar="IMAGE", help="--generated 的圖取自這張同角色參考圖，不是雲端生成")
    s.add_argument("--strategy", choices=list(gen_repair.STRATEGIES), help="這張生成圖用的策略（預設取登記時的策略）")
    s.add_argument("--begin", metavar="NAME", help="生成前登記一次嘗試（搭配 --prompt），回傳剩餘次數、策略與要交給生成工具的圖")
    s.add_argument("--reopen", metavar="NAME", help="已達上限的部件重新計次（必須附 --reason）")
    s.add_argument("--reason", help="--reopen 的理由，會寫入來源紀錄")
    s.add_argument("--rollback", metavar="NAME", help="這個部件回到上一個通過的生成成果")
    s.add_argument("--unavailable", metavar="NAME", help="生成工具用不了（沒安裝、沒登入、額度用完）：不計次數，附 --reason")
    s.add_argument("--engine", default="auto", choices=list(ENGINES), help="拆補圖引擎（見 c2s run --help）")
    s.add_argument("--quality", default="standard", choices=QUALITIES,
                   help="品質模式：standard（預設，沿用現有流程）、high（完整部件輪廓、遮擋重建走候選階梯，較慢）")
    s.add_argument("--reference", action="append", default=[], metavar="WORKDIR",
                   help="同角色、已處理過的工作目錄（可重複）：被遮住的部件以它看得見的像素對位補上，只在本機處理")

    s = cmd("review", "記錄生成式補圖的目視判定（看過 visual_review/<部件>.png 之後）")
    s.add_argument("part")
    s.add_argument("--verdict", required=True, choices=list(gen_repair.VERDICTS), help="fail 會撤回這個補圖並計一次失敗")
    s.add_argument("--note", required=True, help="看到了什麼")
    s.add_argument("--by", default="agent", help="判定者（例如 codex、claude、美術姓名）")

    cmd("consent", "記錄使用者已明確許可這個角色交給 Codex 內建 image_gen（雲端）處理", "optional")

    s = cmd("rig", "建立骨架")
    s.add_argument("--preset", default=None, choices=list(PRESETS))

    s = cmd("animate", "產生動畫關鍵影格（一律包含 idle）")
    s.add_argument("--motion", default="happy", type=_motions, help="idle 一律包含；多個以逗號分隔：" + "、".join(MOTIONS))

    s = cmd("expose", "被遮住的區域只保留動畫會露出的那一圈（需先 animate）")
    s.add_argument("--no-cache", action="store_true", help="全部重算：不沿用 expose/cache/ 裡各段動畫的露出圈與補圖結果")

    s = cmd("export", "輸出 Spine 3.8.99 JSON，並嘗試用 Spine CLI 建立 .spine；加 --to 另產生交付資料夾")
    s.add_argument("--to", metavar="FOLDER", help="交付資料夾：只含 spine/、layers/、preview/、原圖、總覽圖與驗收摘要")
    s.add_argument("--spine-exe", help="Spine.com 路徑（預設讀環境變數 SPINE_EXE 或自動尋找）")

    s = cmd("refine", "逐格檢查動畫品質並自動修正動作幅度（最多 3 輪），結束時 export")
    s.add_argument("--motion", type=_motions, help="不給時沿用專案現有的動畫；idle 一律包含；多個以逗號分隔：" + "、".join(MOTIONS))
    s.add_argument("--spine-exe")
    s.add_argument("--no-cache", action="store_true", help="重算露出圈時不讀也不寫 expose/cache/")

    cmd("validate", "檢查輸出內容並產生 validation_report.json")
    s = cmd("check", "唯讀品質檢查：不寫入工作目錄；給 --part／--motion 是快速驗證（不能當交付驗收）")
    s.add_argument("--part", action="append", default=[], help="只看這個部件與相接的部件（可重複）")
    s.add_argument("--motion", help="只看這些動畫（逗號分隔）")
    s.add_argument("--out", help="結果另存成這個 JSON 檔（必須在工作目錄外）")
    cmd("preview", "用內建算圖器輸出動畫預覽 GIF（不是 Spine 的算圖結果）")
    s = cmd("repair-log", "自行修正的嘗試紀錄（repair_history.json）：add 記一次、allowed 問還能不能試、list 列出")
    s.add_argument("action", choices=["add", "allowed", "list"])
    s.add_argument("--key", help="要修的問題：<部件>:<根因>，例如 arm_l:mask")
    s.add_argument("--strategy", help="這次用的方法，例如 parts_polygon、replace、shrink_motion")
    s.add_argument("--input", help="這次輸入的雜湊（例如改過的 parts.json 或替換圖的 SHA-256）")
    s.add_argument("--before", type=float, help="add：修之前的分數（越低越好，例如 c2s check 的問題數）")
    s.add_argument("--after", type=float, help="add：修之後的分數")
    s.add_argument("--seconds", type=float, help="add：這次花的秒數")
    s.add_argument("--adopted", action="store_true", help="add：這次的結果有採用")
    s.add_argument("--changes", default="", help="add：改了什麼")
    s.add_argument("--new-issue", action="append", default=[], help="add：這次新出現的問題（可重複）")
    s.add_argument("--max-attempts", type=int, default=3, help="allowed：同一個問題最多試幾次（預設 3）")
    s.add_argument("--max-seconds", type=float, default=600, help="allowed：同一個問題最多花幾秒（預設 600）")

    sub.add_parser("doctor", help="檢查 Python、套件、Codex、image_gen、Spine 與 Skill 安裝位置")
    s = sub.add_parser("imagegen", help="用 Codex 內建 image_gen 補單一部件：plan 列出要產圖的部件、prepare 建隔離資料夾、run 呼叫 codex、apply 本機對位後替換")
    s.add_argument("action", choices=["plan", "prepare", "run", "apply"])
    s.add_argument("target", help="plan／prepare／apply：專案（工作目錄）；run：prepare 給的代號或隔離資料夾")
    s.add_argument("--part", help="prepare／apply：部件名稱")
    s.add_argument("--image", help="apply：產出的圖")
    s = cmd("spine", "Spine Editor 橋接：import 匯入成新版本專案、open 開啟最新專案、sync 熱更新單一部件圖片")
    s.add_argument("action", choices=["import", "open", "sync"])
    s.add_argument("--part", help="sync：要更新的部件名稱")
    s.add_argument("--restore", action="store_true", help="sync：還原這個部件的上一版圖片")
    s.add_argument("--project", help="open：指定專案檔（預設最新版本）")
    s.add_argument("--spine-exe")
    s = cmd("viewer", "官方 Skeleton Viewer 3.8.99：open 開啟（已開啟則同步）、sync 發佈最新輸出、validate 檢查 Viewer 用的輸出、close 關閉")
    s.add_argument("action", choices=["open", "sync", "validate", "close"])
    s.add_argument("--restore", action="store_true", help="sync：回到上一個發佈版本")

    s = cmd("mesh", "Mesh 網格：--on／--off、目標面數、配置、各部件密度（更新骨架並重新輸出）；status 只看目前設定與面數")
    s.add_argument("action", nargs="?", choices=["status"], help="status：唯讀，列出目前設定、總面數與各部件")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--on", dest="enabled", action="store_const", const=True, help="開啟 Mesh")
    g.add_argument("--off", dest="enabled", action="store_const", const=False, help="關閉 Mesh（全部回到 region）")
    s.add_argument("--target", type=int, help="全角色目標三角面數（100～3000）")
    s.add_argument("--mode", choices=["adaptive", "uniform"], help="adaptive：靠輪廓與關節加密；uniform：均勻格點")
    s.add_argument("--part", action="append", default=[], metavar="NAME=密度", help="這個部件的相對密度（可重複），例如 部件名=2")

    s = cmd("update", "只套用動畫參數：讀正式 parts.json 的 motion_overrides，沒受影響的階段沿用（只改速度約 1 秒）；不含品質修正與驗收")
    s.add_argument("--viewer", action="store_true", help="完成後同步到官方 Skeleton Viewer（沒開就開啟）")
    s.add_argument("--no-cache", action="store_true", help="動畫、露出圈、輸出全部重做")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--keep-workdir", dest="prefer", action="store_const", const="workdir",
                   help="正式檔與工作目錄（例如在 Assistant 調的）都改了同一個參數時：用工作目錄的值，並寫進正式檔")
    g.add_argument("--from-source", dest="prefer", action="store_const", const="source",
                   help="全部照正式檔，丟掉工作目錄的修改")
    s.add_argument("--reset", nargs="*", metavar="動畫.鍵", help="把這些參數清掉、回到預設（正式檔與工作目錄都清），例如 happy.speed")
    s.add_argument("--all", action="store_true", help="搭配 --reset：清掉全部參數")

    s = cmd("run", "一次跑完整個流程", "required")
    s.add_argument("--motion", default="happy", type=_motions, help="idle 一律包含；多個以逗號分隔：" + "、".join(MOTIONS))
    s.add_argument("--parts")
    s.add_argument("--preset", default=None, choices=list(PRESETS), help="預設依 parts.json 或圖片構圖決定")
    s.add_argument("--engine", default="auto", choices=list(ENGINES),
                   help="拆補圖引擎：auto（預設，See-through 結果較好的部件才採用）、legacy（v1.2.1 原有引擎）、seethrough（A/B 用）")
    s.add_argument("--spine-exe")
    s.add_argument("--resume", action="store_true",
                   help="中斷後接續：跳過輸入沒變、輸出還在的階段（run_state.json）；已完整的專案有階段要重做時拒絕（要加 --regenerate）")
    s.add_argument("--regenerate", action="store_true",
                   help="允許改寫已有的成果：先把現有成果備份到 backups/<時間>/ 再重跑；加 --resume 時沒變的階段照樣跳過。"
                        "調參數用 c2s update、補圖用 c2s prepare --replace")
    s.add_argument("--reference", action="append", default=[], metavar="WORKDIR",
                   help="同角色、已處理過的工作目錄（可重複）：被遮住的部件以它看得見的像素對位補上，只在本機處理")
    s.add_argument("--viewer", action="store_true", help="完成後在官方 Skeleton Viewer 顯示（已開啟則同步）")
    s.add_argument("--no-cache", action="store_true", help="露出圈與補圖也全部重算（不讀 expose/cache/）")
    s.add_argument("--quality", default="standard", choices=QUALITIES,
                   help="品質模式：standard（預設，沿用現有流程）、high（完整部件輪廓、遮擋重建走候選階梯，較慢）")
    return p


def _motions(value):
    try:
        parse_motions(value)
    except C2SError as e:
        raise argparse.ArgumentTypeError(str(e))
    return value


def _dispatch(a, wd):
    if a.command == "analyze":
        return analyze(a.image, wd, a.parts, a.preset, engine=a.engine)
    if a.command == "prepare":
        if a.image and not (wd / "source_rgba.png").exists():
            analyze(a.image, wd)
        bad = [r for r in a.replace + [a.generated or "="] if "=" not in r]
        if bad:
            raise C2SError(f"--replace／--generated 格式應為 NAME=PNG，收到 {bad[0]!r}")
        gen = (*a.generated.split("=", 1), a.prompt) if a.generated else None
        if a.begin:
            return gen_repair.begin(wd, a.begin, a.prompt, a.strategy)
        if a.unavailable:
            return gen_repair.unavailable(wd, a.unavailable, a.reason)
        if a.reopen:
            gen_repair.reopen(wd, a.reopen, a.reason)
        if a.rollback:
            gen_repair.rollback(wd, a.rollback)
        replace = dict(r.split("=", 1) for r in a.replace)
        partial = replace and not gen and finished(wd)  # 已完成的專案（Standard 或 High）：只換指定部件，並接著輸出
        if not replace:
            return prepare(wd, a.part, replace, gen, a.from_reference, a.strategy, a.engine, a.reference)
        with restore_on_error(wd):  # 換圖、露出圈、輸出任何一步失敗：與 Assistant 的替換部件同一套還原（含來源旁的 overrides）
            out = prepare(wd, a.part, replace, gen, a.from_reference, a.strategy, a.engine, a.reference)
            if not partial:
                return out
            return {**out, **pipeline.expose_part(wd, list(replace), a.expand, quality=a.quality), "export": export(wd)}
    if a.command == "review":
        out = gen_repair.review(wd, a.part, a.verdict, a.note, a.by)
        prepare(wd)
        return out
    if a.command == "consent":
        if not (wd / "parts.json").exists():
            raise C2SError("要先跑一次 c2s run <圖片> 建好工作目錄（寫好 parts.json），才能記錄同意")
        return gen_repair.grant_consent(wd)
    if a.command == "rig":
        return build_rig(wd, a.preset)
    if a.command == "animate":
        return build_animations(wd, a.motion)
    if a.command == "expose":
        return expose(wd, cache=not a.no_cache)
    if a.command == "update":
        if (a.reset == [] and not a.all) or (a.all and a.reset != []):  # 只寫 --reset、只寫 --all、或兩者都給
            raise C2SError("要清哪些參數：c2s update --reset 動畫.鍵 [動畫.鍵 ...]，或 c2s update --reset --all")
        out = incremental.update_from_source(wd, a.no_cache, a.prefer, a.reset or (), a.all)
        return {**out, "viewer": pipeline._open_viewer(wd)} if a.viewer else out
    if a.command == "mesh":
        return _mesh(a, wd)
    if a.command == "export":
        out = export(wd, spine_exe=a.spine_exe)
        return {**out, "deliver": deliver(wd, a.to)} if a.to else out
    if a.command == "refine":
        return refine(wd, a.motion, a.spine_exe, cache=not a.no_cache)
    if a.command == "validate":
        return validate(wd)
    if a.command == "check":
        if a.out and Path(a.out).resolve().is_relative_to(Path(wd).resolve()):
            raise C2SError(f"--out 必須在工作目錄外（品質檢查不寫入專案）：{a.out}")
        out = check(wd, a.part or None, a.motion.split(",") if a.motion else None)
        if a.out:
            save_json(a.out, out)
        return out
    if a.command == "repair-log":
        return repair_log.command(wd, a.action, a.key, a.strategy, a.input, a.before, a.after, a.seconds, a.adopted,
                                  a.changes, a.new_issue, a.max_attempts, a.max_seconds)
    if a.command == "preview":
        return {"status": "ok", "previews": write_previews(wd)}
    if a.command == "spine":
        if a.action == "import":
            return spine_bridge.import_project(wd, a.spine_exe)
        if a.action == "open":
            return spine_bridge.open_project(wd, a.project, a.spine_exe)
        if not a.part:
            raise C2SError("c2s spine sync 需要 --part <部件名稱>")
        return spine_bridge.sync_image(wd, a.part, a.restore)
    if a.command == "viewer":
        from . import viewer_bridge
        if a.action == "sync":
            return viewer_bridge.sync(wd, restore=a.restore)
        return getattr(viewer_bridge, {"open": "open_viewer"}.get(a.action, a.action))(wd)
    kept = pipeline.backup(wd) if a.regenerate and pipeline.has_results(wd) else None
    out = pipeline.run(a.image, a.motion, a.workdir, a.parts, a.preset, spine_exe=a.spine_exe, resume=a.resume, engine=a.engine,
                       references=a.reference, viewer=a.viewer, no_cache=a.no_cache, quality=a.quality, guard=not a.regenerate)
    return {**out, "backup": kept} if kept else out


def _mesh(a, wd):
    """沒給的設定沿用 parts.json 的 mesh（B 線 mesh.configure 會整份寫回）。"""
    try:
        from . import mesh
    except ImportError:
        raise C2SError("這個版本沒有 Mesh 功能（找不到 character_to_spine.mesh）：請更新到含 Mesh 的版本") from None
    if a.action == "status":
        return mesh.status(wd)
    bad = [r for r in a.part if "=" not in r]
    if bad:
        raise C2SError(f"--part 格式應為 NAME=密度，收到 {bad[0]!r}")
    try:
        cur = load_json(wd / "parts.json").get("mesh") or {}
    except FileNotFoundError:
        cur = {}
    per_part = {**cur.get("per_part", {}),
                **{n: {**cur.get("per_part", {}).get(n, {}), "density": float(d)} for n, d in (r.split("=", 1) for r in a.part)}}
    return mesh.configure(wd, cur.get("enabled", False) if a.enabled is None else a.enabled,
                          mesh._target(cur) if a.target is None else a.target,  # 舊專案存的值超過上限：照上限
                          a.mode or cur.get("mode", "adaptive"), per_part)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    a = _parser().parse_args(argv)
    if a.command == "prepare" and a.quality != "standard" and not a.replace:  # 只有局部替換讀 --quality：不默默跑成 Standard
        _parser().error("prepare 的 --quality 只作用在 --replace 換上的部件；整個角色要 High Quality 請用 c2s run <圖片> --quality high")
    if a.command == "doctor":  # 不需要工作目錄；給人看的逐行結果
        checks = doctor()
        for c in checks:
            print(f"[{c['status']}] {c['name']}：{c['detail']}" + (f"\n    → {c['fix']}" if c["fix"] else ""))
        return 1 if any(c["status"] == "FAIL" for c in checks) else 0
    if a.command == "imagegen":
        return _imagegen(a)
    wd = None
    # 不寫入工作目錄的指令：失敗也不留 c2s_error.log，成功也不刪別的指令留下的
    quiet = (a.command, getattr(a, "action", None)) in {("check", None), ("repair-log", "list"), ("repair-log", "allowed"),
                                                        ("mesh", "status")}
    try:
        wd = pipeline.resolve_workdir(getattr(a, "image", None), a.workdir)
        if a.command in READ_ONLY or (a.command, getattr(a, "action", None)) in READ_ONLY_ACTIONS:
            result = _dispatch(a, wd)
        else:
            with project_lock(wd, f"c2s {a.command}"):
                result = _dispatch(a, wd)
    except ProjectBusy as e:  # 別的寫入者（Assistant、另一個 c2s）正在用：不寫任何檔案，也不留錯誤紀錄
        print(json.dumps({"status": "BLOCKED", "workdir": str(wd), "message": str(e), "next": "等目前的工作完成後再執行"},
                         ensure_ascii=False, indent=2))
        return 4
    except NeedsInput as e:
        print(json.dumps({"status": "needs_input", "workdir": str(wd), "message": str(e)}, ensure_ascii=False, indent=2))
        return 2
    except pipeline.Blocked as e:  # 有必要缺陷、沒有發布：交給呼叫端的是缺陷清單與候選位置，不是錯誤紀錄
        print(json.dumps(e.result, ensure_ascii=False, indent=2))
        return 1
    except Exception as e:
        log = None if quiet else _write_log(wd, argv, traceback.format_exc())
        kind = "error" if isinstance(e, C2SError) else "unexpected_error"
        print(json.dumps({"status": kind, "message": str(e), "log": log}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    if a.command == "run" and result.get("status") not in ("needs_input", "needs_parts"):
        # 放在 Agent 寫回報前最後讀到的輸出：只寫在 SKILL.md 開頭時，Ref_pic 驗收 12 次有 2 次最後回報改用英文
        result["next"] = REPORT_HINT
    print(json.dumps(result, ensure_ascii=False, indent=2))
    status = result.get("status")
    if a.command == "check":
        return 1 if status == "FAIL" else 0
    if status == "FAIL":
        checks = result.get("checks", result.get("steps", {}).get("validate", {}).get("checks", []))
        if isinstance(checks, dict):  # c2s viewer：{項目: {status, detail}}
            checks = [{"check": k, **v} for k, v in checks.items()]
        failed = [c for c in checks if c["status"] == "FAIL"] + result.get("purity", [])
        _write_log(wd, argv, "驗證失敗：\n" + json.dumps(failed, ensure_ascii=False, indent=2))
        return 1
    if not quiet:
        (Path(wd) / "c2s_error.log").unlink(missing_ok=True)  # 成功後不留上一次失敗的紀錄
    if status == "unsupported":
        return 3
    if a.command in ("spine", "viewer", "prepare") and status == "BLOCKED":  # validate 的 BLOCKED 維持結束碼 0
        return 2
    return 2 if status in ("needs_input", "needs_parts") else 0


def _imagegen(a):
    """prepare、run 不改專案圖層；apply 融合後走 prepare --replace 同一條替換與發布關卡。"""
    from . import imagegen
    try:
        if a.action in ("prepare", "apply") and not a.part or a.action == "apply" and not a.image:
            raise C2SError("prepare 需要 --part；apply 需要 --part 與 --image")
        if a.action == "plan":
            out = imagegen.plan(a.target)
        elif a.action == "run":  # 不取鎖：只在隔離資料夾工作，而且可能跑幾分鐘
            out = imagegen.run(a.target)
        else:
            with project_lock(a.target, f"c2s imagegen {a.action}"):  # 同一執行緒可重入：apply 內層的 prepare --replace 不會卡住
                if a.action == "prepare":
                    out = imagegen.prepare(a.target, a.part)
                else:
                    png, stats = imagegen.apply_fused(a.target, a.part, a.image)
                    print(json.dumps({"fuse": stats}, ensure_ascii=False), file=sys.stderr)
                    return main(["prepare", "-w", a.target, "--replace", f"{a.part}={png}"])
    except ProjectBusy as e:
        print(json.dumps({"status": "BLOCKED", "workdir": str(a.target), "message": str(e), "next": "等目前的工作完成後再執行"},
                         ensure_ascii=False, indent=2))
        return 4
    except C2SError as e:
        print(json.dumps({"status": "error", "message": str(e)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 2 if out["status"] == "NOT_TESTED" else 0


def _write_log(wd, argv, body):
    """任何失敗都留下診斷資訊。回傳 log 路徑（寫不進去時為 None）。"""
    log = Path(wd or ".") / "c2s_error.log"
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(f"command: {sys.argv if argv is None else argv}\n\n{body}", encoding="utf-8")
        return str(log)
    except OSError:
        return None


if __name__ == "__main__":
    sys.exit(main())
