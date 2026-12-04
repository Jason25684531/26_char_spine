# analysis-cache Specification

## Purpose

把通過驗證的 AI 圖片解析結果持久化成快取，相同輸入再次解析時不重複呼叫 Agent，圖片、設定或版本改變時快取自動失效，也可手動重新解析。

## Requirements

### Requirement: 解析結果快取
系統 SHALL 把通過驗證的 AI 圖片解析結果持久化；快取鍵 MUST 至少包含原始圖片的 SHA-256、圖片尺寸、分析設定、提示版本、Provider、模型、`parts.json` 格式版本與分析演算法版本。相同鍵再次解析時 MUST 直接使用快取，不呼叫 Agent。

#### Scenario: 同一張圖再次解析
- **WHEN** 以相同條件對同一張圖片第二次要求解析
- **THEN** 不呼叫任何 Agent，得到與第一次相同的 `parts.json`，並回報為快取命中

#### Scenario: 檔名相同但內容不同
- **WHEN** 另一張內容不同但檔名相同的圖片要求解析
- **THEN** 不使用前一張的結果

### Requirement: 快取失效
鍵中任何一項改變（包含提示版本與格式版本）時，舊結果 MUST NOT 被使用；未通過驗證的結果 MUST NOT 寫入快取。

#### Scenario: 提示版本更新
- **WHEN** 提示版本改變後解析同一張圖
- **THEN** 重新呼叫 Agent

#### Scenario: 驗證失敗
- **WHEN** Agent 的輸出沒有通過核心驗證
- **THEN** 快取中沒有這筆結果

### Requirement: 手動重新解析
系統 SHALL 提供明確的重新解析入口以略過快取；一般的參數調整、局部補圖與匯出 MUST NOT 需要重新解析。

#### Scenario: 手動重新解析
- **WHEN** 使用者選擇重新解析
- **THEN** 呼叫 Agent 並以新結果更新快取

#### Scenario: 調整參數
- **WHEN** 對已解析的角色調整動畫參數
- **THEN** 沒有任何 Agent 呼叫

### Requirement: 一次解析、本機驗證
初次解析 SHALL 以一次 Agent 呼叫取得完整的結構化結果，並由本機程式驗證格式；能由本機程式推得的資訊（骨架、補圖需求、露出範圍）MUST NOT 再次詢問 AI。系統 SHALL 記錄每次操作的 Agent 呼叫次數。

#### Scenario: 新角色生成
- **WHEN** 對一張新圖片完成生成
- **THEN** 紀錄顯示解析階段只有一次成功的 Agent 呼叫（失敗重試另計並標示）
