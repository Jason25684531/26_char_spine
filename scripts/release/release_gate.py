"""發佈關卡彙整：逐項列出 PASS／FAIL／BLOCKED／NOT_TESTED 與證據。任何一項不是 PASS 就只能稱為候選版本。

python scripts/release/release_gate.py [--gates docs/acceptance/v1.2.1/gates.json] [--out docs/acceptance/v1.2.1/RELEASE_GATE.md]

gates.json 記錄人工或 Agent 實際驗收過的關卡：{"關卡 id": {"status": ..., "evidence": [路徑...], "note": ...}}。
證據檔不存在的關卡一律降為 NOT_TESTED；能由程式重算的關卡（OpenSpec、完整測試、安裝包內容）當場重算，不採信紀錄。
"""
import argparse
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from character_to_spine import __version__  # noqa: E402

GATES = [
    ("openspec", "OpenSpec strict validate"),
    ("pytest", "完整 pytest 回歸測試"),
    ("seethrough_env", "See-through 本機環境、低顯存配置與資源紀錄"),
    ("pilots_ab", "三張試點 A/B 與目視判定"),
    ("per_character", "十張角色逐張驗收（不取平均）"),
    ("manual_parts", "面試四張人工補畫部件 ≤ 6"),
    ("half_body", "半身與截切式構圖"),
    ("licenses", "See-through 程式與權重授權揭露"),
    ("self_correction", "AI 自主修正失敗案例驗收"),
    ("resume", "任務中斷續跑驗收"),
    ("single_part", "指定部件修正、其他部件不變"),
    ("clean_install", "乾淨環境 Skill 安裝"),
    ("one_command", "Codex 一條指令完整執行"),
    ("art_quality", "分層 PNG、骨架與動畫品質"),
    ("spine_bridge", "Spine Bridge 可行性"),
    ("spine_native", "原生 .spine 匯入、編輯、儲存、重新開啟"),
]
STATUSES = ("PASS", "FAIL", "BLOCKED", "NOT_TESTED")


