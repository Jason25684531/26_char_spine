# Character-to-Spine AI

**一張 2D 角色圖片，變成分層 PNG、Spine 骨架與 Idle／Happy／Walk／Shake 動畫。**

| 項目 | 內容 |
|---|---|
| 版本 | **1.5.1**：桌面程式 Character-to-Spine Assistant 與 Skill 使用同一版核心；一次套用多個參數、只修一個部件、唯讀檢查、精簡的交付資料夾（見 [v1.5.1 改了什麼](#v151-改了什麼)） |
| 用法 | 美術：安裝 `Character-to-Spine-Assistant-v1.5.1-Setup.exe`。Agent：在 Codex／Claude Code 對 Skill 說一句話。指令：`c2s run <圖片> --resume --viewer` |
| 交付 | 交付資料夾：Spine 3.8.99 JSON＋Atlas＋貼圖頁、分層 PNG、預覽 GIF、原圖、總覽圖、`驗收摘要.md` |
| 環境 | Windows；Assistant 不需要安裝 Python，Skill 需要 Python 3.11 以上；不需要 API Key |
| 狀態 | v1.5.1 驗收結果見交付資料夾的 `ACCEPTANCE_REPORT.md`；以下 v1.4.1 成品與數字保留作為基準 |

| 人（Happy） | 人物 拷贝（Happy） | 转场2（Happy） | 预中奖（Walk） |
|---|---|---|---|
| ![人 Happy](docs/img/v1.4.1/c01_happy.gif) | ![人物 拷贝 Happy](docs/img/v1.4.1/c02_happy.gif) | ![转场2 Happy](docs/img/v1.4.1/c03_happy.gif) | ![预中奖 Walk](docs/img/v1.4.1/c04_walk.gif) |

> 預覽 GIF 是 Python 模擬（Python Simulation Preview），不是 Spine 算圖；官方播放請用 Skeleton Viewer 3.8.99（`c2s viewer open`，見[官方 Skeleton Viewer](#官方-skeleton-viewer)）。原生 `.spine` 專案需要使用者自己的 Spine 3.8 授權，本機只有試用版，這一項是 BLOCKED；交付的是 Spine 3.8.99 JSON＋Atlas＋圖片。輸出只有 Spine 3.8.99 一種格式。

## 目錄

1. [它做什麼](#它做什麼)
2. [核心做法：只補動畫會露出的那一圈](#核心做法只補動畫會露出的那一圈)
3. [架構與流程](#架構與流程)
4. [補圖來源鏈](#補圖來源鏈)
5. [安裝](#安裝)
6. [使用](#使用)
7. [輸出與驗收](#輸出與驗收)
8. [v1.5.1 改了什麼](#v151-改了什麼)
9. [v1.4.1 成品](#v141-成品)
10. [v1.4.1 驗收結果](#v141-驗收結果)
11. [發佈資料夾](#發佈資料夾)
12. [v1.4.1 改了什麼](#v141-改了什麼)
13. [限制](#限制)
14. [文件索引](#文件索引)
15. [開發者](#開發者)

## 它做什麼

輸入一張角色圖（PNG／JPG），輸出可以匯入 Spine 的骨架動畫。

![原圖、圖層疊回去的結果、部件範圍](docs/img/v1.4.1/layers_c01.png)

*左：原圖。中：所有圖層疊回去，和原圖一致。右：每個部件的範圍、圖層順序（z）與補圖狀態。*

| 步驟 | 誰做 | 結果 |
|---|---|---|
| 看圖判斷部件（頭、身體、手、腳、頭髮、道具） | Agent（Skill） | `<圖名>.parts.json` |
| 拆圖、補圖、建骨架、做動畫、驗收 | `c2s`（Python） | 分層 PNG、Spine JSON、預覽、報告 |
| 匯入成 `.spine` 專案 | Spine 完整版 | 本機只有試用版，未驗證 |

## 核心做法：只補動畫會露出的那一圈

被前面部件擋住的地方（臉後面的頭髮、吉他後面的身體）原圖沒有畫。整塊重建做不到可交付的品質，而動畫實際只會露出一小圈，所以只補那一圈。

![後髮圖層的五個階段](docs/img/v1.4.1/ring_hair_back.png)

*以「人」的後髮（`hair_back`）為例：*

| 格 | 內容 | 說明 |
|---|---|---|
| 1 | 原圖 | 後髮中間被頭與花冠擋住 |
| 2 | 原圖看得見的後髮 | 原樣保留，不改 |
| 3 | 整塊補出來的草稿 | 中間一大片是猜的，品質不能交付 |
| 4 | 洋紅色是動畫會露出的那一圈 | 逐格計算所有動畫後取聯集 |
| 5 | 交付的圖層 | 看得見的像素＋露出圈，其餘透明 |

代價：**補圖只對這次產生的動畫有效**。新增動作、加大幅度、改圖層順序前要重跑 `c2s run --resume`；`validation_report.json` 的 `exposure_scope` 會檢查。

## 架構與流程

### 三層分工

```mermaid
flowchart TB
    U[使用者：一張圖＋一句話] --> S
    subgraph S[Agent 層：Skill（Codex／Claude Code 共用）]
        S1[看圖寫 parts.json] --> S2[檢視預覽與報告] --> S3[修正或回報]
    end
    S --> C
    subgraph C[Python Core：c2s]
        C1[analyze → prepare → rig → animate → expose → refine → validate → preview → report]
    end
    C --> O[Spine JSON＋圖片＋報告]
    O --> SP[Spine 完整版：匯入成 .spine（本機未驗證）]
```

「哪裡是頭、哪裡是手」只由 Agent 判斷；Python 只處理資料，可以獨立執行。

### 九個階段

```mermaid
flowchart LR
    A[analyze] --> P[prepare] --> R[rig] --> M[animate] --> E[expose] --> F[refine] --> V[validate] --> W[preview] --> T[report]
```

| 階段 | 做什麼 | 主要輸出 |
|---|---|---|
| analyze | 去背、畫座標格線、檢查部件描述 | `source_rgba.png`、`grid_overlay.png`、`analysis.json` |
| prepare | 拆圖、清雜訊、被遮區先補成草稿 | `layers/`、`masks/`、`metadata.json`、`layer_preview.png` |
| rig | 依部件建立骨架 | `rig.json` |
| animate | 套用動作模板產生動畫 | `animations.json` |
| expose | 逐格算出露出圈，圖層只留看得見的像素與露出圈；走補圖來源鏈 | `masks/<部件>.exposed.png`、`expose/draft/` |
| refine | 逐格品質檢查，必要時調整幅度，匯出 Spine JSON | `spine/character.json`、`spine/images/`、`quality/` |
| validate | 檢查實際輸出 | `validation_report.json` |
| preview | 用骨架求值器算出預覽 | `preview/*_python_simulation_preview.gif` |
| report | 檢查圖與待補清單 | `report/visual_check.png`、`repair_tasks.md` |

每個角色一個工作目錄，每一步讀前一步的檔案，可以用 `--resume` 從任何一步接續。

### 模組

| 模組（`src/character_to_spine/`） | 職責 |
|---|---|
| `cli.py`、`pipeline.py` | 指令解析、結束碼（0 完成／1 失敗／2 需補資料）、串接各階段 |
| `analyzer.py` | 讀圖、去背、檢查 `parts.json` |
| `image_processor.py`、`ownership.py`、`cleanliness.py` | 拆圖、像素歸屬、圖層去雜訊、部件替換 |
| `rig_builder.py`、`animation_builder.py` | 骨架、Idle／Happy／Walk／Shake 模板 |
| `exposure.py` | 露出圈計算與補圖來源鏈 |
| `seethrough.py`、`inpaint.py`、`gen_repair.py` | 三種補圖來源：See-through、MI-GAN、Codex 生圖 |
| `quality.py`、`validator.py` | 逐格品質量測、驗收報告 |
| `spine_exporter.py`、`spine_bridge.py` | Spine JSON 組裝、Spine CLI 匯入 |
| `preview.py`、`report.py`、`manual_kit.py` | 預覽、檢查圖、人工補畫素材包 |
| `doctor.py` | 環境檢查（`c2s doctor`） |

詳見 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 補圖來源鏈

露出的那一圈依序嘗試，前一個通過就不用後一個。每個部件試過哪些來源記在 `metadata.json` 的 `exposed.sources`。

```mermaid
flowchart LR
    A[邊緣延伸] -->|沒過| B[See-through 圈內] -->|沒過| C[成對鏡射] -->|沒過| D[本機模型 MI-GAN] -->|沒過| E[Codex 生圖] -->|沒過| F[人工補畫／覆寫圖]
```

| 來源 | 做法 | 要不要上傳圖片 | v1.4.1 實測 |
|---|---|---|---|
| 邊緣延伸 | 把看得見的邊緣顏色往外延伸 | 不用 | 有採用 |
| See-through 圈內 | 本機拆補圖模型，只取圈內 | 不用 | 有採用 |
| 成對鏡射 | 用對側部件（左手補右手） | 不用 | 沒有成對可用的部件 |
| 本機模型 MI-GAN | CPU 補圖模型（MIT 授權） | 不用 | 有採用 |
| Codex 生圖 | Codex 內建 image_gen | 要，需先 `c2s consent <圖片>` | 呼叫 7 次，0 次採用 |
| 人工補畫／覆寫圖 | `--replace <部件>=<png>` | 不用 | 3 個部件用程式產生的覆寫圖 |

逐部件紀錄見 [docs/acceptance/v1.4.1/repair_sources.md](docs/acceptance/v1.4.1/repair_sources.md)。

## 安裝

**美術（桌面程式）**：執行 `Character-to-Spine-Assistant-v1.5.1-Setup.exe`，不需要系統管理員、不需要 Python。預設裝在 `%LOCALAPPDATA%\Programs\Character-to-Spine Assistant`，從開始功能表啟動時，沒選輸出位置的新專案建在「文件\Character-to-Spine」底下。Skeleton Viewer 與 Java 不在安裝包裡，在「環境設定」按一下就從官方下載並核對。解除安裝不會刪掉你的專案。第三方授權全文在安裝資料夾的 `licenses\`。

**Agent（Skill）**：

```powershell
# 1. 產生 Skill 安裝包（在本專案內）：dist\character-to-spine-v1.5.1.zip，打包後自動掃描內容
.venv\Scripts\python.exe scripts\release\build_skill.py

# 2. 安裝（不需要系統管理員權限）
powershell -ExecutionPolicy Bypass -File dist\character-to-spine\install.ps1

# 3. 檢查環境
c2s doctor
```

拿到的是發佈資料夾時，改用裡面的 zip（路徑可以有中文與空白）：

```powershell
Expand-Archive character-to-spine-v1.5.1.zip -DestinationPath skill
powershell -ExecutionPolicy Bypass -File skill\character-to-spine\install.ps1
```

安裝程式會把 Skill 放到 `~/.agents/skills`（Codex）與 `~/.claude/skills`（Claude Code），並在 `%LOCALAPPDATA%\character-to-spine\runtime` 建立執行環境。

| 選項 | 用途 |
|---|---|
| `-Inpaint` | 另外安裝本機補圖模型 MI-GAN（約 170 MB，只用 CPU） |
| `-SeeThrough` | 另外安裝本機拆補圖模型 See-through（NVIDIA 顯卡 8 GB 以上，約 14 GB 磁碟） |
| `-Viewer` | 另外安裝官方 Skeleton Viewer 3.8.99 與可攜式 Java（已有 Java 就沿用；核對 SHA-256，不改 PATH） |
| `-ViewerJar <路徑>` | 搭配 `-Viewer`，用自己已有的 Viewer jar（一樣核對雜湊），不下載 |
| `-SkipRuntime` | 只放 Skill，不建立執行環境 |
| `-Uninstall` | 移除（含 viewer 與 java 資料夾） |

## 使用

### 用指令

```powershell
c2s run hero.png --resume                       # Idle + Happy
c2s run hero.png --resume --viewer              # 完成後在官方 Skeleton Viewer 顯示
c2s run hero.png --resume --motion happy,walk   # 再加 Walk
c2s run hero.png --resume --motion happy,shake  # 再加 Shake
```

第一次沒有 `hero.parts.json` 會停在 analyze（結束碼 2）。照 [parts-format.md](skills/character-to-spine/references/parts-format.md) 寫好部件描述再跑；用 Skill 時這一步由 Agent 做。

| 動作 | 內容 | 適用 |
|---|---|---|
| `idle` | 呼吸起伏，一律包含 | 全部 |
| `happy` | 下蹲、跳起、彈跳、頭部傾斜與擠壓伸展 | 全部（半身不跳躍） |
| `walk` | 原地踏步，兩腳交替 | 全身 |
| `shake` | 上半身與頭左右搖擺 | 全身 |

| 人（Shake） | 人物 拷贝（Walk） | 人（Idle） |
|---|---|---|
| ![人 Shake](docs/img/v1.4.1/c01_shake.gif) | ![人物 拷贝 Walk](docs/img/v1.4.1/c02_walk.gif) | ![人 Idle](docs/img/v1.4.1/c01_idle.gif) |

### 官方 Skeleton Viewer

| 指令 | 作用 |
|---|---|
| `c2s viewer open` | 開啟 Viewer 並載入目前的角色（已開啟就改為同步） |
| `c2s viewer sync` | 發佈最新輸出，Viewer 不重啟就重新載入；失敗自動回到上一版。`--restore` 回到上一版 |
| `c2s viewer validate` | 檢查 3.8 JSON、Atlas 與貼圖頁 |
| `c2s viewer close` | 關閉 |

結束碼 0 PASS、1 FAIL、2 BLOCKED（沒有 Java 或 Viewer，執行 `install.ps1 -Viewer`）。細節見 [viewer.md](skills/character-to-spine/references/viewer.md)。

### 在 Codex／Claude Code 用 Skill

把角色圖片放進專案資料夾，說一句話：

> 請將 hero.png 拆補圖、建立骨架，製作 Idle／Happy 動畫並輸出結果。

| 你說 | 會發生什麼 |
|---|---|
| 「加一段原地踏步」 | 加上 Walk |
| 「加一段左右搖擺」 | 加上 Shake |
| 「完成後直接在 Skeleton Viewer 顯示」 | `c2s run … --resume --viewer` |
| 「Happy 快一點、幅度大 20%、頭髮多擺一點，然後同步」 | 把幾個參數一次寫進 `motion_overrides` → `c2s run … --resume --viewer`，Viewer 只同步一次 |
| 「用 fixed_hair.png 取代後髮，其他不要動」 | `c2s prepare --replace hair_back=fixed_hair.png`：只改寫這個部件；相鄰部件也要更新時加 `--expand` |
| 「檢查所有動畫，有問題就修好」 | `c2s check`（唯讀）→ 修正 → 重跑 → 再檢查 |
| 「回到上一版」 | `c2s viewer sync --restore` |
| 「把成果交給我」 | `c2s export --to <資料夾>`，只含交付需要的檔案 |
| 「請輸出 Spine 動畫專案」 | 有 Spine 3.8 授權時另存 `.spine`；沒有時回報 BLOCKED，只交付 Spine JSON |

Claude Code 與 Codex 都能用。角色圖片只在本機處理，只有使用者明確同意後才會交給雲端服務（Codex 的 image_gen；Assistant 第一次把圖交給 Claude Code／Codex 前也會詢問）。同一個角色同時只能有一個寫入者：Assistant 正在處理時，`c2s` 的寫入指令回報 BLOCKED（結束碼 4），不會改到任何檔案。

### 自己補畫一個部件

```powershell
c2s prepare -w output\hero --replace body=fixed_body.png            # 只改寫 body，重新輸出
c2s prepare -w output\hero --replace body=fixed_body.png --expand   # 結果的 affected 有相鄰部件時，一併更新它們
c2s viewer sync -w output\hero
```

已經跑完的角色只會改寫被取代的部件，其他部件的圖檔不變；替換後會露出空白的相鄰部件列在結果的 `affected`。被取代的部件狀態是 `replaced`，報告會照實標示，不算補圖鏈自動通過。

## 輸出與驗收

`output/<圖片檔名>/`（或 `-w` 指定的工作目錄）：

| 檔案 | 內容 |
|---|---|
| `spine/character.json`、`spine/images/` | Spine JSON 與部件圖片（Spine 3.8.99 格式） |
| `spine/character.atlas`、`spine/character.png` | Skeleton Viewer 用的 Atlas 與貼圖頁 |
| `layers/*.png` | 交付的部件圖層：看得見的像素＋露出圈 |
| `preview/*_python_simulation_preview.gif` | 每段動畫的預覽（Python 模擬） |
| `validation_report.json` | 每個檢查項目的結果；`animations` 是逐動作結論 |
| `layer_preview.png`、`report/visual_check.png` | 切圖與動畫的檢查圖 |
| `repair_tasks.md`、`manual/<部件>/` | 需要人工補畫的部件與素材包 |
| `masks/` | 像素歸屬與遮罩，`<部件>.exposed.png` 是露出圈 |

**驗收看 `validation_report.json`，不是看指令有沒有報錯。** 一次看完：

```powershell
python skills\character-to-spine\scripts\summary.py output\hero
```

| 檢查 | 意思 |
|---|---|
| `setup_pose` | 圖層疊回去和原圖一樣 |
| `animation_quality` | 逐格檢查破洞、關節縫隙、接觸分離、穿插、腳下沉、循環跳動 |
| `seams` | 相接的部件之間沒有新出現、透出背景的細縫（門檻 0.15） |
| `layer_cleanliness` | 圖層沒有零碎小島、小破洞、過寬的半透明邊緣、邊緣染色 |
| `exposure_scope` | 補圖之後動畫沒有改過 |
| `manual_repairs` | 沒有待人工補畫的部件 |
| `visual_review` | See-through 或生成式補圖已經有人看過並判定通過 |
| `spine_import` | 已匯入成 `.spine`（需要完整版 Spine） |

| 狀態 | 意思 |
|---|---|
| PASS／FAIL | 量測通過／沒通過 |
| BLOCKED | 缺少外部條件（Spine 授權、人工補畫），不是程式錯誤 |
| NOT_TESTED | 沒有測 |

**交給美術或客戶的是交付資料夾**（`c2s run` 結束時產生在 `<工作目錄>\deliver\`，或 `c2s export --to <資料夾>`、Assistant 的「匯出」）：只有 `spine\`、`layers\`、`preview\`、原圖、`visual_check.png` 與 `驗收摘要.md`。摘要的第一段就寫出有沒有未通過的項目，不必再開其他 JSON。

## v1.5.1 改了什麼

| 類別 | 內容 |
|---|---|
| 一次套用多個參數 | 速度、幅度、頭髮擺動、彈性可以一次改好再套用，只產生一個新版本，Viewer 只重新載入一次 |
| 更新變快 | 只改速度時不重算圖片與露出範圍；沒變的階段沿用上一次的結果。〔待填：最終量測的前後秒數〕 |
| 只修一個部件 | 替換一個部件時，其他部件的圖檔不變；會受影響的相鄰部件列出來，由你決定要不要一併更新（`--expand`） |
| 共用專案鎖 | Assistant、`c2s` 與 Agent 不會同時改同一個角色；被擋下的一方回報 BLOCKED，什麼都不改 |
| 唯讀檢查 | `c2s check` 與 Assistant 的「品質檢查」只看不改 |
| 精簡交付 | 交付資料夾只放美術接手需要的檔案，附一份白話的驗收摘要 |
| AI 設定 | Assistant 可選 Claude Code、Codex 或自動，設定逾時與重試；第一次送圖前詢問；同一張圖的解析結果會快取 |
| Walk | 原地踏步加上重心左右移與身體傾斜，頭髮與裙擺跟著晚一點擺 |
| 生成可取消 | 一鍵生成可以在階段之間取消；已完成的階段保留，下次從中斷處接續 |
| 移除 | 指定 Spine 版本的選項（只輸出 Spine 3.8.99）與匯出格式的選項（只有一種格式） |
| 安裝 | Skill 與 Assistant 用同一版核心；安裝包附第三方授權全文；Assistant 呼叫外部程式時不再跳出黑色命令列視窗 |

完整內容見 [CHANGELOG.md](CHANGELOG.md)。

### 人工驗收交付資料夾（不壓縮）

```
python scripts/release/assemble_v151.py --layout human-acceptance --commit <release commit>
```

把 release commit 的安裝檔、Skill、角色資產與驗收資料組成一個可以直接打開檢查的資料夾 `output/v1.5.1/Character-to-Spine-v1.5.1-Human-Acceptance/`（加 `--name <資料夾名稱>` 可改名）。整個資料夾不含 `.zip`：可攜版與 Skill 都解開成資料夾。

| 位置 | 內容 |
|---|---|
| `APP/` | 安裝檔、`assistant_build.json`、解開的可攜版 `Portable/` |
| `Skills/character-to-spine/` | 解開的 Skill |
| `Characters/Interview`、`Additional`、`Regression`、`Unseen-Test` | 四組角色的資產；動畫預覽逐檔解碼檢查，不合格的不放 |
| `Acceptance/` | Layer-Quality、Animation-Quality、Performance、Viewer-Evidence、UI、Regression |
| `Source/` | release commit 的原始碼（`git archive` 展開，含 `openspec/`）與 `COMMIT.txt` |
| 根目錄 | `README.md`、`CHANGELOG.md`、`LICENSES.md`、`RELEASE_GATE.md`、`ACCEPTANCE_REPORT.md`、`SHA256SUMS.txt` |

目的地已存在、release commit 的整輪回歸（`output/test_runs/v1.5.1_release_<commit 前 7 碼>.json`）有資料安全測試沒過，或安裝包不是同一個 commit 時，什麼都不輸出。缺的項目列在 `ACCEPTANCE_REPORT.md`，不放替代檔；`SHA256SUMS.txt` 涵蓋資料夾內所有檔案。

## v1.4.1 成品

每張圖左邊是原圖，右邊是各段動畫的兩格。

**面試四張（全身）**

![人](docs/img/v1.4.1/showcase_c01.png)
![人物 拷贝](docs/img/v1.4.1/showcase_c02.png)
![转场2](docs/img/v1.4.1/showcase_c03.png)
![预中奖](docs/img/v1.4.1/showcase_c04.png)

**半身三張**

![01_magician](docs/img/v1.4.1/showcase_c05.png)
![02_cat_girl](docs/img/v1.4.1/showcase_c06.png)
![03_cyber_gambler](docs/img/v1.4.1/showcase_c07.png)

| 01_magician（Happy） | 02_cat_girl（Happy） | 03_cyber_gambler（Happy） |
|---|---|---|
| ![01 Happy](docs/img/v1.4.1/c05_happy.gif) | ![02 Happy](docs/img/v1.4.1/c06_happy.gif) | ![03 Happy](docs/img/v1.4.1/c07_happy.gif) |

| 角色 | 類型 | 部件數 | 動畫 | 用覆寫圖的部件 |
|---|---|---|---|---|
| 人 | 全身 | 12 | idle、happy、shake | 無 |
| 人物 拷贝 | 全身 | 13 | idle、happy、walk | `arm_r` |
| 转场2 | 全身 | 13 | idle、happy、walk | 無 |
| 预中奖 | 全身 | 11 | idle、happy、walk | `body` |
| 01_magician | 半身 | 7 | idle、happy | 無 |
| 02_cat_girl | 半身 | 7 | idle、happy | 無 |
| 03_cyber_gambler | 半身 | 7 | idle、happy | `hair_back` |

## v1.4.1 驗收結果

結論：**候選版本，可執行、可交付；盲審沒有全數通過，不宣稱「品質驗收通過」。**

| 項目 | 結果 |
|---|---|
| 7 張目標圖、18 段動畫的程式量測 | 全部 PASS |
| 完整回歸測試 | 495 passed、0 failed |
| 面試四張的人工補畫部件 | 16（v1.3.1）→ 0；其中 3 個部件靠覆寫圖 |
| 部件交界細縫 | 7 張都在門檻 0.15 內 |
| 安裝包解壓到全新位置，跑半身與全身各一張 | PASS |
| AI 盲審（兩位都判通過才算） | **7／18，FAIL**（v1.4.0 是 4／18） |
| Codex／Claude Code 各用一句話從頭跑完 | NOT_TESTED |
| 使用者在 Spine 內驗收 v1.4.1 | NOT_TESTED |
| 原生 `.spine` | BLOCKED（只有 Spine 試用版） |

每張圖的整體狀態是 BLOCKED，原因只有 Spine 試用版與補圖尚未登記目視判定（02_cat_girl 另有原圖看不到的左手）。

### 盲審逐角色

審查者只拿到影格與圖層圖，不知道哪些部件補過。A 把放大後才看得到的小色塊都判不通過；B 以正常播放為準。

| 角色 | 段數 | 兩位都通過 | 較寬鬆的審查者 B | 主要問題 |
|---|---|---|---|---|
| 人 | 3 | 1 | 3 | 跳到最高點時腿與裙交界模糊；搖擺時右側頭髮有拖影 |
| 人物 拷贝 | 3 | 2 | 3 | Happy 右腿與裙襬有一小條白縫 |
| 转场2 | 3 | 1 | 2 | 花冠旁有後髮色塊；Walk 踏步幅度小 |
| 预中奖 | 3 | 2 | 3 | 舉手時手臂旁有頭髮碎片 |
| 01_magician | 2 | 1 | 2 | 帽簷內側有點狀接縫 |
| 02_cat_girl | 2 | 0 | 2 | 貓掌旁有暗紅色塗抹 |
| 03_cyber_gambler | 2 | 0 | 0 | 右袖揮動時與身體分離、髮絲旁有補圖痕跡；修三輪仍不通過 |
| 合計 | 18 | **7** | 15 | |

完整紀錄：[ACCEPTANCE_REPORT.md](docs/acceptance/v1.4.1/ACCEPTANCE_REPORT.md)、[visual_review.md](docs/acceptance/v1.4.1/visual_review.md)。

## 發佈資料夾

`scripts/release/package_deliverables.py` 產生 `output/v1.4.1/deliverable/Character-to-Spine-Deliverables-v1.4.1/`（約 99 MB）。每個檔案都複製自實際輸出，來源與雜湊記在 `MANIFEST.json`。

```
Character-to-Spine-Deliverables-v1.4.1/
├── README.md                 先看這份：資料夾說明與角色狀態表
├── MANIFEST.json             每個檔案的來源、SHA-256、大小
├── 01_QuickStart/
│   └── QUICKSTART.md         一頁：安裝、執行、在 Spine 中打開
├── 02_Skill/
│   └── character-to-spine-skill-v1.4.1.zip   Skill 安裝包（含 Python Core）
├── 03_Characters/
│   ├── 01_人/                spine/、layers/、preview/、STATUS.md
│   ├── 02_人物 拷贝/
│   ├── 03_转场2/
│   ├── 04_预中奖/
│   ├── 05_01_magician/
│   ├── 06_02_cat_girl/
│   └── 07_03_cyber_gambler/
├── 04_Reports/
│   ├── Character-to-Spine_Iteration_Report.pdf   迭代報告
│   ├── Character-to-Spine_Delivery_Report.pdf    交付報告
│   └── ACCEPTANCE_REPORT.md                      驗收報告
└── 05_Evidence/              比較表、量測、審查紀錄、與參考影片並排的影片
```

| 想做的事 | 看哪裡 |
|---|---|
| 馬上跑起來 | `01_QuickStart/QUICKSTART.md` |
| 在 Spine 看成品 | Import Data 匯入 `03_Characters/<角色>/spine/character.json` |
| 知道某個角色過了沒 | `03_Characters/<角色>/STATUS.md` |
| 了解做法與各版本取捨 | `04_Reports/` 兩份 PDF |
| 查某個數字的來源 | `05_Evidence/` |

## v1.4.1 改了什麼

| 類別 | 內容 |
|---|---|
| 新檢查 | 部件交界細縫 `seams`；`validation_report.json` 新增逐動作結論 `animations` |
| 補圖 | 補圖來源鏈；新增本機補圖模型 MI-GAN（`install.ps1 -Inpaint`） |
| 動態 | 頭部擠壓伸展（Happy 2.5～3.5%、Idle 1%），`motion_overrides.squash` 可調 |
| 精度 | 露出計算的畫面由最長邊 480 提高到 1024 |
| Skill | `SKILL.md` 縮到 100 行內，細節移到 `references/`；新增 `skills/character-to-spine/scripts/summary.py` |
| 修正 | 雲端生圖失敗不再蓋掉本機已通過的補圖；`--replace` 保留先前的生成紀錄；本機補圖模型逾時不再中斷流程 |
| 發佈 | 發佈資料夾、迭代報告與交付報告（Markdown＋PDF） |

完整內容見 [CHANGELOG.md](CHANGELOG.md)。

| 版本 | 重點 | 面試四張人工部件 | 盲審通過段數 |
|---|---|---|---|
| 1.3.1 | 像素歸屬、See-through 拆補圖 | 16 | — |
| 1.4.0 | 只補露出圈、圖層去雜訊、Walk／Shake | 新規則下降（換了規則） | 4／18 |
| 1.4.1 | 細縫檢查、補圖來源鏈、擠壓伸展、發佈包 | 0（3 個靠覆寫圖） | 7／18 |

## 限制

- 補圖只對交付的動畫有效；改動作要重算露出圈。
- 沒有表情、IK、手肘膝蓋與網格變形（Mesh）；裙襬與頭髮只有整塊旋轉與縮放。
- 原生 `.spine` 專案需要 Spine 3.8 授權；本機只有試用版，`.spine` 的建立與 Editor 內可編輯性無法驗證。
- 原圖是跳在半空中的姿勢時，Walk 會變成原地小跳步。
- Codex 生圖會重畫整張圖、和原圖對不齊，7 次嘗試都沒有採用（K-81）。
- 三個部件使用程式產生的覆寫圖（[DECISIONS.md](docs/DECISIONS.md) D-101）；覆寫圖只有平滑的顏色延伸，沒有紋理。
- 03_cyber_gambler 需要人工修圖，或把右手拆成前後兩段。
- 部件辨識靠 Agent 看圖寫 `parts.json`，範圍畫錯時要修正後重跑。

完整清單見 [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md)。

## 文件索引

| 文件 | 內容 |
|---|---|
| [docs/USAGE.md](docs/USAGE.md) | 安裝、指令、Skill 用法、補畫與排錯 |
| [交付報告](docs/reference/Character-to-Spine_Delivery_Report.md)（[PDF](docs/reference/Character-to-Spine_Delivery_Report.pdf)） | 製作邏輯、流程、成品清單 |
| [迭代報告](docs/reference/Character-to-Spine_Iteration_Report.md)（[PDF](docs/reference/Character-to-Spine_Iteration_Report.pdf)） | 各版本的做法與取捨 |
| [docs/acceptance/v1.4.1/](docs/acceptance/v1.4.1/) | v1.4.1 驗收與量測紀錄 |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | 架構摘要 |
| [docs/DECISIONS.md](docs/DECISIONS.md) | 設計決策與理由 |
| [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md) | 已知問題 |
| [docs/CONVENTIONS.md](docs/CONVENTIONS.md) | 目錄與命名規範 |
| [CHANGELOG.md](CHANGELOG.md) | 版本紀錄 |

## 開發者

```powershell
uv venv .venv --python 3.11
.venv\Scripts\python.exe -m ensurepip
.venv\Scripts\python.exe -m pip install -e ".[dev]"

.venv\Scripts\python.exe scripts\release\run_tests.py --name dev     # 分批回歸測試（可加 --resume）
.venv\Scripts\python.exe scripts\release\check_layout.py             # 目錄與命名規範
.venv\Scripts\python.exe scripts\release\package_deliverables.py --chars <工作目錄>...   # 產生發佈資料夾
```

| 資料夾 | 內容 |
|---|---|
| `src/character_to_spine/` | Python Core |
| `skills/character-to-spine/` | Skill 本體（`SKILL.md`、`references/`、`scripts/`） |
| `scripts/release/`、`scripts/dev/` | 發佈與開發工具 |
| `tests/` | 回歸測試 |
| `openspec/` | 規格與變更提案 |
| `docs/` | 文件、驗收紀錄、README 用圖 |

批次驗收與發佈指令見 [docs/USAGE.md](docs/USAGE.md) 第 7 節。
