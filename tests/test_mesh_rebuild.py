"""網格在圖層定案之後才建立（審查第二輪 M1～M3、S3）：完整重跑、批次套用、圖層改變、失敗還原。
期望值從需求推：三角形不落在透明區、動畫中不翻面（mesh.check 回空清單）；失敗時檔案與呼叫前逐位元相同。"""
import numpy as np
import pytest
from PIL import Image

from character_to_spine import incremental, load_json, mesh, pipeline, save_json, spine_exporter, validator
from character_to_spine.analyzer import analyze
from character_to_spine_assistant import service

ON = {"enabled": True, "target": 2000, "mode": "adaptive", "per_part": {}}


def _problems(wd):
    return mesh.check(wd, load_json(wd / "spine" / "character.json"))


def _meshed(wd):
    return [n for n, a in load_json(wd / "rig.json")["attachments"].items() if "mesh" in a]


@pytest.mark.parametrize("name", ["synth_a", "synth_b"])
def test_full_run_with_mesh_on_passes_the_mesh_check(name, synth, tmp_path):
    wd = tmp_path / "wd"
    analyze(synth(name)[0], wd)
    save_json(wd / "parts.json", {**load_json(wd / "parts.json"), "mesh": ON})  # 已開 Mesh 的專案整個重新生成（analyze 會重跑）
    r = pipeline.run(synth(name)[0], "happy", workdir=wd, engine="legacy")
    checks = {c["check"]: c for c in r["steps"]["validate"]["checks"]}
    assert _meshed(wd)
    assert checks["mesh"]["status"] == "PASS", checks["mesh"]
    assert checks["exposure_scope"]["status"] == "PASS", checks["exposure_scope"]
    assert _problems(wd) == []


def test_reanalyze_keeps_the_mesh_settings(synth, tmp_path):
    """Mesh 設定只存在工作目錄的 parts.json：重新分析不能把它丟回預設值。"""
    wd = tmp_path / "wd"
    analyze(synth("synth_a")[0], wd)
    mine = {**ON, "target": 1500}
    save_json(wd / "parts.json", {**load_json(wd / "parts.json"), "mesh": mine})
    analyze(synth("synth_a")[0], wd)
    assert load_json(wd / "parts.json")["mesh"] == mine


@pytest.fixture
def quiet(monkeypatch, tmp_path):
    monkeypatch.setenv("C2S_ASSISTANT_CONFIG", str(tmp_path / "cfg" / "assistant.json"))
    monkeypatch.setattr(service.viewer_bridge, "sync", lambda wd, restore=False: {"status": "unchanged"})


@pytest.mark.parametrize("name", ["synth_a", "synth_b"])
def test_sliders_and_mesh_applied_in_one_batch_leave_a_valid_mesh(name, workcopy, quiet):
    wd = workcopy(name)
    r = service.apply_params(wd, changes={"happy": {"energy": 2.5, "body": 2.5, "hair": 2.5}}, mesh={**ON, "target": 3000})
    assert r["status"] == "ok", r
    assert _meshed(wd) and _problems(wd) == []
    # Mesh 已開著，只調滑桿：露出圈改了圖層，網格跟著重建
    layers = {p.name: p.read_bytes() for p in (wd / "layers").iterdir()}
    r = service.apply_params(wd, changes={"happy": {"energy": 0.5, "body": 0.5, "hair": 0.5}})
    assert r["status"] == "ok", r
    assert {p.name: p.read_bytes() for p in (wd / "layers").iterdir()} != layers
    assert _meshed(wd) and _problems(wd) == []


