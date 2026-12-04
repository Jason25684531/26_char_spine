"""交付資料夾（設計 D15）：只放美術接手與驗收需要的檔案。工作目錄的中間檔不搬、不改。

<交付資料夾>/
  spine/        character.json、character.atlas、全部貼圖頁、images/（Spine 編輯器匯入用）
  layers/       分層 PNG
  preview/      每段動畫一個預覽 GIF
  <原圖>、visual_check.png（視覺驗收總覽）、驗收摘要.md
"""
import shutil
from pathlib import Path

from . import C2SError, __version__, atlas, inside, load_json
from .animation_builder import duration
from .validator import validate

SUMMARY = "驗收摘要.md"
WORD = {"PASS": "通過", "FAIL": "待優化", "BLOCKED": "待處理", "NOT_TESTED": "尚未檢查"}  # 只是給人看的字，判定值照舊
EDITOR_ONLY = {"spine_import", "spine_roundtrip", "spine_editable"}  # 需要 Spine 編輯器的項目：環境限制，不算角色待優化
# 每個待優化的檢查項目接一句下一步；沒列到的看驗收報告
NEXT = {"exposure_scope": "補圖後改過動作或圖層順序，重新生成（--resume --regenerate）",
        "visual_review": "目視確認補過的部件並記錄判定",
        "layer_cleanliness": "清掉部件邊緣的雜點後換上",
        "seams": "加大相鄰部件的重疊後重新生成",
        "animations": "動畫太短時調低速度",
        "animation_quality": "照 report/repair_priority.md 的順序補畫或調整"}


def _original(wd):
    doc = load_json(wd / "parts.json") if (wd / "parts.json").exists() else {}
    image = doc.get("image")
    for cand in ([Path(doc["source"]).parent / image] if image and doc.get("source") else []) + ([Path(image)] if image else []):
        if cand.is_absolute() and cand.is_file():
            return cand
    return wd / "source_rgba.png"


def _delivered(out):
    """上一次交付放進 out 的檔案：它的摘要「檔案清單」列的，只取 out 裡面的路徑。
    摘要本身不算：交付中途失敗時它留著，資料夾仍認得出是交付資料夾（成功時最後覆寫）。"""
    text = (out / SUMMARY).read_text(encoding="utf-8")
    listed = text.split("## 檔案清單", 1)[1] if "## 檔案清單" in text else ""
    rels = [line[2:].strip() for line in listed.splitlines() if line.startswith("- ") and line[2:].strip() != SUMMARY]
    return [out / r for r in rels if (out / r).resolve().is_relative_to(out.resolve())]


def deliver(workdir, dest=None):
    """產生交付資料夾（預設 <工作目錄>/deliver/）。dest 已存在時只接受上一次的交付資料夾（有驗收摘要），
    並且只移除上一次交付放進去的檔案：美術自己放的（例如存在裡面的 .spine 專案）不動，列在結果的 kept。
    除了 dest 以外不寫入任何檔案（驗證以唯讀方式重算）。"""
    wd = Path(workdir)
    out = Path(dest) if dest else wd / "deliver"
    spine = wd / "spine"
    if not (spine / "character.json").exists():
        raise C2SError(f"{wd} 還沒有輸出，請先執行 c2s run")
    if out.exists() and any(out.iterdir()):
        if not (out / SUMMARY).exists():
            raise C2SError(f"{out} 不是空的，也不是交付資料夾：請指定新的或空的資料夾")
        for f in _delivered(out):
            f.unlink(missing_ok=True)
    skel = load_json(spine / "character.json")
    pages = sorted({r["page"] for r in atlas.read(spine / "character.atlas").values()}, key=lambda n: (len(n), n))
    files = [spine / "character.json", spine / "character.atlas", *(spine / p for p in pages),
             *sorted((spine / "images").glob("*.png")), *sorted((wd / "layers").glob("*.png")),
             *(wd / "preview" / f"{a}_python_simulation_preview.gif" for a in skel["animations"]),
             wd / "report" / "visual_check.png"]
    original = _original(wd)
    # Atlas 的頁名與動畫名稱來自專案檔：解析後必須仍在工作目錄內，複製目的地也必須在交付資料夾內
    plan = [(inside(wd, f.relative_to(wd)), f.relative_to(wd).as_posix() if f.parent.name != "report" else f.name)
            for f in files if f.is_file()]
    plan.append((original, original.name))
    for _, rel in plan:
        inside(out, rel)
    for src, rel in plan:
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, out / rel)
    names = sorted([rel for _, rel in plan] + [SUMMARY])
    (out / SUMMARY).write_text(_summary(wd, skel, validate(wd, save=False), names), encoding="utf-8")
    kept = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file() and p.relative_to(out).as_posix() not in names)
    shown = "、".join(kept[:5]) + (f" 等 {len(kept)} 個" if len(kept) > 5 else "")  # 美術的 Spine 專案可能有數百張圖
    return {"status": "ok", "path": str(out), "files": names, "kept": kept,
            **({"message": f"資料夾裡原本就有、不是交付產生的 {len(kept)} 個檔案沒有動：{shown}"} if kept else {})}


def _summary(wd, skel, v, names):
    """一份不必再開其他 JSON 就看得懂的摘要：待優化的項目與下一步寫在第一段。交付與否由使用者判斷，摘要不下結論。"""
    meta = load_json(wd / "metadata.json")
    manual = [e for e in meta["parts"] if e["status"] == "needs_manual"]
    per_anim = v.get("animations", {})
    bad = [c for c in v["checks"] if c["status"] in ("FAIL", "BLOCKED") and c["check"] not in EDITOR_ONLY | {"manual_repairs"}]
    anims = {n: a for n, a in per_anim.items() if a["status"] in ("FAIL", "BLOCKED")}
    problems = ([f"{e['name']}：補畫被遮住的地方（素材在工作目錄 manual/{e['name']}/，步驟見 repair_tasks.md）" for e in manual]
                + [f"{n} 動畫：{'、'.join(a['reasons']) or WORD[a['status']]}（下一步：照 report/repair_priority.md 的順序處理）"
                   for n, a in anims.items()]
                + [f"{c['check']}：{c['detail']}（下一步：{NEXT.get(c['check'], '看 validation_report.json 的說明處理')}）"
                   for c in bad])
    limited = any(c["status"] != "PASS" for c in v["checks"] if c["check"] in EDITOR_ONLY)
    head = (f"**待優化 {len(problems)} 項。** " + "；".join(problems) if problems else
            "**沒有待優化的項目。**" + ("（需要 Spine 編輯器的項目無法在這台電腦檢查）" if limited else ""))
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
