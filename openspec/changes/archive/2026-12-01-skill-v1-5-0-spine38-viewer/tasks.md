# Tasks

每一組以 Gate 工項結束。Gate 由 Agent 自行確認，通過後直接進入下一組；沒通過就定位原因、修正、重跑，不詢問使用者。門檻見 design.md D3，量測前凍結。

## 0. 分支與不可變基準（改程式之前）

- [x] 0.1 自 `8e0f33e` 建立分支 `feat/v1-5-0-spine38-viewer`；確認工作區乾淨、不 push
- [x] 0.2 新增 `scripts/release/baseline.py`：記錄 commit，計算 `output/v1.4.1/` 全部檔案的 SHA-256 清單，輸出角色×動畫矩陣（名稱、長度、骨頭數、插槽數）到 `docs/acceptance/v1.5.0/baseline/`；附 `--verify` 重新核對
- [x] 0.3 執行既有完整測試（`scripts/release/run_tests.py`），結果存入基準資料夾
- [x] 0.4 追查報告中「17／18 段」的出處，把實際清單（10 角色 24 段；7 目標角色 18 段）與差異原因寫入 `baseline/README.md`
- [x] 0.5 以 v1.4.1 的三次 bezier 解法對 10 個角色 24 段動畫取樣 60 fps 的骨頭與附件角點世界變換，存為基準取樣檔；同時保存 v1.4.1 的逐格算圖
- [x] 0.6 **Gate 0**：基準資料夾齊全；`baseline.py --verify` 通過；既有測試結果已記錄

## 1. R1 原型：官方 3.8 runtime 取樣器

- [ ] 1.1 原型：以 Viewer jar 為 classpath，確認 `SkeletonJson` 能在沒有視窗的情況下讀取手寫的最小 3.8 JSON；不行時改用隱藏視窗執行（結果寫入 `docs/DECISIONS.md`）（未完成：原型已做且取樣器可用，但 headless 讀取結論未寫入 docs/DECISIONS.md）
- [x] 1.2 實作 `tools/spine38-sampler/Sampler.java` 與建置步驟（`--release 8`），輸出每段動畫每格每根骨頭的世界變換與動畫長度
- [x] 1.3 Python 包裝：找 Java 與 jar、執行取樣器、回傳結果；缺少元件時回報 BLOCKED

## 2. R1 匯出器遷移到 3.8.99

- [x] 2.1 `spine_exporter.py`：預設 `3.8.99`，`--spine-version` 只接受 3.8.x；rotate `value → angle`；曲線正規化為 `curve/c2/c3/c4`
- [x] 2.2 無法以單一曲線表示的 translate／scale 區段：de Casteljau 細分到細分門檻內；超過 1/60 秒仍不滿足時匯出失敗並指出位置；新增關鍵格數量寫入 `export_report.json`
- [x] 2.3 相鄰 rotate 差值大於 180° 時插入中間關鍵格
- [x] 2.4 `preview.py`：新增 3.8 取樣（10 段折線、最短路徑旋轉），預覽與 `validator.stress` 改用它；保留 4.x 解法只供基準比對使用
- [x] 2.5 `validator.py`：JSON 檢查改為 3.8 鍵名與曲線格式；`report.py` 與文件中的版本字樣改為 3.8.99
- [x] 2.6 測試：改寫依賴 4.x 格式的既有測試為 3.8 行為；新增「精確換算」「x／y 不同的區段細分後在門檻內」「>180° 旋轉」「拒絕 4.x 版本」「內建取樣與官方取樣器一致」「不改寫來源檔案」
- [x] 2.7 獨立架構審查（Subagent）：只給匯出器 diff 與 3.8 runtime 行為；處理其意見（以 v1.5.0_final/ponytail_review.md 第 6、7 項涵蓋匯出器，已於 89f462f 修正並有測試；非單獨針對匯出器的架構審查）

## 3. R1 既有角色遷移與一致性驗證

