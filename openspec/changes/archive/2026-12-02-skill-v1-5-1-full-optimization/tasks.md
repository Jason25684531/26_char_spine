# Tasks

每個工項完成的條件是括號裡的檢查通過。證據放在 `docs/acceptance/v1.5.1_final/`。

## 1. 動手前的調查（不改程式）

- [x] 1.1 全專案稽核（ponytail-audit），含模組依賴圖、刪除候選、寫死路徑清單 → `audit.md`（`audit.md` 附錄 A／B／C）
- [x] 1.2 效能基準：量測腳本 `scripts/release/perf.py`，以 `0ef6b91` 的工作樹量七個角色 → `performance/PERFORMANCE_BASELINE.json`、`.md`（含限制因素與依節省秒數排序的工項）（`PERFORMANCE_BASELINE.json` commit 0ef6b91、7 個角色；`.md`「瓶頸與證據」「優化項目（依可省秒數排序）」）
- [x] 1.3 七個角色的修復前缺陷清單（深淺背景、交界放大、唯讀品質檢查數字）→ `art/defects_before.json`、`.md`（33 筆，commit 252e31b）
- [ ] 1.4 依 1.1～1.3 的結果修正本提案中標「依實測」的決定，重跑 `openspec validate --strict`
  現況：決定已依實測做出並寫在 `performance/PERFORMANCE_REPORT.md`（MI-GAN 常駐不做、關鍵格簡化不採用、露出圈計算已優化），但 design.md 的 Open Questions 與「依實測」段落沒有改寫。

## 2. 清理（先刪再加）

- [x] 2.1 逐項確認稽核的刪除候選沒有引用後刪除；4.x 專用輸出路徑移除或改為歷史比對工具（每項留引用檢查紀錄）（`cleanup.md` 第一批 13c3a85、第二批 2e77eba；`spine_exporter._check_version` 只收 3.8.x）
- [ ] 2.2 修正稽核列出的寫死路徑
  現況：d5ece73 修了 build.cmd、assistant_evidence.py、test_install.py 的 C:\Software 路徑；稽核附錄 C 列的 `scripts/release/generalization.py:122、:138`（以資料夾名 26_char_spine 判斷）仍在，`cleanup.md` 沒有記錄保留原因。
- [x] 2.3 清理紀錄 → `cleanup.md`；受影響的測試全過後本機 commit（`cleanup.md`：第二批 270 passed、1 skipped；commit 13c3a85、2e77eba）

## 3. 核心安全（代理 A）

- [x] 3.1 `project_lock`：作業系統層級的專案寫入鎖放進核心；CLI 寫入指令與 Assistant 共用；移除 `.assistant.lock`（測試：兩個行程互擋、不同專案不互擋、唯讀不擋、強制結束後可再取得）（`tests/test_project_lock.py` 7 項；d1dfa60）
- [x] 3.2 交易快照縮到會被改寫的檔案；還原逐檔處理錯誤並回報（測試：範圍外的檔案不動、單一檔案寫不回時其他仍還原）（`test_rollback_never_touches_files_outside_its_scope`、`test_rollback_continues_when_a_file_is_locked_and_names_it`）
- [x] 3.3 一鍵生成納入「先存已發佈版本」的保護，生成兩次後還原回到第一次（測試）（`test_generate_twice_then_restore_returns_first_result`）
- [x] 3.4 Viewer 同步回 BLOCKED 時不回報為已套用；`assistant_history.json` 只留還存在的版本（測試）（`test_apply_params_viewer_blocked_is_not_success_but_spine_matches_params`、`test_by_history_keeps_only_versions_still_in_history`）
- [x] 3.5 局部補圖隔離：只重算指定部件；回傳 `affected`；`--expand` 才跨部件寫入；CLI 與 Assistant 都適用（測試：其他部件、`rig.json`、`animations.json` 逐檔雜湊不變；擴大時只多改 `affected`）（`tests/test_partial_repair.py` 前三項）
- [x] 3.6 局部修正後對該部件與相鄰部件做快速驗證，會露出空白時狀態不是通過（測試）（`test_neighbour_showing_empty_area_is_not_reported_as_pass`）
- [x] 3.7 唯讀 `quality.check` 與 `c2s check`；`refine` 改為呼叫它；快速與完整兩種模式（測試：檢查前後工作目錄雜湊與修改時間不變）（`test_check_writes_nothing_and_labels_its_mode`、`test_refine_report_includes_the_readonly_check`）
- [x] 3.8 缺陷檢測加強：浮空碎片、小型連通區域、動畫中交界細縫、半透明邊緣殘影，回報位置（測試：各一個合成案例）（`tests/test_quality_check.py` 碎片、殘影、細縫三項）
- [x] 3.9 多頁貼圖發佈中斷後的回復（測試：發佈到一半終止後重開，內容是完整的上一版或新版）（`test_publish_killed_midway_reopens_as_a_complete_version`、`test_killed_publish_recovers_to_exactly_the_old_version`）
- [x] 3.10 管線提供階段回呼，生成可在階段之間取消並回到生成前（測試）（`tests/test_generate_cancel.py`）

