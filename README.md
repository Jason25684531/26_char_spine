# Character-to-Spine

把一張 2D 角色圖變成可以在 Spine 播放的骨架動畫。Windows 桌面工具。
輸入一張 PNG 或 JPG。輸出透明分層 PNG、Spine 3.8.99 JSON、Atlas、貼圖、動畫預覽 GIF 與驗收報告。
目前是 v1.5.2_v2 概念驗證（PoC）。拆圖、骨架、動畫、匯出可以自動跑完。被遮住的複雜區域補得不夠好時，要人工修整，工具會標出要補的範圍。「通過發布關卡」不等於「美術合格」，前者是程式量得到的檢查，後者要人看。

- 架構說明：[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)（公開版）、[docs/ARCHITECTURE_INTERNAL.md](docs/ARCHITECTURE_INTERNAL.md)（開發者版）
- 使用手冊：[docs/USER_GUIDE.md](docs/USER_GUIDE.md)
- 已知問題：[docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md)

| 項目 | 內容 |
|---|---|
| 版本 | 交付標籤 `v1.5.2_v2`，程式版本 `1.5.2.post2`（同一版；套件版本不接受底線）。PoC |
| 平台 | Windows |
| 入口 | 桌面 APP、Claude Code 與 Codex 的 Skill、`c2s` 指令列 |
| 動畫 | Idle 一律包含，可加 Happy、Walk、Shake |
| 輸出格式 | Spine 3.8.99 JSON 與 Atlas。不產生原生 `.spine` 專案 |
| 雲端 | 預設在本機處理。分析新圖要你同意才送 AI 服務；用 Skill 時，`c2s imagegen plan` 列出的道具與後方頭髮會上傳單一部件標記圖給 Codex 產圖，上傳前會告知，說不要就不送。APP 不產圖 |

## 目錄

