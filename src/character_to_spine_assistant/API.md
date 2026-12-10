# character_to_spine_assistant 服務層介面

UI（app.py）只呼叫這裡的函式。全部不含 Qt、不丟例外：回傳 dict，至少有 `status` 與給使用者看的中文 `message`；失敗時有 `next`（下一步）。

- `status`：`ok`、`PASS`、`FAIL`、`BLOCKED`、`needs_input`、`cancelled`、`unchanged`、`warning`（restore：只還原了 Viewer 顯示；generate：角色已生成但有檢查沒有通過或無法執行）
- 長時間函式接受 `progress(stage, fraction 0～1 或 None, 中文訊息, reused=False)`（`reused=True`＝這個階段沿用既有結果；UI 也接受附帶 `{"reused": True}` 的 dict，沒給當作 False）與 `cancelled() -> bool`（都可為 None）。取消＝目前階段跑完就停，回 `{"status": "cancelled", "done": [已完成階段]}`。
- 會寫入工作目錄的函式（generate、apply_params、replace_part、resplit_part、repair_part、restore、set_param、viewer_open、viewer_close）同一專案同時只允許一個（跨行程鎖檔 `<workdir>/.c2s.lock`）；第二個回 `{"status": "BLOCKED", "message": <核心 ProjectBusy 的原文，含持有者 PID 與鎖檔>}`；主畫面經 `plain()` 換成「另一個程式正在處理這個角色（命令列或 AI Agent 的工作／另一個 Assistant 視窗），請等它完成後再試」。

## 常數（service.py）

- `STAGES = ("analyze", "prepare", "rig", "animate", "expose", "export", "validate")`
- `MOTIONS = ("idle", "happy", "walk", "shake")`
- `PARAMS = {name: {"label", "min", "max", "default"}}`：`energy` 動作幅度 0～2.5、`hair` 頭髮擺動 0～2.5、`body` 身體彈性 0～2.5、`speed` 動畫速度 0.5～2.0，預設都是 1.0

## 專案（service.py）

| 函式 | 回傳 |
|---|---|
| `new_project(image, out_root=None)` | `{status, message, workdir, image}`；工作目錄＝`out_root/<圖檔名>`，沒給時用 `out_root()`（不依啟動時的目前資料夾） |
| `open_project(workdir)` | `{status, message, workdir, image, name, stages, motions, parts, params, viewer, has_parts_json}` |
| `stages(workdir)` | `{stage: bool}`，由工作目錄內的產物判斷（`stage_output`） |
| `stage_output(workdir, stage)` | 階段的完成標記路徑，沒有時 `None`：`OUTPUTS` 的檔案；expose 另認 `hq/report.json`（High Quality 發佈時會刪掉 `expose/state.json`）。`stages()` 與 UI 一鍵生成時的進度輪詢共用 |
| `can_run(workdir, stage)` | `(bool, 原因)` |
| `recent()` | `[{workdir, image, time}]`，新的在前；設定檔中缺 workdir、格式不對（含 `recent` 不是清單）或資料夾已不存在的項目略過 |
| `out_root(path=None)` | 新專案的輸出位置；給 path 時記進設定檔。回傳目前值；沒選過＝`%USERPROFILE%\Documents\Character-to-Spine` |
| `remember(workdir, image=None)` | `{status, message}` |

## 參數

| 函式 | 回傳 |
|---|---|
| `get_params(workdir)` | `{motion: {energy, hair, body, speed}}`（沒有覆寫的填預設值） |
| `set_param(workdir, motion, name, value)` | `{status, message, params}`；value＝None 代表還原預設（移除該覆寫）。數值夾在範圍內。只寫工作目錄內 parts.json 的 `motion_overrides`（不寫 `source` 記的圖片旁檔案：專案被複製或搬移後那是別的專案），不重算動畫 |
| `clamp(name, value)` | 數值夾在 `PARAMS[name]` 的範圍內（取到小數 3 位） |

## 工作（都接受 `progress=None, cancelled=None`）

