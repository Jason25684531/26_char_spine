# Assistant 打包

```
.venv/Scripts/python scripts/release/build_assistant.py [--out output/v<版本>]
```

需要：`.venv` 內的 PySide6-Essentials、PyInstaller；Inno Setup 6（`ISCC.exe` 在 PATH 或 `%LOCALAPPDATA%\Programs\Inno Setup 6\`）。沒有 ISCC 時仍產生 Portable ZIP，Setup.exe 標 BLOCKED 並印出原因。版本取自 `character_to_spine.__version__`。

| 檔案 | 作用 |
|---|---|
| `launch.py` | PyInstaller 入口：讓每個子程式都帶 `CREATE_NO_WINDOW`（視窗程式呼叫 claude／codex、java、git 時不跳出命令列視窗），再呼叫 `character_to_spine_assistant.app.main` |
| `assistant.spec` | onedir、無主控台；收進兩個套件、取樣器 jar、Skill 文件；排除 tkinter 與用不到的 Qt 模組、OpenCV ffmpeg、Pillow AVIF、建置機 PATH 上給 Qt 用的 OpenSSL |
| `assistant.iss` | 每使用者安裝（不需管理員），預設 `%LOCALAPPDATA%\Programs\Character-to-Spine Assistant`；捷徑的開始位置是「文件\Character-to-Spine」；解除安裝只刪程式目錄，使用者的專案保留 |
| `licenses/` | LGPLv3 與 GPLv3 全文（取自本機 Git for Windows 附的 FSF 原文），以及 `Qt-third-party/`（Qt DLL 內含的第三方元件與 `opengl32sw.dll` 的授權全文、`NOTICE.md`、`components.json`）。建置時與 Python、PyInstaller、各套件的授權檔一起放進 onedir 的 `licenses/`，清單寫在 `licenses/INDEX.txt`；有 Qt DLL 沒在 `components.json` 判斷過、或隨附套件沒列在 `LICENSES.md`，建置失敗 |
| `collect_qt_notices.py` | 換 Qt（PySide6）版本時手動執行，從 Qt 官方原始碼重新收集 `licenses/Qt-third-party/`（需要網路；用法見檔頭）。建置不執行它 |

產物：onedir 在 `build/assistant/dist/Character-to-Spine-Assistant/`；`<out>/` 下有 Portable ZIP、Setup.exe、`assistant_build.json`（大小、秒數、SHA-256、授權收集結果）。試建時 `--out` 指到暫存資料夾，不要覆蓋 `output/v<版本>/` 裡保留的安裝包。

## Bundle 內的固定位置

程式內以 `Path(sys._MEIPASS)`（= `<安裝目錄>/_internal`）為根：

| 路徑 | 內容 |
|---|---|
| `character_to_spine/tools/spine38-sampler.jar` | 本專案的 3.8 取樣器（套件資料，`importlib.resources` 照常可用） |
| `skill/SKILL.md` | Skill 主文件 |
| `skill/references/*.md` | Agent Adapter 需要的 `parts-format.md` 等 |

## 內容掃描

建置後自動掃描 onedir，連 exe 內嵌的 `.pyc` 也解開。擋下：第三方 `.jar`（取樣器除外）、`java.exe`／`javaw.exe`／`jvm.dll`、給 Qt 用的 OpenSSL（`libssl-3-x64.dll`、`libcrypto-3-x64.dll`）、模型權重、這台建置機的專案與家目錄路徑；文字檔與本專案模組另擋任何 `C:\Users\…`、`C:\Project\…` 樣式路徑與金鑰樣式字串。第三方 DLL 與模組只擋本機路徑與使用者名稱（Qt 的 PEM 字串、PIL 內嵌字型、numpy 的 CI 建置路徑會誤中通用樣式）。

建好的 onedir、Portable ZIP 或 Skill zip 都可以再用 `scripts/release/scan_paths.py <路徑>...` 單獨掃描。

## 驗證流程用的替身

正式套件還沒寫好時，可把一個含 `character_to_spine_assistant/app.py`（有 `main()`）的資料夾設成 `C2S_BUILD_PATH`，它會排在 `src` 前面被打包。正式建置不要設。
