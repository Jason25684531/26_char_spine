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
