# 使用者用一句話修改

> 何時讀：使用者不是要跑完整流程，而是用一句話要求局部修改、調參數、只修一個部件、檢查、還原或交出成果時。

以 `hero.png`、部件 `hair_back` 為例；實際部件名稱以 `parts.json` 為準。每一步都要檢查結束碼，非 0 就停下處理。結束碼 4（BLOCKED）＝專案正被 Assistant 或另一個 c2s 寫入：什麼都沒改，等它完成後重跑同一條指令。Viewer 指令的細節見 `references/viewer.md`。

## 對照表

| 使用者說 | 你做 |
|---|---|
| 「把 hero.png 做成動畫並在 Viewer 顯示」 | (a) |
| 「Happy 快一點、幅度大 20%、頭髮多擺一點，然後同步」 | (b) |
| 「只修正後髮破圖，不要動其他部件」「用 fixed_hair.png 取代後髮」 | (c) |
| 「檢查所有動畫有沒有白縫、破洞、錯位，修好後重新驗收」 | (d) |
| 「回到上一版」「剛剛的改動不要了」 | (e) |
| 「把成果交給我」「匯出給美術」 | (f) |
| 「加一段走路」「原地踏步」 | `c2s run hero.png --resume --regenerate --viewer --motion happy,walk`（先備份，只重做動畫之後的階段）。動作變多，露出範圍會變大，可能多出要補的部件，照實回報 |
| 「左右搖」「搖擺」 | `c2s run hero.png --resume --regenerate --viewer --motion happy,shake` |
| 「只要拆補圖」 | `c2s analyze hero.png` → 寫 parts.json → `c2s prepare` → 回報圖層，不建骨架與動畫 |
| 「輸出 Spine 動畫專案（.spine）」「開啟 Spine」 | 見 `references/advanced.md` 的 Spine Editor 橋接；沒有完整版 Spine 時回報 BLOCKED，只交付 Spine JSON |
| 「檢查環境」或任何指令因環境失敗 | `c2s doctor` |

## (a) 生成新角色並顯示

1. `c2s doctor`：Java／Skeleton Viewer 為 BLOCKED 時先執行 `install.ps1 -Viewer`（見 `references/viewer.md`）。
2. `c2s run hero.png --resume --viewer`。第一次結束碼 2：照 SKILL.md 第 2 步寫 `hero.parts.json`，再跑同一條指令。
3. 看結果的 `steps.viewer.status` 與 `deliver.path`，照 SKILL.md 第 4～9 步產圖、檢查、獨立驗收、回報。

## (b) 一次調整多個動畫參數後同步

參數全部在圖片旁 `hero.parts.json` 的 `motion_overrides`（欄位見 `references/parts-format.md`）。`tuning.json` 是 `c2s refine` 自動縮幅的結果，不要手改。

1. 把這次要改的**所有**值一次寫進 `motion_overrides`，例如「Happy 快一點、幅度大 20%、頭髮多擺一點」：`"happy": {"speed": 1.25, "energy": 1.2, "hair": 1.5}`。原本已有倍率時乘上去（1.3 再大 20% 寫 1.56）。一次寫完再執行，不要每改一個值就跑一次。
2. `c2s update -w output/hero --viewer`：只讀 `motion_overrides`，只重做受影響的階段（只改速度約 1 秒；幅度調到沒算過的值要重算露出範圍，約半分鐘以上），Viewer 只同步一次。它不做品質修正與驗收報告：調到滿意後、交付前執行 `c2s validate`。同時改了部件或圖層順序時用 `c2s run hero.png --resume --regenerate --viewer`（角色原有的動作要寫在 `--motion`）。
   以上次同步的值為基準逐參數比較：只有一邊（正式檔或工作目錄）改的參數直接採用那一邊，在 Assistant 刪掉參數＝回到預設。
   結束碼 2、`needs_input`：兩邊都改了同一個參數且值不同（通常是美術在 Assistant 調的），訊息只列這些衝突的鍵與兩邊的值。照原話告訴使用者並問要哪一個：保留就 `c2s update -w output/hero --viewer --keep-workdir`（`--keep-workdir` 只決定衝突的鍵用工作目錄的值，並寫進正式檔）；照正式檔就 `c2s update -w output/hero --viewer --from-source`（全部照正式檔，工作目錄的修改都丟掉）。不要自己選。
   要把參數清回預設：`c2s update -w output/hero --reset happy.speed happy.energy`（正式檔與工作目錄都清）；全部清掉用 `--reset --all`。只寫 `--reset`、只寫 `--all` 或兩者都給會被拒絕，參數不變。
3. 回報調整前後的倍率與動畫長度。加大後出現露出或穿插時照實說，不要自己把倍率改回去。速度只改時間，Happy 太短時品質檢查會列為待優化，照實回報並建議把速度調低。

## (c) 只修正一個部件

