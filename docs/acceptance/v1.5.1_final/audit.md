# v1.5.1 全庫品質稽核（RC → 正式版前）

- 稽核對象：`feat/v1-5-1-full-optimization`，HEAD `0ef6b91`
- 方法：ponytail-audit（先畫地圖，再找問題；每項都有具體情境；說某段程式沒人用之前先全樹搜尋）
- 範圍：`src/character_to_spine`、`src/character_to_spine_assistant`、`scripts/`、`skills/character-to-spine`、`packaging/`、`tools/`；`tests/` 只用來判斷「有沒有測試」
- 只讀：沒有修改、刪除任何原始碼。為了證明第 1、3、4 項，在暫存資料夾跑了三個小程式（不在 repo 內）。

## 這個 repo 做什麼

把一張 2D 角色圖拆成透明圖層、補上被遮住的部分、綁骨架、做 Idle／Happy／Walk／Shake 動畫，輸出 Spine 3.8.99 JSON＋Atlas，並在官方 Skeleton Viewer 顯示。入口有三個：命令列 `c2s`、桌面版 Assistant（PySide6），以及 Claude Code／Codex 透過 Skill 呼叫 `c2s`。

假設的負載：一位美術、一台 Windows 電腦；但命令列、Assistant、Agent 可能**同時**操作同一個角色（同一個工作目錄，或同一張圖旁邊的 `<圖名>.overrides/`）。跨行程同時寫入是本次判斷「會不會壞」的標準。

已知、已追蹤、本報告不再重列：CLI 與 Assistant 沒有共用專案鎖（Assistant 用 `.assistant.lock`）；`prepare --replace` 一個部件會改到其他部件的露出圈；同步 29～79 秒，主要花在重算露出範圍；兩個 `_times` 不要合併（合併會改變品質檢查的 FPS）。

---

## 必須修正

1. **Assistant 說「已還原到操作前」，但替換的部件圖其實還在，下次生成會把它帶回來** (`src/character_to_spine_assistant/service.py:101-124`、`service.py:512-519`、`service.py:538-559`；寫入點 `src/character_to_spine/image_processor.py:599-608`；位置規則 `src/character_to_spine/gen_repair.py:39-44`)
   - **這是什麼：** 「局部補圖」（`replace_part`）先拍下工作目錄的快照，失敗就把工作目錄放回快照；「還原」也只放回工作目錄的檔案。
   - **問題：** 人工修補圖存在 `<圖名>.overrides/`，它在**圖片旁邊**，不在工作目錄裡（`overrides_dir` 只有 parts.json 的來源就在工作目錄時才放進工作目錄；Assistant 的專案來源都是圖片旁的 `<圖名>.parts.json`）。快照與還原都碰不到它。實測（暫存資料夾的測試）：把工作目錄的 parts.json 來源指向圖片旁、讓 export 失敗，`replace_part` 回 FAIL「已還原到操作前」，但 `img/synth_a.overrides/arm_l.png` 仍是新圖；原本的修補圖只剩一份 `.png.bak`（再替換一次就被蓋掉）。成功替換後按「還原」也一樣：圖層回去了，overrides 沒回去，下一次「一鍵生成」或 `c2s run --resume` 時 prepare 的指紋（`pipeline.py:86`）看到 overrides 變了，重做 prepare，把美術剛撤回的圖又用回去。
   - **為什麼測試沒抓到：** `tests/conftest.py:51-55` 把複本的 `source` 指向工作目錄自己，overrides 因此落在工作目錄內，正好避開這個情況。
   - **修法：** 快照與還原多涵蓋一個資料夾。在 `_snapshot`／`_rollback`／`_keep_workdir` 用 `overrides_dir(wd, load_json(wd / "parts.json"))` 把那個資料夾的檔案也加入（快照本來就以絕對路徑當 key，`_rollback` 的「刪除新檔」迴圈多走一個根目錄即可）。補一個測試：把 `source` 指向工作目錄外，`replace_part` 失敗後 overrides 不變。
   - **如果不修：** 美術看到「已還原」，但被拒絕的圖會在下一次生成時回來，原本的手繪修補圖可能只剩一份備份或被蓋掉。

## 應該修正