1. [實際畫面](#實際畫面)
2. [流程](#流程)
3. [系統組成](#系統組成)
4. [安裝與三種使用方式](#安裝與三種使用方式)
5. [指令一覽](#指令一覽)
6. [品質模式](#品質模式)
7. [資料安全](#資料安全)
8. [已知限制與待優化](#已知限制與待優化)
9. [專案結構](#專案結構)
10. [開發與測試](#開發與測試)
11. [授權與第三方](#授權與第三方)

## 實際畫面

### 桌面 APP

![桌面 APP 主視窗：左側角色預覽與部件清單，右側自動化步驟、動畫類型、部件檢查，下方狀態列列出待優化項目與建議](docs/assets/readme/app_main.png)

截圖是 v1.5.2_v2 的 APP 離屏拍攝的畫面，示範角色是驗收角色「人」，跑完品質檢查之後。狀態列寫出「待優化 N 項」，每一項附建議做法。

### 補圖的修復前後

被頭擋住的後髮，原圖裡看不到。動畫一轉頭就會露出來，所以要補。下圖由左到右是原圖裁切、上一版交付、這一版（Codex 產圖後在本機對位融合）。上排是透明格底，下排是深灰底。

![後髮修復前後對比：原圖裁切、上一版交付、這一版](docs/assets/readme/repair_hair_back_before_after.png)

兩位獨立審查者都判這一版的後髮比上一版好，但單獨看仍待優化。這張圖說明工具能補到哪裡，不代表美術可以直接使用。

這張後髮是 2026-12-02 驗證輪產生的，當時還沒有 `c2s imagegen`。它有 50 個像素被純度檢查標記，所以是逐像素補丁放進交付版，沒有經過發布關卡。之後用 `c2s imagegen` 在測試複本重做同一個部件，通過了發布關卡，但沒有換進交付版。v1.5.2_v2 的角色重跑會重新評估這個候選。

### 動畫預覽

<img src="docs/assets/readme/preview_happy.gif" alt="Happy 動畫預覽，Python 模擬算圖" height="320">

預覽 GIF 由本程式的 Python 模擬算圖產生，不是 Spine 的算圖。實際播放以官方 Skeleton Viewer 3.8.99 為準。

## 流程

```mermaid
flowchart LR
    IMG["角色圖片<br>PNG、JPG"] --> PARTS["部件清單<br>parts.json"]
    PARTS --> SPLIT["拆圖<br>透明分層、像素歸屬"]
    SPLIT --> FILL["補圖<br>補上被遮住的地方"]
    FILL --> RIG["骨架"]
    RIG --> ANIM["動畫<br>Idle、Happy、Walk、Shake"]
    ANIM -. "露出範圍" .-> FILL
    ANIM --> EXPORT["匯出<br>Spine 3.8.99 JSON、Atlas"]
    EXPORT --> VIEWER["官方 Skeleton Viewer 3.8.99"]
    LOCAL["本機補圖<br>邊緣延伸、成對鏡射、MI-GAN"] --> FILL
    ST["See-through<br>本機模型"] --> FILL
    CODEX["Codex 產圖<br>雲端，需同意"] --> FILL
```

| 階段 | 做什麼 | 主要輸出 |
|---|---|---|
| 部件清單 | AI Agent 看圖，寫出每個部件的範圍、圖層順序與關節位置。核心不自己判斷哪裡是頭、哪裡是手 | `<圖名>.parts.json` |
| 拆圖 | 每個看得見的像素只歸給一個部件，切成透明 PNG | `layers/`、`layer_preview.png` |
| 補圖 | 動畫做完後，只補動作會露出的那一圈。補不好的部件列入人工補畫清單 | `layers/`、`repair_tasks.md` |
| 骨架與動畫 | 依部件與關節建骨架，產生動畫關鍵影格。幅度、速度、頭髮擺動、身體彈性可調 | `rig.json`、`animations.json` |
| 品質檢查 | 逐格檢查破洞、關節縫隙、部件分離、穿插、補圖露出、交界細縫 | `quality/quality_report.json` |
| 匯出 | 產生 Spine 3.8.99 檔案與交付資料夾 | `spine/`、`deliver/`、`validation_report.json` |

補圖只對這次產生的動畫有效。加動作或改圖層順序後要重算，驗收報告的 `exposure_scope` 會檢查這件事。

## 系統組成

```mermaid
flowchart TB
    USER["使用者"]
    APP["桌面 APP<br>character_to_spine_assistant"]
    SKILL["Skill<br>Claude Code、Codex"]
    CLI["指令列 c2s"]
    CORE["編譯核心<br>character_to_spine"]
    AGENT["本機已登入的<br>Claude Code、Codex"]
    VIEWER["官方 Skeleton Viewer 3.8.99"]
    WORK["工作目錄 output/圖名<br>專案鎖 .c2s.lock"]
    USER --> APP
    USER --> SKILL
    USER --> CLI
    APP -- "直接匯入" --> CORE
    SKILL -- "啟動器轉呼叫已安裝的 c2s" --> CLI
    CLI --> CORE
    APP -. "分析新圖，需同意" .-> AGENT
    CORE --> WORK
    CORE --> VIEWER
```

- APP 直接匯入核心套件。`c2s` 是同一個套件的指令列入口。
- Skill 不含核心。它的啟動器 `skills/character-to-spine/scripts/c2s.py` 只從三個位置找已安裝的 `c2s`，版本相同才執行。三個位置是環境變數 `C2S_CLI`、安裝檔登記的 `%LOCALAPPDATA%\character-to-spine\cli.json`、交付資料夾裡的可攜版。
- 發布版的核心用 Cython 編成原生模組（`scripts/release/build_core.py`）。
- 三個入口寫同一個角色時，靠專案鎖 `.c2s.lock` 排隊。被擋下的一方不寫任何檔案，結束碼 4。
- 每個寫入操作先替工作目錄與來源旁的人工修補資料夾做快照。被擋下、失敗或取消時還原。

## 安裝與三種使用方式

三種方式共用同一份核心，結果相同。官方 Skeleton Viewer 與 Java 不隨產品提供，第一次使用時另外下載。

### 方式一：桌面 APP

1. 執行交付資料夾 `APP\` 裡的 `Character-to-Spine-Assistant-v1.5.2.post2-Setup.exe`，或直接執行 `APP\Portable\` 裡的可攜版。不需要系統管理員權限，也不需要 Python。
2. 按 **環境設定**，下載官方 Skeleton Viewer 與 Java。
3. 按 **AI 設定**，選 Claude Code、Codex 或自動。APP 借用本機已登入的命令列工具看圖寫部件清單。
4. 按 **匯入角色圖片**，再按 **一鍵生成角色**。第一次分析新圖時，APP 會先問你是否同意把圖片交給 AI。
5. 生成後可以拖滑桿調動畫參數、按 **品質檢查**、按 **匯出角色資產**。

只修一個部件與回到上一版，在 APP 裡這樣做（步驟見[使用手冊](docs/USER_GUIDE.md)第 7 節與第 10 節）：

| 要做的事 | 在 APP 裡 | 結果 |
|---|---|---|
| 部件切錯了 | 選部件，按 **重新拆圖** | 通過品質檢查就換上，其他部件不變 |
| 被擋住的地方再補一次 | **補圖來源** 選「本機」，按 **重新補圖** | 結果和目前相同時顯示「成功（沒有變更）」，不多出版本 |
| 換上自己修好的 PNG | **補圖來源** 選「人工替換」，按 **重新補圖** 選 PNG，看「之前」「之後」比較，再按 **套用這個候選** | PNG 先成為候選，通過品質檢查才換上 |
| 回到上一版 | 按 **版本還原**，或網格設定裡的 **還原上一版網格** | 動畫參數、網格與圖層一起回到上一版 |

APP 沒有接 Codex 產圖。要產圖用 Skill，或指令列的 `c2s imagegen`（見下方「Codex 產圖補一個部件」）。

從原始碼啟動：

```powershell
.venv\Scripts\python.exe -m pip install -e ".[assistant]"
.venv\Scripts\python.exe -m character_to_spine_assistant
```

### 方式二：Claude Code 或 Codex 的 Skill

先安裝 APP 或保留可攜版的資料夾結構，Skill 才找得到 `c2s`。

```powershell
# 在交付資料夾執行。需要 Python 3.11 以上，不需要系統管理員權限
powershell -NoProfile -ExecutionPolicy Bypass -File Skills\character-to-spine\install.ps1
```

安裝後，把角色圖放進專案資料夾，對 Agent 說一句話：

> 請將 hero.png 拆補圖、建立骨架，製作 Idle 與 Happy 動畫，並在 Skeleton Viewer 顯示。

Agent 會看圖寫部件清單、執行 `c2s`、檢查輸出，最後回報結論、待優化項目與檔案位置。

- 請從 repo 外的資料夾啟動 Agent。Skill 發現自己在這個原始碼 repo 裡就會停止，因為 Agent 讀到的程式碼會上傳到它的雲端。
- 道具與後方頭髮本機補不好時，Skill 執行 `c2s imagegen plan` 取得清單，一律用 Codex 產圖補（見下方「Codex 產圖補一個部件」），不再逐次詢問。上傳前 Agent 會先說明是哪幾個部件；你說不要上傳，它就跳過這一步。其他部件不產圖。

| `install.ps1` 選項 | 作用 |
|---|---|
| 不加選項 | 安裝或更新 Skill。更新前先備份舊版 |
| `-Viewer` | 下載官方 Skeleton Viewer 3.8.99。沒有 Java 時一併下載可攜式 JRE |
| `-SeeThrough` | 安裝本機 See-through 圖層分解。需要 8 GB 以上的 NVIDIA GPU，約 14 GB |
| `-Inpaint` | 安裝本機補圖模型 MI-GAN。只用 CPU |
| `-Restore` | 還原到最近一次備份的 Skill |
| `-Uninstall` | 移除 Skill |

操作規則見 [SKILL.md](skills/character-to-spine/SKILL.md)，一句話對應哪條指令見 [user-requests.md](skills/character-to-spine/references/user-requests.md)。

### 方式三：`c2s` 指令列

```powershell
c2s doctor                                      # 檢查環境
c2s run hero.png --resume --viewer              # 新角色：Idle 與 Happy，完成後在 Viewer 顯示
```

第一次沒有 `hero.parts.json` 時，`c2s run` 停在解析階段，結束碼 2。照 [parts-format.md](skills/character-to-spine/references/parts-format.md) 寫好部件清單，再跑同一條指令。用 Skill 時，這一步由 Agent 做。

## 指令一覽

指令以 `src/character_to_spine/cli.py` 為準。每條都可以加 `-w <工作目錄>`，沒加時用上一次的角色。

### 日常操作

已有成果的角色，每種操作用一條固定指令。`c2s run` 對已有成果的角色會拒絕，並列出該用的指令。

| 要做的事 | 指令 |
|---|---|
| 新角色 | `c2s run hero.png --resume --viewer` |
| 加動作或改了部件清單 | `c2s run hero.png --resume --regenerate --motion happy,walk`，先備份再重做 |
| 調動畫參數後同步 | 把數值寫進 `<圖名>.parts.json` 的 `motion_overrides`，再 `c2s update --viewer` |
| 參數清回預設 | `c2s update --reset happy.speed`，全部清掉用 `c2s update --reset --all` |
| 只換一個部件 | `c2s prepare --replace body=fixed_body.png`。相鄰部件也要更新時加 `--expand` |
| Mesh 開關與面數 | `c2s mesh --on --target 2000`、`c2s mesh --off`、`c2s mesh status` |
| 品質檢查，唯讀 | `c2s check` |
| 更新驗收報告 | `c2s validate` |
| 還原上一版 | `c2s viewer sync --restore` |
| 列出該交給 Codex 產圖的部件，唯讀 | `c2s imagegen plan <工作目錄>` |
| 交出成果 | `c2s export --to <資料夾>` |

`c2s mesh --target` 的範圍是 100 到 3000 個三角面，以整個角色計算。舊專案存了更大的值時，照 3000 處理並寫一則提醒。

指令只動你指定的部件與動畫：

- `c2s prepare --replace` 只改寫指定的部件。Standard 與 High Quality 專案都一樣，其他部件的圖層與動畫不變。
- `c2s refine` 沒加 `--motion` 時，沿用專案現有的動畫清單，不會少掉 Walk 或 Shake。
- `c2s viewer sync --restore` 也會放回那一版的骨架、動畫與圖層，之後 `c2s export` 匯出的就是還原的版本。

### Codex 產圖補一個部件

要先用 `c2s consent <圖片>` 記錄你同意。這條指令要等第一次 `c2s run` 建好工作目錄之後才能執行。先列出部件，再對每個部件做三步：

| 步驟 | 指令 | 做什麼 |
|---|---|---|
| 0 | `c2s imagegen plan <工作目錄>` | 列出該產圖的部件、原因（本機補不好、混進別的部件、補超出範圍、待複核）與已用次數。唯讀。還沒有 `quality/quality_report.json` 時回報尚未檢查，結束碼 2 |
| 1 | `c2s imagegen prepare <工作目錄> --part hair_back` | 在使用者資料目錄建一個隔離資料夾，只放 `input.png` 與 `prompt.txt`。只接受剛體道具與後方頭髮，其他部件拒絕並說明 |
| 2 | 在 Codex 裡用內建 `image_gen` 照 `prompt.txt` 產圖，或執行 `c2s imagegen run <代號>` | 產生補好的圖。`run` 給沒有內建產圖的 Agent 用，它在隔離資料夾以唯讀沙箱呼叫 `codex exec`，需要已安裝並登入的 Codex CLI |
| 3 | `c2s imagegen apply <工作目錄> --part hair_back --image <產出的圖>` | 本機對位、配色，只把產圖放進要補的地方。接著走 `c2s prepare --replace` 的發布關卡 |

用 Skill 時一律產圖：Agent 對 `plan` 列出的每個部件照上面三步做。每個部件最多 3 次，由程式計數，用完後 `prepare` 會拒絕。`prepare` 與 `apply` 取專案鎖，角色正被別的程式寫入時結束碼 4。手臂、身體、頭、腿、裙子不產圖，照常列人工補畫。

### 全部子指令

| 子指令 | 作用 |
|---|---|
| `run` | 一次跑完整個流程。`--resume` 接續，`--regenerate` 允許改寫已有成果 |
| `analyze` | 讀圖、去背、檢查 `parts.json` |
| `prepare` | 依 `parts.json` 切出透明分層。`--replace` 換一個部件，`--generated` 匯入生成圖 |
| `rig` | 建立骨架 |
| `animate` | 產生動畫關鍵影格 |
| `expose` | 只保留動畫會露出的補圖範圍 |
| `refine` | 逐格檢查並自動收小動作幅度，最多 3 輪，結束時匯出 |
| `export` | 輸出 Spine 3.8.99 JSON 與 Atlas。`--to` 另產生交付資料夾 |
| `validate` | 產生 `validation_report.json` |
| `check` | 唯讀品質檢查 |
| `preview` | 輸出動畫預覽 GIF |
| `update` | 只套用動畫參數，沒受影響的階段沿用 |
| `mesh` | Mesh 開關、目標面數、各部件密度 |
| `viewer` | 官方 Skeleton Viewer 的開啟、同步、檢查、關閉 |
| `spine` | Spine Editor 橋接。需要你自己的 Spine 授權 |
| `consent` | 記錄你同意把這張圖交給 Codex 產圖 |
| `review` | 記錄生成補圖的目視判定 |
| `repair-log` | 自行修正的嘗試紀錄 |
| `doctor` | 檢查 Python、套件、Codex、Spine 與 Skill 的安裝位置 |
| `imagegen` | Codex 產圖補單一部件：`plan`、`prepare`、`run`、`apply` |

結束碼：0 完成、1 失敗、2 還缺資料、要你決定或還沒有檢查結果、3 超出支援範圍、4 這個角色正被另一個程式寫入。結束碼 0 不等於品質合格，要看 `validation_report.json` 的每一項。

## 品質模式

`c2s run` 與 `c2s prepare` 有 `--quality standard|high`。APP 在 **品質模式** 下拉選單切換。

| 項目 | Standard（預設） | High Quality |
|---|---|---|
| 指令 | 不用加 | `--quality high` |
| 補圖方式 | 補圖來源依序是邊緣延伸、See-through、成對鏡射、MI-GAN、生成圖、人工修補圖 | 先重建完整部件輪廓。被遮住的區域分成一塊一塊，每塊從多個候選挑一個通過對位、配色、純度、接縫檢查的 |
| 分塊挑候選的範圍 | 不分塊 | 只有剛體道具與後方背層。頭、身體、四肢、裙子維持原內容，缺口列入人工補畫 |
| 額外輸出 | 無 | `hq/report.json`、補圖範圍圖 `hq/coverage.png`、每個部件的輪廓 `masks/<部件>.outline.png` |
| 速度 | 較快 | 較慢 |

兩種模式都會經過同一道發布關卡。圖層混進別的部件、補圖超出範圍、露出空白或改到原圖像素時不發布，檔案回到操作前的狀態。

## 資料安全

| 情況 | 圖片去哪裡 |
|---|---|
| 拆圖、補圖、骨架、動畫、See-through、MI-GAN | 只在本機 |
| APP 或 Skill 分析新圖、寫部件清單 | 你同意後，交給本機已登入的 Claude Code 或 Codex，由它們送到各自的雲端。不同意就不送，你可以自己寫 `<圖名>.parts.json` |
| Codex 產圖補畫 | 你同意後（`c2s consent`），只送單一部件的標記圖，見下圖。用 Skill 時，道具與後方頭髮一律產圖，上傳前告知，說不要就不送 |

```mermaid
flowchart LR
    subgraph LOCAL["本機專案 output/圖名"]
        LAYER["部件圖層與遮罩"]
        SIDE["imagegen/部件.json<br>對位資料"]
        GATE["發布關卡<br>prepare --replace"]
    end
    subgraph ISO["隔離資料夾<br>使用者資料目錄，不在 repo 或專案裡"]
        IN["input.png<br>只有這個部件，要補的地方塗洋紅"]
        PR["prompt.txt"]
    end
    CLOUD["Codex 內建 image_gen<br>雲端"]
    LAYER -- "imagegen prepare" --> IN
    LAYER --> SIDE
    IN --> CLOUD
    PR --> CLOUD
    CLOUD -- "產出的圖" --> FUSE["imagegen apply<br>本機對位融合"]
    SIDE --> FUSE
    FUSE --> GATE
```

- 送出的只有一張圖。圖上只有這個部件看得見的像素，疊在白底上，要補的地方塗成洋紅色。原圖、其他部件、專案檔與原始碼都不送。
- `c2s imagegen run` 執行前會檢查隔離資料夾。資料夾在 git 工作樹或 c2s 專案裡，或多了 `input.png`、`prompt.txt` 以外的檔，就拒絕執行。
- 提示詞第一段要求 Codex 只讀寫目前資料夾，不執行 shell 指令。
- 融合時，原圖看得見的像素一律不改。產圖只放進要補的範圍，再經過純度關卡。

其他規則：

- 原圖不會被修改。
- 工具不要求 API Key，也不會改用其他雲端服務。
- 程式與文件不寫開發機的絕對路徑與使用者名稱。`scripts/release/security_scan.py` 做本機掃描。

## 已知限制與待優化

v1.5.2 是 PoC，不是上市產品。各項驗收結果記在 `docs/acceptance/v1.5.2/gates.json`，最終採用的部件記在 `docs/acceptance/v1.5.2/closure/CLOSURE.md`。這兩個檔在開發機上，不在版控內。

### 待優化

| 項目 | 現況 | 建議 |
|---|---|---|
| 獨立部件的美術品質 | 七個重點角色的獨立部件目視審查都沒有全面通過。最終輪只有 4 個 Codex 產圖的部件留在正式版，審查者判為比上一版好，單獨看仍待優化 | 複雜遮擋區照 `repair_tasks.md` 人工補畫，再用 `c2s prepare --replace` 換上 |
| High Quality 的自動補圖 | 只套用到剛體道具與後方背層 | 人體部件的缺口先人工補畫 |
| 純度檢查的誤判 | 深色頭髮補在深色臉部彩繪後方的誤判已修（改看部件自己的材質）；其他顏色很接近的相鄰部件仍可能被判成同一個部件 | 先逐像素查證，再決定是否改圖 |
| Walk | 原圖是跳在半空中的姿勢時，Walk 會變成原地小跳步。四個角色兩腳落地高度不一致 | 換站姿的原圖，或只用 Idle、Happy |
| 自然語言入口 | Claude Code 6 個案例通過 6 個。Codex 4 個有效案例通過 3 個，失敗的「還原後匯出」是產品缺陷，這一輪已修，修正後沒有重測 | 在新版 Skill 上重測 Codex 的還原後匯出、換部件、生成新角色 |
| 效能 | 在記憶體壓力下量，多項沒有達到目標。例如幅度沒算過的更新 43 到 47 秒，目標約 15 秒 | 在乾淨機器上重量 |

### 不支援

- 原生 `.spine` 專案。產生它需要 Spine Editor 的授權，所以只輸出 Spine 3.8.99 JSON、Atlas 與貼圖。
- IK、表情、手肘與膝蓋彎曲。
- 坐姿、躺姿、四足、多個角色。
- 軟體授權系統、安裝檔程式碼簽章、Spine 商業散布授權。

### 沒有實測

- Mesh 在官方 Skeleton Viewer 的實際播放與記憶體。
- 真人驗收。上一輪由 Agent 在隔離桌面操作已安裝的 APP，8 大項通過，但不是真人。
- 這一輪鎖住按鈕、Mesh 上限 3000、`c2s imagegen` 之後的整輪回歸與安裝檔重建。
- 新角色的通用性。沒有未參與開發、又有使用權的新圖片。

核心編譯成原生模組，只提高逆向成本，不保證無法還原。

## 專案結構

```
.
├── src/
│   ├── character_to_spine/             核心與指令列入口
│   └── character_to_spine_assistant/   桌面 APP
├── skills/character-to-spine/          Skill：SKILL.md、references/、scripts/、install.ps1
├── scripts/
│   ├── release/                        建置、稽核、測試、交付組裝
│   └── dev/                            文件轉 PDF、簡報產生、量測
├── packaging/                          PyInstaller 與 Inno Setup 設定、授權全文
├── tests/                              回歸測試
├── tools/spine38-sampler/              用官方 3.8 runtime 取樣的小工具
├── openspec/                           規格、變更提案、設計、工項
├── examples/                           測試用的範例圖
├── docs/                               文件、驗收資料、README 用圖
├── CHANGELOG.md
├── LICENSES.md
└── THIRD_PARTY_NOTICES.md
```

`output/` 是執行時的產出，不在版控內。每個角色的工作目錄預設是 `output/<圖名>/`。

| 主要模組 | 責任 |
|---|---|
| `cli.py`、`pipeline.py` | 子指令、結束碼、階段串接、防誤重生 |
| `analyzer.py`、`image_processor.py`、`ownership.py` | 讀圖、去背、拆圖、像素歸屬 |
| `exposure.py`、`hq.py`、`fusion.py` | 露出範圍與補圖、High Quality 重建、候選融合 |
| `seethrough.py`、`inpaint.py`、`gen_repair.py` | See-through、MI-GAN、生成圖匯入 |
| `rig_builder.py`、`animation_builder.py`、`mesh.py` | 骨架、動畫、網格 |
| `quality.py`、`validator.py`、`cleanliness.py` | 逐格量測、純度關卡、驗收報告 |
| `spine_exporter.py`、`atlas.py`、`viewer_bridge.py` | Spine 3.8.99 匯出、Atlas、Viewer 同步 |
| `incremental.py`、`workdir_snapshot.py` | 增量更新、失敗還原 |
| `imagegen.py` | Codex 產圖的隔離資料夾、`codex exec` 呼叫、本機對位融合 |

上表的檔案都在 `src/character_to_spine/`。APP 在 `src/character_to_spine_assistant/`，服務層介面見 [API.md](src/character_to_spine_assistant/API.md)。

## 開發與測試

```powershell
uv venv .venv --python 3.12
.venv\Scripts\python.exe -m ensurepip
.venv\Scripts\python.exe -m pip install -e ".[build,assistant,dev]"
```

```powershell
.venv\Scripts\python.exe -m pytest tests\test_mesh.py -q             # 單一測試檔
.venv\Scripts\python.exe scripts\release\run_tests.py --name dev     # 分批跑全部，可加 --resume 接續
.venv\Scripts\python.exe scripts\release\check_layout.py             # 目錄規範與文件裡的路徑
```

- 跑 APP 的測試前，設定 `QT_QPA_PLATFORM=offscreen`。
- 整輪回歸在 2026-12-04 的 commit 65b972d 上是 1,109 passed、0 failed、1 skipped，共 76 個測試檔；之後每個 release commit 的結果記在交付物的 `Tests/` 資料夾。

建置與交付：

```powershell
.venv\Scripts\python.exe scripts\release\build_core.py --out build\core                       # 核心編成原生模組，需要 MSVC Build Tools
.venv\Scripts\python.exe scripts\release\build_assistant.py --core cython --out <輸出資料夾>   # APP、c2s.exe、可攜版、安裝檔
.venv\Scripts\python.exe scripts\release\build_skill.py                                       # Skill 安裝包
.venv\Scripts\python.exe scripts\release\audit_package.py <資料夾>                             # 發布包稽核，命中 0 才算通過
```

安裝檔需要 Inno Setup 6。沒有時只產生可攜版。打包細節見 [packaging/README.md](packaging/README.md)。

## 授權與第三方

- 這個 repo 沒有開源授權檔。
- 隨 APP 散布的第三方元件列在 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)，逐項說明在 [LICENSES.md](LICENSES.md)。授權全文在安裝資料夾的 `licenses\`。
- See-through 的授權說明在 [seethrough-licenses.md](skills/character-to-spine/references/seethrough-licenses.md)。
- 官方 Skeleton Viewer、Java、See-through 與 MI-GAN 的模型都不隨產品散布，由你自己下載。
- README 的角色圖來自 repo 內已追蹤的驗收角色。
