"""回修紀錄（設計 D10，incremental-repair）：缺陷清單 defects.json、每次嘗試 repair_history.json，以及
「同部件同根因合併成一次修復」「同策略同輸入失敗過就不再試」「預算用完保留最好的一版」幾個小函式。流程本身由腳本決定。"""
import time
from pathlib import Path

from . import C2SError, load_json, save_json
from .incremental import ROOT_CAUSES

DEFECTS, HISTORY = "defects.json", "repair_history.json"
TYPES = ("seam", "hole", "separation", "hair_fragment", "inpaint_noise", "occlusion", "alpha_edge", "jitter", "unnatural_motion",
         "loop_seam")  # 白縫、破洞、部件分離、髮絲碎片、補圖雜色、遮擋錯誤、透明邊緣異常、動畫跳動、動作不自然、循環接縫
SEVERITIES = ("low", "medium", "high")
REQUIRED = ("id", "character", "animation", "part", "t", "bbox", "type", "severity", "root_cause", "evidence")


def defect(**d):
    """驗證一筆缺陷並補上 stages（依根因）、attempts、status。缺欄位或值不在清單內時丟出 C2SError。"""
    missing = [k for k in REQUIRED if k not in d]
    if missing:
        raise C2SError(f"缺陷 {d.get('id', '?')} 缺少欄位：{', '.join(missing)}（沒有定位的缺陷不能進清單）")
    if d["type"] not in TYPES or d["severity"] not in SEVERITIES or d["root_cause"] not in ROOT_CAUSES:
        raise C2SError(f"缺陷 {d['id']}：type／severity／root_cause 不在清單內（{d['type']}／{d['severity']}／{d['root_cause']}）")
    return {**d, "stages": list(ROOT_CAUSES[d["root_cause"]]), "attempts": d.get("attempts", []), "status": d.get("status", "open")}


def load_defects(wd):
    p = Path(wd) / DEFECTS
    return [defect(**d) for d in load_json(p)["defects"]] if p.exists() else []


def save_defects(wd, defects):
    save_json(Path(wd) / DEFECTS, {"defects": [defect(**d) for d in defects]})


def jobs(defects):
    """同部件、同根因的未結缺陷合併成一次修復：{"key", "part", "root_cause", "stages", "defects", "frames"}。
    frames 是所有問題影格（動畫, 時間）的聯集，修復區域由它們一起決定。"""
    out = {}
    for d in defects:
        if d["status"] != "open":
            continue
        key = f"{d['part']}:{d['root_cause']}"
        j = out.setdefault(key, {"key": key, "part": d["part"], "root_cause": d["root_cause"], "stages": d["stages"],
                                 "defects": [], "frames": set()})
        j["defects"].append(d["id"])
        j["frames"].add((d["animation"], d["t"]))
    return [{**j, "frames": sorted(j["frames"], key=lambda f: (str(f[0]), -1 if f[1] is None else f[1]))} for j in out.values()]


def load_history(wd):
    p = Path(wd) / HISTORY
    return load_json(p)["attempts"] if p.exists() else []


def record(wd, key, strategy, input_hash, before, after, seconds, adopted, changes="", new_issues=()):
    """記下一次嘗試：改了什麼、前後分數（越低越好）、新增的問題、耗時、是否採用。"""
    attempts = load_history(wd)
    attempts.append({"key": key, "strategy": strategy, "input": input_hash, "before": before, "after": after,
                     "seconds": round(seconds, 2), "adopted": adopted, "changes": changes, "new_issues": list(new_issues),
                     "time": time.strftime("%Y-%m-%dT%H:%M:%S")})
    save_json(Path(wd) / HISTORY, {"attempts": attempts})
    return attempts


def failed_before(history, key, strategy, input_hash):
    """同一個修復、同一策略、同一份輸入已經試過且沒採用：不再試。"""
    return any(a["key"] == key and a["strategy"] == strategy and a["input"] == input_hash and not a["adopted"] for a in history)


def budget_left(history, key, max_attempts, max_seconds):
    mine = [a for a in history if a["key"] == key]
    return max_attempts - len(mine), max_seconds - sum(a["seconds"] for a in mine)


def best(history, key):
    """分數最好（after 最低）的一次嘗試；沒有嘗試時 None。預算用完時保留這一版。"""
    mine = [a for a in history if a["key"] == key]
    return min(mine, key=lambda a: a["after"]) if mine else None


def command(wd, action, key=None, strategy=None, input_hash=None, before=None, after=None, seconds=None, adopted=False,
            changes="", new_issues=(), max_attempts=3, max_seconds=600):
    """c2s repair-log：add 記一次嘗試；allowed 問這個方法用這份輸入還能不能試（失敗紀錄與預算）；list 列出紀錄（中斷後接續用）。"""
    history = load_history(wd)
    if action == "list":
        return {"status": "ok", "attempts": [h for h in history if key in (None, h["key"])], "best": best(history, key) if key else None}
    need = {"--key": key, "--strategy": strategy, "--input": input_hash,
            **({"--before": before, "--after": after, "--seconds": seconds} if action == "add" else {})}
    missing = [k for k, v in need.items() if v is None]
    if missing:
        raise C2SError(f"c2s repair-log {action} 需要 {'、'.join(missing)}")
    if action == "add":
        history = record(wd, key, strategy, input_hash, before, after, seconds, adopted, changes, new_issues)
        return {"status": "ok", "recorded": history[-1], "attempts": sum(h["key"] == key for h in history)}
    left, secs = budget_left(history, key, max_attempts, max_seconds)
    reason = ("這個方法用同一份輸入試過、沒有採用，換方法或換輸入" if failed_before(history, key, strategy, input_hash)
              else f"這個問題已經試了 {max_attempts} 次，次數用完" if left <= 0
              else f"這個問題已經用掉 {max_seconds} 秒，時間用完" if secs <= 0 else None)
    return {"status": "ok", "allowed": reason is None, "reason": reason, "attempts_left": max(0, left),
            "seconds_left": max(0, round(secs, 2)), "best": best(history, key)}


def close(defects, job, status, evidence=None):
    """把一次修復涵蓋的缺陷標成 fixed 或 unresolved（預算用完仍在：保留證據，不算修好）。"""
    for d in defects:
        if d["id"] in job["defects"]:
            d["status"] = status
            if evidence:
                d["evidence"] = [*d["evidence"], *evidence] if isinstance(d["evidence"], list) else [d["evidence"], *evidence]
    return defects
