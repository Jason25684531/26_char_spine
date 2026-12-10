# Character-to-Spine v1.5.2_v2 架構說明（開發者版）

> 讀者：接手維護的工程師。交付標籤 `v1.5.2_v2`，程式版本 `1.5.2.post2`，概念驗證（PoC）。文中的路徑都相對於專案根目錄。給一般使用者的精簡版是 `docs/ARCHITECTURE.md`，操作步驟在 `docs/USER_GUIDE.md`。

## 1. 先講結論

- 輸入一張 2D 角色圖（PNG 或 JPG），輸出 Spine 3.8.99 的 JSON、Atlas、貼圖，另附每個部件的透明 PNG。
- APP、`c2s` 指令列與 Skill 共用同一份本機核心 `src/character_to_spine/`。語意判斷（哪裡是頭、哪裡是手）只來自 AI 寫的 `parts.json`，核心只處理資料。
- 「通過發布關卡」與「美術合格」分開判定。發布關卡是程式量得到的檢查；美術合格要人看。v1.5.2 的部件圖層沒有全面通過美術目視，v1.5.2_v2 的改善幅度還在量。
- v1.5.2_v2 沒有改處理流程。它開放 APP 的補圖與還原、把產圖部件的挑選交給 `c2s imagegen plan`、讓空圖層與離體碎塊被量到並處理、修掉四個慢點，並刪掉舊的像素歸屬路徑與過期的腳本和文件。

![整體流程：一張圖經過九個階段變成 Spine 3.8.99 的檔案](img/v1.5.2_v2/flow.png){width=100%}

這一版沒有的東西：

- 原生 `.spine` 專案檔。產生它需要 Spine Editor 的正式授權。
- 軟體授權系統。APP 與 Skill 不需要授權檔。
- 安裝檔的程式碼簽章。
- 核心編譯成原生模組，只提高逆向分析的成本，不保證無法還原。

## 2. 整體架構

![系統架構：APP 與兩個 Skill 入口共用同一份本機核心](img/v1.5.2_v2/architecture.png){width=100%}

| 層 | 位置 | 做什麼 |
|---|---|---|
| 桌面 APP | `src/character_to_spine_assistant/app.py` | 視窗、按鈕、滑桿、預覽。不含影像處理 |
| APP 服務層 | `src/character_to_spine_assistant/service.py` | 把按鈕換成核心的函式呼叫。負責交易、還原、白話訊息。介面見 `src/character_to_spine_assistant/API.md` |
| AI 轉接 | `src/character_to_spine_assistant/agent.py` | 呼叫本機已登入的 Claude Code 或 Codex 命令列工具 |
| Skill | `skills/character-to-spine/` | 給 Claude Code 與 Codex 的操作說明，加一支啟動器 |
| 指令列 | `src/character_to_spine/cli.py` | `c2s` 的子命令與結束碼 |
| 核心 | `src/character_to_spine/` | 全部的影像處理、骨架、動畫、檢查、匯出 |

### APP、CLI、Skill 共用同一份核心

- APP 直接匯入核心套件，不經過指令列。
- `c2s` 指令列是同一個套件的另一個入口。打包後 `c2s.exe` 與 APP 放在同一個資料夾，載入同一份編譯好的核心。
- Skill 不含核心。啟動器 `skills/character-to-spine/scripts/c2s.py` 找到已安裝的 `c2s`，核對版本與 Skill 相同後，把參數轉給它。

為什麼這樣設計：三個入口如果各有一份處理程式，同一個操作在 APP 與 Skill 會得到不同結果，修一個錯要改三次。

三個入口寫同一個專案時，靠專案鎖 `<工作目錄>/.c2s.lock` 排隊。鎖由作業系統管理，程式結束就釋放。被擋下的一方得到 BLOCKED，指令列的結束碼是 4，不寫任何檔案。

### Skill 只從可信的位置找 c2s

![Skill 啟動器找 c2s 的順序，三處都沒有就拒絕](img/v1.5.2_v2/skill_lookup.png){width=100%}

啟動器只認三個位置，不掃描其他資料夾：

1. 環境變數 `C2S_CLI`。開發時可以設成 `python -m character_to_spine.cli`。
2. 安裝檔登記的 `%LOCALAPPDATA%\character-to-spine\cli.json`。
3. 交付資料夾的固定位置。Skill 在 `<根>/Skills/character-to-spine` 時，可攜版在 `<根>/APP/Portable/c2s.exe`。

版本不同就不執行，並印出兩邊的版本。比對是字串相等，所以 `1.5.2` 的 Skill 不會執行 `1.5.2.post2` 的 CLI，反過來也一樣。為什麼要擋：新版 Skill 用到的 `c2s imagegen plan`，舊版 CLI 沒有。

安裝檔用系統字碼頁寫 `cli.json`，所以啟動器先試 UTF-8，再試系統字碼頁。安裝路徑含中文時也讀得到。

## 3. AI Agent 與本機核心的分工

| 工作 | 誰做 | 資料去哪裡 |
|---|---|---|
| 看圖判斷有哪些部件，寫出 `<圖名>.parts.json` | AI Agent：Claude Code 或 Codex | 圖片送到該 AI 的雲端 |
| 把一句動作描述換成參數（APP 的需求輸入欄） | AI Agent | 只送文字與目前的參數 |
| 去背、拆圖、像素歸屬、補圖、骨架、Mesh、動畫、檢查、匯出 | 本機核心 | 留在本機 |
| See-through 圖層分解、MI-GAN 補圖 | 本機模型，以子程序執行 | 留在本機 |
| 道具與後方頭髮的產圖（只在 Skill 或指令列） | Codex 內建 `image_gen` | 只送單一部件的標記圖 |

APP 的 AI 功能沒有自己的金鑰或連線程式。`agent.py` 以非互動模式執行本機的 `claude -p` 或 `codex exec`，從標準輸出讀回 JSON，再由核心的 `analyze` 驗證後才寫檔。

