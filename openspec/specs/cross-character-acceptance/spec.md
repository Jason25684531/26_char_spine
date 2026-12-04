# cross-character-acceptance Specification

## Purpose

規範 v1.3.0 如何在十張角色上逐張驗收拆補圖與動畫品質，並定義交付內容與各項狀態的誠實標示方式。

## Requirements

### Requirement: 先試點再批次
跨角色測試 SHALL 先以三張試點完成新舊引擎的 A/B 比較：一張 3D Q 版全身角色、一張 2D 全身角色、一張 2D 半身角色。記錄資源消耗與目視結果後，才處理其餘圖片。

#### Scenario: 試點未完成
- **WHEN** 三張試點圖尚未都有 A/B 紀錄
- **THEN** 批次執行拒絕啟動並指出缺少的紀錄

### Requirement: 批次依試點的實際品質決定
批次對每種畫風與構圖採用的引擎與配置 SHALL 依試點目視判定的結果決定，MUST NOT 只依報告檔案是否存在。某一畫風的試點失敗 MUST NOT 使其他畫風停止使用 See-through。

#### Scenario: 3D 試點失敗、2D 試點通過
- **WHEN** 3D Q 版試點的 See-through 補圖目視不通過，2D 試點通過
- **THEN** 批次中的 2D 角色仍使用 See-through，3D 角色的結論與依據寫入報告

#### Scenario: 報告存在但判定不通過
- **WHEN** 試點報告存在但目視判定為不通過或未判定
- **THEN** 批次不把該試點視為通過

### Requirement: 逐張驗收不取平均
十張角色 SHALL 各自有獨立的驗收結論。任一張的失敗 MUST 以該張的名稱列出，整體結論 MUST NOT 以平均分數或通過比例取代逐張結果。

#### Scenario: 一張失敗
- **WHEN** 十張中有一張的拆補圖目視不通過
- **THEN** 驗收報告列出該張與失敗的部件，整體不是 PASS

### Requirement: 每張角色的必要產出
每張可處理的角色 SHALL 產出完整的透明分層 PNG、可編輯的 Spine JSON、Idle 與 Happy 動畫預覽，以及拆補圖與動畫的品質報告。無法處理的角色 MUST 有明確的原因與狀態。

#### Scenario: 產出檢查
- **WHEN** 檢查某張角色的交付資料夾
- **THEN** 上述四類產出都存在，預覽標示為 Python Simulation Preview

### Requirement: 目視驗收必須實際看圖
拆補圖與動畫的美術結論 SHALL 以實際檢視部件圖、原圖重組、放大細節與動畫關鍵影格為依據，並保存被檢視的圖與判定紀錄。沒有實際檢視的項目 MUST 標為 NOT_TESTED。

#### Scenario: 只有數值
- **WHEN** 某張角色只有數值量測、沒有目視紀錄
- **THEN** 該張的美術品質為 NOT_TESTED

### Requirement: 人工補畫數量以同一方法前後比較
四張面試圖需人工補畫的部件數 SHALL 以同一計數方法在 v1.2.1 與 v1.3.0 各量一次並並列報告。目標為 6 個以下，未達成時 MUST 如實列出剩餘部件與原因。

#### Scenario: 未達目標
- **WHEN** v1.3.0 的人工部件數為 8
- **THEN** 報告寫明 8 與目標 6，該項為 FAIL，並列出這 8 個部件

### Requirement: 不以縮小動作或放寬門檻取得通過
驗收 MUST 使用 v1.2.1 凍結的門檻與正常的動作幅度。為了通過而調整門檻或降低幅度的結果 MUST NOT 被標為 PASS。

#### Scenario: 幅度被自我修正降低
- **WHEN** 某張角色的動畫幅度被降到下限才沒有露出補圖
- **THEN** 報告寫明幅度係數，該張動畫品質不是 PASS

### Requirement: 沒有針對特定圖片的寫死邏輯
程式 MUST NOT 依檔名或特定圖片決定部件座標、骨架、角色類型或動畫。

#### Scenario: 原始碼檢查
- **WHEN** 掃描主套件原始碼
- **THEN** 不含任何測試圖片的檔名或其專用座標

### Requirement: 既有測試不退步
v1.2.1 的 241 項測試 MUST 全部通過。See-through 整合、低顯存配置、半身角色與跨畫風 SHALL 各有不需要 GPU 即可執行的回歸測試。

#### Scenario: 沒有 GPU 的機器
- **WHEN** 在沒有 GPU 與 See-through 環境的機器執行測試
- **THEN** 既有 241 項與新增的回歸測試都能執行並通過

### Requirement: v1.3.0 交付獨立保存
v1.3.0 的交付內容 SHALL 存放在獨立位置，MUST NOT 覆蓋 v1.2.1 的交付物。內容包含 Skill 安裝 ZIP、十張角色的分層素材、GIF 預覽、Spine JSON、新舊版 A/B 比較、資源與時間紀錄、驗收報告、修正紀錄與美術品質總覽圖。

#### Scenario: 舊版仍在
- **WHEN** v1.3.0 交付建立完成
- **THEN** v1.2.1 的 ZIP 與交付目錄的雜湊與建立前相同

### Requirement: 狀態如實標示
每個驗收項目 SHALL 標為 PASS、FAIL、BLOCKED 或 NOT_TESTED 之一。只有試用版 Spine 時，原生專案驗收 MUST 為 BLOCKED。模擬預覽 MUST NOT 被當作 Spine 實際渲染的證據。有任何非 PASS 項目時，版本 MUST 只稱候選版本。

#### Scenario: 只有試用版 Spine
- **WHEN** 本機偵測到的 Spine 是試用版
- **THEN** 原生專案匯入、編輯與存檔三項為 BLOCKED，整體為候選版本
