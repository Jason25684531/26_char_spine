# Spec Delta

## ADDED Requirements

### Requirement: 背景操作不改變使用者的前景視窗
背景模式 SHALL 一律在隔離桌面啟動 Viewer；系統 MUST NOT 在使用者桌面提供背景模式，MUST NOT 以「先被搶走、再切回去」的方式處理。自動化測試、自我測試與畫面擷取 SHALL 在隔離桌面執行。使用者明確要求開啟時才在使用者桌面以一般方式開啟。背景模式 MUST NOT 加入固定的等待時間。現況（v1.5.2 PoC）：v1.5.1 的 Viewer 擷取曾有 31 次啟動中 6 次搶到前景視窗；之後是否已完全解決未驗證。

#### Scenario: 背景啟動時前景不變
- **WHEN** 系統以背景模式啟動 Viewer
- **THEN** Viewer 在隔離桌面執行，程式沒有呼叫任何改變前景視窗的系統功能

#### Scenario: 不在使用者桌面做原型
- **WHEN** 檢視本輪的驗證紀錄
- **THEN** 沒有在使用者正在工作的桌面重複啟動 Viewer 的測試

#### Scenario: 同步時前景不變
- **WHEN** Viewer 已開啟，系統同步新的輸出
- **THEN** 前景視窗不變

#### Scenario: 沒有固定等待
- **WHEN** 量測背景啟動到回傳結果的時間
- **THEN** 不包含與視窗出現無關的固定等待

### Requirement: 找不到視窗時回報實際狀態
背景啟動後找不到 Viewer 視窗或行程已結束時，系統 SHALL 回報對應的非通過狀態與原因，MUST NOT 回報為已開啟。

#### Scenario: 行程啟動後立刻結束
- **WHEN** Viewer 行程啟動後在視窗出現前結束
- **THEN** 回傳狀態不是通過，訊息說明行程已結束

### Requirement: 工作階段身分
Viewer 工作階段紀錄 SHALL 包含專案、行程 ID 與建立時間、所在桌面、是否由本程式啟動。查詢狀態時 MUST 以實際行程與視窗狀態驗證紀錄，並回報所在桌面。在隔離桌面執行的 Viewer MUST NOT 被回報為使用者桌面上已開啟的 Viewer。

#### Scenario: 隔離桌面的 Viewer
- **WHEN** 擷取腳本在隔離桌面開著某專案的 Viewer，使用者在 Assistant 對同一專案按下開啟 Viewer
- **THEN** 系統不回報「已開啟」，而是在使用者桌面開啟一個看得到的 Viewer

#### Scenario: 紀錄過期
- **WHEN** 紀錄中的行程 ID 已被其他程式重用
- **THEN** 狀態回報為未開啟並清除紀錄，不對該行程做任何操作

### Requirement: 只清理自己啟動的行程
系統 SHALL 只結束由本程式啟動且身分驗證相符的 Viewer 行程。擷取腳本被中斷時，它啟動的 Viewer 與其子行程 MUST 隨之結束；用來做到這點的行程群組 MUST 只含本程式啟動的行程。`c2s viewer close` 與「同一角色不重複開啟」只作用於本程式啟動、且在使用者桌面上的 Viewer。系統 MUST NOT 結束使用者自行開啟的 Viewer，也 MUST NOT 以結束其他 Viewer 行程來解決問題。

#### Scenario: 擷取中斷
- **WHEN** 擷取腳本在執行中被強制結束
- **THEN** 它啟動的 Viewer 行程不再存在，下一次查詢狀態為未開啟

#### Scenario: 使用者自己開的 Viewer
- **WHEN** 使用者自行開著一個 Viewer，系統執行關閉或清理
- **THEN** 使用者的 Viewer 仍在執行
