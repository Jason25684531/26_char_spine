# Spec Delta

## Purpose

規定不壓縮的人工驗收交付資料夾：裡面有什麼、版本怎麼對得上、未通過的項目怎麼標示。

## ADDED Requirements

### Requirement: 不壓縮的交付資料夾
系統 SHALL 產生獨立的 `Character-to-Spine-v1.5.1-Human-Acceptance/` 資料夾，含 `APP/`（Setup.exe 與可直接執行的 `Portable/`）、`Skills/character-to-spine/`（未壓縮）、`Characters/`、`Acceptance/`、`Source/`、`README.md`、`RELEASE_GATE.md`、`CHANGELOG.md`、`LICENSES.md`、`SHA256SUMS.txt`。MUST NOT 產生整包、Portable 或 Skill 的 ZIP，MUST NOT 覆蓋既有的 RC 資料夾。

#### Scenario: 結構檢查
- **WHEN** 對交付資料夾執行結構檢查
- **THEN** 規定的項目都存在，資料夾內沒有 `.zip`

#### Scenario: 既有 RC 不動
- **WHEN** 比對交付前後既有 RC 資料夾的雜湊
- **THEN** 相同

### Requirement: 角色資產內容
`Characters/` SHALL 依 `Interview/`、`Additional/`、`Regression/`、`Unseen-Test/` 分組，每個角色含原圖、修復前後的分層 PNG、高品質獨立部件、拆圖爆炸圖、補圖範圍圖、合成預覽、Spine JSON 與 Atlas 與貼圖、`parts.json`、`rig.json`、`animations.json`、動畫預覽與驗收結果。

#### Scenario: 七個重點角色
- **WHEN** 檢查 `Interview/` 四個與 `Additional/` 三個角色的資料夾
- **THEN** 每個都有上述項目

### Requirement: 動畫預覽是真的動畫
交付的動畫預覽 SHALL 是可解碼的多影格 GIF 或 MP4，影格之間有實際變化，長度與動畫相符，並由最終角色版本產生。Python 模擬預覽與官方 Viewer 實播擷取 MUST 分開存放與標示。

#### Scenario: 影格數與變化
- **WHEN** 解碼每個動畫預覽檔
- **THEN** 格式與副檔名相符，影格數大於 1，至少兩個影格的像素不同，長度與動畫長度相符

#### Scenario: 來源一致
- **WHEN** 比對預覽的來源紀錄與交付的 Spine JSON
- **THEN** 預覽由同一份 JSON 產生

### Requirement: 同一個 release commit
安裝包、Portable、Skill、Source 與所有驗收證據 SHALL 來自同一個 release commit；`SHA256SUMS.txt` MUST 涵蓋交付資料夾內所有檔案；Gate 文件 MUST 記錄該 commit。不同 commit 的結果 MUST NOT 拼成通過。

#### Scenario: commit 一致
- **WHEN** 比對安裝包內核心、Skill、`Source/` 與每項 Gate 證據記錄的 commit
- **THEN** 全部等於 release commit

#### Scenario: 定版後只改文件
- **WHEN** 定版後只更新工項狀態與驗收紀錄
- **THEN** 這些文件 commit 另外記錄，Gate 文件中的受測 commit 仍是 release commit

#### Scenario: 雜湊可驗證
- **WHEN** 以 `SHA256SUMS.txt` 驗證交付資料夾
- **THEN** 每個檔案都列在清單中且雜湊相符

### Requirement: 如實標示狀態
必要 Gate 沒有全部通過或正式文件未完成時，交付 SHALL 標示為 Human Acceptance RC，`RELEASE_GATE.md` MUST 逐項列出未通過、受限與未測試的項目及人工驗收方式。Spine 原生專案驗收受授權限制時 MUST 記為 BLOCKED，不與 JSON 或 Viewer 驗收合併計算。

#### Scenario: 有未通過的 Gate
- **WHEN** 任一必要 Gate 不是通過
- **THEN** `README.md` 與 `RELEASE_GATE.md` 標示 RC，並列出該項與原因

### Requirement: 資料安全未過不交付
涉及專案資料安全的測試（專案鎖、交易式發布、還原、歷史輸出不被寫入）未全部通過時，系統 MUST NOT 產生交付資料夾中的安裝包。

#### Scenario: 資料安全測試失敗
- **WHEN** release commit 上任一資料安全測試失敗
- **THEN** 組裝腳本停止並回報失敗的測試，不輸出安裝包
