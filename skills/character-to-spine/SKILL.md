---
name: character-to-spine
description: 把一張人形／Q 版 2D 角色圖片（PNG/JPG）自動做成 Spine 骨架動畫：分析角色、拆成透明分層 PNG、補被遮住的部分、建立骨架、產生 Idle／Happy（可加 Walk、Shake）動畫、逐格品質檢查，輸出 Spine JSON、動畫預覽與人工補畫清單。Use when the user wants to 拆圖、拆補圖、分層、綁骨架、做 Spine 動畫或 Idle／Happy／Walk／Shake 動畫 for a character image, or mentions Character-to-Spine, c2s, parts.json.
metadata:
  version: "1.4.0"
---

# Character-to-Spine

使用者只提供圖片和一句話，其餘由你完成，**不要請使用者執行任何指令**。全程（包括最後的報告）用使用者提問的語言回覆：中文提問就用中文，不要因為檔名或文件是英文就改用英文。

所有影像處理都由本 Skill 內附的 `c2s` 完成。你只負責 Python 做不到的兩件事：**看圖判斷部件**（寫 parts.json），以及**檢視輸出、修正 parts.json**。不要自己寫切圖、補圖、骨架或診斷程式，不要用其他方式產生 Spine 檔；要查原因就看 c2s 輸出的報告與圖片。所有檔案都留在目前的專案資料夾內。

## 執行 c2s

指令一律寫成（`<SKILL_DIR>` 是載入本 Skill 時顯示的 Base directory，路徑要加引號）：

```
python "<SKILL_DIR>/scripts/c2s.py" <子命令> [參數]
```

- 先單獨執行一次 `python "<SKILL_DIR>/scripts/c2s.py" --version`，timeout 設 10 分鐘：用 `install.ps1` 安裝過時直接使用共用執行環境（`%LOCALAPPDATA%\character-to-spine\runtime`），不需要網路；沒有時第一次使用會在 `<SKILL_DIR>/.venv` 安裝（需要網路，約 1～3 分鐘），Skill 資料夾唯讀時（例如 Codex 沙盒）自動改裝在目前專案的 `.c2s-runtime/`。不要自己複製 c2s。環境有問題時先執行 `c2s doctor`，照它的中文提示處理。
- Windows 找不到 `python` 時改用 `py -3`。需要 Python 3.11 以上；沒有就請使用者安裝 Python，這是唯一需要使用者動手的情況。
- 不要另外 `pip install`，也不要到別的資料夾找 `c2s`。

以下用 `c2s` 代表上面那一整串。

## 規則

- 角色圖片只在本機與目前的對話中使用，不要上傳到其他服務。See-through 在本機執行，不算上傳。唯一例外：使用者**主動要求**並明確同意後，交給 Codex 內建 `image_gen` 補畫被遮住的部件（見「生成式補圖」）。原圖不可修改。
- 永久素材放在圖片旁：`<圖名>.parts.json`、遮罩、人工修補圖 `<圖名>.overrides/`。`output/<圖名>/` 只放可重建的產物。
- 回報狀態只用 PASS／FAIL／BLOCKED／NOT_TESTED，以 `validation_report.json` 的每一項為準，不要看結束碼就說成功。
- `BLOCKED`、`NOT_TESTED` 不是完成。`.spine` 專案需要完整版 Spine，沒有就照實回報 BLOCKED，其餘輸出照常交付。
- 預覽 GIF 是 **Python Simulation Preview**，不是 Spine 算圖，回報時要這樣稱呼。
- 被遮住的區域只補了**交付動畫會露出的那一圈**，其餘是透明的。回報時一定要說明：補圖只對這次產生的動畫有效，新增動作、加大幅度、改圖層順序或單獨使用圖層之前要重跑 `c2s run --resume`。
- `needs_manual` 的部件要列給使用者，不能說已修好。不要為了讓露出消失而縮小動作或改圖層順序。
- 只看這張圖本身判斷部件，不要讀專案裡其他角色的 `parts.json` 或輸出。

## 流程