- [x] 3.11 核心 `deliver`：精簡交付資料夾與單一 `驗收摘要.md`；`c2s export --to`、`c2s run` 結尾與 Assistant 匯出共用（測試：檔案清單只有規定的項目、不含中間檔與歷史；兩個入口內容相同；v1.5.0 的工作目錄可匯出；Viewer 驗證通過）（`tests/test_deliver.py` 9 項）
- [x] 3.12 移除 `export --format` 與 `--spine-version` 等無作用選項（先 grep 引用，測試與文件同步）（`cleanup.md` 第二批；`tests/test_skill_docs.py`）

## 4. 效能與增量更新（代理 B）

- [x] 4.1 `incremental.py`：階段輸入表、`plan`、`update`；紀錄檔；`--no-cache`（測試：輸入沒變全部沿用；改圖層則下游重做；演算法版本變則重做）（`tests/test_incremental.py` 前四項；d35e8ef）
- [x] 4.2 純速度調整只改時間（測試：圖層、露出範圍資料、貼圖頁雜湊不變；長度正確）（`test_speed_only_keeps_layers_rings_and_pages_and_scales_time`）
- [x] 4.3 露出範圍以動畫為單位快取；幅度變動只重算該動畫；新圈沒有超出已補範圍就不補圖（測試：其他動畫沿用；幅度變小不補圖）（`test_energy_change_recomputes_only_that_animation_and_shrinking_back_does_not_inpaint`）
- [x] 4.4 貼圖頁內容沒變不重寫；匯出只寫有變的檔案（測試）（`test_unchanged_atlas_pages_and_json_are_not_rewritten`）
- [x] 4.5 增量與完整兩條路徑輸出逐位元相同（測試：七個角色中至少兩個的實際資料＋合成角色）（`performance/INCREMENTAL_GATE.json` 人物 拷贝、01_magician passed；`test_incremental_and_full_redo_are_byte_identical`）
- [x] 4.6 Assistant 的參數套用改走增量更新；多參數一次交易一次同步；進度回報階段、秒數與是否沿用（`test_apply_params_speed_only_reuses_exposure_and_cancel_stops`、`test_progress_shows_plain_stage_elapsed_and_reused`）
- [x] 4.7 依基準決定並實作（或記錄不做的理由）：露出範圍計算本身的優化、模型共用載入（`PERFORMANCE_REPORT.md`「做了什麼」第 5 項與「決策紀錄」；`performance/MIGAN_BENCH.json`）
- [x] 4.8 原型：3.8 關鍵格簡化能否通過一致性門檻；通過才採用，否則記錄（`performance/KEYFRAME_PROTOTYPE.json` all_pass=false，不採用）
- [x] 4.9 解析快取（鍵、失效、只存通過驗證的結果、手動重新解析）與 Agent 呼叫次數紀錄（測試：命中不呼叫、內容不同不命中、提示版本變則失效、驗證失敗不寫入）（`test_cache_hit_makes_no_agent_call`、`test_cache_misses_for_different_content_or_prompt_version`、`test_failed_validation_is_not_cached`、`test_reanalyze_bypasses_cache`）
- [x] 4.10 缺陷清單與回修紀錄的格式、根因對應重做階段的表、同根因合併、預算與續跑、無效策略不重試（測試）（`tests/test_repair_log.py` 6 項）
- [ ] 4.11 以同一支腳本量優化後的數字（每項至少 10 次，前後交錯）→ `PERFORMANCE_FINAL.json`、`PERFORMANCE_REPORT.md`、前後比較圖與階段耗時圖
  現況：四個檔與兩張圖都有，前後交錯；但只有「只改速度」量滿 10 次，其他情境 5～7 次（FASTCHECK 5＋5）；報告仍標「草稿」，替換部件一列還是快速驗證優化前的 220 s，01_magician 替換部件沒有數字。