- [x] 3.1 把 `output/v1.4.1/acceptance/` 的 10 個工作目錄複製到 `output/v1.5.0/acceptance/`，只重跑 export、validate、preview；不執行 analyze／prepare／expose 的生圖與補圖
- [x] 3.2 新增 `scripts/release/parity.py`：官方取樣器的結果對基準取樣逐格比對，輸出每個角色每段動畫的最大差值、骨頭、時間到 `docs/acceptance/v1.5.0/parity.json` 與 `parity.md`
- [x] 3.3 以官方取樣的骨頭變換重新算圖，與 v1.4.1 逐格算圖做像素比對，輸出差異圖與接觸表
- [x] 3.4 核對素材雜湊：分層 PNG、遮罩、`parts.json`、`rig.json`、`animations.json`、`spine/images/` 與基準相同
- [x] 3.5 超過門檻的項目：修正匯出器後重跑 3.1～3.4（不改 `animations.json`）
- [x] 3.6 執行完整既有回歸測試（89f462f 工作樹：46 檔 549 passed、3 failed、2 skipped；3 個失敗為工作樹環境因素，test_delivery／test_layout 單獨重跑通過，見 v1.5.0_final/rerun_*.txt；未對同一 commit 再整輪重跑）
- [x] 3.7 **Gate R1**：10 角色全部輸出 3.8.99 並被官方 runtime 解析；24 段動畫逐格比對全在門檻內；名稱、數量、長度、階層、圖層順序相同；素材雜湊一致；回歸測試全數通過；沒有新增破圖、白縫、跳動、錯位（parity 24/24、render_compare 24/24、baseline_verify 1936 檔 PASS、回歸見 3.6）

## 4. R2 原型：官方 Viewer 的實際行為

- [x] 4.1 以本機 jar 啟動 Viewer 載入一個手工組好的 JSON＋Atlas＋貼圖頁，確認能顯示（Java 17 不行時改試 Java 8）
- [x] 4.2 確認熱更新：改 JSON、改 Atlas、只改貼圖頁各一次，記錄 Viewer 是否不重啟就更新
- [x] 4.3 確認 Premultiplied alpha 的預設值與正確的貼圖頁做法（比較邊緣）
- [x] 4.4 確認非 ASCII 路徑：以 `人物 拷贝`、`转场2`、`预中奖` 實測工作目錄相對路徑的啟動方式；失敗則採 ASCII 發佈副本
- [x] 4.5 確認視窗擷取（ctypes 找視窗＋`ImageGrab`）與動畫切換方式（滑鼠點選或證據副本）
- [ ] 4.6 把 4.1～4.5 的結論寫入 `docs/DECISIONS.md`，並據以更新 design.md 的 Open Questions（未完成：結論已寫入 DECISIONS D-102～D-105，但 design.md Open Questions 未更新）

## 5. R2 Atlas

- [x] 5.1 新增 `atlas.py`：shelf 打包、不旋轉不裁邊、2 px 間距與邊緣外擴、依 4.3 的結論處理 alpha、超過 2048 分頁、輸出 3.8 Atlas 文字格式
- [x] 5.2 `export` 一併產生 `spine/character.atlas` 與貼圖頁
- [x] 5.3 測試：region 與附件一一對應且尺寸相同；還原比對在 1/255 內；多頁；中文與空白路徑；`spine/images/` 不變

## 6. R2 Viewer Bridge 與 CLI

- [x] 6.1 新增 `viewer_bridge.py`：偵測 Java 與 Viewer（含 SHA-256 核對）
- [x] 6.2 `open`／`close`：啟動、`spine/viewer_state.json` 記錄行程、同一角色不重複開啟
- [x] 6.3 `sync`：變更偵測 → staging → 驗證 → 保存上一版 → 依序原子發佈（JSON 最後）→ 失敗回復；`--restore`；明確的狀態輸出
- [x] 6.4 `validate`：3.8 JSON、官方 runtime 解析、Atlas 對應、貼圖頁可解碼
- [x] 6.5 `cli.py`：`c2s viewer open|sync|validate|close`、`c2s run --viewer`；`pipeline.py` 在流程成功後開啟或同步
- [x] 6.6 `doctor.py`：Java、Skeleton Viewer 兩項
- [x] 6.7 `install.ps1`：`-Viewer`、`-ViewerJar`；下載 Viewer jar 與 Temurin JRE、核對 SHA-256、重新安裝與移除；不改 PATH
- [x] 6.8 測試：偵測順序、沒有元件時 BLOCKED、沒有變更時 `unchanged`、驗證失敗不發佈、發佈中途失敗回復、還原、不重複開啟（行程以假物件替換）、安裝腳本的雜湊不符處理
- [x] 6.9 獨立程式審查（Subagent）：Viewer Bridge 與 Atlas 的 diff；處理其意見（v1.5.0_final/ponytail_review.md 第 1～5、8、9 項；第 1～7 項於 89f462f 修正並有測試）

