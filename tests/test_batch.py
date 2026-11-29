"""v1.3.1 批次：試點先行、類別無提升不跑高成本分解、記憶體不足延後與 BLOCKED、續跑只做沒完成的、參考圖在第二階段。"""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("batch", ROOT / "scripts" / "release" / "batch.py")
batch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(batch)


def config(tmp_path, cats, images):
    p = tmp_path / "batch.json"
    p.write_text(json.dumps({"categories": cats, "images": images}, ensure_ascii=False), encoding="utf-8")
    return p


class Runner:
    def __init__(self, short=()):
        self.calls, self.short = [], dict(short)  # {圖: 前幾次回報記憶體不足}

    def __call__(self, image, wd, engine, references=()):
        self.calls.append((Path(image).stem, engine, tuple(Path(r).name for r in references)))
        left = self.short.get(image, 0)
        if left:
            self.short[image] = left - 1
        return {"exit": 0, "seconds": 1, "resource_short": bool(left), "tail": "可用記憶體不足" if left else "ok"}


def state(out):
    return json.loads((out / "batch_state.json").read_text(encoding="utf-8"))["images"]


def test_pilot_first_and_no_gpu_batch_for_a_category_without_improvement(tmp_path):
    cfg = config(tmp_path, {"3d": {"improved": True}, "2d": {"improved": False}, "bust": {"improved": None}},
                 [{"image": "a.png", "category": "3d"}, {"image": "b.png", "category": "2d"}, {"image": "c.png", "category": "bust"}])
    r = Runner()
    batch.main(["--config", str(cfg), "--out", str(tmp_path / "o")], runner=r, sleep=lambda s: None)
    assert ("a", "auto", ()) in r.calls and ("b", "legacy", ()) in r.calls
    assert not any(c[0] == "c" for c in r.calls)
    s = state(tmp_path / "o")
    assert s["c"]["base"] == "NOT_STARTED" and "沒有品質提升" in s["b"]["note"]


def test_memory_shortage_defers_then_blocks_after_three_and_others_continue(tmp_path):
    cfg = config(tmp_path, {"x": {"improved": True}}, [{"image": "a.png", "category": "x"}, {"image": "b.png", "category": "x"},
                                                        {"image": "c.png", "category": "x"}])
    waits = []
    r = Runner(short={"a.png": 1, "b.png": 5})
    batch.main(["--config", str(cfg), "--out", str(tmp_path / "o"), "--wait", "7"], runner=r, sleep=waits.append)
    s = state(tmp_path / "o")
    assert s["a"]["base"] == "done" and s["c"]["base"] == "done"
    assert s["b"]["base"] == "BLOCKED" and "記憶體" in s["b"]["base_reason"]
    assert [c[0] for c in r.calls].count("b") == 3 and waits == [7, 7]


def test_resume_skips_finished_images(tmp_path):
    cfg = config(tmp_path, {"x": {"improved": True}}, [{"image": "a.png", "category": "x"}, {"image": "b.png", "category": "x"}])
    batch.main(["--config", str(cfg), "--out", str(tmp_path / "o")], runner=Runner(), sleep=lambda s: None)
    r = Runner()
    batch.main(["--config", str(cfg), "--out", str(tmp_path / "o")], runner=r, sleep=lambda s: None)
    assert r.calls == []


def test_references_run_in_a_second_stage_with_finished_references_only(tmp_path):
    cfg = config(tmp_path, {"x": {"improved": True}},
                 [{"image": "a.png", "category": "x", "references": ["b.png", "c.png"]},
                  {"image": "b.png", "category": "x"}, {"image": "c.png", "category": "x"}])
    r = Runner(short={"c.png": 9})  # c 一直記憶體不足：BLOCKED，不能當參考圖
    batch.main(["--config", str(cfg), "--out", str(tmp_path / "o")], runner=r, sleep=lambda s: None)
    assert r.calls[-1] == ("a", "auto", ("b",))
    assert state(tmp_path / "o")["a"]["with_reference"] == "done"
