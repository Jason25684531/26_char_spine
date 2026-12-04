# spec-traceability Specification

## Purpose

讓規格、提案、設計、工項與封存紀錄跟程式放在同一個版本庫，任何一個 commit 都能查到當時的規格與實作狀態。

## Requirements

### Requirement: 規格文件納入版本控制
`openspec/` 底下的主規格、進行中與已封存的提案、設計、工項與設定檔 SHALL 納入 Git。圖片、模型、驗收輸出、帳號與金鑰資料 MUST NOT 納入。

#### Scenario: 規格被追蹤
- **WHEN** 在 release commit 上列出 Git 追蹤的檔案
- **THEN** 包含 `openspec/specs/`、`openspec/changes/` 與封存資料夾下的文字檔

#### Scenario: 不該進的沒進
- **WHEN** 檢查 `openspec/` 下被追蹤的檔案
- **THEN** 只有 Markdown 與 YAML，沒有圖片、壓縮檔或含金鑰樣式的內容

### Requirement: 納入前先備份
第一次把 `openspec/` 納入版控之前，系統 SHALL 先在版本庫外留一份完整備份與雜湊清單，並確認備份與原始內容一致。

#### Scenario: 備份可驗證
- **WHEN** 以雜湊清單比對備份與 `openspec/`
- **THEN** 每個檔案的雜湊相同

### Requirement: 主規格有實際的用途說明
每一份主規格的用途段落 SHALL 依實際功能撰寫，MUST NOT 是封存時自動產生的佔位文字。

#### Scenario: 嚴格驗證
- **WHEN** 執行 `openspec validate --all --strict`
- **THEN** 沒有用途佔位的警告

### Requirement: 規格與實作狀態一致
規格中尚未實作或未通過驗收的要求 SHALL 在對應的工項中標為未完成並說明現況；已封存的規格 MUST NOT 被當成功能已完成的依據。

#### Scenario: 未完成的要求
- **WHEN** 一項規格要求沒有對應的通過證據
- **THEN** 其工項維持未完成，驗收報告把它列在未通過或未測試
