# Design

## Context

動機見 proposal.md。這裡只記影響作法的現況（2026-12-01 在 `63d2362` 上查到的）：

- `.gitignore` 有一行 `openspec/*`，所以規格全部沒進版控。`openspec validate --all --strict` 58 項中 30 項不過，其中 29 項是主規格用途仍是佔位文字。
- `viewer_bridge._send_to_back` 在 Viewer 搶到前景後用 `AttachThreadInput`＋`SetForegroundWindow` 把前景還回去，並多看 1.5 秒。這就是審查第 2 項。同檔已有 `_start_on_desktop`（隔離桌面），工作階段紀錄已有 `pid`、`exe`、`created`、`desktop`，但 `_running` 與沿用判斷不看 `desktop`（審查第 4 項）。
- `pipeline.expose_part` 只在缺陷類型是 `uncovered` 時回 BLOCKED，其他缺陷照樣發布（審查第 3 項）。`quality.check` 目前的圖層缺陷只有碎片與殘影，沒有「別的部件的像素」這一類。
- `incremental.update_from_source` 以 `k not in ov`（正式檔沒寫）與 `v != last` 判定「使用者自己調的」。Agent 從正式檔刪掉參數會被當成使用者修改（審查第 5 項）。
- `c2s repair-log list` 對 `output/v1.5.1/characters/Additional/01_magician` 回 `unexpected_error: 'key'`。
- 已有可沿用的東西：`ownership.py`（像素歸屬圖）、`gen_repair.import_generated`（候選匯入）、`gen_repair.grant_consent`（上傳同意）、`prepare --replace NAME=PNG`、`repair_log`（預算與無效策略不重試）、`project_lock`、`scripts/release/assemble_v151.py`、`run_tests.py`（可續跑的整輪回歸）。
- 有 19 個 worktree 掛在舊分支上，其中多個鎖定。本輪不清它們。

## Goals / Non-Goals

**Goals:**
- 每個修正都落在根因，並有一個會因為那個行為壞掉而失敗的測試。
- 平行派工時，任兩個代理不寫同一個檔案。
- 代理遇到問題自己處理到有結論（修好，或附證據標 FAIL／BLOCKED），不回頭問使用者。
- 最終所有證據對同一個 release commit。

**Non-Goals:**
- 不清理舊 worktree 與舊分支，不動 `main`。
- 不為高品質模式加常駐模型服務（FO 已實測否決）。
- 不做 PDF 與任何壓縮包。

## Decisions

### D1. 分支與 worktree
從 `63d2362` 開整合分支 `feat/v1-5-1-final-consolidation`。每條工作線在自己的 worktree 與分支上做，完成並通過自己的測試後由主執行緒以 `--no-ff` 併回整合分支。不 push、不 amend、不 rebase、不碰 `main`。
替代方案：全部在同一個工作目錄做。不採用，因為 B 組四條線與 UI、效能會同時改檔。

### D2. 工作線與檔案歸屬（先分開，再平行）
每個檔案只有一個負責人。別條線需要改那個檔，把需求交給負責人，或由主執行緒排到負責人的下一輪；不允許兩條線同時寫同一檔。

| 線 | 內容 | 只能改的檔案（負責人） | 依賴 |
|---|---|---|---|
| S | 規格：用途補齊、strict、工項核對與勾選 | `openspec/**`（所有工項勾選都由 S 線或主執行緒做） | 無 |
| V | Viewer 前景與工作階段（審查 2、4） | `viewer_bridge.py`、`scripts/release/viewer_evidence.py`、`viewer_sync_test.py`、`tests/test_viewer_bridge.py` | 無 |
| G | 純度 Gate 與發布阻擋（審查 3、1 的反例） | `quality.py`、**`pipeline.py` 整檔**、`tests/test_quality_check.py`、`test_partial_repair.py`、`test_transparency_masks.py`、新的 `tests/test_purity.py` | 無 |
| P | 參數來源與 repair-log（審查 5） | `incremental.py`、`repair_log.py`、**`cli.py` 整檔**、對應測試 | 無 |
| H | 高品質模式核心 | `image_processor.py`、`ownership.py`、`gen_repair.py`、`cleanliness.py`、`refine_mask.py`、`seethrough.py`、新的高品質模組、對應測試 | G 的缺陷格式 |
| A | 角色重做與動畫（七個重點＋回歸＋新角色） | 只寫 `output/v1.5.1/characters/`、`art_work/`、`docs/acceptance/v1.5.1_final/art/`；動作定義 `animation_builder.py` | H 併回後 |
| U | Assistant 部件檢視與修復 | `src/character_to_spine_assistant/*.py`、對應測試 | G、P 的介面 |
| F | 效能量測 | `scripts/release/perf*.py`；要改核心時交給該檔負責人 | H、P 併回後 |
| R | 文件、打包、組裝 | **`skills/**`（SKILL.md、references）、`src/character_to_spine_assistant/API.md`、README、CHANGELOG、LICENSES**、`packaging/`、`scripts/release/assemble_v151.py`、`build_*.py` | 全部 |

