# Character-to-Spine AI

**一張 2D 角色圖片，變成分層 PNG、Spine 骨架與 Idle／Happy／Walk／Shake 動畫。** 版本 **1.4.1**。

- **一條指令**：`c2s run <圖片>`，從拆圖做到匯出。
- **一個 Skill**：Codex 與 Claude Code 共用。你給一張圖和一句話，Agent 看圖判斷部件，其餘由 `c2s` 完成。

| 人（Happy） | 人物 拷贝（Happy） | 预中奖（Walk） |
|---|---|---|
| ![人 Happy](docs/img/v1.4.1/c01_happy.gif) | ![人物 拷贝 Happy](docs/img/v1.4.1/c02_happy.gif) | ![预中奖 Walk](docs/img/v1.4.1/c04_walk.gif) |

![01_magician、02_cat_girl、03_cyber_gambler 的成品圖](docs/img/v1.4.1/showcase_c06.png)

> 預覽 GIF 是 Python 模擬（Python Simulation Preview），不是 Spine 算圖。原生 `.spine` 專案需要完整版 Spine，本機只有試用版，這一項是 BLOCKED；交付的是 Spine JSON＋圖片，可在完整版 Spine 匯入。

## 做法：只補動畫會露出的那一圈

被前面部件擋住的區域（臉後面的頭髮、吉他後面的身體）原圖沒有畫，整塊重建做不到可交付的品質。動畫實際只會露出一小圈，所以只補那一圈：

| 圖層裡的內容 | 處理 |
|---|---|
| 原圖看得見的像素 | 原樣保留，不改 |
| 動畫會露出的那一圈 | 補上 |
| 其餘被擋住的地方 | 透明 |

代價：**補圖只對這次產生的動畫有效**。新增動作、加大幅度、改圖層順序前，要重跑 `c2s run --resume`；`validation_report.json` 的 `exposure_scope` 會檢查。

## 流程

```mermaid
flowchart LR
    A[analyze] --> P[prepare] --> R[rig] --> M[animate] --> E[expose] --> F[refine] --> V[validate] --> W[preview] --> T[report]
```

| 階段 | 做什麼 |
|---|---|
| analyze | 去背、檢查部件描述 |
| prepare | 拆圖、清雜訊、被遮區補草稿 |
| rig | 建立骨架 |
| animate | 產生動畫 |
| expose | 算出露出的那一圈，只保留它 |
| refine | 逐格品質檢查、必要時調整幅度並匯出 |
| validate、preview、report | 驗收、預覽 GIF、檢查圖與待補清單 |

## 安裝

需要 Windows、Python 3.11 以上。不需要 API Key。

```powershell
# 1. 產生 Skill 安裝包（在本專案內）
.venv\Scripts\python.exe scripts\release\build_skill.py

# 2. 安裝（不需要系統管理員權限）
powershell -ExecutionPolicy Bypass -File dist\character-to-spine\install.ps1
```

安裝程式會把 Skill 放到 `~/.agents/skills`（Codex）與 `~/.claude/skills`（Claude Code），並在 `%LOCALAPPDATA%\character-to-spine\runtime` 建立執行環境。選項：

| 選項 | 用途 |
|---|---|
| `-Inpaint` | 另外安裝本機補圖模型 MI-GAN（約 170 MB，只用 CPU） |
| `-SeeThrough` | 另外安裝本機拆補圖模型 See-through（NVIDIA 顯卡 8 GB 以上，約 14 GB 磁碟） |
| `-SkipRuntime` | 只放 Skill，不建立執行環境 |
| `-Uninstall` | 移除 |

檢查環境：`c2s doctor`。

## 一條指令開始

```powershell
c2s run hero.png --resume                    # Idle + Happy
c2s run hero.png --resume --motion happy,walk
```

第一次沒有 `hero.parts.json` 會停在 analyze（結束碼 2），照 [parts-format.md](skills/character-to-spine/references/parts-format.md) 寫好部件描述再跑；用 Skill 時這一步由 Agent 做。`--resume` 會跳過已完成的階段。

| 動作 | 內容 | 適用 |
|---|---|---|
| `idle` | 呼吸起伏，一律包含 | 全部 |
| `happy` | 下蹲、跳起、彈跳、頭部傾斜 | 全部（半身不跳躍） |
| `walk` | 原地踏步，兩腳交替 | 全身 |
| `shake` | 上半身與頭左右搖擺 | 全身 |

## 在 Codex／Claude Code 用 Skill

把角色圖片放進專案資料夾，說一句話：

> 請將 hero.png 拆補圖、建立骨架，製作 Idle／Happy 動畫並輸出結果。

| 你說 | 會發生什麼 |
|---|---|
| 「加一段原地踏步」 | 加上 Walk（`--motion happy,walk`） |
| 「加一段左右搖擺」 | 加上 Shake（`--motion happy,shake`） |
| 「動作更活潑」「頭髮多擺一點」 | 調整幅度後重跑，回報倍率 |
| 「用 fixed_body.png 取代 body」 | 匯回人工補畫的部件並重新產生動畫 |
| 「請輸出 Spine 動畫專案」 | 有完整版 Spine 時另存 `.spine`；沒有時回報 BLOCKED，只交付 Spine JSON |