## 5. Assistant 介面與 Provider（代理 C）

- [x] 5.1 手動批次套用：暫存值、Pending／Processing／Applied／Failed、「套用參數並同步 Viewer」、放棄修改、恢復預設（offscreen 測試：拖四個滑桿不啟動工作、套用只執行一次）（`test_sliders_only_change_pending_until_apply_runs_one_job`、`test_discard_returns_to_applied_and_defaults_resets`、`test_batch_being_applied_is_processing_not_pending`）
- [x] 5.2 選用自動同步：停手 1.5 秒、拖曳中不觸發、同步中再調只補跑一次（測試）（`test_auto_sync_waits_for_pause_never_while_dragging_and_merges`、`test_auto_sync_during_job_runs_one_followup_with_latest`）
- [x] 5.3 進度區：白話階段、已等秒數、沿用標示、取消、重試；關閉視窗時先確認（測試）（`test_progress_shows_plain_stage_elapsed_and_reused`、`test_failed_apply_keeps_pending_for_retry`、`test_close_while_job_running_asks_first`）
- [x] 5.4 主畫面不出現命令列指令與例外名稱；品質檢查結果與錯誤訊息白話化；進階紀錄預設收合（測試：畫面文字不含 `c2s`）（`test_main_window_never_shows_commands_paths_or_exception_names`、`test_main_screen_never_shows_tool_names_pids_locks_or_raw_metrics`）
- [x] 5.5 Provider 設定頁：選擇、可用性檢查、逾時、重試、模型；設定存使用者設定目錄（測試）（`test_provider_settings_persist_and_reject_bad_values`、`test_provider_dialog_saves_choice_and_shows_status`）
- [x] 5.6 指定 Provider 失敗不改用另一家；自動模式依序；第一次送圖前同意（測試）（`test_explicit_provider_failure_never_calls_the_other`、`test_auto_tries_agents_in_order`、`test_auto_never_sends_the_image_to_an_ai_without_consent`）
- [ ] 5.7 Codex 改唯讀沙盒、由本機寫檔；Agent 沒有新輸出判為失敗；提示走標準輸入後對 Codex 實測
  現況：前三項有測試（`test_agents_get_read_only_access_and_local_code_writes_validated_json`、`test_no_new_output_fails_and_old_parts_json_is_untouched`、`test_agent_prompt_goes_through_stdin_and_unsafe_paths_are_refused`）；「對 Codex 實測」沒有本輪的證據檔（UI 驗收寫明沒有呼叫 Claude／Codex）。
- [x] 5.8 局部補圖的影響範圍提示與「一併更新相鄰部件」；重新解析入口（`test_replace_part_offers_to_update_neighbours`、`test_reanalyze_bypasses_cache`）
- [x] 5.9 沒有任何 Agent 時既有角色的功能全部可用（測試）（`test_every_non_ai_feature_works_without_any_agent`、`test_existing_character_works_with_no_agent_installed`）
- [x] 5.10 `API.md` 更新（7849927、f71673c）

## 6. 美術修復（代理 D 與兩位獨立審查者）

