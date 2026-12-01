"""scripts/release 的 v1.5.0 驗收腳本：純函式行為（不需 Java、不開 Viewer 視窗）。

涵蓋 baseline、parity、render_compare、migrate、viewer_evidence、viewer_sync_test、assistant_evidence、
qa_matrix、gates_v150、reexport。
"""
import copy
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts" / "release"))
import assemble_v151  # noqa: E402
import baseline  # noqa: E402
import gates_v150  # noqa: E402
import migrate  # noqa: E402
import parity  # noqa: E402
import qa_matrix  # noqa: E402
import reexport  # noqa: E402
import render_compare  # noqa: E402

BONES = ["root", "body"]
SKEL = {"slots": [{"name": "body", "bone": "body", "attachment": "body"}],
        "skins": [{"attachments": {"body": {"body": {"x": 10, "y": 0, "width": 4, "height": 2}}}}]}
IDENT = [0, 0, 1, 0, 0, 1]


def test_baseline_corners_translate_and_rotate():
    moved = baseline.corners(SKEL, [IDENT, [100, 50, 1, 0, 0, 1]], BONES)
    assert moved == [[[108, 49], [112, 49], [112, 51], [108, 51]]]
    # 骨頭轉 90 度：本地 (x, y) → 世界 (-y, x)
    rotated = baseline.corners(SKEL, [IDENT, [0, 0, 0, -1, 1, 0]], BONES)
    assert np.allclose(rotated, [[[1, 8], [1, 12], [-1, 12], [-1, 8]]])


def _samples(frames):
    return {"bones": BONES, "slots": SKEL["slots"],
            "setup": [{"name": b, "parent": None, "x": 0, "y": 0, "rotation": 0, "scaleX": 1, "scaleY": 1} for b in BONES],
            "animations": {"idle": {"duration": 1.0, "times": [0, 0.5, 1.0], "frames": frames}}}


def test_parity_identical_samples_pass_and_offset_fails():
    frames = [[IDENT, [0, y, 1, 0, 0, 1]] for y in (0, 1, 0)]
    old = _samples(frames)
    rows, errs = parity.compare("c", old, copy.deepcopy(old), SKEL, SKEL)
    assert errs == [] and [r["status"] for r in rows] == ["PASS"]

    shifted = copy.deepcopy(old)
    shifted["animations"]["idle"]["frames"][1][1][0] += 1.0  # 中間格 body 偏 1 px（> 0.5 px 門檻）
    rows, errs = parity.compare("c", old, shifted, SKEL, SKEL)
    assert errs == [] and rows[0]["status"] == "FAIL"
    assert rows[0]["pos_px"] == pytest.approx(1.0) and rows[0]["pos_at"] == ("body", 0.5)
    assert rows[0]["corner_px"] == pytest.approx(1.0)


def test_parity_structure_reports_renamed_bone():
    old = _samples([[IDENT, IDENT]])
    new = copy.deepcopy(old)
    new["bones"] = ["root", "torso"]
    assert any("骨頭名稱不同" in e for e in parity.structure(old, new))


def test_render_compare_frame_diff_ratio_over_covered_pixels():
    img = np.full((10, 10, 3), 200, np.uint8)
    alpha = np.zeros((10, 10))
    alpha[:5] = 1  # 50 個像素有畫到
    other = img.copy()
    other[0, 0] = 230  # 差 30 > 24
    other[0, 1] = 210  # 差 10，不算
    peak, ratio, _ = render_compare.frame_diff(img, alpha, other, alpha)
    assert peak == 30 and ratio == pytest.approx(1 / 50)
    assert ratio > render_compare.RATIO
    assert render_compare.frame_diff(img, alpha, img, alpha)[:2] == (0, 0.0)


