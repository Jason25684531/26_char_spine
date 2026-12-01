# release-completion Specification

## Purpose

規定正式版的完成條件：在固定於單一 commit 的獨立工作樹跑完整回歸、Gate 檔與證據可追溯到建置 commit 與安裝包雜湊、Clean Install 使用最終安裝包、死碼清理有引用搜尋依據；必要 Gate 全部 PASS 才標正式版，否則維持 Release Candidate。

## Requirements

### Requirement: 完整回歸對應單一程式版本
正式版的回歸測試 SHALL 在固定於單一 commit 的獨立工作樹執行全部測試檔，並記錄 commit、每個測試檔的 passed／failed／skipped 數與總數。執行途中程式有變動、或沒跑完的結果 MUST NOT 作為通過的證據。

#### Scenario: 記錄結果
- **WHEN** 回歸跑完
- **THEN** 紀錄檔含 commit 雜湊與每個測試檔的結果，失敗數為 0 才算通過

#### Scenario: 沒跑完
- **WHEN** 截止前回歸沒跑完
- **THEN** 該項狀態為 NOT_TESTED，交付標為 Release Candidate

### Requirement: Gate 檔可追溯
正式版 SHALL 附 `qa_matrix.json`、`gates.json`、`RELEASE_GATE.md` 與新的 `ACCEPTANCE_REPORT.md`，每個 PASS 指向存在的證據檔，並記錄建置的 commit 與安裝包的 SHA-256。

#### Scenario: 沒有證據的 PASS
- **WHEN** 某個 Gate 標為 PASS 但證據檔不存在
- **THEN** Release Gate 判為 FAIL

### Requirement: Clean Install 使用最終安裝包
Clean Install SHALL 對交付的同一份安裝包執行；安裝包重新產生後 MUST 重跑。原 RC 安裝包 MUST 另存、不被覆蓋。

#### Scenario: 雜湊一致
- **WHEN** 比對受測安裝包與交付安裝包
- **THEN** 兩者 SHA-256 相同

### Requirement: 死碼與死檔清理有依據
被刪除的程式或檔案 SHALL 先確認在原始碼、測試、腳本、Skill、文件與設定中都沒有被引用；清理清單與每項的確認方式 MUST 寫入報告。歷史交付包、基準輸出與既有驗收證據 MUST NOT 被刪除。

#### Scenario: 刪除後
- **WHEN** 清理完成
- **THEN** 完整回歸通過，報告列出每個被刪項目與確認沒有引用的方式

### Requirement: 正式版判定
必要 Gate（單一 commit 的完整回歸、官方 runtime 逐格比對、Viewer 播放與熱更新、Zero New Regression、最終安裝包 Clean Install、OpenSpec verify 無 CRITICAL、審查必要修正）全部 PASS 時 SHALL 標為 v1.5.0 正式版；否則 MUST 維持 Release Candidate 並列出原因。

#### Scenario: 有必要 Gate 未通過
- **WHEN** 任一必要 Gate 不是 PASS
- **THEN** 報告與交付物名稱都標示 Release Candidate
