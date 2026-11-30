---
name: character-to-spine
description: 本 Skill 把一張人形或 Q 版 2D 角色圖片（PNG/JPG）拆圖成透明分層、補圖補上被遮住的部分、綁骨架並做成 Spine 動畫（Idle、Happy，可加 Walk、Shake），輸出 Spine 3.8.99 JSON＋Atlas、自動在官方 Skeleton Viewer 顯示與同步、動畫預覽、驗收報告與人工補畫清單。當使用者要把角色圖拆圖、拆補圖、分層、綁骨架、做 Spine 動畫或 Idle／Happy／Walk／Shake 動畫，要在 Skeleton Viewer 預覽或同步，或提到 Character-to-Spine、c2s、parts.json 時使用。
metadata:
  version: "1.5.0"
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

分步指令（同一個工作目錄，後面的指令不必再帶圖片）：`c2s analyze <圖片>` → `c2s prepare` → `c2s rig` → `c2s animate --motion happy` → `c2s expose` → `c2s refine` → `c2s validate` → `c2s preview`。`c2s prepare` 會把圖層還原成草稿，之後一定要重跑 `c2s expose`（或直接 `c2s run --resume`）。平常直接用 `c2s run`。任何指令都可加 `--workdir <目錄>`。輸出規格是 **Spine 3.8.99 JSON**（`--spine-version` 只接受 3.8.x），`export` 一併產生 `spine/character.atlas` 與 `character.png`。有完整版 Spine 時，設定環境變數 `SPINE_EXE` 指向 `Spine.com`，`c2s run` 會一併建立 `.spine` 專案。

## 官方 Skeleton Viewer 3.8.99

完成後一律讓使用者在官方 Viewer 看到角色：`c2s run <圖片> --resume --viewer`（流程完成後開啟，已開啟則同步）；之後任何修改用 `c2s viewer sync`（`--restore` 回到上一版），`c2s viewer validate` 檢查 JSON／Atlas／貼圖頁，`c2s viewer close` 關閉。結束碼：0 PASS、1 FAIL、2 BLOCKED。沒有 Java 或 Viewer（`c2s doctor` 的 Java／Skeleton Viewer 為 BLOCKED）時，你直接執行 `powershell -NoProfile -ExecutionPolicy Bypass -File "<SKILL_DIR>/install.ps1" -Viewer` 後繼續；仍無法安裝就回報 Viewer BLOCKED，其餘照常交付。細節讀 `references/viewer.md`。

## 自主流程

理解需求 → 檢查環境（`c2s doctor`）與既有資產（`output/<圖名>/`、圖片旁的 parts.json）→ 只做必要的生成或局部修改 → 輸出 3.8.99 JSON → Atlas → 開啟或同步 Viewer → 自動品質檢查（`c2s validate`、`c2s viewer validate`、第 4～7 步）→ 發現問題自己定位、修正、重驗 → 交付。只有需要授權、外部權限、不可逆操作或無法自行排除的環境限制時才問使用者。

## 規則

- 角色圖片只在本機與目前的對話中使用，不要上傳到其他服務。See-through 在本機執行，不算上傳。唯一例外：使用者**主動要求**並明確同意後，交給 Codex 內建 `image_gen` 補畫被遮住的部件（見 `references/generative-repair.md`）。原圖不可修改。
- 永久素材放在圖片旁：`<圖名>.parts.json`、遮罩、人工修補圖 `<圖名>.overrides/`。`output/<圖名>/` 只放可重建的產物。
- 回報狀態只用 PASS／FAIL／BLOCKED／NOT_TESTED，以 `validation_report.json` 的每一項為準，不要看結束碼就說成功。
- `BLOCKED`、`NOT_TESTED` 不是完成。`.spine` 專案需要完整版 Spine，沒有就照實回報 BLOCKED，其餘輸出照常交付。
- 預覽 GIF 是 **Python Simulation Preview**，不是 Spine 算圖，回報時要這樣稱呼。
- 被遮住的區域只補了**交付動畫會露出的那一圈**，其餘是透明的。回報時一定要說明：補圖只對這次產生的動畫有效，新增動作、加大幅度、改圖層順序或單獨使用圖層之前要重跑 `c2s run --resume`。
- `needs_manual` 的部件要列給使用者，不能說已修好。不要為了讓露出消失而縮小動作或改圖層順序。
- `st_repaired`（See-through 補圖）與 `ai_repaired`（生成式補圖）的部件都**必須目視判定**並以 `c2s review` 記錄，沒判定的是 NOT_TESTED。
- 只看這張圖本身判斷部件，不要讀專案裡其他角色的 `parts.json` 或輸出。