def test_layer_changed_while_mesh_is_on_rebuilds_the_mesh(workcopy):
    wd = workcopy("synth_a")
    mesh.configure(wd, **ON)
    incremental.update(wd)
    assert _problems(wd) == []
    p = wd / "layers" / "leg_l.png"
    img = np.array(Image.open(p).convert("RGBA"))
    img[:, : img.shape[1] // 2] = 0  # 左半邊變透明（外框不變）：舊網格的三角形會落在透明區
    Image.fromarray(img).save(p)
    spine_exporter.export(wd)
    assert "leg_l" in _meshed(wd) and _problems(wd) == []


def test_unchanged_inputs_do_not_rebuild_the_mesh(workcopy, monkeypatch):
    """spec mesh-attachment：Mesh 開著、輸入沒變時再匯出一次不重建網格，骨架檔不重寫（圖層變了要重建見上一條）。"""
    from character_to_spine import exposure
    wd = workcopy("synth_b")
    mesh.configure(wd, **ON)
    built = []
    real_attach, real_gaps = mesh.attach, exposure.mesh_gaps
    monkeypatch.setattr(mesh, "attach", lambda *a: built.append("attach") or real_attach(*a))
    monkeypatch.setattr(exposure, "mesh_gaps", lambda *a: built.append("gaps") or real_gaps(*a))
    rig = (wd / "rig.json").stat().st_mtime_ns
    spine_exporter.export(wd)
    assert built == [] and (wd / "rig.json").stat().st_mtime_ns == rig


def test_second_update_with_mesh_on_reuses_every_stage(workcopy):
    wd = workcopy("synth_b")
    mesh.configure(wd, **ON)
    incremental.update(wd)
    assert incremental.update(wd)["redone"] == []  # 網格重建不讓下一次套用重算露出圈


@pytest.mark.parametrize("enabled", [True, False])
def test_failed_configure_leaves_the_project_as_it_was(enabled, workcopy, monkeypatch):
    wd = workcopy("synth_a")
    if not enabled:
        mesh.configure(wd, **ON)
    files = ("parts.json", "rig.json", "spine/character.json", "spine/character.atlas")
    before = {f: (wd / f).read_bytes() for f in files}
    status = mesh.status(wd)
    real = spine_exporter.export

    def boom(workdir, *a, **k):
        real(workdir, *a, **k)  # 輸出已經寫了才失敗
        raise RuntimeError("boom")
    monkeypatch.setattr(spine_exporter, "export", boom)
    with pytest.raises(RuntimeError):
        mesh.configure(wd, enabled, 500)
    assert {f: (wd / f).read_bytes() for f in files} == before
    assert mesh.status(wd) == status


def test_density_without_enabled_keeps_a_prop_region(workcopy):
    wd = workcopy("synth_b")
    r = mesh.configure(wd, True, 2000, per_part={"flag": {"density": 1.5}, "body": {"density": 2.0}})
    assert r["parts"]["flag"]["type"] == "region" and r["parts"]["body"]["type"] == "mesh"
    assert load_json(wd / "parts.json")["mesh"]["per_part"] == {"flag": {"density": 1.5}, "body": {"density": 2.0}}


def test_mesh_off_export_does_not_touch_the_rig_or_the_output(workcopy):
    wd = workcopy("synth_b")
    files = ["rig.json"] + [f"spine/{p.name}" for p in (wd / "spine").iterdir() if p.suffix in (".json", ".atlas", ".png")]
    before = {f: (wd / f).read_bytes() for f in files}
    spine_exporter.export(wd)
    assert {f: (wd / f).read_bytes() for f in files} == before
    assert validator  # 匯入檢查：validator 與 mesh 模組在 Mesh 關閉時不需要互相呼叫


def test_cli_part_density_keeps_a_prop_region(workcopy):
    """命令列只給密度（--part 名稱=密度）不得把道具類部件變成 mesh。"""
    from character_to_spine import cli
    wd = workcopy("synth_b")
    assert cli.main(["mesh", "-w", str(wd), "--on", "--part", "flag=1.5"]) == 0
    assert mesh.status(wd)["parts"]["flag"]["type"] == "region"


def test_mesh_repair_notice_survives_repeated_exports(workcopy, monkeypatch):
    """「網格變形後露出沒有內容」的提醒不得隔一次輸出就消失。"""
    from character_to_spine import exposure
    wd = workcopy("synth_b")
    gaps = {"body": {"px": 12, "bbox": [1, 2, 3, 4]}}
    monkeypatch.setattr(exposure, "mesh_gaps", lambda _wd: gaps)
    mesh.configure(wd, True, 2000)
    for _ in range(3):
        spine_exporter.export(wd)
        assert load_json(wd / "rig.json").get("mesh_repair") == gaps
