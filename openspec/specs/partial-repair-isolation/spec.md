# partial-repair-isolation Specification

## Purpose

讓局部補圖預設只寫入使用者指定的部件，需要擴大範圍時先回報影響範圍並取得明確同意，局部修正後的整體畫面仍要保持完整。

## Requirements

### Requirement: 局部補圖預設只寫指定部件
只修正指定部件時，系統 SHALL 只改寫該部件的圖層、遮罩與補圖結果以及必要的貼圖與匯出檔；其他部件的 PNG、遮罩、補圖結果、`rig.json` 與 `animations.json` MUST 保持逐位元不變。

#### Scenario: 替換一個部件
- **WHEN** 以一張修好的 PNG 取代部件 A
- **THEN** 部件 A 以外的每一個圖層檔、遮罩檔與補圖紀錄的雜湊都與操作前相同，`rig.json` 與 `animations.json` 的雜湊也相同

#### Scenario: 經由 CLI 與 Assistant
- **WHEN** 分別用 CLI 與 Assistant 做同一個局部替換
- **THEN** 兩個入口都符合上一個情境

### Requirement: 先回報影響範圍，明確同意才擴大
局部修正若會讓其他部件的露出補圖圈需要更新，系統 SHALL 先算出受影響的部件並在結果中列出，預設不寫入；使用者明確選擇擴大時才更新這些部件。

#### Scenario: 有相鄰部件受影響
- **WHEN** 替換部件 A 會讓部件 B 的補圖圈需要更新，且沒有選擇擴大
- **THEN** 結果列出部件 B，部件 B 的檔案不變

#### Scenario: 選擇擴大
- **WHEN** 同一操作加上擴大選項
- **THEN** 部件 A 與結果所列的受影響部件被更新，其餘部件仍不變

### Requirement: 局部修正後的畫面仍然完整
局部修正完成後，系統 SHALL 對被修改的部件及其相鄰部件執行快速驗證；若不擴大會造成動畫露出沒有內容的區域，結果 MUST 明確指出並建議擴大，不得回報為沒有問題。

#### Scenario: 不擴大會露出空白
- **WHEN** 替換後相鄰部件有動畫會露出、但沒有補圖的區域
- **THEN** 結果的狀態不是通過，並指出是哪個部件、哪段動畫
