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
    text = (wd / "deliver" / SUMMARY).read_text(encoding="utf-8")
    first = text.split("\n\n")[1]
    assert first.startswith("**待優化 ") and "arm_l" in first and "manual/arm_l/" in first, first  # 每項附下一步
    assert not [w for w in ("未通過", "不通過", "可交付", "交付前") if w in text], text  # 不寫交付判定，由使用者判斷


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


def test_redelivering_keeps_the_artists_own_files(workcopy, tmp_path):
    """審查情境：美術把 .spine 專案存在交付資料夾裡，再匯出一次就被整個資料夾刪掉。
    現在只移除上一次交付放進去的檔案（摘要的檔案清單），其他檔案不動，並在結果裡說明。"""
    wd = workcopy("synth_a")
    out = tmp_path / "交付"
    deliver(wd, out)
    (out / "hero.spine").write_bytes(b"artist project")
    (out / "notes").mkdir()
    (out / "notes" / "待辦.txt").write_text("x", encoding="utf-8")
    (out / "spine" / "character9.png").write_bytes(b"old page")  # 假裝上一次交付有這頁：列進摘要的檔案清單
    with open(out / SUMMARY, "a", encoding="utf-8") as f:
        f.write("- spine/character9.png\n")
    r = deliver(wd, out)
    assert (out / "hero.spine").read_bytes() == b"artist project" and (out / "notes" / "待辦.txt").exists()
    assert not (out / "spine" / "character9.png").exists()  # 上一次交付放的、這次沒有的：移除
    assert r["kept"] == ["hero.spine", "notes/待辦.txt"] and "hero.spine" in r["message"], r
    assert set(r["files"]) == set(_files(out)) - {"hero.spine", "notes/待辦.txt"}


def test_many_kept_files_list_only_the_first_five(workcopy, tmp_path):
    """美術的 Spine 專案有數百張圖：「匯出完成」對話框只列前 5 個與總數，不會比螢幕還高。CLI 與 Assistant 同一句。"""
    wd = workcopy("synth_a")
    out = tmp_path / "匯出" / wd.name
    deliver(wd, out)
    (out / "art").mkdir()
    for i in range(7):
        (out / "art" / f"p{i}.png").write_bytes(b"x")
    note = service.export_assets(wd, out.parent)["note"]
    r = deliver(wd, out)
    assert len(r["kept"]) == 7 and r["message"] == note, (r, note)
    assert "art/p4.png" in note and "art/p5.png" not in note and "等 7 個" in note, note


def test_pages_the_atlas_no_longer_names_are_removed_and_not_delivered(workcopy, tmp_path):
    """頁數變少時 export 沒刪舊的 character2.png，deliver 又照檔名複製所有 character*.png：舊貼圖頁跟著交付。"""
    from character_to_spine.spine_exporter import export
    wd = workcopy("synth_a")
    stale = wd / "spine" / "character2.png"
    shutil.copyfile(wd / "spine" / "character.png", stale)
    assert "spine/character2.png" not in deliver(wd, tmp_path / "a")["files"]  # 頁面清單取自 Atlas
    export(wd)
    assert not stale.exists()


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


def test_export_with_nothing_changed_keeps_the_quality_report(workcopy):
    from character_to_spine import save_json
    from character_to_spine.spine_exporter import export
    wd = workcopy("synth_a")
    export(wd)
    report = wd / "quality" / "quality_report.json"
    report.parent.mkdir(exist_ok=True)
    save_json(report, {"kept": True})
    export(wd)  # 內容相同：c2s export --to 之後交付摘要仍讀得到品質報告
    assert report.exists()
    layer = next((wd / "layers").glob("*.png"))
    from PIL import Image
    img = Image.open(layer).convert("RGBA")
    img.putpixel((img.width // 2, img.height // 2), (1, 2, 3, 255))
    img.save(layer)
    export(wd)  # 輸出變了：報告失效
    assert not report.exists()


def test_a_delivery_that_fails_midway_can_be_retried_into_the_same_folder(workcopy, tmp_path, monkeypatch):
    """審查：重新交付先刪舊的驗收摘要，複製或驗證失敗後資料夾只剩檔案沒有摘要，之後每次都被拒絕為「不是交付資料夾」。"""
    from character_to_spine import deliver as mod
    validate = mod.validate
    wd = workcopy("synth_a")
    out = tmp_path / "交付"
    deliver(wd, out)
    (out / "hero.spine").write_bytes(b"artist project")
    monkeypatch.setattr(mod, "validate", lambda *a, **k: (_ for _ in ()).throw(OSError("磁碟已滿")))
    with pytest.raises(OSError):
        deliver(wd, out)
    monkeypatch.setattr(mod, "validate", validate)
    r = deliver(wd, out)
    assert r["status"] == "ok" and r["kept"] == ["hero.spine"], r
    assert (out / SUMMARY).exists() and (out / "hero.spine").read_bytes() == b"artist project"
