"""spec: handoff-export（精簡交付資料夾＋驗收摘要；CLI、Assistant、c2s run 共用）。"""
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from character_to_spine import cli, load_json
from character_to_spine.deliver import SUMMARY, deliver
from character_to_spine_assistant import service

ROOT = Path(__file__).parents[1]


def _main_checkout():
    """output/ 不進版控：在 git 工作樹裡跑時到主要的 checkout 找。"""
    git = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=ROOT,
                         capture_output=True, text=True).stdout.strip()
    return Path(git).parent if git else ROOT


V150 = next((r / "output" / "v1.5.0" / "acceptance" / "01_magician" for r in (ROOT, _main_checkout())
             if (r / "output" / "v1.5.0" / "acceptance" / "01_magician").is_dir()), ROOT / "missing")


def _files(d):
    return {p.relative_to(d).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(d).rglob("*")) if p.is_file()}


def _allowed(wd, out):
    """交付資料夾只能有這些：spine/ 的 JSON、Atlas、貼圖頁與 images/，layers/，每段動畫一個預覽，原圖、總覽圖、摘要。"""
    skel = load_json(wd / "spine" / "character.json")
    for rel in _files(out):
        top = rel.split("/")[0]
        ok = (rel in ("spine/character.json", "spine/character.atlas", "visual_check.png", SUMMARY)
              or (top == "spine" and rel.count("/") == 1 and rel.startswith("spine/character") and rel.endswith(".png"))
              or (rel.startswith("spine/images/") and rel.endswith(".png")) or (top == "layers" and rel.endswith(".png"))
              or (top == "preview" and rel.split("/")[1].split("_python")[0] in skel["animations"])
              or ("/" not in rel and rel.endswith((".png", ".jpg", ".jpeg"))))
        assert ok, rel
    assert sum(1 for r in _files(out) if r.startswith("preview/")) == len(skel["animations"])
    originals = [r for r in _files(out) if "/" not in r and r not in ("visual_check.png", SUMMARY)]
    assert len(originals) == 1, originals


def test_deliver_is_lean_readonly_and_summary_lists_the_files(workcopy, tmp_path):
    wd = workcopy("synth_a")
    shutil.rmtree(wd / "deliver", ignore_errors=True)  # c2s run 已產生過一份
    before = _files(wd)
    r = deliver(wd)
    out = wd / "deliver"
    assert r["status"] == "ok" and Path(r["path"]) == out
    _allowed(wd, out)
    assert {k: v for k, v in _files(wd).items() if not k.startswith("deliver/")} == before  # 不動工作目錄其他檔案
    text = (out / SUMMARY).read_text(encoding="utf-8")
    for rel in _files(out):
        if rel != SUMMARY:
            assert rel in text, rel
    assert "synth_a" in text and "happy" in text and "idle" in text and "arm_l" in text
    assert deliver(wd)["status"] == "ok"  # 重做一次：覆蓋上一次的交付資料夾


def test_summary_states_failures_in_first_paragraph(workcopy):
    wd = workcopy("synth_a")
    meta = load_json(wd / "metadata.json")
    e = next(e for e in meta["parts"] if e["name"] == "arm_l")
    e.update(status="needs_manual", reason="測試：需要人工補畫")
    (wd / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    deliver(wd)
    first = (wd / "deliver" / SUMMARY).read_text(encoding="utf-8").split("\n\n")[1]
    assert "未通過" in first and "arm_l" in first, first


def test_cli_and_assistant_produce_identical_folders_with_cjk_space_destination(workcopy, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    wd = workcopy("synth_a")
    a = tmp_path / "交付 資料夾" / "CLI 版"
    assert cli.main(["export", "-w", str(wd), "--to", str(a)]) == 0
    assert json.loads(capsys.readouterr().out)["deliver"]["path"] == str(a)
    r = service.export_assets(wd, tmp_path / "交付 資料夾" / "Assistant 版")
    assert r["status"] == "ok" and set(r["files"]) == set(_files(a))
    assert _files(a) == _files(r["path"])


def test_run_reports_the_delivery_folder(synth, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["run", str(synth("synth_b")[0]), "-w", str(tmp_path / "w")]) == 0
    out = json.loads(capsys.readouterr().out)
    assert Path(out["deliver"]["path"]) == tmp_path / "w" / "deliver" and (tmp_path / "w" / "deliver" / SUMMARY).exists()


def test_refuses_to_overwrite_a_folder_it_did_not_make(workcopy, tmp_path):
    wd = workcopy("synth_a")
    mine = tmp_path / "我的資料夾"
    mine.mkdir()
    (mine / "重要.txt").write_text("x", encoding="utf-8")
    with pytest.raises(Exception, match="不是空的"):
        deliver(wd, mine)
    assert (mine / "重要.txt").exists()


@pytest.mark.skipif(not V150.is_dir(), reason="沒有 v1.5.0 的驗收輸出")
def test_v150_workdir_copy_delivers_and_viewer_accepts_it(tmp_path):
    wd = tmp_path / "01_magician"
    shutil.copytree(V150, wd)  # 只讀原本的資料夾
    r = deliver(wd, tmp_path / "out")
    assert r["status"] == "ok"
    _allowed(wd, tmp_path / "out")
    from character_to_spine import viewer_bridge
    v = viewer_bridge.validate(tmp_path / "out")  # 交付的 spine/ 不需要資料夾以外的檔案
    assert v["checks"]["atlas"]["status"] == "PASS" and v["checks"]["pages"]["status"] == "PASS"
    if v["checks"]["viewer"]["status"] == "PASS":  # 有 Java 與 Viewer 時官方 runtime 也要解析成功
        assert v["status"] == "PASS", v
