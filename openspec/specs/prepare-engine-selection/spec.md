# prepare-engine-selection Specification

## Purpose

規範 Prepare 階段如何在 See-through 與原有引擎之間選擇、比較與退回，確保導入新引擎不會讓任何部件的品質低於舊版，並支援單一部件的重做與人工覆寫。

## Requirements

### Requirement: 可選擇引擎且預設自動
Prepare SHALL 提供三種引擎模式：只用原有引擎、只用 See-through、自動。未指定時為自動，使用者 MUST NOT 需要手動切換模型或編輯 `parts.json` 才能完成流程。

#### Scenario: 預設執行
- **WHEN** 使用者只執行 `c2s run <圖片>`
- **THEN** 流程自行決定每個部件採用哪個引擎並完成

#### Scenario: 指定原有引擎
- **WHEN** 使用者指定原有引擎
- **THEN** 輸出與 v1.2.1 對同一輸入的輸出相同

### Requirement: 逐部件比較，不採用較差的結果
自動模式 SHALL 對每個部件比較兩個引擎的結果，只在 See-through 的結果通過既有品質判定且不劣於原有引擎時採用，否則保留原有引擎的結果。比較依據與結論 MUST 寫入報告。既有門檻 MUST NOT 因此放寬。

#### Scenario: 新結果較差
- **WHEN** 某部件的 See-through 結果在接縫或可見像素保留上劣於原有結果
- **THEN** 該部件採用原有結果，報告記錄兩者的量測值與退回原因

#### Scenario: 新結果通過
- **WHEN** 某部件原本列為需人工修補，See-through 結果通過數值判定
- **THEN** 該部件進入待目視判定狀態，不直接標為通過

### Requirement: 補圖與自動拆圖各自驗證
See-through 的補圖能力與自動拆圖能力 SHALL 分別驗證並分別記錄結論。其中一項不可用時，另一項 MUST 仍可單獨使用。

#### Scenario: 自動拆圖不可用
- **WHEN** 某張圖無法由圖層自動分出四肢
- **THEN** 部件定義改用既有方式，補圖仍使用 See-through 的結果

### Requirement: 目視判定決定最終狀態
採用 See-through 像素的部件 SHALL 產出對照圖供目視判定。未經目視判定的部件 MUST NOT 被標為 PASS。目視判定不通過的部件 MUST 撤回並退回原有引擎的結果。

#### Scenario: 尚未目視
- **WHEN** 部件數值通過但沒有目視判定紀錄
- **THEN** 驗證報告中該項為 NOT_TESTED

#### Scenario: 目視不通過
- **WHEN** 目視判定指出補完區域殘留遮擋物
- **THEN** 該部件退回原有結果並列入人工修補清單

### Requirement: 單一部件重做不影響其他部件
使用者 SHALL 能指定單一部件重新拆圖或補圖。重做後，其他部件的圖層檔案與原圖 MUST 逐位元組不變。

#### Scenario: 只重做後髮
- **WHEN** 使用者只對後髮部件要求以 See-through 重做
- **THEN** 後髮圖層更新，其他圖層的雜湊與重做前相同

### Requirement: 人工覆寫優先並保留
使用者提供的人工修補圖 SHALL 優先於任何引擎的結果，重跑任何引擎 MUST NOT 覆蓋它。

#### Scenario: 已有人工修補的部件
- **WHEN** 某部件已有人工修補圖，之後以 See-through 重跑整張圖
- **THEN** 該部件仍使用人工修補圖

### Requirement: 失敗的修正有次數上限並留下紀錄
同一部件的同一種失敗 SHALL 最多嘗試三種不同的修正策略。用盡後 MUST 標為阻礙並繼續處理其他部件。每次嘗試的配置、失敗原因與前後比較 MUST 保存。

#### Scenario: 三種策略都失敗
- **WHEN** 某部件連續三種策略都未通過
- **THEN** 該部件列為需人工修補，紀錄中有三次嘗試的策略與結果，流程繼續

### Requirement: 雲端生成不再自動執行
Skill 的標準流程 MUST NOT 自動呼叫雲端影像生成。既有的雲端生成匯入指令 SHALL 保留，僅在使用者明確要求時使用，且仍受既有的許可規則約束。

#### Scenario: 標準流程
- **WHEN** 使用者以一條指令處理一張圖
- **THEN** 過程中沒有任何雲端影像生成請求

#### Scenario: 使用者明確要求
- **WHEN** 使用者明確要求以雲端生成補某個部件且已給許可
- **THEN** 既有的登記、匯入、判定流程可照常使用