2. **Agent 的補圖紀錄指令沒有拿鎖，和正在跑的 prepare 互相蓋掉 `provenance.json`** (`src/character_to_spine/gen_repair.py:59-65`、`gen_repair.py:95-98`、`gen_repair.py:107-131`；`src/character_to_spine/cli.py:133-140`、`cli.py:143-145`；對照 `image_processor.py:472`、`image_processor.py:501`、`image_processor.py:608`)
   - **這是什麼：** `provenance.json` 記錄雲端生圖的許可、每個部件試了幾次、哪一次通過。`prepare` 會先拿 `<圖名>.overrides.lock` 再讀寫它。
   - **問題：** `c2s consent`、`c2s prepare --begin／--unavailable／--reopen／--rollback`、`c2s review` 直接呼叫 `gen_repair` 的函式，各自「讀整份 → 改 → 寫整份」，沒有拿同一把鎖。情境：Assistant 正在一鍵生成（prepare 在第 501 行讀進 provenance，See-through 補圖要跑好幾分鐘），這時 Agent 跑 `c2s consent`；prepare 最後用它手上的舊內容寫回，許可就不見了，Agent 下一步 `--begin` 被拒絕。反過來，`--begin` 登記的那一次嘗試被蓋掉，次數上限（`MAX_ATTEMPTS`）就算少了一次。這是從程式推論的，沒有實際跑兩個行程重現。
   - **修法：** 把 `image_processor.prepare` 第 471-472 行的鎖抽成 `gen_repair` 裡的一個 `with` 區塊，`_open` 系列（consent、begin、unavailable、reopen、rollback、review）全部包進去；prepare 改用同一個。約 10 行，不新增任何檔案。
   - **如果不修：** 同時操作同一個角色時，許可或嘗試次數偶爾消失，Agent 會卡在「尚未取得許可」或多試一次雲端生圖。

3. **跨行程鎖把「剛建立、還沒寫入 PID」的鎖檔當成廢棄鎖接手，兩邊同時拿到鎖** (`src/character_to_spine/__init__.py:49-62`)
   - **這是什麼：** `exclusive()` 是全專案唯一的跨行程鎖（Viewer 同步、See-through 快取、overrides、Assistant 專案鎖都用它）。它用 `O_EXCL` 建檔，再寫入自己的 PID；別人看到鎖檔就讀 PID，程序已結束就刪掉接手。
   - **問題：** 建檔與寫 PID 是兩步。第二個行程剛好在中間讀到空檔，PID 當成 0，`_alive(0)` 回 False，於是刪掉對方的鎖、自己也拿到鎖。實測：先放一個空的鎖檔，`exclusive()` 立刻取得鎖。另外兩個行程同時接手同一個真正的廢棄鎖時，後刪的那個會刪掉先到者剛建的新鎖。PID 被 Windows 重用時，廢棄鎖則永遠不會被接手。
   - **修法：** 改用標準函式庫的檔案鎖：開檔後 `msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)`（非 Windows 用 `fcntl.flock`）。程序結束時作業系統自動放鎖，「讀 PID、判斷存活、刪檔接手」整段可以刪掉，三個問題一起消失。鎖檔留在磁碟上無妨（快照已排除 `.assistant.lock`、`.viewer.lock`）。補一個測試：持有中的鎖，第二次取得要失敗。
   - **如果不修：** 機率很低，但一旦撞到，兩個行程同時發佈 Viewer 或同時寫 overrides，結果無法預期。

4. **安裝版 Assistant 每呼叫一個外部程式就跳出一個黑色命令列視窗；關掉它會中斷工作** (`src/character_to_spine_assistant/agent.py:41`、`agent.py:83`；`src/character_to_spine/spine38_runtime.py:48`、`spine38_runtime.py:91`；`src/character_to_spine/seethrough.py:90`、`seethrough.py:113`、`seethrough.py:423`；`src/character_to_spine/inpaint.py:50`；`src/character_to_spine/viewer_bridge.py:354`；`src/character_to_spine/doctor.py:14`；`packaging/assistant.spec:37`)
   - **這是什麼：** 打包時 `console=False`，Assistant 本身沒有命令列視窗。它會呼叫 `claude`／`codex`（`.cmd`）、`java`（Spine 3.8 取樣器、`-version`）、`nvidia-smi`、`git`、See-through 與本機補圖的 Python、`taskkill`。
   - **問題：** 沒有命令列視窗的程式啟動命令列程式時，Windows 會替子程式開一個新的、看得見的命令列視窗。實測（用 `pythonw` 當父程式）：預設會開出可見視窗；加 `CREATE_NO_WINDOW` 就沒有。最明顯的是「Agent 產生 parts.json」：`claude -p` 最多跑 10 分鐘，期間一直有個黑窗；美術把它關掉，Agent 就被中斷，Assistant 回報失敗。每次同步也會閃一下 `java` 視窗。目前只有 `service.py:685` 與 `app.py:1149` 有加旗標。
   - **修法：** 最少的改法是在 `packaging/launch.py` 開頭替 Assistant 配一個隱藏的命令列（`AllocConsole()` 後 `ShowWindow(GetConsoleWindow(), 0)`，約 3 行），所有子程式繼承它，不會再開新視窗；只影響安裝版，命令列與測試不變。另一種是在上面約 10 個呼叫點各加 `creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)`。
   - **如果不修：** 美術會看到一堆閃動的黑窗，誤關就中斷工作。

