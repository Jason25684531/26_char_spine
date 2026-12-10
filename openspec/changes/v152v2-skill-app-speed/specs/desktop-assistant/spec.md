# Spec Delta

## ADDED Requirements

### Requirement: 還原與人工替換可從介面使用
Assistant SHALL 讓使用者從介面執行版本還原、還原上一版網格、以自己修好的圖替換部件，以及重新補一個部件。介面上 MUST NOT 有被停用並標示尚未開放的控制項。

#### Scenario: 還原上一版
- **WHEN** 專案有上一個發佈版本，使用者按版本還原
- **THEN** Viewer、動畫參數與網格回到上一版

#### Scenario: 人工替換一個部件
- **WHEN** 使用者選一個部件與一張修好的圖並套用
- **THEN** 只有該部件被改寫，被純度檢查擋下時顯示原因且部件維持原狀

#### Scenario: 沒有尚未開放的控制項
- **WHEN** 自動化測試列出主視窗所有控制項
- **THEN** 沒有任何控制項處於「尚未開放」的停用狀態

### Requirement: 高品質專案的進度顯示正確
High Quality 專案完成補圖階段後，Assistant SHALL 把該階段顯示為完成，進度 MUST 前進到後面的階段。

#### Scenario: 高品質專案生成中
- **WHEN** High Quality 專案已完成重建、正在做品質檢查
- **THEN** 狀態顯示的目前階段是品質檢查，不是修復細節

### Requirement: 補圖沒有變化時明確回報
重新補一個部件的結果與目前的圖層相同時，Assistant SHALL 告訴使用者沒有變化，MUST NOT 顯示為已更新。

#### Scenario: 本機重新補圖得到相同結果
- **WHEN** 使用者對一個部件重新補圖，產出的圖層與目前的逐位元相同
- **THEN** 訊息說明沒有變化，沒有產生新的發佈版本
