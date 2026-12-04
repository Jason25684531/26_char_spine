# Spec Delta

## Purpose

規範 Character-to-Spine Skill 在 Codex 上的使用體驗：安裝一個 Skill、輸入一條 Command 就完成全流程，圖像生成能力以實測結果為準，使用者不需要寫 JSON、開多個終端機或選擇模型。

## ADDED Requirements

### Requirement: 一條 Command 完成全流程
安裝 Skill 後，使用者在 Codex 提供角色圖片並輸入一條 Command，系統 SHALL 完成角色分析、拆圖、補圖、圖層檢查、骨架、Idle／Happy 動畫與 Spine 輸出，並回報每一項驗證狀態。使用者 MUST NOT 被要求手動編寫 JSON、操作多個終端機、提供 API Key 或選擇圖像模型。

#### Scenario: 新使用者第一次使用
- **WHEN** 使用者照 README 解壓 Skill、在 Codex 輸入文件記載的一條 Command 與圖片路徑
- **THEN** 流程跑完，產出分層 PNG、Spine JSON、動畫預覽與驗證報告，過程中使用者只回答過雲端處理許可這一個問題

#### Scenario: 只要拆補圖
- **WHEN** 使用者只要求「將 hero.png 自動拆補圖」
- **THEN** 流程在圖層與補圖報告產出後停止，不建立骨架與動畫

### Requirement: 圖像生成能力以實測為準
流程使用生成式補圖前 SHALL 以一次真實呼叫確認內建圖像生成工具能產生檔案；只看到 ImageGen 的 Skill 文件存在 MUST NOT 視為可用。不可用或呼叫失敗時，流程 MUST 退回本機補圖並照實回報阻礙，MUST NOT 自動改用需要 API Key 的付費 API 或 CLI fallback，也 MUST NOT 自行下載其他模型。

#### Scenario: 內建工具不可用
- **WHEN** 環境沒有內建圖像生成工具，或呼叫回傳錯誤
- **THEN** 回報寫明實際錯誤，其餘流程以 v1.1 的方式完成，被遮擋部件列為 `needs_manual`

#### Scenario: 在 Claude Code 執行
- **WHEN** 同一個 Skill 在沒有圖像生成工具的 Claude Code 執行
- **THEN** 流程與 v1.1.0 相同，可以完成，回報說明生成式補圖未執行

### Requirement: 自然語言局部修改
使用者以自然語言指定部件、補圖範圍或動畫調整時，系統 SHALL 只重做受影響的步驟，並在回報列出改了什麼、哪些保持不變。

#### Scenario: 指定部件重補
- **WHEN** 使用者說「請重新補齊吉他後方的身體，其他部件保持不變」
- **THEN** 只有身體部件重新補圖，回報列出該部件的新判定與未變動的部件

#### Scenario: 只輸出 Spine
- **WHEN** 使用者說「請輸出 Spine 動畫專案」而工作目錄已有動畫
- **THEN** 只執行匯出與驗證；沒有完整版 Spine 時 `.spine` 專案記為 BLOCKED，Spine JSON 照常交付

### Requirement: 原生 Spine 專案不得以替代品充當
回報與交付清單中，`.spine` 原生專案 SHALL 只在經合法完整版 Spine 匯入、編輯、儲存並重新開啟驗證後才記為 PASS；Spine JSON 與 Python 模擬預覽 MUST NOT 被稱為 Spine 原生專案。

#### Scenario: 沒有授權
- **WHEN** 環境沒有完整版 Spine
- **THEN** 該項為 BLOCKED，交付清單註明缺少的是授權，不是功能
