"""spec（skill-v1-5-1-full-optimization）：incremental-update"""
import hashlib
import shutil

import numpy as np
import pytest
from PIL import Image

from character_to_spine import atlas, exposure, incremental, load_json, save_json, spine_exporter
from character_to_spine.animation_builder import duration

OUTPUTS = ("spine/character.json", "spine/character.atlas", "spine/character.png", "layers", "masks", "repair_masks")


def _digest(wd):
    out = {}
    for rel in OUTPUTS:
        p = wd / rel
        for f in sorted(p.rglob("*")) if p.is_dir() else [p]:
            if f.is_file():
                out[f.relative_to(wd).as_posix()] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


def _set(wd, motion, **params):
    doc = load_json(wd / "parts.json")
    doc.setdefault("motion_overrides", {}).setdefault(motion, {}).update(params)
    save_json(wd / "parts.json", doc)


def _reused(wd, **k):
    seen = []
    r = incremental.update(wd, progress=lambda s, f, m, reused=False: seen.append((s, reused)), **k)
    assert r["status"] == "ok"
    return {s for s, reused in seen if reused}


@pytest.fixture
def wd(workcopy):
    w = workcopy("synth_b")
    incremental.update(w)  # 建立紀錄
    return w


def test_no_record_redoes_everything_and_no_change_reuses_everything(workcopy):
    w = workcopy("synth_b")
    assert all(incremental.plan(w).values())  # 沒有紀錄：全部重做
    assert _reused(w) == set()
    before = _digest(w)
    assert not any(incremental.plan(w).values())
    assert _reused(w) == {"animate", "expose", "export"}
    assert _digest(w) == before


def test_speed_only_keeps_layers_rings_and_pages_and_scales_time(wd):
    before = _digest(wd)
    happy = load_json(wd / "animations.json")["happy"]
    _set(wd, "happy", speed=1.5)
    plan = incremental.plan(wd)
    assert plan["animate"] and not plan["expose"] and plan["export"]
    assert _reused(wd) == {"expose"}
    after = _digest(wd)
    assert {k: v for k, v in after.items() if k != "spine/character.json"} == \
        {k: v for k, v in before.items() if k != "spine/character.json"}
    fast = load_json(wd / "animations.json")["happy"]
    assert abs(duration(fast) - duration(happy) / 1.5) < 1e-3
    values = lambda a: [{k: v for k, v in key.items() if k not in ("time", "curve")} for tls in a["bones"].values()
                        for keys in tls.values() for key in keys]
    assert values(fast) == values(happy)  # 關鍵格數值不變


