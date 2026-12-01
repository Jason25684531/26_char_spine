## Context

現況（commit `0ef6b91`）：核心約 6,900 行、Assistant 約 2,200 行、52 個測試檔。CLI 與 Assistant 都呼叫同一套核心函式，但有三件事只做在 Assistant 的 `service.py`：專案鎖（`.assistant.lock`）、交易快照與還原、參數套用的流程。核心的 `pipeline.run` 已有以指紋跳過階段的續跑機制（`run_state.json`），但 Assistant 的參數套用沒有用它，每次都重算露出範圍。

三個背景調查在動手前先跑，結果寫在 `docs/acceptance/v1.5.1_final/`：全專案稽核（`audit.md`）、效能基準（`performance/PERFORMANCE_BASELINE.*`）、七個角色的缺陷清單（`art/defects_before.*`）。本設計中標「依實測」的決定，以這三份的數字為準；效能相關的三項已依優化後的實測（`docs/acceptance/v1.5.1_final/performance/PERFORMANCE_REPORT.md`）定案，見 D6 與 Open Questions。

限制：不 push、不合併 main、不改寫歷史；不寫入 `output/v1.4.1` 與 `output/v1.5.0`；不散布 Viewer jar 與 Java；角色素材不得未經同意送往雲端；Viewer 一律在背景開啟，不搶焦點。

## Goals / Non-Goals

**Goals:**
- 同一專案同時只有一個寫入者，不論是 CLI、Assistant 或 Agent。
- 局部補圖只動指定部件。
- 純參數更新以 1～3 秒為目標；四個參數一次同步。實測：只改速度與調回算過的值達標（中位數 0.85～2.9 s），套用沒算過的幅度仍需 28～44 s（瓶頸是補圖來源鏈），完整本機流程只少 15%，如實列為未達成。
- 七個重點角色的已知缺陷修好，或留下修不好的證據。
- 所有 Gate 對同一個最終 commit 與同一份最終安裝包執行。

**Non-Goals:**
- 不重寫已驗證的演算法（拆圖、補圖來源鏈、3.8 曲線轉換）。
- 不新增常駐服務、不新增外部相依套件，除非基準數字證明必要。
- 不做 Mesh、IK、表情。

## Decisions

### D1 先刪再加
先依稽核刪除無引用的程式與檔案，回歸通過後才開始新功能。理由：之後每個代理讀的程式變少，合併衝突也變少。刪除的判準只有一個：全專案 grep（含測試、腳本、Skill、打包設定、字串引用、進入點）找不到引用。有疑慮的留著。

### D2 專案鎖放在核心，用作業系統的檔案鎖
`character_to_spine/__init__.py` 新增 `project_lock(workdir)`：對 `<workdir>/.c2s.lock` 取作業系統層級的獨占鎖（Windows 用 `msvcrt.locking`，其他平台用 `fcntl`），檔案內容寫 PID 與操作名稱供訊息使用。行程結束時作業系統自動放鎖，所以沒有「當掉後鎖殘留」的問題，也不需要逾時判斷。
- CLI：會寫專案的指令（run、analyze、prepare、rig、animate、expose、refine、export、viewer sync/restore）在 `_dispatch` 外層取鎖；唯讀指令（validate、doctor、check）不取。
- Assistant：`service._lock` 改成呼叫同一個函式，`.assistant.lock` 移除。
- 取不到鎖：回 `BLOCKED` 與「誰正在用」的訊息，不等待。
替代方案：以檔案存在與否當鎖（現況）——行程當掉會殘留，已否決。

### D3 交易只快照會被改寫的檔案
`_snapshot` 的範圍縮成階段輸出、`parts.json`、`layers/`、`expose/`、`spine/`（不含 history），`_rollback` 只刪這個範圍內多出來的檔案，並逐檔處理錯誤後回報沒還原成功的清單。這同時解掉舊審查的第 2、5、11 項。

### D4 局部補圖：先算影響，再決定寫不寫
替換一個部件後，只重算「該部件」的露出圈與補圖。另外算出若全部重算會改變的其他部件（比較各部件的圈遮罩雜湊），放在結果的 `affected` 裡；預設不寫入這些部件。`--expand`（Assistant 上是確認對話框的「一併更新相鄰部件」）才寫。驗收：替換前後，其他部件的 PNG、遮罩、`rig.json`、`animations.json` 與補圖紀錄逐檔雜湊相同。

### D5 唯讀檢查
`quality.py` 目前的 `refine` 邊檢查邊修。把「量測」抽成不寫檔的 `quality.check(workdir, parts=None, motions=None)`，`refine` 改成呼叫它再決定修正。`parts`／`motions` 有給時就是快速驗證（只看指定部件、相鄰部件與指定動畫），沒給就是完整驗收。CLI 新增 `c2s check`（唯讀）。快速驗證永遠不能當作交付驗收的結果。

