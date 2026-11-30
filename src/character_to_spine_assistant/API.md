# character_to_spine_assistant 服務層介面

UI（app.py）只呼叫這裡的函式。全部不含 Qt、不丟例外：回傳 dict，至少有 `status` 與給使用者看的中文 `message`；失敗時有 `next`（下一步）。

- `status`：`ok`、`PASS`、`FAIL`、`BLOCKED`、`needs_input`、`cancelled`、`unchanged`
- 長時間函式接受 `progress(stage, fraction 0～1, 中文訊息)` 與 `cancelled() -> bool`（都可為 None）。取消＝目前階段跑完就停，回 `{"status": "cancelled", "done": [已完成階段]}`。
- 會寫入工作目錄的函式（generate、apply_params、replace_part、restore、set_param）同一專案同時只允許一個（跨行程鎖檔 `<workdir>/.assistant.lock`）；第二個回 `{"status": "BLOCKED", "message": "這個專案正在執行另一個工作"}`。

## 常數（service.py）

- `STAGES = ("analyze", "prepare", "rig", "animate", "expose", "export", "validate")`
- `MOTIONS = ("idle", "happy", "walk", "shake")`
- `PARAMS = {name: {"label", "min", "max", "default"}}`：`energy` 動作幅度 0～2.5、`hair` 頭髮擺動 0～2.5、`body` 身體彈性 0～2.5、`speed` 動畫速度 0.5～2.0，預設都是 1.0

## 專案（service.py）

| 函式 | 回傳 |
|---|---|
| `new_project(image, out_root=None)` | `{status, message, workdir, image}`；工作目錄＝`out_root/<圖檔名>`，沒給時沿用 `c2s` 規則 `./output/<圖檔名>` |
| `open_project(workdir)` | `{status, message, workdir, image, name, stages, motions, parts, params, viewer, has_parts_json}` |
| `stages(workdir)` | `{stage: bool}`，由工作目錄內的產物判斷 |
| `can_run(workdir, stage)` | `(bool, 原因)` |
| `recent()` | `[{workdir, image, time}]`，新的在前；設定檔中缺 workdir、格式不對或資料夾已不存在的項目略過 |
| `out_root(path=None)` | 新專案的輸出位置（使用者選的）；給 path 時記進設定檔。回傳目前值，None＝`./output` |
| `remember(workdir, image=None)` | `{status, message}` |

## 參數

| 函式 | 回傳 |
|---|---|
| `get_params(workdir)` | `{motion: {energy, hair, body, speed}}`（沒有覆寫的填預設值） |
| `set_param(workdir, motion, name, value)` | `{status, message, params}`；value＝None 代表還原預設（移除該覆寫）。數值夾在範圍內。只寫工作目錄內 parts.json 的 `motion_overrides`（不寫 `source` 記的圖片旁檔案：專案被複製或搬移後那是別的專案），不重算動畫 |

## 工作（都接受 `progress=None, cancelled=None`）

| 函式 | 做什麼 |
|---|---|
| `generate(workdir_or_image, motions=("happy",), engine="auto", viewer=True, ..., image=None)` | 傳工作目錄時原圖依序取 `image`、最近專案記下的圖、parts.json 的來源。完整流程（`pipeline.run(resume=True)`）。沒有 parts.json 回 `needs_input`，`next` 說明用 Agent（agent.make_parts）或提供 parts.json |
| `apply_params(workdir, ...)` | animate → expose → export → viewer sync；`steps` 內有各階段結果 |
| `replace_part(workdir, part, png, ...)` | 只換一個部件（prepare 的 replace）→ expose → export → viewer sync |
| `check(workdir)` | validate ＋ viewer validate；`checks: [{name, status, detail}]`；不改素材 |
| `restore(workdir)` | Viewer 回到上一個發佈版本，參數一起回到該版；`params` 為還原後的參數 |
| `export_assets(workdir, dest)` | 複製 spine/（JSON、Atlas、貼圖頁、images/）、layers/、validation_report.json 到 `dest/<角色名>/`；回 `{status, message, path, files}` |

## Viewer

| 函式 | 回傳 |
|---|---|
| `viewer_open(workdir)` | viewer_bridge.open_viewer 的結果＋message |
| `viewer_close(workdir)` | `{status, message, closed}` |
| `viewer_status(workdir)` | `{status: "ok", running, pid, last_sync, reload}`（reload：執行中為 `"hot"`，否則 `"none"`） |

## 圖層預覽

- `layer_preview(workdir, hidden=(), highlight=None) -> PIL.Image`（RGBA；hidden 的部件不畫，highlight 的部件以外變半透明）。沒有圖層時回 None。

## 環境與工具

| 函式 | 回傳 |
|---|---|
| `environment(out_root=None)` | `[{name, status, detail, fix}]`（doctor 的檢查＋「輸出位置」可寫入）。也會把使用者設定的工具路徑套用到本行程；UI 啟動後在背景呼叫。`fix` 一律是 Assistant 內可做的操作（不要求開命令列） |
| `install_viewer(progress=None, cancelled=None)` | 下載官方 Viewer 3.8.99 jar（SHA-256 核對後才落檔）；找不到 Java 時下載釘選的 Temurin 17 JRE |
| `set_tool_paths(java=None, viewer_jar=None)` | 驗證後寫入使用者設定並設 `C2S_JAVA`／`C2S_SKELETON_VIEWER` |

設定檔：`%APPDATA%\character-to-spine\assistant.json`（環境變數 `C2S_ASSISTANT_CONFIG` 可改位置）。

## Agent（agent.py）

| 函式 | 回傳 |
|---|---|
| `detect()` | `{"claude": {available, path, version, detail}, "codex": {...}}` |
| `make_parts(image, workdir=None, hint="", which=None, timeout=600)` | 請 Agent 寫 `<圖片>.parts.json`，再以核心 analyze 驗證；`{status: ok/FAIL/BLOCKED, message, next, parts_file, agent}` |
| `adjust_motion(workdir, text, which=None, timeout=300, motion=None)` | `motion`＝介面選取的動畫，需求沒點名其他動畫時只改它。請 Agent 把描述換成參數，夾在範圍內後以 set_param 寫入；`{status, message, params, changes}`。之後由 UI 呼叫 apply_params |