def test_migrate_hashes_detect_changed_source(tmp_path):
    (tmp_path / "layers").mkdir()
    (tmp_path / "parts.json").write_text("{}", encoding="utf-8")
    (tmp_path / "layers" / "a.png").write_bytes(b"one")
    (tmp_path / "spine").mkdir()
    (tmp_path / "spine" / "character.json").write_text("{}", encoding="utf-8")  # 輸出物，不在核對範圍
    before = migrate.hashes(tmp_path)
    assert set(before) == {"parts.json", "layers/a.png"}

    (tmp_path / "spine" / "character.json").write_text('{"x": 1}', encoding="utf-8")
    assert migrate.hashes(tmp_path) == before
    (tmp_path / "layers" / "a.png").write_bytes(b"two")
    after = migrate.hashes(tmp_path)
    assert [k for k in before if before[k] != after[k]] == ["layers/a.png"]


@pytest.mark.skipif(sys.platform != "win32", reason="viewer_evidence 載入 user32")
def test_viewer_evidence_white_block_and_checks():
    import viewer_evidence as ve

    def frame(dx, white=0):
        f = np.full((100, 100, 3), 128, np.uint8)
        f[10:30, 10 + dx:30 + dx] = 0
        if white:
            f[50:50 + white, 50:50 + white] = 255
        return f

    assert ve.white_block(frame(0, 32)) and not ve.white_block(frame(0, 31))
    ok, stats = ve.checks([frame(dx) for dx in (0, 10, 20)], alive=True, expect=1.0)
    ok.pop("period_matches")  # 三格不足以量週期；週期判定由真實擷取驗證
    assert ok == {"non_empty": True, "no_white_block": True, "moving": True, "process_alive": True}
    assert stats["frames"] == 3
    bad, _ = ve.checks([frame(0, 40)] * 3, alive=False, expect=1.0)
    bad.pop("period_matches")
    assert bad == {"non_empty": True, "no_white_block": False, "moving": False, "process_alive": False}


@pytest.mark.skipif(sys.platform != "win32", reason="viewer_sync_test 經 viewer_evidence 載入 user32")
def test_viewer_sync_test_measurements():
    import viewer_sync_test as vst

    def frame(size, mark=False):
        f = np.full((100, 100, 3), 128, np.uint8)
        f[10:10 + size, 10:10 + size] = vst.MARK if mark else 0
        return f

    assert vst.marker_count([frame(5), frame(4, mark=True)]) == 16  # 只看最後一格
    assert vst.marker_count([frame(4, mark=True), frame(5)]) == 0
    assert vst.envelope([frame(10), frame(20)]) > vst.envelope([frame(10), frame(10)])

    anims = {"idle": {"bones": {"body": {"rotate": [{"time": 0.5, "value": 10, "curve": [0.1, 2, 0.2, 4]}],
                                         "scale": [{"time": 1.0, "x": 1.1, "y": 1.1}]}}}}
    vst.scale_anim(anims, "idle", amp=2, slow=3)
    rot, scale = anims["idle"]["bones"]["body"]["rotate"][0], anims["idle"]["bones"]["body"]["scale"][0]
    assert rot["time"] == 1.5 and rot["value"] == 20
    assert rot["curve"] == pytest.approx([0.3, 4, 0.6, 8])
    assert scale == {"time": 3.0, "x": 1.1, "y": 1.1}  # 縮放不放大幅度


@pytest.mark.skipif(sys.platform != "win32", reason="assistant_evidence 經 viewer_evidence 載入 user32")
def test_assistant_evidence_stats_and_consistency(tmp_path):
    import hashlib
    import json

    import assistant_evidence as ae
    anim = {"bones": {"a": {"rotate": [{"time": 0, "angle": 3}, {"time": 1.2, "angle": -7.5}]},
                      "b": {"translate": [{"time": 2.4, "x": 1}]}}}
    (tmp_path / "c.json").write_text(json.dumps({"animations": {"happy": anim}}), encoding="utf-8")
    assert ae.happy_stats(tmp_path / "c.json") == (7.5, 2.4)
    spine = tmp_path / "wd" / "spine"
    spine.mkdir(parents=True)
    files = {}
    for name in ("character.json", "character.atlas", "character.png"):
        (spine / name).write_bytes(name.encode())
        files[name] = hashlib.sha256(name.encode()).hexdigest()
    (spine / "viewer_state.json").write_text(json.dumps({"published": {"files": files}}), encoding="utf-8")
    assert ae.published_consistent(tmp_path / "wd")
    (spine / "character.png").write_bytes(b"changed")
    assert not ae.published_consistent(tmp_path / "wd")
    f = np.zeros((4, 4, 3), np.uint8)
    f[0, :2] = (250, 5, 250)
    assert ae.color_px(f, (255, 0, 255)) == 2


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


