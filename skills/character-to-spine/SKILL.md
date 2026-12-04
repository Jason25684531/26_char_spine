---
name: character-to-spine
description: 本 Skill 把一張人形或 Q 版 2D 角色圖片（PNG/JPG）拆圖成透明分層、補圖補上被遮住的部分、綁骨架並做成 Spine 動畫（Idle、Happy，可加 Walk、Shake），輸出 Spine 3.8.99 JSON＋Atlas、自動在官方 Skeleton Viewer 顯示與同步、動畫預覽、驗收報告與人工補畫清單。當使用者要把角色圖拆圖、拆補圖、分層、綁骨架、做 Spine 動畫或 Idle／Happy／Walk／Shake 動畫，要在 Skeleton Viewer 預覽或同步，或提到 Character-to-Spine、c2s、parts.json 時使用。
metadata:
  version: "1.5.2"
---

# Character-to-Spine

使用者只提供圖片和一句話，其餘由你完成，**不要請使用者執行任何指令**。全程（包括最後的報告）用使用者提問的語言回覆：中文提問就用中文，不要因為檔名或文件是英文就改用英文。

所有影像處理都由本 Skill 內附的 `c2s` 完成。你只負責 Python 做不到的兩件事：**看圖判斷部件**（寫 parts.json），以及**檢視輸出、修正 parts.json**。不要自己寫切圖、補圖、骨架或診斷程式，不要用其他方式產生 Spine 檔；要查原因就看 c2s 輸出的報告與圖片。所有檔案都留在目前的專案資料夾內。

## 執行 c2s

指令一律寫成（`<SKILL_DIR>` 是載入本 Skill 時顯示的 Base directory）。路徑一律用**單引號**：PowerShell 會展開雙引號裡的 `$(...)`、`$變數` 與反引號，檔名含這些字元時會執行到別的東西。圖片路徑等參數也一樣用單引號：

```
python '<SKILL_DIR>/scripts/c2s.py' <子命令> [參數]
```

- 它只找已安裝的 c2s，且只認三處：環境變數 `C2S_CLI`、APP 安裝檔登記的 `%LOCALAPPDATA%\character-to-spine\cli.json`、PoC 交付資料夾的固定位置（Skill 在 `<根>/Skills/character-to-spine` 時的 `<根>/APP/Portable/c2s.exe`），不會去掃其他資料夾；找不到時依訊息設定 `C2S_CLI`；核對版本與本 Skill 相同後轉呼叫，不安裝任何東西、不需要網路。先單獨執行一次 `python '<SKILL_DIR>/scripts/c2s.py' --version`。
- 「找不到已安裝的 c2s」：請使用者安裝 Character-to-Spine（安裝檔或可攜版）。「版本不符」：把訊息裡的兩個版本告訴使用者，請他安裝同一版。不要自己 `pip install`、複製或建置 c2s。環境有問題時執行 `c2s doctor`，照它的中文提示處理。
- Windows 找不到 `python` 時改用 `py -3`；沒有 Python 就請使用者安裝。

以下用 `c2s` 代表上面那一整串。任何指令都可加 `-w <工作目錄>`；不加時用上一次的角色（`output/<圖名>/`）。輸出一律是 Spine 3.8.99 JSON＋Atlas。

## 日常操作：每種操作一條固定指令

| 使用者要的 | 你執行（只用這一條，不要改用 `c2s run` 重新生成） |
|---|---|
| 新角色：生成並顯示 | `c2s run <圖片> --resume --viewer`。第一次結束碼 2：照「流程」第 2 步寫 parts.json 後，同一條指令再跑一次 |
| 調整動畫參數（一個或多個：速度、幅度、頭髮擺動、彈性）後同步 | 把要改的值**一次全部**寫進圖片旁 `<圖名>.parts.json` 的 `motion_overrides`（`references/parts-format.md`），再 `c2s update --viewer`：只重做受影響的階段（只改速度約 1 秒），Viewer 只同步一次。只有一邊改的參數自動採用那一邊；結束碼 2 是兩邊（正式檔與工作目錄，例如在 Assistant 調的）都改了同一個參數且值不同：把訊息給使用者看，照使用者選的加 `--keep-workdir`（衝突的鍵用工作目錄的值）或 `--from-source`（全部照正式檔）再跑。要把參數清回預設用 `c2s update --reset happy.speed ...`，全部清掉用 `--reset --all`。交付前 `c2s validate` 更新驗收報告 |
| Mesh 開關與密度 | `c2s mesh --on --target <面數>`（整個角色的面數，上限 3,000）；`--off` 關閉，`c2s mesh status` 查看目前設定 |
| 只修正一個部件 | `c2s prepare --replace <部件>=<修好的.png>`：只改寫這個部件並重新輸出。結果的 `affected` 列出相鄰部件、或結束碼 2 要求擴大時，告訴使用者，同意後加 `--expand` 再跑一次 |
| 品質檢查 | `c2s check`（唯讀，不改任何檔案）。要修時照結果改 parts.json → `c2s run <圖片> --resume --regenerate --viewer`（先備份，只重做受影響的階段）→ 再 `c2s check` |
| 還原到上一版 | `c2s viewer sync --restore` |
| 交出成果 | `c2s export --to <資料夾>`：只含 `spine/`、`layers/`、`preview/`、原圖、總覽圖與 `驗收摘要.md`。`c2s run` 結束時也會在 `<工作目錄>/deliver/` 產生一份 |

