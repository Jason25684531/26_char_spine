"""spec: skill-installation（install.ps1 安裝到暫存位置；啟動器的執行環境候選順序）"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from character_to_spine import __version__

ROOT = Path(__file__).parents[1]
SKILL = ROOT / "skills" / "character-to-spine"
pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="install.ps1 只支援 Windows")


def install(script, *args):
    r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), *map(str, args)],
                       capture_output=True, timeout=1800)
    assert r.returncode == 0, r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
    return r


def tree(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def roots(tmp_path):
    claude = tmp_path / "claude_skills"
    claude.mkdir()  # 已存在才會安裝給 Claude Code
    return {"-SkillRoot": tmp_path / "agents_skills", "-ClaudeSkillRoot": claude, "-RuntimeRoot": tmp_path / "runtime",
            "-BackupRoot": tmp_path / "skill_backups"}


def flat(d):
    return [x for kv in d.items() for x in kv]


def test_install_twice_identical(tmp_path):
    r = roots(tmp_path)
    install(SKILL / "install.ps1", *flat(r))
    first = tree(r["-SkillRoot"]), tree(r["-ClaudeSkillRoot"])
    install(SKILL / "install.ps1", *flat(r))
    assert (tree(r["-SkillRoot"]), tree(r["-ClaudeSkillRoot"])) == first
    expected = {k: v for k, v in tree(SKILL).items() if not any(s in k.split("/") for s in (".venv", "__pycache__"))}
    assert tree(r["-SkillRoot"] / "character-to-spine") == expected
    assert tree(r["-ClaudeSkillRoot"] / "character-to-spine") == expected
    assert not r["-RuntimeRoot"].exists(), "輕量版 Skill 不建立執行環境（c2s 由 APP 或可攜版提供）"


def test_update_backs_up_the_old_skill_keeps_its_venv_and_can_restore(tmp_path):
    """spec skill-operation-routing「更新既有 Skill」：舊版完整備份、更新後可還原；不刪除既有資料夾或其中的執行環境。"""
    r = roots(tmp_path)
    old = r["-SkillRoot"] / "character-to-spine"
    (old / ".venv" / "Scripts").mkdir(parents=True)
    (old / ".venv" / "Scripts" / "python.exe").write_bytes(b"old runtime")
    (old / "SKILL.md").write_text("舊版 Skill", encoding="utf-8")
    (old / "references").mkdir()
    (old / "references" / "old_removed.md").write_text("舊版留下的檔案", encoding="utf-8")
    before = tree(old)
    out = install(SKILL / "install.ps1", *flat(r)).stdout.decode("utf-8", "replace")
    backups = [d for d in r["-BackupRoot"].rglob("character-to-spine") if d.is_dir()]
    assert len(backups) == 1 and tree(backups[0]) == before and str(backups[0]) in out
    assert (old / ".venv" / "Scripts" / "python.exe").read_bytes() == b"old runtime"
    assert (old / "SKILL.md").read_text(encoding="utf-8") == (SKILL / "SKILL.md").read_text(encoding="utf-8")
    install(SKILL / "install.ps1", *flat(r), "-Restore")
    assert tree(old) == before


def test_update_replaces_old_files(tmp_path):
    r = roots(tmp_path)
    stale = r["-SkillRoot"] / "character-to-spine" / "references" / "old_removed.md"
    stale.parent.mkdir(parents=True)
    stale.write_text("舊版留下的檔案", encoding="utf-8")
    install(SKILL / "install.ps1", *flat(r))
    assert not stale.exists() and (r["-SkillRoot"] / "character-to-spine" / "SKILL.md").exists()


def test_uninstall_only_removes_own_folders(tmp_path):
    r = roots(tmp_path)
    install(SKILL / "install.ps1", *flat(r))
    venv = r["-RuntimeRoot"] / ".venv"
    venv.mkdir(parents=True)  # 代表安裝時建立的執行環境
    (venv / "c2s-installed.txt").write_text("x.whl", encoding="utf-8")
    other_skill = r["-SkillRoot"] / "other-skill" / "SKILL.md"
    other_skill.parent.mkdir()
    other_skill.write_text("別的 Skill", encoding="utf-8")
    project = tmp_path / "my_project" / "output" / "hero" / "layers" / "head.png"
    project.parent.mkdir(parents=True)
    project.write_bytes(b"user art")
    install(SKILL / "install.ps1", *flat(r), "-Uninstall")
    assert not (r["-SkillRoot"] / "character-to-spine").exists() and not (r["-ClaudeSkillRoot"] / "character-to-spine").exists()
    assert not r["-RuntimeRoot"].exists()
    assert project.read_bytes() == b"user art" and other_skill.read_text(encoding="utf-8") == "別的 Skill"


def launch(tmp_path, *args, skill=SKILL, **env):
    """在乾淨環境執行啟動器：沒有登記檔、沒有 C2S_CLI，除非 env 給了。"""
    base = {k: v for k, v in os.environ.items() if k != "C2S_CLI"}
    base.update(LOCALAPPDATA=str(tmp_path / "appdata"), PYTHONPATH=str(ROOT / "src"), **env)
    r = subprocess.run([sys.executable, str(skill / "scripts" / "c2s.py"), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=base, cwd=tmp_path, timeout=300)
    return r.returncode, r.stdout, r.stderr


def _skill_copy(tmp_path):
    dst = tmp_path / "pkg" / "character-to-spine"
    shutil.copytree(SKILL, dst, ignore=shutil.ignore_patterns(".venv", "__pycache__"))
    return dst


def test_launcher_without_an_installed_cli_says_to_install_the_app_and_builds_nothing(tmp_path):
    """spec skill-operation-routing「沒有安裝 CLI」：說明要先安裝 APP 或可攜版，不自行下載或建置核心。"""
    skill = _skill_copy(tmp_path)
    code, out, err = launch(tmp_path, "--version", skill=skill)
    assert code == 1 and "安裝" in err and "可攜版" in err and "C2S_CLI" in err, err
    assert not (skill / ".venv").exists() and not (tmp_path / ".c2s-runtime").exists()


def test_launcher_forwards_to_c2s_cli_from_source(tmp_path):
    """開發期：C2S_CLI 指向 python -m character_to_spine.cli（原始碼）。"""
    code, out, err = launch(tmp_path, "--version", C2S_CLI=f'"{sys.executable}" -m character_to_spine.cli')
    assert code == 0 and out.strip() == __version__, (out, err)


def test_launcher_refuses_a_cli_of_another_version(tmp_path):
    """spec「版本不符」：操作不執行，訊息有兩個版本與更新方式。登記檔由安裝程式寫入（與 C2 線約定的格式）。"""
    reg = tmp_path / "appdata" / "character-to-spine" / "cli.json"
    reg.parent.mkdir(parents=True)
    marker = tmp_path / "ran.txt"
    reg.write_text(json.dumps({"cli": sys.executable, "version": "1.4.0"}), encoding="utf-8")
    code, out, err = launch(tmp_path, "-c", f"open(r'{marker}', 'w')")
    assert code == 1 and "1.4.0" in err and __version__ in err and "install.ps1" in err, err
    assert not marker.exists(), "版本不符時不得執行"
    reg.write_text(json.dumps({"cli": sys.executable, "version": __version__}), encoding="utf-8")
    assert launch(tmp_path, "-c", f"open(r'{marker}', 'w')")[0] == 0 and marker.exists(), "版本相同時照常轉呼叫"


def _fake_seethrough(root):
    """已安裝且戳記與目前清單相同的 See-through（不需要網路與 GPU）。"""
    import hashlib
    req = (SKILL / "seethrough-requirements.txt").read_bytes()
    vpy = root / "venv" / "Scripts" / "python.exe"
    vpy.parent.mkdir(parents=True)
    vpy.write_bytes(b"")
    commit = next(l for l in (SKILL / "install.ps1").read_text(encoding="utf-8-sig").splitlines() if l.startswith("$SeeThroughCommit"))
    commit = commit.split("'")[1]
    (root / "venv" / "c2s-seethrough.txt").write_text(f"{commit} {hashlib.sha256(req).hexdigest()[:16]}", encoding="utf-8")
    for d in ("repo", "hf_cache", "cache"):
        (root / d).mkdir()
    (root / "keep.txt").write_text("不是 See-through 建立的檔案", encoding="utf-8")


def test_seethrough_install_is_skipped_when_up_to_date_and_uninstall_removes_only_its_folders(tmp_path):
    r = roots(tmp_path)
    st = tmp_path / "st"
    _fake_seethrough(st)
    out = install(SKILL / "install.ps1", *flat(r), "-SeeThrough", "-SeeThroughRoot", st).stdout.decode("utf-8", "replace")
    assert "See-through 已是最新" in out
    install(SKILL / "install.ps1", *flat(r), "-Uninstall", "-SeeThrough", "-SeeThroughRoot", st)
    assert sorted(p.name for p in st.iterdir()) == ["keep.txt"]


def _local_viewer():
    """本機已有的官方 jar（C2S_SKELETON_VIEWER 或共用位置）；沒有時這個測試略過。"""
    from character_to_spine.spine38_runtime import detect
    jar = detect()["jar"]
    return Path(jar) if jar else Path("no-local-viewer-jar")


LOCAL_VIEWER = _local_viewer()


def run_ps(script, *args):
    r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), *map(str, args)],
                       capture_output=True, timeout=600)
    return r.returncode, r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")


def test_viewer_jar_hash_mismatch_is_deleted_and_skill_still_installed(tmp_path):
    r = roots(tmp_path)
    bad = tmp_path / "skeletonViewer-3.8.99.jar"
    bad.write_bytes(b"not the official jar")
    code, out = run_ps(SKILL / "install.ps1", *flat(r), "-Viewer", "-ViewerJar", bad)
    viewer = tmp_path / "viewer"  # RuntimeRoot（tmp_path/runtime）的上層
    assert code == 1 and "SHA-256 不符" in out and "-ViewerJar" in out
    assert not list(viewer.glob("*.jar*")), "不符的檔案（含 .part）要刪掉"
    assert (r["-SkillRoot"] / "character-to-spine" / "SKILL.md").exists(), "Viewer 失敗不影響 Skill 本身的安裝"
    code, out = run_ps(SKILL / "install.ps1", *flat(r), "-Viewer", "-ViewerJar", tmp_path / "missing.jar")
    assert code == 1 and "找不到" in out


@pytest.mark.skipif(not LOCAL_VIEWER.exists(), reason="需要本機的官方 skeletonViewer-3.8.99.jar")
def test_viewer_from_local_jar_reinstall_and_uninstall(tmp_path):
    r = roots(tmp_path)
    jar = tmp_path / "viewer" / "skeletonViewer-3.8.99.jar"
    java = tmp_path / "java" / "jdk-17.0.21.1+2-jre" / "bin" / "java.exe"
    java.parent.mkdir(parents=True)
    java.write_bytes(b"")  # 代表先前安裝的可攜式 Java：沿用，不下載
    code, out = run_ps(SKILL / "install.ps1", *flat(r), "-Viewer", "-ViewerJar", LOCAL_VIEWER)
    assert code == 0, out
    assert hashlib.sha256(jar.read_bytes()).hexdigest() == "754b7d396ede3d7bba2daf898e601e31e9f6d4b89a8eec75410c0b07c4cddeea"
    assert "沿用" in out and "下載" not in out.replace("不下載", "")
    code, out = run_ps(SKILL / "install.ps1", *flat(r), "-Viewer")
    assert code == 0 and "已是最新" in out and "下載官方" not in out, "雜湊正確就不重新下載"
    install(SKILL / "install.ps1", *flat(r), "-Uninstall")
    assert not (tmp_path / "viewer").exists() and not (tmp_path / "java").exists()