def test_qa_matrix_builds_four_layers_and_marks_known_visual_fail(tmp_path):
    d, chars = tmp_path / "acc", tmp_path / "chars"
    assert qa_matrix.review_verdicts(d / "visual_review_A.md") == {}
    _write(d / "parity.json", {"rows": [{"character": "c1", "animation": "idle", "status": "PASS", "pos_px": 0.1},
                                        {"character": "03_cyber_gambler", "animation": "happy", "status": "PASS"}]})
    _write(d / "viewer" / "evidence.json", {"segments": [{"character": "c1", "animation": "idle", "status": "PASS", "pid": 7,
                                                          "checks": {"period_matches": True}, "metrics": {"period_s": 1.0}}]})
    _write(d / "migration_summary.json", {"characters": {"c1": {"status": "PASS", "spine": "3.8.99"}}})
    _write(chars / "c1" / "validation_report.json", {"checks": [{"check": k, "status": "PASS"} for k in qa_matrix.STRUCT],
                                                      "animations": {"idle": {"status": "PASS"}}})
    _write(d / "visual_review_A.md", "| 角色 | 動畫 | 判定 |\n|---|---|---|\n| c1_ | idle | 通過 |\n")
    assert qa_matrix.review_verdicts(d / "visual_review_A.md") == {("c1", "idle"): "通過"}  # 審查表的尾端底線不算

    result = qa_matrix.build(d, chars)
    rows = {(r["character"], r["animation"]): r["layers"] for r in result["matrix"]}
    c1 = rows[("c1", "idle")]
    assert [c1[L]["status"] for L in qa_matrix.LAYERS] == ["PASS", "PASS", "NOT_TESTED", "PASS"]
    assert c1["Visual"]["auto"] == "NOT_TESTED" and c1["Visual"]["rc_review"] == {"A": "通過", "B": "未列出"}
    known = rows[("03_cyber_gambler", "happy")]
    assert known["Technical"]["status"] == "NOT_TESTED"  # 沒有 validation_report 不推定 PASS
    assert known["Visual"]["status"] == "FAIL" and "既有" in known["Visual"]["note"]
    assert result["segments"] == 2 and result["totals"]["Visual"] == {"NOT_TESTED": 1, "FAIL": 1}


def test_gates_v150_zero_new_regression_ignores_only_known_visual_fail(tmp_path, monkeypatch):
    monkeypatch.setattr(gates_v150, "ROOT", tmp_path)
    monkeypatch.setattr(gates_v150, "DELIV_ZIP", tmp_path / "none.zip")
    for name in ("check_pytest", "check_package", "check_openspec"):
        monkeypatch.setattr(gates_v150, name, lambda *a: ("PASS", "stub"))
    d = tmp_path / gates_v150.D
    _write(d / "parity.json", {"status": "PASS", "rows": [{"status": "PASS", "pos_px": 0.1, "rot_deg": 0.01, "scale": 0.001,
                                                            "corner_px": 0.2}]})
    _write(d / "render_compare" / "render_compare.json", {"status": "PASS", "rows": [{"status": "PASS", "diff_ratio": 0.0005}]})
    _write(d / "baseline_verify.txt", "PASS")
    _write(d / "migration_summary.json", {"status": "PASS"})
    known = {"character": "03_cyber_gambler", "animation": "happy", "layers": {"Visual": {"status": "FAIL"}}}
    _write(d / "qa_matrix.json", {"matrix": [known]})

    gates = gates_v150.compute("run")
    assert gates["parity"]["note"].startswith("1 段，1 PASS")
    assert gates["zero_new_regression"]["status"] == "PASS" and "新增 FAIL 0 格" in gates["zero_new_regression"]["note"]
    assert gates["hot_reload"]["status"] == "NOT_TESTED" and gates["viewer_playback"]["note"] == "沒有結果"

    new = {"character": "c1", "animation": "idle", "layers": {"Animation": {"status": "FAIL"}}}
    _write(d / "qa_matrix.json", {"matrix": [known, new]})
    gates = gates_v150.compute("run")
    assert gates["zero_new_regression"]["status"] == "FAIL" and "c1/idle/Animation" in gates["zero_new_regression"]["note"]


