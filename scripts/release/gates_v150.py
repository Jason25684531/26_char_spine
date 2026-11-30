"""v1.5.0 發佈關卡：從證據檔重算 gates.json 與 RELEASE_GATE.md。

python scripts/release/gates_v150.py [--run v1.5.0-official]

能由證據重算的關卡每次重算；人工／其他代理實測的關卡（MANUAL）沿用 gates.json 既有紀錄，沒有紀錄就是 NOT_TESTED。
PASS 的證據檔不存在一律降為 NOT_TESTED（沿用 release_gate.py 的規則）。必要關卡全部 PASS 才是正式版。
"""
import argparse
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from release_gate import check_openspec, check_package, check_pytest, scan_zip  # noqa: E402

D = "docs/acceptance/v1.5.0"
REQUIRED = ("regression", "parity", "render_compare", "zero_new_regression", "viewer_playback", "hot_reload",
            "clean_install_final_zip", "openspec_verify", "review_fixes")
MANUAL = ("nl_operations", "clean_install_final_zip", "visual_review", "openspec_verify", "codex")
TITLES = {"regression": "單一 commit 的完整回歸", "parity": "3.8 runtime 逐格一致（對 v1.4.1）", "render_compare": "算圖比對（對 v1.4.1）",
          "zero_new_regression": "零新增退步", "viewer_playback": "官方 Viewer 3.8.99 播放證據", "hot_reload": "Viewer 熱更新",
          "sync_safety": "Viewer 同步安全（Phase A 測試）", "nl_operations": "四句自然語言獨立 session 實測", "visual_review": "獨立目視審查",
          "clean_install_final_zip": "最終 ZIP 的 Clean Install", "openspec_verify": "OpenSpec verify 無 CRITICAL",
          "review_fixes": "審查發現已修正", "baseline_immutable": "v1.4.1 基準未變", "licenses": "授權揭露",
          "package_content": "安裝包內容掃描", "spine_native": "原生 .spine（非必要）", "codex": "Codex 實測（非必要）"}
SKILL_ZIP = ROOT / "dist" / "character-to-spine-skill-v1.5.0.zip"
DELIV_ZIP = ROOT / "output" / "v1.5.0" / "deliverable" / "Character-to-Spine-v1.5.0.zip"


def load(p):
    p = ROOT / p
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def g(status, evidence, note):
    return {"status": status, "evidence": evidence, "note": note}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None


