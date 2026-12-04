"""批次驗收：依各類別試點的結論決定處理方式，一次一張，記憶體不足時不啟動、稍後再試，中斷後只處理沒完成的圖。

python scripts/release/batch.py --config docs/acceptance/v1.4.0/batch.json --out output/v1.4.0/acceptance [--wait 120]

batch.json（驗收資料，由 Agent 依實際看圖填寫，不寫在程式裡）：
  {"categories": {"<類別>": {"pilot": "<試點圖>", "improved": true|false|null}},
   "images": [{"image": "<圖>", "category": "<類別>", "motion": "happy,walk", "references": ["<同角色圖>", ...]}]}

- motion：這張圖要做的動作（預設 happy；idle 一律包含）。
- improved 為 null（試點還沒有目視結論）：該類別不啟動（試點先行），記 NOT_STARTED。
- improved 為 false：該類別不跑 See-through（高成本分解），以 --engine legacy 處理並註明「該類無提升」。
- improved 為 true：--engine auto。
兩個階段：(1) 每張圖跑到完成或 BLOCKED；(2) 有 references 的圖，等參考圖完成後帶 --reference 再跑一次。
c2s run 因可用記憶體不足拒絕分解（seethrough.ResourceShort）：記一次、先做別張，一輪結束後等待再試；同一張連續三次記 BLOCKED。
進度存在 <out>/batch_state.json，中斷後重跑只處理沒完成的部分。
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from character_to_spine import load_json, save_json  # noqa: E402
from character_to_spine.gen_repair import MAX_ATTEMPTS  # noqa: E402

RESOURCE_MARK = "可用記憶體不足"  # seethrough.ResourceShort 的訊息開頭


def run_one(image, wd, engine, references=(), motion="happy"):
    cmd = [sys.executable, "-m", "character_to_spine.cli", "run", str(image), "-w", str(wd), "--engine", engine, "--resume", "--regenerate",
           "--motion", motion]
    for r in references:
        cmd += ["--reference", str(r)]
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = r.stdout + r.stderr
    return {"exit": r.returncode, "seconds": round(time.time() - t0, 1), "resource_short": RESOURCE_MARK in out, "tail": out[-1200:]}


def engine_for(cfg, item):
    """(引擎或 None, 說明)。None：這一類還不能啟動。"""
    cat = cfg["categories"][item["category"]]
    if cat.get("improved") is None:
        return None, f"類別 {item['category']} 的試點還沒有目視結論，不啟動"
    if not cat["improved"]:
        return "legacy", f"類別 {item['category']} 的試點沒有品質提升：不跑 See-through 分解"
    return "auto", ""


def _stage(jobs, key_of, field, call, state, save, sleep, wait):
    """反覆執行 jobs 中 state[field] 還沒完成的項目，直到全部完成或 BLOCKED。"""
    while True:
        deferred = False
        for item in jobs:
            st = state["images"][key_of(item)]
            if st.get(field) in ("done", "BLOCKED"):
                continue
            res = call(item)
            if res is None:  # 這一項不需要做
                st[field] = "done"
                save()
                continue
            fails = f"{field}_resource_failures"
            if res["resource_short"]:
                st[fails] = st.get(fails, 0) + 1
                if st[fails] >= MAX_ATTEMPTS:
                    st.update({field: "BLOCKED", f"{field}_reason": f"連續 {MAX_ATTEMPTS} 次因可用記憶體不足無法分解",
                               f"{field}_last": res["tail"][-400:]})
                else:
                    deferred = True
                save()
                print(f"{key_of(item)}：記憶體不足，延後（第 {st[fails]} 次）", flush=True)
                continue
            st.update({field: "done", fails: 0, f"{field}_exit": res["exit"], f"{field}_seconds": res["seconds"]})
            save()
            print(f"{key_of(item)}（{field}）：exit {res['exit']}，{res['seconds']} 秒", flush=True)
        if not deferred:
            return
        sleep(wait)


def main(argv=None, runner=run_one, sleep=time.sleep):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--wait", type=float, default=120, help="一輪中有圖因記憶體不足被延後時，下一輪前等待的秒數")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    cfg = load_json(a.config)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    state_path = out / "batch_state.json"
    state = load_json(state_path) if state_path.exists() else {"images": {}}

    def key_of(item):
        return Path(item["image"]).stem

    def save():
        save_json(state_path, state)

    jobs = []
    for item in cfg["images"]:
        st = state["images"].setdefault(key_of(item), {"image": item["image"]})
        engine, why = engine_for(cfg, item)
        st.update(engine=engine, note=why)
        if engine is None:
            st["base"] = st["with_reference"] = "NOT_STARTED"
        else:
            jobs.append(item)
    save()
    wd = {key_of(i): out / key_of(i) for i in jobs}
    motion = lambda i: {"motion": i["motion"]} if "motion" in i else {}  # 沒指定就用 run_one 的預設
    _stage(jobs, key_of, "base", lambda i: runner(i["image"], wd[key_of(i)], engine_for(cfg, i)[0], **motion(i)), state, save, sleep, a.wait)

    def with_reference(item):
        refs = [wd[Path(r).stem] for r in item.get("references", [])
                if Path(r).stem in wd and state["images"][Path(r).stem].get("base") == "done"]
        st = state["images"][key_of(item)]
        if engine_for(cfg, item)[0] != "auto" or not refs:
            st["references_used"] = []
            return None
        st["references_used"] = [str(r) for r in refs]
        return runner(item["image"], wd[key_of(item)], "auto", refs, **motion(item))

    _stage([i for i in jobs if state["images"][key_of(i)].get("base") == "done"], key_of, "with_reference", with_reference,
           state, save, sleep, a.wait)
    return 0


if __name__ == "__main__":
    sys.exit(main())