1. **分析**：`c2s analyze <圖片>`。沒有 parts.json 時結束碼 2，工作目錄 `output/<圖名>/` 會有 `grid_overlay.png`（原圖加上每 50px 一條、標了座標的格線）。
2. **寫 parts.json**：先讀 `references/parts-format.md`，再開 `grid_overlay.png` 看圖，寫出圖片旁的 `<圖名>.parts.json`。超出支援範圍時照該文件宣告 `unsupported`。
3. **跑完整流程**：`c2s run <圖片> --resume`（預設產生 Idle 與 Happy）。`--resume` 會跳過輸入沒變、輸出還在的階段，被中斷後用同一條指令接續，不必從頭來。依序執行切圖、補圖草稿、骨架、動畫、**露出範圍**（被遮區只留動畫會露出的那一圈，並清理圖層雜訊）、逐格品質檢查與自動修正（最多 3 輪）、Spine JSON 匯出、驗證、預覽、報告。
   - 要其他動作時加 `--motion`，多個以逗號分隔：`--motion happy,walk`（Walk＝原地踏步，適合全身、手上捧著或抱著東西的角色）、`--motion happy,shake`（Shake＝左右搖擺）。Idle 一律包含。半身角色沒有腿，Walk、Shake 會回報不適用（結果的 `not_applicable`），照實告訴使用者。
   - 結束碼：0 完成（仍要看驗證報告）、1 失敗（看 `c2s_error.log`）、2 還缺資料（照 `message` 補上再跑）、3 宣告超出範圍（回報原因，不要宣稱成功）。
   - 預設 `--engine auto`：本機裝了 See-through（`c2s doctor` 的 See-through 為 PASS）時，第一次處理一張圖會先做圖層分解（8 GB 顯卡約 10 分鐘，之後有快取），並依圖層內容判定構圖（全身、截切式、半身）。詳見下一節。
4. **檢查切圖**：開 `layer_preview.png`，三欄是原圖、圖層重組（洋紅＝不屬於任何角色部件、已自動收進 `fx` 圖層的像素）、部件外框與 pivot。
   - 貼著部件的細碎邊緣（髮絲、蕾絲、描邊光暈）會自動併入最近的部件，多邊形不必畫到像素級。
   - 散落的特效是洋紅是正確的：它們在 `fx` 圖層，跟著角色跳但不轉動，可在 Spine 內單獨編修。
   - 角色身上有一整塊洋紅（漏畫的頭髮、尾巴、手）：照 `missing_parts.json` 的 `unassigned_regions` 擴大最近的部件或新增部件，否則它會被當成特效、不跟著肢體動。
   - 邊界切錯、pivot 不在關節、前後順序不對：改 parts.json 後重跑 `c2s run`。
5. **檢查骨架與動畫**：開 `report/visual_check.png`（Idle、Happy 關鍵影格與接觸點），對照 `quality/quality_report.json` 的 `unresolved` 與它指出的異常影格（紅色標出問題）。逐項確認：
   - 關節位置合理：肩、脖子、髖部轉動時，肢體沒有繞著手肘、手腕或部件中央轉。
   - 手與道具：拿著的東西跟著手、抱著的樂器帶著雙手，接觸點（實心點在空心圈中央）沒有分開。
   - 前後順序：舉起的手沒有鑽到頭髮、帽子後面消失（z 太小），抬手後原位置沒有露出透明的洞。
   - 沒有明顯破圖：`gap` 擴大兩個部件的重疊；`attach` 檢查 pivot；`exposure` 是補得不可靠的那一圈露出來了，已列入補畫清單（動作不會因此被縮小）。
   - 圖層乾淨：`validation_report.json` 的 `layer_cleanliness` 要是 PASS（零碎小島、小破洞、半透明邊緣、邊緣染色）。FAIL 時它會指出部件與項目，多半是 parts.json 的範圍把別的部件包進來了。
   - 坐姿、躺姿或只剩整體跳動：Happy 模板是站姿跳躍，照實告訴使用者不適用，不要說成功。
   - 開 `preview/*.gif`，用正常速度連續看 3 個循環：循環接起來的地方沒有停頓或跳動、腳沒有沉進地面、頭髮與裙擺比身體晚一點才擺。再慢慢看一次。數值檢查通過不代表畫面合格，兩者在回報中分開寫。
   - `unresolved` 有 `occluded`：舉起的手鑽到頭髮或帽子後面。改 parts.json 的 `z`（手臂放到頭髮前面，或把擋住的髮束拆成獨立部件放到手臂後面），不要縮小動作。
