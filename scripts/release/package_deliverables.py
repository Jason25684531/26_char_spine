"""從實際輸出組出發佈資料夾 Character-to-Spine-Deliverables-v<版本>/（設計 D11）。

python scripts/release/package_deliverables.py --chars <工作目錄>... [--reports <檔案>...] [--evidence <檔案或資料夾>...] [--out <資料夾>]

- 每個角色資料夾：spine/（character.json、character.atlas、character.png、images/）、validation_report.json、layers/、preview/，
  以及 docs/acceptance/v<版本>/viewer/<角色>/ 存在時的官方 Viewer 證據（viewer/）。
- 根目錄附 CHANGELOG.md、LICENSES.md 與 SHA256SUMS.txt（每個檔案的雜湊），並在同層壓出 Character-to-Spine-v<版本>.zip。
- 每個檔案都複製自工作目錄或專案檔案；README、QUICKSTART、STATUS 由這些檔案的內容產生。
- 沒有原生 .spine 時不放替代檔，STATUS.md 寫明狀態與原因。
- 不含時間戳記：輸入沒變時重跑，MANIFEST.json 的雜湊不變。
- 完成後掃描文字檔：出現專案根目錄或使用者家目錄的絕對路徑、或有模型權重檔，就刪掉輸出並失敗。
"""
import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_skill import build as build_skill  # noqa: E402
from build_skill import __version__  # noqa: E402

CHECK_LABELS = {"bones": "骨頭階層", "slots": "插槽與附件", "image_references": "圖片引用", "animations": "動畫結構",
                "setup_pose": "初始姿勢比對", "manual_repairs": "人工修補", "visual_review": "生成補圖審查",
                "exposure_scope": "補圖適用範圍", "layer_cleanliness": "圖層乾淨度", "animation_quality": "動畫品質",
                "spine_import": "Spine 匯入 .spine", "spine_roundtrip": "Spine 往返驗證", "spine_editable": "Editor 可編輯性",
                "absent_parts": "缺少的部件", "seams": "細縫", "image_generation": "生圖補圖", "scope": "支援範圍"}
