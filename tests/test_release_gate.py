"""發佈關卡：沒有證據不能是 PASS；有任何一關不是 PASS 就是候選版本。"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]


def run(tmp_path, gates):
    g = tmp_path / "gates.json"
    g.write_text(json.dumps(gates), encoding="utf-8")
    out = tmp_path / "gate.md"
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "release" / "release_gate.py"), "--gates", str(g), "--out", str(out)],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r, out.read_text(encoding="utf-8")


def row(md, title):
    return next(line for line in md.splitlines() if title in line)


def test_pass_without_evidence_is_downgraded(tmp_path):
    r, md = run(tmp_path, {"one_command": {"status": "PASS", "evidence": ["docs/no_such_file.log"], "note": "說跑過了"}})
    assert r.returncode == 3 and "候選版本" in md
    assert "**NOT_TESTED**" in row(md, "Codex 一條指令完整執行") and "no_such_file" in row(md, "Codex 一條指令完整執行")


def test_unrecorded_gate_is_not_tested_and_blocked_is_kept(tmp_path):
    r, md = run(tmp_path, {"spine_native": {"status": "BLOCKED", "evidence": [], "note": "沒有完整版授權"}})
    assert "**BLOCKED**" in row(md, "原生 .spine") and "**NOT_TESTED**" in row(md, "AI 自主修正")
    assert r.returncode == 3


def test_package_without_license_or_with_weights_fails(tmp_path):
    import zipfile
    sys.path.insert(0, str(ROOT / "scripts" / "release"))
    import release_gate
    z = tmp_path / "p.zip"
    base = {"SKILL.md": f'version: "{release_gate.__version__}"', "scripts/c2s.py": "", "install.ps1": "",
            "core/constraints.txt": "", "core/c2s-1.whl": ""}
    with zipfile.ZipFile(z, "w") as f:
        for n, t in {**base, "hf_cache/unet.safetensors": "x"}.items():
            f.writestr(f"character-to-spine/{n}", t)
    status, note = release_gate.check_package(z)
    assert status == "FAIL" and "seethrough-licenses" in note and "模型權重" in note
    assert "核心 wheel" in note  # v1.5.2：輕量 Skill 不得內含核心原始碼


def test_package_scan_rejects_third_party_jar_secret_and_dev_path(tmp_path):
    import io
    import zipfile
    sys.path.insert(0, str(ROOT / "scripts" / "release"))
    import release_gate
    whl = io.BytesIO()
    with zipfile.ZipFile(whl, "w") as w:
        w.writestr("character_to_spine/tools/spine38-sampler.jar", "own")  # 本專案的取樣器可以
        w.writestr("character_to_spine/tools/skeletonViewer-3.8.99.jar", "esoteric")
    z = tmp_path / "p.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("character-to-spine/core/c2s-1.whl", whl.getvalue())
        f.writestr("character-to-spine/jre/bin/java.exe", "x")
        f.writestr("character-to-spine/notes.md", "key sk-" + "a" * 32 + "\n路徑 C:" + "\\" + "Project" + "\\" + "x")
        f.writestr("character-to-spine/ok.md", "%LOCALAPPDATA%" + "\\" + "character-to-spine" + "\\" + "viewer")
    problems = "；".join(release_gate.scan_zip(zipfile.ZipFile(z)))
    assert "skeletonViewer-3.8.99.jar" in problems and "java.exe" in problems and "spine38-sampler" not in problems
    assert "notes.md 含有開發機的絕對路徑" in problems and "notes.md 含有金鑰樣式的字串" in problems and "ok.md" not in problems
