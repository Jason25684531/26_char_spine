# Proposal：v1.5.0 正式版收尾 → v1.5.1 Character-to-Spine Assistant（Windows 桌面程式）

## Why

v1.5.0 目前是 Release Candidate：核心功能有實測證據，但完整回歸沒跑完、最終安裝包沒重跑完整 Clean Install、Viewer 同步還有 4 項審查問題、缺 `gates.json` 與 `RELEASE_GATE.md`。美術要用這套流程，還必須會操作命令列與 Agent。本變更先把 v1.5.0 補到正式版，再做一個 Windows 桌面入口，讓美術拖入圖片、按一鍵生成，就在官方 Skeleton Viewer 看到會動的角色並用滑桿即時調整。

## 現況（2026-11-30 17:41 實測）

- 上一輪回歸停在 33／46 個測試檔、401 passed、2 failed（兩個失敗已修正並單獨重跑通過）。該輪執行途中程式被修改過，且有兩個批次行程同時在跑，結果不能當正式版證據，已全部停掉。
- `ponytail_review.md` 尚未處理：第 2～7 項（舊貼圖頁沒備份、`character*.png` 比對太寬、`JAVA_TOOL_OPTIONS` 路徑沒加引號、history 不清理、曲線邊界測試、`c2s export` 寫檔順序）。
- 核心已支援的動畫調整：`parts.json` 的 `motion_overrides.<動畫>.energy`（整體幅度）與 `motion_overrides.<動畫>.<角色類別>`（如 `hair`、`body` 的個別倍率）。動畫速度、表情變化沒有後端。
- 本機有 Claude Code 與 Codex CLI；PySide6、PyInstaller、Inno Setup 尚未安裝。

## What Changes

### Phase A｜v1.5.0 正式版

- 修正 `ponytail_review.md` 第 2～7 項，每項附自動化測試（多頁 Atlas 還原、精確檔名比對、含空白路徑、history 上限、曲線邊界、匯出寫檔順序）。
- 清除死碼與死檔（見下），再跑完整回歸：在獨立工作樹對單一 commit 跑全部測試檔，記錄 PASS／FAIL／SKIP。
- 重新驗收：官方 runtime 逐格比對 24 段、Viewer 新構圖下 24 段播放、熱更新、四句自然語言以獨立 headless session 實測（Claude Code；Codex 不可用時記 BLOCKED）、兩位獨立目視審查。
- 補齊 `qa_matrix.json`、`gates.json`、`RELEASE_GATE.md`、新的 `ACCEPTANCE_REPORT.md`；重新打包並對同一份最終 ZIP 做完整 Clean Install；原 RC 安裝包另存備份，不覆蓋。
- 必要 Gate 全過才標正式版並 archive `skill-v1-5-0-spine38-viewer`；否則維持 RC 並如實說明。

### 清理（先減後加）

- 由全專案稽核（ponytail-audit）列出死碼、死檔、過度設計，逐項以 grep 全樹（含測試、文件、字串引用）確認沒有使用者後刪除。已知候選：`tests/fixtures/spine43_keys.json`（4.x 鍵名清單，已無測試使用）、`spine_exporter` 與 `cli` 中只為 4.x 保留的參數、`scripts/dev/` 內沒有被任何流程或測試引用的一次性腳本、`build/` 等產物目錄。
- 不刪：歷史交付包、`output/v1.4.1/`、`docs/acceptance/` 既有證據、Spine Editor 橋接（授權到位後要用）。

### Phase B｜v1.5.1 Assistant

- 新套件 `character_to_spine_assistant`（PySide6）：依 `Ref_pic/UIUX_Sample.png` 的版面，含專案管理、角色與分層預覽、自動化階段、動畫類型、參數滑桿、操作按鈕、狀態與紀錄。
- UI 只呼叫既有核心（`pipeline`、`animation_builder`、`exposure`、`spine_exporter`、`viewer_bridge`、`doctor`），不複製運算邏輯；耗時工作在背景執行緒，可取消，失敗保留上一版。
- 滑桿只做有後端的三項：動作幅度（`energy`）、頭髮擺動（`hair`）、身體彈性（`body`）。動畫速度以新增的 `motion_overrides.<動畫>.speed` 支援（核心在產生關鍵格後縮放時間，幾行加測試）。表情變化沒有後端，不顯示。
- Agent Adapter：偵測 Claude Code／Codex CLI，用官方的非互動模式請它依 Skill 文件產生 `parts.json`；不存 Token；沒有 Agent 時，已有 `parts.json` 的專案照常可用，全新角色明確提示缺少服務。雲端生圖維持需使用者明確許可。
- 打包：PyInstaller onedir → Inno Setup 產生 `Character-to-Spine-Assistant-v1.5.1-Setup.exe`，另附 Portable ZIP。Viewer jar 與 Java 不隨包散布，首次啟動檢查並引導下載（沿用 `install.ps1 -Viewer` 的網址與雜湊）。
- 文件：`USER_GUIDE.md`（圖文）、架構與開發邏輯說明書 PDF、驗收報告、`RELEASE_GATE.md`、`SHA256SUMS.txt`、`LICENSES.md`，全部放在 `output/v1.5.1/`。

### 不做

Mesh、IK、新動畫系統、內嵌 Viewer、Spine Editor 即時控制、4.x 匯出；不 push、不合併 main、不改寫 Git 歷史。

## Capabilities

### New Capabilities

- `viewer-sync-safety`：多頁還原、精確檔名、含空白路徑、history 上限、匯出寫檔順序。
- `release-completion`：單一 commit 的完整回歸、Gate 檔、最終 ZIP 的 Clean Install、死碼清理的確認方式。
- `desktop-assistant`：桌面 UI 的版面、階段依賴、滑桿與後端對應、背景工作、專案保護。
- `agent-adapter`：偵測與呼叫 Claude Code／Codex 產生 `parts.json`，無 Agent 時的行為。
- `windows-installer`：onedir 與安裝程式、首次啟動檢查、第三方元件不重新散布、解除安裝不刪專案。

### Modified Capabilities

無（`motion_overrides.speed` 是新增欄位，寫在 `desktop-assistant` 的需求內）。

## Impact

- **程式**：`viewer_bridge.py`、`spine_exporter.py`、`animation_builder.py`（speed）、`cli.py`；新增 `src/character_to_spine_assistant/`、`packaging/`（spec 與 .iss）、`scripts/release/` 的 gate 與打包腳本；刪除經確認的死碼死檔。
- **相依**：新增選用群組 `assistant`（PySide6-Essentials）與建置用 PyInstaller、Inno Setup。核心 Skill 的執行期相依不變。
- **分支**：`feat/v1-5-1-desktop-assistant`（自 `9b82039`）。Phase A 的修正先成為一個 commit，v1.5.0 正式版由該 commit 的獨立工作樹建置與驗收；`feat/v1-5-0-spine38-viewer` 快轉到該 commit。
- **時間**：20:00 截止。來不及完成的驗收一律標 NOT_TESTED 或 BLOCKED，交付物標 RC，不以未跑完的結果充當通過。