| 函式 | 做什麼 |
|---|---|
| `generate(workdir_or_image, motions=("happy",), engine="auto", viewer=True, ..., image=None)` | 傳工作目錄時原圖依序取 `image`、最近專案記下的圖、parts.json 的來源。圖片旁沒有 `<圖名>.parts.json`、工作目錄也沒有 parts.json 時，**呼叫 pipeline 之前**就回 `needs_input`（需要 Agent 分析或提供 parts.json）。完整流程（`pipeline.run(resume=True)`）；`engine="auto"` 遇到 See-through 記憶體不足（核心刻意不自動退回）時改用 `legacy` 重跑，訊息註明「這次使用基本拆圖引擎」。`message` 分三種：`生成完成，驗收全部通過`（PASS）；`角色已生成，但有 N 項檢查沒有通過或無法執行：…`（有 spine/character.json，status 改為 `warning`，`next`「按『品質檢查』查看逐項結果」，問題用 `CHECK_TEXT` 的白話，例如試用版 Spine 的 spine_import）；`生成失敗：…`（沒有 spine/character.json，status 改為 FAIL）。後兩種的 `detail` 是 validation_report 的原始項目（進階紀錄用）。記憶體不足改用基本引擎時 `message` 只寫「電腦記憶體不足」，數字在 progress 訊息。`viewer=True` 時先 viewer sync（Viewer 沒開時同步後再開啟），同步成功就把操作前的已發佈檔與被改到的工作目錄檔存進這次的 history，還原回得到生成前那一版 |
| `apply_params(workdir, ..., no_cache=False, changes=None, mesh=None)` | `mesh`＝`{enabled, target, mode, per_part}`（核心 `mesh.configure` 的參數；`mode` 為 `adaptive` 或 `uniform`，`per_part`＝`{部件: 面數}`）。在同一個交易與專案鎖裡，先寫入 `changes` 的動畫參數，再呼叫 `mesh.configure`，之後才 animate → expose → export → viewer sync；失敗或取消時整個工作目錄（含 parts.json 的 mesh 設定）還原到操作前。`target` 不在 `MESH_RANGE`（100～3,000）之間，或核心沒有網格功能時，**不開交易、不動任何檔案**，直接回 `needs_input`（`message` 寫出目前值與範圍）。只要工作目錄存在，回傳多一個 `mesh` 鍵（＝`mesh_status(workdir)`）。`changes`（`{motion: {name: 數值或 None}}`，數值夾在範圍內；不支援的參數直接回 FAIL、不動任何檔案）在交易裡寫入 parts.json → animate → expose → export → viewer sync；`steps` 內有各階段結果。UI 的「套用參數並同步 Viewer」與需求輸入都只呼叫它一次。任何階段失敗或取消：工作目錄（parts.json 的參數、animations.json、expose/、spine/ 等）還原到開始前，回 FAIL／cancelled，`message` 含「已還原到操作前」，`params` 為還原後的參數（UI 據此移回滑桿）。還原時個別檔案寫不回去（例如被其他程式開著）會繼續處理其他檔案，回 FAIL 並在 `message` 列出沒還原成功的檔案。Viewer 同步回 BLOCKED（缺 Java／Viewer）時不算成功：回 `BLOCKED`、`message`「已套用參數，輸出的 Spine 檔已更新；但這台電腦缺少可用的 Java 或 Skeleton Viewer，Viewer 沒有更新」、`next` 指向「環境設定」的「下載並安裝 Viewer／Java」，原因在 `steps.viewer.detail`；spine/ 是這組參數的輸出（export 已寫入；同步沒有發佈，所以沒有新增 history）。不論結果，`params` 都是操作後的參數。export 直接寫 spine/、不先放回舊檔（放回會讓開著的 Viewer 先載入舊版而不重載貼圖）；同步成功後這次的 `spine/history/<版本>/` 有操作前已發佈的檔案（核心 viewer_bridge 取自 `spine/.published/`，CLI 的發佈也一樣）與這次改到的工作目錄檔（`assistant_workdir/`、`assistant_created.json`）（隨 history 的 20 份上限清理） |
| `replace_part(workdir, part, png, ..., expand=False)` | UI 讀結果的 `affected`（相鄰、可能也要重新補圖的部件；沒有這個鍵當作空清單），非空時詢問「一併更新相鄰部件」，同意就以 `expand=True` 再呼叫一次。替換一個部件（prepare 的 replace）→ expose → export → viewer sync。重算露出範圍時，與它相鄰、被它遮住的部件的補圖圈也可能改變（核心 `prepare --replace` 的行為）。任何階段失敗或取消：layers/、metadata.json、overrides/ 等全部還原到開始前，回 FAIL／cancelled 與「已還原到操作前」。成功與 BLOCKED 的處理同 apply_params（補圖前的 layers/、metadata.json 存進這次的 history） |
| `resplit_part(workdir, part, ..., expand=False, quality="standard")` | 重新拆圖：核心 prepare 強制重切這個部件，其他部件的圖層與紀錄放回原樣 → expose → export → viewer sync |
| `repair_part(workdir, part, ..., expand=False, quality="standard")` | 重新補圖（本機來源）：只重算這個部件的露出圈補圖 → expose → export → viewer sync。產出的 `layers/<部件>.png` 與操作前逐位元相同時回 `unchanged`，`message`「重新補圖的結果與目前相同：…沒有變化」；UI 顯示「成功（沒有變更）」，不詢問相鄰部件 |
| `speed_note(workdir, motion, speed)` | 這個速度會讓動畫短於品質檢查下限（`validator.HAPPY_MIN_SECONDS`）時回提示文字，否則回空字串；UI 顯示在速度滑桿下方 |
| `check(workdir)` | validate ＋ viewer validate；`checks: [{name, status, detail}]`；不改素材 |
| `restore(workdir)` | Viewer 回到上一個發佈版本，參數一起回到該版；那一版有工作目錄紀錄時 layers/、metadata.json 等一起放回（之後套用參數不會把補的圖帶回來）。放回後已發佈的 spine/images 與 layers/ 仍有像素不同的部件時回 `warning`，`message`「只還原了 Viewer 顯示，圖層仍是新版：…」；`params` 為還原後的參數 |
| `export_assets(workdir, dest)` | 產生精簡交付資料夾 `dest/<角色名>/`（核心 `deliver`，與 `c2s export --to` 相同：spine/、layers/、preview/、原圖、總覽圖、`驗收摘要.md`）；回 `{status, message, path, files, kept, note}`：`kept`＝交付資料夾裡美術自己放、沒被動的檔案（核心 deliver 有回才有，否則空清單），`note`＝這件事的白話（沒有時空字串，也接在 `message` 後面）。UI 完成後顯示 `path` 與 `note` 並提供「開啟資料夾」 |

