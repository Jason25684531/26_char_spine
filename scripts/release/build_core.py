"""把 src/character_to_spine 的專有核心模組用 Cython 編成原生 .pyd，產生一份「編譯後套件」給 PyInstaller 打包。
入口（__init__、__main__）保留為最小 .py；providers 等子套件的 __init__ 同樣保留，其餘模組一律編譯。
原始碼以相對路徑餵給 Cython，所以 .pyd 內不含開發機的絕對路徑（發布包稽核才會命中 0）。

python scripts/release/build_core.py --out build/core [--only repair_log,ownership] [--quiet]
  → <out>/character_to_spine/*.pyd（已編譯模組的 .py 與 .c 一併移除），回傳編譯結果 JSON
需要 C 編譯器（Windows：MSVC Build Tools；setuptools 會自動尋找 VS 2022）。
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG = "character_to_spine"
KEEP = {"__init__", "__main__"}  # 入口保留為 .py


def proprietary_modules(src_dir):
    """要編譯的模組：src 下所有 .py 的 posix 相對路徑，排除入口 __init__／__main__。"""
    src_dir = Path(src_dir)
    return sorted(p.relative_to(src_dir).as_posix() for p in src_dir.rglob("*.py")
                  if p.name.split(".")[0] not in KEEP)


def compile_package(out_dir, only=None, exclude=None, quiet=True):
    """把整個套件複製到 <out_dir>/character_to_spine，編譯指定（或全部專有）模組為 .pyd，移除它們的 .py 與 .c。
    exclude 內的模組名維持 .py（目前 Cython 無法編譯者）。回傳 {"out", "compiled", "excluded", "kept_source"}。"""
    from Cython.Build import cythonize
    from setuptools import Extension
    from setuptools.dist import Distribution

    src_dir = ROOT / "src" / PKG
    out_root = Path(out_dir).resolve()
    out_pkg = out_root / PKG
    shutil.rmtree(out_pkg, ignore_errors=True)
    # 不複製 __pycache__／.pyc：那是原始碼的 bytecode，co_filename 還帶開發機絕對路徑（發布包稽核會命中）
    shutil.copytree(src_dir, out_pkg, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"))  # 含 tools/*.jar

    excl = {m.strip() for m in exclude or ()}

    def leaf(rel):
        return rel[:-3].replace("/", ".").split(".")[-1]
    rels = [r for r in proprietary_modules(src_dir) if r.endswith(".py") and leaf(r) not in excl]
    if only:
        wanted = {m.strip() for m in only}
        rels = [r for r in rels if leaf(r) in wanted or r[:-3].replace("/", ".") in wanted]
    import os
    cwd = Path.cwd()
    os.chdir(out_root)  # cythonize 的相對來源、.pyd 內的來源路徑、--inplace 都以 out_root 為基準
    try:
        exts = []
        for rel in rels:
            modname = f"{PKG}." + rel[:-3].replace("/", ".")  # character_to_spine.ownership
            exts.append(Extension(modname, [f"{PKG}/{rel}"]))  # 相對路徑：.pyd 內不帶絕對路徑
        ext_modules = cythonize(exts, language_level=3, quiet=quiet,
                                compiler_directives={"language_level": 3, "annotation_typing": False},
                                build_dir="_cython")
        dist = Distribution({"name": PKG, "ext_modules": ext_modules})
        dist.script_args = ["build_ext", "--inplace", "--build-temp", "_build_temp"]
        if quiet:
            dist.script_args += ["--quiet"]
        dist.parse_command_line()
        dist.run_commands()
    finally:
        os.chdir(cwd)

    compiled = []
    for rel in rels:
        py = out_pkg / rel
        pyd = list(py.parent.glob(py.stem + ".*.pyd")) + list(py.parent.glob(py.stem + ".pyd"))
        if not pyd:
            raise RuntimeError(f"{rel} 沒有產生 .pyd（編譯失敗）")
        py.unlink()  # 移除對應的 .py
        compiled.append(rel)
    for c in out_pkg.rglob("*.c"):  # 移除 Cython 產生的 .c
        c.unlink()
    shutil.rmtree(out_root / "_cython", ignore_errors=True)
    shutil.rmtree(out_root / "_build_temp", ignore_errors=True)
    kept = [p.relative_to(out_pkg).as_posix() for p in out_pkg.rglob("*.py")]
    return {"out": str(out_pkg), "compiled": sorted(compiled), "excluded": sorted(excl), "kept_source": sorted(kept)}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Cython 編譯核心套件")
    ap.add_argument("--out", default=str(ROOT / "build" / "core"))
    ap.add_argument("--only", help="只編這些模組（逗號分隔的模組名，例如 repair_log,ownership）")
    ap.add_argument("--exclude", help="這些模組維持 .py（目前 Cython 無法編譯者，例如 preview）")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args(argv)
    result = compile_package(a.out, a.only.split(",") if a.only else None,
                             a.exclude.split(",") if a.exclude else None, quiet=not a.verbose)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
