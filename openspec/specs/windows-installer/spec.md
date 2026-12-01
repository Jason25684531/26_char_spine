# windows-installer Specification

## Purpose

提供不需系統管理員權限、可選安裝路徑的 `Character-to-Spine-Assistant-v1.5.1-Setup.exe`，安裝 Assistant 與共用核心；Skeleton Viewer、Java、See-through 與補圖模型不隨包散布，改由使用者同意後下載核對或指定既有路徑，解除安裝不動使用者專案，並附繁體中文使用說明。

## Requirements

### Requirement: Windows 安裝程式
發佈 SHALL 提供 `Character-to-Spine-Assistant-v1.5.1-Setup.exe`，內含以資料夾形式打包的 Assistant 與共用核心；安裝不需要系統管理員權限、可選擇安裝路徑、建立開始功能表捷徑。使用者 MUST NOT 需要自行安裝 Python、修改 PATH 或輸入命令。

#### Scenario: 全新安裝後啟動
- **WHEN** 在沒有專案原始碼的位置安裝並啟動
- **THEN** 主視窗出現，環境檢查列出各元件狀態

#### Scenario: 安裝到含中文與空白的路徑
- **WHEN** 安裝路徑含中文與空白
- **THEN** 程式可啟動並開啟既有角色

### Requirement: 第三方元件不重新散布
安裝包 MUST NOT 內含 Skeleton Viewer、Java、See-through 或補圖模型；這些元件由程式在使用者同意後從官方來源下載並核對 SHA-256，或由使用者指定既有路徑。

#### Scenario: 內容掃描
- **WHEN** 掃描安裝包的內容
- **THEN** 沒有 Viewer jar、Java 執行環境、模型權重、金鑰樣式字串與開發機的絕對路徑

### Requirement: 解除安裝不動使用者專案
解除安裝 MUST 只移除程式本身，MUST NOT 刪除使用者的角色專案與輸出。

#### Scenario: 解除安裝
- **WHEN** 解除安裝
- **THEN** 安裝目錄被移除，使用者的專案資料夾內容不變

### Requirement: 安裝包驗收
最終安裝包 SHALL 在不依賴專案原始碼與開發環境的位置完成：安裝、首次啟動、開啟既有角色、Viewer 開啟與播放、參數調整後同步、還原、匯出。安裝包重新產生後 MUST 重跑。結果、commit 與 SHA-256 寫入驗收報告。

#### Scenario: 打包後的程式實跑
- **WHEN** 以安裝後的程式開啟一個既有角色並調整動作幅度
- **THEN** Viewer 在同一行程內顯示更新，狀態區顯示同步成功

#### Scenario: 安裝程式建置工具不可用
- **WHEN** 無法建置 Setup.exe
- **THEN** 交付可攜式 ZIP，Setup.exe 一項標為 BLOCKED 並說明原因

### Requirement: 使用說明與架構說明書
發佈 SHALL 附繁體中文的使用說明（安裝與啟動、首次設定 Agent 與 Viewer、匯入圖片並生成、調整動畫與即時同步、局部補圖／還原／匯出／常見問題），以及一份 PDF 的製作與開發邏輯及架構說明書；畫面截圖 MUST 來自實際執行的程式。

#### Scenario: 交付資料夾
- **WHEN** 打開 `output/v1.5.1/`
- **THEN** 可以找到安裝程式、使用說明、架構說明書 PDF、驗收報告、Release Gate、授權說明與雜湊清單
