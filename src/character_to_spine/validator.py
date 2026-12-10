"""檢查實際輸出內容，不只看程式有沒有報錯。每個檢查項目的狀態：PASS / FAIL / BLOCKED / NOT_TESTED。"""
from pathlib import Path

import numpy as np
from PIL import Image

from . import NeedsInput, cleanliness, gen_repair, load_json, save_json
from .animation_builder import CHANNELS, duration
from .exposure import UNCOVERED_MAX, scope_fingerprint
from .image_processor import composite, masked_mae
from .preview import render_setup_pose
from .rig_builder import default_role

# 骨架初始姿勢算圖與圖層重組在前景範圍內的平均差異上限（0~1）。
# 合成角色實測 < 0.01；任一附件偏移 15px 或旋轉方向錯誤都會遠超過此值。
SETUP_POSE_MAX_MAE = 0.02
HAPPY_MIN_SECONDS = 2.0


FOOT_SINK_MAX = 0.2   # 腳低於初始位置的上限（角色高度的 %）
LOOP_JUMP_MAX = 0.5   # 循環最後一格到第一格，任何骨頭的位置跳動上限（角色高度的 %）
ORDER = ("FAIL", "BLOCKED", "NOT_TESTED", "PASS")  # 由差到好：整體與逐動作的結論都取最差的一項


def stress(wd):
    """Layer 3 動畫壓力量測，直接讀交付的 spine/character.json（30 fps）。"""
    from .preview import world_matrices
    skel = load_json(Path(wd) / "spine" / "character.json")
    h = skel["skeleton"]["height"] or 1
    setup = world_matrices(skel)
    rig = Path(wd) / "rig.json"
    bust = rig.exists() and load_json(rig).get("preset") == "humanoid-bust"
    # 半身沒有地面：截切式畫面上的腿只是跟著身體往下彈，不是腳踩在地上
    legs = [] if bust else [b["name"] for b in skel["bones"] if b["name"].startswith("leg_")]
    out = {"foot_sink_pct": 0.0, "foot_sink_at": None, "loop_jump_pct": 0.0, "loop_jump_at": None}
    for an, anim in skel["animations"].items():
        end = duration(anim)
        for t in [i / 30 for i in range(int(end * 30) + 1)]:
            w = world_matrices(skel, an, t)
            for leg in legs:
                sink = 100 * (setup[leg][1, 2] - w[leg][1, 2]) / h
                if sink > out["foot_sink_pct"]:
                    out.update(foot_sink_pct=round(sink, 3), foot_sink_at=f"{an} t={t:.2f}s {leg}")
        a, b = world_matrices(skel, an, end), world_matrices(skel, an, 0)
        for name in a:
            jump = 100 * float(((a[name][:2, 2] - b[name][:2, 2]) ** 2).sum() ** 0.5) / h
            if jump > out["loop_jump_pct"]:
                out.update(loop_jump_pct=round(jump, 3), loop_jump_at=f"{an} {name}")
    return out


