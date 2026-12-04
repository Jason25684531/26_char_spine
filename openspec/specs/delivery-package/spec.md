# delivery-package Specification

## Purpose

規定發佈資料夾的結構與內容（安裝包、各角色可直接使用的成品、兩份報告與檔案清單），內容全部取自實際輸出、可重複產生且不含機密或無權散布的檔案，讓收到的人不看原始碼也能安裝、執行、檢視成品並理解做法。

## Requirements

### Requirement: 發佈資料夾結構固定且自我說明
發佈資料夾 SHALL 以編號的頂層資料夾區分快速開始、安裝包、角色成品、報告與驗收證據，根目錄 MUST 有一份說明每個資料夾用途與第一步該做什麼的文件。

#### Scenario: 第一次打開
- **WHEN** 收件者打開發佈資料夾
- **THEN** 根目錄的說明文件列出每個資料夾的用途，以及安裝與執行的第一條指令

### Requirement: 每個角色的成品可直接使用
每個角色的資料夾 SHALL 包含 Spine JSON 與圖片、分層圖、每段動畫的預覽、驗收結果與剩餘的人工項目；預覽 MUST 標示為模擬而非 Spine 算圖。

#### Scenario: 檢視一個角色
- **WHEN** 打開某個角色的資料夾
- **THEN** 可以找到 Spine JSON、圖片、每段動畫的預覽與一份該角色的狀態說明

### Requirement: 內容全部來自實際輸出
發佈資料夾的每個檔案 SHALL 複製自實際的執行輸出或專案檔案；MUST NOT 包含手工修改的成品、模型權重、開發機的絕對路徑或未通過項目的替代檔。

#### Scenario: 沒有原生專案檔
- **WHEN** 沒有完整版 Spine 而無法產生原生專案檔
- **THEN** 發佈資料夾不放任何替代檔，說明文件標明這一項的狀態與原因

### Requirement: 兩份報告
發佈資料夾 SHALL 包含迭代報告與交付說明報告的 PDF：迭代報告 MUST 以圖表與各版本的實際算圖說明修正與優化；交付說明報告 MUST 說明製作邏輯、流程架構與執行方式。

#### Scenario: 迭代報告的圖
- **WHEN** 閱讀迭代報告
- **THEN** 每個版本至少有一張取自該版本實際輸出的圖，圖旁標示版本與來源

### Requirement: 發佈包可重複產生並有清單
發佈資料夾 SHALL 由一條指令從實際輸出產生，並附一份列出每個檔案來源與雜湊的清單。

#### Scenario: 重新產生
- **WHEN** 輸出沒有變動時再執行一次產生指令
- **THEN** 清單中的雜湊不變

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
