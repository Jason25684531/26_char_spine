"""工作目錄讀寫量測與靜態依賴掃描（O 線，v1.5.2）。

python scripts/dev/workdir_io_probe.py scan                  # 靜態：src/ 與 skills/ 裡出現的工作目錄檔名，按檔案列出（寫／讀嫌疑）
python scripts/dev/workdir_io_probe.py census <工作目錄>      # 實際：每個頂層項目的檔案數與容量
python scripts/dev/workdir_io_probe.py op <工作目錄> update|validate [--runs 3]
    動態量測：對工作目錄副本做一次操作，比對操作前後的內容雜湊與 mtime，回報
    changed（內容真的變了）、rewritten（內容相同但被重寫，mtime 變）、created、deleted、耗時、前後檔案數與容量。
    update＝改一個動畫參數（energy 交替 1.2／1.0）後走 incremental.update（等同 Assistant 調參的核心部分，不含 Viewer 同步）。
只應該對 output/work/ 底下的副本執行（會寫入）；用 PYTHONPATH 選擇要量的程式。
"""
import argparse
import hashlib
import json
import os
import re
import statistics
import sys
import time
from pathlib import Path

NAMES = ("deliver expose gen_inputs layers manual masks preview quality repair_masks report review seethrough_candidates spine src "
         "visual_review hq backups candidates analysis.json animations.json defects.json export_report.json grid_overlay.png "
         "incremental.json layer_preview.png metadata.json missing_parts.json parts.json parts.template.json repair_history.json "
         "repair_tasks.md rig.json run_state.json source_rgba.png tuning.json validation_report.json assistant_history.json "
         "c2s_error.log").split()
WRITE_HINT = re.compile(r"save\(|save_json|write_text|write_bytes|copyfile|copy2|savez|imwrite|mkdir|open\([^)]*[\"']w")


def scan(root):
    out = {}
    for base in ("src", "skills"):
        for f in sorted((root / base).rglob("*.py")):
            for n, line in enumerate(f.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                for name in NAMES:
                    if re.search(r"[\"'/]" + re.escape(name) + r"[\"'/.]", line):
                        kind = "W?" if WRITE_HINT.search(line) else "R?"
                        out.setdefault(name, []).append(f"{kind} {f.relative_to(root).as_posix()}:{n}")
    for name in NAMES:
        rows = out.get(name, [])
        w = sorted({r[3:] .rsplit(":", 1)[0] for r in rows if r.startswith("W?")})
        r_ = sorted({r[3:].rsplit(":", 1)[0] for r in rows if r.startswith("R?")})
        print(f"{name}\n  W: {', '.join(w) or '-'}\n  R: {', '.join(r_) or '-'}")


def census(wd):
    wd = Path(wd)
    for p in sorted(wd.iterdir()):
        fs = [f for f in p.rglob("*") if f.is_file()] if p.is_dir() else [p]
        print(f"{p.name}{'/' if p.is_dir() else ''}\t{len(fs)}\t{sum(f.stat().st_size for f in fs)}")


def snap(wd):
    out = {}
    for f in Path(wd).rglob("*"):
        if f.is_file():
            st = f.stat()
            out[f.relative_to(wd).as_posix()] = (hashlib.sha256(f.read_bytes()).hexdigest(), st.st_mtime_ns, st.st_size)
    return out


def op(wd, name, i):
    wd = Path(wd)
    from character_to_spine import incremental, validator
    from character_to_spine_assistant import service
    before = snap(wd)
    t = time.perf_counter()
    if name == "update":
        service._write_params(wd, {"idle": {"energy": 1.2 if i % 2 == 0 else 1.0}})
        incremental.update(wd, motions=",".join(json.loads((wd / "animations.json").read_text(encoding="utf-8"))))
    else:
        validator.validate(wd)
    dt = time.perf_counter() - t
    after = snap(wd)
    changed = sorted(k for k in after if k in before and after[k][0] != before[k][0])
    rewritten = sorted(k for k in after if k in before and after[k][0] == before[k][0] and after[k][1] != before[k][1])
    created = sorted(set(after) - set(before))
    deleted = sorted(set(before) - set(after))
    return {"seconds": round(dt, 2), "files_before": len(before), "files_after": len(after),
            "bytes_after": sum(v[2] for v in after.values()), "changed": changed, "rewritten_same_content": rewritten,
            "created": created, "deleted": deleted,
            "written_total": len(changed) + len(rewritten) + len(created),
            "written_bytes": sum(after[k][2] for k in changed + rewritten + created)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["scan", "census", "op"])
    ap.add_argument("wd", nargs="?")
    ap.add_argument("name", nargs="?", choices=["update", "validate"])
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--json", help="完整結果存成這個檔")
    a = ap.parse_args()
    if a.cmd == "scan":
        return scan(Path(__file__).resolve().parents[2])
    if a.cmd == "census":
        return census(a.wd)
    import character_to_spine
    print("code:", character_to_spine.__file__)
    runs = [op(a.wd, a.name, i) for i in range(a.runs)]
    from collections import Counter
    top = lambda L: dict(Counter(k.split("/")[0] if "/" in k else k for k in L))
    for r in runs:  # 完整清單另存 --json 指定的檔；畫面只印各頂層項目的計數
        print(json.dumps({"seconds": r["seconds"], "files": [r["files_before"], r["files_after"]], "bytes_after": r["bytes_after"],
                          "changed": top(r["changed"]), "rewritten_same": top(r["rewritten_same_content"]), "created": top(r["created"]),
                          "deleted": top(r["deleted"]), "written_total": r["written_total"], "written_bytes": r["written_bytes"]},
                         ensure_ascii=False))
    if a.json:
        Path(a.json).write_text(json.dumps(runs, ensure_ascii=False, indent=1), encoding="utf-8")
    print("median seconds:", statistics.median(r["seconds"] for r in runs), "| median written_total:",
          statistics.median(r["written_total"] for r in runs))


if __name__ == "__main__":
    sys.exit(main())