需要 `--quality` 的 H 線只提供核心函式與參數名；P 線在 `cli.py` 加選項，G 線在 `pipeline.py` 傳遞。文件變更一律寫成需求清單交給 R 線整併。
替代方案：用鎖或約定讓多條線改同一檔。不採用，合併衝突會吃掉平行的效益。

### D3. 第一波與第二波
第一波同時開 S、V、G、P 四條線，主執行緒同時在 `63d2362` 跑整輪回歸基準。第二波在 G 併回後開 H 與 U；H 併回後開 A1、A2；之後 F；最後 R。視覺審查兩位在 A1、A2 交件後各自獨立進行，互不看對方的結論。

### D4. Viewer：刪掉補救，換成不會發生
- 刪除 `_send_to_back` 與它的等待。
- 背景模式、自動化（測試、自我測試、擷取）一律走 `_start_on_desktop`，由呼叫端傳入桌面名稱，不再靠環境變數。
- 不做「使用者桌面的背景模式」原型，也不提供這個模式。理由：原型必須觀察使用者輸入桌面的前景變化才有意義，而使用者要求不在工作中的桌面反覆啟動；隔離桌面不是輸入桌面，在那裡量不到前景切換。無法證明可靠，就不提供。使用者要看 Viewer 時以一般方式在使用者桌面開啟，那是使用者自己要求的前景切換。
- 工作階段紀錄加 `managed`（本程式啟動）與既有 `desktop`。`_running` 之外新增「在使用者桌面上看得到」的判斷：`desktop` 為空且 `EnumWindows` 找得到該行程的可見視窗。沿用與狀態回報用後者。
- 擷取腳本把它啟動的 Viewer 放進 Windows Job Object（`KILL_ON_JOB_CLOSE`）。腳本怎麼死，Viewer 都會跟著結束，不需要清理程式碼。
替代方案：`SW_SHOWNOACTIVATE` 啟動（已在用，Viewer 的 LWJGL 視窗不理會）；保留還回前景但縮短等待（仍會閃一下，使用者明確排除）。