## 何時讀參考資料

- 寫或改 parts.json 前，先讀 `references/parts-format.md`。
- 若 `c2s doctor` 的 See-through 為 PASS、有部件是 `st_repaired`，或某個部件補不起來要排錯，先讀 `references/seethrough.md`。
- 若使用者主動要求用雲端生圖補畫，而且你的工具清單裡有內建 `image_gen`，先讀 `references/generative-repair.md`；沒有 `image_gen`（例如在 Claude Code）就不要讀，照流程回報人工補畫清單。
- 若使用者用一句話要求局部修改（只要拆補圖、重補某個部件、加走路或搖擺、調幅度、同步 Viewer、自行檢查並修正、輸出或開啟 Spine 專案、只更新某張圖），先讀 `references/user-requests.md`。
- 安裝、開啟、同步、回復 Viewer 或解讀它的狀態，讀 `references/viewer.md`。
- 回報前的獨立驗收，把 `references/qa-checklist.md` 交給驗收者（見流程第 7 步）。
- 使用者問到 See-through 的授權，讀 `references/seethrough-licenses.md`。

## 流程

1. **分析**：`c2s analyze <圖片>`。沒有 parts.json 時結束碼 2，工作目錄 `output/<圖名>/` 會有 `grid_overlay.png`（原圖加上每 50px 一條、標了座標的格線）。
2. **寫 parts.json**：先讀 `references/parts-format.md`，再開 `grid_overlay.png` 看圖，寫出圖片旁的 `<圖名>.parts.json`。超出支援範圍時照該文件宣告 `unsupported`。
3. **跑完整流程**：`c2s run <圖片> --resume --viewer`（預設產生 Idle 與 Happy，完成後開啟 Viewer）。`--resume` 會跳過輸入沒變、輸出還在的階段，被中斷後用同一條指令接續，不必從頭來。依序執行切圖、補圖草稿、骨架、動畫、**露出範圍**（被遮區只留動畫會露出的那一圈，並清理圖層雜訊）、逐格品質檢查與自動修正（最多 3 輪）、Spine 3.8.99 JSON 與 Atlas 匯出、驗證、預覽、報告，最後開啟 Viewer（結果的 `steps.viewer`）。
   - 要其他動作時加 `--motion`，多個以逗號分隔：`--motion happy,walk`（Walk＝原地踏步，適合全身、手上捧著或抱著東西的角色）、`--motion happy,shake`（Shake＝左右搖擺）。Idle 一律包含。半身角色沒有腿，Walk、Shake 會回報不適用（結果的 `not_applicable`），照實告訴使用者。
   - 結束碼：0 完成（仍要看驗證報告）、1 失敗（指令出錯，或驗證 FAIL：`c2s run` 的 validation FAIL 也回 1；原因看輸出 JSON 的 `steps.validate` 與 `validation_report.json`，`c2s_error.log` 可能不存在——之後任一指令成功就會刪掉它）、2 還缺資料（照 `message` 補上再跑）、3 宣告超出範圍（回報原因，不要宣稱成功）。
   - 預設 `--engine auto`：本機裝了 See-through（`c2s doctor` 的 See-through 為 PASS）時，第一次處理一張圖會先做圖層分解（8 GB 顯卡約 10 分鐘，之後有快取），並依圖層內容判定構圖（全身、截切式、半身）。此時先讀 `references/seethrough.md`。
