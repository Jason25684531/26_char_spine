"""scripts/release/deliver.py：用暫存資料夾裡的小型假交付物測 --check 與寫入前的保護。"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts" / "release"))
import assemble  # noqa: E402
import deliver  # noqa: E402

C_OLD, C_NEW = "4c63ecb" + "0" * 33, "f1a9672" + "0" * 33
SETUP = "Character-to-Spine-Assistant-v1.5.2-Setup.exe"


def _w(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data) if isinstance(data, bytes) else path.write_text(data, encoding="utf-8")


def _deliverables(root, commit, app=b"app-new", skill="1.5.2"):
    """三份交付物的最小版面：版本標記放在真實交付物的同一個位置。"""
    poc, dm, itv = (root / n for n in deliver.NAMES)
    skill_md = f'---\nmetadata:\n  version: "{skill}"\n---\n'
    _w(poc / "README.md", f"發布狀態：**PoC RC**　release commit：{commit}\n")
    _w(poc / "APP" / SETUP, app)
    _w(poc / "APP" / "Portable" / "c2s.exe", app)
    _w(poc / "Skills" / "character-to-spine" / "SKILL.md", skill_md)
    _w(poc / "CHANGELOG.md", "# Changelog\n\n## 1.5.2 PoC\n")
    _w(dm / "README.md", f"發布狀態：**PoC RC**　release commit：{commit}\n")
    _w(dm / "BUILD_MANIFEST.json", f'{{"release_commit": "{commit}"}}')
    _w(dm / "Build" / "Build-Manifest.json", f'{{"commit": "{commit}"}}')
    _w(dm / "Build" / SETUP, app)
    _w(dm / "Build" / "skill" / "character-to-spine" / "SKILL.md", skill_md)
    _w(dm / "Source" / "COMMIT.txt", commit + "\n")
    _w(dm / "Source" / "CHANGELOG.md", "# Changelog\n\n## 1.5.2 PoC\n")
    _w(dm / "Acceptance" / "gates.json", f'{{"release_commit": "{commit}"}}')
    _w(dm / "Interview-Presentation" / "Interview-Presentation.pdf", b"slides")
    _w(itv / "Presentation" / "Interview-Presentation.pdf", b"slides")
    for n in deliver.NAMES:
        assemble.write_sums(root / n)
    return root


def test_consistent_deliverables_pass(tmp_path):
    expected = _deliverables(tmp_path / "expected", C_NEW)
    actual = _deliverables(tmp_path / "actual", C_NEW)
    assert deliver.check(actual, C_NEW, expected) == []


def test_check_catches_new_app_with_old_skill(tmp_path):
    expected = _deliverables(tmp_path / "expected", C_NEW)
    actual = _deliverables(tmp_path / "actual", C_NEW, skill="1.5.1")
    problems = "\n".join(deliver.check(actual, C_NEW, expected))
    assert "Skills/character-to-spine" in problems  # 內容和這次該交付的不同
    assert "1.5.1" in problems and "1.5.2" in problems  # 版本標記並列


def test_check_catches_stale_commit_markers(tmp_path):
    """Developer-Master 還停在舊 commit：每個標記都列出來。"""
    actual = _deliverables(tmp_path / "actual", C_NEW)
    dm = actual / deliver.NAMES[1]
    _w(dm / "BUILD_MANIFEST.json", f'{{"release_commit": "{C_OLD}"}}')
    _w(dm / "Source" / "COMMIT.txt", C_OLD + "\n")
    assemble.write_sums(dm)
    problems = "\n".join(deliver.check(actual, C_NEW))
    assert "BUILD_MANIFEST" in problems and "COMMIT.txt" in problems and "4c63ecb" in problems


def test_check_catches_sums_mismatch_and_self_listing(tmp_path):
    actual = _deliverables(tmp_path / "actual", C_NEW)
    poc = actual / deliver.NAMES[0]
    _w(poc / "CHANGELOG.md", "# Changelog\n\n## 1.5.2 PoC（改過）\n")
    sums = poc / deliver.SUMS
    sums.write_text(sums.read_text(encoding="utf-8") + f"{'0' * 64}  {deliver.SUMS}\n", encoding="utf-8")
    problems = "\n".join(deliver.check(actual, C_NEW))
    assert "雜湊不符：CHANGELOG.md" in problems and "把自己列進清單" in problems


def test_check_catches_same_file_differing_between_deliverables(tmp_path):
    actual = _deliverables(tmp_path / "actual", C_NEW)
    itv = actual / deliver.NAMES[2]
    _w(itv / "Presentation" / "Interview-Presentation.pdf", b"old slides")
    assemble.write_sums(itv)
    assert any("Interview-Presentation" in p for p in deliver.check(actual, C_NEW))


def test_write_sums_never_lists_itself(tmp_path):
    d = _deliverables(tmp_path / "a", C_NEW) / deliver.NAMES[0]
    assemble.write_sums(d)
    assemble.write_sums(d)
    assert deliver.SUMS not in (d / deliver.SUMS).read_text(encoding="utf-8")
    assert deliver.sums_problems(d) == []


@pytest.mark.skipif(sys.platform != "win32", reason="Windows 執行檔")
def test_install_refuses_while_app_runs_from_portable(tmp_path):
    out = _deliverables(tmp_path / "out", C_OLD, app=b"app-old")
    staged = _deliverables(tmp_path / "staged", C_NEW)
    portable = out / deliver.NAMES[0] / "APP" / "Portable"
    base = Path(sys._base_executable)
    for f in [base, *base.parent.glob("python3*.dll"), *base.parent.glob("vcruntime*.dll")]:
        shutil.copy(f, portable / ("c2s.exe" if f == base else f.name))
    before = deliver.tree(out)
    proc = subprocess.Popen([str(portable / "c2s.exe"), "-c", "import time; time.sleep(60)"],
                            env={**os.environ, "PYTHONHOME": sys.base_prefix})
    try:
        for _ in range(50):  # 等程序出現在系統程序清單
            if deliver.running_from(out / deliver.NAMES[0]):
                break
            time.sleep(0.1)
        with pytest.raises(SystemExit, match="正從交付資料夾執行"):
            deliver.install(staged, out, tmp_path / "work", C_NEW)
    finally:
        proc.kill()
        proc.wait()
    assert deliver.tree(out) == before and (staged / deliver.NAMES[0]).is_dir()
    assert not (tmp_path / "work").exists()


def _scanned(monkeypatch, busy):
    """前 busy 次改名丟 PermissionError（防毒正在掃描），之後照常；不真的等。"""
    real, calls = os.rename, []

    def rename(src, dst):
        calls.append(src)
        if len(calls) <= busy:
            raise PermissionError(5, "存取被拒。", str(src))
        return real(src, dst)
    monkeypatch.setattr(assemble.os, "rename", rename)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    return calls


def test_install_retries_rename_while_antivirus_scans(tmp_path, monkeypatch):
    out = _deliverables(tmp_path / "out", C_OLD, app=b"app-old")
    calls = _scanned(monkeypatch, busy=2)
    deliver.install(_deliverables(tmp_path / "s1", C_NEW), out, tmp_path / "work", C_NEW)
    assert len(calls) > 2 and deliver.check(out, C_NEW) == []


def test_rename_gives_up_after_time_limit_with_original_error(tmp_path, monkeypatch):
    src = tmp_path / "a"
    src.mkdir()
    _scanned(monkeypatch, busy=10 ** 6)
    clock = iter(range(0, 10 ** 6, 30))
    monkeypatch.setattr(time, "monotonic", lambda: next(clock))
    with pytest.raises(PermissionError, match="存取被拒"):
        assemble.rename(src, tmp_path / "b")
    assert src.is_dir()


def test_install_stops_on_file_not_in_old_sums_and_keeps_it(tmp_path):
    """使用者直接把筆記放進舊交付資料夾：停下來列出路徑，不刪、不換。"""
    out = _deliverables(tmp_path / "out", C_OLD, app=b"app-old")
    note = out / deliver.NAMES[0] / "筆記" / "給主管.txt"
    _w(note, "別刪我")
    before = deliver.tree(out)
    with pytest.raises(SystemExit, match="筆記/給主管.txt"):
        deliver.install(_deliverables(tmp_path / "s1", C_NEW), out, tmp_path / "work", C_NEW)
    assert note.read_text(encoding="utf-8") == "別刪我" and deliver.tree(out) == before
    assert not (tmp_path / "work").exists()


def _with_extras(root):
    """PoC 帶使用者附加的內容：雜湊另列在 SHA256SUMS-extras.txt。"""
    poc = root / deliver.NAMES[0]
    _w(poc / "video" / "demo.mp4", b"mp4")
    _w(poc / "回信.txt", "謝謝")
    assemble.write_sums(poc, extras={"video", "回信.txt"})
    return root


def test_check_accepts_poc_with_extras(tmp_path):
    expected = _with_extras(_deliverables(tmp_path / "expected", C_NEW))
    actual = _with_extras(_deliverables(tmp_path / "actual", C_NEW))
    assert deliver.check(actual, C_NEW, expected) == []


def test_install_keeps_going_when_extra_files_are_listed_or_in_extras_folder(tmp_path):
    out = _with_extras(_deliverables(tmp_path / "out", C_OLD, app=b"app-old"))
    _w(out / deliver.NAMES[0] / "Pre-ren_Characters" / "a.png", b"png")  # 不在清單，但附加資料夾裡有同一個位置的檔案
    _w(out / "PoC-extras" / "Pre-ren_Characters" / "a.png", b"png2")
    deliver.install(_deliverables(tmp_path / "s1", C_NEW), out, tmp_path / "work", C_NEW)
    assert deliver.check(out, C_NEW) == []


def test_install_swaps_and_keeps_old_app_once(tmp_path):
    out = _deliverables(tmp_path / "out", C_OLD, app=b"app-old")
    work = tmp_path / "work"
    deliver.install(_deliverables(tmp_path / "s1", C_NEW), out, work, C_NEW)
    assert deliver.check(out, C_NEW) == []
    prev = work / "delivery_prev_4c63ecb" / "APP"
    assert (prev / SETUP).read_bytes() == b"app-old"
    # 再換一次（APP 仍標成 4c63ecb 的舊建置）：既有備份不覆蓋
    out2 = _deliverables(tmp_path / "out2", C_OLD, app=b"app-old-2")
    deliver.install(_deliverables(tmp_path / "s2", C_NEW), out2, work, C_NEW)
    assert (prev / SETUP).read_bytes() == b"app-old"
    assert [p.name for p in work.iterdir()] == ["delivery_prev_4c63ecb"]