### D5. 純度檢查的定義（多來源）
每個圖層的每個不透明像素由下列來源各自投票，任一來源判為別的部件就記下：
1. 像素歸屬：歸屬圖說這個位置屬於另一個部件，且圖層顏色與原圖該位置幾乎相同。
2. 獨立分割：See-through 的部件遮罩（有的話）說這個位置屬於另一個部件。它與生成用的歸屬圖不同源，所以能抓到歸屬圖本身的錯。
3. 語意與遮擋：部件定義中的前後關係。原圖中前方部件蓋住後方部件的區域，後方部件在那裡的補圖是合法的，不算污染。
4. 補圖來源：補圖紀錄與範圍。補圖像素落在其他部件的原圖可見區內就是污染，與顏色無關，所以重新配色也抓得到。
判定：兩個以上來源判污染，或來源 4 單獨判污染，記為 `foreign`。只有一個來源判污染且與其他來源矛盾時，記為 `review`（待複核），部件不得通過，列入人工驗收。連通與否不影響判定。
補圖越界（`overfill`）：補圖像素落在目標輪廓之外。Standard 的目標輪廓是原圖可見輪廓加露出圈；High 的目標輪廓是 D8 產生的完整部件輪廓，並記錄在部件中供檢查與 Spine 編輯參考。任何模式下補圖蓋到其他部件的原圖可見區都算越界。
第 5 個來源（獨立視覺審查）不在程式裡，由 A 線的兩位審查者執行。
測試用的 Ground Truth 由測試自己定義（合成圖：每個像素的正確部件由測試寫死），不呼叫被測程式產生期望值。
兩者都加進 `quality.check` 的 `defects`（`kind` 為 `foreign` 與 `overfill`），欄位沿用現有格式（`part`、`px`、`bbox`），多一個 `from`。
`expose_part` 與發布路徑改成：`check` 回來的 `defects` 只要有必要類型（`uncovered`、`foreign`、`overfill`）就不發布。作法是先在候選區算出結果並檢查，通過才換進正式位置（沿用現有交易式發布），不通過則保留候選區。
門檻（顏色差、最少像素數）以兩組吉他角色的已知缺陷與 04～06 的乾淨部件校準，紀錄寫進 `docs/acceptance/v1.5.1_final/art/purity_calibration.md`。
限制：歸屬圖把琴弦判給手臂時，這個檢查不會報。所以 H 線要同時改善歸屬，A 線結束後由兩位視覺審查者逐部件看。
替代方案：用語意分割模型判斷「這是不是手」。不採用為 Gate，因為沒有可重現的門檻；可以當候選來源。

### D6. 參數三方合併
`incremental.json` 的 `source_overrides` 就是合併基準（上次同步值）。逐參數（`動畫.鍵`）比較基準、正式檔、工作目錄：
- 正式檔＝基準、工作目錄≠基準 → 使用者改的，保留。
- 正式檔≠基準、工作目錄＝基準 → Agent 改的（含刪除＝恢復預設），採用。
- 兩邊都≠基準且彼此不同 → 衝突，`NeedsInput` 只列衝突的鍵；既有 `--keep-workdir`、`--from-source` 用來解衝突。
- 兩邊都≠基準且相同 → 不是衝突。
- 沒有基準（舊專案）→ 維持現行為：不同的都算衝突。
新增 `c2s update --reset 動畫.鍵 [動畫.鍵 ...]` 與 `c2s update --reset --all`；`--reset` 後面什麼都沒有時拒絕執行。還原版本時把基準一併還原（基準跟著 `incremental.json` 走，確認它在交易快照範圍內）。
Assistant 的待套用值留在記憶體；套用前比較工作目錄的參數是否與載入時不同，重疊的鍵先提示。
替代方案：每個參數存一個 `origin` 欄位。不採用，要改 `parts.json` 格式，而且基準已經有了。

### D7. repair-log
先找出是誰寫出沒有 `key` 的紀錄（重現：`c2s repair-log list --workdir output/v1.5.1/characters/Additional/01_magician`），在寫入端修。讀取端認得的舊格式（以欄位組合辨識）照讀並標示格式；認不得的回報檔案、第幾筆與原因，結束碼非 0，不略過、不補假欄位。`list` 不寫檔（測試以前後雜湊證明）。

