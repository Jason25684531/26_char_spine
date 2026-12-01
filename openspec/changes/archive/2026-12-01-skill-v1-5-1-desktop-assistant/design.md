# Design：v1.5.0 收尾與 v1.5.1 Assistant

## Context

- 核心是純 Python 函式（`pipeline.run`、`build_animations`、`expose`、`export`、`viewer_bridge.open_viewer／sync／close／validate`、`doctor`），CLI 只是分派。UI 可以直接 import 這些函式。
- 動畫調整的唯一入口是 `parts.json` 的 `motion_overrides`，改完要重跑 `animate → expose → export → viewer sync`。
- 角色分析（產生 `parts.json`）需要看圖的 Agent，Python 自己做不到。
- Viewer 是外部行程，以檔案修改時間熱更新；同一工作目錄已有同步鎖。

## Goals / Non-Goals

**Goals**：v1.5.0 以單一 commit 的完整證據升正式版；美術不碰命令列就能生成、預覽、調整、還原、匯出；安裝包不依賴開發機路徑。

**Non-Goals**：重寫核心演算法、內嵌 Viewer、4.x、Mesh／IK、多人同時編輯同一專案。

## Decisions

### D1｜Phase A 與 Phase B 用同一條分支、兩個工作樹

Phase A 的修正與清理先 commit，接著 `git worktree add` 一份固定在該 commit 的工作樹，回歸、逐格比對、v1.5.0 打包、Clean Install 都在那裡跑。主工作樹同時進行 Assistant 開發（只新增檔案），兩邊不互相污染測試結果。放棄的做法：兩條分支來回切換（共用工作樹時測試會讀到別人改到一半的檔）。

### D2｜Viewer 同步修正都在既有 `viewer_bridge`

- 舊貼圖頁：刪除前複製進這次的 history 資料夾；還原時把該版的全部貼圖頁一起放回。
- 檔名：只認 `character.png` 與 `character<數字>.png`。
- `JAVA_TOOL_OPTIONS`：路徑加引號；另加測試以含空白的路徑實際啟動 `java -XshowSettings:properties` 確認 `user.home` 正確（有 Java 時）。
- history：發佈成功後只留最近 20 份（`.restored`、`.before-restore` 一起算）。
- `c2s export`：改為先寫貼圖頁與 Atlas、最後寫 JSON，與 sync 的順序一致。

### D3｜Assistant 的資料形狀

```
Project   = 工作目錄（既有的 c2s workdir）＋圖片路徑；最近專案清單存在 %APPDATA%\character-to-spine\assistant.json（只存路徑與時間）
Params    = {motion: {energy, hair, body, speed}}  ←→ parts.json 的 motion_overrides（單一事實來源，不另存一份）
Job       = {kind: generate|animate|part|check|export|restore, stage, progress, status, error, log[]}
Stage     = analyze → prepare → rig → animate → expose → export → validate（由工作目錄內的產物判斷是否完成）
```

`service.py` 是 UI 與核心之間唯一的一層：每個操作一個函式，輸入工作目錄與參數、輸出 dict（狀態、訊息、下一步）。不含 Qt，CLI 測試可直接呼叫。UI（`app.py`）只做版面、訊號與背景執行緒。兩個檔案為主，不再往下切層。

### D4｜只重跑必要階段

| 使用者動作 | 重跑 |
|---|---|
| 改滑桿（幅度、頭髮、身體、速度） | 寫 `motion_overrides` → animate → expose → export → viewer sync |
| 局部補圖（換一個部件的 PNG） | prepare `--replace` 該部件 → expose → export → viewer sync |
| 一鍵生成 | 整個 `pipeline.run(resume=True, viewer=True)` |
| 品質檢查 | validate ＋ viewer validate，不改檔 |
| 版本還原 | `viewer_bridge.sync(restore=True)`，並把 `parts.json` 的參數回到該版 |

滑桿放開後 400 ms 才送出一次工作；工作進行中再調整只保留最後一次。幅度或速度改變一律重算 exposure（已含在上表）。

### D5｜背景工作與取消

