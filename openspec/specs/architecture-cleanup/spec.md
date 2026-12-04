# architecture-cleanup Specification

## Purpose

清理過時程式時要先做引用檢查、刪除後跑回歸，並維持 Assistant、CLI 與 Skill 所有入口共用同一套核心、正式輸出只有 Spine 3.8.99。

## Requirements

### Requirement: 刪除前有引用檢查，刪除後有回歸
清理 SHALL 只刪除在全專案（程式、測試、腳本、Skill、打包設定、進入點、字串引用）都找不到引用的程式與檔案；每一項 MUST 記錄檢查方式與結果，刪除後 MUST 跑回歸測試。不得為了減少行數刪除必要測試或仍被使用的功能。現況（v1.5.2 PoC）：兩批清理有紀錄與回歸；稽核列出的 `scripts/release/generalization.py` 以資料夾名稱判斷的寫死路徑仍在，`cleanup.md` 沒有記錄保留原因。

#### Scenario: 清理紀錄
- **WHEN** 清理完成
- **THEN** `docs/acceptance/v1.5.1_final/cleanup.md` 逐項列出刪了什麼、引用檢查的指令與結果、刪除的行數，以及刪除後的回歸結果

#### Scenario: 有疑慮的項目
- **WHEN** 某個項目只有字串或動態引用、無法確定是否使用
- **THEN** 保留該項目並在紀錄中註明原因

### Requirement: 所有入口共用同一套核心
Assistant、CLI、Claude Code 與 Codex SHALL 透過同一套核心函式完成拆圖、補圖、骨架、動畫、露出範圍、匯出與 Viewer 同步；Assistant MUST NOT 另有一份這些邏輯的複本。

#### Scenario: 同一操作兩個入口結果相同
- **WHEN** 對同一份工作目錄複本，分別用 CLI 與 Assistant 服務層套用相同的參數
- **THEN** 兩邊產生的 `character.json` 與貼圖頁內容相同

### Requirement: 只輸出 Spine 3.8.99
正式輸出 SHALL 只有 Spine 3.8.99；4.x 專用的輸出路徑 MUST 移除或封存為僅供歷史比對的工具，不得出現在使用說明的正式流程。

#### Scenario: 預設輸出版本
- **WHEN** 不指定版本執行匯出
- **THEN** `character.json` 的 `skeleton.spine` 是 `3.8.99`
