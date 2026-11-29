"""v1.3.0 批次執行：先確認試點的實際目視判定，再逐張 c2s run（一次一張，可續跑）。

python scripts/v130_batch.py --pilots <試點工作目錄>... --out output/v130/batch <圖片>...
- 試點檢查讀的是判定紀錄本身：每個試點中數值通過、被採用過的 See-through 補圖都要有目視判定（provenance.json 的 review）。
  只有報告檔、或有部件還沒看過，批次拒絕啟動（結束碼 2）。
- 每張圖 c2s run --engine auto --resume；auto 逐部件以凍結門檻決定採用哪個引擎，某一畫風的試點失敗不影響其他畫風。
- 進度存在 <out>/batch_state.json：中斷後重跑只處理還沒完成的圖。
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from character_to_spine import load_json, save_json  # noqa: E402
from character_to_spine.gen_repair import load_provenance, overrides_dir  # noqa: E402


def pilot_verdicts(wd):
    """試點的目視判定：{部件: verdict 或 None}。只看 See-through 補圖中數值通過過的嘗試。"""
    wd = Path(wd)
    if not (wd / "parts.json").exists():
        return None
    prov = load_provenance(overrides_dir(wd, load_json(wd / "parts.json")))
    out = {}
    for name, rec in prov["parts"].items():
        passed = [a for a in rec["attempts"] if a.get("source") == "seethrough" and a.get("verdict") == "pass"]
        if passed:  # 判定記在被採用的那一次；有判定過的取最嚴，全部都沒判定才是「沒看過」
            seen = [a["review"]["verdict"] for a in passed if a.get("review")]
            out[name] = max(seen, key=("pass", "unsure", "fail").index) if seen else None
    return out


def check_pilots(pilots):
    problems, summary = [], {}
    for wd in pilots:
        v = pilot_verdicts(wd)
        if v is None:
            problems.append(f"{wd}：沒有試點結果")
            continue
        summary[str(wd)] = v
        problems += [f"{wd}：{n} 數值通過但還沒有目視判定" for n, verdict in v.items() if verdict is None]
    return problems, summary


def run_one(image, wd):
    cmd = [sys.executable, "-m", "character_to_spine.cli", "run", str(image), "-w", str(wd), "--engine", "auto", "--resume"]
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return {"exit": r.returncode, "seconds": round(time.time() - t0, 1), "tail": (r.stdout + r.stderr)[-1500:]}


def main(argv=None, runner=run_one):
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="+")
    ap.add_argument("--pilots", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    problems, summary = check_pilots(a.pilots)
    if problems:
        print(json.dumps({"status": "refused", "problems": problems}, ensure_ascii=False, indent=1))
        return 2
    out = Path(a.out)
    state_path = out / "batch_state.json"
    state = load_json(state_path) if state_path.exists() else {"pilots": summary, "done": {}}
    state["pilots"] = summary
    for img in a.images:
        key = Path(img).stem
        if state["done"].get(key, {}).get("exit") in (0, 1, 3):  # 跑完了（PASS、FAIL、不支援都算完成）；需補資料或崩潰的重跑
            continue
        state["done"][key] = {"image": str(img), **runner(img, out / key)}
        save_json(state_path, state)
        print(f"{key}: exit {state['done'][key]['exit']}，{state['done'][key]['seconds']} 秒", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
