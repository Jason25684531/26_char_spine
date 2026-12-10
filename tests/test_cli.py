"""spec: skill-cli-integration（以子行程實際執行 c2s）"""
import inspect
import json
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image

from character_to_spine import cli

ROOT = Path(__file__).parents[1]


def c2s(*args, cwd):
    r = subprocess.run([sys.executable, "-m", "character_to_spine.cli", *map(str, args)], cwd=cwd,
                       capture_output=True, text=True, encoding="utf-8", timeout=300)
    return r.returncode, r.stdout, r.stderr


def test_step_by_step(synth, tmp_path):
    img, _ = synth("synth_a")
    steps = [("analyze", img), ("prepare",), ("rig", "--preset", "humanoid-chibi"), ("animate", "--motion", "happy"),
             ("export",), ("validate",)]
    for step in steps:
        code, out, err = c2s(*step, cwd=tmp_path)
        assert code == 0, (step, out, err)
        json.loads(out)
    wd = tmp_path / "output" / "synth_a"
    assert (wd / "spine" / "character.json").exists() and (wd / "validation_report.json").exists()


def test_run_with_workdir(synth, tmp_path):
    img, _ = synth("synth_b")
    code, out, err = c2s("run", img, "--motion", "happy", "--workdir", tmp_path / "w", cwd=tmp_path)
    assert code == 0, err
    assert list(json.loads(out))[-1] == "next" and "語言" in json.loads(out)["next"], "回報提醒放在輸出最後"
    wd = tmp_path / "w"
    assert (wd / "layers" / "head.png").exists() and (wd / "metadata.json").exists()
    assert (wd / "spine" / "character.json").exists() and (wd / "validation_report.json").exists()
    assert list((wd / "preview").glob("*.gif"))
    assert (tmp_path / "output" / ".current").read_text(encoding="utf-8") == str(wd.resolve())
    assert c2s("validate", cwd=tmp_path)[0] == 0  # 不帶參數的下一個指令接續同一個工作目錄


def test_run_without_parts_exit_2(tmp_path):
    img = tmp_path / "plain.png"
    im = Image.new("RGBA", (40, 60), (0, 0, 0, 0))
    im.paste((200, 0, 0, 255), (10, 10, 30, 50))
    im.save(img)
    code, out, _ = c2s("run", img, cwd=tmp_path)
    assert code == 2
    msg = json.loads(out)["message"]
    assert "head" in msg and "c2s run" in msg and "next" not in json.loads(out)
    wd = tmp_path / "output" / "plain"
    assert not (wd / "rig.json").exists() and not (wd / "spine").exists()


def test_wrong_order_exit_2(synth, tmp_path):
    img, _ = synth("synth_a")
    assert c2s("analyze", img, cwd=tmp_path)[0] == 0
    code, out, _ = c2s("rig", cwd=tmp_path)
    assert code == 2 and "c2s prepare" in json.loads(out)["message"]


def test_unexpected_error_logged(built, monkeypatch, capsys):
    wd = built("synth_a")

    def boom(_):
        raise RuntimeError("kaboom")
    monkeypatch.setattr(cli, "validate", boom)
    assert cli.main(["validate", "-w", str(wd)]) == 1
    assert "c2s_error.log" in capsys.readouterr().err
    log = (wd / "c2s_error.log").read_text(encoding="utf-8")
    assert "Traceback" in log and "kaboom" in log
    (wd / "c2s_error.log").unlink()


def test_blocked_publish_prints_defects_and_candidates_not_an_error_log(built, monkeypatch, capsys):
    wd = built("synth_a")
    found = {"status": "BLOCKED", "message": "arm_r 含有 guitar 的像素", "next": "換一張乾淨的圖",
             "defects": [{"kind": "foreign", "part": "arm_r", "from": "guitar", "px": 120, "bbox": [1, 2, 3, 4]}],
             "candidates": "candidates/20261201-1600"}

    def blocked(_):
        raise cli.pipeline.Blocked(found)
    monkeypatch.setattr(cli, "validate", blocked)
    assert cli.main(["validate", "-w", str(wd)]) == 1
    out = capsys.readouterr()
    assert json.loads(out.out) == found
    assert not (wd / "c2s_error.log").exists()