### D8. 高品質模式
`--quality standard|high`，預設 standard。
Standard 沿用現有流程，只補露出圈；D5 的必要缺陷在 Standard 也擋發布。先前沒有缺陷的部件輸出不變（以雜湊比對證明）；因新 Gate 而改變或被擋的部件寫進差異紀錄，不為了雜湊相同而照舊發布有污染的圖層。
High 的差別：
1. 歸屬精修：以 See-through 候選的輪廓修正歸屬圖中互相遮擋的部件邊界。See-through 是候選，不是答案。
2. 完整部件輪廓：每個部件建立目標輪廓（原圖可見區＋被遮住部分的合理延伸，延伸依據是 See-through 遮罩、左右對稱的對應部件或部件語意），記錄四種區域（可見、必要補圖、合法透明、未知），未知不當透明。
3. 遮擋重建走候選階梯：原圖像素重建 → See-through 候選 → MI-GAN → 本機生成式補圖 → 已匯入的外部候選。每個候選經對位、配色、遮罩、D5 與邊緣檢查才採用，紀錄拒絕原因，寫進既有的 provenance 與 `repair_history.json`。
4. D5 的檢查與待複核狀態是發布前的必要條件。
02_cat_girl 先前的 ImageGen 流程拆成共用的「外部候選匯入」：任何來源的 PNG 經同一套對位與檢查合併。雲端產生那一步只在 D8 末段的同意條件下才會被呼叫。
外部候選匯入沿用 `gen_repair.import_generated` 與 `prepare --replace`；先確認它已經會自動對位配色，缺的才補。
雲端用途（產圖、AI 解析、視覺審查）：只在該專案的同意紀錄涵蓋該用途、Provider 與素材時才使用，不擴張既有同意。本輪代理不得替任何專案新增同意紀錄。沒有同意的角色，這個來源記 BLOCKED。
視覺審查的授權：先前各輪由 Claude 子代理目視角色圖片已是本專案的既有作法，但它也是送圖到模型服務。本輪先向使用者確認一次；未確認前視覺審查記 BLOCKED，不以文字推測冒充目視。
以 See-through 重複推論與模型重複載入為主的耗時，用既有解析快取與單一行程內重用模型處理；先量再動（D10）。

### D9. 新角色的選擇
從 `Ref_pic/` 挑一張沒有 `.parts.json`、且在 Git 歷史、`output/`、`docs/` 與測試中都沒被引用過的圖。代理以搜尋結果證明「沒用過」再選；找不到就記 BLOCKED 並說明，不拿用過的充數。

### D10. 效能
沿用 `scripts/release/perf.py`，Standard 與 High 分開量，每項 10 次、前後交錯，補上新圖解析與快取解析兩項。先用分階段計時找出最大的一段，只改那一段。不達標的項目如實列出目標、實測與限制因素，不以降低品質或刪測試換數字。

### D11. 交付與定版順序
順序：實作完成 → 組裝腳本完成 → 獨立審查 → 固定 release commit → 完整回歸 → 建置 APP → Clean Install → 真實 UI 與自然語言驗收 → 組裝交付資料夾。所有會影響執行、建置與交付的修改（核心、UI、Skill、建置腳本、`assemble_v151.py`）都在固定 release commit 之前完成。定版後只允許工項勾選與驗收紀錄的文件 commit，另外記錄，不當成受測 commit；其他任何修改都要重新定版並重跑。
`assemble_v151.py` 加一個不壓縮的版面（`--layout human-acceptance`），輸出到 `output/v1.5.1/Character-to-Spine-v1.5.1-Human-Acceptance/`，不呼叫壓縮。組裝開始前檢查：受測 commit 等於指定的 release commit、該 commit 的回歸結果中資料安全測試全過；任一不成立就停。`Source/` 用 `git archive <commit>` 展開成資料夾（含 `openspec/`）。每個動畫預覽檢查可解碼、多影格、影格有變化、長度相符。Python 模擬預覽與官方 Viewer 擷取分開放。`SHA256SUMS.txt` 最後產生。

### D14. 動畫：面試驗收與產品 Walk 分開
面試四張的 Idle／Happy 先完成並進交付；Walk 是產品驗收，失敗不擋面試角色。Walk 修左右腳交替、相位、重心與接地（FO 10.4 撤回的原因是支撐腳陷地 1.5%），必要時最小幅度重拆腿部與調骨架，不降低幅度。转场2 髮束重查歸屬、拆層、綁定、旋轉中心與遮擋；人物 拷贝 的肩膀空隙是原圖設計，保留。

### D15. 時間預算
本輪可用約 2.5 小時。優先順序：資料安全與五項審查 > 純度 Gate 擋發布 > 高品質模式核心 > 兩組吉他角色 > 其餘角色 > UI > 效能 > 交付組裝。做不完的工項維持未完成並如實列在 `RELEASE_GATE.md`，不勾選。