- 送圖只有一個出口 `agent._call`。沒有該 AI 的同意紀錄就不送。同意紀錄存在使用者設定檔，第一次送圖前 APP 會跳出詢問。
- AI 在一個新的暫存資料夾執行，裡面只有這張圖的複本。Claude 只能讀這個資料夾，不能寫檔，不能執行指令。Codex 用唯讀沙箱。
- 檔名或路徑含有 `& | < > ^ % "` 時拒絕送出，因為這些命令列工具會經過 `cmd.exe`。目前檢查的是圖片的完整路徑，所以資料夾名稱有這些符號也會被擋（`docs/KNOWN_ISSUES.md` K-117）。
- 逾時會結束整棵行程樹。預設等待 600 秒，重試 1 次，可在「AI 設定」調整。取消不會中斷進行中的嘗試（K-114）。
- 同一張圖、同一個 AI、同一個模型、同一份提示的分析結果存在使用者設定資料夾的 `analysis_cache/`，第二次不呼叫 AI。
- APP 沒有接 Codex 產圖（K-111）。要接需要同意畫面、CLI 偵測與可以取消的背景工作，這一輪不做。

用 Skill 時，看圖寫 `parts.json` 的是使用者正在對話的那個 Agent。產圖照使用者 2026-12-03 的全面授權：所有角色的道具與後方頭髮本機補不好時，Agent 執行 `c2s imagegen plan` 取得清單，先告知要上傳哪些部件（使用者說不要就跳過），再走第 6 節的流程。`c2s consent` 要等第一次 `c2s run` 寫好 `parts.json` 才能執行。

Agent 在原始碼 repo 內啟動時，Skill 要它停止。repo 根目錄的 `AGENTS.md`、`CLAUDE.md` 請 Agent 不要讀 `src/`、`scripts/`、`tests/`，因為 Agent 讀到的內容會上傳到它的雲端。

## 4. 圖片解析與快取

`analyzer.py` 讀圖、去背、畫出每 50 像素一條的座標格線 `grid_overlay.png`，並檢查 `parts.json`。圖片超過 8192x8192 時在解碼前就拒絕。

`seethrough.py` 把角色分解成多張候選圖層，圖層會畫出被擋住的部分。See-through 裝在主套件以外的獨立環境，以子程序執行，需要 NVIDIA 顯示卡。為什麼獨立：主套件因此不需要 PyTorch，安裝檔小很多。

| 快取 | 鍵 | 行為 |
|---|---|---|
| See-through 分解結果 | 圖片內容、See-through 的 commit、seed、解析度 | 命中就不啟動模型，也不查顯示卡 |
| 縮回原圖座標的圖層 | 同上，附 SHA-256 | 第一次縮放後存回。損毀就重算 |
| 衍生檢查（v1.5.2_v2 新增） | 原圖位元組雜湊、分解快取鍵、正規化後的部件清單、程式指紋 | 重組誤差與部件涵蓋檢查的結果存成快取資料夾旁的小檔，命中就不重算 |
| APP 的 AI 分析結果 | 圖片、AI、模型、提示版本、使用者補充 | 命中就不呼叫 AI |

v1.5.2_v2 另外讓去背後的 PNG 只編碼一次、兩個 seed 共用，See-through 的 commit 每次分析只查一次。分解快取本身的鍵沒有動，因為動了每個 seed 要重跑約十分鐘。

量測紀錄（`CHANGELOG.md` 1.5.2 的「快取」一段，兩個 seed、35 層、只量一次、機器有其他負載）：解析快取命中的讀取時間由 12.06 秒降到 1.29 秒，結果逐位元相同。v1.5.2_v2 的衍生檢查快取還沒有量時間。

## 5. 像素歸屬

拆圖錯誤追到底，多半是某個像素被判給錯的部件。所以 `ownership.py` 先替每個看得見的像素決定一個擁有者，後面的補圖與檢查都以它為準。

- 主要依據是 See-through 的圖層：哪一張圖層在這個像素畫出了原圖的顏色。
- `parts.json` 的多邊形只當提示。它用來辨識圖層屬於哪個部件，把左右共用的圖層分開，並在沒有圖層證據的地方當退路。
- `refine_mask.py` 把看得見的邊界貼到影像的實際輪廓。邊緣強度沒有提高就還原成原多邊形。
- `cleanliness.py` 處理圖層雜訊：零碎小島歸給最近的部件，不丟掉像素。

v1.5.2_v2 刪掉了舊的像素歸屬路徑。環境變數 `C2S_OWNERSHIP=0` 不再有作用。要對照舊路徑，用分支 `v1.5.2`（K-64）。

### 語意加上包含關係

顏色相符不足以決定歸屬。臉上的深色妝與後髮同色時，舊版把眼睛與嘴判給後髮，頭的圖層中間因此開了洞。

![示意圖：被頭整圈圍住的區塊改歸頭，不再歸給後方的後髮](img/v1.5.2_v2/ownership.png){width=90%}

規則有兩層：

1. 語意。背層是指 `hair` 角色、而且 `z` 排在所有頭與身體之下的部件。
2. 包含關係。背層拿到的區塊如果被前方部件的像素整圈圍住，又在該部件自己的圖層範圍內，就改歸前方部件。

高品質重建的歸屬精修遵守同一條規則，不會把這些區塊搬回背層（`hq._settle_moves`）。臉旁邊連著後髮的頭髮沒有被整圈圍住，仍歸後髮。

`ownership.enclosed_behind` 另外列出所有「被整圈包住卻歸給後方部件」的區塊，只當提示。幾何上分不出蕾絲的鏤空孔與歸屬錯誤，所以它不自動改。

### 離體區塊（v1.5.2_v2）

離體區塊是一個部件圖層裡，最大連通塊以外的其他塊。

| 情況 | 處理 | 為什麼 |
|---|---|---|
| 任何大小的離體區塊 | 量測並列進品質報告，不擋發布 | v1.5.2 只報小於主體 5% 的。「人物 拷贝」的頭有 8,314 px 的離體髮線圈，原本完全沒被量到 |
| 緊貼另一個部件，材質像對方而不像自己 | 改歸對方 | 判斷用 `material.foreign`，它已經是歸屬與純度共用的材質判斷，不另寫一套 |
| 被別的部件隔開、材質像自己 | 保留 | 被頭隔開的後髮本來就該是兩塊 |
| 不貼任何部件 | 這一輪不搬，只列進報告 | 沒有可以搬過去的對象 |

像素只換主人，合成位置不變，所以初始姿勢的重組誤差不會變，由既有的 `setup_pose` 檢查驗證。

## 6. 補圖來源

被前面部件擋住、動畫時又會露出的地方要補。`exposure.py` 逐格重建畫面，找出每個部件會露出的像素，所有影格取聯集。圖層只留看得見的像素加上這一圈，其餘透明。

