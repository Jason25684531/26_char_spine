# Spec Delta

## MODIFIED Requirements

### Requirement: 使用者圖片不外傳
處理測試集的任何步驟 MUST NOT 把使用者提供的圖片傳送到外部服務，除非使用者已對該角色明確許可雲端圖像生成，且許可已記錄在該角色的來源紀錄中。泛化測試執行器本身 MUST NOT 發出任何對外的網路請求；經許可的雲端處理只能由 Agent 層的內建圖像生成工具進行，並在報告中揭露。

#### Scenario: 執行完整測試
- **WHEN** 執行器處理 origin 為 user 的案例
- **THEN** 過程中沒有任何對外的網路請求

#### Scenario: 未許可的角色
- **WHEN** 某個 origin 為 user 的角色沒有雲端處理許可紀錄
- **THEN** 該角色只經過本機流程，報告中生成式補圖一欄為 NOT_TESTED

#### Scenario: 已許可的角色
- **WHEN** 某個角色有許可紀錄並使用了生成式補圖
- **THEN** 報告列出該角色哪些部件經過雲端生成