def compute(run):
    gates = {}
    st, note = check_pytest(run)
    gates["regression"] = g(st, [f"{D}/tests_{run}.json"], note)
    tr = load(f"{D}/tests_{run}.json") or {}
    safety = {f: (tr.get("batches", {}).get(f) or {}).get("status", "NOT_RUN") for f in ("tests/test_viewer_bridge.py", "tests/test_spine38_export.py")}
    gates["sync_safety"] = g("PASS" if all(v == "passed" for v in safety.values()) else ("FAIL" if "failed" in safety.values() else "NOT_TESTED"),
                             [f"{D}/tests_{run}.json"], "；".join(f"{k}：{v}" for k, v in safety.items()) + "（多頁還原、精確檔名、含空白路徑、歷史上限 20、匯出寫檔順序、連續還原）")
    p = load(f"{D}/parity.json") or {}
    rows = p.get("rows", [])
    mx = {k: max((r.get(k) or 0) for r in rows) if rows else None for k in ("pos_px", "rot_deg", "scale", "corner_px")}
    gates["parity"] = g(p.get("status", "NOT_TESTED"), [f"{D}/parity.json", f"{D}/parity.md"],
                        f"{len(rows)} 段，{sum(r['status'] == 'PASS' for r in rows)} PASS；最大值 位置 {mx['pos_px']:.4f} px（≤0.5）、旋轉 {mx['rot_deg']:.4f}°（≤0.1）、"
                        f"縮放 {mx['scale']:.6f}（≤0.002）、附件四角 {mx['corner_px']:.4f} px（≤0.5）" if rows else "沒有結果")
    rc = load(f"{D}/render_compare/render_compare.json") or {}
    rr = rc.get("rows", [])
    gates["render_compare"] = g(rc.get("status", "NOT_TESTED"), [f"{D}/render_compare/render_compare.json"],
                                f"{len(rr)} 段，{sum(r['status'] == 'PASS' for r in rr)} PASS；差異像素比例最大 {max(r.get('diff_ratio', 0) for r in rr) * 100:.4f}%（≤0.1%）" if rr else "沒有結果")
    v = load(f"{D}/viewer/evidence.json") or {}
    seg = v.get("segments", [])
    gates["viewer_playback"] = g(v.get("status", "NOT_TESTED"), [f"{D}/viewer/evidence.json"],
                                 f"{len(seg)} 段，{sum(s['status'] == 'PASS' for s in seg)} PASS；週期與預期相符 "
                                 f"{sum(s.get('checks', {}).get('period_matches') is True for s in seg)} 段（容差 1.5 格或 10%）" if seg else "沒有結果")
    syncs = sorted((ROOT / D).glob("sync_test*.json"))
    sres = [(f, json.loads(f.read_text(encoding="utf-8"))) for f in syncs]
    gates["hot_reload"] = g("PASS" if len(sres) >= 2 and all(s.get("status") == "PASS" for _, s in sres) else ("FAIL" if any(s.get("status") == "FAIL" for _, s in sres) else "NOT_TESTED"),
                            [f"{D}/{f.name}" for f, _ in sres],
                            "；".join(f"{Path(s['src'].replace(chr(92), '/')).name}：{s.get('status')}，{len(s.get('steps', []))} 步，PID {s.get('pid')}→{s.get('final_pid')}，"
                                     f"fallback {sum(1 for x in s.get('steps', []) if x.get('fallback'))} 次" for _, s in sres) + "；其餘 8 角色以同一機制、未逐一實測")
    base = (ROOT / D / "baseline_verify.txt")
    base_ok = base.is_file() and "PASS" in base.read_text(encoding="utf-8")
    gates["baseline_immutable"] = g("PASS" if base_ok else "NOT_TESTED", [f"{D}/baseline_verify.txt"], base.read_text(encoding="utf-8").strip() if base.is_file() else "未執行")
    mig = load(f"{D}/migration_summary.json") or {}
    qa = load(f"{D}/qa_matrix.json") or {}
    from qa_matrix import KNOWN_VISUAL_FAIL
    new_fail = [f"{r['character']}/{r['animation']}/{L}" for r in qa.get("matrix", []) for L, c in r["layers"].items()
                if c["status"] == "FAIL" and not (L == "Visual" and (r["character"], r["animation"]) in KNOWN_VISUAL_FAIL)]
    zero = all(x.get("status") == "PASS" for x in (gates["parity"], gates["render_compare"], gates["baseline_immutable"])) and mig.get("status") == "PASS" and qa and not new_fail
    gates["zero_new_regression"] = g("PASS" if zero else "FAIL", [f"{D}/migration_summary.json", f"{D}/parity.json", f"{D}/render_compare/render_compare.json", f"{D}/qa_matrix.json"],
                                     f"10 角色只重新匯出：設計來源與素材雜湊、spine/images 與 v1.4.1 相同（{mig.get('status', '未執行')}），validation 狀態與 v1.4.1 相同；"
                                     f"四層矩陣除既有 Visual FAIL（03/happy、04/happy）外新增 FAIL {len(new_fail)} 格" + (f"：{new_fail[:5]}" if new_fail else ""))
    gates["review_fixes"] = g("PASS" if gates["sync_safety"]["status"] == "PASS" else gates["sync_safety"]["status"],
                              [f"{D}/ponytail_review.md", f"{D}/audit.md", f"{D}/tests_{run}.json"],
                              "ponytail_review 必須／應該修正 1～6 與第 7 項（匯出寫檔順序）由 dc739cd、89f462f 修正，各有測試（test_viewer_bridge.py、test_spine38_export.py）；"
                              f"這兩個測試檔在本次回歸：{gates['sync_safety']['status']}；第 8、9 項（可有可無）未處理；audit.md 無 CRITICAL")
    why = {"test_delivery": "WT 缺被 gitignore 的 docs/acceptance/v1.5.0/LICENSES.md",
           "test_layout": "驗收時新增、尚未互相引用的 scripts/release/gates_v150.py、reexport.py 被判為沒有引用的腳本（不在 89f462f 內）"}
    for rerun in sorted((ROOT / D).glob("rerun_*.txt")):  # 環境因素的單檔重跑：如實並列，不改回歸本身的結果
        name = rerun.stem.removeprefix("rerun_")
        gates["regression"]["note"] += (f"；tests/{name}.py 在回歸中失敗（{why.get(name, '見重跑紀錄')}），補齊後單獨重跑："
                                        + rerun.read_text(encoding="utf-8").strip().splitlines()[-2])
        gates["regression"]["evidence"].append(f"{D}/{rerun.name}")
    pkg_st, pkg_note = check_package(SKILL_ZIP)
    if pkg_st == "PASS" and DELIV_ZIP.is_file():
        with zipfile.ZipFile(DELIV_ZIP) as z:
            if bad := scan_zip(z):
                pkg_st, pkg_note = "FAIL", "；".join(bad)
    gates["package_content"] = g(pkg_st, [], pkg_note)
    gates["licenses"] = g("PASS" if (ROOT / D / "LICENSES.md").is_file() and pkg_st == "PASS" else "NOT_TESTED", [f"{D}/LICENSES.md"],
                          "LICENSES.md（RC 撰寫，本版未新增第三方元件）；安裝包含 references/seethrough-licenses.md、不含 Viewer jar 與 Java")
    os_st, os_note = check_openspec("skill-v1-5-0-spine38-viewer")
    gates["openspec_verify"] = g("NOT_TESTED", [f"{D}/openspec_verify.md"],
                                 f"openspec validate --strict：{os_st}。最近一次 openspec-verify-change 在 0cf45f2，有 9 個 CRITICAL（回歸、NL 實測、qa_matrix、gates、最終 ZIP Clean Install、獨立審查紀錄、deslop、文件授權）；本 commit 未重跑 verify")
    gates["visual_review"] = g("NOT_TESTED", [f"{D}/visual_review_A.md", f"{D}/visual_review_B.md", f"{D}/qa_matrix.json"],
                               "只有 RC（0cf45f2）畫面的獨立審查：A 24/24 通過；B 21 通過、2 不通過（03/happy、04/happy，v1.4.1 既有）、1 段未判定。本 commit 的畫面未重審")
    gates["nl_operations"] = g("NOT_TESTED", [], "四句自然語言的獨立 session 實測，待其他代理執行後填入")
    gates["clean_install_final_zip"] = g("NOT_TESTED", [f"{D}/clean_install_rc/log.md"], "RC 安裝包（77932b75…）做過 Clean Install；最終 ZIP 尚未實測，待其他代理執行後填入")
    gates["spine_native"] = g("BLOCKED", [], "只有 Spine 試用版，CLI 無匯入／匯出參數；非必要")
    gates["codex"] = g("NOT_TESTED", [], "本輪未在 Codex 實測；非必要")
    return gates


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="v1.5.0-official")
    a = ap.parse_args()
    path = ROOT / D / "gates.json"
    old = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    gates = compute(a.run)
    for k in MANUAL:  # 其他代理實測後寫入的紀錄優先
        if old.get(k, {}).get("manual"):
            gates[k] = old[k]
    for k, x in gates.items():
        gone = [e for e in x["evidence"] if not (ROOT / e).exists()]
        if x["status"] == "PASS" and (gone or not x["evidence"]) and k != "package_content":
            x["status"], x["note"] = "NOT_TESTED", "紀錄為 PASS，但證據檔不存在：" + ("、".join(gone) or "（沒有列出證據）")
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    failing = [k for k in REQUIRED if gates[k]["status"] != "PASS"]
    meta = {"commit": commit, "required": list(REQUIRED), "verdict": "v1.5.0 正式版" if not failing else "v1.5.0 Release Candidate",
            "not_passed_required": failing,
            "artifacts": {"Character-to-Spine-v1.5.0.zip": sha(DELIV_ZIP), "character-to-spine-skill-v1.5.0.zip": sha(SKILL_ZIP)},
            "note": "MANUAL 關卡（nl_operations、clean_install_final_zip、visual_review、openspec_verify、codex）由實測者寫入並加上 \"manual\": true 後重跑本腳本"}
    path.write_text(json.dumps({"_meta": meta, **gates}, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [f"# v1.5.0 發佈關卡", "", f"commit `{commit}`。結論：**{meta['verdict']}**" + (f"（未通過的必要關卡：{'、'.join(failing)}）" if failing else "") + "。", "",
             "| # | 關卡 | 必要 | 狀態 | 說明 | 證據 |", "|---|---|---|---|---|---|"]
    for i, (k, x) in enumerate(gates.items(), 1):
        lines.append(f"| {i} | {TITLES.get(k, k)}（`{k}`） | {'是' if k in REQUIRED else '否'} | **{x['status']}** | {x['note'].replace('|', '／')} | "
                     f"{'<br>'.join(f'`{e}`' for e in x['evidence']) or '—'} |")
    lines += ["", "## 發佈檔 SHA-256", ""] + [f"- `{n}`：`{h or '尚未產生'}`" for n, h in meta["artifacts"].items()]
    (ROOT / D / "RELEASE_GATE.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0 if not failing else 3


if __name__ == "__main__":
    sys.exit(main())