### D12. 代理的自主規則（寫進每一份派工說明）
每個代理的派工說明第一行是 `Read C:\Users\a0936\.claude\plugins\cache\cursor-plugins\pstack\0.15.48\skills\poteto-mode\worker.md before anything else.`，其後只有目標、工作線、可改的檔案、完成條件的指令。規則：
1. 先重現問題並留下重現指令與輸出，再改程式。
2. 每個修正配一個行為測試：修正前失敗、修正後通過。
3. 同一個問題同一種作法失敗兩次，就停下來寫出這兩次共同的前提並直接驗證它，再換作法。
4. 同一個缺陷最多三種策略、600 秒（沿用 `repair-log allowed`）。用完就附證據標 FAIL 或 BLOCKED，繼續下一項。
5. 不放寬門檻、不刪測試、不跳過 hook、不加角色專屬條件、不上傳圖片。
6. 只改自己工作線的檔案。需要別條線的檔案時回報主執行緒。
7. 不開 Skeleton Viewer 到使用者桌面；長時間工作不用 `&` 丟背景；複製出來的工作目錄先改 `parts.json` 的 `source` 再跑。
8. 交件內容：改了什麼、測試指令與結果、沒做到的與原因。不寫計畫文件。
只有三種情況回到使用者：要上傳角色圖片、要動 `main` 或 push、要刪除或覆寫歷史輸出。

模型：程式與美術修復用 `opus`／`xhigh`；機械性工作（用途補齊、雜湊、組裝）用 `opus`／`high`；驗證用 `opus`／`high`；兩位視覺審查與程式審查用不同模型各一（`fable`／`high` 與 `opus`／`high`），彼此不共享結論。

### D13. FO 工項的對應，避免重複計數
本提案的工項完成時，同時關閉它指向的 FO 工項（工項文字中以「→ FO x.y」標示）。FO 中屬於 PDF 與壓縮包的部分（7.5、8.11 的 ZIP、10.10 的 PDF 與 ZIP）維持未完成並加註「延後」。FO 第 9 節的 9 行是指標，不另計工作量；核對表放在 `docs/acceptance/v1.5.1_final/openspec_reconcile.md`，列出 FO 34 個未完成項各自由哪個工項處理或延後。FO 不在本輪封存。

## Risks / Trade-offs

- [歸屬圖錯，純度檢查跟著錯] → H 線改善歸屬；兩位獨立視覺審查逐部件看；校準紀錄列出抓不到的案例。
- [不提供使用者桌面的背景模式] → 背景改為隔離桌面，使用者要看時一般開啟；在限制中寫明。
- [高品質模式仍修不好某些部件] → 列入人工補畫清單，維持 RC，不放寬門檻。
- [兩個進行中的 change 同時改 `desktop-assistant` 與 `skeleton-viewer-bridge`] → 本提案只用 ADDED，不改既有要求；FO 先封存或後封存都不衝突。
- [把 `openspec/` 進版控時帶進不該進的檔案] → 先備份與雜湊；`.gitignore` 改成放行 `openspec/` 但排除圖片與二進位；以 `git add --dry-run` 逐路徑檢查清單後才加入。
- [整輪回歸很長，中途 commit 變動] → release commit 固定後才跑最終那一輪；之後任何會影響執行的修改都要重新固定並重跑。
- [舊 worktree 仍鎖著分支] → 本輪用新分支名，不碰舊的。

## Migration Plan

1. 備份 `openspec/` 到 `C:\Project\char_spine\restore_backup\openspec_<日期>\` 並出雜湊清單。
2. 開整合分支，第一波四條線與基準回歸同時進行。
3. 各線併回後跑受影響的測試；第二波、角色重做、效能。
4. 固定 release commit → 整輪回歸 → 打包 → Clean Install → UI 與自然語言入口 → 組裝交付資料夾。
回復方式：整合分支未併入 `main`，放棄即可；`openspec/` 有版本庫外的備份；角色輸出只寫 `output/v1.5.1/`，既有 RC 資料夾不動。

## Open Questions

- 是否授權對面試四張角色使用雲端影像生成。預設不授權，以本機候選完成，該來源記 BLOCKED；之後授權只需補跑候選階梯的最後一階，不影響其他工項。
- 視覺審查送圖到模型服務的授權（見 D8 末段）。未確認前記 BLOCKED，其餘工項照常進行。