1. 先記下 `spine/images/*.png` 的 SHA-256。
2. 依破圖原因擇一，只動 `hair_back`：
   - 有修好的圖：`c2s prepare --replace hair_back=<修好的.png>`。只改寫 `hair_back`，接著重算它的露出圈並重新輸出。
   - 範圍或 z 錯：改 `hero.parts.json` 中 `hair_back` 那一筆，`c2s run hero.png --resume --regenerate --viewer`。
   - 露出圈要用雲端生圖重補：只限 `c2s imagegen plan` 列出的部件。照 `references/generative-repair.md` 開頭一節只對 `hair_back` 走一次；使用者說不要上傳時不做。
3. 看結果：
   - `affected` 是空的：只有 `hair_back` 變了。
   - `affected` 列出相鄰部件、狀態 OK：替換已完成，那些部件的補圖圈沒更新。告訴使用者，需要時再跑一次並加 `--expand`。
   - 結束碼 2、狀態 BLOCKED：不擴大的話動畫會露出沒有內容的區域（訊息寫了部件與動畫）。告訴使用者，同意後執行 `c2s prepare --replace hair_back=<修好的.png> --expand`。
     「沒有內容」只算補圖範圍內、動畫會露出、又沒有證據可以透明的像素。可以透明的只有兩種：原圖那裡本來就是背景；
     See-through 每個候選在那裡都透明（髮絲間隙）。修好的圖是人工替換的、透明處接到圖層外面，都不算證據。
   - `check` 的 defects 有 `protected`（原圖看得見的像素被改了）或 `intrudes`（補圖蓋到初始姿勢顯示為別的部件的地方）：修好的圖畫錯位置，請美術改圖，不是加 `--expand`。
4. `c2s viewer sync`。
5. 再算一次 SHA-256：只有 `hair_back.png`（加 `--expand` 時再加 `affected` 列的部件）可以不同；其他部件變了要找原因並回報。

## (d) 自己檢查並修正

1. `c2s check`：唯讀，不改任何檔案。看 `status` 與每一項問題（部件、動畫、時間）。
2. 對照 `validation_report.json` 的 `seams`（白縫）、`exposure_scope`／`needs_manual`（破洞）、`layer_cleanliness`，並親眼看 `report/visual_check.png`、`preview/*.gif` 與 Viewer 畫面。
3. 能自行修的照 SKILL.md 第 6～7 步改 parts.json（`z`、相鄰部件重疊、pivot），然後 `c2s run hero.png --resume --regenerate --viewer`，或用 (c) 換掉單一部件；不能自行修的列入人工清單。每一次嘗試都經過嘗試紀錄（存在工作目錄，中斷後 `c2s repair-log list` 接續；`list` 唯讀，每筆標出 `format`（`c2s`＝`repair-log add` 寫的、`art_notes`＝美術回修腳本寫的），有認不得的紀錄時列出檔案與第幾筆、結束碼 1，`add` 也不會接在認不得的檔案後面）：
   - 試之前：`c2s repair-log allowed --key arm_l:mask --strategy parts_polygon --input <改過的 parts.json 的 SHA-256>`。`allowed` 是 false 就不要試，照 `reason` 換方法或停下（同方法同輸入失敗過、次數或時間用完；預算可用 `--max-attempts`、`--max-seconds` 調）。
   - 試之後：`c2s repair-log add`（同樣三項，加 `--before`／`--after` 前後 `c2s check` 的問題數、`--seconds`、`--changes` 改了什麼、`--new-issue` 新出現的問題，有採用再加 `--adopted`）。沒採用就把檔案改回去；預算用完時採用 `best` 那一版並把問題列入人工清單。
4. 再 `c2s check` 確認，再照 SKILL.md 第 8 步獨立驗收。回報每段動畫的狀態與無法自行解決的項目。

## (e) 還原到上一版

`c2s viewer sync --restore`：Viewer 與 `spine/` 的輸出回到上一個發佈版本。先在暫存區準備，失敗就維持原狀；還原前的檔案另存在 `spine/history/`。
它只還原輸出，不改 `hero.parts.json`：要讓下一次 `c2s run` 也維持舊的樣子，把 `motion_overrides` 改回原值。

## (f) 交出成果

`c2s export --to <資料夾>`（`c2s run` 結束時已在 `<工作目錄>/deliver/` 產生一份）。資料夾裡只有：

- `spine/`：`character.json`、`character.atlas`、全部貼圖頁、`images/`（Spine 3.8.99；Skeleton Viewer 直接開 `spine/character.json`）
- `layers/`：分層 PNG
- `preview/`：每段動畫一個預覽 GIF（Python Simulation Preview）
- 原始角色圖、`visual_check.png`（視覺驗收總覽）、`驗收摘要.md`（白話的待優化項目與下一步、需要人工補畫的部位、檔案清單）

目的地不是空資料夾、也不是上一次的交付資料夾時會拒絕，請換一個。再交付到同一個資料夾時只換掉上一次交付放的檔案；美術自己放進去的（例如存在裡面的 .spine 專案）不動，結果的 `kept` 會列出來，照實告訴使用者。

修改後同樣照 SKILL.md 第 8～9 步彙整、獨立驗收再回報；Viewer 開著時最後一定 `c2s viewer sync`。
