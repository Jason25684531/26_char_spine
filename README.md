# Character-to-Spine AI

把一張 2D 角色圖片（PNG／JPG）做成 Spine 骨架動畫：透明分層 PNG、骨架、Idle／Happy／Walk／Shake 動畫與 Spine JSON。

- **一條指令**：`c2s run <圖片>`，從拆圖做到匯出。
- **一個 Skill**：Codex 與 Claude Code 共用。使用者給一張圖和一句話，Agent 看圖判斷部件，其餘由 `c2s` 完成。
- 目前版本 **v1.4.0（候選版本）**。驗收結果見 [docs/acceptance/v1.4.0/ACCEPTANCE_REPORT.md](docs/acceptance/v1.4.0/ACCEPTANCE_REPORT.md)，各版本的做法與取捨見 [迭代報告](docs/reference/Character-to-Spine_Iteration_Report.md)。

> 預覽 GIF 是 Python 模擬（Python Simulation Preview），不是 Spine 算圖。原生 `.spine` 專案需要完整版 Spine，本機只有試用版，這一項是 BLOCKED。

## 這一版怎麼處理「被擋住的部分」

被前面部件擋住的區域（臉後面的頭髮、吉他後面的身體）原圖沒有畫。前三個版本試過整塊重建，都做不到可交付的品質。v1.4.0 改成：

```
拆圖 ──► 骨架 ──► 動畫 ──► 算出動畫實際會露出的那一圈 ──► 只補這一圈 ──► 品質檢查 ──► 匯出
```

| 圖層裡的內容 | 處理 |
|---|---|
| 原圖看得見的像素 | 原樣保留，不改 |
| 動畫會露出的那一圈 | 補上 |
| 其餘被擋住的地方 | 透明 |

代價：**補圖只對這次產生的動畫有效**。新增動作、加大幅度、改圖層順序或把單一圖層拿去別處用之前，要重跑 `c2s run --resume`。`validation_report.json` 的 `exposure_scope` 會檢查這件事。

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
| `-SeeThrough` | 另外安裝本機拆補圖模型 See-through（需要 NVIDIA 顯卡 8 GB 以上，約 14 GB 磁碟） |
| `-SkipRuntime` | 只放 Skill，不建立執行環境 |
| `-Uninstall` | 移除 |

檢查環境：`c2s doctor`。完整說明見 [docs/USAGE.md](docs/USAGE.md)。

## 使用

### 在 Codex 或 Claude Code 裡用 Skill

把角色圖片放進專案資料夾，說一句話：

> 請將 hero.png 拆補圖、建立骨架，製作 Idle／Happy 動畫並輸出結果。

| 你說 | 會發生什麼 |
|---|---|
| 「加一段原地踏步」 | 加上 Walk（`--motion happy,walk`） |
| 「加一段左右搖擺」 | 加上 Shake（`--motion happy,shake`） |
| 「動作更活潑」「頭髮多擺一點」 | 調整幅度後重跑，回報倍率 |
| 「用 fixed_body.png 取代 body」 | 匯回人工補畫的部件並重新產生動畫 |
| 「請輸出 Spine 動畫專案」 | 有完整版 Spine 時另存 `.spine`；沒有時回報 BLOCKED，只交付 Spine JSON |

### 直接用 CLI

```powershell
# 第一次：分析。沒有 parts.json 時會輸出格線圖，照 skills/character-to-spine/references/parts-format.md 寫部件描述
c2s analyze hero.png

# 一次跑完（可重複執行，--resume 會跳過已完成的階段）
c2s run hero.png --resume
c2s run hero.png --resume --motion happy,walk
```

| 動作 | 內容 | 適用 |
|---|---|---|
| `idle` | 呼吸起伏，一律包含 | 全部 |
| `happy` | 下蹲、跳起、彈跳、頭部傾斜 | 全部（半身不跳躍） |
| `walk` | 原地踏步，兩腳交替 | 全身 |
| `shake` | 上半身與頭左右搖擺 | 全身 |

## 輸出

`output/<圖片檔名>/`（或 `-w` 指定的工作目錄）：

| 檔案 | 內容 |
|---|---|
| `spine/character.json`、`spine/images/` | Spine JSON 與部件圖片（Spine 4.3 格式） |
| `layers/*.png` | 交付的部件圖層：看得見的像素＋動畫會露出的那一圈 |
| `preview/*_python_simulation_preview.gif` | 每段動畫的預覽（Python 模擬） |
| `validation_report.json` | 每個檢查項目的 PASS／FAIL／BLOCKED／NOT_TESTED |
| `layer_preview.png`、`report/visual_check.png` | 切圖與動畫的檢查圖 |
| `repair_tasks.md`、`manual/<部件>/` | 需要人工補畫的部件與素材包（只要求補露出的那一圈） |
| `masks/` | 像素歸屬與每個部件的遮罩，`<部件>.exposed.png` 是露出圈 |

