# Spec Delta

## ADDED Requirements

### Requirement: 背景操作不改變使用者的前景視窗
以背景模式啟動或同步 Viewer 時，系統 MUST NOT 讓使用者的前景視窗改變，也 MUST NOT 以「先被搶走、再切回去」的方式處理。自動化測試、自我測試與畫面擷取 SHALL 在隔離桌面執行。背景模式 MUST NOT 加入固定的等待時間。

#### Scenario: 背景啟動時前景不變
- **WHEN** 使用者正在其他軟體中操作，系統以背景模式連續啟動 Viewer 30 次並以高頻率取樣前景視窗
- **THEN** 前景視窗一次都沒有變成 Viewer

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
系統 SHALL 只結束由本程式啟動且身分驗證相符的 Viewer 行程。擷取腳本被中斷時，它啟動的 Viewer MUST 隨之結束。系統 MUST NOT 結束使用者自行開啟的 Viewer，也 MUST NOT 以結束其他 Viewer 行程來解決問題。

#### Scenario: 擷取中斷
- **WHEN** 擷取腳本在執行中被強制結束
- **THEN** 它啟動的 Viewer 行程不再存在，下一次查詢狀態為未開啟

#### Scenario: 使用者自己開的 Viewer
- **WHEN** 使用者自行開著一個 Viewer，系統執行關閉或清理
- **THEN** 使用者的 Viewer 仍在執行
