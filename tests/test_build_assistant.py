import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "release"))
import build_assistant as ba  # noqa: E402


@pytest.fixture
def onedir(tmp_path):
    d = tmp_path / "Character-to-Spine-Assistant"
    (d / "_internal" / "character_to_spine" / "tools").mkdir(parents=True)
    (d / "_internal" / "character_to_spine" / "tools" / "spine38-sampler.jar").write_bytes(b"PK")
    (d / "_internal" / "skill" / "references").mkdir(parents=True)
    (d / "_internal" / "skill" / "references" / "parts-format.md").write_text("# parts.json", encoding="utf-8")
    (d / "_internal" / "Qt6Core.dll").write_bytes(b"MZ built at D:\\a\\qt\\src")
    return d


def test_clean_onedir_passes(onedir):
    assert ba.scan_onedir(onedir) == []


@pytest.mark.parametrize("rel, content, expect", [
    ("_internal/skeletonViewer-3.8.99.jar", b"PK", "jar"),
    ("_internal/runtime/bin/java.exe", b"MZ", "Java"),
    ("_internal/runtime/bin/server/jvm.dll", b"MZ", "Java"),
    ("_internal/models/migan.safetensors", b"x", "權重"),
    ("_internal/models/migan.onnx", b"x", "權重"),
    ("_internal/skill/notes.md", "見 C:\\Users\\someone\\proj".encode(), "絕對路徑"),
    ("_internal/config.json", b'{"key": "sk-proj-abcdefghijklmnopqrstuvwxyz"}', "金鑰"),
])
def test_forbidden_content_is_blocked(onedir, rel, content, expect):
    f = onedir / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(content)
    problems = ba.scan_onedir(onedir)
    assert len(problems) == 1 and expect in problems[0] and Path(rel).name in problems[0]


def test_build_machine_path_inside_binary_is_blocked(onedir):
    (onedir / "_internal" / "mod.pyd").write_bytes(b"MZ" + "C:\\BuildBox\\proj".encode("utf-16-le"))
    assert ba.scan_onedir(onedir, extra_paths=["C:\\BuildBox"]) == ["_internal/mod.pyd 含有開發機的絕對路徑"]


def test_version_comes_from_core_package():
    import character_to_spine
    assert ba.version() == character_to_spine.__version__


def test_missing_iscc_reports_blocked(tmp_path, monkeypatch):
    monkeypatch.setattr(ba, "iscc_path", lambda: None)
    status, reason = ba.build_setup(tmp_path, tmp_path, ba.version())
    assert status == "BLOCKED" and "ISCC" in reason


def test_licenses_are_collected_from_the_build_environment(onedir):
    """spec release-v151「授權文件」：安裝後的資料夾有 LGPLv3 全文與各第三方元件的授權檔。"""
    for pkg in ("PySide6", "shiboken6", "numpy", "cv2", "PIL"):
        (onedir / "_internal" / pkg).mkdir(exist_ok=True)
    result = ba.collect_licenses(onedir)
    lic = onedir / "licenses"
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in (lic / "LGPL-3.0.txt").read_text(encoding="utf-8")
    assert "GNU GENERAL PUBLIC LICENSE" in (lic / "GPL-3.0.txt").read_text(encoding="utf-8")
    assert (lic / "Python-LICENSE.txt").is_file() and (lic / "LICENSES.md").is_file() and (lic / "INDEX.txt").is_file()
    names = {r["name"].lower() for r in result["components"]}
    assert {"pyside6_essentials", "shiboken6", "numpy", "opencv-python", "pillow", "pyinstaller"} <= names
    assert all(r["files"] for r in result["components"]), result["missing"]
    assert all((lic / f).is_file() for r in result["components"] for f in r["files"])
    assert ba.scan_onedir(onedir) == []


def test_manifest_records_commit_tools_and_protection(tmp_path):
    report = {"portable": {"file": "p.zip", "sha256": "a" * 64}, "setup": {"status": "BLOCKED"}}
    m = ba.write_manifest(tmp_path, ba.version(), "cython", report)
    assert m["core_protection"] == "cython" and m["version"] == ba.version()
    assert "python" in m["tools"] and "unsigned" in m["code_signing"]
    assert m["artifacts"]["portable"]["sha256"] == "a" * 64 and "setup" not in m["artifacts"]
    saved = json.loads((tmp_path / "Build-Manifest.json").read_text(encoding="utf-8"))
    assert saved["core_protection"] == "cython"


def test_components_list_written_from_build_environment(tmp_path):
    rows = [{"name": "numpy", "version": "2.5.5", "license": "BSD-3-Clause", "files": ["numpy-2.5.5/LICENSE"]}]
    ba.write_components(rows, tmp_path, ba.version())
    data = json.loads((tmp_path / "third_party_components.json").read_text(encoding="utf-8"))
    assert data["components"][0]["name"] == "numpy"
    assert "numpy" in (tmp_path / "third_party_components.md").read_text(encoding="utf-8")


def test_packaged_app_starts_children_without_a_console_window(monkeypatch):
    """稽核 #4：視窗程式的每個子程式都加上 CREATE_NO_WINDOW（不實際開程式，桌面上不會出現任何視窗）。"""
    import runpy
    import subprocess
    import types
    seen = []

    def fake_init(self, *args, creationflags=0, **kwargs):
        self._child_created = False
        seen.append(creationflags)
    monkeypatch.setattr(subprocess.Popen, "__init__", fake_init)
    app = types.ModuleType("character_to_spine_assistant.app")
    app.main = lambda: [subprocess.Popen(["java", "-version"]), subprocess.Popen(["git"], creationflags=0x200)] and 0
    monkeypatch.setitem(sys.modules, "character_to_spine_assistant.app", app)
    with pytest.raises(SystemExit):
        runpy.run_path(str(ba.ROOT / "packaging" / "launch.py"))
    no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    assert sys.platform != "win32" or seen == [no_window, no_window | 0x200]
