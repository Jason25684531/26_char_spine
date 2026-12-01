# handoff-export Specification

## Purpose

定義精簡的交付資料夾內容與一份看得懂的驗收摘要，讓 CLI、Assistant 與 Skill 所有入口都使用同一個交付匯出，並只保留必要的參數。

## Requirements

### Requirement: 精簡的交付資料夾
系統 SHALL 提供單一的交付匯出，產生只含美術接手與驗收所需檔案的資料夾：Spine 3.8.99 的 `character.json`、`character.atlas` 與全部貼圖頁、分層 PNG、原始角色圖、每段動畫一個預覽動畫檔、一張視覺驗收總覽圖，以及一份繁體中文的驗收摘要。交付資料夾 MUST NOT 含有流程中間檔（遮罩、補圖輸入、露出範圍資料、執行狀態、版本歷史、Viewer 狀態、快取）。

#### Scenario: 交付資料夾內容
- **WHEN** 對一個完成的角色執行交付匯出
- **THEN** 資料夾只有 `spine/`、`layers/`、`preview/`、原圖、總覽圖與驗收摘要，檔案清單與驗收摘要中列的清單一致

#### Scenario: 可直接使用
- **WHEN** 以官方 Skeleton Viewer 3.8.99 開啟交付資料夾中的 `spine/character.json`
- **THEN** 角色與動畫正常顯示，不需要資料夾以外的任何檔案

#### Scenario: 含中文與空白的目的地
- **WHEN** 匯出到含中文與空白的路徑
- **THEN** 匯出成功且內容相同

### Requirement: 一份看得懂的驗收摘要
驗收摘要 SHALL 是單一檔案，以白話列出角色名稱、版本、動畫清單與長度、部件清單、品質檢查的通過與未通過項目、需要人工補畫的部位，以及交付資料夾的檔案清單；MUST NOT 要求讀者開啟其他 JSON 才能判斷是否通過。

#### Scenario: 有未通過項目
- **WHEN** 角色有品質檢查未通過的項目
- **THEN** 摘要的第一段就標示未通過，並列出是哪個部位、哪段動畫

### Requirement: 所有入口用同一個交付匯出
CLI、Assistant 的「匯出」與 Skill 的最後一步 MUST 使用同一個核心函式；一次完整流程結束時 SHALL 自動產生交付資料夾並在結果中回報其位置。

#### Scenario: 兩個入口結果相同
- **WHEN** 分別以 CLI 與 Assistant 匯出同一個角色
- **THEN** 兩個交付資料夾的檔案清單與內容相同

#### Scenario: 流程結束
- **WHEN** 一次完整流程成功結束
- **THEN** 結果包含交付資料夾的路徑

### Requirement: 參數只保留必要的
CLI MUST 移除只有單一可選值或已無作用的選項；Skill 的主要說明 SHALL 只列出日常操作需要的指令與參數（生成、Viewer、調整動畫參數、只修一個部件、檢查、還原、交付匯出），其餘進階選項只放在參考文件。既有專案與既有的日常指令 MUST 仍可使用。

#### Scenario: 無作用的選項
- **WHEN** 檢視 CLI 的說明
- **THEN** 沒有只剩一個可選值的選項，也沒有指定 Spine 版本的選項

#### Scenario: 主要說明的長度
- **WHEN** 檢視 SKILL.md 的指令段落
- **THEN** 日常操作的每一種情境只對應一條指令，進階選項以連結指向參考文件

#### Scenario: 既有專案
- **WHEN** 以新版開啟 v1.5.0 產生的工作目錄並執行交付匯出
- **THEN** 匯出成功