### 局部操作的共同規則（replace_part、resplit_part、repair_part）

- 只改寫指定的部件。重算後補圖圈也會變的相鄰部件列在 `affected`；`expand=True`（「一併更新相鄰部件」）才一起改寫。
- `quality`：`QUALITY_MODES = {"standard": "Standard", "high": "High Quality"}`，原樣傳給核心 `pipeline.expose_part`。High Quality 以區域為單位從多個候選各取通過檢查的部分。
- 失敗、取消或被品質檢查擋下時，交易把這次改的檔案還原，Viewer 與部件維持上一版。
- 被擋下（核心 `pipeline.Blocked`，有必要缺陷時不發布）回 `{"status": "BLOCKED", "message": "沒有套用，Viewer 與部件維持上一版：<部件>：<白話缺陷>…", "defects": [...], "candidate": <這次產生的候選圖層路徑或 None>, "affected": [...], "next": ...}`。`defects` 全是 `uncovered`（露出空白）時 `next` 建議「一併更新相鄰部件後再做一次」，其他情況建議換補圖來源或修正後的圖。UI 用 `candidate` 做修復前後比較。
- 還原本身失敗時保留 FAIL 與沒還原的檔案清單，不改成 BLOCKED。

## 網格（Mesh）

| 函式 | 回傳 |
|---|---|
| `mesh_status(workdir)` | 唯讀。`{status: "ok", enabled, target, mode, per_part, triangles, vertices, parts, warnings}`：`triangles`／`vertices` 是實際值；`target`、`mode`、`per_part` 取自 parts.json 的 `mesh`（停用時也有值，預設 2000、`adaptive`、`{}`），介面才有東西可顯示。核心沒有網格功能時 `{status: "unavailable", message, next}` |
| `mesh_preview(workdir)` | `{部件: {vertices: [[x, y]…], triangles: [i…]}}`，原圖像素座標，給預覽畫網格線；停用或核心沒有網格功能時是 `{}` |
| `MESH_RANGE` | `(mesh.MIN_TARGET, mesh.MAX_TARGET)`（目前 100～3,000）：全角色目標面數範圍，直接取核心常數；UI 的面數欄、滑桿與快速選擇（500、1,000、2,000、3,000）都依它 |