def check_openspec(change):
    r = subprocess.run(f'openspec validate {change} --strict', shell=True, cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return ("PASS" if r.returncode == 0 else "FAIL"), (r.stdout + r.stderr).strip()[-200:]


def check_pytest(name):
    path = ROOT / "output" / "test_runs" / f"{name}.json"
    if not path.exists():
        return "NOT_TESTED", f"沒有 {path.relative_to(ROOT)}（用 scripts/release/run_tests.py --name {name} 執行）"
    d = json.loads(path.read_text(encoding="utf-8"))
    collected = {f"tests/{f.name}" for f in (ROOT / "tests").glob("test_*.py")}
    missing = sorted(collected - set(d["batches"]))
    pending = [k for k, b in d["batches"].items() if b.get("status") not in ("passed", "failed")]
    if missing or pending or "summary" not in d:
        return "NOT_TESTED", "完整測試沒有跑完：" + "、".join(missing + pending)
    s = d["summary"]
    return ("PASS" if not s["failed"] else "FAIL"), f"{s['passed']} passed、{s['failed']} failed、{s['skipped']} skipped（{path.relative_to(ROOT).as_posix()}）"


def check_package(zip_path):
    """安裝包內容：Skill 必要檔案都在、SKILL.md 引用的 references 存在、沒有開發機的絕對路徑。"""
    if not zip_path.exists():
        return "NOT_TESTED", f"沒有 {zip_path.name}"
    problems = []
    with zipfile.ZipFile(zip_path) as z:
        names = set(z.namelist())
        need = ["character-to-spine/SKILL.md", "character-to-spine/scripts/c2s.py", "character-to-spine/install.ps1",
                "character-to-spine/core/constraints.txt"]
        problems += [f"缺少 {n}" for n in need if n not in names]
        if not any(n.startswith("character-to-spine/core/") and n.endswith(".whl") for n in names):
            problems.append("缺少 core/*.whl")
        if "character-to-spine/references/seethrough-licenses.md" not in names:
            problems.append("缺少 See-through 授權說明 references/seethrough-licenses.md")
        problems += [f"安裝包不得包含模型權重：{n}" for n in names if n.endswith((".safetensors", ".ckpt", ".bin", ".gguf"))]
        skill = z.read("character-to-spine/SKILL.md").decode("utf-8") if "character-to-spine/SKILL.md" in names else ""
        problems += [f"SKILL.md 引用了不存在的 {r}" for r in sorted(set(re.findall(r"references/[\w.-]+\.md", skill)))
                     if f"character-to-spine/{r}" not in names]
        for n in names:
            if n.endswith((".md", ".py", ".ps1", ".txt", ".json")):
                text = z.read(n).decode("utf-8", errors="replace")
                if re.search(r"[A-Za-z]:\\\\(Users|Project)\\\\|C:/Users/|/Users/[a-z0-9_]+/", text, re.I):
                    problems.append(f"{n} 含有開發機的絕對路徑")
                if f"version: \"{__version__}\"" not in text and n.endswith("SKILL.md"):
                    problems.append(f"SKILL.md 的版本不是 {__version__}")
    return ("FAIL" if problems else "PASS"), "；".join(problems) or f"{zip_path.name} 內容完整、沒有開發機路徑"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gates", default=f"docs/acceptance/v{__version__}/gates.json")
    ap.add_argument("--out", default=f"docs/acceptance/v{__version__}/RELEASE_GATE.md")
    ap.add_argument("--change", default="skill-v1-3-0-seethrough-prepare")
    a = ap.parse_args()
    recorded = json.loads((ROOT / a.gates).read_text(encoding="utf-8")) if (ROOT / a.gates).exists() else {}
    rows = []
    for gid, title in GATES:
        rec = recorded.get(gid, {})
        if gid == "openspec":
            status, note = check_openspec(a.change)
            evidence = ["openspec validate --strict（當場執行）"]
        elif gid == "pytest":
            status, note = check_pytest(f"v{__version__}")
            evidence = [f"output/test_runs/v{__version__}.json"]
        else:
            status, note, evidence = rec.get("status", "NOT_TESTED"), rec.get("note", "沒有驗收紀錄"), rec.get("evidence", [])
            if status not in STATUSES:
                status, note = "NOT_TESTED", f"紀錄的狀態 {status!r} 不合法"
            gone = [e for e in evidence if not (ROOT / e).exists()]
            if status == "PASS" and (not evidence or gone):
                status, note = "NOT_TESTED", "紀錄為 PASS，但證據檔不存在：" + ("、".join(gone) or "（沒有列出證據）")
            if gid == "clean_install" and status == "PASS":
                pkg_status, pkg_note = check_package(ROOT / "dist" / f"character-to-spine-skill-v{__version__}.zip")
                if pkg_status != "PASS":
                    status, note = pkg_status, pkg_note
                else:
                    note += "；" + pkg_note
        rows.append((gid, title, status, note, evidence))
    final = all(r[2] == "PASS" for r in rows)
    lines = [f"# v{__version__} 發佈關卡", "", f"結論：**{'正式版本' if final else '候選版本（RC）'}**。"
             + ("" if final else "下列不是 PASS 的關卡完成前，不得稱為正式交付。"), "",
             "| # | 關卡 | 狀態 | 說明 | 證據 |", "|---|---|---|---|---|"]
    for i, (gid, title, status, note, evidence) in enumerate(rows, 1):
        lines.append(f"| {i} | {title} | **{status}** | {note.replace('|', '／')} | {'<br>'.join(f'`{e}`' for e in evidence) or '—'} |")
    (ROOT / a.out).parent.mkdir(parents=True, exist_ok=True)
    (ROOT / a.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0 if final else 3


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
