"""快取診斷（scripts/dev/diagnose_candidates.py）：不只看顏色；顏色相近但畫了遮擋物的輪廓、碎片、或抄了遮擋物都判為模型問題。"""
import importlib.util
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("diagnose", ROOT / "scripts" / "dev" / "diagnose_candidates.py")
diag = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diag)

H = W = 80
RED, BLUE = (200, 40, 40), (40, 60, 200)


def scene():
    """紅色身體（部件 0），被藍色手臂（部件 1，中間一條）擋住。"""
    rng = np.random.default_rng(1)
    src = np.zeros((H, W, 4), np.uint8)
    src[10:70, 10:70, :3] = np.clip(np.array(RED) + rng.integers(-10, 10, (60, 60, 3)), 0, 255)
    src[10:70, 10:70, 3] = 255
    src[30:50, 5:75] = (*BLUE, 255)
    src[38:42, 5:75] = (240, 240, 240, 255)  # 手臂中間一條白色條紋：遮擋物自己的輪廓
    owner = np.full((H, W), -1, np.int32)
    owner[10:70, 10:70] = 0
    owner[30:50, 5:75] = 1
    vis = owner == 0
    hidden = np.zeros((H, W), bool)
    hidden[30:50, 10:70] = True
    good = src.copy()
    good[30:50, 10:70, :3] = src[10:30, 10:70, :3]  # 被遮區補上身體自己的紋理
    return src, owner, vis, hidden, good


def test_a_clean_candidate_is_not_blamed_on_the_model():
    src, owner, vis, hidden, good = scene()
    m = diag.measure(src, good, vis, hidden, owner, 0)
    assert diag.classify(m)[0] != "模型", m


def test_copying_the_occluder_is_a_model_problem():
    src, owner, vis, hidden, _ = scene()
    m = diag.measure(src, src.copy(), vis, hidden, owner, 0)  # 候選在被遮區就是手臂
    kind, why = diag.classify(m)
    assert kind == "模型" and any("材質" in w for w in why)


def test_right_colour_but_occluder_outline_is_still_a_model_problem():
    """顏色相近但結構錯誤：被遮區是身體的紅色，卻畫出了手臂的條紋輪廓。只看顏色會判為正確。"""
    src, owner, vis, hidden, good = scene()
    bad = good.copy()
    bad[37:43, 10:70, :3] = (90, 10, 10)  # 用身體的暗紅描出遮擋物的條紋位置
    m = diag.measure(src, bad, vis, hidden, owner, 0)
    assert m["color"] < diag.VISIBLE_MAE_MAX and m["copied"] < diag.COPIED_MAX
    kind, why = diag.classify(m)
    assert kind == "模型" and any("輪廓" in w for w in why), m


def test_no_cache_is_reported_without_running_anything(tmp_path):
    rows, problem = diag.diagnose(tmp_path)
    assert rows is None and "不自行執行分解" in problem
