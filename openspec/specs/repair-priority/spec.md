# repair-priority Specification

## Purpose

TBD - created by archiving change animation-liveliness. Update Purpose after archive.

## Requirements

### Requirement: 需人工部件的修補優先順序
系統 SHALL 對每個需人工修補的部件量測動畫中補圖的實際最大露出量，依此排序輸出修補清單。每個部件 MUST 附三格對照圖（原圖該區域、目前圖層、動畫中露出最多的影格）與修補建議。

#### Scenario: 依露出量排序
- **WHEN** 對完成的工作目錄產生修補報告
- **THEN** `repair_priority.md` 中的部件依露出量由大到小排列，數字與重算結果一致，每個部件都有對照圖

#### Scenario: 不會露出的部件
- **WHEN** 某個需人工部件在動畫中完全沒有露出
- **THEN** 列為低優先，建議可保留草稿
