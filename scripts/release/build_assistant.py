"""一條指令建出 Assistant 的交付物：PyInstaller onedir → 授權全文（licenses/）→ 內容掃描 → Portable ZIP → Inno Setup → SHA-256。

python scripts/release/build_assistant.py [--out output/v<版本>]
  → <out>/Character-to-Spine-Assistant-v<版本>-Portable.zip
  → <out>/Character-to-Spine-Assistant-v<版本>-Setup.exe（找不到 ISCC 時標 BLOCKED，仍交付 ZIP）
  → <out>/assistant_build.json（大小、建置秒數、雜湊、Setup 狀態）
onedir 留在 build/assistant/dist/Character-to-Spine-Assistant/。驗證流程時可設 C2S_BUILD_PATH 指向替身套件（見 packaging/README.md）。
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_package  # noqa: E402  共用發布包稽核
import build_core  # noqa: E402  Cython 核心編譯
from release_gate import ABS_PATH, OWN_JARS, SECRET, TEXT  # noqa: E402

NAME = "Character-to-Spine-Assistant"
FORBIDDEN_FILES = {"java.exe", "javaw.exe", "jvm.dll"}
QT_OPENSSL = ("libssl-3-x64", "libcrypto-3-x64")  # 給 Qt 的 OpenSSL：assistant.spec 排除，沒有附它的授權
QT_NOTICES = ROOT / "packaging" / "licenses" / "Qt-third-party"
WEIGHTS = (".safetensors", ".onnx", ".ckpt", ".pt", ".pth", ".gguf")
BINARY = (".dll", ".pyd", ".exe")
OWN_MODULES = ("character_to_spine", "launch")


def version():
    from character_to_spine import __version__
    return __version__


def machine_paths():
    """這台建置機的專案與家目錄路徑、夾在路徑分隔符之間的使用者名稱；出現在 binaries 裡才算洩漏
    （第三方 DLL 本來就帶著別人 CI 的路徑）。"""
    user = os.environ.get("USERNAME") or Path.home().name
    paths = {str(ROOT), str(Path.home()), f"\\{user}\\"}
    return [p for s in paths for p in (s, s.replace("\\", "/"), s.replace("\\", "\\\\"))]


def _bytes_patterns(paths):
    return [re.compile(re.escape(p.encode(enc)), re.I) for p in paths for enc in ("utf-8", "utf-16-le")]


def _pyz_entries(exe):
    """onedir 的 .pyc 都壓在 exe 尾端的 PKG→PYZ 裡，要解開才看得到 co_filename 之類的字串。"""
    from PyInstaller.archive.readers import PKG_ITEM_PYZ, CArchiveReader
    pkg = CArchiveReader(str(exe))
    for name, entry in pkg.toc.items():
        if entry[-1] == PKG_ITEM_PYZ:
            pyz = pkg.open_embedded_archive(name)
            for mod in pyz.toc:
                data = pyz.extract(mod, raw=True)
                if data:
                    yield f"{exe.name}!/{name}/{mod}", data
        elif entry[-1] in ("s", "m", "M"):  # 進入點腳本與 bootstrap 模組
            yield f"{exe.name}!/{name}", pkg.extract(name)


def scan_onedir(onedir, extra_paths=()):
    """回傳問題清單；空的就是乾淨。規則同 release_gate.scan_zip，另加 Java、權重與 exe 內嵌的 .pyc。"""
    onedir = Path(onedir)
    local = _bytes_patterns([*machine_paths(), *extra_paths])
    abs_bytes = re.compile(ABS_PATH.pattern.encode(), re.I)
    problems = []

    def check_bytes(label, data, strict):
        """strict（文字檔、本專案模組）：任何開發機路徑樣式與金鑰樣式都擋。第三方的 DLL／模組只擋這台機器的路徑：
        Qt 的 PEM 解析字串、PIL 內嵌字型的 base64、numpy 的 CI 建置路徑都會誤中通用樣式（實測）。"""
        if any(p.search(data) for p in local) or (strict and abs_bytes.search(data)):
            problems.append(f"{label} 含有開發機的絕對路徑")
        if strict and SECRET.search(data.decode("latin-1")):
            problems.append(f"{label} 含有金鑰樣式的字串")

    for f in sorted(p for p in onedir.rglob("*") if p.is_file()):
        rel, low = f.relative_to(onedir).as_posix(), f.name.lower()
        if low.endswith(".jar") and f.name not in OWN_JARS:
            problems.append(f"不得包含第三方 jar：{rel}")
        elif low in FORBIDDEN_FILES or "/jre/" in f"/{rel.lower()}" or "/jdk" in f"/{rel.lower()}":
            problems.append(f"不得包含 Java 執行環境：{rel}")
        elif low.endswith(WEIGHTS):
            problems.append(f"不得包含模型權重：{rel}")
        elif low.startswith(QT_OPENSSL):
            problems.append(f"不得包含給 Qt 用的 OpenSSL（沒有附它的授權，見 packaging/assistant.spec）：{rel}")
        elif low.endswith(TEXT):
            check_bytes(rel, f.read_bytes(), strict=True)
        elif low.endswith(BINARY + (".pyc",)):
            check_bytes(rel, f.read_bytes(), strict=False)
    exe = onedir / f"{NAME}.exe"
    if exe.exists():
        for label, data in _pyz_entries(exe):
            mod = label.rsplit("/", 1)[-1]
            check_bytes(label, data, strict=mod.startswith(OWN_MODULES) or "PYZ" not in label)
    return problems


def iscc_path():
    found = shutil.which("ISCC")
    if found:
        return Path(found)
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe"
    return local if os.environ.get("LOCALAPPDATA") and local.exists() else None


def build_setup(onedir, out, ver, iscc=None):
    """回傳 (狀態, Setup.exe 路徑或 BLOCKED 原因)。"""
    iscc = iscc or iscc_path()
    if iscc is None:
        return "BLOCKED", "找不到 Inno Setup 6 的 ISCC.exe（PATH 與 %LOCALAPPDATA%\\Programs\\Inno Setup 6），只交付 Portable ZIP"
    r = subprocess.run([str(iscc), "/Q", f"/DAppVersion={ver}", f"/DSourceDir={onedir}", f"/DOutputDir={out}",
                        str(ROOT / "packaging" / "assistant.iss")], capture_output=True, text=True, errors="replace")
    setup = Path(out) / f"{NAME}-v{ver}-Setup.exe"
    if r.returncode or not setup.exists():
        return "BLOCKED", f"ISCC 失敗（{r.returncode}）：{(r.stdout + r.stderr).strip()[-300:]}"
    return "PASS", setup


def _bundled_top_names(onedir):
    """onedir 裡的頂層模組名稱：_internal 下的資料夾與擴充模組，加上 exe 內 PYZ 的純 Python 模組。"""
    names = {p.name.split(".")[0] for p in (Path(onedir) / "_internal").iterdir()} if (Path(onedir) / "_internal").is_dir() else set()
    exe = Path(onedir) / f"{NAME}.exe"
    if exe.exists():
        from PyInstaller.archive.readers import PKG_ITEM_PYZ, CArchiveReader
        pkg = CArchiveReader(str(exe))
        for name, entry in pkg.toc.items():
            if entry[-1] == PKG_ITEM_PYZ:
                names |= {mod.split(".")[0] for mod in pkg.open_embedded_archive(name).toc}
    return names


def _license_files(dist):
    """這個套件 .dist-info 裡的授權檔：metadata 的 License-File、licenses/ 底下全部，以及 LICENSE／COPYING／NOTICE 開頭的檔案。"""
    declared = set(dist.metadata.get_all("License-File") or [])
    return [f for f in dist.files or [] if f.parts[0].endswith(".dist-info") and len(f.parts) > 1
            and (f.parts[1] == "licenses" or "/".join(f.parts[1:]) in declared
                 or f.name.upper().startswith(("LICEN", "COPYING", "NOTICE")))]


def collect_licenses(onedir):
    """把要隨程式散布的授權全文放進 <onedir>/licenses/：LGPLv3 與它引用的 GPLv3（packaging/licenses/，Qt／PySide6 用）、
    Python 的 LICENSE.txt（含 Python 內附的 OpenSSL、libffi 等）、PyInstaller 的 bootloader 授權，以及 onedir 實際收錄的
    每個第三方套件在本機安裝中的授權檔；Qt DLL 內含的第三方元件授權是 packaging/collect_qt_notices.py 事先收好的
    Qt-third-party/。回傳 {"components": [...], "missing": [...]}，同時寫成 licenses/INDEX.txt；missing 不是空的，建置就失敗。
    檢查：onedir 裡每個 Qt DLL 都要在 Qt-third-party/components.json 判斷過，每個收錄的套件都要列在 LICENSES.md。"""
    from importlib.metadata import distribution, packages_distributions
    dest = Path(onedir) / "licenses"
    shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(ROOT / "packaging" / "licenses", dest, ignore=shutil.ignore_patterns(".gitattributes"))
    shutil.copy2(ROOT / "LICENSES.md", dest / "LICENSES.md")
    missing = []
    py_license = Path(sys.base_prefix) / "LICENSE.txt"
    if py_license.is_file():
        shutil.copy2(py_license, dest / "Python-LICENSE.txt")
    else:
        missing.append(f"Python {sys.version.split()[0]}：{py_license} 不存在")
    top = packages_distributions()
    dists = {d for n in _bundled_top_names(onedir) for d in top.get(n, [])} | {"pyinstaller"}  # bootloader 在 exe 裡
    dists -= {"character-to-spine", "character_to_spine"}
    rows = []
    for name in sorted(dists, key=str.lower):
        dist = distribution(name)
        meta = dist.metadata
        folder = f"{meta['Name']}-{dist.version}"
        files = _license_files(dist)
        for f in files:
            target = dest / folder / Path(*f.parts[1:])
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dist.locate_file(f), target)
        lic = meta.get("License-Expression") or (meta.get("License") or "（metadata 沒寫）").splitlines()[0]
        rows.append({"name": meta["Name"], "version": dist.version, "license": lic,
                     "files": [f"{folder}/{Path(*f.parts[1:]).as_posix()}" for f in files]})
        if not files:
            missing.append(f"{meta['Name']} {dist.version}：安裝內容裡沒有授權檔")
    qt_dir = Path(onedir) / "_internal" / "PySide6"
    qt_files = [p.relative_to(qt_dir).as_posix() for p in qt_dir.rglob("*.dll")
                if p.name.startswith("Qt6") or p.name == "opengl32sw.dll" or p.parts[-3] == "plugins"]
    reviewed = json.loads((QT_NOTICES / "components.json").read_text(encoding="utf-8"))["binaries"]
    missing += [f"{rel}：Qt-third-party/components.json 沒有判斷這個 Qt 檔內含的第三方元件（換 Qt 版本後重跑 "
                "packaging/collect_qt_notices.py）" for rel in sorted(qt_files) if rel not in reviewed]
    listed = re.sub(r"[^a-z0-9]", "", (ROOT / "LICENSES.md").read_text(encoding="utf-8").lower())
    missing += [f"LICENSES.md 沒有列出隨附的 {r['name']} {r['version']}" for r in rows
                if re.sub(r"[^a-z0-9]", "", r["name"].lower()) not in listed]
    lines = ["Character-to-Spine Assistant 隨附的第三方元件授權（建置時由 scripts/release/build_assistant.py 從建置環境收集）", "",
             "LGPL-3.0.txt、GPL-3.0.txt：Qt 6／PySide6／Shiboken6 以 LGPLv3 授權使用（LGPLv3 引用 GPLv3 的條款）。",
             "Qt-third-party/：Qt DLL 內含的第三方元件（zlib、FreeType、HarfBuzz、libpng、PCRE2 等）與 opengl32sw.dll"
             "（Mesa llvmpipe、LLVM）的授權全文，清單與收錄理由見 Qt-third-party/NOTICE.md。",
             "Python-LICENSE.txt：Python 與它內附的第三方元件。", ""]
    lines += [f"{r['name']} {r['version']}（{r['license']}）：" + ("、".join(r["files"]) or "沒有授權檔") for r in rows]
    lines += ["", "缺少的授權檔：", *(f"- {m}" for m in missing or ["（無）"])]
    (dest / "INDEX.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"components": rows, "missing": missing}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dir_size(path):
    return sum(p.stat().st_size for p in Path(path).rglob("*") if p.is_file())


def tool_versions():
    """建置用到的工具版本（可重現建置用）。"""
    from importlib.metadata import PackageNotFoundError, version as pkgver
    out = {"python": sys.version.split()[0]}
    for pkg in ("Cython", "pyinstaller", "numpy", "opencv-python", "Pillow", "PySide6-Essentials", "shiboken6"):
        try:
            out[pkg] = pkgver(pkg)
        except PackageNotFoundError:
            pass
    return out


def git_commit():
    r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def write_components(rows, out, ver):
    """第三方元件清單（8.1／8.5）：由建置環境實際收錄的套件產生，JSON 與 Markdown 各一份。"""
    (out / "third_party_components.json").write_text(
        json.dumps({"version": ver, "components": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [f"# 第三方元件清單 v{ver}", "", "由建置環境實際收錄的套件產生（名稱、版本、授權）；授權全文在安裝資料夾的 `licenses/`。", "",
             "| 元件 | 版本 | 授權 |", "|---|---|---|"]
    lines += [f"| {r['name']} | {r['version']} | {r['license']} |" for r in rows]
    (out / "third_party_components.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_manifest(out, ver, core_protection, report):
    """Build-Manifest.json（9.7）：commit、工具版本、產物雜湊、核心保護狀態、未簽章標示。"""
    artifacts = {k: {"file": report[k]["file"], "sha256": report[k]["sha256"]}
                 for k in ("portable", "setup") if report.get(k, {}).get("sha256")}
    manifest = {"product": "Character-to-Spine Assistant", "version": ver, "commit": git_commit(),
                "tools": tool_versions(), "core_protection": core_protection, "artifacts": artifacts,
                "code_signing": "unsigned（本輪沒有程式碼簽章憑證）"}
    (out / "Build-Manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main(argv=None):
    ver = version()
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "output" / f"v{ver}"))
    ap.add_argument("--core", choices=("none", "cython"), default="none",
                    help="none：核心維持 bytecode（未保護）；cython：核心編成 .pyd（需 C 編譯器）")
    ap.add_argument("--exclude-core", default="preview",
                    help="--core cython 時這些模組維持 .py（目前 Cython 無法編譯者）")
    a = ap.parse_args(argv)
    out, work = Path(a.out).resolve(), ROOT / "build" / "assistant"
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    env = dict(os.environ)
    core_info = None
    if a.core == "cython":  # 先編譯核心，再讓 assistant.spec 從編譯後套件（C2S_BUILD_PATH）打包
        core_info = build_core.compile_package(work / "core", exclude=a.exclude_core.split(",") if a.exclude_core else None)
        env["C2S_BUILD_PATH"] = str(Path(core_info["out"]).parent)
    subprocess.run([sys.executable, "-m", "PyInstaller", str(ROOT / "packaging" / "assistant.spec"), "--noconfirm", "--clean",
                    "--distpath", str(work / "dist"), "--workpath", str(work / "work")], check=True, env=env)
    onedir = work / "dist" / NAME
    t_pyi = time.time() - t0
    licenses = collect_licenses(onedir)  # 放在掃描之前：授權檔一樣要通過內容掃描
    if licenses["missing"]:
        print("授權檢查 FAIL：\n" + "\n".join(licenses["missing"]))
        return 2
    if problems := scan_onedir(onedir):
        print("內容掃描 FAIL：\n" + "\n".join(problems))
        return 2
    audit = audit_package.audit(onedir)  # 發布包稽核：核心保護下命中必須為 0
    if a.core == "cython" and not audit["passed"]:
        print("發布包稽核 FAIL（核心保護）：\n" + "\n".join(f"{x['category']}：{x['path']}" for x in audit["findings"]))
        return 2
    zip_path = Path(shutil.make_archive(str(out / f"{NAME}-v{ver}-Portable"), "zip", onedir.parent, onedir.name))
    with zipfile.ZipFile(zip_path) as z:
        assert f"{NAME}/{NAME}.exe" in z.namelist(), "Portable ZIP 缺少主程式"
    status, setup = build_setup(onedir, out, ver)
    report = {"version": ver, "core_protection": a.core, "seconds": {"pyinstaller": round(t_pyi), "total": round(time.time() - t0)},
              "onedir_bytes": dir_size(onedir), "scan": "PASS",
              "core": {"compiled": len(core_info["compiled"]), "excluded": core_info["excluded"]} if core_info else None,
              "audit": {"files_scanned": audit["files_scanned"], "findings": len(audit["findings"]),
                        "passed": audit["passed"], "hits": audit["findings"]},
              "licenses": {"components": len(licenses["components"]), "missing": licenses["missing"]},
              "portable": {"file": zip_path.name, "bytes": zip_path.stat().st_size, "sha256": sha256(zip_path)},
              "setup": ({"status": status, "file": setup.name, "bytes": setup.stat().st_size, "sha256": sha256(setup)}
                        if status == "PASS" else {"status": status, "reason": setup})}
    (out / "assistant_build.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    write_components(licenses["components"], out, ver)
    write_manifest(out, ver, a.core, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
