# repair-risk Specification

## Purpose
在 prepare 階段以實測值（`hidden_ratio`、`holdout_error`、`contour_hidden`）判定每個被遮擋部件的補圖是否可靠並輸出補圖遮罩；不可靠且在動畫中露出超過門檻的部件改標 `needs_manual` 並列入 `repair_tasks.md`，不宣稱補圖成功。

## Requirements

### Requirement: 補圖可靠度以實測值判定
prepare SHALL 對每個有被遮擋區域的部件記錄 `hidden_ratio`、`holdout_error`、`contour_hidden` 與 `occluders`，並輸出補圖遮罩。被遮擋面積超過 35% 的部件 MUST 標記 `repair_reliable: false` 並只在動畫露出範圍內補圖，是否為 `needs_manual` 由露出範圍內的補圖是否通過判定決定；其餘部件在 `holdout_error` 或 `contour_hidden` 超過門檻時 MUST 標記 `repair_reliable: false`。例外：地面影子（`role: ground`）被擋住的區域 MUST 以看得見的影子的典型 RGBA 平塗，標為可靠的 `auto_repaired`；影子範圍內顏色與透明度都不像影子、又連到身體附近的像素 MUST 改歸最近的身體部件。

#### Scenario: 單色部件可靠
- **WHEN** 被遮擋的部件是單一顏色
- **THEN** `holdout_error` 接近 0，`repair_reliable` 為 true

#### Scenario: 高紋理部件不可靠
- **WHEN** 被遮擋的部件是高對比的細紋理（例如條紋）
- **THEN** `holdout_error` 超過門檻，`repair_reliable` 為 false

#### Scenario: 影子被腳擋住
- **WHEN** 半透明的地面影子有一部分被不透明的腳擋住
- **THEN** 影子圖層被擋住的區域與看得見的影子同色同透明度，不會補成腳形的不透明色塊

#### Scenario: 被遮住的輪廓
- **WHEN** 部件範圍的輪廓線有一大段落在被遮擋區
- **THEN** `contour_hidden` 反映該比例，超過門檻時 `repair_reliable` 為 false

#### Scenario: 大面積被遮但露出範圍補得好
- **WHEN** 部件被遮擋面積超過 35%，而露出範圍內的補圖通過動畫品質與圖層雜訊判定
- **THEN** 該部件不是 `needs_manual`，紀錄中保留 `hidden_ratio` 與 `repair_reliable: false`，並註明補圖只適用於所列動畫

#### Scenario: 大面積被遮且露出範圍補不好
- **WHEN** 部件被遮擋面積超過 35%，而露出範圍內的補圖未通過判定
- **THEN** 該部件為 `needs_manual`

### Requirement: 不可靠且會露出的補圖不得宣稱成功
refine 之後，`repair_reliable` 為 false 且動畫中露出超過門檻的部件 MUST 改為 `needs_manual`，並出現在 `repair_tasks.md`，原因中列出實測的露出比例。

#### Scenario: 不可靠補圖露出
- **WHEN** 一個不可靠的部件，在三輪修正後動畫中仍露出補圖
- **THEN** 狀態為 `needs_manual`，`manual_repairs` 檢查為 BLOCKED
