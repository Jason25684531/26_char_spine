# Agent、雲端同意與已知限制

> 何時讀：使用者問用哪個 Agent、圖片會不會上傳，或要求做本 Skill 做不到的事時。

## Claude Code 與 Codex

- 兩者用同一份 Skill 與同一個 `c2s`，結果相同。`install.ps1` 會安裝到 `~/.agents/skills`（Codex）與已存在的 `~/.claude/skills`（Claude Code）。
- `c2s` 由 Character-to-Spine APP（安裝檔）或可攜版提供，Skill 只負責找到它並核對版本；Skill 資料夾唯讀（Codex 沙盒）也能用。
- 雲端生圖補畫只用 Codex 的 `image_gen`（使用者已登入的 ChatGPT 帳號）：Codex 直接用內建 `image_gen`；Claude Code 用 `c2s imagegen run`（呼叫已安裝、已登入的 Codex CLI，只在隔離資料夾執行）。兩者都沒有就照流程回報人工補畫清單，不要改用其他 API 或模型。流程見 `references/generative-repair.md` 開頭一節。
- Character-to-Spine Assistant（桌面程式）在「AI 設定」裡選 Claude Code、Codex 或自動，用它們產生 parts.json；兩邊都沒有登入時，Assistant 會說明下一步。
- APP 的「局部補圖、重新補圖、版本還原、人工替換」尚未開放（灰色、不能按）。要做這些事用 c2s：`c2s imagegen`（產圖補單一部件）、`c2s prepare --replace`（人工替換）、`c2s viewer sync --restore`（還原）。

## 圖片什麼時候會離開這台電腦

- 拆圖、補圖、骨架、動畫、See-through、MI-GAN 都在本機執行。
- 使用者把圖交給你，就是同意你在這個對話裡看它。雲端只有下面這一條：
  - Skill：使用者已全面授權（2026-12-03），所有角色的道具與後方頭髮在本機補不好時，一律交給 Codex `image_gen`，不必再問，但上傳前會先告知是哪些部件，使用者說不要上傳就不送；流程照 SKILL.md 第 4 步執行 `c2s consent <圖片>`。其他部件不上傳。送出的只有 `c2s imagegen prepare` 做的單一部件標記圖與提示詞；`c2s imagegen run` 在隔離資料夾以外、或資料夾裡有別的檔時拒絕執行。
  - Assistant：第一次把圖片交給 Claude Code 或 Codex 前會詢問，不同意就不呼叫。
- 不要把圖片上傳到其他服務，不要要求使用者提供 API Key。

## 專案鎖

同一個角色同時只能有一個寫入者：`c2s` 的寫入指令、Assistant 與經由 `c2s` 操作的 Agent 共用 `<工作目錄>/.c2s.lock`。被擋下的一方回報 BLOCKED、結束碼 4，不寫任何檔案。`c2s check` 與 `c2s viewer validate` 是唯讀的，不需要鎖；`c2s validate` 會改寫 `validation_report.json`，跟寫入指令一樣要取鎖。不同角色互不影響。鎖由作業系統管理，程式結束就釋放：不要手動刪除鎖檔。

## 做不到的事（照實告訴使用者）

- 沒有 IK 與表情。網格變形（Mesh）是選用功能、預設關閉，全角色上限 3,000 面；沒開 Mesh 時手肘膝蓋不會彎，裙擺與頭髮只有整塊旋轉與縮放。
- 原生 `.spine` 專案需要使用者自己的 Spine 3.8 授權（Spine Editor）；沒有時是 BLOCKED，交付 Spine 3.8.99 JSON＋Atlas。
- 輸出只有 Spine 3.8.99 格式。
- 原圖是跳在半空中的姿勢時，Walk 會變成原地小跳步，不是貼地的走路。
- 坐姿、躺姿、四足或多個角色不支援（parts.json 宣告 `unsupported`）。
- 補圖只對這次產生的動畫有效；新增動作或加大幅度要重算露出圈。
