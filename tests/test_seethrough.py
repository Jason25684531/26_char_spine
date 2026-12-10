"""spec: seethrough-decomposition（以假的 See-through 腳本測試執行器；不是真實模型推論）"""
import json
import sys

import numpy as np
import pytest
from PIL import Image

from character_to_spine import C2SError, seethrough

FAKE = r'''import argparse, json, os, sys
from pathlib import Path
import numpy as np
from PIL import Image
p = argparse.ArgumentParser()
p.add_argument("--srcp"); p.add_argument("--save_dir"); p.add_argument("--resolution", type=int, default=1280)
p.add_argument("--quant_mode", default="nf4"); p.add_argument("--no_group_offload", action="store_true")
p.add_argument("--group_offload", action="store_true")
p.add_argument("--resolution_depth", type=int, default=768); p.add_argument("--seed", type=int, default=42)
a = p.parse_args()
log = Path(__file__).with_name("calls.jsonl")
log.open("a", encoding="utf-8").write(json.dumps({"script": Path(__file__).name, "argv": sys.argv[1:]}) + "\n")
if str(a.resolution) == os.environ.get("FAKE_OOM_AT"):
    print(os.environ.get("FAKE_OOM_MSG", "torch.OutOfMemoryError: CUDA out of memory. Tried to allocate 2.00 GiB")); sys.exit(1)
src = np.array(Image.open(a.srcp))
Path(__file__).with_name("last_input.npy").write_bytes(src.tobytes())
out = Path(a.save_dir) / Path(a.srcp).stem
out.mkdir(parents=True, exist_ok=True)
# 和官方一樣先補成正方形再縮放；圖層＝輸入本身（每個部件都認得）。FAKE_BLANK_SEED 指定的 seed 只輸出一小塊白色（誰都不認得）
im = Image.open(a.srcp).convert("RGBA")
sz = max(im.size)
sq = Image.new("RGBA", (sz, sz))
sq.paste(im, ((sz - im.width) // 2, (sz - im.height) // 2))
layer = np.array(sq.resize((a.resolution, a.resolution)))
if os.environ.get("FAKE_BLANK_SEED") == str(a.seed):
    layer = np.zeros((a.resolution, a.resolution, 4), np.uint8); layer[10:20, 10:20] = 255
for tag in ("front hair", "topwear"):
    Image.fromarray(layer).save(out / f"{tag}.png")
    Image.fromarray(np.full((a.resolution, a.resolution), 128, np.uint8)).save(out / f"{tag}_depth.png")
Image.fromarray(layer).save(out / "src_img.png")
(out / "stats.json").write_text(json.dumps({"peak_vram_gb": 6.5, "total_time_s": 12.0}), encoding="utf-8")
'''

GPU8 = {"gpu": "Fake 8GB", "cuda": True, "vram_mb": 8188, "vram_free_mb": 7900, "ram_mb": 16000, "ram_free_mb": 6000,
        "disk_free_mb": 50000}


@pytest.fixture
def fake_repo(tmp_path, monkeypatch):
    repo = tmp_path / "st" / "repo"
    scripts = repo / "inference" / "scripts"
    scripts.mkdir(parents=True)
    for name in ("inference_psd_quantized.py", "inference_psd_blockswap.py", "inference_psd.py"):
        (scripts / name).write_text(FAKE, encoding="utf-8")
    monkeypatch.setenv("C2S_SEETHROUGH", str(tmp_path / "st"))
    monkeypatch.setattr(seethrough, "python_exe", lambda home: sys.executable)
    monkeypatch.setattr(seethrough, "repo_commit", lambda home: "fakecommit")
    monkeypatch.setattr(seethrough, "free_memory_mb", lambda: (16000, 32000))
    return scripts