| 來源 | 做法 | 在哪裡執行 |
|---|---|---|
| 邊緣延伸 | 把看得見的邊緣顏色往外延伸，只適合小面積的單純色塊 | 本機，OpenCV |
| See-through | 取候選圖層在露出圈內的內容 | 本機，獨立環境，需要顯示卡 |
| 成對鏡射 | 用對側部件補 | 本機 |
| MI-GAN | 補圖模型，程式與權重都是 MIT 授權 | 本機，獨立環境，只用 CPU |
| 生成圖 | Codex 內建的 `image_gen`，見本節後半 | 雲端，要有這張圖的同意紀錄 |
| 人工修補圖 | `c2s prepare --replace <部件>=<png>`，或 APP 的人工替換 | 人工 |

每個部件試過哪些來源記在 `metadata.json`。全部沒通過的部件狀態是 `needs_manual`，列進 `repair_tasks.md`，`manual/<部件>/` 有補畫用的素材包。

補圖只對用來計算的那幾段動畫有效。加動作或改圖層順序後要重算，`validation_report.json` 的 `exposure_scope` 會檢查。為什麼只補露出圈：整塊重建試了三個版本都做不到可交付的品質（D-90）。

### Codex 產圖補單一部件（`imagegen.py`）

![產圖補單一部件：plan、prepare、Codex 產圖、apply、發布關卡](img/v1.5.2_v2/imagegen.png){width=100%}

| 步驟 | 指令 | 做什麼 |
|---|---|---|
| 列出部件 | `c2s imagegen plan <工作目錄>` | 唯讀。列出允許產圖、而且需要補的部件，每筆附原因（`needs_manual`、`foreign`、`overfill`、`review`）與已用次數。沒有 `quality/quality_report.json` 時回報 NOT_TESTED，結束碼 2 |
| 準備 | `c2s imagegen prepare <工作目錄> --part <部件>` | 取專案鎖。部件類別不允許、沒有同意紀錄、沒有要補的地方、次數用完，任一種就拒絕。通過時在使用者資料目錄建隔離資料夾，只放 `input.png`（這個部件看得見的像素、白底、要補的地方塗洋紅）與 `prompt.txt`。對位資料留在專案的 `imagegen/` |
| 產圖 | Codex 內建 `image_gen`，或 `c2s imagegen run <代號>` | `run` 不取鎖，因為它只在隔離資料夾工作而且可能跑幾分鐘。它先檢查資料夾不在 git 或專案裡、沒有多餘的檔，再以唯讀沙箱呼叫 `codex exec` |
| 融合與發布 | `c2s imagegen apply <工作目錄> --part <部件> --image <圖>` | 取專案鎖。`imagegen.fuse` 縮回原尺寸、小範圍位移對位、在看得見的像素上做 Lab 色彩匹配，只把產圖放進補圖範圍。接著走 `c2s prepare --replace` 的純度關卡與交易，被擋下就還原 |

設計決定：

- `plan` 與 `prepare` 用同一個函式 `hq.generative_roles` 判斷部件類別，兩者不會不一致。為什麼：v1.5.2 的條件只寫在 Skill 文件裡，三份文件中有兩處互相矛盾，`prepare` 也不檢查。
- 每次 `prepare` 用 `gen_repair` 既有的登記機制記一次，上限 3 次，與舊流程的 `--begin` 共用同一個計數。不新增第二份計數檔。
- 專案鎖用既有的 `project_lock`。它在同一執行緒可重入，`apply` 內層呼叫的 `prepare --replace` 不會卡住。
- 原圖本來就透空（alpha 不超過 `ALPHA_MIN`）的像素從補圖範圍扣掉，融合後保持透明。捲髮之間的縫不會被補成白色或灰色。
- 對位用 alpha 250 以上的像素，所以整張 alpha 只有 251 左右的角色（04_jester）也對得上。

融合那一步比較過 OpenCV seamlessClone（Poisson）的三種設定。盲測審查判定沒有實質改善，所以不整合。紀錄在 `docs/acceptance/v1.5.2/imagegen_1203pm/`。

## 7. 高品質區域級重建

`--quality high` 在拆圖之後多跑 `hq.py`。它以完整的部件輪廓重建每個部件，並以「缺口」為單位選來源。缺口是補圖區裡的一塊連通區域。

![每個缺口各自走一次候選階梯，前一個通過就不試後面的](img/v1.5.2_v2/hq_ladder.png){width=100%}

- 重建前已發布的內容是每個缺口的基準。基準在該缺口通過檢查就保留。
- 每個候選都要通過對位、配色、純度與接縫檢查，才會被該缺口採用。
- 所有來源都沒通過的缺口維持重建前的內容，並列入人工補畫。其他缺口不受影響。
- 原圖看得見的像素逐點不變。
- v1.5.2_v2：重建之後以交付的圖層重新量測雜訊。v1.5.2 的雜訊在重建前量，重建產生的碎片不會出現在報告裡。

### 只有剛體道具與後方背層用生成式候選

See-through、MI-GAN、紋理合成這三種自動來源，以及 Codex 產圖，只開放給兩類部件（`hq.generative_roles`）：

| 部件 | 判斷方式 | 處理 |
|---|---|---|
| 剛體道具 | 角色是 `prop` | 走完整的候選階梯 |
| 後方背層 | 角色是 `hair`，而且 `z` 在所有頭與身體之下 | 走完整的候選階梯 |
| 其他：頭、身體、四肢、裙子 | 以上皆非 | 只接受人工提供的候選（`hq/import/<部件>*.png`）。沒有就維持重建前，缺口列入人工補畫 |

依據寫在 `hq.GENERATIVE_BASIS`：v1.5.1 的審查中，頭與身體用紋理合成的 8 個部件全數變差。v1.5.2 的先導角色由兩位審查者判定，剛體道具與後方背層變好，手臂變差。手臂到 12/04 只有 1 個過關樣本（K-94）。

不在允許清單的部件也不接收從別的部件搬進來的像素。搬移後留下碎點的搬移會被撤回。搬入像素全部被撤回的部件不重寫圖層。

High Quality 的完成標記是 `hq/report.json`。`hq._publish` 會寫這個檔並刪掉 `expose/state.json`，因為後者代表「圖層是露出圈裁切後的狀態」，High 的圖層不是。APP 的階段判斷（`service.py`）在 `hq/report.json` 存在時把補圖階段算完成。

## 8. 發布關卡

換上的圖層有下列任何一種缺陷就不發布（`quality.BLOCKING`）：

