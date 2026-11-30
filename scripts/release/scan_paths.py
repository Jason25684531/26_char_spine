"""路徑可攜性掃描（spec path-portability）：Skill 安裝包或 Assistant 資料夾裡不得有開發機的路徑或使用者名稱。

python scripts/release/scan_paths.py <zip 或資料夾>...   → 每個問題一行；有問題時結束碼 1

zip：逐檔（含內附 .whl 展開）找這台機器的專案路徑、家目錄與使用者名稱，文字檔另找任何 C:\\Users|Project|Software 樣式路徑
與金鑰樣式字串，並擋下快取（__pycache__、.pyc、.venv）、模型權重與第三方程式。資料夾與 Assistant 可攜版 zip：
同 build_assistant.scan_onedir（連 exe 內嵌的 .pyc 一起解開）。
"""
import io
import re
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_assistant import NAME, WEIGHTS, _bytes_patterns, machine_paths, scan_onedir  # noqa: E402
from release_gate import scan_zip  # noqa: E402

CACHE = re.compile(r"(^|/)(__pycache__|\.venv|\.c2s-runtime)/|\.pyc$")


def _zip_extra(z, prefix, local):
    problems = []
    for n in z.namelist():
        label = prefix + n
        if n.endswith(".whl"):
            problems += _zip_extra(zipfile.ZipFile(io.BytesIO(z.read(n))), f"{label}!/", local)
            continue
        if CACHE.search(n):
            problems.append(f"不得包含快取或執行環境：{label}")
        elif n.lower().endswith(WEIGHTS + (".bin",)):
            problems.append(f"不得包含模型權重：{label}")
        elif any(p.search(z.read(n)) for p in local):
            problems.append(f"{label} 含有這台機器的路徑或使用者名稱")
    return problems


def scan(path):
    """回傳問題清單；空的就是乾淨。"""
    path = Path(path)
    if path.is_dir():
        return scan_onedir(path)
    with zipfile.ZipFile(path) as z:
        app = next((n for n in z.namelist() if n.endswith(f"/{NAME}.exe")), None)
        if app:  # Assistant 可攜版：解開後照資料夾的規則掃（本來就含 exe 與 DLL）
            with tempfile.TemporaryDirectory() as tmp:
                z.extractall(tmp)
                return scan_onedir(Path(tmp) / app.rsplit("/", 1)[0])
        return scan_zip(z) + _zip_extra(z, "", _bytes_patterns(machine_paths()))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    found = [f"{p}：{msg}" for p in sys.argv[1:] for msg in scan(p)]
    print("\n".join(found) or f"PASS：{len(sys.argv) - 1} 個項目沒有開發機路徑")
    sys.exit(1 if found else 0)
