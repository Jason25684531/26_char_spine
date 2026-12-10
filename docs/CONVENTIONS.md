# 專案目錄與命名規範

`python scripts/release/check_layout.py` 會檢查下列規則，違反時列出項目並以結束碼 1 結束。為什麼要有規範：產出物與腳本在每一版都會變多，沒有固定位置就分不出哪些是現行的、哪些可以刪。

## 目錄

| 位置 | 放什麼 | 版控 |
|---|---|---|
| `src/character_to_spine/` | 核心與 `c2s` 指令列 | 是 |
| `src/character_to_spine_assistant/` | 桌面 APP | 是 |
| `skills/character-to-spine/` | Codex 與 Claude Code 共用的 Skill（`SKILL.md`、`references/`、`scripts/`、`install.ps1`） | 是 |
| `tests/` | 自動化測試 | 是 |
| `scripts/release/` | 發佈流程會用到的腳本：測試、批次、關卡、打包、Skill 建置、交付組裝、目錄檢查 | 是 |
| `scripts/dev/` | 開發與分析用的腳本：量測、比較表、文件轉 PDF、文件流程圖 | 是 |
| `packaging/` | PyInstaller 與 Inno Setup 的設定、授權全文 | 是 |
| `docs/` | 現行文件與文件用圖（見下方 `docs/` 一節） | 根目錄的 `.md` 與圖片資料夾是 |
| `openspec/` | 規格與變更提案 | 是，圖片、影片與壓縮檔除外 |
| `examples/` | 測試輸入：`real/` 是面試四張原圖與 `parts.json`，`synthetic/`、`generalization/` 是測試角色 | 個別加入追蹤 |
| `Ref_pic/` | 測試素材、參考影片、面試原始資料 | 否（體積大） |
| `output/` | 執行產生的素材與交付物 | 否 |
| `dist/` | 打包好的 Skill | 否 |

## `output/`

```
output/<版本>/<用途>/<角色>/
```

| 欄位 | 規則 | 例 |
|---|---|---|
| 版本 | `v` 加版本號，含小數點 | `v1.4.0` |
| 用途 | 只能是 `acceptance`、`experiment`、`review`、`deliverable` | `acceptance` |
| 角色 | 圖片檔名（不含副檔名） | `人物 拷贝` |

`output/` 頂層另外只允許：

| 名稱 | 用途 |
|---|---|
| `_archive/` | 舊結構的素材，附 `MANIFEST.md`。只搬移不刪除，是否刪除由使用者決定 |
| `test_runs/` | `scripts/release/run_tests.py` 的檢查點 |
| `<版本>/src/` | 該版本驗收用的輸入（原圖、`parts.json`、補圖紀錄），放在版本資料夾下 |

交付組裝（`scripts/release/assemble.py`）把交付物放在 `output/<交付標籤>/`，例如 `output/v1.5.2_v2/`，底下有 `build/`、`characters/`、`PoC-extras/` 與交付資料夾。這個結構目前不符合上面的版本格式與用途清單，`check_layout.py` 會把它列出來。規則要跟著改還是交付位置要改，還沒有決定。

## `scripts/`

- 每支腳本都要被程式、測試、Skill 或文件引用。沒有引用的腳本不得存在。
- 檔名不含版本號。跨版本的差異用參數或設定檔表達（例：`batch.py --config <batch.json>`、`assemble.py` 的 `LABEL`）。
- 腳本內不得寫測試圖檔名或角色專用座標（與 `src/` 相同的掃描規則）。

## `docs/`

| 位置 | 內容 | 版控 |
|---|---|---|
| `docs/ARCHITECTURE.md` | 公開版架構說明，PoC 的 `Architecture.pdf` 原稿 | 是 |
| `docs/ARCHITECTURE_INTERNAL.md` | 開發者版架構說明，Developer-Master 的 `Architecture.pdf` 原稿 | 是 |
| `docs/USER_GUIDE.md` | 使用手冊，`User-Guide.pdf` 原稿 | 是 |
| `docs/USAGE.md` | `c2s` 指令列參考 | 是 |
| `docs/KNOWN_ISSUES.md`、`docs/DECISIONS.md`、`docs/ROADMAP.md`、`docs/CONVENTIONS.md`、`docs/REQUIREMENTS.md` | 已知問題、決策紀錄、現況與下一步、目錄規範、需求 | 是 |
| `docs/img/`、`docs/assets/`、`docs/motion/` | 文件用圖、README 用圖、參考影片的動作分析 | 是 |
| `docs/acceptance/<版本>/` | 該版本的驗收報告、比較表、設定檔與證據圖 | 否，隨 Developer-Master 交付 |
| `docs/handoff/`、`docs/reference/` | 交接文件、說明用 PDF | 否 |

- 現行文件只有一份，檔名不帶版本號。PDF 由 `scripts/dev/md_to_pdf.py` 印在原稿旁，不進版控。
- 驗收文件中的數字都要能指到同一個資料夾或 `output/` 內的來源檔。
- 現行文件與 Skill 中寫到的專案內路徑必須存在。`check_layout.py` 檢查 `scripts/`、`src/`、`skills/`、`tests/` 開頭的路徑，範圍是它的 `CURRENT_DOCS` 清單加上 `skills/**/*.md`。

## 工作目錄（`c2s run` 的輸出）

每個產出的用途、分類與刪掉的後果，見 [ARCHITECTURE_INTERNAL.md](ARCHITECTURE_INTERNAL.md) 第 14 節。給使用者的版本在 [USER_GUIDE.md](USER_GUIDE.md) 第 16 節。