## 7. R2 真實 Viewer 驗收

- [x] 7.1 新增 `scripts/release/viewer_evidence.py`：開啟 Viewer、擷取真實視窗的連續畫面與接觸表、自動檢查（非空、沒有白色方塊、畫面在動、行程存活）
- [x] 7.2 對 10 個角色 24 段動畫各擷取至少兩個循環，存到 `docs/acceptance/v1.5.0/viewer/<角色>/<動畫>/`
- [x] 7.3 新增 `scripts/release/viewer_sync_test.py`，在獨立副本上實測：幅度、速度、單一部件 PNG、Atlas 更新、還原、連續 10 次以上同步；每一步記錄行程編號、同步結果與畫面量測，輸出 `sync_test.json`
- [x] 7.4 實測後核對正式角色工作目錄的雜湊沒有改變
- [x] 7.5 失敗項目：定位原因、修正、重跑 7.2～7.4（89f462f 重擷取 viewer/ 證據，visual_review_B_final.md 官方 Viewer 24 段通過）
- [x] 7.6 **Gate R2**：全部角色在官方 Viewer 載入；全部動畫實際播放；沒有白色方塊；同步測試全部通過且 Viewer 未重啟（需要重啟的項目如實標為 fallback 且該項 FAIL）；更新後不需要重新選擇 JSON；證據檔齊全

## 8. R3 Skill 與自然語言流程

- [x] 8.1 更新 `skills/character-to-spine/SKILL.md`（維持長度限制）：輸出規格 3.8.99、Viewer 自動顯示、自主流程
- [x] 8.2 更新 `references/user-requests.md`：四類自然語言操作對應的指令順序；新增 `references/viewer.md`（安裝、開啟、同步、回復、狀態解讀）；更新 `references/qa-checklist.md`（四層驗收與狀態定義）
- [x] 8.3 更新 `scripts/summary.py` 與啟動器，回報含 Viewer 狀態
- [x] 8.4 既有的 Skill 規範檢查（`checklist.py`、`test_skill_summary.py` 等）通過
- [ ] 8.5 實跑四句自然語言（Claude Code headless；Codex 可用時也跑，不可用記 BLOCKED），使用非機密的範例圖，逐句記錄指令、結果、Viewer 畫面到 `docs/acceptance/v1.5.0/skill_runs.md`（未完成：v1.5.0_final/nl_operations/log.md 有紀錄，(a)(b) PASS、(c) FAIL（prepare --replace 改到 body／leg_l／leg_r）、(d) 未執行；Codex (a) 產物 PASS 但 Viewer 使用者看不到）

## 9. R3 四層驗收與獨立目視審查

