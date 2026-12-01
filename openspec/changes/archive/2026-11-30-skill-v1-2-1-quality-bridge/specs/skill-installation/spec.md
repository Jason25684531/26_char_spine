# Spec Delta

## Purpose

規範 Character-to-Spine Skill 在 Windows 上的一鍵安裝、更新與移除，以及執行環境的位置，使 Skill 資料夾唯讀時仍能使用。

## ADDED Requirements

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