### D6 增量更新：一張階段輸入表，不做通用框架
新增 `character_to_spine/incremental.py`，內容只有：
1. 每個階段的輸入清單（檔案內容雜湊＋參數＋該階段的演算法版本字串）。
2. `plan(workdir)`：比對上次紀錄，回傳要重做的階段。
3. `update(workdir, progress, cancelled)`：照 plan 執行並更新紀錄。

各操作的範圍：

| 改了什麼 | 重做 | 不重做 |
|---|---|---|
| 只有速度 | 動畫時間縮放、匯出 JSON、必要驗證 | 拆圖、露出範圍、補圖、貼圖打包 |
| 幅度／部件倍率 | 受影響的動畫、該動畫的露出範圍；新圈超出已補範圍才補圖 | 其他動畫的露出範圍、沒變的貼圖 |
| 替換一個部件 | 該部件的圈與補圖、貼圖打包、匯出 | 其他部件 |
| 全新生成 | 全部 | — |

速度只縮放時間，姿勢路徑不變，所以露出範圍的快取鍵用「去掉時間縮放後的動畫內容」計算。露出範圍以每段動畫為單位快取在 `expose/cache/`，鍵＝骨架雜湊＋該動畫的姿勢路徑雜湊＋圖層雜湊＋演算法版本。貼圖頁內容沒變就不重寫（Viewer 也就不需要重載貼圖）。
露出範圍計算本身已依剖析結果優化：透光圖只更新部件畫到的範圍、補圖融合先裁再轉灰底，結果逐位元相同；人物 拷贝 冷啟動 expose 116 s → 71 s。會改變輸出位元的加速（同畫布候選不搜尋對位、細縫量測只變形 alpha 或只算局部）不採用。
替代方案：把 Assistant 的套用改走 `pipeline.run(resume=True)`——它的指紋是鏈式的，上游一變下游全做，無法表達「速度不影響露出範圍」，已否決。

### D7 批次同步放在介面層，核心不變
滑桿只改 `app.py` 裡的暫存字典並標示「尚未套用」；按「套用參數並同步 Viewer」時一次寫入 `parts.json` 並呼叫一次 `apply_params`。自動同步是同一個動作加上 1.5 秒的單次計時器，拖曳中不啟動。工作進行中仍可改暫存值；工作結束後若暫存值與已套用值不同，手動模式顯示 Pending，自動模式再排一次（只會有一個待辦，不排隊）。

### D8 Provider 設定存選擇，不存憑證
使用者設定檔新增 `provider`（`auto`／`claude`／`codex`）、`timeout`、`retries`、`model`（選填，原樣傳給該 CLI 的模型參數）。登入狀態用各 CLI 自己的非互動指令檢查，Assistant 不讀也不存 Token。指定 `claude` 或 `codex` 時，失敗就回報失敗，不改用另一家；只有 `auto` 才會依序嘗試，且第一次送圖前要使用者同意一次（訊息寫明圖片會經由該 Agent 送到它的雲端服務）。
Codex 改成唯讀沙盒、由 Assistant 讀回文字再寫檔（舊審查第 10 項）。

### D9 解析快取放在使用者設定目錄
`<設定目錄>/analysis_cache/<鍵>.json`，鍵＝圖片 SHA-256＋寬高＋分析設定＋提示版本＋Provider＋模型＋`parts.json` 格式版本＋分析演算法版本。只存通過核心驗證的結果。命中時不呼叫 Agent。介面與 CLI 各有一個「重新解析」的明確入口。
「一次完整解析」的作法是把目前提示裡分散的要求合成一份結構化輸出並在本機驗證格式；骨架建議與補圖需求目前由本機程式從 `parts.json` 推得，不另外問 AI。

### D10 缺陷與回修紀錄是兩個 JSON 檔，流程是腳本
`defects.json`（缺陷清單）與 `repair_history.json`（每次嘗試：改了什麼、前後分數、耗時、是否採用）放在各角色工作目錄。`根因 → 要重跑的階段` 是一張表（在 `incremental.py` 旁）。同一部件、同一根因的缺陷合併成一次修復交易。預算（次數與時間）是參數；用完時保留分數最好的版本並標記未通過。同一組「策略＋輸入雜湊」失敗過就不再試。

### D11 美術修復用既有機制
只用 `parts.json` 的遮罩、重疊、關節位置、`motion_overrides`、局部補圖與既有補圖來源鏈。Walk 的踏步與重心轉移改在 `animation_builder` 的 walk 動作定義；改動共用動作定義會影響所有角色，所以 04～06 要重跑完整驗收確認沒有變差。3.8 關鍵格簡化只在能通過既有一致性門檻時採用，否則維持現狀並記錄。
新資產寫到 `output/v1.5.1/characters/<組>/<角色>/`，修復前的版本原封不動。

### D12 兩套驗收基準
- 非預期變更：架構整併、增量更新、快取，一律用既有門檻（世界座標 ≤0.5 px、旋轉 ≤0.1°、縮放 ≤0.002、四角 ≤0.5 px；算圖差異 ≤0.1%）比對「同一份設計資料，整併前後的輸出」。
- 有目的的美術與動畫改善：比對對象改成缺陷清單——每個缺陷修復前後的同一格畫面、缺陷檢測數字，以及兩位獨立審查者的判定；另外仍要通過 3.8.99 官方 runtime 與本專案輸出的一致性（這是輸出正確性，與美術內容無關）。

