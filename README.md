# Character-to-Spine

Character-to-Spine 把一張 2D 角色圖（PNG 或 JPG）變成 Spine 3.8.99 的骨架動畫。AI Agent 看圖寫出部件清單，其餘工作都在本機完成：拆成透明圖層、補上被擋住的地方、建骨架、做 Idle、Happy、Walk、Shake 動畫、逐格檢查、匯出 JSON、Atlas 與貼圖。

![整體流程：一張圖經過九個階段變成 Spine 3.8.99 的檔案](docs/img/v1.5.2/flow.png)

| 項目 | 內容 |
|---|---|
| 版本 | 1.5.2，概念驗證（PoC）的最後一版 |
| 平台 | Windows |
| 輸出 | Spine 3.8.99 JSON、Atlas、貼圖頁、分層 PNG、預覽 GIF、驗收摘要 |
| 入口 | 桌面 APP、`c2s` 指令列、Claude Code 與 Codex 的 Skill |
| 狀態 | PoC RC。獨立部件的美術品質沒有全面通過，見[目前狀態與已知限制](#目前狀態與已知限制) |

## 目錄

1. [功能一覽](#功能一覽)
2. [快速開始](#快速開始)
3. [架構](#架構)
4. [目錄結構](#目錄結構)
5. [開發](#開發)
6. [文件索引](#文件索引)
7. [目前狀態與已知限制](#目前狀態與已知限制)
8. [授權與第三方聲明](#授權與第三方聲明)

## 功能一覽

| 功能 | 說明 |
|---|---|
| 拆圖與像素歸屬 | 每個看得見的像素只歸給一個部件。被前方部件整圈圍住的區塊歸前方部件，臉上的五官不會被判給後髮 |
| 補圖 | 只補動畫會露出的那一圈。來源依序是邊緣延伸、See-through、成對鏡射、MI-GAN、生成圖、人工修補圖 |
| High Quality | `--quality high`。補圖區分成一塊一塊，每一塊各自從多個候選挑一個通過檢查的。自動候選只用在剛體道具與後方背層 |
| 純度關卡 | 圖層混進別的部件、補圖超出範圍、露出空白或改到原圖像素時不發布，檔案回到操作前 |
| 人工修補保護 | 人工修補過的部件重建時不被原圖蓋回。修補圖放在原圖旁的 `<圖名>.overrides/` |
| 骨架與動畫 | Idle 一律包含，可加 Happy、Walk、Shake。幅度、速度、頭髮擺動、身體彈性可調 |
| Mesh | 選用，預設關閉。全角色目標 100 到 10,000 個三角面。關閉時輸出與沒有 Mesh 的版本相同 |
| 增量更新 | 調參數只重做受影響的階段。內容沒變的檔案不重寫 |
| Skeleton Viewer 同步 | 在官方 Skeleton Viewer 3.8.99 播放，修改後自動重新載入。保留最多 20 個歷史版本，可還原 |
| 品質檢查 | 逐格檢查破洞、關節縫隙、部件分離、穿插、補圖露出、交界細縫。每段動畫各有結論 |
| 防誤重生 | 對已有成果的角色，`c2s run` 拒絕並列出該用的指令。要重做得加 `--regenerate`，會先備份 |

補圖只對這次產生的動畫有效。加動作或改圖層順序後要重算，驗收報告的 `exposure_scope` 會檢查。

預覽 GIF 是本程式的 Python 模擬，不是 Spine 的算圖。實際播放請用官方 Skeleton Viewer。

## 快速開始

### 桌面 APP

1. 執行交付資料夾的 `APP\Character-to-Spine-Assistant-v1.5.2-Setup.exe`，或直接執行 `APP\Portable\` 裡的可攜版。不需要系統管理員權限，也不需要 Python。
2. 按「環境設定」下載官方 Skeleton Viewer 與 Java。兩者不隨產品提供。
3. 按「匯入角色圖片」，再按「一鍵生成角色」。
4. 第一次分析新圖時，APP 會問你是否同意把圖片交給 AI。

APP 的 AI 功能借用本機已登入的 Claude Code 或 Codex 命令列工具（`src/character_to_spine_assistant/agent.py`）。分析新圖時，圖片會送到該 AI 的雲端。不同意就不送，你可以自己提供 `<圖名>.parts.json`。

從原始碼啟動：

```powershell
.venv\Scripts\python.exe -m pip install -e ".[assistant]"
.venv\Scripts\python.exe -m character_to_spine_assistant
```

### 指令列

```powershell
c2s doctor                                      # 檢查環境
c2s run hero.png --resume --viewer              # 新角色：Idle 與 Happy，完成後在 Viewer 顯示
c2s run hero.png --resume --motion happy,walk   # 再加 Walk
```

第一次沒有 `hero.parts.json` 時會停在解析階段，結束碼 2。照 [parts-format.md](skills/character-to-spine/references/parts-format.md) 寫好部件清單後再跑同一條指令。用 Skill 時這一步由 Agent 做。

已有成果的角色，每種操作用一條固定指令：

| 要做的事 | 指令 |
|---|---|
| 調動畫參數後同步 | 把數值寫進圖片旁 `<圖名>.parts.json` 的 `motion_overrides`，再 `c2s update --viewer` |
| 參數清回預設 | `c2s update --reset happy.speed`，全部清掉用 `c2s update --reset --all` |
| Mesh 開關與面數 | `c2s mesh --on --target 2000`、`c2s mesh --off`、`c2s mesh status` |
| 只換一個部件 | `c2s prepare --replace body=fixed_body.png`，相鄰部件也要更新時加 `--expand` |
| 品質檢查，唯讀 | `c2s check` |
| 更新驗收報告 | `c2s validate` |
| 還原上一版 | `c2s viewer sync --restore` |
| 交出成果 | `c2s export --to <資料夾>` |
| 加動作或改了部件清單 | `c2s run hero.png --resume --regenerate --motion happy,walk` |

結束碼：0 完成、1 失敗、2 還缺資料或要你決定、3 超出支援範圍、4 這個角色正被另一個程式寫入。

### Skill（Claude Code 與 Codex）

Skill 不含核心。它只從三個位置找已安裝的 `c2s`，並核對版本相同：環境變數 `C2S_CLI`、安裝檔登記的 `%LOCALAPPDATA%\character-to-spine\cli.json`、交付資料夾固定位置的可攜版。所以要先安裝 APP 或保留可攜版的資料夾結構。

```powershell
# 在交付資料夾執行。需要 Python 3.11 以上，不需要系統管理員權限
powershell -NoProfile -ExecutionPolicy Bypass -File Skills\character-to-spine\install.ps1

# 回到最近一次備份的 Skill
powershell -NoProfile -ExecutionPolicy Bypass -File Skills\character-to-spine\install.ps1 -Restore
```

安裝後，把角色圖放進專案資料夾，對 Agent 說一句話：

> 請將 hero.png 拆補圖、建立骨架，製作 Idle 與 Happy 動畫，並在 Skeleton Viewer 顯示。

`install.ps1` 的其他選項：`-Viewer` 下載官方 Skeleton Viewer、`-Inpaint` 安裝 MI-GAN、`-SeeThrough` 安裝 See-through、`-Uninstall` 移除。完整的操作對照見 [SKILL.md](skills/character-to-spine/SKILL.md) 與 [user-requests.md](skills/character-to-spine/references/user-requests.md)。

## 架構

![系統架構：APP 與兩個 Skill 入口共用同一份本機核心](docs/img/v1.5.2/architecture.png)

- APP 直接匯入核心套件。`c2s` 指令列是同一個套件的另一個入口。Skill 的啟動器把參數轉給已安裝的 `c2s`。
- 三個入口寫同一個角色時，靠專案鎖 `<工作目錄>/.c2s.lock` 排隊。被擋下的一方不寫任何檔案。
- 核心不判斷哪裡是頭、哪裡是手。這個判斷只來自 `parts.json`，由 AI Agent 或人寫出。
- 每個寫入操作先對工作目錄與來源旁的人工修補資料夾做快照。被擋下、失敗或取消時還原。

![資料流向：圖片留在本機，只有分析新圖時才會送到 AI 服務商的雲端](docs/img/v1.5.2/data_flow.png)

流程的階段與主要輸出：

```mermaid
flowchart LR
    A[analyze<br>去背、檢查部件清單] --> P[prepare<br>拆圖、像素歸屬、補圖草稿]
    P --> R[rig<br>骨架]
    R --> M[animate<br>動畫]
    M --> E[expose<br>露出範圍與補圖]
    E --> F[refine<br>品質修正與匯出]
    F --> V[validate<br>驗收報告]
    V --> W[preview<br>預覽 GIF]
    W --> T[report<br>檢查圖與補畫清單]
```

| 模組 | 責任 |
|---|---|
| `src/character_to_spine/cli.py`、`src/character_to_spine/pipeline.py` | 子命令、結束碼、階段串接、防誤重生 |
| `src/character_to_spine/analyzer.py`、`src/character_to_spine/image_processor.py` | 讀圖、去背、拆圖 |
| `src/character_to_spine/ownership.py` | 像素歸屬 |
| `src/character_to_spine/seethrough.py`、`src/character_to_spine/inpaint.py` | 本機模型 See-through 與 MI-GAN 的子程序執行器 |
| `src/character_to_spine/exposure.py`、`src/character_to_spine/hq.py` | 露出範圍與補圖、高品質區域級重建 |
| `src/character_to_spine/rig_builder.py`、`src/character_to_spine/animation_builder.py`、`src/character_to_spine/mesh.py` | 骨架、動畫、網格 |
| `src/character_to_spine/quality.py`、`src/character_to_spine/validator.py` | 逐格量測、純度關卡、驗收報告 |
| `src/character_to_spine/spine_exporter.py`、`src/character_to_spine/atlas.py` | Spine 3.8.99 JSON 與 Atlas |
| `src/character_to_spine/viewer_bridge.py` | Skeleton Viewer 的開啟、同步、還原 |
| `src/character_to_spine/incremental.py`、`src/character_to_spine/workdir_snapshot.py` | 增量更新、失敗還原 |
| `src/character_to_spine_assistant/` | 桌面 APP：視窗、服務層、AI 轉接 |

## 目錄結構

```
.
├── src/
│   ├── character_to_spine/             核心與指令列入口
│   └── character_to_spine_assistant/   桌面 APP
├── skills/character-to-spine/          Skill：SKILL.md、references/、scripts/、install.ps1
├── scripts/
│   ├── release/                        建置、稽核、測試、交付組裝
│   └── dev/                            文件轉 PDF、簡報產生、量測腳本
├── packaging/                          PyInstaller 與 Inno Setup 的設定、授權全文
├── tests/                              回歸測試
├── tools/spine38-sampler/              用官方 3.8 runtime 取樣的小工具
├── openspec/                           規格、變更提案、設計、工項
├── examples/                           測試用的範例資料
├── docs/                               文件與 README 用圖
├── CHANGELOG.md
├── LICENSES.md
└── THIRD_PARTY_NOTICES.md
```

`output/` 是執行時的產出，不在版控內。每個角色的工作目錄預設是 `output/<圖名>/`。

## 開發

```powershell
uv venv .venv --python 3.12
.venv\Scripts\python.exe -m ensurepip
.venv\Scripts\python.exe -m pip install -e ".[build,assistant,dev]"
```

### 測試

```powershell
.venv\Scripts\python.exe -m pytest tests\test_mesh.py -q             # 單一測試檔
.venv\Scripts\python.exe scripts\release\run_tests.py --name dev     # 分批跑全部，可加 --resume 接續
.venv\Scripts\python.exe scripts\release\check_layout.py             # 目錄規範與文件裡的路徑
```

跑 APP 的測試前設定 `QT_QPA_PLATFORM=offscreen`。在 git worktree 工作時設定 `PYTHONPATH=<worktree>\src`。

### 建置

```powershell
.venv\Scripts\python.exe scripts\release\build_core.py --out build\core              # 核心編成原生模組，需要 MSVC Build Tools
.venv\Scripts\python.exe scripts\release\build_assistant.py --core cython --out <輸出資料夾>   # APP、c2s.exe、可攜版、安裝檔
.venv\Scripts\python.exe scripts\release\build_skill.py                              # Skill 安裝包
.venv\Scripts\python.exe scripts\release\audit_package.py <資料夾>                    # 發布包稽核，命中 0 才算通過
```

安裝檔需要 Inno Setup 6。沒有時只產生可攜版。打包細節見 `packaging/README.md`。

### 組裝交付

```powershell
.venv\Scripts\python.exe scripts\release\assemble_v152.py --commit <release commit>
```

它組出兩個不壓縮的資料夾：

| 資料夾 | 內容 |
|---|---|
| `Character-to-Spine-v1.5.2-Developer-Master/` | 原始碼、OpenSpec、建置紀錄、測試、安全報告、驗收資料、角色成果、文件。不對外 |
| `Character-to-Spine-v1.5.2-PoC/` | APP 安裝檔與可攜版、Skill、使用者文件、授權聲明。不含原始碼 |

其他工具：`scripts/release/interview_final.py` 組面試成果資料夾，`scripts/release/security_scan.py` 做本機安全掃描，`scripts/dev/md_to_pdf.py` 把 Markdown 文件轉成 PDF。

## 文件索引

| 文件 | 內容 |
|---|---|
| [CHANGELOG.md](CHANGELOG.md) | 各版本的變更 |
| [skills/character-to-spine/SKILL.md](skills/character-to-spine/SKILL.md) | Skill 的操作規則與固定指令 |
| [skills/character-to-spine/references/](skills/character-to-spine/references/) | 部件清單格式、Viewer、補圖、驗收清單 |
| [src/character_to_spine_assistant/API.md](src/character_to_spine_assistant/API.md) | APP 服務層的介面 |
| `openspec/` | 規格與 v1.5.2 的變更提案、設計、工項 |
| [docs/DECISIONS.md](docs/DECISIONS.md)、[docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md) | 歷次設計決策與已知問題 |
| `Architecture.pdf`、`Architecture-Public.pdf`、`User-Guide.pdf` | v1.5.2 的架構說明書、公開版系統說明、使用手冊。隨交付資料夾的 `Documentation/` 提供，原稿不在版控內 |

## 目前狀態與已知限制

v1.5.2 是 PoC，不是上市產品。發布狀態是 PoC RC。

沒有做或沒有通過的項目：

- 輸出是 Spine 3.8.99 的 JSON、Atlas 與貼圖。沒有原生 `.spine` 專案，產生它需要 Spine Editor 的授權。
- 軟體授權系統沒有做。
- 獨立部件的美術品質沒有全面通過。七個重點角色的獨立部件目視審查都沒有通過，複雜的遮擋區要人工補畫。
- High Quality 的自動候選只用在剛體道具與後方背層。頭、身體、四肢、裙子維持重建前的內容，缺口列入人工補畫。
- 核心編譯成原生模組，只提高逆向成本，不保證無法還原。
- 安裝檔沒有程式碼簽章。
- 沒有取得 Spine 的商業散布授權。產品不含官方 Viewer 與 Runtime。
- 沒有 IK 與表情。只輸出 Spine 3.8.99 一種格式。
- 坐姿、躺姿、四足、多個角色不支援。
- 原圖是跳在半空中的姿勢時，Walk 會變成原地小跳步。Walk 在四個角色上兩腳落地高度不一致。
- APP 的「進階 AI」補圖來源還沒有接上雲端影像生成服務。

沒有實測的項目：

- Mesh 在官方 Skeleton Viewer 的實際播放與記憶體。
- 真實視窗的人工逐項操作。只有打包後 APP 的自動自我檢查通過。
- Claude Code 與 Codex 自然語言入口在這一版的實測。
- 正式的效能量測。
- 新角色的通用性。沒有未參與開發且有使用權的新圖片。

## 授權與第三方聲明

- 這個 repo 沒有開源授權檔。
- 隨 APP 散布的第三方元件列在 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)，逐項說明在 [LICENSES.md](LICENSES.md)。授權全文在安裝資料夾的 `licenses\`，來源是 `packaging/licenses/` 與建置環境。
- See-through 的授權說明在 [seethrough-licenses.md](skills/character-to-spine/references/seethrough-licenses.md)。
- 官方 Skeleton Viewer、Java、See-through 與 MI-GAN 的模型都不隨產品散布，由使用者自行下載。