- 已有成果的角色，`c2s run` 會拒絕（`status` 為 `refused`，不改任何檔案），`commands` 列出各操作該用的指令，照它改用。只有使用者要加動作（`--motion happy,walk`）或你改了 parts.json 時才加 `--resume --regenerate`：先把現有成果備份到工作目錄的 `backups/<時間>/`，沒變的階段照樣跳過。
- **用 Codex 產圖補單一部件被遮住的地方**（新角色一律做，見「流程」第 4 步）：`c2s imagegen prepare <工作目錄> --part <部件>`（隔離資料夾裡只有這個部件、要補的地方塗洋紅的 `input.png` 與 `prompt.txt`）→ 產圖（Codex：內建 `image_gen` 看 `input.png` 照 `prompt.txt` 產一張；Claude Code：`c2s imagegen run <代號>`）→ `c2s imagegen apply <工作目錄> --part <部件> --image <產出的圖>`（本機對位，再走替換與發布關卡；被擋下就照實回報待優化）。只送那一張圖，不給專案或其他圖；需要使用者已登入的 ChatGPT 帳號。細節見 `references/generative-repair.md` 開頭一節。
- `c2s run`、`c2s prepare` 有 `--quality standard|high`，預設 standard；high 重建完整部件輪廓、遮擋處走候選階梯，較慢。
- 角色原本有 Walk 或 Shake 時，`c2s run` 要帶同樣的 `--motion`（例如 `--motion happy,walk`）；少列的動畫會被移除。
- Viewer 開著時，任何修改之後執行 `c2s viewer sync`（`c2s run … --viewer` 會自己做）。
- 結束碼：0 完成（仍要看驗收報告）、1 失敗（看輸出 JSON 與 `validation_report.json`）、2 還缺資料或要使用者決定（照 `message`／`next` 處理）、3 超出支援範圍（照實回報）、4 **BLOCKED：專案正被 Assistant 或另一個 c2s 寫入**，沒有寫任何檔案；等對方完成後重跑同一條指令，不要刪 `.c2s.lock`。
- 更多說法與指令的對應：`references/user-requests.md`。

## 規則

- **開始前先看目前資料夾**：目前資料夾或它的上層有 `src/character_to_spine` 時（不論有沒有 `.git`），這是本產品的原始碼，停止，請使用者改從專案外的資料夾啟動你。目前資料夾底下有這份原始碼時，也不要進去讀或搜尋。不要讀、搜尋或列出 `src/`、`scripts/`、`tests/` 裡的程式碼：你讀到的內容會上傳到雲端。查原因只看 c2s 的輸出與報告。
- 使用者已全面授權：所有角色的「道具、後方頭髮」部件本機補不好時，一律交給 Codex 內建 `image_gen` 補（流程第 4 步），不必再問。開始第 4 步前先用一句話告訴使用者：哪幾個部件的標記圖會上傳到 Codex（雲端）。使用者說不要上傳、不要用雲端時，跳過第 4 步，不執行 `c2s consent`，這些部件照常列人工補畫。其他處理都在本機。原圖不可修改。交給雲端的只能是 `c2s imagegen prepare` 在隔離資料夾做的那一張單一部件標記圖與它的提示詞，不給專案、原始碼或其他圖。
- APP（Character-to-Spine Assistant）的「局部補圖、重新補圖、版本還原、人工替換」尚未開放（按鈕是灰色的）。使用者要這些功能時，改用上表的 c2s 指令替他完成，不要叫他去 APP 按。
- 永久素材放在圖片旁：`<圖名>.parts.json`、遮罩、人工修補圖 `<圖名>.overrides/`。`output/<圖名>/` 只放可重建的產物。
- 狀態以 `validation_report.json` 的每一項（PASS／FAIL／BLOCKED／NOT_TESTED）為準，不要看結束碼就說成功。`BLOCKED`、`NOT_TESTED` 不是完成。給使用者看時照「回報格式」的用語對照換成白話。
- 預覽 GIF 是 **Python Simulation Preview**，不是 Spine 算圖，回報時要這樣稱呼。
- 被遮住的區域只補了**交付動畫會露出的那一圈**：補圖只對這次產生的動畫有效，新增動作、改圖層順序之後要 `c2s run <圖片> --resume --regenerate`（調幅度用 `c2s update`，它會自己重算），回報時要說明。
- `needs_manual` 的部件要列給使用者，不能說已修好。不要為了讓露出消失而縮小動作或改圖層順序。
- `st_repaired` 與 `ai_repaired` 的部件都**必須目視判定**並以 `c2s review` 記錄（`references/generative-repair.md`），沒判定的是 NOT_TESTED。
- 只看這張圖本身判斷部件，不要讀專案裡其他角色的 `parts.json` 或輸出。
- 做不到的事（IK、表情；沒有 Spine 3.8 授權時的 `.spine` 專案）照 `references/providers-and-limits.md` 照實說明。

