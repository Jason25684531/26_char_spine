"""增量更新（設計 D6）：一張階段輸入表、plan（要重做哪些階段）、update（照表執行並記錄）。

每個階段的輸入是幾個「成分」：檔案內容雜湊、參數、該階段的演算法版本與程式指紋。紀錄存在 <工作目錄>/incremental.json，
內容是每個階段完成時各成分的雜湊；之後成分都相同就沿用，任一個不同就重做。沒有紀錄的工作目錄全部重做。
階段寫出的檔案（例如 expose 改寫的 layers/）也列為它的成分：記下的是寫完的內容，之後被別人改過就會重做。
速度只縮放時間：露出範圍的成分用去掉速度後的動畫（exposure.pose_animations），所以只改速度時 expose 沿用。
"""
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from . import C2SError, NeedsInput, exposure, gen_repair, inpaint, load_json, save_json, spine_exporter
from .animation_builder import build_animations

RECORD = "incremental.json"
STAGES = ("animate", "expose", "export")
VERSION = {"animate": "1", "expose": exposure.ALGO, "export": "1"}  # 各階段的演算法版本；程式本身改了另由 CODE_ID 涵蓋
# 露出範圍會讀（也會改寫）的檔案。expose/cache/ 是它自己的快取，內容由這些推得，不列入
EXPOSE_FILES = ("metadata.json", "source_rgba.png", "layers", "masks", "repair_masks", "expose/draft", "expose/state.json",
                "seethrough_candidates", "gen_inputs")
LABELS = {"animate": "重算動畫", "expose": "重算露出範圍", "export": "輸出 Spine 3.8"}
# 缺陷的根因 → 修復時要重做的最小階段（設計 D10，incremental-repair）。layer＝只改寫那個部件的圖層（prepare --replace）；
# check＝快速驗證（只看該部件、相接部件與該動畫）。完整驗收在全部修完後另外做一次
ROOT_CAUSES = {
    "mask": ("prepare", "expose", "export", "check"),          # 拆圖遮罩切錯（部件分離、遮擋錯誤的範圍）
    "layer_fragment": ("layer", "expose", "export", "check"),  # 圖層本身的碎片、殘影、髮絲碎片、透明邊緣
    "inpaint": ("layer", "expose", "export", "check"),         # 補圖雜色、補圖範圍不夠（只重補該部件）
    "exposure_scope": ("expose", "export", "check"),           # 動作改了、露出圈沒跟著重算
    "draw_order": ("rig", "animate", "expose", "export", "check"),
    "pivot": ("rig", "animate", "expose", "export", "check"),  # 關節位置：骨架與之後全部
    "motion": ("animate", "expose", "export", "check"),        # 幅度、曲線、動作不自然、跳動
    "timing": ("animate", "export", "check"),                  # 速度、節奏：圖層與露出範圍不變
    "loop": ("animate", "export", "check"),                    # 循環接縫：頭尾關鍵格
}


def _files(wd, rels):
    """檔案或資料夾（相對工作目錄或絕對路徑）內容的雜湊；不存在也算一種狀態。"""
    h = hashlib.sha256()
    for rel in rels:
        p = Path(wd) / rel
        for f in sorted(x for x in p.rglob("*") if x.is_file()) if p.is_dir() else [p]:
            h.update(f"{rel}/{f.relative_to(p).as_posix() if f != p else ''}:".encode())
            h.update(hashlib.sha256(f.read_bytes()).digest() if f.is_file() else b"-")
    return h.hexdigest()