驗收看 `validation_report.json`，不是看指令有沒有報錯：

| 檢查 | 意思 |
|---|---|
| `setup_pose` | 圖層疊回去和原圖一樣 |
| `animation_quality` | 逐格檢查破洞、關節縫隙、接觸分離、穿插、腳下沉、循環跳動 |
| `layer_cleanliness` | 圖層沒有零碎小島、小破洞、過寬的半透明邊緣、邊緣染色 |
| `exposure_scope` | 補圖之後動畫沒有改過 |
| `manual_repairs` | 沒有待人工補畫的部件 |
| `visual_review` | See-through 或生成式補圖已經有人看過並判定通過 |
| `spine_import` | 已匯入成 `.spine`（需要完整版 Spine） |

## 架構

```mermaid
flowchart LR
    U["圖片＋一句話"] --> S["Skill（Codex／Claude）<br/>看圖寫 parts.json、檢視輸出"]
    S --> C["c2s CLI"]
    C --> A[analyze] --> P["prepare<br/>拆圖、去雜訊、補草稿"] --> R[rig] --> M["animate<br/>idle／happy／walk／shake"]
    M --> E["expose<br/>只留動畫會露出的那一圈"] --> Q["refine<br/>逐格品質檢查"] --> V["validate／export<br/>Spine JSON"]
```

| 模組（`src/character_to_spine/`） | 工作 |
|---|---|
| `analyzer.py` | 去背、檢查 parts.json、判定全身或半身 |
| `image_processor.py`、`ownership.py`、`refine_mask.py` | 拆圖、像素歸屬、邊界貼齊、補草稿 |
| `cleanliness.py` | 圖層雜訊的清理與量測 |
| `seethrough.py`、`gen_repair.py`、`fusion.py`、`reference.py` | 選用的補圖來源（本機 See-through、Codex 生成、同角色參考圖）與判定 |
| `rig_builder.py`、`animation_builder.py` | 骨架與動畫模板 |
| `exposure.py` | 算出露出圈、裁切圖層、記錄適用的動畫 |
| `quality.py`、`validator.py` | 逐格品質檢查與驗收 |
| `spine_exporter.py`、`spine_bridge.py`、`preview.py`、`report.py` | 匯出、Spine 橋接、預覽與報告 |
| `pipeline.py`、`cli.py`、`doctor.py` | 階段串接與續跑、指令、環境檢查 |

目錄與命名規範見 [docs/CONVENTIONS.md](docs/CONVENTIONS.md)。

## 限制

- 補圖只對交付的動畫有效（見上）。
- 每隻手、每隻腳、臉各是一整塊：沒有手肘、膝蓋、眨眼與表情；裙襬與頭髮只有整塊旋轉與縮放，沒有網格變形。和參考影片的差距列在 `docs/acceptance/v1.4.0/motion_vs_reference.md`。
- 部件辨識靠 Agent 看圖寫 `parts.json`；範圍畫錯時要修正後重跑。
- 露出的那一圈紋理複雜、輪廓又被擋住時仍然補不好，會列為人工補畫。
- 沒有完整版 Spine 時，`.spine` 的建立與 Editor 內可編輯性無法驗證。

完整清單見 [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md)。

## 開發者

```powershell
uv venv .venv --python 3.11
.venv\Scripts\python.exe -m ensurepip
.venv\Scripts\python.exe -m pip install -e ".[dev]"

.venv\Scripts\python.exe scripts\release\run_tests.py --name dev           # 分批回歸測試（可加 --resume）
.venv\Scripts\python.exe scripts\release\check_layout.py                   # 目錄與命名規範
.venv\Scripts\python.exe scripts\release\batch.py --config docs\acceptance\v1.4.0\batch.json --out output\v1.4.0\acceptance
.venv\Scripts\python.exe scripts\dev\manual_compare.py --root output\v1.4.0\acceptance --config docs\acceptance\v1.4.0\batch.json --baseline docs\acceptance\v1.4.0\baseline_manual.json --out docs\acceptance\v1.4.0\compare.md
```

| 文件 | 內容 |
|---|---|
| [docs/USAGE.md](docs/USAGE.md) | 安裝、指令、Skill 用法、補畫與排錯 |
| [docs/CONVENTIONS.md](docs/CONVENTIONS.md) | 目錄與命名規範 |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | 架構摘要 |
| [docs/DECISIONS.md](docs/DECISIONS.md) | 設計決策與理由 |
| [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md) | 已知問題 |
| [docs/reference/](docs/reference/) | 迭代報告、開發指南、交接手冊、部署說明（PDF） |
| `openspec/` | 規格與變更提案 |