4. **檢查切圖**：開 `layer_preview.png`，三欄是原圖、圖層重組（洋紅＝不屬於任何角色部件、已自動收進 `fx` 圖層的像素）、部件外框與 pivot。
   - 貼著部件的細碎邊緣（髮絲、蕾絲、描邊光暈）會自動併入最近的部件，多邊形不必畫到像素級。
   - 散落的特效是洋紅是正確的：它們在 `fx` 圖層，跟著角色跳但不轉動，可在 Spine 內單獨編修。
   - 角色身上有一整塊洋紅（漏畫的頭髮、尾巴、手）：照 `missing_parts.json` 的 `unassigned_regions` 擴大最近的部件或新增部件，否則它會被當成特效、不跟著肢體動。
   - 邊界切錯、pivot 不在關節、前後順序不對：改 parts.json 後重跑 `c2s run`。
5. **檢查骨架與動畫**：開 `report/visual_check.png`（Idle、Happy 關鍵影格與接觸點），對照 `quality/quality_report.json` 的 `unresolved` 與它指出的異常影格（紅色標出問題）。逐項確認：
   - 關節位置合理：肩、脖子、髖部轉動時，肢體沒有繞著手肘、手腕或部件中央轉。
   - 手與道具：拿著的東西跟著手、抱著的樂器帶著雙手，接觸點（實心點在空心圈中央）沒有分開。
   - 前後順序：舉起的手沒有鑽到頭髮、帽子後面消失（z 太小），抬手後原位置沒有露出透明的洞。
   - 沒有明顯破圖：`gap`（品質檢查項目，不是 parts.json 欄位）是關節縫隙：擴大兩個部件的多邊形或遮罩，讓它們互相重疊幾個到十幾個像素（`references/parts-format.md`「相鄰部件互相重疊」）；`attach` 檢查 pivot；`exposure` 是補得不可靠的那一圈露出來了，已列入補畫清單（動作不會因此被縮小）。
   - 圖層乾淨：`validation_report.json` 的 `layer_cleanliness` 要是 PASS（零碎小島、小破洞、半透明邊緣、邊緣染色）。FAIL 時它會指出部件與項目，多半是 parts.json 的範圍把別的部件包進來了。
   - 坐姿、躺姿或只剩整體跳動：Happy 模板是站姿跳躍，照實告訴使用者不適用，不要說成功。
   - 開 `preview/*.gif`，用正常速度連續看 3 個循環：循環接起來的地方沒有停頓或跳動、腳沒有沉進地面、頭髮與裙擺比身體晚一點才擺。再慢慢看一次。數值檢查通過不代表畫面合格，兩者在回報中分開寫。
   - `unresolved` 有 `occluded`：舉起的手鑽到頭髮或帽子後面。改 parts.json 的 `z`（手臂放到頭髮前面，或把擋住的髮束拆成獨立部件放到手臂後面），不要縮小動作。
6. **修正**：發現問題就改 parts.json 重跑。同一個問題最多改三輪，仍不行就改用 `mask`，或列為人工修補，並在回報中說明。
7. **彙整與獨立驗收**（回報前，不可省略）：
   - 直接執行此 script，取得結果後再進行下一步：`python "<SKILL_DIR>/scripts/summary.py" output/<圖名>`。整體狀態、各檢查項目、逐動作結論、人工補畫清單、補圖有效的動畫都以它的輸出為準，不要自己解讀多個 JSON。它只用標準函式庫，執行環境還沒裝好也能跑。
   - 你自己做了第 4～5 步，不能同時當驗收者。啟動一個獨立的 Subagent（乾淨的上下文，不帶這段對話），只給它兩樣東西：`references/qa-checklist.md` 的完整內容，以及輸出資料夾的絕對路徑。不要告訴它你認為哪裡沒問題，也不要給它你的草稿報告。
   - 驗收者判「不通過」或「不確定」的每一項都要列進回報，整體狀態不能寫成通過；你不同意時兩邊的看法都寫出來，由使用者判斷。驗收者發現問題時可回到第 6 步修正，修正後重跑第 7 步。
   - 宿主沒有啟動 Subagent 的能力時，在回報中寫明「未做獨立驗收：宿主不支援 Subagent」，並由你自己照清單逐項檢查，標明是自我檢查。