def calls(scripts):
    log = scripts / "calls.jsonl"
    return [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def src_png(path, rgb=(200, 100, 50)):
    a = np.zeros((60, 40, 4), np.uint8)
    a[10:50, 10:30] = (*rgb, 255)
    a[0:5, 0:5] = (9, 9, 9, 0)  # 透明區帶著顏色
    Image.fromarray(a).save(path)
    return path


@pytest.mark.parametrize("hw, first, count", [
    ({**GPU8, "vram_mb": 24000}, ("bf16", 1280), 3),
    ({**GPU8, "vram_mb": 12288}, ("bf16-offload", 1280), 3),
    (GPU8, ("nf4", 1024), 3),
])
def test_config_ladder_follows_vram(hw, first, count):
    ladder = seethrough.pick_configs(hw)
    assert (ladder[0]["name"], ladder[0]["resolution"]) == first
    assert len(ladder) == count


def test_no_cuda_is_blocked_without_launching(fake_repo, tmp_path):
    with pytest.raises(seethrough.Blocked, match="GPU"):
        seethrough.decompose(src_png(tmp_path / "a.png"), tmp_path / "cache", hw={**GPU8, "cuda": False})
    assert calls(fake_repo) == []


def test_low_disk_is_blocked_before_download(fake_repo, tmp_path):
    with pytest.raises(seethrough.Blocked, match="磁碟"):
        seethrough.decompose(src_png(tmp_path / "a.png"), tmp_path / "cache", hw={**GPU8, "disk_free_mb": 1000})
    assert calls(fake_repo) == []


def test_runs_nf4_1024_first_and_records_resources(fake_repo, tmp_path):
    r = seethrough.decompose(src_png(tmp_path / "a.png"), tmp_path / "cache", hw=GPU8)
    (c,) = calls(fake_repo)
    assert c["script"] == "inference_psd_quantized.py" and "--resolution" in c["argv"] and "1024" in c["argv"]
    assert sorted(p.name for p in r["dir"].glob("*.png") if "_depth" not in p.name) == ["front hair.png", "src_img.png", "topwear.png"]
    run = json.loads((r["dir"].parent / "run.json").read_text(encoding="utf-8"))
    assert run["config"]["name"] == "nf4" and run["stats"]["peak_vram_gb"] == 6.5
    assert run["hardware"]["gpu"] == "Fake 8GB" and run["attempts"][0]["result"] == "ok"


def test_out_of_memory_steps_down_once_per_config(fake_repo, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_OOM_AT", "1024")
    r = seethrough.decompose(src_png(tmp_path / "a.png"), tmp_path / "cache", hw=GPU8)
    res = [c["argv"][c["argv"].index("--resolution") + 1] for c in calls(fake_repo)]
    offload = ["--no_group_offload" not in c["argv"] for c in calls(fake_repo)]
    assert res == ["1024", "1024", "896"] and offload == [False, True, False]
    run = json.loads((r["dir"].parent / "run.json").read_text(encoding="utf-8"))
    assert [a["result"] for a in run["attempts"]] == ["out_of_memory", "out_of_memory", "ok"]


def test_cache_hit_does_not_launch_and_new_content_reruns(fake_repo, tmp_path):
    img = src_png(tmp_path / "a.png")
    first = seethrough.decompose(img, tmp_path / "cache", hw=GPU8)
    again = seethrough.decompose(img, tmp_path / "cache", hw=GPU8)
    assert again["cached"] and again["dir"] == first["dir"] and len(calls(fake_repo)) == 1
    src_png(img, rgb=(10, 200, 10))
    changed = seethrough.decompose(img, tmp_path / "cache", hw=GPU8)
    assert not changed["cached"] and changed["dir"] != first["dir"] and len(calls(fake_repo)) == 2


def test_incomplete_cache_is_redone(fake_repo, tmp_path):
    img = src_png(tmp_path / "a.png")
    first = seethrough.decompose(img, tmp_path / "cache", hw=GPU8)
    (first["dir"] / "topwear.png").unlink()  # 中斷時只寫了一半
    again = seethrough.decompose(img, tmp_path / "cache", hw=GPU8)
    assert not again["cached"] and (again["dir"] / "topwear.png").exists() and len(calls(fake_repo)) == 2


def test_transparent_rgb_is_cleared_before_the_model_sees_it(fake_repo, tmp_path):
    seethrough.decompose(src_png(tmp_path / "a.png"), tmp_path / "cache", hw=GPU8)
    sent = np.frombuffer((fake_repo / "last_input.npy").read_bytes(), np.uint8).reshape(60, 40, 4)
    assert (sent[sent[..., 3] == 0][:, :3] == 0).all()
    assert (sent[20, 20] == (200, 100, 50, 255)).all()


def _official_pad(img, res):
    """官方 center_square_pad_resize 的行為（置中補方再縮放），用來產生測試資料。"""
    h, w = img.shape[:2]
    sz = max(h, w)
    out = np.zeros((sz, sz) + img.shape[2:], img.dtype)
    out[(sz - h) // 2:(sz - h) // 2 + h, (sz - w) // 2:(sz - w) // 2 + w] = img
    import cv2
    return cv2.resize(out, (res, res), interpolation=cv2.INTER_AREA if res < sz else cv2.INTER_LINEAR)


@pytest.mark.parametrize("w, h", [(300, 420), (420, 300), (360, 360)])
def test_unpad_returns_original_coordinates(w, h):
    img = np.zeros((h, w, 4), np.uint8)
    img[h // 4:h // 2, w // 3:w // 2] = (220, 40, 40, 255)  # 一塊實心色塊，位置要對得回來
    back = seethrough.unpad(_official_pad(img, 512), (w, h))
    assert back.shape == (h, w, 4)
    solid = back[..., 3] > 128
    assert abs(int(solid.sum()) - (h // 4) * (w // 2 - w // 3)) < 0.08 * (h // 4) * (w // 2 - w // 3)
    ys, xs = np.nonzero(solid)
    assert abs(ys.min() - h // 4) <= 1 and abs(xs.min() - w // 3) <= 1
    import cv2
    inner = cv2.erode(solid.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    assert np.abs(back[inner][:, :3].astype(int) - (220, 40, 40)).max() <= 2


def test_load_layers_clears_transparent_rgb_and_skips_helpers(tmp_path):
    lay = np.zeros((64, 64, 4), np.uint8)
    lay[..., :3] = 77  # 透明區帶色
    lay[20:40, 20:40] = (10, 200, 10, 255)
    for tag in ("topwear", "src_img", "head"):
        Image.fromarray(lay).save(tmp_path / f"{tag}.png")
    Image.fromarray(np.full((64, 64), 51, np.uint8)).save(tmp_path / "topwear_depth.png")
    layers = seethrough.load_layers(tmp_path, (64, 64))
    assert list(layers) == ["topwear"]
    rgba, depth = layers["topwear"]
    assert (rgba[rgba[..., 3] == 0][:, :3] == 0).all()
    assert abs(float(depth[30, 30]) - 0.2) < 0.01


def _scene():
    """原圖：藍色身體（20..80）被紅色手臂（40..60 欄）蓋住。See-through：topwear 是完整的身體，handwear 是手臂，
    另有一個與身體無關的 objects 圖層。"""
    h, w = 100, 100
    src = np.zeros((h, w, 4), np.uint8)
    src[20:80, 20:80] = (40, 60, 200, 255)
    src[10:90, 40:60] = (220, 30, 30, 255)
    body = np.zeros_like(src)
    body[20:80, 20:80] = (42, 62, 198, 255)
    arm = np.zeros_like(src)
    arm[10:90, 40:60] = (218, 32, 30, 255)
    obj = np.zeros_like(src)
    obj[0:5, 0:5] = (0, 255, 0, 255)
    near, far = np.full((h, w), 0.2, np.float32), np.full((h, w), 0.6, np.float32)
    layers = {"topwear": (body, far), "handwear": (arm, near), "objects": (obj, near)}
    return src, layers


@pytest.mark.parametrize("areas, kind", [({"footwear": 0.02, "legwear": 0.05}, "full"),
                                         ({"legwear": 0.05}, "cropped"), ({}, "bust")])
def test_composition_from_layer_content(areas, kind):
    fg = np.ones((100, 100), bool)
    layers = {}
    for tag, frac in areas.items():
        lay = np.zeros((100, 100, 4), np.uint8)
        lay.reshape(-1, 4)[:int(frac * 10000), 3] = 255
        layers[tag] = (lay, np.zeros((100, 100), np.float32))
    assert seethrough.composition(layers, fg)[0] == kind


def test_missing_install_says_how_to_install(tmp_path, monkeypatch):
    monkeypatch.setenv("C2S_SEETHROUGH", str(tmp_path / "nothing"))
    with pytest.raises(C2SError, match="install.ps1"):
        seethrough.decompose(src_png(tmp_path / "a.png"), tmp_path / "cache", hw=GPU8)


def _with_parts(img):
    parts = {"parts": [{"name": "body", "z": 1, "polygon": [[10, 10], [30, 10], [30, 30], [10, 30]]},
                       {"name": "leg_l", "z": 2, "polygon": [[10, 30], [30, 30], [30, 50], [10, 50]]}]}
    img.with_suffix(".parts.json").write_text(json.dumps(parts), encoding="utf-8")
    return img


def seeds_run(fake_repo):
    return [c["argv"][c["argv"].index("--seed") + 1] for c in calls(fake_repo)]


def test_one_seed_is_enough_when_it_covers_every_part(fake_repo, tmp_path, monkeypatch):
    from character_to_spine.analyzer import analyze
    monkeypatch.setattr(seethrough, "hardware", lambda: GPU8)
    img = _with_parts(src_png(tmp_path / "a.png"))
    analyze(img, tmp_path / "w", engine="auto")
    st = json.loads((tmp_path / "w" / "analysis.json").read_text(encoding="utf-8"))["seethrough"]
    assert seeds_run(fake_repo) == [str(seethrough.SEEDS[0])]
    assert st["status"] == "ok" and [r["seed"] for r in st["runs"]] == [seethrough.SEEDS[0]] and st["next_seed_reason"] is None
    analyze(img, tmp_path / "w", engine="auto")  # 第二次走快取
    assert len(calls(fake_repo)) == 1


def test_second_seed_runs_only_when_the_first_misses_a_part(fake_repo, tmp_path, monkeypatch):
    from character_to_spine.analyzer import analyze
    monkeypatch.setattr(seethrough, "hardware", lambda: GPU8)
    monkeypatch.setenv("FAKE_BLANK_SEED", str(seethrough.SEEDS[0]))  # 第一個 seed 的圖層誰都不認得
    img = _with_parts(src_png(tmp_path / "a.png"))
    analyze(img, tmp_path / "w", engine="auto")
    st = json.loads((tmp_path / "w" / "analysis.json").read_text(encoding="utf-8"))["seethrough"]
    assert seeds_run(fake_repo) == [str(s) for s in seethrough.SEEDS]
    assert sorted(st["next_seed_reason"]["parts_without_layers"]) == ["body", "leg_l"]
    assert st["runs"][0]["recompose_mae"] <= st["runs"][1]["recompose_mae"]


def test_decomposition_is_not_started_when_memory_is_short(fake_repo, tmp_path, monkeypatch):
    """可用記憶體不足：不啟動（不會被系統記憶體保護終止在半途），而且 analyze 不能把它當成「沒有 See-through」繼續。"""
    from character_to_spine.analyzer import analyze
    monkeypatch.setattr(seethrough, "hardware", lambda: GPU8)
    monkeypatch.setattr(seethrough, "free_memory_mb", lambda: (1500, 9000))
    with pytest.raises(seethrough.ResourceShort, match="可用記憶體不足"):
        analyze(_with_parts(src_png(tmp_path / "a.png")), tmp_path / "w", engine="auto")
    assert calls(fake_repo) == []


def test_host_memory_error_also_steps_down(fake_repo, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_OOM_AT", "1024")
    monkeypatch.setenv("FAKE_OOM_MSG", "MemoryError")
    r = seethrough.decompose(src_png(tmp_path / "a.png"), tmp_path / "cache", hw=GPU8)
    assert [a["result"] for a in r["run"]["attempts"]][-1] == "ok" and len(calls(fake_repo)) == 3


def test_second_process_cannot_decompose_the_same_image_at_the_same_time(fake_repo, tmp_path):
    import os
    from character_to_spine import C2SError, exclusive
    img = src_png(tmp_path / "a.png")
    import threading
    lock = tmp_path / "x.lock"
    got = []

    def second():
        try:
            with exclusive(lock, "測試"):
                got.append("拿到了")
        except C2SError as e:
            got.append(str(e))
    with exclusive(lock, "測試"):
        assert lock.read_text(encoding="utf-8") == f"PID {os.getpid()}"
        t = threading.Thread(target=second)
        t.start()
        t.join()
    assert "另一個程序" in got[0], got
    lock.write_text("", encoding="utf-8")  # 剛建立、還沒寫入 PID 的鎖檔不是廢棄鎖的證據；沒有持有者時照常取得
    with exclusive(lock, "測試"):
        pass


def test_cached_decomposition_does_not_query_the_gpu(fake_repo, tmp_path, monkeypatch):
    """spec cache-reuse：命中快取的解析不重新推論；GPU 查詢（nvidia-smi 子程序，實測約 4 秒）只在要推論時做。"""
    img = src_png(tmp_path / "a.png")
    monkeypatch.setattr(seethrough, "hardware", lambda: GPU8)
    first = seethrough.decompose(img, tmp_path / "cache")

    def no_gpu_query():
        raise AssertionError("命中快取時不該查 GPU")
    monkeypatch.setattr(seethrough, "hardware", no_gpu_query)
    again = seethrough.decompose(img, tmp_path / "cache")
    assert again["cached"] and again["dir"] == first["dir"] and len(calls(fake_repo)) == 1


def test_decomposition_cache_keys_are_unchanged(fake_repo, tmp_path):
    """分解快取的鍵一改，每張圖每個 seed 都要重跑約十分鐘：鎖住既有的鍵（含清掉背景的 PNG 編碼）。"""
    r = seethrough.decompose(src_png(tmp_path / "a.png"), tmp_path / "cache", hw=GPU8)
    assert r["dir"].parent.name == "2311cc14343b26b6411e"
    assert (tmp_path / "cache" / "5f9e3084712ead751d27.last.json").is_file()


def test_cached_analysis_does_not_redo_derived_checks(fake_repo, tmp_path, monkeypatch):
    """spec analysis-cache：同一張圖再分析一次不重算重組誤差與部件涵蓋，原圖只編碼一次、See-through 的 commit 只查一次；
    部件清單改了要重算涵蓋。"""
    from character_to_spine import analyzer
    monkeypatch.setattr(seethrough, "hardware", lambda: GPU8)
    monkeypatch.setenv("FAKE_BLANK_SEED", str(seethrough.SEEDS[0]))  # 第一個 seed 誰都不認得：兩個 seed 都跑
    img = _with_parts(src_png(tmp_path / "a.png"))
    runs = lambda: [{k: v for k, v in r.items() if k != "cached"}
                    for r in json.loads((tmp_path / "w" / "analysis.json").read_text(encoding="utf-8"))["seethrough"]["runs"]]
    analyzer.analyze(img, tmp_path / "w", engine="auto")
    first = runs()
    n = dict.fromkeys(("mae", "cover", "png", "git"), 0)

    def count(key, f):
        return lambda *a, **k: n.__setitem__(key, n[key] + 1) or f(*a, **k)
    monkeypatch.setattr(seethrough, "recompose_mae", count("mae", seethrough.recompose_mae))
    monkeypatch.setattr(analyzer, "_parts_without_layers", count("cover", analyzer._parts_without_layers))
    monkeypatch.setattr(seethrough, "_cleared_png", count("png", seethrough._cleared_png))
    monkeypatch.setattr(seethrough, "repo_commit", count("git", seethrough.repo_commit))
    analyzer.analyze(img, tmp_path / "w", engine="auto")
    assert n == {"mae": 0, "cover": 0, "png": 1, "git": 1} and runs() == first and len(calls(fake_repo)) == 2
    doc = json.loads(img.with_suffix(".parts.json").read_text(encoding="utf-8"))
    doc["parts"][1]["polygon"][2] = [30, 48]
    img.with_suffix(".parts.json").write_text(json.dumps(doc), encoding="utf-8")
    analyzer.analyze(img, tmp_path / "w", engine="auto")
    assert n["cover"] == 2 and len(calls(fake_repo)) == 2  # 兩個 seed 的涵蓋都重算，分解仍走快取


def _padded_layers(d):
    lay = np.zeros((96, 96, 4), np.uint8)
    lay[30:60, 20:50] = (10, 200, 10, 255)
    for tag in ("topwear", "handwear"):
        Image.fromarray(lay).save(d / f"{tag}.png")
    Image.fromarray(np.full((96, 96), 51, np.uint8)).save(d / "topwear_depth.png")
    Image.fromarray(np.zeros((96, 96, 4), np.uint8)).save(d / "objects.png")  # 空圖層：不會用到


def _same(a, b):
    return list(a) == list(b) and all(np.array_equal(a[t][0], b[t][0]) and np.array_equal(a[t][1], b[t][1]) for t in a)


def test_second_load_reads_the_unpadded_cache_without_decoding_layers(tmp_path, monkeypatch):
    """spec cache-reuse：命中時不解碼用不到的圖層；unpad 的結果存回快取，第二次讀到的與重算的逐位元相同。"""
    _padded_layers(tmp_path)
    first = seethrough.load_layers(tmp_path, (60, 80))
    assert list(first) == ["handwear", "topwear"]

    def no_decode(*a, **k):
        raise AssertionError("命中快取時不該解碼圖層")
    with monkeypatch.context() as m:
        m.setattr(seethrough, "unpad", no_decode)
        m.setattr(seethrough.Image, "open", no_decode)
        again = seethrough.load_layers(tmp_path, (60, 80))
    assert _same(again, first)


def test_corrupt_unpadded_cache_is_a_miss(tmp_path):
    """spec cache-reuse：快取檔內容與紀錄的雜湊不同 → 視為未命中並重算，不使用損毀的資料。"""
    _padded_layers(tmp_path)
    first = seethrough.load_layers(tmp_path, (60, 80))
    cached = [p for p in tmp_path.iterdir() if p.suffix == ".npz"]
    assert len(cached) == 1
    data = bytearray(cached[0].read_bytes())
    data[len(data) // 2] ^= 0xFF
    cached[0].write_bytes(bytes(data))
    assert _same(seethrough.load_layers(tmp_path, (60, 80)), first)
    (tmp_path / "topwear.png").write_bytes((tmp_path / "handwear.png").read_bytes())  # 來源圖層變了：不沿用
    Image.fromarray(np.zeros((96, 96, 4), np.uint8)).save(tmp_path / "handwear.png")
    assert list(seethrough.load_layers(tmp_path, (60, 80))) == ["topwear"]