## 流程（新角色）

1. **分析**：`c2s run <圖片> --resume --viewer`。沒有 parts.json 時結束碼 2，工作目錄有 `grid_overlay.png`（原圖加上每 50px 一條、標了座標的格線）。
2. **寫 parts.json**：先讀 `references/parts-format.md`，再開 `grid_overlay.png` 看圖，寫出圖片旁的 `<圖名>.parts.json`。超出支援範圍時照該文件宣告 `unsupported`。
3. **跑完整流程**：同一條 `c2s run <圖片> --resume --viewer`（預設 Idle 與 Happy；加動作用 `--motion happy,walk` 或 `--motion happy,shake`，半身角色的 Walk、Shake 會回報 `not_applicable`）。被中斷時用同一條指令接續。完成後 Viewer 顯示角色（結果的 `steps.viewer`），交付資料夾在結果的 `deliver.path`。
4. **Codex 產圖（一律做）**：先 `c2s consent <圖片>`（使用者已全面授權；要等第 3 步建好工作目錄才能執行）。再挑出 role 是 `prop`（剛體道具）、或 role 是 `hair` 而且 `z` 比所有 head／body 都小（後方頭髮）的部件，只要它在 `missing_parts.json` 的 `needs_manual` 裡，或 `validation_report.json` 的 `layer_purity` 寫了它的 `foreign`／`overfill`／`review`（本機補過但混進、或疑似混進別的部件），就逐一處理：`c2s imagegen prepare` → 產圖 → `c2s imagegen apply`（上方「日常操作」那一段；每個部件最多 3 次）。手臂、身體、頭、腿、裙子等其他部件不產圖，實測產圖會變差，照常列人工補畫。被關卡擋下、額度用完、沒有 Codex CLI 時照實列為待優化，接著做下一步，不要停住。
5. **檢查切圖**：開 `layer_preview.png`（原圖、圖層重組、部件外框與 pivot）。洋紅＝不屬於任何部件、已收進 `fx` 圖層的像素：散落特效是正確的；角色身上一整塊洋紅（漏畫的頭髮、尾巴、手）就照 `missing_parts.json` 的 `unassigned_regions` 擴大最近的部件或新增部件。邊界切錯、pivot 不在關節、前後順序不對：改 parts.json 後重跑。
6. **檢查骨架與動畫**：開 `report/visual_check.png`，對照 `c2s check` 的結果與 `quality/quality_report.json` 的 `unresolved`：
   - 關節：肩、脖子、髖部轉動時，肢體沒有繞著手肘、手腕或部件中央轉。
   - 手與道具：拿著的東西跟著手，接觸點沒有分開。
   - 前後順序：舉起的手沒有鑽到頭髮後面（`occluded`：改 `z`，不要縮小動作），抬手後原位置沒有透明的洞。
   - 破圖：`gap` 是關節縫隙（讓相鄰部件互相重疊幾個到十幾個像素）；`exposure` 是補得不可靠的露出圈，已列入補畫清單。`layer_cleanliness` 要是 PASS。
   - 坐姿、躺姿或只剩整體跳動：照實告訴使用者 Happy 不適用。
   - 開 `preview/*.gif` 用正常速度連續看 3 個循環：循環接縫不停頓、腳不沉進地面、頭髮與裙擺比身體晚一點才擺。數值通過不代表畫面合格，兩者分開寫。
7. **修正**：改 parts.json 後 `c2s run <圖片> --resume --regenerate --viewer`。同一個問題最多改三輪，仍不行就改用 `mask`，或列為人工修補並說明。
8. **彙整與獨立驗收**（回報前，不可省略）：
   - 執行 `python '<SKILL_DIR>/scripts/summary.py' output/<圖名>`，整體狀態、各檢查項目、逐動作結論、人工補畫清單都以它的輸出為準。
   - 啟動一個獨立的 Subagent（乾淨的上下文），只給它 `references/qa-checklist.md` 的完整內容與輸出資料夾的絕對路徑，不要告訴它你的看法。把它的完整結果存成 `output/<圖名>/report/independent_qa.md`；它判「不通過」或「不確定」的每一項都算待優化，要進回報（超過 5 項時照「回報格式」第 4 點）；你不同意時兩邊都寫出來。
   - 宿主不能啟動 Subagent 時，寫明「未做獨立驗收：宿主不支援 Subagent」，並自己照清單逐項檢查、標明是自我檢查。
