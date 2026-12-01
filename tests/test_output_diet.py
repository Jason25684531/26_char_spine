"""專案資料夾精簡（v1.5.2 O 線）：內容沒變就不重寫；快取淘汰不碰正式資產；精簡後與舊結構的專案仍可開啟、調參、還原、匯出。"""
import hashlib
import os
import shutil
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from character_to_spine import exposure, incremental, load_json, save_image, save_json, write_if_changed
from character_to_spine import validator
from character_to_spine_assistant import service

OLD = 1_000_000_000  # 2001 年：任何真的寫入都會把 mtime 換成現在


@pytest.fixture(autouse=True)
def own_config(monkeypatch, tmp_path):
    monkeypatch.setenv("C2S_ASSISTANT_CONFIG", str(tmp_path / "cfg" / "assistant.json"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))


def _files(wd):
    return {p.relative_to(wd).as_posix(): p for p in Path(wd).rglob("*") if p.is_file()}


def _age(wd):
    for p in _files(wd).values():
        os.utime(p, (OLD, OLD))


def _sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _rewritten_same(wd, before):
    """內容沒變、卻被重寫（mtime 不再是 OLD）的檔案。"""
    return sorted(rel for rel, p in _files(wd).items() if rel in before and before[rel] == _sha(p) and p.stat().st_mtime != OLD)


# ---------- helper ----------

def test_save_json_skips_identical_content_and_writes_changes(tmp_path):
    p = tmp_path / "a.json"
    save_json(p, {"k": [1, 2], "中": "文"})
    os.utime(p, (OLD, OLD))
    save_json(p, {"k": [1, 2], "中": "文"})
    assert p.stat().st_mtime == OLD
    save_json(p, {"k": [1, 3]})
    assert p.stat().st_mtime != OLD and load_json(p) == {"k": [1, 3]}


def test_save_image_and_write_if_changed_skip_identical_content(tmp_path):
    p = tmp_path / "d" / "x.png"
    img = Image.fromarray(np.full((4, 4, 4), 200, np.uint8))
    assert save_image(img, p) is True and p.parent.is_dir()
    os.utime(p, (OLD, OLD))
    assert save_image(img, p) is False and p.stat().st_mtime == OLD
    assert save_image(Image.fromarray(np.zeros((4, 4, 4), np.uint8)), p) is True
    assert np.array(Image.open(p)).max() == 0
    t = tmp_path / "t.md"
    assert write_if_changed(t, "甲\n") and not write_if_changed(t, "甲\n") and write_if_changed(t, "乙\n")


# ---------- 一般操作不重寫沒變的檔案 ----------

# repair_tasks.md 由 image_processor.write_reports 用 write_text 寫，不在 O 線可改的檔案內（見交件報告「給其他線的需求」）
PENDING_OTHER_LANE = {"repair_tasks.md"}


def test_param_update_rewrites_only_files_whose_content_changed(workcopy):
    wd = workcopy("synth_b")
    incremental.update(wd)
    incremental.update(wd)  # 讓衍生檔案都處於穩定狀態
    before = {rel: _sha(p) for rel, p in _files(wd).items()}
    _age(wd)
    doc = load_json(wd / "parts.json")
    doc.setdefault("motion_overrides", {}).setdefault("happy", {})["energy"] = 1.3
    save_json(wd / "parts.json", doc)
    r = incremental.update(wd)
    assert r["status"] == "ok" and "animate" in r["redone"]
    assert "animations.json" in {rel for rel, p in _files(wd).items() if rel in before and before[rel] != _sha(p)}  # 真的有改
    assert [x for x in _rewritten_same(wd, before) if x not in PENDING_OTHER_LANE and not x.startswith("expose/cache/")] == []


def test_validate_again_writes_nothing(workcopy):
    wd = workcopy("synth_b")
    validator.validate(wd)
    _age(wd)
    validator.validate(wd)
    assert [rel for rel, p in _files(wd).items() if p.stat().st_mtime != OLD] == []


# ---------- 快取：有上限、淘汰只碰快取 ----------

def test_cache_eviction_keeps_cap_and_never_touches_project_assets(workcopy, monkeypatch):
    wd = workcopy("synth_b")
    incremental.update(wd)
    assets = {rel: _sha(p) for rel, p in _files(wd).items() if not rel.startswith("expose/cache/")}
    cache = wd / "expose" / "cache"
    monkeypatch.setattr(exposure, "CACHE_KEEP", 3)
    for i in range(10):
        exposure._cache_put(cache, f"{i:064x}", ".fill.npz", lambda p: exposure._savez(p, {"a": np.zeros(2)}))
    assert len([p for p in cache.iterdir() if p.is_file()]) <= 3
    assert {rel: _sha(p) for rel, p in _files(wd).items() if not rel.startswith("expose/cache/")} == assets


def test_clearing_cache_keeps_formal_assets_and_rebuilds_same_result(workcopy):
    wd = workcopy("synth_b")
    incremental.update(wd)
    keep = ("layers", "masks", "repair_masks", "spine/images", "spine/character.json", "parts.json", "metadata.json", "rig.json")
    snap = lambda: {rel: _sha(p) for rel, p in _files(wd).items() if any(rel == k or rel.startswith(k + "/") for k in keep)}
    before = snap()
    shutil.rmtree(wd / "expose" / "cache", ignore_errors=True)
    r = incremental.update(wd, no_cache=True)
    assert r["status"] == "ok"
    assert snap() == before


# ---------- 精簡後與既有專案仍可用 ----------

def test_project_still_opens_edits_restores_and_exports_after_diet(workcopy, monkeypatch, tmp_path):
    wd = workcopy("synth_a")
    monkeypatch.setattr(service.spine38_runtime, "sample", lambda *a, **k: {"status": "PASS"}, raising=False)
    monkeypatch.setattr(service.viewer_bridge, "sample", lambda *a, **k: {"status": "PASS"})
    opened = service.open_project(wd)
    assert opened["status"] == "ok" and opened["params"]["happy"]["energy"] == 1.0
    assert service.apply_params(wd)["status"] == "ok"
    service.set_param(wd, "happy", "energy", 1.5)
    assert service.apply_params(wd)["status"] == "ok"
    assert service.get_params(wd)["happy"]["energy"] == 1.5
    assert service.restore(wd)["params"]["happy"]["energy"] == 1.0
    out = service.export_assets(wd, tmp_path / "out")
    assert out["status"] == "ok" and "spine/character.json" in out["files"]


def test_v152_project_without_new_records_still_opens_and_updates(workcopy, monkeypatch, tmp_path):
    """舊輸出結構：沒有 incremental.json、expose/state.json、expose/cache、report 等後來才有的檔案。"""
    wd = workcopy("synth_a")
    for rel in ("incremental.json", "expose/state.json", "expose/cache", "expose/draft", "report", "quality", "preview"):
        p = wd / rel
        shutil.rmtree(p) if p.is_dir() else p.unlink(missing_ok=True)
    assert service.open_project(wd)["status"] == "ok"
    r = incremental.update(wd)
    assert r["status"] == "ok" and set(r["redone"]) == {"animate", "expose", "export"}
    assert service.export_assets(wd, tmp_path / "out")["status"] == "ok"
