# path-portability Specification

## Purpose

讓交付的程式不綁定開發機的路徑，安裝位置、工具位置與專案位置都可以變動，並能在沒有任何既有設定的全新使用者環境完成首次啟動。

## Requirements

### Requirement: 不綁定開發機路徑
交付的程式、Skill 與安裝包 MUST NOT 含有開發機的絕對路徑、磁碟代號假設或使用者名稱。

#### Scenario: 內容掃描
- **WHEN** 掃描安裝包與 Skill 包的內容
- **THEN** 找不到開發機的專案路徑、工具路徑與使用者名稱

### Requirement: 安裝位置、工具位置與專案位置都可變
Assistant 與 CLI SHALL 在下列情況正常運作：自訂安裝位置；路徑含中文、英文或空白；專案在與程式不同的磁碟；專案資料夾被搬移；Java 與 Viewer 由自動偵測取得或由使用者指定既有位置。現況（v1.5.2 PoC）：中文與空白路徑、隔離設定檔首次啟動、指定既有 jar 已驗證；第二顆磁碟沒有實測也沒有記為 BLOCKED，APP 環境頁的「指定既有」沒有操作過。

#### Scenario: 含中文與空白的安裝路徑
- **WHEN** 安裝到含中文與空白的資料夾後開啟既有角色並同步
- **THEN** Viewer 顯示更新

#### Scenario: 專案搬移
- **WHEN** 把專案資料夾搬到另一個含中文與空白的路徑後開啟
- **THEN** 預覽、參數套用、同步、還原與匯出都成功

#### Scenario: 指定既有工具
- **WHEN** 使用者在環境設定指定既有的 Java 與 Viewer 檔案
- **THEN** 環境檢查顯示通過，開啟 Viewer 成功

#### Scenario: 不同磁碟
- **WHEN** 電腦有第二個磁碟，專案放在第二個磁碟
- **THEN** 全部功能正常；電腦只有一個磁碟時本情境記為 BLOCKED

### Requirement: 全新使用者環境
系統 SHALL 在沒有任何既有設定的 Windows 使用者設定目錄下完成首次啟動與環境引導；美術 MUST NOT 需要安裝 Python、設定 PATH 或操作命令列。

#### Scenario: 沒有既有設定
- **WHEN** 以一個空的使用者設定目錄啟動安裝後的程式
- **THEN** 主視窗出現，環境檢查列出各元件狀態與可直接按下的處理方式