## 部件檢視與候選

這幾個函式唯讀、不拿專案鎖。

| 函式 | 回傳 |
|---|---|
| `part_image(workdir, part)` | `(單一部件的 RGBA 圖層, 它在原圖上的左上角 (x, y))`；沒有這個部件的圖層時 `(None, (0, 0))` |
| `part_candidates(workdir, part)` | 自動補圖替這個部件試過的來源：`[{label, ok, reason, raw}]`，依嘗試順序；第一個 `ok` 的是目前採用的。`label` 是白話來源名稱，`raw` 是 metadata 原始紀錄（進階紀錄用） |
| `check_candidate(workdir, part, png)` | `(能不能套用, 原因)`：用核心放人工修補圖的同一個檢查（讀得到、不是全透明、尺寸能定位）；UI 在呼叫 `replace_part` 前先用它 |
| `defects(workdir)` | 上次完整品質檢查（`quality/quality_report.json` 的 `check.defects`）留下的缺陷清單，每項至少有 `part`、`kind`；沒有或讀不到時是 `[]`。UI 據此在部件清單標記問題部件 |
| `explain_defect(d)` | 一個缺陷 → 一句白話（不含類型代號與數值），例如「這個部件裡混進了別的部件的畫面（看起來是頭髮），出現在 Happy 動畫」；說明表是 `DEFECT_TEXT` |

## Viewer

| 函式 | 回傳 |
|---|---|
| `viewer_open(workdir)` | viewer_bridge.open_viewer 的結果＋message。缺 Java／Viewer（BLOCKED）時 `message`「這台電腦缺少可用的 Java 或 Skeleton Viewer，無法開啟 Viewer」、`next` 指向「環境設定」的「下載並安裝 Viewer／Java」，核心的安裝指令留在 `detail` |
| `viewer_close(workdir)` | `{status, message, closed}`。只結束本程式在使用者桌面開的 Viewer；不是本程式啟動的（使用者自己開的）不碰，只清除紀錄 |
| `viewer_status(workdir)` | `{status: "ok", running, pid, last_sync, reload}`（reload：執行中為 `"hot"`，否則 `"none"`）。`running` 只算本程式在使用者桌面開、看得到視窗的 Viewer；隔離桌面上的 Viewer 是 `false` |

## 圖層預覽

- `layer_preview(workdir, hidden=(), highlight=None) -> PIL.Image`（RGBA；hidden 的部件不畫，highlight 的部件以外變半透明）。沒有圖層時回 None。

## 環境與工具

| 函式 | 回傳 |
|---|---|
| `environment(out_root=None)` | `[{name, status, detail, fix}]`（doctor 的檢查＋「輸出位置」可寫入）。也會把使用者設定的工具路徑套用到本行程；UI 啟動後在背景呼叫。`fix` 一律是 Assistant 內可做的操作（不要求開命令列）；缺 Viewer 那一列的 `detail` 換成白話（`APP_DETAIL`，doctor 的原文在講 c2s 指令） |
| `install_viewer(progress=None, cancelled=None)` | 下載官方 Viewer 3.8.99 jar（SHA-256 核對後才落檔）；找不到 Java 時下載釘選的 Temurin 17 JRE |
| `set_tool_paths(java=None, viewer_jar=None)` | 驗證後寫入使用者設定並設 `C2S_JAVA`／`C2S_SKELETON_VIEWER`；檔案不存在時回白話的 FAIL |

