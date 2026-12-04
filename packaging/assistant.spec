# PyInstaller：Character-to-Spine Assistant（onedir、視窗程式）。由 scripts/release/build_assistant.py 呼叫。
# Bundle 內固定位置（sys._MEIPASS = <安裝目錄>/_internal）：
#   character_to_spine/tools/spine38-sampler.jar
#   skill/SKILL.md、skill/references/*.md      （Agent Adapter 讀 parts-format.md）
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent
SKILL = ROOT / "skills" / "character-to-spine"
# C2S_BUILD_PATH：驗證打包流程時放替身套件的資料夾，排在 src 前面；正式建置不設
PATHEX = [p for p in (os.environ.get("C2S_BUILD_PATH"), str(ROOT / "src")) if p]
sys.path[:0] = PATHEX  # collect_submodules 在 Analysis 之前執行，要先看得到這兩個套件

datas = [(str(SKILL / "SKILL.md"), "skill"), (str(SKILL / "references" / "*.md"), "skill/references")]
datas += collect_data_files("character_to_spine", includes=["tools/spine38-sampler.jar"])
datas += collect_data_files("character_to_spine_assistant", excludes=["**/*.md", "**/__pycache__/*"])
hidden = collect_submodules("character_to_spine") + collect_submodules("character_to_spine_assistant")


def core_imports():
    """核心原始碼用到的外部模組。核心編成 .pyd 後 PyInstaller 看不到它的 import（實測 c2s.exe 找不到 PIL.Image），
    所以從 src 的原始碼列出來當 hiddenimports；`from PIL import Image` 這種子模組也要列。"""
    import ast
    import importlib.util
    names = set()
    for f in (ROOT / "src" / "character_to_spine").rglob("*.py"):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                names |= {node.module, *(f"{node.module}.{a.name}" for a in node.names)}

    def exists(name):
        try:
            return importlib.util.find_spec(name) is not None
        except (ImportError, ValueError, AttributeError):
            return False
    return sorted(n for n in names if not n.startswith("character_to_spine") and exists(n))


hidden += core_imports()

# Essentials 版本身沒有 WebEngine／3D，列出來是防止日後換成完整 PySide6 時被帶進來
# psutil、yaml：產品不用；建置機剛好裝了時會被 numpy 的選用匯入帶進來（實測：授權檢查因此失敗）
EXCLUDES = ["tkinter", "_tkinter", "unittest", "pydoc_data", "pytest", "matplotlib", "scipy", "pandas", "torch", "IPython",
            "psutil", "yaml", "_yaml",
            "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.Qt3DInput", "PySide6.Qt3DLogic", "PySide6.Qt3DAnimation",
            "PySide6.Qt3DExtras", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
            "PySide6.QtWebChannel", "PySide6.QtWebSockets", "PySide6.QtQuick", "PySide6.QtQuick3D", "PySide6.QtQuickWidgets",
            "PySide6.QtQuickControls2", "PySide6.QtQml", "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets",
            "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtDesigner",
            "PySide6.QtHelp", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtBluetooth", "PySide6.QtPositioning",
            "PySide6.QtSensors", "PySide6.QtSerialPort", "PySide6.QtNfc", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets"]

a = Analysis([str(ROOT / "packaging" / "launch.py")], pathex=PATHEX, datas=datas, hiddenimports=hidden,
             excludes=EXCLUDES, noarchive=False)
# 核心與 Assistant 不讀寫影片、不用 AVIF：拿掉 OpenCV 的 ffmpeg（39 MB）與 Pillow 的 AVIF 外掛（7.5 MB）。
# PyInstaller 的 QtNetwork hook 會把建置機 PATH 上的 OpenSSL（libssl-3-x64 等，例如 Git for Windows 附的）收進來給
# qopensslbackend 用：內容隨建置機而變、也沒有附它的授權，拿掉（Qt 另有 Schannel 後端；Python 的 libssl-3.dll 不受影響）
a.binaries = [b for b in a.binaries
              if not Path(b[0]).name.startswith(("opencv_videoio_ffmpeg", "_avif", "libssl-3-x64", "libcrypto-3-x64"))]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Character-to-Spine-Assistant", console=False,
          upx=False, debug=False, strip=False)

# c2s.exe：console CLI，與 APP 共用同一份（可能已編譯的）核心。D 線的 Skill 經它完成檢查操作。
# 兩個 Analysis 收到的相同第三方二進位在 COLLECT 時以目的檔名去重，不會重複佔空間。
cli_a = Analysis([str(ROOT / "packaging" / "c2s_launch.py")], pathex=PATHEX,
                 datas=collect_data_files("character_to_spine", includes=["tools/spine38-sampler.jar"]),
                 hiddenimports=collect_submodules("character_to_spine") + core_imports(), excludes=EXCLUDES, noarchive=False)
cli_a.binaries = [b for b in cli_a.binaries
                  if not Path(b[0]).name.startswith(("opencv_videoio_ffmpeg", "_avif", "libssl-3-x64", "libcrypto-3-x64"))]
cli_exe = EXE(PYZ(cli_a.pure), cli_a.scripts, [], exclude_binaries=True, name="c2s", console=True,
              upx=False, debug=False, strip=False)

coll = COLLECT(exe, cli_exe, a.binaries, a.datas, cli_a.binaries, cli_a.datas, upx=False,
               name="Character-to-Spine-Assistant")
