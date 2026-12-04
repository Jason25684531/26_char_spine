# ai-provider-settings Specification

## Purpose

讓使用者在設定頁選擇並檢查 AI Provider，並限制素材傳送、憑證儲存與 Agent 的寫入權限。

## Requirements

### Requirement: Provider 設定頁
Assistant SHALL 提供 AI Provider 設定頁，可選擇 Claude Code、Codex 或自動選擇，並設定逾時、失敗重試次數與選用的模型名稱；設定存於使用者設定目錄。

#### Scenario: 選擇 Provider
- **WHEN** 在設定頁選擇 Codex 並儲存
- **THEN** 之後的 AI 分析只使用 Codex，設定在重新啟動後仍然有效

#### Scenario: 逾時
- **WHEN** Agent 超過設定的逾時時間沒有完成
- **THEN** 工作結束並顯示逾時與可重試，專案不變

### Requirement: 登入與可用性檢查
設定頁 SHALL 顯示每個 Provider 是否已安裝、是否可用（以該 Agent 自己的非互動檢查判斷），不可用時以白話說明下一步。

#### Scenario: 未安裝
- **WHEN** 電腦上找不到 Codex
- **THEN** 設定頁顯示 Codex 未安裝與安裝說明，Claude Code 的狀態不受影響

### Requirement: 不跨服務傳送素材
明確選擇某個 Provider 時，系統 MUST NOT 把角色素材傳給另一個服務；該 Provider 失敗時回報失敗，不自動改用另一家。只有選擇「自動選擇」時才可依序嘗試。第一次把圖片交給任何 Agent 前 MUST 取得使用者同意，訊息說明圖片會經由該 Agent 送往其雲端服務。

#### Scenario: 指定的 Provider 失敗
- **WHEN** 指定 Claude Code 而它執行失敗
- **THEN** 系統回報失敗，沒有呼叫 Codex

#### Scenario: 未同意
- **WHEN** 使用者在同意對話框選擇不同意
- **THEN** 不呼叫任何 Agent，介面說明可以改為提供 `parts.json`

### Requirement: 不儲存憑證
系統 MUST 使用本機已合法登入的 Agent 環境，MUST NOT 讀取、儲存或記錄任何 Token 或金鑰。

#### Scenario: 設定檔內容
- **WHEN** 檢視使用者設定檔與紀錄檔
- **THEN** 其中沒有任何 Token、金鑰或登入憑證

### Requirement: Agent 的寫入權限最小
呼叫 Agent 時，Agent MUST NOT 取得圖片所在資料夾的寫入權限；`parts.json` 由本機程式在驗證 Agent 的輸出後寫入。Agent 沒有產生新內容時 MUST 判為失敗，不得沿用舊檔而回報成功。現況（v1.5.2 PoC）：Codex 唯讀沙盒與標準輸入提示有測試；對 Codex 的實際執行沒有證據。

#### Scenario: Agent 沒有輸出
- **WHEN** Agent 結束碼為 0 但沒有輸出有效內容，而圖片旁已有舊的 `parts.json`
- **THEN** 結果是失敗，舊檔不變

### Requirement: 不需要 AI 的功能不受 Provider 影響
開啟既有角色、預覽、調整參數、同步、品質檢查、還原與匯出 SHALL 在沒有任何 Provider 可用時正常運作。

#### Scenario: 沒有任何 Agent
- **WHEN** 電腦上沒有 Claude Code 也沒有 Codex
- **THEN** 開啟既有角色並調整參數、同步、匯出都成功
