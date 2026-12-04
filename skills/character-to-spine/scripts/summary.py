"""彙整一個 c2s 工作目錄的成品狀態，給回報與獨立驗收用。只用 Python 標準函式庫（執行環境還沒裝好時也能跑）。

python scripts/summary.py <工作目錄>      例：python scripts/summary.py output/hero

讀 validation_report.json、metadata.json、missing_parts.json、spine/viewer_state.json，輸出：整體狀態、每個檢查項目、
逐動作結論、需要人工補畫的部件與原因、補圖有效的動畫、Skeleton Viewer 的開啟與發佈狀態。結束碼一律 0：缺檔時照實寫出缺什麼，狀態以 NOT_TESTED 表示。
"""
import json
import sys
from pathlib import Path

OUTPUTS = ("layers", "spine/character.json", "spine/character.atlas", "spine/character.png", "preview", "validation_report.json", "report/visual_check.png",
           "report/repair_priority.md", "repair_tasks.md", "manual", "deliver/驗收摘要.md")


def load(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def animation_verdicts(block):
    """validation_report.json 的 animations 區塊：{動畫: {...}} 或 [{name: 動畫, ...}] 都接受。"""
    items = block.items() if isinstance(block, dict) else ((a.get("name") or a.get("animation"), a) for a in block or [])
    out = []
    for name, a in items:
        a = a if isinstance(a, dict) else {"status": a}
        reasons = a.get("reasons") or a.get("reason") or a.get("detail") or ""
        out.append((name, a.get("status") or a.get("verdict") or "NOT_TESTED",
                    "；".join(map(str, reasons)) if isinstance(reasons, list) else str(reasons)))
    return out


def viewer_lines(state):
    """spine/viewer_state.json（c2s viewer 寫的紀錄）；目前畫面是否正常以 c2s viewer validate 為準。"""
    if not state:
        return ["- NOT_TESTED：尚未在 Skeleton Viewer 開啟（c2s viewer open，或 c2s run … --viewer）"]
    pub = state.get("published") or {}
    out = [f"- 最後發佈：{pub.get('time') or '尚未發佈'}" + (f"（{len(pub.get('files', {}))} 個檔案）" if pub.get("files") else "")]
    if state.get("pid"):
        out.append(f"- Viewer 行程：PID {state['pid']}，{state.get('started', '?')} 啟動（行程結束或 PID 被重用時，下次 sync、open、close 會清除）")
    out.append("- 目前狀態請執行 c2s viewer validate（PASS／FAIL／BLOCKED）")
    return out


def summarize(wd):
    wd = Path(wd)
    report = load(wd / "validation_report.json") or {}
    meta = load(wd / "metadata.json") or {}
    missing = load(wd / "missing_parts.json") or {}
    lines = [f"# Character-to-Spine 成品摘要：{wd}", ""]
    if not report:
        lines += ["整體狀態：NOT_TESTED（沒有 validation_report.json，請先執行 c2s run 或 c2s validate）", ""]
    else:
        lines += [f"整體狀態：{report.get('status', 'NOT_TESTED')}", "", "## 檢查項目", ""]
        lines += [f"- [{c.get('status', 'NOT_TESTED')}] {c.get('check', '?')}：{c.get('detail', '')}" for c in report.get("checks", [])]
        lines.append("")

    lines += ["## 逐動作結論", ""]
    verdicts = animation_verdicts(report.get("animations"))
    lines += [f"- {n}：{s}" + (f"（{r}）" if r else "") for n, s, r in verdicts] or \
             ["- 驗收報告沒有逐動作結論（animations 區塊），以上方檢查項目為準"]

    scope = meta.get("exposure_scope")
    lines += ["", "## 補圖只對這些動畫有效", ""]
    lines.append("- " + "、".join(sorted(scope)) + "。新增動作、加大幅度、改圖層順序或單獨使用圖層之前要重跑 c2s run --resume"
                 if scope else "- 未知：metadata.json 沒有 exposure_scope（尚未計算露出範圍）")

    manual = missing.get("needs_manual") or []
    lines += ["", "## 需要人工補畫", ""]
    lines += [f"- {m.get('name', '?')}：{m.get('reason', '')}" for m in manual] or ["- 沒有"]
    if manual:
        lines.append("- 優先順序見 report/repair_priority.md，素材包在 manual/<部件>/，文字清單在 repair_tasks.md")
    if missing.get("missing_required"):
        lines += ["", "## 缺少的必要部件", "", "- " + "、".join(missing["missing_required"])]

    lines += ["", "## Skeleton Viewer 3.8.99", ""] + viewer_lines(load(wd / "spine" / "viewer_state.json"))

    lines += ["", "## 輸出位置", ""]
    lines += [f"- {p}" + ("" if (wd / p).exists() else "（不存在）") for p in OUTPUTS]
    return "\n".join(lines) + "\n"


def main(argv):
    if len(argv) != 1:
        print("用法：python summary.py <工作目錄>")
        return 0
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(summarize(argv[0]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
