# agent-adapter Specification

## Purpose

讓桌面 Assistant 偵測本機已安裝的 Claude Code 或 Codex CLI，以官方非互動模式請它們為新角色圖產生 `parts.json`，並把使用者的自然語言需求轉成 `motion_overrides`；Assistant 不讀取也不保存任何金鑰，交出圖片前先告知會交給哪一個 Agent。

## Requirements

### Requirement: 偵測並呼叫本機 Agent
Assistant SHALL 自動偵測本機的 Claude Code 與 Codex CLI 是否已安裝且可用，並以它們官方的非互動模式請 Agent 為新角色圖產生 `parts.json`。Assistant MUST NOT 讀取或儲存任何 Token 或金鑰。

#### Scenario: 有可用的 Agent
- **WHEN** 對一張沒有 `parts.json` 的新圖片按一鍵生成，且本機有已登入的 Claude Code
- **THEN** Agent 在專案資料夾內寫出 `parts.json`，核心驗證通過後流程繼續

#### Scenario: Agent 輸出不合格
- **WHEN** Agent 產生的 `parts.json` 沒有通過核心驗證
- **THEN** 流程停止，介面顯示驗證訊息，不進入後續階段

### Requirement: 沒有 Agent 時的行為
沒有可用 Agent 時，已有 `parts.json` 的專案 SHALL 仍可生成、預覽、調整、還原與匯出；全新角色的自動分析 MUST 明確提示缺少必要服務，並在介面內提供安裝與登入的說明。

#### Scenario: 開啟既有專案
- **WHEN** 本機沒有任何 Agent，開啟一個已有 `parts.json` 的專案
- **THEN** 全部功能可用，只有「為新圖片自動分析」顯示不可用與原因

### Requirement: 自然語言需求
介面 SHALL 提供需求輸入欄位；輸入的文字交給 Agent 轉成 `motion_overrides` 的調整。Claude Code 與 Codex 直接使用 Skill 的自然語言操作 MUST 與 Assistant 共用同一工作目錄與同步機制。

#### Scenario: 輸入動態描述
- **WHEN** 輸入「讓角色更活潑，頭髮自然擺動」並送出，且有可用 Agent
- **THEN** `parts.json` 的 `motion_overrides` 被更新，滑桿顯示新數值，Viewer 同步

### Requirement: 素材不外傳
Assistant MUST NOT 在使用者未明確許可時把角色素材交給雲端生圖服務；呼叫 Agent 分析圖片前 MUST 讓使用者知道圖片會交給哪一個 Agent 處理。

#### Scenario: 首次使用 Agent 分析
- **WHEN** 第一次對某個專案使用 Agent 分析
- **THEN** 介面先顯示將由哪個 Agent 處理並取得確認，拒絕時不呼叫 Agent
