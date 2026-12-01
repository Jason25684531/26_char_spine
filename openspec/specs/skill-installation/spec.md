# skill-installation Specification

## Purpose

規範 Character-to-Spine Skill 在 Windows 上的一鍵安裝、更新與移除，以及執行環境的位置，使 Skill 資料夾唯讀時仍能使用。

## Requirements

### Requirement: 一鍵安裝與環境檢查
安裝 SHALL 以一個指令完成：檢查 Python、Codex、內建圖像生成功能與 Spine，安裝 Skill 到代理工具會搜尋的位置，並建立獨立的執行環境。缺少依賴時 MUST 以中文說明缺什麼與怎麼補，MUST NOT 自動安裝付費軟體、取得授權或更改系統安全設定。

#### Scenario: 沒有安裝 Codex
- **WHEN** 執行安裝而找不到 Codex
- **THEN** Skill 與執行環境仍安裝完成，輸出以中文指出 Codex 未安裝與後果

### Requirement: 重複安裝、更新與移除
重複執行安裝 SHALL 得到相同結果；版本較新的安裝 MUST 取代舊的 Skill 並更新執行環境；移除 MUST 只刪除安裝時建立的 Skill 與執行環境，不刪除使用者的專案、圖片與輸出。

#### Scenario: 連續安裝兩次
- **WHEN** 同一版本安裝兩次
- **THEN** 第二次不報錯，檔案內容與第一次相同

#### Scenario: 移除
- **WHEN** 執行移除
- **THEN** Skill 與執行環境被刪除，專案資料夾內的檔案不變

### Requirement: 執行環境不依賴 Skill 資料夾可寫
啟動 SHALL 依序使用：已安裝且版本相符的共用執行環境、Skill 資料夾內的環境、目前專案內的環境；Skill 資料夾唯讀時 MUST 仍能執行。

#### Scenario: 沙盒內 Skill 唯讀
- **WHEN** 已用安裝指令建立共用執行環境，之後在 Skill 資料夾唯讀的沙盒內執行
- **THEN** 不需要網路也不需要再安裝，直接執行

### Requirement: 安裝 Skeleton Viewer 與可攜式 Java
安裝腳本 SHALL 提供選項，從官方來源下載 Skeleton Viewer 3.8.99 與可攜式 Java，核對 SHA-256 後放進共用執行環境。安裝 MUST NOT 修改 PATH 或系統環境變數、MUST NOT 需要系統管理員權限、MUST NOT 購買或取得任何授權。Viewer jar 與 Java MUST NOT 包含在發佈包內。

#### Scenario: 全新安裝
- **WHEN** 執行 `install.ps1 -Viewer`
- **THEN** Viewer jar 與可攜式 Java 下載並通過核對，`c2s doctor` 的 Java 與 Skeleton Viewer 兩項為 PASS

#### Scenario: 已有可用的 Java
- **WHEN** 機器上已有可用的 Java
- **THEN** 沿用它，不重複下載

#### Scenario: 使用自己的 jar
- **WHEN** 執行 `install.ps1 -Viewer -ViewerJar <路徑>`
- **THEN** 核對該檔案後複製到共用執行環境，不下載

#### Scenario: 下載失敗或雜湊不符
- **WHEN** 下載失敗或檔案的 SHA-256 不符
- **THEN** 刪除不完整的檔案，以中文說明原因與重試方式，Skill 的其他部分仍安裝完成

#### Scenario: 重新安裝
- **WHEN** 元件已安裝且雜湊正確時再次執行
- **THEN** 不重新下載；雜湊不正確時重新下載

#### Scenario: 記錄第三方元件
- **WHEN** 安裝完成
- **THEN** 授權文件列出 Skeleton Viewer 與 Java 的版本、來源與授權