def test_consent_before_run_says_run_first(tmp_path, monkeypatch, capsys):
    """還沒 c2s run 就 c2s consent：白話告訴使用者先跑 run，不是 unexpected_error。"""
    monkeypatch.chdir(tmp_path)
    img = tmp_path / "plain.png"
    im = Image.new("RGBA", (40, 60), (0, 0, 0, 0))
    im.paste((200, 0, 0, 255), (10, 10, 30, 50))
    im.save(img)
    assert cli.main(["consent", str(img), "-w", str(tmp_path / "w")]) == 1
    err = json.loads(capsys.readouterr().err)
    assert err["status"] == "error" and "c2s run" in err["message"], err


def test_skill_copies_identical():
    """正本在 skills/（進版控）；.claude/ 與 .codex/ 的複本不進版控，存在時必須與正本一致。"""
    canonical = (ROOT / "skills/character-to-spine/SKILL.md").read_text(encoding="utf-8")
    for d in (".claude/skills/character-to-spine", ".codex/skills/character-to-spine"):
        copy = ROOT / d / "SKILL.md"
        if copy.exists():
            assert copy.read_text(encoding="utf-8") == canonical, f"{copy} 與正本不同，請重新複製"
    for needed in ("parts.json", "c2s run", "layer_preview.png", "repair_tasks.md", "BLOCKED"):
        assert needed in canonical


def test_validation_fail_exits_1_with_log(workcopy, tmp_path):
    wd = workcopy("synth_a")
    (wd / "spine" / "images" / "head.png").unlink()
    code, out, _ = c2s("validate", "-w", wd, cwd=tmp_path)
    assert code == 1 and json.loads(out)["status"] == "FAIL"
    assert "image_references" in (wd / "c2s_error.log").read_text(encoding="utf-8")
    c2s("export", "-w", wd, cwd=tmp_path)  # 補回圖片後成功
    assert c2s("validate", "-w", wd, cwd=tmp_path)[0] == 0
    assert not (wd / "c2s_error.log").exists()  # 不留過期的錯誤紀錄


def test_tiny_and_unreadable_inputs_are_clean_errors(tmp_path):
    tiny = tmp_path / "tiny.png"
    Image.new("RGB", (1, 1), (9, 9, 9)).save(tiny)
    code, _, err = c2s("analyze", tiny, cwd=tmp_path)
    assert code == 1 and json.loads(err)["status"] == "error"  # 不是 unexpected_error


def _fake_viewer(monkeypatch, **results):
    """viewer_bridge 由另一個模組提供；CLI 只依賴 open_viewer／sync／validate／close 回傳含 status 的 dict。"""
    import types
    import character_to_spine
    calls = []

    def fn(name):
        def call(wd, **kw):
            calls.append((name, Path(wd), kw))
            r = results.get(name, {"status": "PASS"})
            if isinstance(r, Exception):
                raise r
            return dict(r)
        return call
    fake = types.SimpleNamespace(**{n: fn(n) for n in ("open_viewer", "sync", "validate", "close")})
    monkeypatch.setitem(sys.modules, "character_to_spine.viewer_bridge", fake)
    monkeypatch.setattr(character_to_spine, "viewer_bridge", fake, raising=False)
    return calls


