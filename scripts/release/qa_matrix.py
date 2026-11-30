"""v1.5.0 四層驗收矩陣：10 角色 × 24 段 × Technical／Animation／Visual／Integration，每格都有 status 與 evidence。

python scripts/release/qa_matrix.py [--dir docs/acceptance/v1.5.0] [--chars output/v1.5.0/acceptance]

只彙整既有證據檔，不重新量測。缺證據的格子寫 NOT_TESTED，不推定 PASS。
Technical 層讀 scripts/release/reexport.py 產生的 migration_summary.json；矩陣由 scripts/release/gates_v150.py 讀取判定零新增退步。
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAYERS = ("Technical", "Animation", "Visual", "Integration")
STRUCT = ("bones", "slots", "image_references", "animations", "setup_pose")
# v1.4.1 既有且未通過的美術問題（RC 目視審查 B 判不通過，判為 v1.4.1 既有）
KNOWN_VISUAL_FAIL = {("03_cyber_gambler", "happy"), ("04_jester", "happy")}
RC_NOTE = "RC（0cf45f2）畫面的審查；本 commit（89f462f）未重審"


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).is_file() else None


def rel(p):
    p = Path(p).resolve()
    return p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT) else str(p)


def review_verdicts(md):
    """目視審查表 `| 角色 | 動畫 | 判定 | …` → {(角色, 動畫): 判定}。"""
    if not md.is_file():
        return {}
    rows = re.findall(r"^\| *([^|]+?) *\| *(idle|happy|walk|shake) *\| *([^|]+?) *\|", md.read_text(encoding="utf-8"), re.M)
    return {(c.rstrip("_"), a): v for c, a, v in rows}  # 審查 A 把 05_ 寫成 05


def by_seg(rows):
    return {(r["character"], r["animation"]): r for r in rows or []}


def cell(status, evidence, **extra):
    return {"status": status, "evidence": [e for e in evidence if e], **extra}


def build(d, chars_dir):
    parity = load(d / "parity.json") or {}
    render = load(d / "render_compare" / "render_compare.json") or {}
    viewer = load(d / "viewer" / "evidence.json") or {}
    migration = (load(d / "migration_summary.json") or {}).get("characters", {})
    P, R, V = by_seg(parity.get("rows")), by_seg(render.get("rows")), by_seg(viewer.get("segments"))
    sync = {}
    for f in sorted(d.glob("sync_test*.json")):
        s = load(f)
        sync[Path(s["src"].replace("\\", "/")).name] = (s, rel(f))
    reviews = {k: review_verdicts(d / f"visual_review_{k}.md") for k in ("A", "B")}
    segs = sorted(set(P) | set(R) | set(V))
    matrix = []
    for char, anim in segs:
        wd = chars_dir / char
        vr_path = wd / "validation_report.json"
        vr = load(vr_path) or {}
        checks = {c.get("check"): c.get("status") for c in vr.get("checks", [])}
        mig = migration.get(char, {})
        struct_ok = vr and all(checks.get(k) == "PASS" for k in STRUCT) and mig.get("status") == "PASS"
        tech = cell("PASS" if struct_ok else ("FAIL" if vr else "NOT_TESTED"),
                    [rel(vr_path) if vr else None, rel(d / "migration_summary.json") if mig else None],
                    detail={k: checks.get(k, "NOT_TESTED") for k in STRUCT} | {"migration": mig.get("status", "NOT_TESTED"),
                                                                               "spine": mig.get("spine")})
        p, v = P.get((char, anim)), V.get((char, anim))
        period_ok = bool(v) and v.get("checks", {}).get("period_matches") is True  # Viewer 自己的容差：1.5 格或 10%
        anim_status = "NOT_TESTED" if not p else ("PASS" if p["status"] == "PASS" and period_ok else "FAIL")
        animation = cell(anim_status, [rel(d / "parity.json") if p else None, rel(d / "viewer" / "evidence.json") if v else None],
                         parity=p and {k: p.get(k) for k in ("pos_px", "rot_deg", "scale", "corner_px", "seam_ok", "status")},
                         viewer_period_s=v and v.get("metrics", {}).get("period_s"),
                         inherited_quality=(vr.get("animations", {}).get(anim) or {}).get("status", "NOT_TESTED"),
                         note="status 只代表與 v1.4.1 逐格一致（零退步）且 Viewer 週期正確；inherited_quality 是 v1.4.1 既有的動作品質結論，未因本版改變")
        r = R.get((char, anim))
        auto = "PASS" if r and r["status"] == "PASS" and v and v["status"] == "PASS" else ("FAIL" if (r and r["status"] == "FAIL") or (v and v["status"] == "FAIL") else "NOT_TESTED")
        rc = {k: reviews[k].get((char.rstrip("_"), anim), "未列出") for k in reviews}
        if (char, anim) in KNOWN_VISUAL_FAIL:
            vis_status, vis_note = "FAIL", "既有（v1.4.1）美術問題：happy 動畫部件斷開，RC 目視審查 B 判不通過；本版未修"
        elif auto == "FAIL":
            vis_status, vis_note = "FAIL", "自動檢查（算圖比對或 Viewer 擷取）未通過"
        else:
            vis_status, vis_note = "NOT_TESTED", f"自動檢查 {auto}；獨立目視審查只有 {RC_NOTE}，不視為 PASS"
        visual = cell(vis_status, [rel(d / "render_compare" / "render_compare.json") if r else None,
                                   v and v.get("contact_sheet") and rel(v["contact_sheet"]),
                                   rel(d / "visual_review_A.md"), rel(d / "visual_review_B.md")],
                      auto=auto, render_diff_ratio=r and r.get("diff_ratio"), rc_review=rc, note=vis_note)
        s = sync.get(char)
        hot = (s[0].get("status", "FAIL") if s else "NOT_TESTED")
        integration = cell("PASS" if v and v["status"] == "PASS" else ("FAIL" if v else "NOT_TESTED"),
                           [rel(d / "viewer" / "evidence.json") if v else None, s and s[1]],
                           viewer_pid=v and v.get("pid"), hot_reload=hot,
                           hot_reload_note=None if s else "以同一機制（c2s viewer sync），未逐一實測")
        matrix.append({"character": char, "animation": anim,
                       "layers": dict(zip(LAYERS, (tech, animation, visual, integration)))})
    totals = {L: {} for L in LAYERS}
    for row in matrix:
        for L in LAYERS:
            st = row["layers"][L]["status"]
            totals[L][st] = totals[L].get(st, 0) + 1
    return {"version": "1.5.0", "segments": len(matrix), "characters": len({r["character"] for r in matrix}),
            "layers": LAYERS, "totals": totals, "matrix": matrix}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(ROOT / "docs" / "acceptance" / "v1.5.0"))
    ap.add_argument("--chars", default=str(ROOT / "output" / "v1.5.0" / "acceptance"))
    a = ap.parse_args()
    d = Path(a.dir)
    result = build(d, Path(a.chars))
    blanks = [(r["character"], r["animation"], L) for r in result["matrix"] for L in LAYERS
              if r["layers"][L]["status"] not in ("PASS", "FAIL", "BLOCKED", "NOT_TESTED")
              or (r["layers"][L]["status"] == "PASS" and not all((ROOT / e).exists() for e in r["layers"][L]["evidence"] or ["<none>"]))]
    assert not blanks, f"有空白格：{blanks}"
    (d / "qa_matrix.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{result['characters']} 角色 × {result['segments']} 段 × 4 層 → {d / 'qa_matrix.json'}")
    print(json.dumps(result["totals"], ensure_ascii=False))