5. **沒選輸出位置時，新專案建在「Assistant 啟動時的目前資料夾」底下，這個位置不固定** (`src/character_to_spine_assistant/service.py:267`、`src/character_to_spine/pipeline.py:21-32`、`service.py:663`、`src/character_to_spine_assistant/app.py:1043`、`packaging/assistant.iss:47-48`)
   - **這是什麼：** `out_root` 沒設定時，`new_project` 用 `pipeline.resolve_workdir`，也就是 `Path("output").resolve()`，同時寫 `output/.current`。
   - **問題：** 安裝程式建立的捷徑沒有指定「開始位置」（`[Icons]` 沒有 `WorkingDir`），目前資料夾由 Windows 決定，可能是安裝目錄 `%LOCALAPPDATA%\Programs\Character-to-Spine Assistant`，也可能是不能寫的系統資料夾。前者讓美術的作品混在程式資料夾裡（使用手冊第 28 行只寫「建在 `output\<圖檔名>`」）；後者「環境設定」的「輸出位置」會變 FAIL。這一項是推論，沒有在安裝版上實際確認目前資料夾。
   - **修法：** `service.out_root()` 沒設定時回傳固定的預設值，例如 `Path.home() / "Character-to-Spine"`，`new_project` 與 `environment()` 都用它；一處改動。
   - **如果不修：** 專案位置因啟動方式而不同，美術可能找不到自己的成品，或第一次使用就看到「輸出位置 FAIL」。

6. **圖片超出支援範圍時，「Agent 產生 parts.json」顯示「缺少必要部件：」後面是空的** (`src/character_to_spine_assistant/agent.py:122-125`)
   - **這是什麼：** Agent 寫完 parts.json 後用 `analyze` 檢查，沒通過就組一段原因給美術看。
   - **問題：** Agent 正確宣告 `unsupported`（例如四足動物）時，`analyze` 回 `parts_errors=[]`、沒有 `missing_required`（`analyzer.py:328`）。`[...] or [...]` 的第一個 list 永遠有一個元素，後面的 `a.get("reason")` 永遠用不到，訊息變成「parts.json 驗證失敗：缺少必要部件：」，真正原因不見了，而且把合法的宣告說成失敗。
   - **修法：** 先判斷 `a["status"] == "unsupported"`，回傳「這張圖超出支援範圍：{a['reason']}」（與 `service.generate` 第 445-446 行的訊息一致）。
   - **如果不修：** 美術看到看不懂的錯誤，以為是 Agent 出錯而一直重試。

