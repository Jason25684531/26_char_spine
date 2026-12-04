## ADDED Requirements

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
