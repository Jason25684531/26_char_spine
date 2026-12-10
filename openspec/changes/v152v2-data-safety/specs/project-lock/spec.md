# Spec Delta

## ADDED Requirements

### Requirement: 匯出受專案鎖保護
APP 的匯出 SHALL 與其他寫入操作一樣取得專案鎖。專案正被另一個程式寫入時，匯出 MUST 回報被擋下且不產生交付資料夾。

#### Scenario: 另一個程式正在寫入時匯出
- **WHEN** 另一個程式持有某專案的寫入鎖，使用者在 APP 對同一專案按匯出
- **THEN** 匯出回報專案忙碌，沒有寫出任何交付檔案