def test_reexport_images_hashes_only_spine_pngs(tmp_path):
    images = tmp_path / "spine" / "images"
    images.mkdir(parents=True)
    (images / "a.png").write_bytes(b"a")
    (images / "notes.txt").write_bytes(b"x")
    assert reexport.images(tmp_path) == {"a.png": hashlib.sha256(b"a").hexdigest()}
    before = reexport.images(tmp_path)
    (images / "a.png").write_bytes(b"b")
    assert reexport.images(tmp_path) != before


# v1.5.1 安裝包實際收錄的 Qt 檔（_internal/PySide6/ 之下）與第三方套件的頂層模組
QT_BUNDLE = ["Qt6Core.dll", "Qt6Gui.dll", "Qt6Widgets.dll", "Qt6Network.dll", "Qt6Svg.dll", "opengl32sw.dll",
             *(f"plugins/platforms/{n}.dll" for n in ("qwindows", "qdirect2d", "qminimal", "qoffscreen")),
             "plugins/styles/qmodernwindowsstyle.dll", "plugins/iconengines/qsvgicon.dll",
             *(f"plugins/imageformats/{n}.dll" for n in ("qgif", "qicns", "qico", "qjpeg", "qsvg", "qtga", "qtiff",
                                                          "qwbmp", "qwebp")),
             "plugins/generic/qtuiotouchplugin.dll", "plugins/networkinformation/qnetworklistmanager.dll",
             *(f"plugins/tls/{n}.dll" for n in ("qcertonlybackend", "qopensslbackend", "qschannelbackend"))]
BUNDLED_MODULES = ["PySide6", "shiboken6", "numpy", "cv2", "PIL", "typing_extensions"]


def test_collect_licenses_covers_bundled_qt_and_lists_every_package(tmp_path):
    """v1.5.1 漏了 Qt DLL 內含第三方元件的授權、LICENSES.md 漏列 typing_extensions：兩種缺漏都會進 missing（建置失敗）。"""
    import build_assistant
    internal = tmp_path / "_internal"
    for rel in [f"PySide6/{q}" for q in QT_BUNDLE] + BUNDLED_MODULES:
        (internal / rel).parent.mkdir(parents=True, exist_ok=True)
        (internal / rel).touch()
    assert build_assistant.collect_licenses(tmp_path)["missing"] == []
    notices = tmp_path / "licenses" / "Qt-third-party"
    manifest = json.loads((notices / "components.json").read_text(encoding="utf-8"))
    for f in (f for c in manifest["components"] for f in c["files"]):  # 授權全文是收集時的原樣位元組
        assert hashlib.sha256((notices / f["path"]).read_bytes()).hexdigest() == f["sha256"], f["path"]
    (internal / "PySide6" / "plugins" / "imageformats" / "qnew.dll").touch()
    assert any("qnew.dll" in m for m in build_assistant.collect_licenses(tmp_path)["missing"])


def _gif(path, frames, ms):
    imgs = [Image.new("RGBA", (8, 8), (40 * i, 0, 0, 255)) for i in range(frames)]
    imgs[0].save(path, save_all=True, append_images=imgs[1:], duration=ms, loop=0)