- [ ] 6.1 修復工作區：把七個角色與 04～06 的資料複製到 `output/v1.5.1/characters/`，確認舊輸出雜湊基準
  現況：10 個角色已在 `output/v1.5.1/characters/`；找不到舊輸出雜湊基準的證據檔。檔案時間顯示 `output/v1.5.0/acceptance/人` 有 217 個檔在 11-30 20:23–20:25（0ef6b91 之後、本提案第一個 commit 之前）被寫過。
- [x] 6.2 Walk 動作定義加入踏步與重心轉移；Idle、Happy、Shake 依缺陷清單調整（測試：循環首尾相同；幅度峰值不低於修改前）（d11f02a；`tests/test_motions.py` `test_walk_is_a_loop_with_alternating_feet`、`test_walk_peaks_are_not_lower_than_v1_5_0`）
- [x] 6.3 逐角色修復循環：依缺陷清單以遮罩、重疊、關節、局部補圖修復 → 重新匯出 → 快速驗證 → 記錄到 `repair_history.json`（七個角色）（`output/v1.5.1/characters/<組>/<角色>/repair_history.json`、`defects.json` 七個都在）
- [x] 6.4 每個角色完整驗收＋官方 3.8.99 runtime 一致性（`art/final_verification.md`：10 個角色在 5f1d2ee 上完整 check／validate，24 段 parity 全 PASS）
- [ ] 6.5 官方 Viewer 背景播放擷取：10 個角色 24 段動畫，深淺背景、交界放大、前後對照
  現況：`viewer/viewer_evidence.md` 24 段 PASS（commit 5f1d2ee，接觸表、GIF、上半身 2×、與 v1.5.0 前後對照）；淺色背景 Viewer 3.8.99 做不到（只有算圖器的 sheet_light），沒有針對交界的放大；31 次啟動有 6 次搶到前景（05_／06_ idle）；擷取腳本 `viewer_evidence.py` 仍是未提交修改。
- [ ] 6.6 兩位獨立審查者各自判定；不一致的重新擷取複審；未通過回到 6.3
  現況：沒有審查者判定檔（進行中）；`final_verification.md` 中多數角色 visual_review 仍是 NOT_TESTED。