| 缺陷 | 意思 |
|---|---|
| `foreign` | 圖層裡混進別的部件的畫面 |
| `overfill` | 補圖超出這個部件應有的範圍 |
| `review` | 多個判斷來源互相矛盾，待複核 |
| `uncovered` | 動畫會露出、卻沒有內容的區域 |
| `protected` | 原圖看得見的像素被改了 |
| `intrudes` | 補圖蓋到初始姿勢顯示為別的部件的地方 |

`foreign` 先用附近部件的顏色判斷。顏色分不出時，例如深色後髮補在深色臉部彩繪後方，改看這個部件自己看得見的材質（`material.palette`、`material.foreign`），符合自己材質的像素不算混入。材質樣本只取內縮 2 px 的像素，否則歸屬圖沿邊多收的鄰居顏色會被當成自己的材質。把遮擋者整塊照抄進補圖區仍會被擋。

空圖層（v1.5.2_v2）：產生端在特效圖層沒有足夠可見內容時不寫出圖層、不建插槽，門檻沿用既有的碎屑上限。驗收端對所有部件類別檢查不透明像素數大於 0。兩處都要，因為既有專案的空圖層只有驗收端抓得到。

被擋下時，`pipeline.expose_part` 丟出 `Blocked`。外層的交易把已發布的檔案還原。被擋下的圖層與缺陷標示圖另存到 `candidates/<時間>/`，供人比較，交付不含它。

### 純度關卡的校準（v1.5.2_v2）

用美術計分表與 12/03 的逐部件判定量了一次現行關卡（`docs/acceptance/v1.5.2_v2/art/purity_calibration.md`）：50 筆純度缺陷涉及 24 個部件，逐筆對照審查理由是相符 5、推定相符 3、誤報 10、無法判斷 22、版本不同 10。漏報遠多於誤報，因為關卡依設計看不到「歸屬錯在部件內」的像素。

規則沒有改。只有在誤報下降、而且 `tests/test_purity.py` 的「照抄遮擋者要擋下」仍通過時才改；「近黑對近黑被誤判」在現有資料上是 0 像素，前提不成立（K-106）。

## 9. 人工修補保護與交易還原

人工修補過的部件有三層保護：

- 重建時，人工修補圖通過純度檢查、歸屬也沒變，就原樣保留。
- 需要寫入時，只寫這次搬進來的像素。人工擦掉或改過的像素不會被原圖蓋回。
- 修補狀態 `replaced` 與來源紀錄 `provenance.json` 保留。

人工修補圖與來源紀錄放在來源圖片旁的 `<圖名>.overrides/`，不在工作目錄內。為什麼：工作目錄可以整個刪掉重建，人工成果不能跟著消失。

![一次寫入操作的交易：任何一步被擋下、失敗或取消，就還原到快照](img/v1.5.2_v2/transaction.png){width=100%}

`workdir_snapshot.py` 定義快照範圍，指令列與 APP 共用：

| 在快照範圍內 | 不在範圍內 |
|---|---|
| `parts.json`、`metadata.json`、`rig.json`、`animations.json`、各份報告 | `spine/history/`、Viewer 的狀態檔 |
| `layers/`、`masks/`、`repair_masks/`、`expose/`、`spine/`、`hq/`、`manual/`、`gen_inputs/`、`visual_review/`、`seethrough_candidates/`、`reference_candidates/` | `expose/cache/`，它以內容為鍵，留著不會被誤用 |
| 來源旁的 `<圖名>.overrides/` | 預覽 GIF、`imagegen/`、使用者自己放的檔案 |

還原時，多出來的檔案刪掉，改過的寫回。`character.json` 最後寫，開著的 Viewer 才不會讀到新 JSON 配舊 Atlas。有檔案被其他程式開著而寫不回去時，錯誤訊息會列出是哪些檔案。

已知的限制寫在程式註解裡：同一張圖的兩個工作目錄共用一個 overrides 資料夾。兩邊同時寫入又遇到失敗時，其中一邊的修改會被蓋回。

## 10. 骨架與 Mesh

`rig_builder.py` 依 `metadata.json` 建骨架，每個部件掛一根骨頭。座標全部由資料推算，程式裡沒有寫死的角色座標。

`mesh.py` 把部件切成三角網格，輸出成 Spine 3.8.99 的 mesh attachment。

| 項目 | 內容 |
|---|---|
| 預設 | 關閉。關閉時的輸出與沒有 Mesh 的版本逐位元相同，十個角色實測 10 之 10 |
| 目標面數 | 全角色 100 到 3,000 個三角面。這是目標與上限，不保證到得了 |
| 配置 | `adaptive` 在輪廓與關節加密，`uniform` 是均勻格點 |
| 個別部件 | 可以單獨開關，或指定相對密度 |
| 剛體 | 道具、地面、特效預設維持一般貼圖，除非個別啟用 |
| 權重 | 每個頂點最多 4 根骨頭 |
| 頂點上限 | 每個 attachment 32,767 個頂點。Spine 3.8 的 runtime 以 short 讀三角形索引，超過不報錯但畫面會錯 |
| 三角化 | OpenCV 的 Delaunay，沒有新增套件 |

### 網格在圖層定案後才建立

露出範圍的計算與之後的補圖會改寫圖層。如果先建網格，三角形會落在後來變透明的地方。所以順序是：

1. 露出範圍照一般貼圖的骨架計算（`mesh.region_skeleton`）。
2. 圖層定案。
3. 匯出前，`mesh.rebuild` 依最後的圖層建立網格，並處理動畫中會翻面的三角形。

增量更新據此把網格排除在動畫與露出範圍的輸入之外（`incremental._rigid`）。所以完整重跑與增量更新得到相同的結果。`mesh.configure` 失敗時專案回到原狀。

v1.5.2_v2：Mesh 開著、輸入沒變時不重建網格。鍵存進 `rig.json`，跟著交易一起還原。鍵包含網格設定、去掉網格欄位的骨架、圖層、遮罩、動畫、調幅、metadata、原圖、候選的雜湊與程式指紋。為什麼放這麼多：漏一項就會沿用舊網格，多放只會多重建幾次。

Python 模擬預覽只模擬部件整片移動，不顯示網格變形。沒有在官方 Skeleton Viewer 實際播放 mesh，也沒有量記憶體，這一項的驗收狀態是 NOT_TESTED。

## 11. 動畫與品質檢查

`animation_builder.py` 依骨頭的角色查模板，產生 Idle，可加 Happy、Walk、Shake。半身角色沒有 Walk 與 Shake。

可調的參數放在 `parts.json` 的 `motion_overrides`：

