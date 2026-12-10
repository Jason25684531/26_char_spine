# Spec Delta

## ADDED Requirements

### Requirement: 局部替換不重做其他部件的補圖
對已完成的專案替換單一部件時，系統 MUST NOT 重新執行其他部件的補圖候選融合。其他部件的補圖來源紀錄與圖層 MUST 與替換前相同。

#### Scenario: 替換一個部件
- **WHEN** 對已完成的專案替換一個部件
- **THEN** 其他部件的候選融合沒有被執行，它們的圖層雜湊與補圖來源紀錄不變