@pytest.fixture
def ha(tmp_path, monkeypatch):
    """human-acceptance 版面的最小專案：release commit（含 openspec/）、同 commit 的建置、整輪回歸、gates.json 與一個角色。"""
    root = tmp_path / "proj"
    out151, acc = root / "output" / "v1.5.1", root / "docs" / "acceptance" / "v1.5.1_final"
    for rel, text in (("openspec/tasks.md", "- [ ] 1"), ("CHANGELOG.md", "# log"), ("LICENSES.md", "# lic")):
        _write(root / rel, text)

    def git(*a):
        return subprocess.run(["git", "-C", str(root), *a], check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q")
    git("add", ".")
    git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "release")
    commit = git("rev-parse", "HEAD")
    out151.mkdir(parents=True)
    (out151 / "Setup.exe").write_bytes(b"setup")
    with zipfile.ZipFile(out151 / "Portable.zip", "w") as z:
        z.writestr("Character-to-Spine-Assistant/app.exe", "exe")
    with zipfile.ZipFile(out151 / "skill.zip", "w") as z:
        z.writestr("character-to-spine/SKILL.md", "skill")
    _write(out151 / "assistant_build.json", {"commit": commit} | {
        k: {"file": f, "sha256": hashlib.sha256((out151 / f).read_bytes()).hexdigest()}
        for k, f in (("setup", "Setup.exe"), ("portable", "Portable.zip"), ("skill", "skill.zip"))})
    _write(root / "output" / "test_runs" / f"v1.5.1_release_{commit[:7]}.json",
           {"batches": {f"tests/{f}": {"status": "passed", "failed": []} for f in assemble_v151.SAFETY}})
    _write(acc / "gates.json", {"version": "1.5.1", "date": "2026-12-01", "release_status": "Human Acceptance RC", "note": "n",
                                "release_commit": commit[:7], "gates": [{"id": "G1", "name": "g", "status": "PASS", "detail": "", "evidence": ""}]})
    _write(acc / "RELEASE_GATE_notes.md", "notes")
    _write(acc / "README_release.md", "readme")
    wd = out151 / "characters" / "Interview" / "hero"
    _write(wd / "deliver" / "spine" / "character.json", {"animations": {
        "idle": {"bones": {"b": {"rotate": [{"time": 0}, {"time": 1.0}]}}}, "happy": {"bones": {"b": {"rotate": [{"time": 1.0}]}}}}})
    _write(wd / "deliver" / "spine" / "character.atlas", "character.png")
    Image.new("RGBA", (4, 4)).save(wd / "deliver" / "spine" / "character.png")
    for f in ("parts.json", "rig.json", "animations.json"):
        _write(wd / f, {})
    (wd / "deliver" / "preview").mkdir()
    _gif(wd / "deliver" / "preview" / "idle_python_simulation_preview.gif", 4, 250)
    Image.new("RGBA", (8, 8), "red").save(wd / "deliver" / "preview" / "happy_python_simulation_preview.gif", format="PNG")
    for name, value in (("ROOT", root), ("OUT151", out151), ("ACC", acc), ("STALE", [])):
        monkeypatch.setattr(assemble_v151, name, value)
    return commit, out151 / assemble_v151.HA_NAME


