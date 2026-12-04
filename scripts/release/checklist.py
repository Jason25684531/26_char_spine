"""工項清單：記錄每個工項的狀態與證據，並由清單產生驗收報告。

python scripts/release/checklist.py set <id> --status PASS --title 標題 --evidence 路徑... --note 說明
python scripts/release/checklist.py report --out docs/acceptance/v1.3.1/CHECKLIST.md

清單格式：{"items": {"工項 id": {"title", "status", "evidence": [路徑...], "note"}}}，證據路徑相對專案根目錄。
report 時 PASS 但沒有證據或證據檔不存在，一律輸出為 NOT_TESTED（同 release_gate.py）；
還有 IN_PROGRESS 或空白狀態時不產生報告、以非 0 結束，結案時不得留下未定的工項。
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = "docs/acceptance/v1.3.1/checklist.json"
FINAL = ("PASS", "FAIL", "BLOCKED", "NOT_TESTED")
STATUSES = FINAL + ("IN_PROGRESS",)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8")) if Path(path).exists() else {"items": {}}


def set_item(path, iid, status=None, title=None, evidence=None, note=None):
    """新增或更新一個工項；沒給的欄位保留原值。"""
    if status is not None and status not in STATUSES:
        raise ValueError(f"狀態只能是 {'／'.join(STATUSES)}：{status!r}")
    data = load(path)
    item = data["items"].setdefault(iid, {"title": "", "status": "", "evidence": [], "note": ""})
    for k, v in (("status", status), ("title", title), ("evidence", evidence), ("note", note)):
        if v is not None:
            item[k] = v
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return item


def report(path, root=ROOT):
    """回傳 (未定的工項 id, Markdown)。有未定的工項時 Markdown 為 None。"""
    items = load(path)["items"]
    pending = [iid for iid, it in items.items() if it.get("status") not in FINAL]
    if pending:
        return pending, None
    rows, counts = [], dict.fromkeys(FINAL, 0)
    for iid, it in items.items():
        status, note, evidence = it["status"], it.get("note", ""), it.get("evidence", [])
        gone = [e for e in evidence if not (Path(root) / e).exists()]
        if status == "PASS" and (not evidence or gone):
            status, note = "NOT_TESTED", "紀錄為 PASS，但證據檔不存在：" + ("、".join(gone) or "（沒有列出證據）")
        counts[status] += 1
        ev = "<br>".join(f"`{e}`" for e in evidence) or "—"
        rows.append(f"| {iid} | {it.get('title', '')} | **{status}** | {ev} | {note.replace('|', '／') or '—'} |")
    md = ["# 工項清單", "", "、".join(f"{s} {n}" for s, n in counts.items()), "",
          "| 工項 | 標題 | 狀態 | 證據 | 說明 |", "|---|---|---|---|---|", *rows]
    return [], "\n".join(md) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=DATA)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("set")
    s.add_argument("id")
    s.add_argument("--status", choices=STATUSES)
    s.add_argument("--title")
    s.add_argument("--evidence", nargs="+")
    s.add_argument("--note")
    r = sub.add_parser("report")
    r.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    data = ROOT / a.data
    if a.cmd == "set":
        print(json.dumps(set_item(data, a.id, a.status, a.title, a.evidence, a.note), ensure_ascii=False))
        return 0
    pending, md = report(data)
    if pending:
        print("還有未定狀態的工項，不產生報告：" + "、".join(pending), file=sys.stderr)
        return 1
    (ROOT / a.out).parent.mkdir(parents=True, exist_ok=True)
    (ROOT / a.out).write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