## 輸出資料夾

`output/<圖片檔名>/`（或 `-w` 指定的工作目錄）：

| 檔案 | 內容 |
|---|---|
| `spine/character.json`、`spine/images/` | Spine JSON 與部件圖片（Spine 4.3 格式） |
| `layers/*.png` | 交付的部件圖層：看得見的像素＋動畫會露出的那一圈 |
| `preview/*_python_simulation_preview.gif` | 每段動畫的預覽（Python 模擬） |
| `validation_report.json` | 每個檢查項目的 PASS／FAIL／BLOCKED／NOT_TESTED，`animations` 是逐動作結論 |
| `layer_preview.png`、`report/visual_check.png` | 切圖與動畫的檢查圖 |
| `repair_tasks.md`、`manual/<部件>/` | 需要人工補畫的部件與素材包 |
| `masks/` | 像素歸屬與遮罩，`<部件>.exposed.png` 是露出圈 |

驗收看 `validation_report.json`，不是看指令有沒有報錯。也可以一次看完：

```powershell
python skills\character-to-spine\scripts\summary.py output\hero
```

| 檢查 | 意思 |
|---|---|
| `setup_pose` | 圖層疊回去和原圖一樣 |
| `animation_quality` | 逐格檢查破洞、關節縫隙、接觸分離、穿插、腳下沉、循環跳動 |
| `layer_cleanliness` | 圖層沒有零碎小島、小破洞、過寬的半透明邊緣、邊緣染色 |
| `exposure_scope` | 補圖之後動畫沒有改過 |
| `manual_repairs` | 沒有待人工補畫的部件 |
| `visual_review` | See-through 或生成式補圖已經有人看過並判定通過 |
| `spine_import` | 已匯入成 `.spine`（需要完整版 Spine） |

## 補圖來源鏈

露出的那一圈依序嘗試，前一個通過就不用後一個：

```
邊緣延伸 -> See-through 圈內 -> 成對鏡射 -> 本機模型 MI-GAN -> Codex 生圖 -> 人工／覆寫圖
```

| 來源 | 要不要上傳圖片 |
|---|---|
| 邊緣延伸、See-through、成對鏡射、MI-GAN | 不用，全在本機 |
| Codex 生圖 | 要，需要你同意（`c2s consent <圖片>`） |
| 人工補畫或覆寫圖 | 不用 |

## 限制

- 補圖只對交付的動畫有效（見上）。
- 沒有表情、手肘膝蓋與網格變形；裙襬與頭髮只有整塊旋轉與縮放。
- 沒有完整版 Spine，`.spine` 的建立與 Editor 內可編輯性無法驗證。
- 三個部件使用程式產生的覆寫圖（`docs/DECISIONS.md` D-101）；Codex 生圖 7 次嘗試都沒有採用（K-81）。
- 部件辨識靠 Agent 看圖寫 `parts.json`，範圍畫錯時要修正後重跑。
- AI 盲審沒有全數通過：18 段動畫中兩位審查者都判通過的是 7 段（較寬鬆的兩位各判 15 段）；03_cyber_gambler 修了三輪仍不通過。數值檢查的逐動作結論是 18 段全部 PASS。詳見 `docs/acceptance/v1.4.1/ACCEPTANCE_REPORT.md`、`visual_review.md`。

完整清單見 [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md)。

## 文件索引

| 文件 | 內容 |
|---|---|
| [docs/USAGE.md](docs/USAGE.md) | 安裝、指令、Skill 用法、補畫與排錯 |
| [交付報告](docs/reference/Character-to-Spine_Delivery_Report.md)（[PDF](docs/reference/Character-to-Spine_Delivery_Report.pdf)） | 製作邏輯、流程、成品清單與誠實聲明 |
| [迭代報告](docs/reference/Character-to-Spine_Iteration_Report.md) | 各版本的做法與取捨 |
| [docs/acceptance/v1.4.1/](docs/acceptance/v1.4.1/) | v1.4.1 驗收與量測紀錄 |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | 架構摘要 |
| [docs/DECISIONS.md](docs/DECISIONS.md) | 設計決策與理由 |
| [docs/CONVENTIONS.md](docs/CONVENTIONS.md) | 目錄與命名規範 |

## 開發者

```powershell
uv venv .venv --python 3.11
.venv\Scripts\python.exe -m ensurepip
.venv\Scripts\python.exe -m pip install -e ".[dev]"

.venv\Scripts\python.exe scripts\release\run_tests.py --name dev     # 分批回歸測試（可加 --resume）
.venv\Scripts\python.exe scripts\release\check_layout.py             # 目錄與命名規範
```

模組分工見 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)；批次驗收與發佈指令見 [docs/USAGE.md](docs/USAGE.md) 第 7 節。`openspec/` 放規格與變更提案。