def test_human_acceptance_layout_is_unzipped_and_rejects_renamed_png(ha):
    commit, out = ha
    assemble_v151.human_acceptance(commit, out)
    assert not list(out.rglob("*.zip"))
    assert (out / "APP" / "Setup.exe").read_bytes() == b"setup" and (out / "APP" / "Portable" / "app.exe").is_file()
    assert (out / "Skills" / "character-to-spine" / "SKILL.md").is_file()
    assert (out / "Source" / "openspec" / "tasks.md").is_file() and (out / "Source" / "COMMIT.txt").read_text().strip() == commit
    for f in ("README.md", "RELEASE_GATE.md", "ACCEPTANCE_REPORT.md", "CHANGELOG.md", "LICENSES.md"):
        assert (out / f).is_file(), f
    assert commit[:7] in (out / "RELEASE_GATE.md").read_text(encoding="utf-8")
    sim = out / "Characters" / "Interview" / "hero" / "previews" / "python-simulation"
    assert [p.name for p in sim.iterdir()] == ["idle_python_simulation_preview.gif"]
    report = (out / "ACCEPTANCE_REPORT.md").read_text(encoding="utf-8")
    assert "happy_python_simulation_preview.gif：實際格式 PNG" in report
    assert "拆圖爆炸圖" in report and "官方 Viewer 擷取" in report and "Unseen-Test" in report  # 缺的照實列出
    sums = dict(reversed(line.split("  ", 1)) for line in (out / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines())
    files = {p.relative_to(out).as_posix(): p for p in out.rglob("*") if p.is_file() and p.name != "SHA256SUMS.txt"}
    assert set(sums) == set(files) and all(hashlib.sha256(files[k].read_bytes()).hexdigest() == v for k, v in sums.items())


def test_preview_length_must_match_animation(tmp_path):
    _gif(tmp_path / "a.gif", 4, 250)
    assert assemble_v151.preview_problem(tmp_path / "a.gif", 1.0) == ""
    assert "長度" in assemble_v151.preview_problem(tmp_path / "a.gif", 2.0)


def test_human_acceptance_stops_without_app_when_data_safety_test_failed(ha):
    commit, out = ha
    run = assemble_v151.ROOT / "output" / "test_runs" / f"v1.5.1_release_{commit[:7]}.json"
    state = json.loads(run.read_text(encoding="utf-8"))
    state["batches"]["tests/test_resume.py"] = {"status": "failed", "failed": ["tests/test_resume.py::test_x"]}
    _write(run, state)
    with pytest.raises(SystemExit, match="test_resume"):
        assemble_v151.human_acceptance(commit, out)
    assert not out.exists()


def test_human_acceptance_stops_when_build_is_from_another_commit(ha):
    commit, out = ha
    build = assemble_v151.OUT151 / "assistant_build.json"
    _write(build, json.loads(build.read_text(encoding="utf-8")) | {"commit": "0" * 40})
    with pytest.raises(SystemExit, match="建置 commit"):
        assemble_v151.human_acceptance(commit, out)
    assert not out.exists()


def test_human_acceptance_never_overwrites_existing_folder(ha):
    commit, out = ha
    _write(out / "keep.txt", "old")
    with pytest.raises(SystemExit, match="已存在"):
        assemble_v151.human_acceptance(commit, out)
    assert [p.name for p in out.iterdir()] == ["keep.txt"] and (out / "keep.txt").read_text(encoding="utf-8") == "old"


# ---- v1.5.2：Developer Master 與 PoC 兩個不壓縮的交付資料夾（tasks 10.1a） ----
import assemble_v152  # noqa: E402


def _clean_audit(folder):
    return {"findings": [], "files_scanned": 1, "passed": True}


@pytest.fixture
def v152(tmp_path, monkeypatch):
    """最小專案：release commit、同 commit 的建置（Portable 內含 c2s.exe）、回歸、Gate、安全報告、文件與一個角色。"""
    root = tmp_path / "proj"
    out, acc, docs = root / "output" / "v1.5.2", root / "docs" / "acceptance" / "v1.5.2", root / "docs" / "v1.5.2"
    for rel, text in (("openspec/tasks.md", "- [ ] 1"), ("CHANGELOG.md", "# log"), ("LICENSES.md", "# lic"),
                      ("THIRD_PARTY_NOTICES.md", "notices"), ("packaging/licenses/numpy.txt", "BSD")):
        _write(root / rel, text)

    def git(*a):
        return subprocess.run(["git", "-C", str(root), *a], check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q")
    git("add", ".")
    git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "release")
    commit = git("rev-parse", "HEAD")
    out.mkdir(parents=True)
    (out / "Setup.exe").write_bytes(b"setup")
    with zipfile.ZipFile(out / "Portable.zip", "w") as z:
        z.writestr("Character-to-Spine/c2s.exe", "exe")
        z.writestr("Character-to-Spine/_internal/base_library.zip", "pyinstaller runtime")
    with zipfile.ZipFile(out / "skill.zip", "w") as z:
        z.writestr("character-to-spine/SKILL.md", "skill")
    _write(out / "build" / "Build-Manifest.json", {"commit": commit} | {
        k: {"file": f, "sha256": hashlib.sha256((out / f).read_bytes()).hexdigest()}
        for k, f in (("setup", "Setup.exe"), ("portable", "Portable.zip"), ("skill", "skill.zip"))})
    _write(root / "output" / "test_runs" / f"v1.5.2_release_{commit[:7]}.json",
           {"batches": {f"tests/{f}": {"status": "passed", "failed": []} for f in assemble_v151.SAFETY}})
    _write(acc / "gates.json", {"release_status": "PoC Completed", "release_commit": commit[:7], "gates": []})
    _write(acc / "security" / "findings.json", {"findings": [{"id": "S-01", "severity": "High", "status": "fixed"}]})
    _write(acc / "ui" / "acceptance.md", "ui")
    for n in assemble_v152.DOCS_PDF:
        (docs / f"{n}.pdf").parent.mkdir(parents=True, exist_ok=True)
        (docs / f"{n}.pdf").write_bytes(b"%PDF-1.4")
    _write(docs / "Architecture.md", "# arch")
    wd = out / "characters" / "Additional" / "hero"
    _write(wd / "deliver" / "spine" / "character.json", {"animations": {"idle": {"bones": {"b": {"rotate": [{"time": 0}, {"time": 1.0}]}}}}})
    for f in ("parts.json", "rig.json", "animations.json"):
        _write(wd / f, {})
    (wd / "deliver" / "preview").mkdir()
    _gif(wd / "deliver" / "preview" / "idle_python_simulation_preview.gif", 4, 250)
    for mod in (assemble_v151, assemble_v152):
        monkeypatch.setattr(mod, "ROOT", root)
    for name, value in (("OUT", out), ("ACC", acc), ("DOCS", docs)):
        monkeypatch.setattr(assemble_v152, name, value)
    return commit, out


def _dirs(out):
    return out / assemble_v152.DM_NAME, out / assemble_v152.POC_NAME


def test_v152_clean_build_puts_app_in_poc_and_nothing_forbidden(v152):
    commit, out = v152
    s = assemble_v152.assemble(commit, out / "characters", audit=_clean_audit)
    dm, poc = _dirs(out)
    assert s["problems"] == [] and s["release_status"] == "PoC Completed"
    assert (poc / "APP" / "Setup.exe").is_file() and next((poc / "APP" / "Portable").rglob("c2s.exe"), None)
    assert (poc / "Skills" / "character-to-spine" / "SKILL.md").is_file()
    assert sorted(p.name for p in (poc / "Documentation").iterdir()) == ["Architecture.pdf", "User-Guide.pdf"]
    for f in ("README.md", "CHANGELOG.md", "THIRD_PARTY_NOTICES.md", "SHA256SUMS.txt", "Licenses/LICENSES.md"):
        assert (poc / f).is_file(), f
    assert "PoC Completed" in (poc / "README.md").read_text(encoding="utf-8")
    assert assemble_v152.poc_scan(poc) == []
    assert not (dm / "APP-Internal").exists()
    for rel in ("Source/openspec/tasks.md", "OpenSpec/tasks.md", "Build/Build-Manifest.json", "Security-Reports/findings.json",
                "Acceptance/ui/acceptance.md", "Documentation/Visual-Report.pdf", "Documentation/source/Architecture.md",
                f"Tests/v1.5.2_release_{commit[:7]}.json", "Build-Manifest.json", "SHA256SUMS.txt",
                "Characters/Additional/hero/previews/python-simulation/idle_python_simulation_preview.gif"):
        assert (dm / rel).is_file(), rel
    assert "PoC Completed" in (dm / "README.md").read_text(encoding="utf-8")
    for d in (dm, poc):  # 不壓縮；PyInstaller 自帶的 _internal/base_library.zip 例外
        assert [p for p in d.rglob("*.zip") if "_internal" not in p.parts] == []


def test_v152_failed_package_audit_keeps_app_out_of_poc(v152):
    commit, out = v152
    s = assemble_v152.assemble(commit, out / "characters",
                               audit=lambda f: {"findings": [{"category": "core_source", "path": "x/hq.py"}], "files_scanned": 3})
    dm, poc = _dirs(out)
    assert not (poc / "APP").exists() and not (poc / "Skills").exists()
    assert s["release_status"] == "PoC RC"
    assert (dm / "APP-Internal" / "APP" / "Setup.exe").is_file()
    reason = (dm / "APP-Internal" / "LIMITATIONS.md").read_text(encoding="utf-8")
    assert "x/hq.py" in reason and "x/hq.py" in (dm / "README.md").read_text(encoding="utf-8")


def test_v152_unresolved_high_security_finding_keeps_app_out_of_poc(v152):
    commit, out = v152
    _write(assemble_v152.ACC / "security" / "findings.json", {"findings": [{"id": "S-09", "severity": "High", "status": "open"}]})
    assemble_v152.assemble(commit, out / "characters", audit=_clean_audit)
    dm, poc = _dirs(out)
    assert not (poc / "APP").exists() and "S-09" in (dm / "README.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("rel,data", [
    ("APP/Portable/_internal/character_to_spine/hq.py", b"x"),
    ("Skills/character-to-spine/core/character_to_spine-1.5.2-py3-none-any.whl", b"x"),
    ("Samples/\u4eba\u7269 \u62f7\u8d1d.png", b"x"),
    ("Documentation/RELEASE_GATE.md", b"x"),
    ("Documentation/key.txt", b"-----BEGIN PRIVATE KEY-----\nabc"),
    ("README.md", b"see C:\\Users\\someone\\proj"),
])
def test_v152_poc_scan_flags_forbidden_content(tmp_path, rel, data):
    (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / rel).write_bytes(data)
    assert [h["path"] for h in assemble_v152.poc_scan(tmp_path)] == [rel]