### D13 平行分工與檔案擁有權
| 代理 | 擁有的檔案 | 時機 |
|---|---|---|
| A 核心安全 | `__init__.py`、`cli.py`、`pipeline.py`、`image_processor.py`、`quality.py`、`viewer_bridge.py`、`service.py` 的鎖與交易 | 第一波（清理之後） |
| B 效能 | `incremental.py`（新）、`exposure.py`、`spine_exporter.py`、`atlas.py`、`service.py` 的參數套用函式 | 第二波，各自工作樹 |
| C 介面 | `app.py`、`agent.py`、`service.py` 的設定與 Provider 函式、`API.md` | 第二波，各自工作樹 |
| D 美術 | `animation_builder.py`、各角色資料、`art/` 下的腳本 | 第二波起，資料在 repo 外 |
| E 發布 | `skills/`、`packaging/`、`scripts/release/`、文件 | 第三波（程式定版後） |
| QA | 不改程式，只驗收 | 最後 |

第二波的 B、C 各用一個 git 工作樹與分支，由主代理合併；A 先完成並合併，避免三方同時改 `service.py` 的同一段。

### D14 完整回歸可續跑、綁定 commit
沿用 `scripts/release/run_tests.py`：逐檔執行、結果寫 JSON、記錄 commit，已完成的檔不重跑。最終 Gate 只接受 commit 欄位等於交付 commit 的結果。

### D15 精簡的是「交付」，不是工作目錄
一個角色的工作目錄目前約 100 個檔案、12 個資料夾，多數是流程中間檔。把中間檔搬位置會動到所有階段的路徑與既有專案的相容性，風險大而美術得不到好處，所以不搬。改成核心新增一個 `deliver(workdir, dest=None)`：產生只含 `spine/`、`layers/`、`preview/`、原圖、總覽圖與一份 `驗收摘要.md` 的資料夾（預設 `<工作目錄>/deliver/`）。`c2s export --to <資料夾>`、Assistant 的「匯出」與 `c2s run` 的結尾都呼叫它，取代 Assistant 目前自己的 `export_assets` 複製邏輯。
參數：移除 `export --format`（只有一個值）與各指令的 `--spine-version`（只輸出 3.8.99）；其餘是否移除以稽核的引用檢查為準。生成式補圖的進階選項（登記、重開、退回等）功能保留，但只寫在參考文件，SKILL.md 主流程不列。

## Risks / Trade-offs

- 快取沿用過期結果 → 每種快取一個「輸入改了必須重做」的測試；`--no-cache` 可整個關掉；最終驗收走完整驗收且不用快取。
- 增量路徑與完整路徑輸出不同 → 測試比對兩條路徑的 `character.json` 與貼圖逐位元相同。
- 改 walk 的共用定義讓回歸角色變差 → 04～06 完整驗收＋兩位審查者比對前後。
- 代理並行造成合併衝突 → D13 的擁有權＋分波。
- 1～3 秒的目標在大圖角色達不到 → 如實報告數字與限制因素，不靠降低取樣解析度達標。
- 效能數字被背景負載污染 → 量測時記錄負載，前後交錯執行。

## Migration Plan

1. 清理 → 回歸。
2. A 合併 → 回歸相關測試。
3. B、C 合併 → 增量與完整路徑比對、UI 測試。
4. D 的角色資料產出 → 目視審查循環。
5. E 打包 → Clean Install。
6. 定版 commit → 完整回歸、一致性、Viewer、自然語言、verify、review。
任何 Gate 沒過：修正後產生新 commit，受影響的 Gate 全部對新 commit 重跑；仍未過則以 RC 交付並在檔名標示。
舊專案相容：沒有增量紀錄的工作目錄第一次套用時視為全部要重做。

## Open Questions

原本待實測的三項已依 `docs/acceptance/v1.5.1_final/performance/PERFORMANCE_REPORT.md` 定案，不再開放：
- 露出範圍計算本身：已優化（見 D6），輸出逐位元相同。
- MI-GAN 模型常駐：不做。每次呼叫是一個約 2 s 的子程序（匯入約 0.5 s、載入約 0.2 s、推論約 0.9 s），共用載入每次最多省約 1.1 s，在沒算過的幅度的 44 s 中最多省約一成，卻要處理啟動、逾時、關閉並長期佔用記憶體（這台電腦可用 2～3 GB）；與 Non-Goals「不新增常駐服務」一致。
- 3.8 關鍵格簡化：不採用。放寬曲線細分門檻能讓 Happy 的關鍵格少約一半、曲線轉換快 0.2～0.4 s，但 01_magician、人物 拷贝、人 的 Happy 附件四角差 0.55～0.70 px，超過 0.5 px 的一致性門檻；匯出維持現狀。
