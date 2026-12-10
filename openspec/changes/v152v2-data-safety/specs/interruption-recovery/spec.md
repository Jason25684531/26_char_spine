# Spec Delta

## ADDED Requirements

### Requirement: 做完的高品質專案續跑時不重做
已完成的 High Quality 專案在輸入沒有改變時以 `--resume` 執行，系統 MUST 判定為已完成並跳過所有階段，MUST NOT 改寫任何圖層。續跑時沒有指定品質模式的 High Quality 專案 MUST NOT 被當成 Standard 重做。

#### Scenario: 高品質專案再跑一次
- **WHEN** 一個做完的 High Quality 專案在輸入不變下執行 `c2s run <圖> --quality high --resume`
- **THEN** 所有階段都被跳過，圖層檔的雜湊與執行前相同

#### Scenario: 續跑時沒帶品質模式
- **WHEN** 一個做完的 High Quality 專案執行 `c2s run <圖> --resume`，沒有帶 `--quality`
- **THEN** 專案不被改寫成 Standard，圖層檔的雜湊與執行前相同

### Requirement: 續跑指紋涵蓋實際使用的人工修補資料夾
判斷拆圖階段能不能跳過時，系統 SHALL 以流程實際讀取的人工修補資料夾內容計算指紋，包含部件清單與圖片放在不同資料夾的情況。

#### Scenario: 部件清單在別的資料夾
- **WHEN** 以 `--parts` 指定另一個資料夾的部件清單，在那個資料夾的人工修補資料夾放入修好的圖，再以 `--resume` 執行
- **THEN** 拆圖階段重做，修好的圖出現在圖層中

### Requirement: 重新生成前的備份包含人工修補資料夾
`--regenerate` 改寫既有成果前所做的備份 SHALL 包含圖片旁的人工修補資料夾，還原備份後圖層與來源紀錄 MUST 一致。

#### Scenario: 備份後還原
- **WHEN** 對一個有已採用補圖的專案執行 `--regenerate`，再從備份還原
- **THEN** 人工修補資料夾的內容與 `--regenerate` 之前相同