def test_v152_forbidden_content_in_staged_skill_keeps_app_and_skill_out_of_poc(v152):
    commit, out = v152
    with zipfile.ZipFile(out / "skill.zip", "a") as z:
        z.writestr("character-to-spine/core/character_to_spine-1.5.2-py3-none-any.whl", "src")
    build = out / "build" / "Build-Manifest.json"
    _write(build, json.loads(build.read_text(encoding="utf-8")) | {"skill": {"file": "skill.zip", "sha256": hashlib.sha256((out / "skill.zip").read_bytes()).hexdigest()}})
    s = assemble_v152.assemble(commit, out / "characters", audit=_clean_audit)
    dm, poc = _dirs(out)
    assert not (poc / "APP").exists() and not (poc / "Skills").exists() and assemble_v152.poc_scan(poc) == []
    assert any(".whl" in p for p in s["problems"]) and ".whl" in (dm / "README.md").read_text(encoding="utf-8")


def test_v152_stops_when_a_destination_exists(v152):
    commit, out = v152
    dm, poc = _dirs(out)
    _write(poc / "keep.txt", "old")
    with pytest.raises(SystemExit, match="已存在"):
        assemble_v152.assemble(commit, out / "characters", audit=_clean_audit)
    assert not dm.exists() and [p.name for p in poc.iterdir()] == ["keep.txt"]