def validate(workdir, save=True):
    """save=False：不寫 validation_report.json（唯讀的品質檢查用）。"""
    wd = Path(workdir)
    json_path = wd / "spine" / "character.json"
    if not json_path.exists():
        raise NeedsInput(f"{wd} 尚未匯出，請先執行 c2s export")
    skel, meta = load_json(json_path), load_json(wd / "metadata.json")
    checks = []
    add = lambda name, problems, ok="": checks.append(
        {"check": name, "status": "FAIL" if problems else "PASS", "detail": "; ".join(problems) if problems else ok})

    bones = [b["name"] for b in skel.get("bones", [])]
    p = [f"重複的骨頭 {n}" for n in set(bones) if bones.count(n) > 1]
    if not bones or "parent" in skel["bones"][0]:
        p.append("第一根骨頭必須是沒有 parent 的 root")
    for i, b in enumerate(skel.get("bones", [])[1:], 1):
        if b.get("parent") not in bones[:i]:
            p.append(f"{b['name']} 的 parent {b.get('parent')!r} 必須排在它前面")
    add("bones", p, f"{len(bones)} 根骨頭，階層順序正確")

    skin = skel["skins"][0]["attachments"] if skel.get("skins") else {}
    slots = skel.get("slots", [])
    p = [f"重複的插槽 {s['name']}" for s in slots if [x["name"] for x in slots].count(s["name"]) > 1]
    p += [f"插槽 {s['name']} 的骨頭 {s['bone']} 不存在" for s in slots if s["bone"] not in bones]
    p += [f"插槽 {s['name']} 的附件 {s.get('attachment')} 不在 default skin" for s in slots
          if s.get("attachment") not in skin.get(s["name"], {})]
    if not slots:
        p.append("沒有任何插槽")
    add("slots", p, f"{len(slots)} 個插槽都對應到骨頭與附件")

    p = []
    for slot, atts in skin.items():
        for att_name, att in atts.items():
            img_path = wd / "spine" / "images" / f"{att.get('path', att_name)}.png"
            if not img_path.exists():
                p.append(f"缺少圖片 {img_path.name}")
                continue
            img = Image.open(img_path).convert("RGBA")
            if img.size != (att["width"], att["height"]):
                p.append(f"{img_path.name} 實際尺寸 {img.size} 與附件 {att['width']}x{att['height']} 不符")
            if cleanliness.empty(np.array(img)[..., 3]):  # 所有角色類別都查，含特效與影子
                p.append(f"{slot} 空圖層（{img_path.name} 看得見的像素不超過 {cleanliness.DUST_PX} 個）")
    add("image_references", p, "所有附件圖片存在、尺寸相符且不是空圖層")
    meshes = [n for atts in skin.values() for n, a in atts.items() if a.get("type") == "mesh"]
    if meshes and not p:
        from . import mesh
        add("mesh", mesh.check(wd, skel), f"{len(meshes)} 個 mesh 附件：拓樸、UV、權重、初始姿勢與 region 相同、動畫中不翻面")

    anims = skel.get("animations", {})
    p = [] if "idle" in anims else ["缺少動畫 idle"]
    if not str(skel.get("skeleton", {}).get("spine", "")).startswith("3.8."):
        p.append(f"skeleton.spine 應為 3.8.x，實際 {skel.get('skeleton', {}).get('spine')}")
    for name, anim in anims.items():
        if not anim.get("bones"):
            p.append(f"{name} 沒有任何骨頭關鍵影格")
        for bone, tls in anim.get("bones", {}).items():
            if bone not in bones:
                p.append(f"{name}: 骨頭 {bone} 不存在")
            for tl, keys in tls.items():
                times = [k.get("time", 0) for k in keys]
                if tl not in CHANNELS:
                    p.append(f"{name}/{bone}: 未知的 timeline {tl}")
                    continue
                if len(keys) < 2:
                    p.append(f"{name}/{bone}/{tl}: 關鍵影格少於 2 個")
                if times != sorted(times) or len(set(times)) != len(times):
                    p.append(f"{name}/{bone}/{tl}: 時間沒有遞增")
                for k in keys:
                    c = k.get("curve")
                    if "value" in k:
                        p.append(f"{name}/{bone}/{tl}: 3.8 的關鍵格不可有 value（rotate 用 angle）")
                    if c is not None and c != "stepped" and not all(
                            isinstance(k.get(f), (int, float)) and not isinstance(k.get(f), bool) for f in ("curve", "c2", "c3", "c4")):
                        p.append(f"{name}/{bone}/{tl}: 曲線應為 \"stepped\" 或 curve/c2/c3/c4 四個數字，實際 {c!r}")
    if "happy" in anims and duration(anims["happy"]) < HAPPY_MIN_SECONDS:
        p.append(f"happy 長度 {duration(anims['happy'])} 秒，不足 {HAPPY_MIN_SECONDS} 秒")
    add("animations", p, "；".join(f"{n} {duration(a)} 秒、{sum(len(k) for t in a['bones'].values() for k in t.values())} 個關鍵影格"
                                  for n, a in anims.items()))

    # 用 Spine JSON 與 spine/images 把初始姿勢重新算一次圖，和整張原圖比對（每個前景像素都屬於某個部件或 fx 圖層）。
    # 一次抓到：骨頭／附件座標換算錯誤、圖層順序錯誤、匯出的圖片內容錯誤（換錯圖、翻轉、損毀）、前景遺失。
    if not any(c["status"] == "FAIL" for c in checks):
        source = np.array(Image.open(wd / "source_rgba.png").convert("RGBA"))
        h, w = source.shape[:2]
        if meshes:  # mesh 的初始姿勢與 region 相同（mesh 檢查已驗）：以 region 算圖比對原圖
            from . import mesh
            from .preview import render
            setup = render(mesh.region_skeleton(skel, load_json(wd / "rig.json")), wd / "spine" / "images", meta["canvas"], meta["origin"])
        else:
            setup = render_setup_pose(wd)
        mae = masked_mae(setup, composite([(source, 0, 0)], (w, h)))
        add("setup_pose", [f"骨架初始姿勢與原圖差異 {mae:.4f} 超過 {SETUP_POSE_MAX_MAE}"] if mae > SETUP_POSE_MAX_MAE else [],
            f"骨架初始姿勢與原圖差異 {mae:.4f}")
    else:
        checks.append({"check": "setup_pose", "status": "NOT_TESTED", "detail": "前面的檢查失敗，未進行算圖比對"})

    manual = [e["name"] for e in meta["parts"] if e["status"] == "needs_manual"]
    checks.append({"check": "manual_repairs", "status": "BLOCKED" if manual else "PASS",
                   "detail": ("等待人工修補：" + ", ".join(manual) + "（見 repair_tasks.md）") if manual else "沒有待人工修補的圖層"})

    # 生成式補圖：數值通過不算數，每個部件都要有目視判定（c2s review）。沒看過＝NOT_TESTED，看不出來＝BLOCKED
    seen = {e["name"]: (e.get("review") or {}).get("verdict") for e in meta["parts"] if e["status"] in gen_repair.STATUS.values()}
    waiting, unsure = [n for n, v in seen.items() if v is None], [n for n, v in seen.items() if v == "unsure"]
    checks.append({"check": "visual_review",
                   "status": "BLOCKED" if unsure else "NOT_TESTED" if waiting else "PASS",
                   "detail": "沒有生成式補圖" if not seen else "；".join(filter(None, [
                       unsure and "目視不確定、待確認：" + ", ".join(unsure),
                       waiting and "尚未目視判定：" + ", ".join(waiting) + "（看 visual_review/<部件>.png 後執行 c2s review）",
                       not (unsure or waiting) and "全部目視通過：" + ", ".join(seen)]))})

    # 補圖只補了交付動畫會露出的那一圈：動畫或圖層順序和當時不同，這份補圖就沒有驗證過
    scope, changed = meta.get("exposure_scope"), []
    if scope is not None and (wd / "animations.json").exists():
        now = scope_fingerprint(wd)
        changed = sorted(n for n in set(scope) | set(now) if scope.get(n) != now.get(n))
        # 人工修補圖或只補了一圈的候選，是為當時的動畫做的：現在的動畫露出的地方沒有內容，就是破洞
        bare = [f"{e['name']}（{e['exposed']['uncovered_ratio']:.1%}）" for e in meta["parts"]
                if e.get("exposed", {}).get("uncovered_ratio", 0) > UNCOVERED_MAX]
        problems = ([f"動畫、圖層順序或骨架已變更（{'、'.join(changed)}），補圖驗收失效，需要重算露出範圍：c2s run --resume"] if changed else []) \
            + ([f"這些部件的補圖沒有涵蓋目前動畫會露出的範圍，需要再補：{'、'.join(bare)}"] if bare else [])
        add("exposure_scope", problems, "補圖適用於：" + "、".join(sorted(scope)) + "。新增動作、改幅度或單獨使用圖層前要重算露出範圍")

    # 圖層雜訊：特效與影子本來就是散的，不檢查
    noisy = [p for e in meta["parts"] if "noise" in e and (e.get("role") or default_role(e["name"])) not in ("ground", "effect")
             for p in cleanliness.problems(e["name"], e["noise"])]
    if any("noise" in e for e in meta["parts"]):
        add("layer_cleanliness", noisy, "各圖層的零碎小島、小破洞、半透明邊緣、邊緣染色都在門檻內")

    if meta.get("absent"):
        checks.append({"check": "absent_parts", "status": "BLOCKED",
                       "detail": "畫面上看不到、沒有骨頭也沒有動畫的必要部件：" + ", ".join(meta["absent"]) + "（可選擇補畫，見 repair_tasks.md）"})

    qpath = wd / "quality" / "quality_report.json"
    q = load_json(qpath) if qpath.exists() else None
    st = stress(wd) if (wd / "spine" / "character.json").exists() else None
    bad = []
    if st and st["foot_sink_pct"] > FOOT_SINK_MAX:
        bad.append(f"腳沉進地面 {st['foot_sink_pct']}% 角色高度（{st['foot_sink_at']}，門檻 {FOOT_SINK_MAX}%）")
    if st and st["loop_jump_pct"] > LOOP_JUMP_MAX:
        bad.append(f"循環接縫跳動 {st['loop_jump_pct']}% 角色高度（{st['loop_jump_at']}，門檻 {LOOP_JUMP_MAX}%）")
    if q is None:
        status, detail, tuning = "NOT_TESTED", "沒有品質報告，請執行 c2s refine", {}
    else:
        left, tuning = q["unresolved"], q.get("tuning", {})
        detail = ("自我修正後仍有異常（需人工在 Spine 調整）：" + "；".join(
            f"{a['kind']}:{a['subject']}={a['value']}（門檻 {a['threshold']}，{a['anim']} t={a['t']}s，{a['frame']}）" for a in left)
                  if left else f"{q['fps']} fps＋所有關鍵影格逐格檢查：破洞、關節縫隙、接觸分離、穿插皆在門檻內（採用第 {q['chosen_round']} 輪）")
        if q["downgraded_to_needs_manual"]:
            detail += "；補圖露出超過門檻、已改為需人工：" + "、".join(q["downgraded_to_needs_manual"])
        if q.get("unreliable_exposed_within_threshold"):
            detail += "；注意：不可靠的補圖在動畫中有少量露出（門檻內，建議目視）：" + "、".join(
                f"{n} {v:.1%}" for n, v in q["unreliable_exposed_within_threshold"].items())
        status = "BLOCKED" if left else "PASS"
    if st:
        detail += (f"；壓力量測：腳下沉 {st['foot_sink_pct']}%、循環接縫跳動 {st['loop_jump_pct']}%、"
                   f"自動縮小動作的最低係數 ×{min([1.0] + [v for a in tuning.values() for v in a.values()])}")
    checks.append({"check": "animation_quality", "status": "FAIL" if bad else status, "stress": st,
                   "detail": ("；".join(bad) + "；" if bad else "") + detail})
    # 圖層純度（refine 最後的唯讀檢查）：混入別的部件、補過頭、需要目視的範圍，有就不得發布
    from .quality import PURITY_KINDS
    if q is None or "check" not in q:
        checks.append({"check": "layer_purity", "status": "NOT_TESTED", "detail": "品質報告沒有圖層純度檢查，請執行 c2s refine"})
    else:
        purity = [d for d in q["check"].get("defects", []) if d["kind"] in PURITY_KINDS]
        add("layer_purity", [f"{d['part']}：{d['kind']} {d.get('px', '?')} 像素" + (f"（範圍 {d['bbox']}）" if d.get("bbox") else "")
                             for d in purity], "各圖層沒有混入別的部件、補過頭或待目視的範圍")

    # 部件交界的細縫：數值的破洞與關節縫隙都在門檻內、目視卻看得到的白縫（v1.4.0 半身三張）。
    # 與關節縫隙一樣判 BLOCKED：成品已產生，要擴大相鄰部件的重疊後重跑
    seam = (q or {}).get("seams")
    if seam is None:
        checks.append({"check": "seams", "status": "NOT_TESTED", "detail": "品質報告沒有細縫量測，請執行 c2s refine"})
    elif seam["found"]:
        checks.append({"check": "seams", "status": "BLOCKED", "detail": "沿部件交界出現細縫（擴大相鄰部件的重疊後重跑）：" + "；".join(
            f"{a['subject']}={a['value']}（門檻 {a['threshold']}，{a['anim']} t={a['t']}s，{a.get('frame')}）" for a in seam["found"])})
    else:
        checks.append({"check": "seams", "status": "PASS", "detail": "沿部件交界沒有新出現的細縫（最大 "
                       f"{max([w['value'] for by in seam['worst'].values() for w in by.values()] or [0])}，門檻 {seam['threshold']}）"})

    report_path = wd / "export_report.json"
    imp = load_json(report_path)["spine_import"] if report_path.exists() else {"status": "NOT_TESTED", "detail": "沒有 export_report.json"}
    checks.append({"check": "spine_import", "status": imp["status"], "detail": imp["detail"]})
    rt = imp.get("roundtrip", {"status": "NOT_TESTED", "detail": "未建立 .spine，無法往返驗證"})
    checks.append({"check": "spine_roundtrip", "status": rt["status"], "detail": rt["detail"]})
    checks.append({"check": "spine_editable", "status": "NOT_TESTED",
                   "detail": "需要在 Spine Editor 內人工開啟專案並修改關鍵影格確認，程式無法代為宣稱"})

    statuses = [c["status"] for c in checks]
    overall = next(s for s in ORDER if s in statuses)
    result = {"status": overall, "checks": checks, "animations": _per_animation(anims, q, manual, changed, st)}
    # 只提示、不影響結論：幾何上分不出鏤空與歸屬錯誤（K-78）
    warnings = [f"{w['part']} 看得見的範圍內有 {w['px']} px（{w['regions']} 塊，x={w['bbox'][0]} y={w['bbox'][1]} "
                f"寬={w['bbox'][2]} 高={w['bbox'][3]}）歸給排在後面的 {w['owner']}：請確認是鏤空還是歸屬錯誤"
                for w in meta.get("enclosed_behind", [])]
    if warnings:
        result["warnings"] = warnings
    if save:
        save_json(wd / "validation_report.json", result)
    return result


