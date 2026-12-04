## ADDED Requirements

### Requirement: v1.5.0 發佈包內容
發佈包 SHALL 以 `Character-to-Spine-v1.5.0.zip` 交付，由既有的打包指令產生，內容包含：全部角色的 Spine 3.8.99 JSON、Atlas、貼圖頁與原始分層 PNG；更新後的 Skill 安裝包（含 Viewer 開啟與同步功能）；v1.4.1 與 v1.5.0 的差異報告；完整測試紀錄；官方 Viewer 實際播放與同步的證據；最終驗收報告；`README`、`CHANGELOG`、`LICENSES.md` 與列出每個檔案雜湊的 `SHA256SUMS.txt`。

#### Scenario: 每個角色的資料夾
- **WHEN** 打開發佈包內某個角色的資料夾
- **THEN** 可以找到 `character.json`、`character.atlas`、`character.png`、`images/`、`validation_report.json` 與該角色的 Viewer 證據

#### Scenario: 雜湊清單
- **WHEN** 依 `SHA256SUMS.txt` 核對解壓後的檔案
- **THEN** 全部相符

### Requirement: 發佈包不含機密與無權散布的內容
發佈包 MUST NOT 包含 API Key、Token、個人設定、機密資料、開發機的絕對路徑，也 MUST NOT 包含 Skeleton Viewer、Java 或其他無權重新散布的第三方程式。

#### Scenario: 內容掃描
- **WHEN** 打包後掃描發佈包
- **THEN** 沒有第三方的 `.jar`（本專案自己的取樣器除外）、沒有金鑰樣式的字串、沒有開發機使用者目錄或磁碟路徑

### Requirement: Clean Install Test
打包後 SHALL 在獨立的全新資料夾執行：解壓縮最終 ZIP、執行安裝、執行 doctor、執行一個全新生成案例與一個既有資產遷移案例、確認 Viewer 自動開啟、測試動畫與 PNG 更新、執行最終回歸測試、確認 ZIP 內容與測試的版本一致。任何一步失敗時 Clean Install 為 FAIL。

#### Scenario: 全新位置安裝並執行
- **WHEN** 在不含原始碼的全新資料夾解壓並安裝
- **THEN** doctor 沒有 FAIL，全新生成案例與遷移案例都產生 3.8.99 輸出並在官方 Viewer 顯示，動畫與 PNG 的同步在 Viewer 不重啟下生效

#### Scenario: 不依賴開發機路徑
- **WHEN** 安裝後的執行環境不含專案原始碼目錄
- **THEN** 全部指令仍可執行

#### Scenario: 版本一致
- **WHEN** 比對受測的 ZIP 與最終交付的 ZIP
- **THEN** 兩者的 SHA-256 相同，`c2s --version` 為 1.5.0