def test_v152_reads_the_manifest_written_by_build_assistant(tmp_path, monkeypatch):
    """build_assistant.py 的建置紀錄把產物放在 artifacts 底下、檔名相對 build/；Skill 是 build/skill 下的資料夾。"""
    asm = assemble_v152
    out = tmp_path / "v1.5.2"
    (out / "build" / "skill" / "character-to-spine").mkdir(parents=True)
    (out / "build" / "Build-Manifest.json").write_text(json.dumps(
        {"commit": "c" * 40, "artifacts": {"setup": {"file": "S.exe", "sha256": "x"}, "portable": {"file": "P.zip", "sha256": "y"}}}),
        encoding="utf-8")
    monkeypatch.setattr(asm, "OUT", out)
    m = asm._manifest()
    assert m["setup"] == {"file": "build/S.exe", "sha256": "x"} and m["portable"]["file"] == "build/P.zip"
    assert m["skill"] == {"file": "build/skill/character-to-spine"} and m["commit"] == "c" * 40


def test_v152_poc_scan_ignores_third_party_build_paths_in_binaries(tmp_path):
    """第三方 DLL 內建它自己建置機的路徑與 PEM 標頭字串，不是我們的開發機路徑或私鑰。"""
    (tmp_path / "Qt6Core.dll").write_bytes(b"\x00C:\\Users\\qt\\work\\qt\\x\x00-----BEGIN PRIVATE KEY-----\x00")
    assert assemble_v152.poc_scan(tmp_path) == []