- [x] 6.7 04～06 回歸：修改前後完整驗收與畫面比對，無新增缺陷（`art/final_verification.md` 04_jester、05_、06_ 各段「沒有新缺陷」）
- [x] 6.8 每段動畫的完整循環 GIF 或 MP4、關鍵影格與 Contact Sheet；修復前後對照圖（`output/v1.5.1/characters/*/*/preview/*.gif`；`<專案上層>\art_work\after\<角色>\<動畫>\sheet_dark.png`、`sheet_light.png`、`ba\`）
- [x] 6.9 修復報告：每個缺陷標示已修復或未修復並附證據 → `art/repair_report.md`（實際檔名 `art/repair_report_interview.md`、`art/repair_report_additional.md`，33 筆都有結論）

## 7. Skill、打包與文件（代理 E）

- [x] 7.1 SKILL.md、references、scripts、CLI 說明、install.ps1 更新到 v1.5.1（速度與幅度、批次更新、Viewer、局部補圖與擴大、唯讀檢查、還原、專案鎖、Provider、限制）；逐一確認文件中的指令存在（7e4cdb9；`tests/test_skill_docs.py`）
- [ ] 7.1a SKILL.md 主流程只列日常指令（每種情境一條），進階選項移到 references；精簡後由獨立工作階段照文件實跑一次
  現況：主流程已是每種情境一條（7e4cdb9，SKILL.md「日常操作」表，進階在 `references/advanced.md`）；獨立工作階段照文件實跑沒有證據（自然語言入口仍在跑）。
- [x] 7.2 版本號統一為 1.5.1；打包 `character-to-spine-v1.5.1.zip`（內容掃描）（`__version__ = "1.5.1"`；`dist/character-to-spine-v1.5.1.zip` 由 `build_skill.py` 掃描後產生，`output/v1.5.1/assistant_build.json` 記 commit 5f1d2ee）
- [x] 7.3 安裝包加入 Qt／PySide6 LGPLv3 全文與第三方授權檔；`LICENSES.md` 更新 〔由 v1.5.2 的對應工項完成〕
  現況：LGPLv3、GPLv3、Python 與 7 個套件的授權全文已附（`release/clean_install.md` B6 PASS）；Qt 內部第三方元件聲明缺（B7 FAIL），`LICENSES.md` 沒列 typing_extensions（B8 FAIL）。
- [ ] 7.4 路徑可攜性掃描與實測（自訂安裝位置、中文與空白、專案搬移、指定既有工具、空的使用者設定目錄、不同磁碟或 BLOCKED）
  現況：內容掃描 PASS（`release/clean_install.md` B3–B5）、中文空白的自訂安裝位置 PASS（I3）、隔離設定檔首次啟動 PASS（A1）、Skill 指定既有 jar PASS（K1）、專案搬移只有測試；APP 環境頁「指定既有」沒按過，第二顆磁碟沒有實測也沒記 BLOCKED。
- [x] 7.5 使用說明（實際截圖）與架構說明書（依最終程式，含效能圖表與快取流程圖）、美術修復報告 → 三份 PDF，逐頁檢查排版 〔由 v1.5.2 的對應工項完成〕
  現況：Architecture、User-Guide 兩份 PDF 在 `output/v1.5.1/Documentation/`；Visual-Report PDF 沒有；沒有逐頁排版檢查紀錄。
- [x] 7.6 README、CHANGELOG 更新（f0867c4）

## 8. 定版與驗收（同一個最終 commit）

- [ ] 8.1 deslop；本機 commit 為交付 commit
  現況：沒有本輪 deslop 紀錄（第二批清理的程式整理在 2e77eba，之後還有 30 多個 commit）；驗證期間 HEAD 由 5f1d2ee 變成 ec27066（09:42），09:47 時 viewer_bridge.py 又有未提交修改，交付 commit 未定。
- [x] 8.2 完整回歸（可續跑，記錄 commit），失敗修正後整輪對新 commit 重跑 〔由 v1.5.2 的對應工項完成〕
  現況：5f1d2ee 完整回歸 789 passed、0 failed、1 skipped，60 個測試檔（`output/test_runs/v1.5.1_final_5f1d2ee.json`）；但 JSON 裡沒有 commit 欄位（只在檔名），且之後的 ec27066 改了 src，要對交付 commit 整輪重跑。
- [ ] 8.3 架構整併的非預期變更檢查：整併前後對同一份設計資料的逐格與算圖比對（既有門檻）
  現況：只有部分比對（INCREMENTAL_GATE、新舊 expose 與 quality.check 結果相同、3a9bfd1→5f1d2ee 重建逐位元相同）；沒有 0ef6b91 對交付 commit 的逐格與算圖比對報告。
- [x] 8.4 重建 Setup.exe 與可攜版；內容掃描；保留舊安裝包 〔由 v1.5.2 的對應工項完成〕
  現況：5f1d2ee 已重建並掃描 PASS（`output/v1.5.1/assistant_build.json`、`release/clean_install.md` B1–B5），舊 RC 在 `output/v1.5.1/_previous_rc/`；但這版的 `--selftest` 會失敗（S1、S2），修正在 ec27066，要用交付 commit 重建。
- [ ] 8.5 Clean Install：最終 Setup.exe（安裝、首次啟動、開啟角色、Viewer、批次同步、局部補圖、還原、匯出、解除安裝）與最終 Skill 包
  現況：`release/clean_install.md`（5f1d2ee 的安裝包）28 PASS、5 FAIL、2 NOT_TESTED：`--selftest` 失敗（S1、S2）、背景 Viewer 蓋住其他視窗（A4b）、Qt 第三方聲明缺（B7）、LICENSES.md 缺 typing_extensions（B8）；修正後要對交付 commit 的安裝包重跑。
- [ ] 8.6 真實視窗驗收（背景）：至少兩個角色，含批次同步、自動同步、取消、Provider 設定頁；補齊生成中與缺元件的截圖
  現況：`ui/acceptance.md` 兩個角色 48 步（47 PASS、1 FAIL），但跑在 3a9bfd1；FAIL 與其他 9 項問題之後才修（33ce891 等），要對交付 commit 重跑。
- [ ] 8.7 五個自然語言入口：Claude Code 與 Codex 各自獨立工作階段（不可用記 BLOCKED）
  現況：沒有證據檔（進行中）。
- [ ] 8.8 獨立 UI 審查（美術角度）與獨立程式審查
  現況：本輪的審查報告不在磁碟上，只有合併進來的修正（0e69801、6233efd）；`docs/acceptance/v1.5.1/` 的兩份是 11-30 舊 RC 的。
- [ ] 8.9 `/openspec-verify-change` 與 `/ponytail:ponytail-review`；處理 CRITICAL 與必須修正後，受影響的 8.x 重跑
  現況：verify 已做（`openspec_verify.md`），CRITICAL 未處理；ponytail review 沒有證據。
- [ ] 8.10 `gates.json`、`RELEASE_GATE.md`、`qa_matrix.json`、`ACCEPTANCE_REPORT.md`、`SHA256SUMS.txt`
  現況：`v1.5.1_final/` 底下都沒有；`output/v1.5.1/` 的 RELEASE_GATE.md、ACCEPTANCE_REPORT.md 是 11-30 舊 RC 的。
- [ ] 8.11 組成 `Character-to-Spine-v1.5.1/` 交付結構並打包 Full-Release（有必要 Gate 未過則檔名標 RC）；最終本機 commit；五項回報
  現況：沒有交付結構與 Full-Release zip。

## 9. 承接舊提案的未完成項目（對應到上面的工項）

- [ ] 9.1 v1.5.0：完整回歸整輪重跑（→ 8.2）
  現況：同 8.2。
- [ ] 9.2 v1.5.0：自然語言 (c) 只修一個部件 FAIL、(d) 未跑（→ 3.5、8.7）
  現況：(c) 的根因已由 3.5 修好並有測試；自然語言實測等 8.7。
- [ ] 9.3 v1.5.0：最終 ZIP 的 Clean Install、verify 的 CRITICAL（→ 8.5、8.9）
  現況：等 8.5、8.9。
- [ ] 9.4 v1.5.1：安裝後的 exe 實跑與 Clean Install 需對重建後的安裝包（→ 8.4、8.5）
  現況：5f1d2ee 的安裝包已實跑（見 8.5，5 FAIL），要對交付 commit 重建後再跑。
- [ ] 9.5 v1.5.1：獨立 UI 審查未通過的四項（進度與秒數、不出現指令、白話結果、缺的截圖）（→ 5.3、5.4、8.6、8.8）
  現況：5.3、5.4 已有測試；8.6 要對交付 commit 重跑，8.8 沒有報告。
- [ ] 9.6 v1.5.1：README、CHANGELOG、LICENSES、授權全文（→ 7.3、7.6）
  現況：README、CHANGELOG 已更新（f0867c4）；授權缺 Qt 內部第三方聲明（見 7.3）。
- [x] 9.7 v1.5.1：程式審查必須修正第 2 項（共用鎖）與應該修正第 7、10、11、12 項（→ 3.1、3.2、3.4、5.7）（`tests/test_project_lock.py`；`test_apply_params_viewer_blocked_is_not_success_but_spine_matches_params`；`test_agents_get_read_only_access_and_local_code_writes_validated_json`；`test_snapshot_only_reads_stage_outputs`；`test_by_history_keeps_only_versions_still_in_history`）
- [ ] 9.8 v1.5.1：10 個既有角色逐一以 Assistant 開啟；多頁貼圖同步與還原的實測（→ 8.6、3.9）
  現況：UI 驗收只開了 2 個角色；多頁貼圖只有測試（`test_restore_brings_back_removed_pages`、`test_publish_killed_midway_reopens_as_a_complete_version`），沒有實機紀錄。
- [ ] 9.9 兩份舊提案在本提案驗收完成後標示為由本提案取代
  現況：兩份舊提案仍在 `openspec/changes/`，未標示（等本提案驗收完成）。

## 10. 最終修復與發布（2026-12-01 追加，同一個 change）

- [x] 10.1 還原被改動的歷史輸出（`output/v1.4.1/src`、`output/v1.5.0/acceptance/人`）：先完整備份、確認副本可信、還原後出差異與雜湊報告（`docs/acceptance/v1.5.1_final/restore/`）（v1.4.1/src 以雜湊清單驗證後完全還原；v1.5.0 的「人」換回 48 個檔，其中 30 個只有時間佐證，11 個沒有證據未還原；報告 restore/restore_report.md）
- [x] 10.2 Ponytail 審查剩餘第 3～8 項修正並附測試；deslop（commit de0303d，相關 12 個測試檔 197 通過）
- [x] 10.3 透明像素驗收改為三種遮罩（Protected／Required Fill／Allowed Transparency），五個正反案例測試；其他門檻不變 〔由 v1.5.2 的對應工項完成〕
  - 已做：三種遮罩與五個案例測試（406c28c）。未完成：獨立審查證實規則對換過的圖層太寬；修正在 0f890a5，未納入 release commit 1085970
  - 待補：0f890a5 已於 2026-12-01 合併進 feat/v1-5-1-full-optimization 與 main（63d2362），合併後依使用者指示尚未跑測試；分支上 6 個相關測試檔 103 通過。下一步：對 63d2362 跑整輪回歸
- [ ] 10.4 Walk 步態在核心重建：左右腳前後交替、落地、重心轉移、兩次起伏（測試：腳的前後位置換號且反相、隨時有一腳貼地、循環閉合、Idle／Happy 不變）
  - 已撤回（1085970）：新步態讓雙腳交替，但支撐腳陷入地面 1.53～1.55%，超過 0.2% 門檻。保留在分支 feat/v1-5-1-walk-gait
  - 2026-12-01 Final Consolidation W 線（9f9a233，已併入 2682822）：接地改量腳底最低點、關節不再下拉，10 個角色腳底陷入 ≤0.04%；人物 拷贝、预中奖、05_、06_ 原圖兩腳不等高仍未通過（art/walk_gait.md）
- [x] 10.5 混合補圖實驗（02_cat_girl 貓掌後髮束）：現有結果、See-through、MI-GAN、Codex ImageGen（最多 3 個候選）並排比較，報告在 `art/hybrid_fill_experiment.md`（art/hybrid_fill_experiment.md、hybrid_fill_experiment_03.md；02 採用，03 手套區採用）
- [x] 10.6 結構問題：转场2 髮束（根部、骨架、袖子的相對位移量測，最多 3 次結構嘗試）；人物 拷贝 肩膀空隙（原圖與動畫中的空隙面積比較）（兩項都量測後判定不可修或原圖設計；repair_report_interview.md 第四、五輪）
- [x] 10.7 Viewer 在隔離桌面執行並擷取（不得出現在使用者桌面的前景）；做不到則該項 BLOCKED（commit ecc8b30；前景取樣 0 次）
- [x] 10.8 改過的動畫重新做 Viewer 實播擷取與兩位獨立審查；未重審的不沿用舊結論（02、03 四段與人物 拷贝 Walk 在隔離桌面重拍並由兩位複審；rereview_A/B）
- [ ] 10.9 固定 release commit：整輪回歸、重新打包（Setup、Portable、Skill）、Clean Install、授權檔核對
  - 已做：release commit 1085970 的打包、Clean Install（30 通過、1 失敗、1 未測）、整輪回歸。未做：五個自然語言入口、真實視窗 48 項重跑
- [ ] 10.10 三份 PDF 依最終版重出並逐頁檢查；Gate 文件、驗收報告、發布資料夾與 `Character-to-Spine-v1.5.1-Full-Release.zip`（必要 Gate 未全過則檔名與文件標 RC）
  - 已做：三份 PDF、Gate 文件、發布資料夾與壓縮包（標 RC）。未達成：必要 Gate 沒有全過