8. **回報**：用使用者提問的語言寫（中文提問就整份用中文，包括表格與中途的進度說明，檔名、部件名稱是英文也一樣），固定包含：
   - 整體狀態，以及 `validation_report.json` 每一項的狀態與逐動作結論（照 `summary.py` 的輸出），與 Viewer 的狀態（顯示中／BLOCKED 與原因）。
   - 獨立驗收者的結果：每一項不通過或不確定的內容與證據；或未做的原因。
   - 輸出位置：`layers/`（分層 PNG）、`spine/character.json`（Spine 3.8.99 JSON）、`spine/character.atlas`＋`character.png`（Viewer 用）、`preview/*_python_simulation_preview.gif`、`validation_report.json`、`report/visual_check.png`。
   - 這次產生了哪些動畫，以及「補圖只對這些動畫有效」（`validation_report.json` 的 `exposure_scope`）。
   - 需要人工補畫的部件，依 `report/repair_priority.md` 的優先順序，附 `report/repair_<部件>.png`（原圖、目前圖層、動畫中露出最多的三格對照）、`manual/<部件>/`（素材包：要畫的範圍只有露出的那一圈）與 `repair_tasks.md`（文字版待修清單）的位置。原因裡若寫了「把某根骨頭的幅度降到約 ×N 就不會露出」，照實轉述，讓使用者決定要補畫還是降幅度；你不要自己降。
   - 修好後的匯回方式：把修好的 PNG 給你，你執行 `c2s prepare --replace <部件>=<修好的.png>` 再 `c2s run <圖片> --resume --viewer`。
   - 你在第 5 步看到、但自動檢查沒抓到的問題。

## 只補動畫會露出的那一圈（v1.4.0）

被前面部件擋住的區域（臉後面的頭髮、吉他後面的身體）原圖沒有畫，整塊重建目前做不到可交付的品質。`c2s run` 的做法：

1. 切圖時先把整個被遮區補成草稿（`expose/draft/`）。
2. 動畫產生後，逐格（30 fps 加全部關鍵影格）找出每個部件實際從前面圖層後面露出的像素，外加接縫餘量，得到露出圈（`masks/<部件>.exposed.png`）。
3. 圖層只留「原圖看得見的像素＋露出圈」，其餘透明。原圖看得見的像素不會被改動。
4. 露出圈補得可靠（紋理單純、輪廓沒有露出太多）→ 自動通過；不可靠而且露出超過門檻 → `needs_manual`，素材包只要求補那一圈。
   露出圈由本機補圖模型補上的部件（`repair_tasks.md` 會寫），看預覽時特別注意那一圈：數值判定看不出補進了不相干的紋理。

補那一圈的來源依序是：部件自己的邊緣往內延伸 → See-through 圖層（只看圈內）→ 左右成對部件（`_l`／`_r`）的另一邊鏡射 → 本機補圖模型 MI-GAN（`install.ps1 -Inpaint` 裝過時）→ 使用者同意過時用 Codex 內建 `image_gen`（`c2s run` 的輸出 `needs_generation` 列出部件與輸入圖，見 `references/generative-repair.md`）→ 人工補畫。前一個通過就不會用到後一個，沒裝或沒有許可的跳過；每個部件試了什麼寫在 `repair_tasks.md`。

`c2s expose` 可以單獨重算（改了動畫之後）。`validate` 的 `exposure_scope` 為 FAIL 表示動畫或圖層順序在補圖之後改過，要重跑 `c2s run --resume`。
