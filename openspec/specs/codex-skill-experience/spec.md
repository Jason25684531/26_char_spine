# codex-skill-experience Specification

## Purpose

規範 Character-to-Spine Skill 在 Codex 上的使用體驗：安裝一個 Skill、輸入一條 Command 就完成全流程，圖像生成能力以實測結果為準，使用者不需要寫 JSON、開多個終端機或選擇模型。

## Requirements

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

### Requirement: 自然語言操作含 Viewer 同步
Skill SHALL 讓 Agent 以一句自然語言完成下列四類操作，並在完成後讓官方 Viewer 顯示最新結果。Claude Code 與 Codex MUST 使用同一份 Skill 與同一個核心，MUST NOT 各有一套運算流程。

#### Scenario: 生成角色
- **WHEN** 使用者說「將 hero.png 拆圖、補圖、建立骨架，生成 Idle 與 Happy，完成後直接在 Skeleton Viewer 顯示」
- **THEN** Agent 檢查環境、完成生成、輸出 3.8.99 JSON 與 Atlas、開啟 Viewer，並回報驗收狀態

#### Scenario: 修改動畫
- **WHEN** 使用者說「讓 Happy 的動作幅度增加 20%，保持原本角色外觀，並同步更新預覽」
- **THEN** 只有動畫改變，圖片的 SHA-256 不變，Viewer 在不重啟的情況下顯示新動畫

#### Scenario: 局部修改
- **WHEN** 使用者說「只修正後髮破圖，不要重新製作其他部件，完成後更新 Viewer」
- **THEN** 只有後髮部件的圖片改變，其他部件的 SHA-256 不變，Viewer 同步顯示

#### Scenario: 自行驗收
- **WHEN** 使用者說「檢查所有動畫是否有白縫、破洞、圖層錯位、跳動或異常，修正後重新驗收」
- **THEN** Agent 對全部動畫執行檢查，定位並修正可自行修正的問題，重新驗收，回報每段動畫的狀態與無法自行解決的項目

### Requirement: 自主流程不把技術問題交回使用者
Skill 的流程 SHALL 依序為：理解需求、檢查環境與既有資產、執行必要的生成或局部修改、輸出 3.8.99 JSON、產生 Atlas、開啟或同步 Viewer、自動品質檢查、發現問題後定位修正並重驗、交付。Agent MUST 只在需要授權、外部權限、不可逆操作或無法自行排除的環境限制時才詢問使用者。

#### Scenario: 缺少 Viewer
- **WHEN** 流程中發現沒有安裝 Viewer
- **THEN** Agent 依說明執行安裝後繼續；無法安裝時該步驟回報 BLOCKED，其餘照常完成

#### Scenario: 雲端生圖需要許可
- **WHEN** 補圖需要把角色圖交給雲端生成而使用者未曾許可
- **THEN** Agent 不上傳，改用本機補圖來源，並在回報中說明