| 參數 | 意思 | 範圍 |
|---|---|---|
| `energy` | 動作幅度 | 0 到 2.5 |
| `hair` | 頭髮擺動 | 0 到 2.5 |
| `body` | 身體彈性 | 0 到 2.5 |
| `speed` | 動畫速度 | 0.5 到 2.0 |

`quality.py` 逐格量測，並與初始姿勢比較：

| 量測 | 抓什麼 |
|---|---|
| `hole` | 角色內部新出現的透明破洞 |
| `gap` | 關節縫隙 |
| `attach` | 應該接觸的兩個部件分開了 |
| `intrude` | 道具穿進原本沒接觸的部件 |
| `exposure` | 不可靠的補圖在動畫中被看見 |
| `seam` | 相接部件之間透出背景的細縫 |

`c2s refine` 最多修正 3 輪。它在最差的影格找出影響最大的那根骨頭，把幅度減半再重做動畫。沒有改善就回到最好的那一輪。

`validator.py` 檢查實際輸出，寫出 `validation_report.json`。每一項的狀態是 PASS、FAIL、BLOCKED 或 NOT_TESTED，每段動畫另有自己的結論。`c2s check` 是唯讀版本，不寫工作目錄。

### 美術品質的兩關

數值量測分不出補圖畫得好不好。所以美術品質另外由獨立的目視審查判定，分成兩關：

| 關卡 | 問題 | v1.5.2 的紀錄 | v1.5.2_v2 的紀錄 |
|---|---|---|---|
| No Regression | 新版有沒有比重建前差 | PASS。兩個角色有部件變差，已撤回到重建前 | 待十個角色重跑與盲測 |
| Layer Quality | 每個部件單獨看是否合格 | FAIL。12/03 的審查中 104 個部件合格 6 個 | 待十個角色重跑與盲測 |

v1.5.2_v2 新增美術計分表 `scripts/release/art_scorecard.py`：對每個交付圖層量不透明像素數、離體區塊的數量與面積、硬邊比例，並與逐部件判定並列。它也能比較兩個版本的角色資料夾，有項目變壞時結束碼非零。硬邊比例只當參考，因為盤點時有兩個反例。

改之前的基準（`docs/acceptance/v1.5.2_v2/art/baseline.md`）：交付版 103 個圖層中 1 個空圖層（06_ 的 `fx`），28 個圖層有離體區塊，其中 22 個是 12/03 審查判不合格的部件。審查的第 104 個部件（转场2 的 `arm_extra`）在 12/04 重寫後已不存在。

<!-- V2-ART-RESULT -->

## 品質門檻與設定理由

每個門檻都是先量真實角色、再對照審查者目視判斷後定下的，數值寫在自動測試裡（`tests/test_guardrails.py` 等），決策與量測紀錄見 `docs/DECISIONS.md` 的 D-21、D-31、D-34、D-60、D-64、D-93、D-98、D-108。之後的版本不能為了讓結果過關而放寬門檻。v1.5.2_v2 沒有改任何門檻。

### 動畫：逐格檢查

| 檢查 | 門檻 | 為什麼是這個數字 |
|---|---|---|
| 初始姿勢與原圖的差異 | 平均差異 ≤ 0.02，只算角色範圍 | 原本整張畫布一起平均，白底會把差異稀釋掉，連整個轉反了都能通過（實測 0.019） |
| 破洞 | 新增的透明破洞 ≤ 角色面積 0.3% | 只算被包住、又不是新碰觸圍出來的透明區。腋下、捲髮的凹口不算 |
| 關節縫隙 | 新增的透明夾縫 ≤ 原本接觸範圍的 10% | 手臂只重疊 2 px 的測試角色量到 0.106 到 0.136，目視確實看得到縫 |
| 部件交界細縫 | 透出背景的量 ÷ 角色高度 ≤ 0.15 | 審查者指出有白縫的影格是 0.20 到 0.40，判沒問題的最高 0.116 |
| 手與道具接觸 | 重疊至少保留初始的 60% | 依真實角色修正前後的實測值 |
| 穿插 | 新的重疊 ≤ 較小部件面積的 2% | 揮旗子打進頭部的測試量到 65%。正常前後關係的手臂與後髮是 5%，所以頭髮排除在外 |
| 補圖露出 | 不可靠的補圖露出 ≤ 部件面積 2% | 依真實角色修正前後的實測值 |

### 圖層：每張部件圖本身

| 檢查 | 門檻 | 為什麼是這個數字 |
|---|---|---|
| 零碎小島 | ≤ 2 個 | 被擋得很碎的部件，看得見的部分本來就會分成幾小塊，設 0 會誤判 |
| 小破洞 | ≤ 2 個 | 同上。原圖本來透明的地方不算 |
| 半透明邊緣 | 平均寬度 ≤ 3.5 px | 沒被處理過的手繪原圖，柔邊本來就有 2 到 3.3 px |
| 邊緣染色 | ≤ 10% | 清理後 93 個圖層的實測分布 |
| 空圖層 | 不透明像素數為 0 就不通過 | 空的圖層在 Spine 裡是一個看不到的插槽 |
| 混入別的部件、補超出範圍、改到原圖看得見的像素 | 出現就不換上 | 這三種在動畫裡一定看得出來，所以不設容忍量 |

### 雲端產圖的融合

| 檢查 | 門檻 | 為什麼是這個數字 |
|---|---|---|
| 看得見的區域和原圖的差異 | ≤ 0.10 | 產圖若改了姿勢（實測 0.26）或重畫整個角色（0.15 到 0.22）會被擋下 |
| 接縫帶的差異 | ≤ 0.12 | 改成同位置比較後，皮膚接花環這類材質交界不再一律超標 |
| 照抄遮擋物的比例 | ≤ 60% | 防止把擋在前面的東西直接畫進被擋的地方 |
| 同一部件嘗試次數 | 3 次 | 超過就停止產圖，列入人工補畫 |

## 12. Skeleton Viewer 同步

`viewer_bridge.py` 負責開啟、同步、驗證、關閉官方 Skeleton Viewer 3.8.99。Viewer 與 Java 不隨產品散布，由使用者下載。下載時核對 SHA-256。

![同步流程：先在暫存區驗證，通過才發佈，失敗維持上一版](img/v1.5.2_v2/viewer_sync.png){width=100%}