7. **Codex 可以寫入整個圖片所在資料夾，只靠提示要求它「只寫一個檔」** (`src/character_to_spine_assistant/agent.py:72-73`；v1.5.1 ponytail_review #10，仍未處理)
   - **這是什麼：** Claude 用 `Edit(<那一個檔>)` 規則限制寫入；Codex 沒有單檔規則，用 `--sandbox workspace-write -C <圖片資料夾>`。
   - **問題：** 圖片資料夾裡有 `<圖名>.overrides/`（美術的手繪修補圖，不可重建）和其他角色的 parts.json。Codex 誤操作，或圖片裡的文字誘導它，就能改或刪這些檔。
   - **修法：** 給 Codex 一個只放圖片複本的暫存資料夾當 `-C`，結束後只把 `<圖名>.parts.json` 複製回圖片旁（約 6 行）；Claude 的路徑不變。
   - **如果不修：** 手繪修補圖的安全只靠模型聽話。

8. **安裝版裡有一段沒有任何人呼叫的自我測試** (`src/character_to_spine_assistant/app.py:1110-1214`，加上 `app.py:1220-1221`、`app.py:1241-1245`)
   - **這是什麼：** `--selftest <工作目錄> --out <資料夾>` 會在 UI 裡跑「開啟 → Viewer → 調幅度 → 還原 → 匯出」，還會呼叫 PowerShell 查父行程。
   - **問題：** 全樹搜尋 `selftest`：只有 app.py 本身、`API.md:81`、openspec 的 tasks.md 和舊的 review 文件。沒有腳本、測試或打包流程用它；真實視窗驗收已改由 `scripts/release/assistant_evidence.py` 直接操作 UI。約 115 行隨安裝版出貨。
   - **修法：** 刪掉 `selftest()`、`--selftest`／`--out` 參數與 `API.md:81`。保留 `--screenshot`（`tests/test_assistant_app.py:238` 在用）與 `automated` 旗標。
   - **如果不修：** 每次改 UI 都要顧到一段沒人跑的程式。

9. **Spine 編輯器橋接在唯一的目標機器上跑不起來，卻佔了核心約 275 行** (`src/character_to_spine/spine_bridge.py` 全檔 183 行；`spine_exporter.py:18-19`、`spine_exporter.py:161-213`、`spine_exporter.py:230`；`doctor.py:114-124`；`cli.py:79`、`cli.py:84`、`cli.py:90-95`、`cli.py:107`、`cli.py:165-172`)
   - **這是什麼：** `c2s spine import/open/sync` 與 `--spine-exe`：用完整版 Spine 的命令列把 JSON 匯入成 `.spine` 專案。
   - **問題：** README 與 SKILL.md 都寫「本機只有試用版，這一項是 BLOCKED」；這條路從未在真機上跑通過。它還和 Viewer 共用 `spine/history/`：`c2s spine sync` 寫的版本資料夾會被算進 Viewer 的 20 份上限（`viewer_bridge.py:185-187`）。每次 export 都會順便偵測 Spine（讀登錄檔）。v1.5.0 cleanup 時負責人「指定保留」（`docs/acceptance/v1.5.0/cleanup.md:30`）。
   - **修法：** 這是產品決定，不是技術問題。如果正式版不承諾 `.spine` 專案，就整組刪除（含 `tests/test_spine_bridge.py` 219 行、`skills/.../references/user-requests.md:10-12`、SKILL.md 第 28、43 行的相關句子），交付維持 JSON＋Atlas＋圖片。
   - **如果不修：** 保留一條沒人能驗證的功能，以及它和 Viewer 共用資料夾的互動。

10. **`--spine-version` 穿過四層、`--format` 只有一個選項** (`src/character_to_spine/cli.py:77`、`cli.py:78`、`cli.py:83`、`cli.py:106`；`pipeline.py:73`、`pipeline.py:88`；`quality.py:394`、`quality.py:488`；`spine_exporter.py:28-30`；v1.5.0_final audit #5，仍未處理)
    - **這是什麼：** 輸出版本參數，從 CLI 傳到 pipeline、refine、export。
    - **問題：** 唯一接受的值是 3.8.x，而且輸出永遠寫成 3.8 格式；`--format` 只允許 `spine`，`_dispatch` 從來不讀 `a.format`（只有 `tests/test_cli.py:23` 傳它）。
    - **修法：** 刪掉 `--format`；`--spine-version` 改成 exporter 內的常數。注意 SKILL.md 第 28 行提到 `--spine-version`，要一起改，避免 Agent 傳了不存在的參數。約 15 行。
    - **如果不修：** 讀程式的人以為可以輸出其他版本。

11. **`scripts/dev/` 有 8 支一次性研究腳本，沒有任何程式或測試呼叫** (`scripts/dev/` 下的 `export_generalization_docs.py`、`manual_compare.py`、`own_color_fill.py`、`repair_sources.py`、`review_sheets.py`、`showcase.py`、`version_gallery.py`、`video_motion.py`，合計 786 行)
    - **這是什麼：** 為 v1.4.0／v1.4.1 產生證據圖表與比較報告的工具。
    - **問題：** 全樹搜尋檔名（含 src、tests、scripts、skills、packaging、pyproject）：零個程式參照，只出現在舊的驗收文件與 `docs/AGENT_STATE.md:13`、`:24`、`:74` 的「重產證據」清單。匯入的符號目前都還存在（已檢查），所以它們沒有壞，只是沒有人跑。
    - **修法：** 負責人決定是否還要重產 v1.4.x 的證據。不需要就刪除並更新 AGENT_STATE；需要就保留（v1.5.0 cleanup 的決定是保留）。
    - **如果不修：** 每次改核心的函式名稱都可能悄悄弄壞它們，而沒有測試會告訴你。

## 可以更好

12. **export 直接改寫 Viewer 正在監看的檔案，Atlas 比 JSON 先換、修改時間是新的** (`src/character_to_spine/spine_exporter.py:223-228`) — 推論，未實測
    - **這是什麼：** Viewer 每 0.25 秒檢查 JSON 與 Atlas 的修改時間。`viewer_bridge` 為此刻意讓 Atlas 沿用舊時間、最後才換 JSON（`viewer_bridge.py:237-239`）。
    - **問題：** 「套用參數」的 export 階段先刪 `spine/images`、重寫 Atlas，再寫 JSON。Viewer 若剛好在中間檢查，就會讀到新 Atlas 配舊 JSON，閃一下或報缺 region，下一次輪詢才恢復。
    - **修法：** export 寫完 Atlas 後也沿用舊的修改時間（兩行 `os.utime`，與 `viewer_bridge.py:237-239` 相同）。

13. **`providers` 套件是只有兩個固定 key 的登錄表** (`src/character_to_spine/providers/__init__.py:1-18`)
    - **問題：** 所有呼叫者都寫死 `REPAIR_PROVIDERS["opencv"]` 或 `["inpaint"]`（`exposure.py:122`、`exposure.py:293`、`image_processor.py:342`、`:426`、`:551`），沒有人用名稱動態選。
    - **修法：** `opencv_repair` 搬進 `image_processor.py`，`exposure` 直接呼叫 `inpaint.repair`，刪掉 `providers/`。約 -10 行、少一個模組。

14. **找 See-through 與本機補圖環境的兩個小函式各寫一份** (`src/character_to_spine/inpaint.py:22-30`、`src/character_to_spine/seethrough.py:79-85`；v1.5.0_final audit #6，仍未處理)
    - **修法：** 保留一份 `python_exe(h)`，`home()` 改成 `doctor.shared_runtime().parent / name` 加環境變數覆寫。`skills/.../scripts/c2s.py:18-20` 的副本必須保留（它只能用標準函式庫、不能匯入 c2s）。約 -6 行。

15. **設定檔 `recent` 不是 list 時，開專案會丟例外** (`src/character_to_spine_assistant/service.py:190-192`；v1.5.1 ponytail_review #14，仍未處理)
    - **問題：** `isinstance(rows, list)` 放在 list comprehension 的條件裡，`rows` 是數字時 `for r in rows` 先丟 `TypeError`。`can_run → _image → recent()` 沒有包 `_safe`，UI 每次更新按鈕狀態都會呼叫。
    - **修法：** 先 `if not isinstance(rows, list): return []`。

16. **`_parse` 用貪婪的 `\{.*\}` 取 JSON** (`src/character_to_spine_assistant/agent.py:131`；v1.5.1 ponytail_review #17，仍未處理)
    - **問題：** Agent 在 JSON 之後又寫了一段含大括號的說明，就解析失敗。
    - **修法：** `json.JSONDecoder().raw_decode(text, text.index("{"))`，一樣短。

17. **零碎的死碼** (`src/character_to_spine/viewer_bridge.py:26`、`src/character_to_spine/image_processor.py:14`)
    - `PUBLISHED` 常數：全樹只有定義那一行。直接刪。
    - `image_processor` 第 14 行註明「沿用舊的匯入位置」的 `grant_consent` 轉出口：只剩 `cli.py:13` 與三個測試從這裡匯入。改成從 `gen_repair` 匯入後刪掉這個名字（`load_provenance`、`overrides_dir` 本檔自己有用，保留）。

另有 3 項更小的沒有列入：`assistant_history.json` 的 `by_history` 只增不減（每筆很小）、`agent.py:27` 續行中夾了一大段空白、`skills/character-to-spine/SKILL.md:5` 的 `metadata.version` 仍是 `"1.5.0"`（README 版本列也是 1.5.0）。

---

`Verdict:` 先修第 1 項（還原說謊、美術的修補圖會回來），再修第 2、3 項（跨行程寫入，正好是這次假設的負載），第 4 項是安裝版最容易被美術看到的問題。

`Lean: 約 -1,200 行（核心約 -415：自我測試 115、Spine 橋接 275、參數與零碎 25；scripts/dev 786；另有測試 -219），-0 個依賴。` 其中 Spine 橋接與 scripts/dev 需要負責人拍板。

`Not checked:`
- 影像演算法本身的正確性：`exposure.py`、`quality.py`、`ownership.py`、`seethrough.py` 的分解與判定、`fusion.py`、`refine_mask.py`、`animation_builder.py` 的動作數值，只看了結構與檔案寫入，沒有逐行驗證數學。
- `app.py` 的 UI 版面與文字（約 1,000 行）只讀了工作排程、取消、關窗與滑桿送出的部分。
- `scripts/release/*.py` 只檢查了是否被引用與匯入是否還存在，沒有逐行審查。
- 沒有建置或執行安裝版（第 4 項用 `pythonw` 模擬父程式；第 5 項的目前資料夾是推論）。
- 沒有跑全套測試；只跑了第 1 項的重現測試（暫存資料夾，56 秒，失敗如預期）。
- `install.ps1` 只看了下載核對與解除安裝的刪除範圍。

---

## 附錄 A：模組依賴圖

產生方式：以 `ast` 解析兩個套件每個 `.py` 的 `import`／`from … import`（含函式內的延遲匯入），只列套件內部的依賴。`c2s` 代表 `character_to_spine`。

### character_to_spine

| 模組 | 匯入 |
|---|---|
| `c2s`（`__init__`） | （無） |
| `analyzer` | c2s, animation_builder*, image_processor*, ownership*, rig_builder*, seethrough* |
| `animation_builder` | c2s, preview* |
| `atlas` | （無） |
| `cleanliness` | （無） |
| `cli` | c2s, analyzer, animation_builder, doctor, exposure, gen_repair, image_processor, pipeline, preview, quality, rig_builder, spine_bridge, spine_exporter, validator, viewer_bridge* |
| `doctor` | inpaint*, seethrough*, spine38_runtime*, spine_bridge |
| `exposure` | c2s, analyzer*, animation_builder, cleanliness, fusion, gen_repair, image_processor*, inpaint, preview, providers, reference, spine_exporter |
| `fusion` | （無） |
| `gen_repair` | c2s, fusion |
| `image_processor` | c2s, analyzer, cleanliness, exposure*, gen_repair, manual_kit*, ownership, providers, reference*, refine_mask, rig_builder, seethrough* |
| `inpaint` | c2s |
| `manual_kit` | exposure*, gen_repair* |
| `material` | （無） |
| `ownership` | c2s, material |
| `pipeline` | c2s, analyzer, animation_builder, exposure, image_processor, preview, quality, report, rig_builder, spine_exporter, validator, viewer_bridge* |
| `preview` | c2s, animation_builder |
| `providers` | inpaint |
| `quality` | c2s, animation_builder, exposure, image_processor, preview, rig_builder, spine_exporter |
| `reference` | c2s, fusion |
| `refine_mask` | analyzer |
| `report` | c2s, animation_builder, image_processor, preview, quality |
| `rig_builder` | c2s |
| `seethrough` | c2s |
| `spine38_runtime` | doctor* |
| `spine_bridge` | c2s, spine_exporter* |
| `spine_exporter` | c2s, atlas, preview, spine_bridge |
| `validator` | c2s, animation_builder, cleanliness, exposure, gen_repair, image_processor, preview*, rig_builder |
| `viewer_bridge` | c2s, atlas, doctor*, spine38_runtime, spine_exporter* |

`*`＝至少有一處是函式內的延遲匯入。

### character_to_spine_assistant

| 模組 | 匯入 |
|---|---|
| `__init__` | （無） |
| `__main__` | app |
| `app` | agent, service |
| `agent` | c2s, c2s.analyzer, service |
| `service` | c2s（C2SError、NeedsInput、exclusive、load_json、save_json、pipeline、seethrough、spine38_runtime、viewer_bridge）, animation_builder, doctor, exposure, image_processor, spine_exporter, validator |

Assistant 不被核心匯入（單向）。沒有任何模組匯入的入口：`cli`（由 `pyproject.toml` 的 `c2s = character_to_spine.cli:main` 與 `skills/.../scripts/c2s.py` 以 `-m` 呼叫）、`character_to_spine_assistant.__main__`（由 `packaging/launch.py` 匯入 `app.main`）。

### 循環（全部靠函式內延遲匯入避開，目前不會在載入時出錯）

- `analyzer → image_processor → analyzer`
- `analyzer → image_processor → exposure → analyzer`
- `analyzer → image_processor → manual_kit → exposure → analyzer`
- `analyzer → image_processor → refine_mask → analyzer`
- `exposure → image_processor → exposure`
- `exposure → image_processor → manual_kit → exposure`
- `animation_builder → preview → animation_builder`（`animation_builder.py:319` 延遲匯入 `preview._sample`）
- `doctor → spine38_runtime → doctor`（`shared_runtime`）
- `spine_bridge → spine_exporter → spine_bridge`（`TRIAL_NOTE`、`_run`；刪掉第 9 項的橋接就消失）

主要的結是 `image_processor ⇄ exposure`：`exposure` 從 `image_processor` 拿私有的 `_repair_risk`、`write_reports` 與門檻常數，`image_processor` 從 `exposure` 拿 `describe_sources`、`SOURCE_LABELS`。本次不建議為了解循環而搬程式（沒有造成錯誤）。

---

## 附錄 B：可刪除候選

搜尋範圍（除非另註）：`src scripts skills tests packaging tools pyproject.toml`，排除 `__pycache__`。符號掃描用 `ast` 列出 src／scripts／skills 每個頂層函式、類別、方法與大寫常數，再用「前後不是英數字或底線」的正規式全樹搜尋；結果只有 `viewer_bridge.PUBLISHED` 一個真正沒人用（另兩個 `dragEnterEvent`、`dropEvent` 是 Qt 的覆寫，由框架呼叫）。字串與動態參照另外檢查了：`getattr(viewer_bridge, …)`（`cli.py:177`，對應 open／sync／validate／close）、`pyproject.toml` 的 console 進入點（只有 `c2s`）、`assistant.spec` 的 `collect_submodules`（整包收錄）、`build_skill.py` 的打包清單。

| 檔案或符號 | 行數（約） | 沒人用的證據 | 風險 |
|---|---|---|---|
| `app.py` 的 `selftest()` 與 `--selftest`／`--out` | 115 | `grep -rln selftest .`（排除 .venv、output、build、dist）：只有 app.py、`API.md:81`、`openspec/changes/skill-v1-5-1-desktop-assistant/tasks.md`、`docs/acceptance/v1.5.1/ponytail_review.md`。`assistant_evidence.py` 不用它（直接匯入 `app` 操作視窗）。 | 低。保留 `--screenshot` 與 `automated`（測試在用）。 |
| `viewer_bridge.PUBLISHED`（`viewer_bridge.py:26`） | 1 | `grep -rnw PUBLISHED src scripts tests skills`：只有定義行。 | 無。 |
| `cli.py:77` 的 `--format` | 1（＋`test_cli.py:23` 的參數） | `grep -rn "a\.format\|args.format"`：0 筆；只有 `test_cli.py:23` 傳 `--format spine`。 | 低。Skill 文件沒有提到 `--format`。 |
| `--spine-version` 參數鏈（第 10 項） | 15 | 唯一合法值 3.8.x（`spine_exporter.py:28-30`）。 | 中。`SKILL.md:28` 提到它，要同步改文件。 |
| Spine 編輯器橋接（第 9 項）：`spine_bridge.py`、`spine_exporter.TRIAL_NOTE/find_spine/_run/import_to_spine`、`doctor` 的 Spine 檢查、`c2s spine`、`--spine-exe` | 275（＋測試 219） | 有程式參照，不是死碼；但 `grep -rn "c2s spine\|SPINE_EXE"` 顯示只有文件與 CLI 自己在用，且本機無完整版、從未跑通。`release_gate.py:36` 有一列「Spine Bridge 可行性」要一起拿掉。 | 高（產品決定）。v1.5.0 cleanup 指定保留。 |
| `image_processor.py:14` 的 `grant_consent` 轉出口 | 1 | `grep -rn "image_processor import.*grant_consent"`：`cli.py:13`、`tests/test_exposure_fallback.py:8`、`tests/test_generative.py:11`、`tests/test_ring_sources.py:13`。全部改成 `from character_to_spine.gen_repair import grant_consent` 後即可刪。 | 低。 |
| `providers/` 套件（第 13 項） | 10 | 5 個呼叫點全是寫死的 key。 | 低。 |
| `inpaint.home/python_exe` 與 `seethrough.home/python_exe` 重複（第 14 項） | 6 | 兩份內容只差環境變數名與資料夾名。`skills/.../scripts/c2s.py:18-20` 的 `shared_runtime` 是刻意的副本（只能用標準函式庫），不能合併。 | 低。 |
| `scripts/dev/export_generalization_docs.py` | 51 | 程式／測試參照 0；文件：`docs/AGENT_STATE.md:74`、v1.4.1／v1.5.0 audit。 | 中：失去重產 `docs/generalization/` 的工具。 |
| `scripts/dev/manual_compare.py` | 83 | 程式／測試參照 0；文件：`AGENT_STATE.md:13,24`、`docs/acceptance/v1.4.0/baseline.md`。 | 中：v1.4.0 基準比較。 |
| `scripts/dev/own_color_fill.py` | 54 | 程式／測試參照 0；文件：v1.4.1 code_review、v1.5.0 cleanup（「D-101 覆寫圖的產生來源」）。 | 中：D-101 的覆寫圖無法重產。 |
| `scripts/dev/repair_sources.py` | 51 | 程式／測試參照 0；文件：v1.4.1 ACCEPTANCE_REPORT、gates.json、`AGENT_STATE.md:13`。 | 中。 |
| `scripts/dev/review_sheets.py` | 91 | 程式／測試參照 0；文件：`AGENT_STATE.md:13`、`docs/USAGE.md`。 | 中：USAGE 有寫用法，要一起改。 |
| `scripts/dev/showcase.py` | 84 | 程式／測試參照 0；文件：`AGENT_STATE.md:13`、Delivery_Report。README 的 `docs/img/v1.4.1/` 圖由它產生。 | 中。 |
| `scripts/dev/version_gallery.py` | 173 | 程式／測試參照 0；文件：`AGENT_STATE.md:13`、v1.4.1 audit。 | 中。 |
| `scripts/dev/video_motion.py` | 199 | 程式／測試參照 0；文件：CHANGELOG、v1.5.0 audit／cleanup（當時列為負責人決定）。 | 低～中。 |
| `scripts/dev/` 其他 5 支（`diagnose_candidates`、`md_to_pdf`、`motion_compare`、`noise_survey`、`seam_survey`） | — | 各有測試（`test_diagnose`、`test_md_to_pdf`、`test_motion_compare`、`test_guardrails`）或被核心註解引為門檻來源（`cleanliness.py:15`、`quality.py:375`、`animation_builder.py:62`）。 | 不建議刪。 |
| `scripts/release/` | — | 每一支都被另一支腳本或測試呼叫（例：`gates_v150 → parity/qa_matrix/reexport/render_compare`、`release_gate → run_tests`、`build_assistant` 被 `assistant.spec/.iss` 與測試參照）。`migrate.py`、`reexport.py`、`baseline.py` 服務 v1.5.0 的 4.x→3.8 基準比對，仍是 v1.5.1 gate 的一部分。 | 不建議刪。 |
| Spine 4.x 專用的輸出路徑 | 0 | 交付輸出已沒有 4.x 路徑：`spine_exporter._check_version`（`:28-30`）拒絕非 3.8。`preview._sample/_solve/_bezier`（4.x 取樣）仍被 `animation_builder.py:319`、匯出器誤差計算與基準比對使用（`animations.json` 內部格式就是 4.x 語意），不是殘留。只剩文字：`TRIAL_NOTE` 的 4.3 試用版說明（隨第 9 項處理）。 | — |
| Skill 內過時文件 | — | `SKILL.md:5` `metadata.version: "1.5.0"`（套件是 1.5.1）。`references/*.md` 提到的每個 `c2s` 子命令與旗標都還存在（已逐一比對 CLI 定義）。`seethrough-requirements.txt` 被 `install.ps1:147` 使用。 | 改版本號即可。 |

不列入：兩個 `_times`（依指示不合併）；`skills/.../scripts/c2s.py` 的 `shared_runtime` 副本（刻意）。

---

## 附錄 C：寫死的路徑與環境假設

### 出貨的程式（src、skills、packaging）

沒有找到 `C:\Project`、`C:\Software`、使用者名稱（帳號名）或專案資料夾名寫死在出貨程式中。搜尋式：`[A-Za-z]:[\\/]|a0936|Users[\\/]|Jason|Program Files|AppData|LOCALAPPDATA|USERPROFILE|expanduser|Path.home|~/`，以及 `C:[\\/]+(Project|Software|Users)|26_char_spine|D:[\\/]|E:[\\/]`。

找到的機器假設（都有環境變數覆寫或後備，屬於合理的 Windows 預設）：

| 位置 | 內容 | 評語 |
|---|---|---|
| `src/character_to_spine/report.py:20` | 字型 `C:/Windows/Fonts/msjh.ttc`，後面接 macOS、Linux 字型 | 有後備；找不到時中文字會變方框，不會失敗。 |
| `src/character_to_spine/spine38_runtime.py:38` | 找不到 `ProgramFiles` 環境變數時用 `C:\Program Files` | 只在環境變數缺失時用。 |
| `src/character_to_spine/doctor.py:26`、`inpaint.py:26`、`seethrough.py:81` | `%LOCALAPPDATA%\character-to-spine\…`（沒有時用家目錄） | 可用 `C2S_RUNTIME`、`C2S_INPAINT`、`C2S_SEETHROUGH` 改。 |
| `src/character_to_spine/doctor.py:126` | Skill 安裝位置 `~/.agents/skills`、`~/.claude/skills` | 只用來檢查。 |
| `src/character_to_spine/gen_repair.py:229` | `CODEX_HOME` 或 `~/.codex/generated_images` | 可覆寫。 |
| `src/character_to_spine/viewer_bridge.py:303` | Viewer 專用 `user.home` 在 `%LOCALAPPDATA%\character-to-spine\viewer_home` | 刻意，不動使用者的偏好檔。 |
| `src/character_to_spine_assistant/service.py:177` | 設定檔 `%APPDATA%\character-to-spine\assistant.json` | 可用 `C2S_ASSISTANT_CONFIG` 改。 |
| `src/character_to_spine_assistant/service.py:684` | 憑證失敗時改用 `curl.exe` | Windows 10 1803 以後內建；更舊的 Windows 沒有。 |
| `src/character_to_spine_assistant/service.py:267`、`src/character_to_spine/pipeline.py:21` | 預設輸出 `./output`（相對於目前資料夾） | 見第 5 項。 |
| `src/character_to_spine_assistant/app.py:1148` | 用 `powershell` 查父行程 | 只在 `--selftest` 中（見第 8 項）。 |
| `skills/character-to-spine/install.ps1:17,21,23,281` | `$env:LOCALAPPDATA\character-to-spine\…` | 參數可覆寫。 |
| `skills/character-to-spine/install.ps1:167` | `torch==2.8.0+cu128`（CUDA 12.8 版） | 假設是 NVIDIA 顯卡；沒有 GPU 時 See-through 是選用，不影響主流程。 |
| `packaging/assistant.iss:20` | 安裝到 `{localappdata}\Programs\…` | 每使用者安裝，刻意。 |

### 不出貨、但寫死本機路徑的地方（開發與驗收用）

| 位置 | 內容 |
|---|---|
| `tools/spine38-sampler/build.cmd:6` | `VIEWER` 沒設定時預設 `C:\Software\spine\skeletonViewer-3.8.99\skeletonViewer-3.8.99.jar` |
| `scripts/release/assistant_evidence.py:23` | `FALLBACK_JAR = r"C:\Software\spine\skeletonViewer-3.8.99\skeletonViewer-3.8.99.jar"` |
| `scripts/release/generalization.py:122`、`:138` | 以資料夾名 `26_char_spine` 判斷 PATH 與 Agent 是否讀了專案內的答案（換資料夾名就失效） |
| `tests/test_install.py:163` | `LOCAL_VIEWER = Path(r"C:\Software\spine\…")`（沒有檢查這個測試在別台機器上是略過還是失敗） |
| `scripts/dev/version_gallery.py:4` | 說明文字寫 `.venv\Scripts\python.exe` |

打包後的檢查：`scripts/release/build_assistant.py` 會掃描 onedir，擋下 `C:\Users\…`、`C:\Project\…` 樣式路徑（`packaging/README.md:29`），所以上面這些不會進入安裝版。