def test_edited_layer_redoes_expose_and_export(wd):
    p = wd / "layers" / "body.png"
    im = np.array(Image.open(p))
    im[im.shape[0] // 2, im.shape[1] // 2, :3] ^= 0x55
    Image.fromarray(im).save(p)
    plan = incremental.plan(wd)
    assert not plan["animate"] and "files" in plan["expose"] and plan["export"]
    assert _reused(wd) == {"animate"}


def test_algorithm_version_change_redoes_that_stage(wd, monkeypatch):
    monkeypatch.setitem(incremental.VERSION, "export", "next")
    assert incremental.plan(wd)["export"] == ["version"]
    assert _reused(wd) == {"animate", "expose"}


def test_no_cache_redoes_every_stage(wd):
    assert _reused(wd, no_cache=True) == set()


def test_cancel_between_stages_stops(wd):
    _set(wd, "happy", energy=1.4)
    seen = []
    r = incremental.update(wd, progress=lambda s, *a, **k: seen.append(s), cancelled=lambda: "animate" in seen)
    assert r["status"] == "cancelled" and r["done"] == ["animate"]


def _copy(built, dst):
    shutil.copytree(built("synth_b"), dst)
    doc = load_json(dst / "parts.json")
    doc["source"] = str(dst / "parts.json")
    save_json(dst / "parts.json", doc)
    return dst


def test_incremental_and_full_redo_are_byte_identical(built, tmp_path):
    """增量與關閉快取完整重做：每一步之後 JSON、Atlas、貼圖頁、圖層與遮罩逐位元相同。"""
    a, b = _copy(built, tmp_path / "inc"), _copy(built, tmp_path / "full")
    steps = [("沒有改變", lambda w: None), ("只改速度", lambda w: _set(w, "happy", speed=1.6)),
             ("一段動畫幅度加大", lambda w: _set(w, "happy", energy=1.8)), ("幅度調回", lambda w: _set(w, "happy", energy=1.0)),
             ("四個參數", lambda w: _set(w, "happy", energy=1.3, hair=1.7, body=0.6, speed=0.8)),
             ("改一個圖層檔", _edit_layer)]
    incremental.update(a)
    incremental.update(b, no_cache=True)
    for label, change in steps:
        change(a)
        change(b)
        incremental.update(a)
        incremental.update(b, no_cache=True)
        assert _digest(a) == _digest(b), label


def _edit_layer(w):
    p = w / "layers" / "hair_back.png"
    im = np.array(Image.open(p))
    im[5:9, 5:9, :3] = 17
    Image.fromarray(im).save(p)


def test_energy_change_recomputes_only_that_animation_and_shrinking_back_does_not_inpaint(wd, monkeypatch):
    rings, fills = [], []
    real_seen, real_fill = exposure._seen, exposure.fill_ring
    monkeypatch.setattr(exposure, "_seen", lambda s, anim, *a: rings.append(anim) or real_seen(s, anim, *a))
    monkeypatch.setattr(exposure, "fill_ring", lambda c: fills.append(c["name"]) or real_fill(c))
    _set(wd, "happy", energy=2.2)
    incremental.update(wd)
    assert rings == ["happy"]  # idle 沿用
    rings.clear()
    fills.clear()
    _set(wd, "happy", energy=1.0)
    incremental.update(wd)
    assert rings == [] and fills == []  # 回到之前算過的幅度：露出圈與補圖都沿用，不補圖


def test_fill_cache_reuses_the_same_ring_and_redoes_on_any_change(tmp_path, monkeypatch):
    from test_exposure import _striped_hair
    w = _striped_hair(tmp_path)
    calls = []
    real = exposure.fill_ring
    monkeypatch.setattr(exposure, "fill_ring", lambda c: calls.append(c["name"]) or real(c))
    exposure.expose(w)  # refine 之後的狀態不一定是 expose 的輸出：先跑一次當基準
    before = (w / "metadata.json").read_bytes(), (w / "layers" / "hair_back.png").read_bytes()
    calls.clear()
    exposure.expose(w)
    assert calls == [] and ((w / "metadata.json").read_bytes(), (w / "layers" / "hair_back.png").read_bytes()) == before
    exposure.expose(w, cache=False)
    assert calls == ["hair_back"] and (w / "metadata.json").read_bytes() == before[0]
    calls.clear()
    monkeypatch.setattr(exposure, "ALGO", exposure.ALGO + "-next")  # 演算法版本
    exposure.expose(w)
    assert calls == ["hair_back"]
    calls.clear()
    anims = load_json(w / "animations.json")  # 輸入（露出圈）改了
    for k in anims["happy"]["bones"]["hair_back"]["rotate"]:
        k["value"] = k.get("value", 0) * 2
    save_json(w / "animations.json", anims)
    exposure.expose(w)
    assert calls == ["hair_back"]


def test_exposure_scope_ignores_speed(wd):
    scope = exposure.scope_fingerprint(wd)
    _set(wd, "happy", speed=0.7)
    incremental.update(wd)
    assert exposure.scope_fingerprint(wd) == scope == load_json(wd / "metadata.json")["exposure_scope"]


def test_hand_edited_animation_is_used_as_is(wd):
    """animations.json 不是由目前的設定產生（手動改過）時，露出範圍照檔案內容算，不拿重建的動畫代替。"""
    _set(wd, "happy", speed=1.5)
    incremental.update(wd)
    anims = load_json(wd / "animations.json")
    anims["happy"]["bones"]["hair_back"]["rotate"][1]["value"] = 70
    save_json(wd / "animations.json", anims)
    assert exposure.pose_animations(wd)["happy"] == anims["happy"]


def test_converted_curves_are_reused_and_follow_content():
    keys = [{"value": 0, "curve": [0.25, 0, 0.75, 20]}, {"time": 1.0, "value": 20}]
    a = {"happy": {"bones": {"b": {"rotate": keys}}}}
    one, _ = spine_exporter.convert_animations(a)
    two, _ = spine_exporter.convert_animations(a)
    assert one == two and one is not two
    one["happy"]["bones"]["b"]["rotate"][0]["angle"] = 99  # 呼叫者改了也不影響下一次
    assert spine_exporter.convert_animations(a)[0] == two
    keys[1]["value"] = 40
    assert spine_exporter.convert_animations(a)[0]["happy"]["bones"]["b"]["rotate"][-1]["angle"] == 40


def test_unchanged_atlas_pages_and_json_are_not_rewritten(wd):
    spine = wd / "spine"
    times = {p.name: p.stat().st_mtime_ns for p in [*spine.glob("character*"), *(spine / "images").glob("*.png")]}
    spine_exporter.export(wd)
    assert {p.name: p.stat().st_mtime_ns for p in [*spine.glob("character*"), *(spine / "images").glob("*.png")]} == times
    _set(wd, "happy", speed=1.4)
    incremental.update(wd)
    changed = [n for n, t in times.items() if (spine / n if (spine / n).exists() else spine / "images" / n).stat().st_mtime_ns != t]
    assert changed == ["character.json"]


def test_pack_output_matches_a_fresh_pack(tmp_path):
    """記憶的打包結果與直接打包的檔案逐位元相同（換資料夾、換內容都不沿用錯的）。"""
    rng = np.random.default_rng(0)
    for d in ("a", "b"):
        (tmp_path / d / "images").mkdir(parents=True)
        for n, size in (("x", (30, 20)), ("y", (12, 40))):
            Image.fromarray(rng.integers(0, 256, (*size, 4), dtype=np.uint8)).save(tmp_path / d / "images" / f"{n}.png")
    shutil.copytree(tmp_path / "a", tmp_path / "a2")
    atlas.pack(tmp_path / "a", ["x", "y"])
    atlas._PACKED.clear()
    atlas.pack(tmp_path / "a2", ["x", "y"])
    atlas.pack(tmp_path / "b", ["x", "y"])
    read = lambda d: [(d / f).read_bytes() for f in ("character.png", "character.atlas")]
    assert read(tmp_path / "a") == read(tmp_path / "a2") and read(tmp_path / "a")[0] != read(tmp_path / "b")[0]


def test_cli_update_takes_overrides_from_the_source_file_and_redoes_only_what_changed(workcopy, tmp_path, capsys):
    from character_to_spine import cli
    w = workcopy("synth_b")
    doc = load_json(w / "parts.json")
    src = tmp_path / "official.parts.json"  # 正式檔在別處：update 只讀它
    save_json(src, doc)
    save_json(w / "parts.json", {**doc, "source": str(src)})
    assert cli.main(["update", "-w", str(w)]) == 0  # 建立紀錄
    before, happy = _digest(w), load_json(w / "animations.json")["happy"]
    save_json(src, {**doc, "motion_overrides": {"happy": {"speed": 1.25}}})
    official = src.read_bytes()
    capsys.readouterr()
    assert cli.main(["update", "-w", str(w)]) == 0
    out = capsys.readouterr().out
    import json as _json
    assert _json.loads(out)["steps"]["expose"]["status"] == "reused" and src.read_bytes() == official
    assert load_json(w / "parts.json")["motion_overrides"] == {"happy": {"speed": 1.25}}
    assert duration(load_json(w / "animations.json")["happy"]) == pytest.approx(duration(happy) / 1.25, abs=1e-3)
    after = _digest(w)
    assert {k for k in before if before[k] != after[k]} == {"spine/character.json"}

    save_json(src, {**doc, "motion_overrides": {"happy": {"speed": 9}}})  # 超出範圍：不寫入、不重算
    assert cli.main(["update", "-w", str(w)]) == 1
    assert load_json(w / "parts.json")["motion_overrides"] == {"happy": {"speed": 1.25}} and _digest(w) == after


def test_cli_update_never_silently_drops_a_parameter_set_in_the_assistant(workcopy, tmp_path, capsys):
    """審查情境：美術在 Assistant 把 Happy 幅度調成 1.8（只寫工作目錄的 parts.json），Agent 在正式檔寫 walk 速度 0.8
    後執行 c2s update：舊版把 Happy 默默改回 1.0 並發佈。現在停下來列出兩邊，讓使用者明確選。"""
    import json as _json
    from character_to_spine import cli
    from character_to_spine_assistant import service
    w = workcopy("synth_b")
    doc = load_json(w / "parts.json")
    src = tmp_path / "official.parts.json"
    save_json(src, doc)
    save_json(w / "parts.json", {**doc, "source": str(src)})
    assert service.set_param(w, "happy", "energy", 1.8)["status"] == "ok"
    save_json(src, {**doc, "motion_overrides": {"walk": {"speed": 0.8}}})
    official, wd_doc, before = src.read_bytes(), (w / "parts.json").read_bytes(), _digest(w)
    capsys.readouterr()
    assert cli.main(["update", "-w", str(w)]) == 2
    out = _json.loads(capsys.readouterr().out)
    assert out["status"] == "needs_input", out
    for words in ("happy.energy＝1.8", "walk.speed＝0.8", "--keep-workdir", "--from-source"):
        assert words in out["message"], out["message"]
    assert src.read_bytes() == official and (w / "parts.json").read_bytes() == wd_doc and _digest(w) == before

    assert cli.main(["update", "-w", str(w), "--keep-workdir"]) == 0
    both = {"happy": {"energy": 1.8}, "walk": {"speed": 0.8}}
    assert load_json(w / "parts.json")["motion_overrides"] == both
    assert load_json(src)["motion_overrides"] == both  # 正式檔補上保留的值：下一次 update／run 不會再丟
    assert (w / "parts.json").stat().st_mtime > src.stat().st_mtime  # prepare 不會要求重跑 analyze
    assert cli.main(["update", "-w", str(w)]) == 0  # 兩邊一致後不再詢問

    service.set_param(w, "idle", "energy", 0.5)
    capsys.readouterr()
    assert cli.main(["update", "-w", str(w), "--from-source"]) == 0
    assert load_json(w / "parts.json")["motion_overrides"] == both and load_json(src)["motion_overrides"] == both


def test_cli_update_asks_when_the_assistant_changed_a_value_the_source_also_sets(workcopy, tmp_path, capsys):
    """審查情境：Agent 在正式檔寫 happy.energy＝1.2 並 update；美術在 Assistant 改成 1.8；Agent 再加 walk.speed＝0.8 並 update。
    舊版只比對「正式檔沒寫的鍵」，結束碼 0、happy.energy 默默回到 1.2。"""
    import json as _json
    from character_to_spine import cli
    from character_to_spine_assistant import service
    w = workcopy("synth_b")
    doc = load_json(w / "parts.json")
    src = tmp_path / "official.parts.json"
    save_json(src, {**doc, "motion_overrides": {"happy": {"energy": 1.2}}})
    save_json(w / "parts.json", {**doc, "source": str(src)})
    assert cli.main(["update", "-w", str(w)]) == 0
    assert service.set_param(w, "happy", "energy", 1.8)["status"] == "ok"
    save_json(src, {**doc, "motion_overrides": {"happy": {"energy": 1.2}, "walk": {"speed": 0.8}}})
    official, wd_doc = src.read_bytes(), (w / "parts.json").read_bytes()
    capsys.readouterr()
    assert cli.main(["update", "-w", str(w)]) == 2
    out = _json.loads(capsys.readouterr().out)
    for words in ("happy.energy＝1.8", "happy.energy＝1.2", "--keep-workdir", "--from-source"):
        assert words in out["message"], out["message"]
    assert src.read_bytes() == official and (w / "parts.json").read_bytes() == wd_doc

    assert cli.main(["update", "-w", str(w), "--keep-workdir"]) == 0
    both = {"happy": {"energy": 1.8}, "walk": {"speed": 0.8}}
    assert load_json(w / "parts.json")["motion_overrides"] == both and load_json(src)["motion_overrides"] == both

    # 正式檔再改一個 update 帶進來過的值：那是 Agent 的修改，不必問
    save_json(src, {**doc, "motion_overrides": {"happy": {"energy": 1.5}, "walk": {"speed": 0.8}}})
    assert cli.main(["update", "-w", str(w)]) == 0
    assert load_json(w / "parts.json")["motion_overrides"]["happy"] == {"energy": 1.5}

    # 升級前的工作目錄沒有記下上次帶進來的值：分不出是誰改的，不同就問，不默默丟掉
    rec = load_json(w / incremental.RECORD)
    save_json(w / incremental.RECORD, {"stages": rec["stages"]})
    save_json(src, {**doc, "motion_overrides": {"happy": {"energy": 1.2}, "walk": {"speed": 0.8}}})
    assert cli.main(["update", "-w", str(w)]) == 2
    assert load_json(w / "parts.json")["motion_overrides"]["happy"] == {"energy": 1.5}
