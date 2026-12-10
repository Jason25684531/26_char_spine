"""scripts/release 的驗收與組裝腳本：純函式行為（不需 Java、不開 Viewer 視窗）。

涵蓋 viewer_evidence、viewer_sync_test、assistant_evidence、assemble、build_assistant。
"""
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
import assemble  # noqa: E402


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
def test_assistant_evidence_happy_stats(tmp_path):
    import json

    import assistant_evidence as ae
    anim = {"bones": {"a": {"rotate": [{"time": 0, "angle": 3}, {"time": 1.2, "angle": -7.5}]},
                      "b": {"translate": [{"time": 2.4, "x": 1}]}}}
    (tmp_path / "c.json").write_text(json.dumps({"animations": {"happy": anim}}), encoding="utf-8")
    assert ae.happy_stats(tmp_path / "c.json") == (7.5, 2.4)


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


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


def test_preview_length_must_match_animation(tmp_path):
    _gif(tmp_path / "a.gif", 4, 250)
    assert assemble.preview_problem(tmp_path / "a.gif", 1.0) == ""
    assert "長度" in assemble.preview_problem(tmp_path / "a.gif", 2.0)


# ---- 組裝：Developer Master 與 PoC 兩個不壓縮的交付資料夾 ----


def _clean_audit(folder):
    return {"findings": [], "files_scanned": 1, "passed": True}


@pytest.fixture
def proj(tmp_path, monkeypatch):
    """最小專案：release commit、同 commit 的建置（Portable 內含 c2s.exe）、回歸、Gate、安全報告、文件與一個角色。"""
    root = tmp_path / "proj"
    out, acc, docs = (root / "output" / assemble.LABEL, root / "docs" / "acceptance" / assemble.LABEL, root / "docs" / assemble.LABEL)
    for rel, text in (("openspec/tasks.md", "- [ ] 1"), ("CHANGELOG.md", "# log"), ("LICENSES.md", "# lic"),
                      ("THIRD_PARTY_NOTICES.md", "notices"), ("packaging/licenses/numpy.txt", "BSD"),
                      ("src/character_to_spine/__init__.py", '"""core"""\n__version__ = "1.5.2.post9"\n')):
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
    _write(root / "output" / "test_runs" / f"{assemble.LABEL}_release_{commit[:7]}.json",
           {"batches": {f"tests/{f}": {"status": "passed", "failed": []} for f in assemble.SAFETY}})
    _write(acc / "gates.json", {"release_status": "PoC Completed", "release_commit": commit[:7], "gates": []})
    _write(acc / "security" / "findings.json", {"findings": [{"id": "S-01", "severity": "High", "status": "fixed"}]})
    _write(acc / "ui" / "acceptance.md", "ui")
    for f in ("ARCHITECTURE.pdf", "ARCHITECTURE_INTERNAL.pdf", "USER_GUIDE.pdf", f"{assemble.LABEL}/Visual-Report.pdf"):
        (root / "docs" / f).parent.mkdir(parents=True, exist_ok=True)
        (root / "docs" / f).write_bytes(b"%PDF-1.4")
    _write(docs / "Visual-Report.md", "# report")
    wd = out / "characters" / "Additional" / "hero"
    _write(wd / "deliver" / "spine" / "character.json", {"animations": {"idle": {"bones": {"b": {"rotate": [{"time": 0}, {"time": 1.0}]}}}}})
    for f in ("parts.json", "rig.json", "animations.json"):
        _write(wd / f, {})
    (wd / "deliver" / "preview").mkdir()
    _gif(wd / "deliver" / "preview" / "idle_python_simulation_preview.gif", 4, 250)
    for name, value in (("ROOT", root), ("OUT", out), ("ACC", acc), ("DOCS", docs), ("EXTRAS", out / "PoC-extras")):
        monkeypatch.setattr(assemble, name, value)
    return commit, out


def _dirs(out):
    return out / assemble.DM_NAME, out / assemble.POC_NAME


def test_assemble_clean_build_puts_app_in_poc_and_nothing_forbidden(proj):
    commit, out = proj
    s = assemble.assemble(commit, out / "characters", audit=_clean_audit)
    dm, poc = _dirs(out)
    assert s["problems"] == [] and s["release_status"] == "PoC Completed"
    assert (poc / "APP" / "Setup.exe").is_file() and next((poc / "APP" / "Portable").rglob("c2s.exe"), None)
    assert (poc / "Skills" / "character-to-spine" / "SKILL.md").is_file()
    assert sorted(p.name for p in (poc / "Documentation").iterdir()) == ["Architecture.pdf", "User-Guide.pdf"]
    for f in ("README.md", "CHANGELOG.md", "THIRD_PARTY_NOTICES.md", "SHA256SUMS.txt", "Licenses/LICENSES.md"):
        assert (poc / f).is_file(), f
    assert "PoC Completed" in (poc / "README.md").read_text(encoding="utf-8")
    assert assemble.poc_scan(poc) == []
    assert not (dm / "APP-Internal").exists()
    for rel in ("Source/openspec/tasks.md", "OpenSpec/tasks.md", "Build/Build-Manifest.json", "Security-Reports/findings.json",
                "Acceptance/ui/acceptance.md", "Documentation/Visual-Report.pdf", "Documentation/source/Visual-Report.md",
                f"Tests/{assemble.LABEL}_release_{commit[:7]}.json", "BUILD_MANIFEST.json", "SHA256SUMS.txt",
                "Characters/Additional/hero/previews/python-simulation/idle_python_simulation_preview.gif"):
        assert (dm / rel).is_file(), rel
    assert "PoC Completed" in (dm / "README.md").read_text(encoding="utf-8")
    for d in (dm, poc):  # 不壓縮；PyInstaller 自帶的 _internal/base_library.zip 例外
        assert [p for p in d.rglob("*.zip") if "_internal" not in p.parts] == []


