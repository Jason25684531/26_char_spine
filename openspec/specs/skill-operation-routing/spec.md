# skill-operation-routing Specification

## Purpose

規定 Skill 與 CLI 對既有角色的每種操作各用哪一個指令，避免以完整重新生成代替局部更新，並只執行可信位置的 CLI。

## Requirements

### Requirement: 每種操作有固定指令
系統 SHALL 為下列操作各提供一個指令，Skill 文件 MUST 只以該指令完成該操作：全新角色（完整生成）、速度或多個參數調整（單次增量更新）、Mesh 調整、指定部件補圖、品質檢查（唯讀）、版本還原、匯出。現況（v1.5.2 PoC）：文件與指令一致有測試；Claude Code／Codex 自然語言入口實測沒有通過（3 個入口 0 通過，其餘未測）。

#### Scenario: 同時調整多個參數
- **WHEN** Agent 被要求把既有角色的 happy 幅度改成 120%、idle 速度改成 0.8
- **THEN** 只執行一次增量更新，圖層檔案的雜湊不變

#### Scenario: 只修一個部件
- **WHEN** Agent 被要求只重做一個部件
- **THEN** 其他部件的圖層雜湊不變

### Requirement: 既有角色不被無意重新生成
對已經完整產生過的工作目錄執行完整生成 MUST 需要明確的重新生成選項；沒有該選項時系統 MUST 拒絕並說明應使用的指令。

#### Scenario: 對既有角色執行完整生成
- **WHEN** 對已有成果的工作目錄執行完整生成而沒有加重新生成選項
- **THEN** 指令不改動任何檔案，訊息列出調參數、補圖等對應指令

### Requirement: Skill 與 APP 共用同一核心與版本
Skill SHALL 透過已安裝的 CLI 執行，CLI 與 APP 使用同一份核心；Skill 啟動時 MUST 核對 CLI 版本，不符時說明如何更新。

#### Scenario: 版本不符
- **WHEN** Skill 的版本與已安裝 CLI 的版本不同
- **THEN** 操作不執行，訊息說明兩個版本與更新方式

#### Scenario: 沒有安裝 CLI
- **WHEN** 找不到已安裝的 CLI
- **THEN** 訊息說明需要先安裝 APP 或可攜版，不嘗試自行下載或建置核心

### Requirement: Skill 更新有備份與還原
Skill 的安裝與更新 SHALL 先備份目的地既有的同名 Skill 並提供還原；MUST NOT 刪除使用者既有的 Skill 資料夾或其中的執行環境。

#### Scenario: 更新既有 Skill
- **WHEN** 目的地已有舊版 Skill 時執行更新
- **THEN** 舊版被完整備份，更新後可用還原指令回到舊版

### Requirement: 只執行可信位置的 CLI
Skill 的啟動腳本 SHALL 只從明確設定、安裝檔登記的位置、或交付資料夾內固定的相對位置取得 `c2s`；MUST NOT 掃描家目錄或其他資料夾尋找同名執行檔。

#### Scenario: 來源不明的同名執行檔
- **WHEN** Skill 的上層資料夾或其子資料夾裡有一個不是由安裝檔或交付資料夾提供的 `c2s.exe`
- **THEN** 啟動腳本不執行它，並說明如何指定正確的位置

### Requirement: 防誤重生檢查工作狀態與既有成果
完整生成的保護 SHALL 依工作狀態與已存在的正式成果（圖層、部件資料、骨架）判斷，MUST NOT 只看骨架輸出檔是否存在；拒絕訊息 MUST 如實描述專案是完成還是中斷。

#### Scenario: 有圖層但還沒輸出骨架
- **WHEN** 對已有圖層成果、尚未輸出骨架的工作目錄執行完整生成而沒有加重新生成選項
- **THEN** 指令拒絕且不改動任何檔案；加上重新生成選項時先備份

#### Scenario: 完成的專案
- **WHEN** 對已完成的專案執行完整生成
- **THEN** 拒絕訊息不說它上次中斷
