"""發布包內容稽核：對一個資料夾（可攜版、安裝後資料夾、Skill、Setup 解出的內容）逐檔檢查，
確認不含專有核心的 .py／.pyc 原始碼、wheel、Cython 產生的 .c、.pdb、.git、tests/、PEM 私鑰樣式、
開發機絕對路徑與使用者名稱。專有核心模組名由 src/character_to_spine 自動列舉；exe 裡的 PYZ 與 bootstrap
模組會展開再比對（不只掃副檔名）。命中數 0 才算通過。

python scripts/release/audit_package.py <資料夾> [--src <character_to_spine 原始碼目錄>]
    [--json <out.json>] [--report <out.md>]  → 命中 0 回傳 0，否則 1
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "src"))
from release_gate import ABS_PATH, SECRET  # noqa: E402  共用同一組路徑與金鑰樣式

PKG = "character_to_spine"
EXEMPT_STEMS = {"__init__", "__main__"}  # 入口可保留為最小 .py（見 build_core.py）
# 要有實際的金鑰內容才算：TLS 程式庫（Qt6Network 等）內含用來解析 PEM 的標頭字串，後面沒有金鑰
PEM = re.compile(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----\s*[A-Za-z0-9+/]{3,}")
TEXT_EXT = (".md", ".py", ".txt", ".json", ".ps1", ".cfg", ".ini", ".toml", ".spec",
            ".atlas", ".java", ".csv", ".html", ".xml", ".cmd", ".bat")  # 嚴格掃：通用開發機路徑與全部金鑰樣式


def core_module_names(src_dir):
    """src/character_to_spine 下所有模組的葉名（遞迴，排除入口）：發布包裡出現同名 .py／.pyc 就是洩漏。"""
    src_dir = Path(src_dir)
    return sorted({p.name.split(".")[0] for p in src_dir.rglob("*.py")
                   if p.name.split(".")[0] not in EXEMPT_STEMS})


def _machine_markers():
    """這台建置機的使用者名稱、家目錄、專案根；使用者名稱從環境變數取得，不寫死。回傳 (bytes 樣式, 文字樣式)。"""
    user = os.environ.get("USERNAME") or os.environ.get("USER") or Path.home().name
    strings = {f"\\{user}\\", f"/{user}/", str(Path.home()), str(ROOT)}
    variants = {v for s in strings for v in (s, s.replace("\\", "/"), s.replace("\\", "\\\\"))}
    byte_pats = [re.compile(re.escape(v.encode(enc)), re.I) for v in variants for enc in ("utf-8", "utf-16-le")]
    text_pats = [re.compile(re.escape(v), re.I) for v in variants]
    return byte_pats, text_pats


def default_pyz_entries(exe):
    """展開 PyInstaller onedir 的 exe：PYZ 裡壓著的純 Python 模組與 bootstrap 模組。yield (label, 模組名或 None, data)。
    PyInstaller 內部 API；沒裝或 API 不同時丟 ImportError，audit 會把該 exe 記為「未檢查」且整體不算通過。"""
    from PyInstaller.archive.readers import PKG_ITEM_PYZ, CArchiveReader
    try:
        pkg = CArchiveReader(str(exe))
    except Exception:
        return  # 這個 exe 不是 PyInstaller 封存（沒有 PYZ 可藏核心）

    for name, entry in pkg.toc.items():
        if entry[-1] == PKG_ITEM_PYZ:
            pyz = pkg.open_embedded_archive(name)
            for mod in pyz.toc:
                data = pyz.extract(mod, raw=True)
                yield f"{exe.name}!/{name}/{mod}", mod, data or b""
        elif entry[-1] in ("s", "m", "M"):  # 進入點腳本與 bootstrap 模組
            yield f"{exe.name}!/{name}", None, pkg.extract(name)


def _scan_strings(label, data, byte_pats, strict, findings):
    """字串掃描：使用者名稱／家目錄／專案根（文字與二進位都掃）、PEM 私鑰；strict（文字檔與自家 bytecode）另掃通用開發機
    路徑與全部金鑰樣式。第三方 DLL 內嵌的字型 base64、CI 路徑會誤中通用樣式，所以二進位只掃這台機器的標記。"""
    if any(p.search(data) for p in byte_pats):
        findings.append({"category": "dev_path", "path": label, "detail": "含有這台建置機的使用者名稱或路徑"})
    if PEM.search(data):
        findings.append({"category": "secret", "path": label, "detail": "含有 PEM 私鑰樣式"})
    if strict:
        text = data.decode("utf-8", "replace")
        if ABS_PATH.search(text):
            findings.append({"category": "dev_path", "path": label, "detail": "含有開發機的絕對路徑"})
        if SECRET.search(data.decode("latin-1")):
            findings.append({"category": "secret", "path": label, "detail": "含有金鑰樣式的字串"})


def audit(folder, src_dir=None, pyz_entries=default_pyz_entries):
    """回傳 {"folder", "files_scanned", "methods", "core_modules", "findings", "passed"}。findings 空就是通過。"""
    folder = Path(folder)
    core = core_module_names(src_dir or (ROOT / "src" / PKG))
    byte_pats, _ = _machine_markers()
    findings, scanned = [], 0
    for f in sorted(p for p in folder.rglob("*") if p.is_file()):
        scanned += 1
        rel = f.relative_to(folder)
        parts, low, stem0 = rel.parts, f.name.lower(), f.name.split(".")[0]
        label = rel.as_posix()
        if ".git" in parts:
            findings.append({"category": "vcs", "path": label, "detail": "版控資料"})
        if "tests" in parts or (low.startswith("test_") and low.endswith(".py")) or low == "conftest.py":
            findings.append({"category": "tests", "path": label, "detail": "測試檔或目錄"})
        if low.endswith(".whl"):
            findings.append({"category": "wheel", "path": label, "detail": "含核心原始碼的 wheel"})
        if low.endswith((".c", ".pyx", ".cpp")):
            findings.append({"category": "cython_c", "path": label, "detail": "Cython／C 原始碼"})
        if low.endswith((".pdb", ".exp", ".ilk")):
            findings.append({"category": "pdb", "path": label, "detail": "除錯符號"})
        if PKG in parts and low.endswith((".py", ".pyc", ".pyo")) and stem0 in core:
            findings.append({"category": "core_source", "path": label, "detail": f"專有核心模組 {stem0} 以可讀形式出現"})
        _scan_strings(label, f.read_bytes(), byte_pats, strict=low.endswith(TEXT_EXT), findings=findings)
    methods = [f"遞迴掃描 {scanned} 個檔案的結構與副檔名",
               "專有核心模組名由 src/character_to_spine 自動列舉後比對 .py／.pyc",
               "文字檔掃開發機路徑、使用者名稱與金鑰樣式；二進位檔掃這台機器的標記與 PEM 私鑰"]
    pyz_seen, unchecked = 0, []
    for exe in sorted(p for p in folder.rglob("*.exe") if p.is_file()):
        try:
            entries = list(pyz_entries(exe))
        except Exception as e:  # 展開不了：不能當成沒問題
            unchecked.append({"path": exe.relative_to(folder).as_posix(), "reason": f"{type(e).__name__}: {e}"})
            continue
        for label, mod, data in entries:
            pyz_seen += 1
            if mod and mod.split(".")[0] == PKG and mod.split(".")[-1] in core:
                findings.append({"category": "core_source", "path": label,
                                 "detail": f"專有核心模組 {mod} 以 bytecode 壓在 exe 的 PYZ 裡"})
            # 通用的開發機路徑與金鑰樣式只查自家模組與進入點：第三方 bytecode 帶著它們自己建置機的路徑（numpy.__config__）
            ours = mod is None or mod.split(".")[0].startswith(PKG)
            _scan_strings(label, data, byte_pats, strict=ours, findings=findings)
    methods.append(f"展開 exe 內嵌封存：檢查 {pyz_seen} 個 PYZ／bootstrap 模組的模組名與字串"
                   if pyz_seen else "未發現 exe 內嵌封存")
    return {"folder": str(folder), "files_scanned": scanned, "methods": methods, "core_modules": core,
            "findings": findings, "unchecked": unchecked, "passed": not findings and not unchecked}


def to_markdown(result):
    unchecked = result.get("unchecked", [])
    verdict = ("PASS（命中 0）" if result["passed"] else f"FAIL（命中 {len(result['findings'])}，未檢查 {len(unchecked)}）")
    lines = [f"# 發布包稽核：{result['folder']}", "", f"結論：**{verdict}**",
             f"檢查檔案數：{result['files_scanned']}", f"專有核心模組數：{len(result['core_modules'])}", "",
             "## 檢查方法", *(f"- {m}" for m in result["methods"]), "", "## 命中"]
    if result["findings"]:
        lines += ["", "| 類別 | 路徑 | 說明 |", "|---|---|---|"]
        lines += [f"| {x['category']} | `{x['path']}` | {x['detail']} |" for x in result["findings"]]
    else:
        lines.append("（無）")
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="發布包內容稽核")
    ap.add_argument("folder", help="要稽核的資料夾")
    ap.add_argument("--src", help="character_to_spine 原始碼目錄（預設本專案 src/character_to_spine）")
    ap.add_argument("--json", help="JSON 輸出路徑")
    ap.add_argument("--report", help="Markdown 報告輸出路徑")
    a = ap.parse_args(argv)
    result = audit(a.folder, a.src)
    report = to_markdown(result)
    if a.json:
        Path(a.json).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    if a.report:
        Path(a.report).write_text(report, encoding="utf-8")
    print(report)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