一個專案同時只跑一個 Job（`QThread` ＋ 訊號）。核心函式不可中斷，取消的語意是「這個階段跑完就停，不進下一階段」；發佈由 `viewer_bridge` 的 staging 保證失敗或取消時上一版仍完整。專案層另有檔案鎖，避免 UI 與 CLI 同時改同一工作目錄。

### D6｜Agent Adapter

`agent.py`：`detect()` 找 `claude`、`codex` 並用各自的版本／登入狀態指令確認可用；`make_parts(image, workdir, hint)` 以非互動模式（`claude -p`、`codex exec`）在工作目錄執行一段固定的提示：依已安裝 Skill 的 `references/parts-format.md` 為這張圖寫出 `<圖片>.parts.json`，只允許讀圖與寫這一個檔。完成後由核心的 `analyze` 驗證格式；不合格回報錯誤，不重試超過一次。Assistant 不讀取也不保存任何 Token。使用者輸入的動態描述（例如「活潑開心，頭髮自然擺動」）只當成提示文字傳給 Agent，由它換成 `motion_overrides`。

### D7｜打包

- `packaging/assistant.spec`：PyInstaller onedir，入口 `character_to_spine_assistant.__main__`，帶上核心套件資料（取樣器 jar、Skill 的 references）。不含 Viewer jar、Java、See-through、MI-GAN。
- `packaging/assistant.iss`：Inno Setup，預設裝到使用者目錄（不需管理員）、可改路徑、建立開始功能表捷徑；解除安裝只刪程式目錄。
- 首次啟動跑 `doctor`，缺 Viewer 或 Java 時在 UI 內提供「下載並安裝」按鈕（Python 內以同樣的網址與 SHA-256 下載到 `%LOCALAPPDATA%\character-to-spine\`），也可指定既有路徑（寫入使用者設定，轉成 `C2S_JAVA`／`C2S_SKELETON_VIEWER`）。
- Inno Setup 裝不起來時改交付 Portable ZIP 並把 Setup.exe 標為 BLOCKED。

### D8｜UI 驗收的證據

`scripts/release/assistant_evidence.py` 以 Qt 測試介面實際驅動視窗（載入既有角色、調滑桿、等工作完成、還原），每步用 `QWidget.grab()` 存真實畫面，並以既有的 PrintWindow 擷取 Viewer。這些是程式真的跑過的畫面，不是 mock。

### D9｜死碼清理的規則

刪除前必須在全樹（`src`、`tests`、`scripts`、`skills`、`docs`、`pyproject.toml`、字串引用）grep 不到使用者；刪除後跑相關測試。拿不準的不刪，列入報告。

## Risks / Trade-offs

- [2 小時內做不完全部驗收] → 先確保可安裝、可執行、有真實證據的最小完整流程；其餘如實標 NOT_TESTED，交付 RC。
- [PyInstaller 漏掉 OpenCV／numpy 的動態庫或核心的資料檔] → 以打包後的 exe 在不含原始碼的資料夾實跑一次既有角色的開啟與同步。
- [headless Agent 產生的 `parts.json` 品質不穩] → 由 `analyze` 驗證；不合格時 UI 顯示原因與「改用既有 parts.json」的路。
- [同一台機器同時跑回歸、Viewer 擷取、打包會很慢] → 回歸在獨立工作樹先跑，Viewer 擷取排在回歸之後。
- [`speed` 改變時間軸影響露出範圍] → 一律重算 exposure；速度範圍限制在 0.5～2.0。

## Migration Plan

1. 開分支、裝工具、寫提案（本檔）。
2. Phase A 修正＋清理 → commit → 工作樹內跑完整回歸、比對、Viewer 證據、打包、Clean Install → Gate → 正式版或 RC。
3. Phase B：`service.py`、`agent.py`、`app.py` → 測試 → 打包 → UI 與 Viewer 證據 → Clean Install → 文件與 PDF。
4. `/openspec-verify-change`、`/ponytail:ponytail-review`，修必要項目，最終打包到 `output/v1.5.1/`。

回復方式：全部是新分支上的本機 commit；v1.5.0 RC 安裝包另存備份。

## Open Questions

- Codex 的非互動模式在本機是否已登入可用（實測決定，不可用記 BLOCKED）。
- Inno Setup 能否以使用者層級靜默安裝（實測決定，見 D7 備案）。