- Viewer 每 0.25 秒檢查 JSON 與 Atlas 的修改時間。所以發佈順序固定為圖片、貼圖頁、Atlas、JSON，只讓最後寫入的 JSON 觸發一次重新載入。
- 每次發佈前把上一版存進 `spine/history/`，最多留 20 份。`c2s viewer sync --restore` 與 APP 的「版本還原」回到上一版。
- APP 另外把每一版的動畫參數記在 `assistant_history.json`，並把這次改到的圖層舊版存進同一份歷史。還原時參數、網格、圖層一起回去。「還原上一版網格」和「版本還原」是同一個動作。
- 自動測試只把 Viewer 開在隔離桌面。使用者的桌面不會跳出視窗。
- Java 的命令列帶完整的 jar 路徑。Windows 帳號名稱超出系統字碼頁時，Viewer 打不開（K-116）。

`spine38_runtime.py` 用 Viewer 的 jar 裡的官方 3.8 runtime 取樣，核對匯出的 JSON 讀得進去。

## 13. 增量更新與「內容沒變不重寫」

目標是調一個參數時，只重做受影響的階段。

| 機制 | 位置 | 做法 |
|---|---|---|
| 整條流程續跑 | `pipeline.run` | 每個階段的指紋是前一階段的指紋加上它自己的輸入。上游變了下游一定重做。紀錄在 `run_state.json` |
| 參數更新 | `incremental.py` | 動畫、露出範圍、匯出三個階段各記輸入的雜湊。全部相同就沿用。紀錄在 `incremental.json` |
| 生成完成時寫增量紀錄（v1.5.2_v2） | `pipeline.run` | 階段迴圈結束後用 `incremental` 既有的成分函式寫一次紀錄。High Quality 不寫，因為增量更新的 expose 走 Standard |
| 只改速度 | `incremental.py` | 速度只縮放時間。露出範圍的輸入用去掉速度後的動畫，所以不重算 |
| 局部替換不重做其他部件的融合（v1.5.2_v2） | `image_processor.py` | 已完成的專案替換單一部件時，跳過 See-through 與參考圖的融合，其他部件的補圖來源紀錄從舊的 metadata 放回去 |
| 補圖快取 | `expose/cache/` | 以內容為鍵，最多 400 個檔，最久沒用的先淘汰 |
| 內容沒變不重寫 | `save_json`、`write_if_changed`、`save_image` | 寫檔前先比對內容，相同就不寫 |
| 三方比較 | `c2s update` | 以上次同步的值為基準。只有一邊改的參數直接採用。兩邊都改且值不同才停下，結束碼 2 |

為什麼生成時要寫增量紀錄：v1.5.2 的 `pipeline.run` 從不寫 `incremental.json`，剛生成的專案第一次調參會整條重做。為什麼局部替換要跳過融合：原本它對所有部件重做融合再丟掉結果，同時也讓其他部件的候選紀錄從 metadata 消失。

量測紀錄：

- v1.5.2，調一個動畫參數後更新一次（01_magician 副本，各跑 3 次）：寫入的檔案由 47 個降到 8 個，寫入量由 5.76 MB 降到 0.28 MB，耗時中位數 1.07 秒與 1.27 秒，差異在量測雜訊內。
- v1.5.1（`CHANGELOG.md`，角色「人物 拷贝」，中位數）：只改速度由 107.7 秒降到 1.05 秒。幅度調到沒算過的值是 44.4 秒，因為補圖要重算。
- v1.5.2_v2 的四項速度修正，修改前後的量測還沒有做。

幅度調到沒算過的值時，補圖融合的時間沒有縮短（K-112）。唯一的加速做法是讓本機候選不對位，會改變候選通過與否，要重做目視驗收。

### 防誤重生

`c2s run` 對已有成果的工作目錄會拒絕，不改任何檔案，並列出各操作該用的指令。有圖層、部件資料或骨架就算已有成果。要整個重做得加 `--regenerate`，它先把現有成果複製到 `backups/<時間>/`。

## 14. 工作目錄的每個產出

工作目錄是 `output/<圖名>/`，或 `-w` 指定的資料夾。正式設定在原圖旁邊，不在這裡。

| 項目 | 分類 | 內容 | 刪掉會怎樣 |
|---|---|---|---|
| `parts.json`、`metadata.json`、`rig.json`、`source_rgba.png` | 必要 | 部件設定、部件幾何、骨架（含網格的鍵）、去背後的原圖 | 要從頭重跑 |
| `layers/`、`masks/` | 必要，含人工成果 | 部件圖層與遮罩 | 人工修補無法重生 |
| `spine/` | 必要，也是交付內容 | JSON、Atlas、貼圖、`history/` | `history/` 沒了就不能還原 |
| `expose/draft/`、`expose/state.json` | 修復狀態 | 裁圖前的草稿與圖層雜湊。High Quality 專案沒有 `expose/state.json` | 無法判斷圖層是否被人改過 |
| `tuning.json`、`run_state.json`、`repair_history.json`、`assistant_history.json`、`visual_review/` | 修復狀態 | 自動調幅結果、續跑紀錄、嘗試次數、還原用的參數、目視判定 | 續跑、還原、次數上限失效 |
| `backups/`、`candidates/` | 修復狀態 | 重新生成前的備份、被擋下的候選 | 失去備份 |
| `expose/cache/`、`incremental.json`、`animations.json` | 快取 | 補圖結果、增量紀錄、由骨架與參數推得的動畫 | 可以刪，下次重算 |
| `seethrough_candidates/`、`hq/` | 快取 | 候選圖層、高品質重建的候選與報告 | 可以刪，重算要顯示卡與數分鐘。刪掉 `hq/report.json` 會讓 APP 把 High Quality 專案的補圖階段顯示為未完成 |
| `deliver/`、`preview/` | 交付內容 | 交付資料夾的複本、Python 模擬預覽 | 可以刪，數秒到數十秒重做 |
| `report/`、`manual/`、`quality/`、`validation_report.json`、`repair_tasks.md`、`layer_preview.png`、`grid_overlay.png` | 診斷 | 檢查圖、補畫素材包、品質報告、驗收報告 | 可以刪，重跑對應階段。沒有 `quality/quality_report.json` 時 `c2s imagegen plan` 回報尚未檢查 |
| `gen_inputs/`、`parts.template.json` | 暫存 | 給雲端生圖的標記圖、部件範本 | 可以刪 |
| `imagegen/` | 暫存 | Codex 產圖的對位資料 `<部件>.json` 與融合結果 `<部件>.fused.png` | 已 prepare 未 apply 的部件要重跑 `c2s imagegen prepare`（會再用掉一次） |
| `review/` | 診斷 | 審查時人工留下的圖，沒有程式讀寫 | 可以刪 |