6. **修正**：發現問題就改 parts.json 重跑。同一個問題最多改三輪，仍不行就改用 `mask`，或列為人工修補，並在回報中說明。
7. **回報**：用使用者提問的語言寫（中文提問就整份用中文，包括表格與中途的進度說明，檔名、部件名稱是英文也一樣），固定包含：
   - 整體狀態，以及 `validation_report.json` 每一項的狀態。
   - 輸出位置：`layers/`（分層 PNG）、`spine/character.json`（Spine JSON）、`preview/*_python_simulation_preview.gif`、`validation_report.json`、`report/visual_check.png`。
   - 這次產生了哪些動畫，以及「補圖只對這些動畫有效」（`validation_report.json` 的 `exposure_scope`）。
   - 需要人工補畫的部件，依 `report/repair_priority.md` 的優先順序，附 `report/repair_<部件>.png`（原圖、目前圖層、動畫中露出最多的三格對照）、`manual/<部件>/`（素材包：要畫的範圍只有露出的那一圈）與 `repair_tasks.md`（文字版待修清單）的位置。原因裡若寫了「把某根骨頭的幅度降到約 ×N 就不會露出」，照實轉述，讓使用者決定要補畫還是降幅度；你不要自己降。
   - 修好後的匯回方式：把修好的 PNG 給你，你執行 `c2s prepare --replace <部件>=<修好的.png>` 再 `c2s run <圖片>`。
   - 你在第 5 步看到、但自動檢查沒抓到的問題。

## 只補動畫會露出的那一圈（v1.4.0）

被前面部件擋住的區域（臉後面的頭髮、吉他後面的身體）原圖沒有畫，整塊重建目前做不到可交付的品質。`c2s run` 的做法：

1. 切圖時先把整個被遮區補成草稿（`expose/draft/`）。
2. 動畫產生後，逐格（30 fps 加全部關鍵影格）找出每個部件實際從前面圖層後面露出的像素，外加接縫餘量，得到露出圈（`masks/<部件>.exposed.png`）。
3. 圖層只留「原圖看得見的像素＋露出圈」，其餘透明。原圖看得見的像素不會被改動。
4. 露出圈補得可靠（紋理單純、輪廓沒有露出太多）→ 自動通過；不可靠而且露出超過門檻 → `needs_manual`，素材包只要求補那一圈。

補那一圈的來源依序是：部件自己的邊緣往內延伸 → See-through 圖層（有安裝時）→ 使用者同意時用 Codex 內建 `image_gen`（見「生成式補圖」）→ 人工補畫。前一個可靠就不會用到後一個。

`c2s expose` 可以單獨重算（改了動畫之後）。`validate` 的 `exposure_scope` 為 FAIL 表示動畫或圖層順序在補圖之後改過，要重跑 `c2s run --resume`。

## 本機拆補圖（See-through）

`c2s run` 的 auto 引擎做三件事，全部以凍結的門檻判定，結果比 v1.2.1 原有引擎差時自動保留原有結果：

- **構圖**：看得到鞋＝全身；只有腿沒有鞋＝截切式；兩者都沒有＝半身。截切式與半身用 `humanoid-bust`（不建腿、不跳躍、被切斷的下緣不會往上露出）。parts.json 寫了 `preset` 時以它為準。
- **像素歸屬**（v1.3.1）：每個像素依圖層證據歸一個部件或 Unknown（證據不足，不強制分給最近的部件）。多邊形只用來辨識、定位、命名與分左右（`_l`／`_r` 共用圖層、依位置分），不影響部件的完整輪廓。結果在 `masks/`：`ownership_preview.png`（黑＝Unknown）、`confidence.png`、`<部件>.visible|amodal|repair.png`（保留 alpha）、`ownership.json`。
- **補圖**：每個被遮住的部件都試圖層候選（範圍＝完整輪廓中被擋住的部分），接著是「換材質」版本（只把抄自前面部件的顏色改成部件自己的紋理）。沒採用任何候選的部件，由原有引擎在 v1.2.1 的範圍內補。狀態 `st_repaired`，原圖看得見的像素不變。
- **同角色參考圖**：`c2s run <圖> --reference <同角色已處理過的工作目錄>`（可重複）。只用相似變換對位，原貌、輪廓、材質三項驗收，只在本機處理；姿勢差太多時會被拒絕。
- **人工補畫素材包**：自動方法都沒通過的部件，在 `manual/<部件>/` 有原圖裁切、可見像素、要畫的範圍、完整輪廓參考、最佳候選與 README（含放回指令）。
- **記憶體**：可用實體記憶體 < 4 GB 或 commit < 6 GB 時不啟動分解並回報「可用記憶體不足」，稍後再試；不要關閉系統的記憶體保護。第一個 seed 涵蓋所有部件就不跑第二個。