def _per_animation(anims, q, manual, changed, st):
    """逐動作的結論：只算這段動畫自己的問題（未解決的異常、露出的待人工部件、細縫、補圖後被改過、腳下沉）。
    某段沒過不影響其他段；整體狀態仍取所有檢查中最差的一項。"""
    found = {n: [] for n in anims}

    def blame(anim, status, why):
        if anim in found:
            found[anim].append((status, why))

    def each(a):  # 舊版品質報告沒有 animations：只知道最嚴重的那一段
        return (a.get("animations") or {a["anim"]: a}).items()
    q = q or {}
    for n in anims:
        if not q or "seams" not in q:
            blame(n, "NOT_TESTED", "沒有品質報告" if not q else "品質報告沒有細縫量測")
    for a in q.get("unresolved", []):
        for n, w in each(a):
            blame(n, "BLOCKED", f"{a['kind']}:{a['subject']}={w['value']}（門檻 {a['threshold']}，t={w['t']}s）")
    for a in (q.get("rounds") or [{"anomalies": []}])[0]["anomalies"]:
        if a["kind"] == "exposure" and a["subject"] in manual:
            for n, w in each(a):
                blame(n, "BLOCKED", f"待人工補畫的 {a['subject']} 露出 {w['value']:.1%}（t={w['t']}s）")
    for a in (q.get("seams") or {}).get("found", []):
        blame(a["anim"], "BLOCKED", f"{a['subject']} 之間出現細縫 {a['value']}（門檻 {a['threshold']}，t={a['t']}s）")
    for n in changed:
        blame(n, "FAIL", "補圖之後動畫或骨架改過，露出範圍要重算")
    if st and st["foot_sink_pct"] > FOOT_SINK_MAX:
        blame(st["foot_sink_at"].split()[0], "FAIL", f"腳沉進地面 {st['foot_sink_pct']}%")
    if st and st["loop_jump_pct"] > LOOP_JUMP_MAX:
        blame(st["loop_jump_at"].split()[0], "FAIL", f"循環接縫跳動 {st['loop_jump_pct']}%")
    return {n: {"status": next((s for s in ORDER if s in {x for x, _ in why}), "PASS"), "reasons": [w for _, w in why]}
            for n, why in found.items()}