下載時沒有網路（連不上、逾時、curl 失敗）一律回白話的 FAIL（`NO_NETWORK`），不當成未預期的錯誤。

設定檔：`%APPDATA%\character-to-spine\assistant.json`（環境變數 `C2S_ASSISTANT_CONFIG` 可改位置）。只存選擇（最近專案、工具路徑、輸出位置、AI 設定、送圖同意、主視窗版面），不存任何 Token 或金鑰。

| 函式 | 回傳 |
|---|---|
| `window_layout()` | 設定檔的 `layout`（主視窗各分隔條兩側的大小）；不是物件時 `{}`。內容由 UI 檢查：`version` 不是 app.py 的 `LAYOUT_VERSION`，或某個分隔條的值不是個數相符的正整數清單，就用預設版面 |
| `save_window_layout(layout)` | 寫入 `layout`。UI 在關閉視窗時存 `{version, splitRoot, splitMain, splitLeft}`；`--selftest`／`--screenshot` 不存 |

## AI 設定、送圖同意、解析快取

| 函式 | 回傳 |
|---|---|
| `provider_settings()` | `{provider: auto/claude/codex, timeout 30～3600 秒, retries 0～5, model}`；設定檔中不合法的值用預設（auto、600、1、""）。`provider` 是 auto 時 `model` 一律是 `""`（自動選擇會輪流用兩家，一家的模型名稱另一家不認得） |
| `save_provider_settings(provider, timeout, retries, model)` | 驗證後寫入；模型名稱只允許英數字與 `. _ - : [ ]`（原樣放進 CLI 參數） |
| `consented(agents)`／`give_consent(agents)` | 使用者是否同意過把圖片交給這些 Agent（送往其雲端服務）；UI 第一次送圖前詢問，不同意就不呼叫任何 Agent |
| `analysis_key(image, provider, model, prompt_version, settings="")` | 快取鍵＝圖片內容 SHA-256＋寬高＋分析設定（使用者補充）＋提示版本＋Provider＋模型＋`PARTS_SCHEMA_VERSION`＋核心版本 |
| `cache_get(key)`／`cache_put(key, doc)` | `<設定目錄>/analysis_cache/<鍵>.json`；只有通過核心驗證的結果會被存入 |

## 給美術看的訊息

| 名稱 | 用途 |
|---|---|
| `plain(text)` | 主畫面的最後一道防線：專案被占用的訊息換成白話；路徑只留檔名；去掉含 `c2s`、`.ps1`、`C2S_` 環境變數、`PID`、`.lock`、Traceback 或原始量測值（`=0.19`、`t=1.08s`）的子句；去掉例外類別名稱；檢查代號換成白話。UI 的主畫面文字都經過它，原文進「進階紀錄」 |
| `explain_checks(checks, parts=())` | 品質檢查中 FAIL／BLOCKED 的項目 → `[{check, status, part, problem, action, text}]`；`text`＝「哪個部位：什麼問題。建議：怎麼做」，建議只指向介面上有的按鈕與滑桿（`CHECK_TEXT`） |
| `part_label(name)` | `arm_l` → `左手臂（arm_l）`；認不出來原樣回傳 |
| `UNEXPECTED`／`UNEXPECTED_NEXT` | 未預期錯誤的白話訊息；技術細節（`detail`）只進「進階紀錄」 |

## Agent（agent.py）