中間檔和 `deliver/` 放在同一層（K-96）。APP 的「開啟資料夾」在交付資料夾已產生時直接開 `deliver/`。

## 15. 版本演進

只列 `CHANGELOG.md` 有紀錄的內容。

| 版本 | 主要改變 |
|---|---|
| 1.4.1 | 新增部件交界細縫檢查與逐動作結論。補圖來源加入 MI-GAN。頭部擠壓伸展。露出計算的畫面由最長邊 480 提高到 1024 |
| 1.5.0 | 正式輸出改為 Spine 3.8.99 JSON，一併產生 Atlas 與貼圖頁。接上官方 Skeleton Viewer 的開啟、同步、驗證、關閉。`c2s doctor` 檢查 Java 與 Viewer |
| 1.5.1 | 桌面 APP。一次套用多個參數。增量更新。只修一個部件。共用專案鎖。唯讀的 `c2s check`。精簡的交付資料夾。AI 設定與送圖前詢問。Viewer 自動化只用隔離桌面。`c2s update` 三方比較 |
| 1.5.2 | 區域級混合重建。Mesh。輕量 Skill 與每種操作一條固定指令。防誤重生。解析快取按需載入。基本安全檢查。核心編譯成原生模組。五官留在頭部、人工修補不被蓋回、網格在圖層定案後建立、Skill 只認可信位置。Codex 產圖換得上去，Skill 對道具與後方頭髮一律產圖 |
| 1.5.2_v2（程式版本 1.5.2.post2） | APP 開放版本還原、還原上一版網格、重新補圖與人工替換，移除局部補圖。`c2s imagegen plan`，產圖的部件類別、專案鎖與次數上限由程式檢查。空圖層不交付、離體區塊不論大小都量測、大型離體區塊依相鄰與材質改歸、High Quality 重建後重新量測。四個慢點。刪除舊的像素歸屬路徑、v1.0 時期的報告與證據圖、沒有引用的量測腳本。交付腳本以單一標籤命名，重跑不刪使用者附加的檔案 |

v1.5.2 的定位在開發中途由商業上市版改為 PoC 最終版。延後的項目：軟體授權系統、Spine 授權談判。不做的項目：Spine 4.x、IK、表情、常駐模型服務、遙測。

被刪掉的 v1.0 時期報告與證據圖仍在分支 `v1.5.2` 與 git 歷史。

## 16. 基本安全與核心保護

這是 PoC 等級的基本檢查，不是商業等級的安全審查。v1.5.2 的完整紀錄在 `docs/acceptance/v1.5.2/security/SECURITY_CHECK.md`，結論是未解決的 Critical 0、High 0。v1.5.2_v2 的發布關卡在 `docs/acceptance/v1.5.2_v2/`，以發布時的紀錄為準。

| 項目 | 做法 |
|---|---|
| 路徑越界 | 專案資料帶來的路徑都經過 `character_to_spine.inside`。它先解析連結，結果不在專案底下就拒絕 |
| 資料夾連結 | 取得專案鎖後先跑 `check_project`。專案內有連到外部的連結就拒絕寫入 |
| 異常輸入 | 超深巢狀的 JSON、超大圖片、Atlas 頁名越界都有測試（`tests/test_security.py`） |
| 對外傳送 | 送圖給 AI 與雲端生圖都要同意紀錄。其他連網只有使用者觸發的下載，下載檔核對 SHA-256 |

沒做的部分：直接以 Python 呼叫核心函式不經過專案鎖，所以不受連結檢查保護。See-through 的獨立環境沒有做漏洞查詢。

### 核心保護

- `scripts/release/build_core.py` 用 Cython 把核心模組編成 `.pyd`。安裝後的資料夾不含核心的 `.py` 與 `.pyc`。
- `scripts/release/audit_package.py` 稽核發布包。它檢查核心原始碼、wheel、`.c`、`.pdb`、`.git`、`tests/`、私鑰樣式、開發機路徑。命中 0 才算通過。
- 編譯只提高逆向成本。原生模組仍可被逆向分析。
- 遠端分支上已有核心原始碼。編譯不會讓它消失，這一點只記錄、沒有處理。
- 安裝檔沒有程式碼簽章，建置紀錄標示 `code_signing: unsigned`。

## 17. 模組責任表

核心 `src/character_to_spine/`：

| 模組 | 責任 |
|---|---|
| `cli.py`、`pipeline.py` | 子命令、結束碼、階段串接、防誤重生、備份 |
| `__init__.py` | 版本、專案鎖、路徑檢查、內容沒變不重寫的寫檔函式 |
| `analyzer.py` | 讀圖、去背、檢查 `parts.json`、衍生檢查快取 |
| `image_processor.py` | 依 `parts.json` 切出圖層，回報需要人工的部件，局部替換 |
| `ownership.py`、`refine_mask.py`、`cleanliness.py`、`material.py` | 像素歸屬、邊界貼齊、圖層雜訊與離體區塊、材質判斷 |
| `seethrough.py`、`inpaint.py` | 兩個本機模型的子程序執行器 |
| `exposure.py` | 露出範圍與補圖來源鏈 |
| `hq.py` | 高品質區域級重建、允許產圖的部件類別 |
| `gen_repair.py`、`fusion.py`、`reference.py` | 生成式補圖的紀錄與次數、融合、同角色參考圖對位 |
| `imagegen.py` | Codex 產圖補單一部件：清單、隔離資料夾、`codex exec` 呼叫、本機對位融合 |
| `rig_builder.py`、`animation_builder.py`、`mesh.py` | 骨架、動畫模板、網格 |
| `quality.py`、`validator.py`、`repair_log.py` | 逐格量測與自動修正、驗收報告、回修紀錄 |
| `spine_exporter.py`、`atlas.py`、`spine38_runtime.py` | Spine 3.8.99 JSON、Atlas、官方 runtime 取樣 |
| `viewer_bridge.py`、`spine_bridge.py` | Skeleton Viewer 同步、Spine Editor 橋接 |
| `incremental.py`、`workdir_snapshot.py` | 增量更新、失敗還原 |
| `preview.py`、`report.py`、`manual_kit.py`、`deliver.py` | Python 模擬預覽、檢查圖、補畫素材包、交付資料夾 |
| `doctor.py` | 環境檢查 |

其他：