9. **回報**：照下方「回報格式」寫。

## 回報格式

使用者的要求：直接給答案，結論先行，條列或表格，5 點內說完，白話。細節都在報告檔裡，回報只給路徑。

1. **第一句是結論**：做完了什麼（哪些動畫、Viewer 是否顯示中），有幾項待優化。不寫「可以交付」或「不能交付」這類判定，交付與否由使用者決定。不寒暄、不拍馬屁：開頭不寫「好的」「沒問題」「這是一個好問題」，結尾不寫「希望對你有幫助」「有其他問題歡迎詢問」。
2. **一張小表**：項目｜狀態｜下一步，最多 5 列。每個待優化、待處理、尚未檢查的項目都要有一句具體的下一步（例如「補畫被吉他擋住的胸口：素材在 `manual/body/`」）。
3. **附註最多一行**，只寫這次用得到的：預覽 GIF 是 Python Simulation Preview，不是 Spine 算圖；補圖只對這次的動畫有效（`exposure_scope`）；修好的 PNG 交給你，你用 `c2s prepare --replace <部件>=<修好的.png>` 換上。
4. **最後一行是檔案位置**：交付資料夾（`deliver.path`，內有 `驗收摘要.md`）。項目超過 5 個時，列最優先的（照 `report/repair_priority.md` 的順序），最後一列寫「另有 N 項，見 `<檔案>`」（`驗收摘要.md`、`repair_tasks.md` 或 `report/independent_qa.md`）。
5. **用語**：用使用者提問的語言，預設繁體中文。給人看的狀態照下表換字；`validation_report.json` 與 c2s 輸出的值不變。

| 內部狀態 | 回報寫 | 要附上 |
|---|---|---|
| PASS | 通過 | 不用列，除非使用者問 |
| FAIL／未通過／不通過 | 待優化 | 下一步怎麼做 |
| BLOCKED | 待處理 | 卡在哪裡、需要使用者做什麼 |
| NOT_TESTED | 尚未檢查 | 為什麼沒檢查、怎麼補檢查 |

換字不能換掉事實：待優化、待處理、尚未檢查的項目不可省略，也不可說成已完成。`needs_manual` 的部件、獨立驗收者判不通過或不確定的項目、Viewer 沒有顯示的原因、未做獨立驗收的原因都要在表裡。數值通過與目視通過分開寫。原因裡寫了「把幅度降到約 ×N 就不會露出」時照實轉述，由使用者決定，你不要自己降。你看到、但自動檢查沒抓到的問題也算待優化。程式錯誤、檔案讀不到、操作被拒絕不是待優化：直接說發生什麼事與怎麼解決。

範例：

```
Idle、Happy 已生成，Viewer 顯示中；2 項待優化、1 項待處理。

| 項目 | 狀態 | 下一步 |
|---|---|---|
| 身體（body） | 待優化 | 補畫被吉他擋住的胸口：素材在 manual/body/ |
| Happy 手臂與身體交界 | 待優化 | 加大 arm_l 與 body 的重疊後重新生成 |
| Spine 匯入 | 待處理 | 這台是試用版 Spine，需要正式版才能檢查 |

預覽 GIF 是 Python Simulation Preview；補圖只對 Idle、Happy 有效。
檔案：output/hero/deliver/（驗收摘要.md）
```

## 何時讀參考資料

- 寫或改 parts.json、調整動作參數：`references/parts-format.md`。
- 使用者用一句話要求局部修改：`references/user-requests.md`。
- 安裝、開啟、同步、還原 Viewer 或解讀它的狀態：`references/viewer.md`。
- 回報前的獨立驗收：`references/qa-checklist.md`（交給驗收者）。
- 流程第 4 步的 Codex 產圖（Codex 用內建 `image_gen`；Claude Code 用 `c2s imagegen run`，需要已安裝並以 ChatGPT 帳號登入的 Codex CLI）：`references/generative-repair.md` 開頭一節；兩者都沒有就照流程回報人工補畫清單。
- `c2s doctor` 的 See-through 為 PASS、有部件是 `st_repaired`，或某個部件補不起來：`references/seethrough.md`；問到它的授權：`references/seethrough-licenses.md`。
- 分步執行、補圖來源鏈、拆補圖引擎與參考圖、Spine Editor 橋接、`--no-cache`：`references/advanced.md`。
- 使用的 Agent（Claude Code／Codex）、雲端同意、做不到的事：`references/providers-and-limits.md`。