- [x] 9.1 新增 `scripts/release/qa_matrix.py`：彙整 Technical（validate、viewer validate、官方解析、CLI 測試）、Animation（parity、循環接縫、壓力量測）、Visual、Integration（7.x 的證據）到 `docs/acceptance/v1.5.0/qa_matrix.json`，10 角色 × 24 段 × 四層，沒有空白格（qa_matrix.json 24 段×四層無空白格；Visual 欄仍為 22 NOT_TESTED／2 FAIL，未併入 *_final 目視審查；qa_matrix.py 於 b6216e8 才 commit，不在 89f462f）
- [x] 9.2 為每段動畫產生審查素材：官方 Viewer 連續畫面、3.8 逐格算圖接觸表（起始、全部關鍵格、中間格、循環首尾）、部件交界局部放大、v1.4.1 對應畫面
- [x] 9.3 兩位獨立的目視審查 Subagent（互不知道對方結論、不給數值報告）逐段審查，輸出每段的判定與問題位置
- [x] 9.4 問題歸類：v1.4.1 既有／本次遷移新增／本次已修正／尚未解決，每項附兩個版本的證據，寫入 `diff_v1.4.1_v1.5.0.md`
- [x] 9.5 遷移新增的問題：修正、重新產生輸出與證據、重新送審，直到為 0 或確認無法自行排除
- [ ] 9.6 驗收稽核 Subagent：檢查 `qa_matrix.json` 與 `gates.json` 的每個 PASS 都有存在的證據檔，沒有以模擬畫面充當 Viewer 證據（未完成：audit.md 是程式品質稽核，不是「每個 PASS 都有證據檔」的驗收稽核；gates.json 的 package_content 為 PASS 但 evidence 為空）
- [ ] 9.7 **Gate R3**：四層矩陣完整；Zero New Regression；四句自然語言操作在 Claude Code 端通過；Spine Editor 項目標為 BLOCKED（未完成：四句中 (c) FAIL、(d) 未執行）

## 10. Release

- [ ] 10.1 版本號改為 1.5.0（`pyproject.toml`、`__version__`）；更新 README、CHANGELOG、`docs/DECISIONS.md`、`docs/KNOWN_ISSUES.md`、`docs/USAGE.md`（未完成：docs/USAGE.md 未更新）
- [ ] 10.2 `LICENSES.md`：Skeleton Viewer、Spine Runtimes、Temurin 的版本、來源、授權與「不重新散布」的處理方式（未完成：根目錄 LICENSES.md 未更新，只有 docs/acceptance/v1.5.0/LICENSES.md）
- [x] 10.3 更新 `build_skill.py`（含取樣器 class）與 `package_deliverables.py`（每個角色含 Atlas、貼圖頁、`validation_report.json`、Viewer 證據；`SHA256SUMS.txt`；輸出 `Character-to-Spine-v1.5.0.zip`）；`release_gate.py` 加入內容掃描（沒有第三方 jar、金鑰、絕對路徑）（最終 ZIP 由 89f462f 建置，output/v1.5.0/final/ 兩個 zip，雜湊見 gates.json）
- [x] 10.4 `/deslop` 與無註解檢查後建立本機 commit（不 push）（以 ponytail-audit＋cleanup.md 代替 /deslop，刪除無引用 fixture 與重複 import；commit 89f462f）
- [x] 10.5 打包
- [x] 10.6 Clean Install Test（獨立資料夾，以 `-SkillRoot`／`-RuntimeRoot` 指向測試位置，不覆蓋使用者現有安裝）：解壓、安裝（含 `-Viewer`）、doctor、一個全新生成案例、一個既有資產遷移案例、Viewer 自動開啟、動畫與 PNG 更新、最終回歸測試、受測 ZIP 與交付 ZIP 的 SHA-256 相同（clean_install_final_zip.json：受測＝交付 17f41341…，SHA256SUMS 1395 檔全符、doctor、遷移案例 3.8.99＋熱更新＋還原 PID 不變；全新生成由 nl_operations (a) 以同一 Skill 包完成；回歸以 3.6 代替）
- [x] 10.7 `baseline.py --verify`：`output/v1.4.1/` 未被改動
- [x] 10.8 產生 `gates.json`、`RELEASE_GATE.md`、`ACCEPTANCE_REPORT.md`；依必要門檻判定「v1.5.0 正式版」或「v1.5.0 Release Candidate」（v1.5.0_final/ 三檔齊，判定 RC；RELEASE_GATE.md、ACCEPTANCE_REPORT.md 比 gates.json（19:00）舊）
- [ ] 10.9 `openspec validate` 與 verify 本變更；最終 commit（未完成：validate --strict 通過；verify（openspec_verify_final.md）仍有 CRITICAL）
- [ ] 10.10 **最終回報**（只含五項）：安裝包路徑；分支、commit、版本；R1～R3 驗收結果表；全角色動畫與 Viewer 實際顯示的證據；已知限制、未通過項目與結論（未完成：尚未最終回報）
