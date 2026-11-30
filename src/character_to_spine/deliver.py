"""交付資料夾（設計 D15）：只放美術接手與驗收需要的檔案。工作目錄的中間檔不搬、不改。

<交付資料夾>/
  spine/        character.json、character.atlas、全部貼圖頁、images/（Spine 編輯器匯入用）
  layers/       分層 PNG
  preview/      每段動畫一個預覽 GIF
  <原圖>、visual_check.png（視覺驗收總覽）、驗收摘要.md
"""
import shutil
from pathlib import Path

from . import C2SError, __version__, load_json
from .animation_builder import duration
from .validator import validate
from .viewer_bridge import _pages

SUMMARY = "驗收摘要.md"
WORD = {"PASS": "通過", "FAIL": "未通過", "BLOCKED": "受限", "NOT_TESTED": "未測試"}
EDITOR_ONLY = {"spine_import", "spine_roundtrip", "spine_editable"}  # 需要 Spine 編輯器的項目：環境限制，不算角色未通過


def _original(wd):
    doc = load_json(wd / "parts.json") if (wd / "parts.json").exists() else {}
    image = doc.get("image")
    for cand in ([Path(doc["source"]).parent / image] if image and doc.get("source") else []) + ([Path(image)] if image else []):
        if cand.is_absolute() and cand.is_file():
            return cand
    return wd / "source_rgba.png"


def deliver(workdir, dest=None):
    """產生交付資料夾（預設 <工作目錄>/deliver/）。dest 已存在時只覆蓋上一次的交付資料夾（有驗收摘要），不碰別的資料夾。
    除了 dest 以外不寫入任何檔案（驗證以唯讀方式重算）。"""
    wd = Path(workdir)
    out = Path(dest) if dest else wd / "deliver"
    spine = wd / "spine"
    if not (spine / "character.json").exists():
        raise C2SError(f"{wd} 還沒有輸出，請先執行 c2s run")
    if out.exists() and any(out.iterdir()):
        if not (out / SUMMARY).exists():
            raise C2SError(f"{out} 不是空的，也不是交付資料夾：請指定新的或空的資料夾")
        shutil.rmtree(out)
    skel = load_json(spine / "character.json")
    files = [spine / "character.json", spine / "character.atlas", *(spine / p for p in _pages(spine)),
             *sorted((spine / "images").glob("*.png")), *sorted((wd / "layers").glob("*.png")),
             *(wd / "preview" / f"{a}_python_simulation_preview.gif" for a in skel["animations"]),
             wd / "report" / "visual_check.png"]
    original = _original(wd)
    plan = [(f, f.relative_to(wd).as_posix() if f.parent.name != "report" else f.name) for f in files if f.is_file()]
    plan.append((original, original.name))
    for src, rel in plan:
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, out / rel)
    names = sorted([rel for _, rel in plan] + [SUMMARY])
    (out / SUMMARY).write_text(_summary(wd, skel, validate(wd, save=False), names), encoding="utf-8")
    return {"status": "ok", "path": str(out), "files": names}


def _summary(wd, skel, v, names):
    """一份不必再開其他 JSON 就能判斷是否通過的摘要：未通過的項目寫在第一段。"""
    meta = load_json(wd / "metadata.json")
    manual = [e for e in meta["parts"] if e["status"] == "needs_manual"]
    per_anim = v.get("animations", {})
    bad = [c for c in v["checks"] if c["status"] in ("FAIL", "BLOCKED") and c["check"] not in EDITOR_ONLY | {"manual_repairs"}]
    anims = {n: a for n, a in per_anim.items() if a["status"] in ("FAIL", "BLOCKED")}
    problems = ([f"{e['name']} 需要人工補畫" for e in manual]
                + [f"{n} 動畫：{'、'.join(a['reasons']) or WORD[a['status']]}" for n, a in anims.items()]
                + [f"{c['check']}：{c['detail']}" for c in bad])
    limited = any(c["status"] != "PASS" for c in v["checks"] if c["check"] in EDITOR_ONLY)
    head = ("**未通過。** " + "；".join(problems) if problems else
            "**通過。** 品質檢查沒有未通過的項目" + ("（需要 Spine 編輯器的項目無法在這台電腦檢查）" if limited else ""))
    lines = [f"# 驗收摘要：{wd.name}", "", head, "", "## 基本資料", "", f"- 角色：{wd.name}",
             f"- 版本：Character-to-Spine {__version__}，Spine {skel['skeleton'].get('spine')} JSON", "", "## 動畫", ""]
    lines += [f"- {n}：{duration(a)} 秒（{WORD[per_anim.get(n, {}).get('status', 'NOT_TESTED')]}）" for n, a in skel["animations"].items()]
    lines += ["", "## 部件", ""] + [f"- {e['name']}" + ("（需要人工補畫）" if e in manual else "") for e in meta["parts"]]
    lines += ["", "## 品質檢查", ""]
    lines += [f"- {WORD.get(c['status'], c['status'])}：{c['check']}" + (f"（{c['detail']}）" if c.get("detail") else "")
              for c in v["checks"]]
    lines += ["", "## 需要人工補畫", ""] + ([f"- {e['name']}：{e.get('reason') or ''}" for e in manual] or ["- 沒有"])
    lines += ["", "## 檔案清單", ""] + [f"- {n}" for n in names]
    return "\n".join(lines) + "\n"