| 函式 | 回傳 |
|---|---|
| `detect(names=AGENTS)` | `{名稱: {installed, available, path, version, detail, models}}`；`available`＝已安裝且以該 CLI 自己的非互動指令確認已登入（`claude auth status`、`codex login status`），只看結束碼與 `loggedIn`，輸出不保存。`models`（能執行時才有）＝`models(名稱)` |
| `models(name)` | 這個 AI 可選的模型名稱（不含「預設」），「AI 設定」的模型下拉選單用。Codex：讀它自己存在本機的模型目錄 `<CODEX_HOME 或 使用者家目錄\.codex>\models_cache.json`（不連網、不啟動模型、不執行指令），讀不到回 `[]`。Claude Code 沒有不花額度就列出模型的指令：回 `CLAUDE_MODELS`（`claude --help` 的 `--model` 說明列出的別名 fable、opus、sonnet） |
| `codex_models(text)` | Codex 模型目錄 JSON（`models_cache.json` 或 `codex debug models` 的輸出，`{"models": [{slug, visibility, priority}]}`）→ `visibility` 是 `list` 的 `slug`，依 `priority` 排序；`hide` 的（Codex 內部用，例如 `codex-auto-review`）與含不合法字元的不列；讀不懂回 `[]` |
| `make_parts(image, workdir=None, hint="", which=None, timeout=600, model=None, retries=0, refresh=False)` | Agent 只讀圖、從標準輸出回 parts.json 內容 → 在暫存資料夾以核心 analyze 驗證 → 本機寫 `<圖片>.parts.json` 並存入解析快取。`which`：None＝自動（依序嘗試可用的）；指定時只用它，失敗不改用另一家。快取命中不呼叫 Agent；`refresh=True`（「重新解析」）略過快取。逾時立即停止、不自動重試。沒有輸出或沒通過驗證＝FAIL，舊檔不動；超出支援範圍時訊息寫出原因。回 `{status, message, next, parts_file, workdir, agent, agent_calls（含失敗重試）, cache: hit/miss, detail（給進階紀錄）}` |
| `adjust_motion(workdir, text, which=None, timeout=300, motion=None)` | `motion`＝介面選取的動畫，需求沒點名其他動畫時只改它。請 Agent 把描述換成參數，不寫檔；`{status, message, changes（[{motion, name, value（夾在範圍內）}]）, updates, agent, agent_calls}`。也接受 `model`、`retries`。之後由 UI 呼叫 `apply_params(changes=updates)` |

提示（含使用者輸入與圖片路徑）一律從 stdin 送入：`claude -p …`、`codex exec … -`；兩個 Agent 都沒有寫入權限：Claude 拒絕 Bash／Edit／Write／NotebookEdit；Codex `--sandbox read-only`、圖片以 `-i` 附件交給它。每次呼叫都在新的暫存資料夾執行：`make_parts` 只放進這張圖的複本（提示裡的路徑換成複本），Claude 只能 `Read(./**)`（只給 `Read` 實測讀得到整顆硬碟）；`adjust_motion` 的資料夾是空的，Claude 連 Read 都拒絕。送圖前檢查同意：沒同意過的 Agent 不送（自動選擇時跳過它，全部沒同意回 BLOCKED 並說明）。argv 只有必要的參數（`-C`、`-i <圖片>`、`--model`／`-m`），子行程不開命令列視窗（`CREATE_NO_WINDOW`）。路徑含 `& | < > ^ % "` 或換行時直接回 FAIL，請使用者把圖片移到名稱單純的資料夾（npm 安裝的 `.cmd` 會經過 cmd.exe）。

## 已知限制

- Codex 在 Windows 沙盒內啟動的程式，使用者桌面看不到；Assistant 內的 Skeleton Viewer 一律由 Assistant 自己開（`viewer_open`），不要交給 Agent 開。
- 驗收參數 `--selftest <工作目錄> --out <資料夾>`（app.py）：以 UI 的同一條路徑跑 開啟→開 Viewer→Happy 幅度 130%→按「版本還原」→匯出，結果寫 `<out>/selftest.json` 後結束（結束碼 0＝全部通過）。
- 介面上沒有「尚未開放」的控制項（v1.5.2_v2）：「版本還原」`btnRestore` 與「還原上一版網格」`btnMeshRestore` 呼叫 `restore`；「重新補圖」`btnRepair` 依補圖來源 `comboSource` 呼叫 `repair_part`（本機）或選 PNG 經 `check_candidate` 成為候選，「套用這個候選」再呼叫 `replace_part`（人工替換）。原本的「局部補圖」按鈕與人工替換重複，已移除。APP 不接 Codex 產圖，要用時改由 Skill 的 `c2s imagegen`。