`st_repaired` 和生成式補圖一樣**必須目視判定**：開 `visual_review/<部件>.png` 放大檢查遮擋物殘留、碎片、色塊、輪廓，再 `c2s review <部件> --verdict pass|fail|unsure --note "<看到什麼>" --by <你的模型名>`。沒判定的部件驗證報告是 NOT_TESTED。判 fail 會撤回並退回原有引擎的結果。

某個部件補不起來時，依序查（`metadata.json` 的 `seethrough.parts.<部件>` 與 overrides 的 `provenance.json`）：
1. **圖層分類**：`picks` 是空的＝沒有任何圖層畫出這個部件（3D 算圖風常見，例如頭髮）。
2. **遮罩**：`visible_uncovered` 高＝多邊形包進了別的部件，改 parts.json 的範圍；`coverage` 低＝多邊形畫的被遮範圍大於圖層實際有內容的範圍。
3. **座標**：`visible_mae_covered` 高＝圖層把這個部件重畫了（紋理不同），不是對位問題。
4. **Alpha、前後處理**：看 `seethrough_candidates/<部件>_*.png` 是否乾淨；乾淨但融合結果有殘留，問題在分界，改 parts.json。
最多三輪不同的修正，仍不行就照實列為人工修補。不要放寬門檻、不要縮小動作。

## 生成式補圖（使用者主動要求時，且有內建 image_gen）

v1.3.0 起預設不使用。只有使用者主動要求或已明確同意用雲端生成時才做，而且只用在本機方法補不好的部件（`missing_parts.json` 的 `needs_manual`）。`c2s run` 之後，`gen_inputs/<部件>.png` 標成洋紅的只有動畫會露出的那一圈，生成工具只需要補那一圈；匯入時也只判定那一圈。只有你的工具清單裡真的有內建 `image_gen` 時才做；沒有（例如在 Claude Code）就跳過這一節，照上面的流程回報人工補畫清單。不要改用 CLI、API Key、付費 API 或其他模型，也不要叫使用者選模型。

每個部件都照這個循環做：**觀察 → 診斷 → 換策略 → 生成 → 驗證 → 撤回或採用**。次數由 c2s 記在 `provenance.json`，中斷也算一次，不會因為重開對話而歸零。

1. **許可**：先問一次「要不要讓我把這張角色圖交給 Codex 內建的 image_gen（雲端）補畫被遮住的部分？」使用者明確同意才執行 `c2s consent <圖片>`；不同意就跳過整節。許可只對這一張圖有效。
2. **登記**：`c2s prepare --begin <部件> --prompt "<你要用的 prompt>"`。它回傳剩餘次數、這次的策略（`mask`、`mask-local`、`reference`）與要交給 image_gen 的圖（`input`）。剩餘 0 次會被拒絕：不要再試，列為人工補畫。
3. **生成**：讀 `references/generative-repair.md`，照該策略的 prompt 範本，用 `view_image` 開 `input` 那張圖，以它為編輯目標呼叫 `image_gen`。把**原始輸出**從 `$CODEX_HOME/generated_images/...` 複製到 `output/<圖名>/incoming/<部件>.png`，不要裁切、縮放、合成或後製（c2s 會比對原始檔的 SHA-256，改過的會標為「來源未驗證」）。
4. **匯入**：`c2s prepare --generated <部件>=output/<圖名>/incoming/<部件>.png`。
   - 結束碼 0：數值通過。還不算完成，接第 5 步。
   - 結束碼 2：沒通過。`message` 寫了原因與**下一個策略**。只針對那個原因改 prompt，用新策略回到第 2 步。不要重複同一個 prompt。