| 位置 | 責任 |
|---|---|
| `src/character_to_spine_assistant/` | 桌面 APP：`app.py` 視窗、`service.py` 服務層、`agent.py` AI 轉接 |
| `skills/character-to-spine/` | `SKILL.md`、`references/`、啟動器 `skills/character-to-spine/scripts/c2s.py`、`install.ps1` |
| `packaging/` | PyInstaller 與 Inno Setup 的設定、授權全文 |
| `scripts/release/` | 建置、稽核、測試、美術計分表、交付組裝 |
| `scripts/dev/` | 文件轉 PDF、文件流程圖、簡報產生、量測腳本 |
| `tests/` | 回歸測試 |
| `openspec/` | 規格、變更提案、設計、工項 |

## 18. 建置與維護

環境是 Windows x64 與專案的 `.venv`。相依套件用 `pip install -e ".[build,assistant,dev]"` 安裝。

### 跑測試

```
.venv\Scripts\python.exe -m pytest tests\test_mesh.py -q
.venv\Scripts\python.exe scripts\release\run_tests.py --name dev
.venv\Scripts\python.exe scripts\release\run_tests.py --name dev --resume
```

- 第一行跑單一測試檔。跑 APP 的測試前設定 `QT_QPA_PLATFORM=offscreen`。
- `run_tests.py` 一個測試檔一批，每批寫檢查點到 `output/test_runs/<名稱>.json`。`--resume` 只跑還沒通過的批次。
- 在 git worktree 工作時設定 `PYTHONPATH=<worktree>\src`。`.venv` 的可編輯安裝指向主目錄的 `src`。
- 改文件後跑 `scripts/release/check_layout.py`、`tests/test_layout.py` 與 `tests/test_skill_docs.py`。它們檢查文件寫到的路徑存在，以及寫到的 `c2s` 子命令與選項存在。
- 這台開發機的記憶體一次只夠跑一個重工作。回歸、建置、角色重跑不要重疊。

兩條會被測試擋下的規則：核心不得有角色名稱、部件專屬名稱或固定座標的個案條件。邊界是算式的切片不可直接解包，Cython 3.3 會編譯失敗。

### 建置

```
.venv\Scripts\python.exe scripts\release\build_core.py --out build\core
.venv\Scripts\python.exe scripts\release\build_assistant.py --core cython --out <輸出資料夾>
.venv\Scripts\python.exe scripts\release\build_skill.py
.venv\Scripts\python.exe scripts\release\audit_package.py <資料夾>
```

1. `build_core.py` 需要 C 編譯器，Windows 上是 MSVC Build Tools。
2. `build_assistant.py` 用 PyInstaller 打包 APP 與 `c2s.exe`，收集授權全文，稽核內容，再產生可攜版 ZIP 與安裝檔。沒有 Inno Setup 6 時只產生可攜版。
3. `build_skill.py` 把 Skill 原樣複製成安裝包，並掃描金鑰與開發機路徑。
4. 安裝檔把 `c2s.exe` 的位置寫到 `cli.json`，解除安裝時移除。

### 組裝交付

```
.venv\Scripts\python.exe scripts\release\deliver.py --build <build_assistant.py 的輸出資料夾> --commit <release commit> --check
.venv\Scripts\python.exe scripts\release\deliver.py --build <build_assistant.py 的輸出資料夾> --commit <release commit>
```

`deliver.py` 先在暫存資料夾組出三份交付物，再和 `output/v1.5.2_v2/` 的現有交付物比對。交付標籤只定義在 `scripts/release/assemble.py` 的 `LABEL`，資料夾名稱都由它推得。為什麼：v1.5.2 的腳本把版本寫死在路徑裡，每一版都要複製一支新的。

| 資料夾 | 內容 | 對象 |
|---|---|---|
| `Character-to-Spine-v1.5.2_v2-Developer-Master/` | 原始碼、OpenSpec、建置紀錄、測試、安全報告、驗收資料、角色成果、文件、面試簡報 | 內部，不對外 |
| `Character-to-Spine-v1.5.2_v2-PoC/` | APP 安裝檔與可攜版、Skill、使用手冊與公開版架構說明、授權聲明 | 操作的人 |
| Interview-Final | 面試成果資料夾（`scripts/release/interview_final.py`） | 面試 |

- 使用者要附在 PoC 的內容放在 `output/v1.5.2_v2/PoC-extras/`。組裝在 PoC 內容掃描之後原樣帶入，雜湊另列在 `SHA256SUMS-extras.txt`，PoC 的 README 有「使用者附加」一節分開列示。
- 重跑時，現有交付資料夾裡有不在它 `SHA256SUMS.txt` 的檔案就停下並列出，不刪任何檔。為什麼：2026-12-04 重跑交付時，使用者手動放進去的影片與回信被刪過一次。
- 加上 `deliver.py` 的檢查選項（`--build <資料夾> --commit <commit> --check`）時只核對、不寫入。

### 更新文件

```
.venv\Scripts\python.exe scripts\dev\doc_diagrams.py docs\img\v1.5.2_v2
.venv\Scripts\python.exe scripts\dev\md_to_pdf.py docs\ARCHITECTURE_INTERNAL.md
```

- 現行文件只有一份，在 `docs/` 根目錄，進版控：`ARCHITECTURE.md`（PoC 的 `Architecture.pdf`）、`ARCHITECTURE_INTERNAL.md`（Developer-Master 的 `Architecture.pdf`）、`USER_GUIDE.md`（`User-Guide.pdf`）。PDF 印在原稿旁，不進版控。
- `md_to_pdf.py` 不是完整的 Markdown 解析器，不支援巢狀清單、HTML 區塊與 Mermaid。所以要印成 PDF 的文件，流程圖用 `doc_diagrams.py` 產生的 PNG。`README.md` 不印 PDF，可以用 Mermaid。

### 沒有驗收的項目

接手前要知道下列項目的紀錄是 NOT_TESTED 或 BLOCKED（完整清單見 `docs/KNOWN_ISSUES.md` 的 v1.5.2 與 v1.5.2_v2 兩節）：

- Mesh 在官方 Viewer 的實際播放與記憶體。
- 真實視窗的人工逐項操作。v1.5.2_v2 開放的 APP 功能只有離屏測試與可攜版自我檢查。
- Claude Code 與 Codex 自然語言入口的重測。
- v1.5.2_v2 速度修正的前後量測。
- 十個角色在官方 Viewer 以單圈長度重新擷取。
- 新角色的通用性。沒有未用過且有使用權的新圖片。
- 原生 `.spine` 專案。沒有 Spine Editor 授權。
