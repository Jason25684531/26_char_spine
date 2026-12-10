# Proposal：v1.5.2_v2 Skill、APP 與速度

## Why

Skill 的產圖流程靠 Agent 自己讀三個 JSON 來挑部件，規則重複寫在三份文件裡，其中兩處互相矛盾。`c2s imagegen prepare` 不檢查部件類別、也不取專案鎖。APP 有 5 個控制項被鎖成灰色，其中 3 個的後端早就在而且有測試；現行規格寫的是「尚未完成的功能不得出現在介面上」。效能方面，四個已量到的慢點有不動演算法的修法。

## What Changes

**Skill 與 CLI**

- 新增 `c2s imagegen plan`：列出這個角色該交給 Codex 產圖的部件與原因。品質報告不存在時回報尚未檢查，不回空清單。
- `c2s imagegen prepare` 只接受允許產圖的部件類別（道具與後方背層），其他部件拒絕並說明。**BREAKING**：先前可以對手臂執行，現在會被拒絕。
- `c2s imagegen prepare` 與 `apply` 取專案鎖，被占用時結束碼 4。
- 每個部件的產圖嘗試上限 3 次由程式計數，不再只寫在文件裡。
- SKILL.md 與 `references/` 的產圖規則改成「執行 `c2s imagegen plan`」，刪掉互相矛盾的句子，鎖住功能的說明跟著 APP 更新。

**APP**

- 開放「版本還原」「還原上一版網格」「人工替換」與「重新補圖」。
- 移除「局部補圖」按鈕：它接的程式與人工替換重複，提示卻寫著尚未實作的 Codex 產圖。
- High Quality 專案的進度不再永遠停在「修復細節」。
- 重新補圖的結果與目前相同時，明確告訴使用者沒有變化。

**速度**（都不改演算法與門檻）

- 生成完成時寫好增量紀錄：第一次調參由約 38 秒降到約 2 秒。
- 已完成專案做局部替換時，不重做其他部件的 See-through 融合：每次省 24 到 38 秒。
- 解析快取命中時不重算重組誤差與部件涵蓋檢查，原圖只編碼一次。
- Mesh 開著、輸入沒變時不重建網格。

不做：幅度沒算過時的融合時間（要改候選是否對位，通過與否會變，需要重做目視驗收）；預覽與報告延後產生（Skill 與交付都要用到它們）。

## Capabilities

### New Capabilities

（無）

### Modified Capabilities

- `skill-operation-routing`：新增產圖部件清單由指令提供。
- `generative-repair`：新增單一部件產圖的部件類別限制、專案鎖與次數上限。
- `desktop-assistant`：新增還原與人工替換可從介面使用、High Quality 專案的進度顯示、補圖沒有變化時的回報。
- `incremental-update`：新增剛生成的專案第一次調參走增量路徑。
- `partial-repair-isolation`：新增局部替換不重做其他部件的補圖。
- `analysis-cache`：新增命中快取時不重算衍生檢查。
- `mesh-attachment`：新增輸入沒變時不重建網格。

## Impact

- 程式：`imagegen.py`、`cli.py`、`pipeline.py`、`incremental.py`、`image_processor.py`、`analyzer.py`、`seethrough.py`、`mesh.py`、`spine_exporter.py`、`src/character_to_spine_assistant/app.py`、`service.py`。
- 文件：`skills/character-to-spine/SKILL.md`、`references/generative-repair.md`、`advanced.md`、`user-requests.md`、`providers-and-limits.md`、`README.md`、`src/character_to_spine_assistant/API.md`。
- 測試：`tests/test_imagegen.py`、`test_skill_docs.py`、`test_assistant_app.py`、`test_assistant_service.py`、`test_incremental.py`、`test_seethrough_prepare.py`、`test_only_what_it_says.py`、`test_mesh_rebuild.py`、`test_seethrough.py`。
- Gate：`scripts/release/incremental_gate.py` 加一步驗證生成後的紀錄等於完整重做。