5. **目視判定（不可省略）**：開 `output/<圖名>/visual_review/<部件>.png`（原圖｜補好的圖層｜移開遮擋物後的樣子），放大檢查：遮擋物殘留（花瓣、琴弦、手指）、多或少的肢體、接縫、顏色與材質是否和原圖一致。然後記錄：
   `c2s review <部件> --verdict pass|fail|unsure --note "<看到了什麼>" --by codex`
   - `fail`：c2s 會撤回這個補圖、計一次失敗並給下一個策略，回到第 2 步。
   - `unsure`：看不清楚就選它，不要猜 pass。驗證會變成 BLOCKED，回報時列為待人工確認。
   - 數值通過但你看得到問題時一定選 `fail`。`validate` 的 `visual_review` 沒有全部 pass 就不是 PASS。
6. **退步保護**：新的通過結果比目前採用的差時，c2s 自動保留舊的。實際看起來新結果較差時，`c2s prepare --rollback <部件>` 回到上一個成果。
7. 全部部件處理完後執行 `c2s run <圖片> --resume`，照第 4～7 步檢查與回報。回報列出每個部件的結果（`ai_repaired` 且目視 pass／人工補畫）、用了幾次、每次失敗的原因。
8. **重開**：次數用完的部件只有在使用者明確要求、或你有實質不同的新方法時才能 `c2s prepare --reopen <部件> --reason "<理由>"`。理由會留在紀錄裡。
9. **工具用不了**（`image_gen` 不存在、沒登入、額度用完、連不上）：這不是「補不好」。執行 `c2s prepare --unavailable <部件> --reason "<原因>"`，它會撤回剛登記的那一次、不計次數。不要停下來等使用者，直接把該部件列為人工補畫並照常回報其他部件。
10. **三次都補不好**：三次要用實質不同的做法（只給局部裁切 → 附同角色其他姿勢的圖當參考 → 只畫部件本身）。用完就列人工補畫：`manual/<部件>/` 的素材包只要求補露出的那一圈。流程照常完成並交付其他部件，該張圖回報為未通過，不要整批停住。

## 使用者用一句話修改

- 「只要拆補圖」：`c2s analyze` → 寫 parts.json → `c2s prepare` → 生成式補圖（如上）→ 回報圖層，不建骨架與動畫。
- 「重新補齊某個部件，其他保持不變」「修正右手的補圖」：只對那個部件做生成式補圖第 2～6 步（次數已用完時，使用者這句話就是重開的理由），再 `c2s run <圖片> --resume`。其他部件的圖層檔案不會改變。
- 「加一段走路」「原地踏步」：`c2s run <圖片> --resume --motion happy,walk`。「左右搖」「搖擺」：`--motion happy,shake`。動作變多，露出範圍會變大，可能多出要補的部件，照實回報。
- 「動作更活潑」「頭髮多擺一點」「Idle 小一點」：在 parts.json 寫 `motion_overrides`（見 `references/parts-format.md`），再 `c2s run`。回報調整前後的倍率；有破圖時照實說，不要自己把倍率改回去。
- 「輸出 Spine 動畫專案」：`c2s spine import`，會另存成 `spine/projects/character_vNNN.spine`，不覆蓋既有的版本。沒有完整版 Spine（試用版、找不到）時回報 BLOCKED，只交付 Spine JSON，不要把 JSON 或 GIF 稱為 Spine 原始專案。
- 「開啟 Spine 預覽」：`c2s spine open`（開最新版本的專案）。沒有專案時說明原因，改給 `preview/*.gif`（Python Simulation Preview）。
- 「只更新右手的圖」等只改圖片、尺寸不變的修改：改好圖層後 `c2s spine sync --part <部件>`，只替換該部件的 PNG（上一版保留在 `spine/history/`，`--restore` 可還原），Spine 會自動重新載入圖片。骨架或動畫的修改要重新 `c2s spine import` 產生新版本，使用者在舊版本手動改的關鍵影格需要人工搬過去，回報時要說明。
- 「檢查環境」或任何指令因環境失敗：`c2s doctor`。

分步指令（同一個工作目錄，後面的指令不必再帶圖片）：`c2s analyze <圖片>` → `c2s prepare` → `c2s rig` → `c2s animate --motion happy` → `c2s expose` → `c2s refine` → `c2s validate` → `c2s preview`。`c2s prepare` 會把圖層還原成草稿，之後一定要重跑 `c2s expose`（或直接 `c2s run --resume`）。平常直接用 `c2s run`。任何指令都可加 `--workdir <目錄>`。有完整版 Spine 時，設定環境變數 `SPINE_EXE` 指向 `Spine.com`，`c2s run` 會一併建立 `.spine` 專案。