def _json(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _environment(wd):
    """露出範圍讀的工作目錄外狀態：補圖紀錄資料夾（可能在圖片旁）與本機補圖模型。"""
    home = inpaint.home()
    model, run = home / inpaint.MODEL, home / "run.py"
    try:
        odir = _files(wd, [str(gen_repair.overrides_dir(wd, load_json(wd / "parts.json")).resolve())])
    except (OSError, ValueError, KeyError):
        odir = None
    return [odir, str(home), inpaint.missing(home), [model.stat().st_size, model.stat().st_mtime_ns] if model.exists() else None,
            hashlib.sha256(run.read_bytes()).hexdigest() if run.exists() else None]


def _rigid(wd):
    """骨架去掉網格的雜湊：網格在 expose 之後、輸出之前才重建（mesh.rebuild），不是 animate／expose 的輸入。"""
    p = Path(wd) / "rig.json"
    if not p.exists():
        return None
    rig = load_json(p)
    return _json({**{k: v for k, v in rig.items() if k not in ("mesh_warnings", "mesh_repair", "mesh_key")},
                  "attachments": {n: {k: v for k, v in a.items() if k != "mesh"} for n, a in rig["attachments"].items()}})


def _components(wd, stage, motions, anims=None):
    """階段的輸入成分 {名稱: 雜湊}。anims：預估的 animations.json 內容（plan 在 animate 之前用）；None＝讀檔。"""
    out = {"version": VERSION[stage], "code": exposure.CODE_ID}
    parts = load_json(wd / "parts.json") if (wd / "parts.json").exists() else {}
    if stage == "animate":
        out.update(motions=motions, rig=_rigid(wd), inputs=_files(wd, ["tuning.json", "animations.json"]),
                   overrides=_json(parts.get("motion_overrides", {})))
    elif stage == "expose":
        out.update(pose=_json(exposure.pose_animations(wd, anims)), rig=_rigid(wd), files=_files(wd, EXPOSE_FILES),
                   parts=_json({k: v for k, v in parts.items() if k not in ("motion_overrides", "mesh")}),
                   environment=_json(_environment(wd)))
    else:  # export：讀的與寫出的檔案
        spine = wd / "spine"
        pages = sorted(f"spine/{p.name}" for p in spine.glob("character*.png") if re.fullmatch(r"character\d*\.png", p.name))
        out.update(animations=_json(anims if anims is not None else load_json(wd / "animations.json")),
                   inputs=_files(wd, ["rig.json", "layers"]), mesh=_json(parts.get("mesh")),
                   outputs=_files(wd, ["spine/character.json", "spine/character.atlas", "spine/images", *pages]))
    return out


def _doc(wd):
    """incremental.json：stages（各階段的成分）與 source_overrides（上次 update 從正式檔帶進來的值）。"""
    p = Path(wd) / RECORD
    try:
        return load_json(p) if p.exists() else {}
    except (OSError, ValueError):
        return {}


def _record(wd):
    return _doc(wd).get("stages", {})


def _motions(wd, motions):
    p = Path(wd) / "animations.json"
    return motions or (",".join(load_json(p)) if p.exists() else "happy")


def _predicted_animations(wd, motions):
    """animate 現在執行會寫出的 animations.json：在暫存資料夾跑一次 build_animations，不動工作目錄。"""
    with tempfile.TemporaryDirectory() as tmp:
        for name in ("rig.json", "tuning.json", "parts.json"):
            if (wd / name).exists():
                shutil.copyfile(wd / name, Path(tmp) / name)
        build_animations(tmp, motions)
        return load_json(Path(tmp) / "animations.json")


def plan(workdir, motions=None, no_cache=False):
    """{階段: 要重做的原因（空清單＝沿用）}。在 animate 之前呼叫也準確：animate 的結果先在暫存資料夾預估；
    expose 要重做時 export 一定重做（圖層會變）。"""
    wd = Path(workdir)
    motions = _motions(wd, motions)
    rec, anims = _record(wd), _predicted_animations(wd, motions)
    out = {}
    for stage in STAGES:
        now = _components(wd, stage, motions, None if stage == "animate" else anims)
        out[stage] = ["no_cache"] if no_cache else ["沒有紀錄"] if stage not in rec else \
            sorted(k for k in now if rec[stage].get(k) != now[k])
    if out["expose"] and not out["export"]:
        out["export"] = ["expose 重做"]
    return out


def update(workdir, progress=None, cancelled=None, no_cache=False, motions=None):
    """依序 animate → expose → export，輸入沒變的階段沿用。每個階段開始前檢查取消並回報
    progress(階段, 比例, 訊息[, reused=True])；取消時回 {"status": "cancelled"}（還原由呼叫者的交易負責）。
    no_cache：全部重做，露出範圍也不讀快取。"""
    wd = Path(workdir)
    motions = _motions(wd, motions)
    rec = _record(wd)
    run = {"animate": lambda: build_animations(wd, motions), "expose": lambda: exposure.expose(wd, cache=not no_cache),
           "export": lambda: spine_exporter.export(wd)}
    steps, redone = {}, []
    for i, stage in enumerate(STAGES):
        if cancelled and cancelled():
            return {"status": "cancelled", "done": list(steps), "steps": steps, "redone": redone}
        reused = not no_cache and rec.get(stage) == _components(wd, stage, motions)  # 上游剛寫完的檔案也算進去
        if progress:
            progress(stage, i / len(STAGES), LABELS[stage] + ("（沿用）" if reused else ""), **({"reused": True} if reused else {}))
        if reused:
            steps[stage] = {"status": "reused"}
            continue
        steps[stage] = run[stage]()
        redone.append(stage)
        rec[stage] = _components(wd, stage, motions)  # 寫完之後的內容：下次比對用
        save_json(wd / RECORD, {**_doc(wd), "stages": rec})
    return {"status": "ok", "steps": steps, "redone": redone}


def write_overrides(wd, ov):
    """只寫工作目錄內的 parts.json，並讓它比 source 記的來源新（prepare 才不會要求重跑 analyze）。
    不寫 source：專案被複製或搬移後它是別的專案的絕對路徑，寫進去會改到原專案。"""
    wd = Path(wd)
    doc = load_json(wd / "parts.json")
    src = Path(doc["source"]) if doc.get("source") else None
    t = src.stat().st_mtime if src and src.exists() and src.resolve() != (wd / "parts.json").resolve() else None
    doc["motion_overrides"] = ov
    save_json(wd / "parts.json", doc)
    if t is not None and (wd / "parts.json").stat().st_mtime <= t:  # 檔案系統時間解析度不足時明確拉開
        os.utime(wd / "parts.json", (t + 1, t + 1))


def _words(ov):
    return "、".join(f"{m}.{k}＝{v}" for m, t in sorted(ov.items()) for k, v in sorted(t.items())) or "（沒有）"


_ABSENT, _UNKNOWN = object(), object()  # 這一邊沒寫這個參數；沒有基準（舊專案）


def _merge(ov, mine, last, prefer, keys):
    """逐參數（動畫.鍵，只看 keys；其他的鍵兩邊都清掉）比較基準 last（上次同步時的正式檔值）、正式檔 ov、工作目錄 mine
    （設計 D6）。回傳 (結果, 衝突 {(動畫, 鍵): (正式檔值, 工作目錄值)})。prefer："source"＝全部照正式檔；"workdir"＝衝突的鍵用工作目錄的值。"""
    out, conflicts = {}, {}
    for m, k in sorted(keys):
        s, w = ov.get(m, {}).get(k, _ABSENT), mine.get(m, {}).get(k, _ABSENT)
        # 沒有基準：工作目錄有寫的鍵分不出是誰改的，跟正式檔不同就算衝突；工作目錄沒寫的照正式檔
        b = last.get(m, {}).get(k, _ABSENT) if last is not None else _ABSENT if w is _ABSENT else _UNKNOWN
        if prefer == "source" or w == b or w == s:  # 照正式檔；只有正式檔改了（含刪除）；兩邊改成一樣
            r = s
        elif s == b or prefer == "workdir":  # 只有工作目錄改了；衝突時選了工作目錄
            r = w
        else:
            conflicts[(m, k)] = (s, w)
            continue
        if r is not _ABSENT:
            out.setdefault(m, {})[k] = r
    return out, conflicts


def update_from_source(workdir, no_cache=False, prefer=None, reset=(), reset_all=False):
    """c2s update：把正式 parts.json（圖片旁那份）的 motion_overrides 與工作目錄的（Assistant 只寫工作目錄）合併，
    只重做受影響的階段。只看 motion_overrides：正式檔的其他修改（部件、圖層順序）要 c2s run --resume 才會生效。
    以 incremental.json 的 source_overrides（上次同步值）為基準逐參數比較（_merge）：只有一邊改的採用那一邊，
    兩邊改成不同值才停下來讓使用者選（prefer："workdir"／"source"），不默默丟掉任何一邊的修改。
    合併結果寫進正式檔與工作目錄，兩邊一致並成為下次的基準。reset：要清掉的「動畫.鍵」；reset_all：全部清掉。"""
    from .analyzer import check_motion_overrides
    wd = Path(workdir)
    if not (wd / "animations.json").exists() or not (wd / "spine" / "character.json").exists():
        raise NeedsInput("這個工作目錄還沒有完整跑過，請先執行 c2s run <圖片> --resume")
    doc = load_json(wd / "parts.json")
    src = Path(doc.get("source") or wd / "parts.json")
    src_doc = load_json(src) if src.exists() else doc
    ov, mine, last = src_doc.get("motion_overrides", {}), doc.get("motion_overrides", {}), _doc(wd).get("source_overrides")
    keys = {(m, k) for d in (ov, mine) for m, t in d.items() for k in t}
    clear = keys if reset_all else {tuple(r.split(".", 1)) for r in reset}
    if clear - keys:
        raise C2SError(f"沒有這些參數可以清除：{'、'.join(sorted('.'.join(c) for c in clear - keys))}"
                       f"（正式檔：{_words(ov)}；工作目錄：{_words(mine)}；格式是 動畫.鍵，例如 happy.speed）")
    merged, conflicts = _merge(ov, mine, last, prefer, keys - clear)
    if conflicts:
        show = lambda i: "、".join(f"{m}.{k}＝{'（沒寫）' if v[i] is _ABSENT else v[i]}" for (m, k), v in conflicts.items())
        raise NeedsInput(f"動畫參數 {'、'.join(f'{m}.{k}' for m, k in conflicts)} 在正式檔 {src} 與工作目錄（通常是在 Assistant 調的）"
                         + ("的值不同，這個工作目錄沒有上次同步的紀錄，分不出是哪一邊改的" if last is None else "都改了，而且值不同")
                         + f"。正式檔：{show(0)}；工作目錄：{show(1)}。請選一個再執行：c2s update --keep-workdir"
                         "（這些參數用工作目錄的值，並寫進正式檔），或 c2s update --from-source（全部照正式檔，丟掉工作目錄的修改）")
    errors = check_motion_overrides(merged)
    if errors:
        raise C2SError("；".join(errors))
    # 複製出來的工作目錄指向原專案 src/ 裡的來源（或來源已不存在）：寫回會改到別的專案、重建舊資料夾
    own = src.exists() and not any((p / "parts.json").is_file() for p in src.resolve().parents if p != wd.resolve())
    if merged != ov and own:
        save_json(src, {**src_doc, "motion_overrides": merged})
    if merged != ov or merged != mine:
        write_overrides(wd, merged)  # 正式檔剛寫過時也要寫：工作目錄的 parts.json 要比它新
    save_json(wd / RECORD, {**_doc(wd), "source_overrides": merged if own else ov})  # 下次比較的基準＝正式檔目前的值
    return {**update(wd, no_cache=no_cache), "motion_overrides": merged,
            "note": "只套用了 motion_overrides，沒有重做品質修正與驗收報告；交付前執行 c2s validate 更新驗收報告"
                    + ("" if own or merged == ov else f"；{src} 不存在或屬於另一個工作目錄，沒有寫回，只更新了這個工作目錄")}