def test_viewer_commands_dispatch_and_exit_codes(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    wd = tmp_path / "w"
    calls = _fake_viewer(monkeypatch, validate={"status": "FAIL", "checks": {"atlas": {"status": "FAIL", "detail": "缺 region"}}},
                         close={"status": "BLOCKED", "detail": "沒有開啟中的 Viewer"})
    assert cli.main(["viewer", "open", "-w", str(wd)]) == 0
    assert cli.main(["viewer", "sync", "--restore"]) == 0, "不指定工作目錄時沿用上一次的"
    assert cli.main(["viewer", "validate"]) == 1 and "缺 region" in (wd / "c2s_error.log").read_text(encoding="utf-8")
    assert cli.main(["viewer", "close"]) == 2, "BLOCKED 比照 c2s spine 回 2"
    assert [(n, w, kw) for n, w, kw in calls] == [("open_viewer", wd, {}), ("sync", wd, {"restore": True}),
                                                    ("validate", wd, {}), ("close", wd, {})]
    _fake_viewer(monkeypatch, sync={"status": "unchanged"})
    capsys.readouterr()
    assert cli.main(["viewer", "sync"]) == 0 and json.loads(capsys.readouterr().out)["status"] == "unchanged"


def test_run_viewer_blocked_still_succeeds(synth, tmp_path, monkeypatch, capsys):
    img, _ = synth("synth_b")
    monkeypatch.chdir(tmp_path)
    calls = _fake_viewer(monkeypatch, open_viewer=FileNotFoundError("java"))
    assert cli.main(["run", str(img), "--motion", "happy", "-w", str(tmp_path / "w"), "--viewer"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] != "FAIL" and out["steps"]["viewer"]["status"] == "BLOCKED"
    assert "install.ps1 -Viewer" in out["steps"]["viewer"]["fix"] and calls[0][0] == "open_viewer"
    calls.clear()
    _fake_viewer(monkeypatch)  # 已開啟時由 open_viewer 自己改成同步；續跑也一定會呼叫
    assert cli.main(["run", str(img), "--motion", "happy", "-w", str(tmp_path / "w"), "--resume", "--viewer"]) == 0
    assert json.loads(capsys.readouterr().out)["steps"]["viewer"]["status"] == "PASS"


def test_quality_option_on_run_and_prepare_defaults_to_standard_and_is_passed_on(tmp_path, monkeypatch, capsys):
    """設計 D8：c2s run／prepare 的 --quality standard|high，預設 standard；cli 只傳遞，模式由核心處理。"""
    for sub in ("run", "prepare"):
        code, out, err = c2s(sub, "--help", cwd=tmp_path)
        assert code == 0 and "--quality {standard,high}" in out, (out, err)
    assert c2s("run", "x.png", "--quality", "best", cwd=tmp_path)[0] == 2  # argparse 拒絕
    monkeypatch.chdir(tmp_path)
    seen = []
    monkeypatch.setattr(cli.pipeline, "run", lambda *a, **k: seen.append(k["quality"]) or {"status": "ok"})
    real = cli.prepare
    # 用真的 prepare 簽名檢查呼叫：mock 掉整個函式會藏住 prepare() 不收 quality 的 TypeError（獨立審查必須修正第 2 項）
    monkeypatch.setattr(cli, "prepare", lambda *a, **k: inspect.signature(real).bind(*a, **k) and {"status": "ok"})
    for extra in ([], ["--quality", "high"]):
        assert cli.main(["run", "x.png", "-w", str(tmp_path / "w"), *extra]) == 0
    assert cli.main(["prepare", "-w", str(tmp_path / "w")]) == 0
    assert seen == ["standard", "high"]


def test_prepare_quality_without_replace_is_refused_and_changes_nothing(workcopy, tmp_path):
    """prepare 只有 --replace 會讀 --quality：單獨帶時以結束碼 2 回報，不默默跑成 Standard，工作目錄不變。"""
    wd = workcopy("synth_a")
    before = _tree(wd)
    code, out, err = c2s("prepare", "-w", wd, "--quality", "high", cwd=tmp_path)
    assert code == 2 and "c2s run" in err and "--quality high" in err, (out, err)
    assert _tree(wd) == before


ROUTES = ("c2s update", "c2s prepare", "--replace", "c2s check", "c2s viewer sync --restore", "c2s export", "c2s mesh",
          "--regenerate")


def _tree(wd):
    return {p.relative_to(wd).as_posix(): p.read_bytes() for p in Path(wd).rglob("*") if p.is_file()}


def test_run_refuses_a_finished_project_and_changes_nothing(synth, tmp_path, monkeypatch, capsys):
    """spec skill-operation-routing：已完整產生過的工作目錄，完整生成要 --regenerate；拒絕時不改任何檔案、列出各操作的指令。
    --resume 在輸入變了（這裡是加了一段動畫）時也不能無聲重生。"""
    monkeypatch.chdir(tmp_path)
    img, wd = synth("synth_a")[0], tmp_path / "w"
    cli.pipeline.run(img, "happy", workdir=wd)
    before = _tree(wd)
    capsys.readouterr()
    for extra in ([], ["--resume", "--motion", "happy,shake"]):
        assert cli.main(["run", str(img), "-w", str(wd), *extra]) == 1, extra
        out = json.loads(capsys.readouterr().out)
        assert out["status"] == "refused", out
        assert all(r in json.dumps(out, ensure_ascii=False) for r in ROUTES), out
        assert _tree(wd) == before, extra


def test_resume_on_a_finished_project_skips_everything(synth, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    img, wd = synth("synth_a")[0], tmp_path / "w"
    cli.pipeline.run(img, "happy", workdir=wd)
    capsys.readouterr()
    assert cli.main(["run", str(img), "-w", str(wd), "--resume"]) == 0
    assert json.loads(capsys.readouterr().out)["skipped"] == [n for n, _ in cli.pipeline.STAGES]


def test_interrupted_project_still_resumes_but_plain_run_points_to_resume(synth, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    img, wd = synth("synth_a")[0], tmp_path / "w"
    cli.pipeline.run(img, "happy", workdir=wd)
    state = json.loads((wd / "run_state.json").read_text(encoding="utf-8"))
    state.pop("report")  # 中斷在最後一個階段：已發布的成果還在
    (wd / "run_state.json").write_text(json.dumps(state), encoding="utf-8")
    capsys.readouterr()
    assert cli.main(["run", str(img), "-w", str(wd)]) == 1
    assert "--resume" in json.loads(capsys.readouterr().out)["message"]
    assert cli.main(["run", str(img), "-w", str(wd), "--resume"]) == 0
    assert "report" not in json.loads(capsys.readouterr().out)["skipped"]
    (wd / "validation_report.json").unlink()  # c2s prepare 換圖後的狀態：驗收報告被刪，等 --resume 接續
    assert cli.main(["run", str(img), "-w", str(wd), "--resume"]) == 0
    assert "validate" not in json.loads(capsys.readouterr().out)["skipped"]


def test_regenerate_backs_up_the_finished_project_first(synth, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    img, wd = synth("synth_a")[0], tmp_path / "w"
    cli.pipeline.run(img, "happy", workdir=wd)
    published = (wd / "spine" / "character.json").read_bytes()
    capsys.readouterr()
    assert cli.main(["run", str(img), "-w", str(wd), "--regenerate"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert "skipped" not in out
    assert (wd / out["backup"] / "spine" / "character.json").read_bytes() == published
    assert (wd / out["backup"] / "run_state.json").exists()
    # 加動作：--resume --regenerate 先備份，沒變的階段照樣跳過
    assert cli.main(["run", str(img), "-w", str(wd), "--resume", "--regenerate", "--motion", "happy,shake"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["skipped"] == ["analyze", "prepare", "rig"] and (wd / out["backup"] / "spine" / "character.json").exists()


def test_regenerate_backup_includes_the_overrides_next_to_the_image(synth, tmp_path, monkeypatch, capsys):
    """重新生成會改圖片旁的 <圖名>.overrides/（撤回採用、改 provenance）：備份要包含它，還原後才和圖層一致。"""
    monkeypatch.chdir(tmp_path)
    src = synth("synth_a")[0]
    img = tmp_path / "art" / src.name
    shutil.copytree(src.parent, img.parent)  # 圖片旁的 overrides 不能寫進共用的合成角色資料夾
    odir = img.with_name(f"{img.stem}.overrides")
    (odir / "generated").mkdir(parents=True)
    (odir / "provenance.json").write_text(json.dumps({"parts": {}}), encoding="utf-8")
    (odir / "generated" / "kept.bin").write_bytes(b"adopted before regenerate")
    wd = tmp_path / "w"
    cli.pipeline.run(img, "happy", workdir=wd)
    capsys.readouterr()
    before = {f.relative_to(odir): f.read_bytes() for f in odir.rglob("*") if f.is_file()}
    assert cli.main(["run", str(img), "-w", str(wd), "--regenerate"]) == 0
    kept = wd / json.loads(capsys.readouterr().out)["backup"] / "_overrides"
    assert {f.relative_to(kept): f.read_bytes() for f in kept.rglob("*") if f.is_file()} == before


def _fake_mesh(monkeypatch):
    """B 線的 character_to_spine.mesh 對外契約：configure(workdir, enabled, target, mode, per_part)、status(workdir)。"""
    import types
    import character_to_spine
    calls = []
    from character_to_spine.mesh import _target
    mod = types.ModuleType("character_to_spine.mesh")
    mod._target = _target  # 舊專案超過上限的目標值照上限
    mod.configure = lambda wd, enabled, target=2000, mode="adaptive", per_part=None: \
        calls.append(("configure", Path(wd), enabled, target, mode, per_part)) or {"status": "ok", "enabled": enabled}
    mod.status = lambda wd: calls.append(("status", Path(wd))) or {"status": "ok", "enabled": False}
    monkeypatch.setitem(sys.modules, "character_to_spine.mesh", mod)
    monkeypatch.setattr(character_to_spine, "mesh", mod, raising=False)
    return calls


def test_mesh_command_passes_settings_through_and_keeps_unchanged_ones(tmp_path, monkeypatch, capsys):
    """spec mesh-attachment／skill-operation-routing：Mesh 調整用 c2s mesh 一條指令；沒給的設定沿用 parts.json 的 mesh。"""
    monkeypatch.chdir(tmp_path)
    wd = tmp_path / "w"
    wd.mkdir()
    (wd / "parts.json").write_text(json.dumps({"mesh": {"enabled": True, "target": 4000, "mode": "uniform",
                                                         "per_part": {"hair_back": {"enabled": True, "density": 2.0}}}}),
                                   encoding="utf-8")
    calls = _fake_mesh(monkeypatch)
    assert cli.main(["mesh", "-w", str(wd), "--on", "--target", "3000", "--mode", "adaptive", "--part", "arm_l=0.5"]) == 0
    assert calls[-1] == ("configure", wd, True, 3000, "adaptive",
                         {"hair_back": {"enabled": True, "density": 2.0}, "arm_l": {"density": 0.5}})  # 只給密度不強制開啟（道具類維持 region）
    assert cli.main(["mesh", "-w", str(wd), "--off"]) == 0
    assert calls[-1] == ("configure", wd, False, 3000, "uniform", {"hair_back": {"enabled": True, "density": 2.0}})  # 存的 4000 超過上限 3000
    assert c2s("mesh", "--mode", "dense", cwd=tmp_path)[0] == 2  # argparse 拒絕
    assert cli.main(["mesh", "-w", str(wd), "--part", "arm_l"]) == 1
    assert "NAME=密度" in capsys.readouterr().err


def test_mesh_status_is_read_only_and_runs_while_another_writer_holds_the_project(tmp_path, monkeypatch, capsys):
    from character_to_spine import project_lock
    monkeypatch.chdir(tmp_path)
    wd = tmp_path / "w"
    wd.mkdir()
    calls = _fake_mesh(monkeypatch)
    capsys.readouterr()
    with project_lock(wd, "另一個寫入者"):
        assert cli.main(["mesh", "status", "-w", str(wd)]) == 0
    assert calls == [("status", wd)] and json.loads(capsys.readouterr().out)["status"] == "ok"


def test_mesh_command_without_the_mesh_module_says_so(tmp_path, monkeypatch, capsys):
    import character_to_spine
    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(sys.modules, "character_to_spine.mesh", None)  # 匯入時 ImportError：等同這個版本沒有 mesh 模組
    monkeypatch.delattr(character_to_spine, "mesh", raising=False)
    for args in (["mesh", "status"], ["mesh", "--on"]):
        assert cli.main([*args, "-w", str(tmp_path / "w")]) == 1
        assert "Mesh" in capsys.readouterr().err


def test_run_status_reflects_layer_purity_defects(synth, tmp_path, monkeypatch, capsys):
    """tasks 2.5：圖層有 foreign／overfill／review 時，c2s run 的整體狀態不是通過，並列出缺陷。"""
    from character_to_spine import quality
    monkeypatch.chdir(tmp_path)
    bad = {"kind": "foreign", "part": "arm_r", "from": "body", "basis": ["ownership"], "px": 120, "bbox": [1, 2, 3, 4]}
    monkeypatch.setattr(quality, "purity", lambda *a, **k: [bad])
    # 沒有純度缺陷時合成角色是 BLOCKED（這台機器沒有 Spine Editor）：純度缺陷要讓它變成 FAIL，不能被 BLOCKED 蓋過
    assert cli.main(["run", str(synth("synth_a")[0]), "-w", str(tmp_path / "w")]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "FAIL" and out["purity"] == [bad]
    assert "foreign" in (tmp_path / "w" / "c2s_error.log").read_text(encoding="utf-8")


def _finished(synth, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    img, wd = synth("synth_a")[0], tmp_path / "w"
    cli.pipeline.run(img, "happy", workdir=wd)
    return img, wd


def test_finished_project_with_outputs_cleared_by_later_edits_is_not_called_interrupted(synth, tmp_path, monkeypatch, capsys):
    """換圖或 High Quality 會清掉 expose/state.json 與品質報告，但 run_state 的九個階段都記過：不是「中斷」。真的缺階段才說中斷。"""
    img, wd = _finished(synth, tmp_path, monkeypatch)
    (wd / "expose" / "state.json").unlink()
    (wd / "quality" / "quality_report.json").unlink()
    capsys.readouterr()
    assert cli.main(["run", str(img), "-w", str(wd)]) == 1
    msg = json.loads(capsys.readouterr().out)["message"]
    assert "中斷" not in msg and "--regenerate" in msg, msg
    state = json.loads((wd / "run_state.json").read_text(encoding="utf-8"))
    state.pop("report")
    (wd / "run_state.json").write_text(json.dumps(state), encoding="utf-8")
    assert cli.main(["run", str(img), "-w", str(wd)]) == 1
    assert "中斷" in json.loads(capsys.readouterr().out)["message"]


def test_project_with_layers_but_no_skeleton_is_protected_and_backed_up(synth, tmp_path, monkeypatch, capsys):
    """S2：還沒輸出骨架但已有圖層成果的專案，不能直接重生；--regenerate 先備份。--resume 不能繞過。"""
    img, wd = _finished(synth, tmp_path, monkeypatch)
    shutil.rmtree(wd / "spine")
    (wd / "run_state.json").unlink()
    layer = next((wd / "layers").glob("*.png"))
    art = layer.read_bytes()
    before = _tree(wd)
    capsys.readouterr()
    for extra in ([], ["--resume"]):
        assert cli.main(["run", str(img), "-w", str(wd), *extra]) == 1, extra
        assert json.loads(capsys.readouterr().out)["status"] == "refused"
        assert _tree(wd) == before, extra
    assert cli.main(["run", str(img), "-w", str(wd), "--regenerate"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert (wd / out["backup"] / "layers" / layer.name).read_bytes() == art


def test_project_with_only_run_state_progress_is_protected(synth, tmp_path, monkeypatch, capsys):
    img, wd = _finished(synth, tmp_path, monkeypatch)
    for name in ("spine", "layers", "metadata.json", "rig.json"):
        shutil.rmtree(wd / name) if (wd / name).is_dir() else (wd / name).unlink()
    capsys.readouterr()
    assert cli.main(["run", str(img), "-w", str(wd)]) == 1
    assert "--resume" in json.loads(capsys.readouterr().out)["message"]


def test_fresh_folder_and_folder_with_only_parts_json_still_run(synth, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    img = synth("synth_a")[0]
    assert cli.main(["run", str(img), "-w", str(tmp_path / "fresh")]) in (0, 1)
    only = tmp_path / "only_parts"
    only.mkdir()
    shutil.copy(img.with_suffix(".parts.json"), only / "parts.json")
    assert cli.main(["run", str(img), "-w", str(only)]) in (0, 1)
    assert (only / "layers").is_dir()
