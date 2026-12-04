# layered-qa-acceptance Specification

## Purpose

定義 Technical、Animation、Visual、Integration 四層驗收並對全部角色與動畫執行；狀態只能是 PASS、FAIL、BLOCKED、NOT_TESTED 且 PASS 必須指向證據檔，Visual 層由獨立審查者看官方 Viewer 與官方 runtime 的真實畫面，最後據此判定正式版或候選版。

## Requirements

### Requirement: 四層驗收涵蓋全部角色與動畫
驗收 SHALL 分為 Technical（JSON、Atlas、Runtime、CLI）、Animation（時間、曲線、姿勢、循環）、Visual（破圖、白縫、雜色、錯位）、Integration（Viewer 開啟、同步、還原）四層，並對全部既有角色的全部動畫執行。MUST NOT 只挑選部分案例。

#### Scenario: 驗收矩陣完整
- **WHEN** 產生驗收報告
- **THEN** 10 個角色 24 段動畫在四層各有一個狀態與證據連結，沒有空白格

#### Scenario: 每段動畫的檢查項目
- **WHEN** 驗收一段動畫
- **THEN** 檢查包含起始姿勢、全部關鍵影格、關鍵影格之間的過渡、完整循環與循環接縫、正常速度播放的效果、局部放大後的部件交界

### Requirement: 狀態只有四種且 PASS 必須有證據
每個驗收項目的狀態 SHALL 是 PASS（有實際測試證據）、FAIL（實際測試失敗）、BLOCKED（受環境或權限限制）、NOT_TESTED（未執行）之一。PASS MUST 指向存在的證據檔。系統 MUST NOT 為了通過而放寬門檻、移除測試、偽造截圖或隱藏錯誤。

#### Scenario: 沒有證據的 PASS
- **WHEN** 某個項目標為 PASS 但證據檔不存在
- **THEN** Release Gate 把該項改判為 FAIL

#### Scenario: 無法執行 GUI
- **WHEN** 環境無法顯示 Viewer 視窗
- **THEN** 真實 Viewer 相關項目為 BLOCKED，不以模擬畫面記為 PASS

#### Scenario: Spine Editor 沒有授權
- **WHEN** 沒有完整版 Spine 3.8 Editor
- **THEN** `.spine` 匯入、儲存、編輯與 Editor 同步為 BLOCKED，不影響已通過的 Viewer 項目

### Requirement: 目視驗收使用真實畫面並由獨立審查者執行
Visual 層 SHALL 由有視覺能力、未參與實作的獨立審查者審查真實算圖結果：官方 Viewer 的真實視窗畫面，以及官方 3.8 runtime 逐格取樣的算圖。審查者 MUST 看到畫面本身，而不是只讀 `validation_report.json`。Python 模擬畫面 MUST NOT 取代官方 Viewer 的驗收。

#### Scenario: 審查輸入
- **WHEN** 交付一段動畫給審查者
- **THEN** 內容包含官方 Viewer 的連續畫面、逐格算圖的接觸表、部件交界的局部放大，以及 v1.4.1 對應畫面供比較，不含程式的數值結論

#### Scenario: 審查者不可用
- **WHEN** 無法啟動獨立審查者
- **THEN** 改以獨立的驗收流程執行並在報告中註明，Visual 層不得因此直接記為 PASS

### Requirement: 發現問題後自行修正並重驗
驗收發現由遷移或連動造成的問題時，系統 SHALL 定位原因、修正並重新執行受影響的驗收，直到通過或確認無法自行排除。

#### Scenario: 修正後重驗
- **WHEN** 某段動畫在 Visual 層發現遷移造成的白縫
- **THEN** 修正後重新產生該角色的輸出與證據，重新送審，報告保留修正前後的紀錄

### Requirement: 正式版與候選版的判定
所有必要驗收通過時交付 SHALL 標為 v1.5.0 正式版；必要驗收中有任何 FAIL、BLOCKED 或 NOT_TESTED 時 MUST 標為 v1.5.0 Release Candidate，且 MUST NOT 宣稱正式驗收完成。必要驗收為：3.8 輸出與逐格一致、官方 Viewer 載入與播放全部角色動畫、不重啟的熱更新實測、四層驗收、Zero New Regression、既有回歸測試、Clean Install Test。Spine Editor 的原生專案驗收不屬於必要驗收。

#### Scenario: 全部通過
- **WHEN** 必要驗收全部為 PASS
- **THEN** 最終報告標示 v1.5.0 正式版

#### Scenario: 有必要項目未通過
- **WHEN** 任一必要驗收不是 PASS
- **THEN** 最終報告與安裝包說明標示 v1.5.0 Release Candidate，並列出未通過的項目與原因

### Requirement: 最終回報內容
最終回報 SHALL 只包含：安裝包與實際檔案路徑；Git 分支、commit 與版本；R1～R3 驗收結果表；全角色動畫與 Viewer 實際顯示的證據；已知限制、未通過項目與最終結論。

#### Scenario: 交付
- **WHEN** 全部工作結束
- **THEN** 使用者收到一份包含上述五項的回報，過程中沒有被要求逐步驗收