WEIGHTS = {".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".onnx", ".gguf"}
TEXT = {".md", ".json", ".txt", ".csv", ".html"}
DIRS = ("01_QuickStart", "02_Skill", "03_Characters", "04_Reports", "05_Evidence")
VIEWER_EVIDENCE = ROOT / "docs" / "acceptance" / f"v{__version__}" / "viewer"


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def package(chars, out, reports=(), evidence=(), viewer_evidence=VIEWER_EVIDENCE):
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    for d in DIRS:
        (out / d).mkdir(parents=True)
    sources = {}  # 輸出內的相對路徑 → 來源（專案內的相對路徑）；產生的檔案不在這裡

    def copy(src, dst):
        src, dst = Path(src), out / dst
        if src.is_dir():
            for f in sorted(p for p in src.rglob("*")
                            if p.is_file() and p.suffix != ".log" and not {"roundtrip", "history", ".staging"} & set(p.relative_to(src).parts)
                            and p.name != "viewer_state.json"):
                copy(f, Path(dst.relative_to(out)) / f.relative_to(src))
            return
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        sources[dst.relative_to(out).as_posix()] = _rel(src)

    zip_path = ROOT / "dist" / f"character-to-spine-skill-v{__version__}.zip"
    if not zip_path.exists():
        zip_path = build_skill()[1]
    copy(zip_path, f"02_Skill/{zip_path.name}")

    rows = []
    for i, wd in enumerate(map(Path, chars), 1):
        meta = load(wd / "metadata.json")
        name = Path(meta["image"]).stem if meta.get("image") else wd.name
        folder = f"03_Characters/{i:02d}_{name}"
        for sub in ("spine", "layers", "preview"):
            copy(wd / sub, f"{folder}/{sub}")
        copy(wd / "validation_report.json", f"{folder}/validation_report.json")
        if (Path(viewer_evidence) / name).is_dir():
            copy(Path(viewer_evidence) / name, f"{folder}/viewer")
        row = _status(wd, meta, name, folder)
        (out / folder / "STATUS.md").write_text(row.pop("md"), encoding="utf-8")
        rows.append(row)

    missing = []
    for dst, items in (("04_Reports", reports), ("05_Evidence", evidence)):
        for p in map(Path, items):
            if p.exists():
                copy(p, f"{dst}/{p.name}")
            else:
                missing.append(f"{dst}/{p.name}")

    (out / "01_QuickStart" / "QUICKSTART.md").write_text(_quickstart(zip_path.name, rows), encoding="utf-8")
    (out / "README.md").write_text(_readme(rows, missing, zip_path.name), encoding="utf-8")
    copy(ROOT / "CHANGELOG.md", "CHANGELOG.md")
    copy(ROOT / "docs" / "acceptance" / f"v{__version__}" / "LICENSES.md", "LICENSES.md")
    files = sorted(p for p in out.rglob("*") if p.is_file())
    manifest = {"version": __version__,
                "note": "source 為 null 的檔案由 scripts/release/package_deliverables.py 依其他檔案的內容產生；本檔不列入清單",
                "files": [{"path": (r := p.relative_to(out).as_posix()), "source": sources.get(r),
                           "sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "size": p.stat().st_size} for p in files]}
    (out / "MANIFEST.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    sums = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out).as_posix()}"
            for p in sorted(out.rglob("*")) if p.is_file()]
    (out / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")

    if problems := scan(out):
        shutil.rmtree(out)
        raise SystemExit("發佈資料夾不合規，已刪除：\n" + "\n".join(f"  - {p}" for p in problems))
    shutil.make_archive(str(out.parent / f"Character-to-Spine-v{__version__}"), "zip", out.parent, out.name)
    return out


def _rel(src):
    """來源路徑一律寫成專案內的相對路徑；專案外的來源只留最後兩層，不寫出開發機的絕對路徑。"""
    src = Path(src).resolve()
    return src.relative_to(ROOT).as_posix() if src.is_relative_to(ROOT) else "<專案外>/" + "/".join(src.parts[-2:])


def scan(out):
    """模型權重檔，以及文字檔中出現專案根目錄或家目錄的絕對路徑。"""
    needles = {n.lower() for p in (ROOT, Path.home()) for n in (str(p), p.as_posix(), str(p).replace("\\", "\\\\"))}
    found = []
    for p in sorted(out.rglob("*")):
        if p.suffix.lower() in WEIGHTS:
            found.append(f"{p.relative_to(out).as_posix()}：模型權重檔")
        elif p.suffix.lower() in TEXT and any(n in p.read_text(encoding="utf-8", errors="replace").lower() for n in needles):
            found.append(f"{p.relative_to(out).as_posix()}：含開發機的絕對路徑")
    return found


def _status(wd, meta, name, folder):
    """一個角色的 STATUS.md 與 README 狀態表的一列，內容取自 validation_report、metadata、missing_parts 與 Spine JSON。"""
    report = load(wd / "validation_report.json")
    checks = report.get("checks", [])
    checks = list(checks.values()) if isinstance(checks, dict) else checks
    by_key = {c.get("check"): c for c in checks}
    anims = list(load(wd / "spine" / "character.json").get("animations", {}))
    manual = load(wd / "missing_parts.json").get("needs_manual", []) if (wd / "missing_parts.json").exists() else []
    spine = by_key.get("spine_import", {"status": "NOT_TESTED", "detail": "驗收報告沒有這一項"})
    has_spine = (wd / "spine" / "character.spine").exists()

    md = [f"# {name}", "", f"總狀態：**{report.get('status', 'NOT_TESTED')}**（取自工作目錄的 `validation_report.json`）", "",
          "## 每項檢查", "", "| 檢查 | 狀態 | 說明 |", "|---|---|---|"]
    # 驗收報告的說明可能寫著工作目錄內異常影格的絕對路徑：改成 <工作目錄>，不帶出開發機路徑
    absolute = wd.resolve()
    rel = lambda t: str(t).replace(str(absolute), "<工作目錄>").replace(absolute.as_posix(), "<工作目錄>")
    md += [f"| {CHECK_LABELS.get(c.get('check'), c.get('check'))} | {c.get('status')} | {_cell(rel(c.get('detail', '')))} |"
           for c in checks]
    verdicts = _verdicts(report.get("animations"))
    if verdicts:
        md += ["", "## 每段動畫的判定", "", "| 動畫 | 判定 | 說明 |", "|---|---|---|"]
        md += [f"| {a} | {s} | {_cell(d)} |" for a, s, d in verdicts]
    md += ["", "## 剩餘的人工項目", ""]
    md += [f"- `{m['name']}`：{m.get('reason', '')}" for m in manual] or ["- 無"]
    md += ["", "## 使用前提", "",
           f"**補圖只對這些動畫有效：{'、'.join(meta.get('exposure_scope') or anims) or '（無動畫）'}。** 被遮住的區域只補了動畫會露出的那一圈；"
           "新增動作、加大幅度、改圖層順序或單獨使用圖層之前，要重新執行 `c2s run --resume` 重算露出範圍並補圖。", "",
           "`preview/` 的 GIF 是 **Python 模擬預覽**（本專案自寫的骨架求值器），不是 Spine 算圖；以 Spine 內實際播放為準。", "",
           "## 原生 Spine 專案檔（.spine）", "",
           f"狀態：**{spine.get('status')}**。{spine.get('detail', '')}", "",
           "`spine/character.spine` 已附上。" if has_spine else
           "這裡沒有 `.spine`，也沒有放任何替代檔。在 Spine（Essential 以上）用 Import Data 匯入 `spine/character.json` 即可建立。", "",
           "## 內容", "", "| 資料夾 | 內容 |", "|---|---|",
           "| `spine/` | `character.json`（Spine 3.8.99 JSON）、`character.atlas`、`character.png`（Atlas 貼圖頁）與 `images/` |",
           "| `validation_report.json` | 驗收報告 |",
           "| `viewer/` | 官方 Skeleton Viewer 3.8.99 實際播放與同步的證據（有做時才有） |",
           "| `layers/` | 透明分層 PNG（看得見的像素加上動畫會露出的那一圈） |",
           "| `preview/` | 每段動畫的 Python 模擬預覽 GIF |", ""]
    failed = [CHECK_LABELS.get(k, k) for k, c in by_key.items() if c.get("status") != "PASS" and not k.startswith("spine_")]
    return {"name": name, "folder": folder, "status": report.get("status", "NOT_TESTED"), "anims": anims,
            "failed": failed, "manual": [m["name"] for m in manual],
            "spine": "已附" if has_spine else spine.get("status"), "md": "\n".join(md)}


def _verdicts(block):
    """validation_report 的 animations 區塊（可能還不存在、格式也可能是 dict 或 list）→ [(動畫, 判定, 說明)]。"""
    if isinstance(block, dict):
        block = [{"name": k, **(v if isinstance(v, dict) else {"status": v})} for k, v in block.items()]
    if not isinstance(block, list):
        return []
    rows = []
    for v in block:
        if isinstance(v, dict):
            rows.append((v.get("name") or v.get("animation", "?"), v.get("status") or v.get("verdict", "?"),
                         v.get("detail") or v.get("reason") or "；".join(v.get("reasons", []))))
    return rows


def _cell(text):
    return str(text).replace("|", "／").replace("\n", " ")


def _quickstart(zip_name, rows):
    example = f"03_Characters/{rows[0]['folder'].split('/')[-1]}" if rows else "03_Characters/<角色>"
    return "\n".join([
        "# 快速開始", "",
        "## 1. 安裝（Windows 10／11、Python 3.11 以上）", "",
        "在發佈資料夾的根目錄開 PowerShell：", "", "```powershell",
        f"Expand-Archive 02_Skill\\{zip_name} -DestinationPath skill",
        "powershell -ExecutionPolicy Bypass -File skill\\character-to-spine\\install.ps1",
        "c2s doctor", "```", "",
        "安裝程式把 Skill 放進 `~/.claude/skills/` 與 `~/.agents/skills/`，執行環境放在 `%LOCALAPPDATA%\\character-to-spine\\`。"
        "第一次安裝要下載 numpy、Pillow、OpenCV。`c2s doctor` 每一項回報 PASS／FAIL／BLOCKED／NOT_TESTED。", "",
        "## 2. 一條指令", "", "```powershell", "c2s run hero.png --resume", "```", "",
        "第一次沒有 `hero.parts.json` 時會停下（結束碼 2），照訊息寫好部件描述後再跑一次。"
        "用 Codex 或 Claude Code 時直接說：「請將 hero.png 拆補圖、建立骨架，製作 Idle／Happy 動畫並輸出結果。」", "",
        "結果在 `output/hero/`：`spine/`（Spine JSON 與圖片）、`preview/`（預覽 GIF）、`validation_report.json`（驗收結果）、"
        "`repair_tasks.md`（需要人工補畫的部件）。", "",
        "## 3. 在 Spine 中打開", "",
        "需要 Spine Essential 以上的授權（試用版不能匯入）。", "",
        "1. Spine 選單 → Import Data。",
        f"2. 選 `{example}/spine/character.json`，縮放 1.0；圖片從同一層的 `images/` 讀取。",
        "3. 切到 Animate 模式播放各段動畫，和 `preview/` 的 GIF 對照。", "",
        "各角色的驗收結果與剩餘的人工項目見各自的 `STATUS.md`。", ""])


def _readme(rows, missing, zip_name):
    lines = [f"# Character-to-Spine v{__version__} 發佈資料夾", "",
             "把 2D 角色圖片做成 Spine 骨架動畫的工具與成品。每個檔案都複製自實際輸出或專案檔案，來源與雜湊見 `MANIFEST.json`。", "",
             "## 第一步", "",
             "打開 `01_QuickStart/QUICKSTART.md`。第一條指令（在本資料夾根目錄的 PowerShell）：", "", "```powershell",
             f"Expand-Archive 02_Skill\\{zip_name} -DestinationPath skill", "```", "",
             "## 資料夾", "", "| 資料夾 | 內容 |", "|---|---|",
             "| `01_QuickStart/` | 一頁的安裝、執行與在 Spine 中打開的說明 |",
             "| `02_Skill/` | Skill 安裝包 zip（Codex／Claude Code 共用，內含 Python Core） |",
             "| `03_Characters/NN_<角色>/` | `spine/`（Spine JSON 與圖片）、`layers/`（分層 PNG）、`preview/`（模擬預覽 GIF）、`STATUS.md`（驗收結果與人工項目） |",
             "| `04_Reports/` | 報告 PDF 與驗收報告 |",
             "| `05_Evidence/` | 比較表、雜訊量測、動態對照、審查紀錄、並排影片 |",
             "| `MANIFEST.json` | 每個檔案的路徑、來源、SHA-256 與大小 |", "",
             "## 角色狀態", "",
             "| 角色 | 總狀態 | 動畫 | 未通過或未測的檢查 | 人工部件 | .spine |", "|---|---|---|---|---|---|"]
    lines += [f"| [{r['name']}](<{r['folder']}/STATUS.md>) | {r['status']} | {'、'.join(r['anims'])} | "
              f"{'、'.join(r['failed']) or '無'} | {'、'.join(r['manual']) or '無'} | {r['spine']} |" for r in rows]
    lines += ["", "- 上表是程式量測的結果，不含目視審查。目視審查（盲審）與整體驗收結論見 `04_Reports/` 的驗收報告與 `05_Evidence/visual_review.md`；"
              "狀態是 replaced 的部件用的是覆寫圖，見 `05_Evidence/parts_changes.md`。"]
    lines += ["- 總狀態與各項檢查取自各角色的 `validation_report.json`。BLOCKED 表示缺少外部條件（人工補畫、Spine 授權），不是程式錯誤。",
              "- 補圖只對 `STATUS.md` 列出的動畫有效；新增動作或加大幅度要重算露出範圍並補圖。",
              "- `preview/` 的 GIF 是 Python 模擬預覽，不是 Spine 算圖。",
              "- 沒有原生 `.spine` 的角色不放替代檔；在 Spine 用 Import Data 匯入 `spine/character.json`。", ""]
    if missing:
        lines += ["## 缺少的檔案", "", "打包時指定了、但來源不存在："] + [f"- `{m}`" for m in missing] + [""]
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--chars", nargs="+", required=True, help="角色工作目錄（c2s run 的輸出），依序編號")
    ap.add_argument("--reports", nargs="*", default=[], help="報告 PDF 與驗收報告，放進 04_Reports/")
    ap.add_argument("--evidence", nargs="*", default=[], help="比較表、量測、審查紀錄、並排影片（檔案或資料夾），放進 05_Evidence/")
    ap.add_argument("--out", default=str(ROOT / "output" / f"v{__version__}" / "deliverable" / f"Character-to-Spine-Deliverables-v{__version__}"))
    a = ap.parse_args()
    print(package(a.chars, a.out, a.reports, a.evidence))