def test_assemble_waits_while_scanner_holds_freshly_unzipped_portable(proj, monkeypatch):
    """專案資料夾內剛解開的檔案會被掃描約 5 秒，期間改名回 PermissionError；等它放手再改名。"""
    import os
    import time
    commit, out = proj
    real, calls = os.rename, []

    def rename(src, dst):
        calls.append(src)
        if len(calls) <= 2:
            raise PermissionError(5, "存取被拒。", str(src))
        return real(src, dst)
    monkeypatch.setattr(os, "rename", rename)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    assemble.assemble(commit, out / "characters", audit=_clean_audit)
    assert next((_dirs(out)[1] / "APP" / "Portable").rglob("c2s.exe"), None)


def test_assemble_failed_package_audit_keeps_app_out_of_poc(proj):
    commit, out = proj
    s = assemble.assemble(commit, out / "characters",
                               audit=lambda f: {"findings": [{"category": "core_source", "path": "x/hq.py"}], "files_scanned": 3})
    dm, poc = _dirs(out)
    assert not (poc / "APP").exists() and not (poc / "Skills").exists()
    assert s["release_status"] == "PoC RC"
    assert (dm / "APP-Internal" / "APP" / "Setup.exe").is_file()
    reason = (dm / "APP-Internal" / "LIMITATIONS.md").read_text(encoding="utf-8")
    assert "x/hq.py" in reason and "x/hq.py" in (dm / "README.md").read_text(encoding="utf-8")


def test_assemble_unresolved_high_security_finding_keeps_app_out_of_poc(proj):
    commit, out = proj
    _write(assemble.ACC / "security" / "findings.json", {"findings": [{"id": "S-09", "severity": "High", "status": "open"}]})
    assemble.assemble(commit, out / "characters", audit=_clean_audit)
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
def test_assemble_poc_scan_flags_forbidden_content(tmp_path, rel, data):
    (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / rel).write_bytes(data)
    assert [h["path"] for h in assemble.poc_scan(tmp_path)] == [rel]


def test_assemble_forbidden_content_in_staged_skill_keeps_app_and_skill_out_of_poc(proj):
    commit, out = proj
    with zipfile.ZipFile(out / "skill.zip", "a") as z:
        z.writestr("character-to-spine/core/character_to_spine-1.5.2-py3-none-any.whl", "src")
    build = out / "build" / "Build-Manifest.json"
    _write(build, json.loads(build.read_text(encoding="utf-8")) | {"skill": {"file": "skill.zip", "sha256": hashlib.sha256((out / "skill.zip").read_bytes()).hexdigest()}})
    s = assemble.assemble(commit, out / "characters", audit=_clean_audit)
    dm, poc = _dirs(out)
    assert not (poc / "APP").exists() and not (poc / "Skills").exists() and assemble.poc_scan(poc) == []
    assert any(".whl" in p for p in s["problems"]) and ".whl" in (dm / "README.md").read_text(encoding="utf-8")


def test_assemble_stops_when_a_destination_exists(proj):
    commit, out = proj
    dm, poc = _dirs(out)
    _write(poc / "keep.txt", "old")
    with pytest.raises(SystemExit, match="已存在"):
        assemble.assemble(commit, out / "characters", audit=_clean_audit)
    assert not dm.exists() and [p.name for p in poc.iterdir()] == ["keep.txt"]


def test_assemble_reads_the_manifest_written_by_build_assistant(tmp_path, monkeypatch):
    """build_assistant.py 的建置紀錄把產物放在 artifacts 底下、檔名相對 build/；Skill 是 build/skill 下的資料夾。"""
    asm = assemble
    out = tmp_path / assemble.LABEL
    (out / "build" / "skill" / "character-to-spine").mkdir(parents=True)
    (out / "build" / "Build-Manifest.json").write_text(json.dumps(
        {"commit": "c" * 40, "artifacts": {"setup": {"file": "S.exe", "sha256": "x"}, "portable": {"file": "P.zip", "sha256": "y"}}}),
        encoding="utf-8")
    monkeypatch.setattr(asm, "OUT", out)
    m = asm._manifest()
    assert m["setup"] == {"file": "build/S.exe", "sha256": "x"} and m["portable"]["file"] == "build/P.zip"
    assert m["skill"] == {"file": "build/skill/character-to-spine"} and m["commit"] == "c" * 40


def test_assemble_poc_scan_ignores_third_party_build_paths_in_binaries(tmp_path):
    """第三方 DLL 內建它自己建置機的路徑與 PEM 標頭字串，不是我們的開發機路徑或私鑰。"""
    (tmp_path / "Qt6Core.dll").write_bytes(b"\x00C:\\Users\\qt\\work\\qt\\x\x00-----BEGIN PRIVATE KEY-----\x00")
    assert assemble.poc_scan(tmp_path) == []
