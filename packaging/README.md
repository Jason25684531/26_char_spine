# Assistant 打包

```
.venv/Scripts/python scripts/release/build_assistant.py [--out output/v<版本>]
```

需要：`.venv` 內的 PySide6-Essentials、PyInstaller；Inno Setup 6（`ISCC.exe` 在 PATH 或 `%LOCALAPPDATA%\Programs\Inno Setup 6\`）。沒有 ISCC 時仍產生 Portable ZIP，Setup.exe 標 BLOCKED 並印出原因。版本取自 `character_to_spine.__version__`。

| 檔案 | 作用 |
|---|---|
| `launch.py` | PyInstaller 入口，呼叫 `character_to_spine_assistant.app.main` |
| `assistant.spec` | onedir、無主控台；收進兩個套件、取樣器 jar、Skill 文件；排除 tkinter 與用不到的 Qt 模組、OpenCV ffmpeg、Pillow AVIF |
| `assistant.iss` | 每使用者安裝（不需管理員），預設 `%LOCALAPPDATA%\Programs\Character-to-Spine Assistant`；解除安裝只刪程式目錄 |

產物：onedir 在 `build/assistant/dist/Character-to-Spine-Assistant/`；`<out>/` 下有 Portable ZIP、Setup.exe、`assistant_build.json`（大小、秒數、SHA-256）。

## Bundle 內的固定位置

程式內以 `Path(sys._MEIPASS)`（= `<安裝目錄>/_internal`）為根：

| 路徑 | 內容 |
|---|---|
| `character_to_spine/tools/spine38-sampler.jar` | 本專案的 3.8 取樣器（套件資料，`importlib.resources` 照常可用） |
| `skill/SKILL.md` | Skill 主文件 |
| `skill/references/*.md` | Agent Adapter 需要的 `parts-format.md` 等 |

## 內容掃描

建置後自動掃描 onedir，連 exe 內嵌的 `.pyc` 也解開。擋下：第三方 `.jar`（取樣器除外）、`java.exe`／`javaw.exe`／`jvm.dll`、模型權重、這台建置機的專案與家目錄路徑；文字檔與本專案模組另擋任何 `C:\Users\…`、`C:\Project\…` 樣式路徑與金鑰樣式字串。第三方 DLL 與模組只擋本機路徑（Qt 的 PEM 字串、PIL 內嵌字型、numpy 的 CI 建置路徑會誤中通用樣式）。

## 驗證流程用的替身

正式套件還沒寫好時，可把一個含 `character_to_spine_assistant/app.py`（有 `main()`）的資料夾設成 `C2S_BUILD_PATH`，它會排在 `src` 前面被打包。正式建置不要設。
