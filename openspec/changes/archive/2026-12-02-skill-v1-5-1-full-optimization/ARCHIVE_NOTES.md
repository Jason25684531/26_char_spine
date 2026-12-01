# 封存標註：skill-v1-5-1-full-optimization

封存日期：2026-12-02（依使用者指示「先同步後封存、有疑義則標註後封存」，三個 change 一併封存）。

## 封存時的工項完成數

57／86 完成，29 項未完成（使用者已知情並要求封存）。

## 未完成工項（編號、一句現況，取自 tasks.md）

- 1.4 依 1.1～1.3 的結果修正本提案中標「依實測」的決定，重跑 `openspec validate…：決定已依實測做出並寫在 `performance/PERFORMANCE_REPORT.md`（MI-GAN 常駐不做、關鍵格簡化不採用、露出圈計算已優化），但 design.md…
- 2.2 修正稽核列出的寫死路徑：d5ece73 修了 build.cmd、assistant_evidence.py、test_install.py 的 C:\Software 路徑
- 4.11 以同一支腳本量優化後的數字：四個檔與兩張圖都有，前後交錯
- 5.7 Codex 改唯讀沙盒、由本機寫檔；Agent 沒有新輸出判為失敗；提示走標準輸入後對 Codex …：前三項有測試（`test_agents_get_read_only_access_and_local_code_writes_validated_json`、`test_no_ne…
- 6.1 修復工作區：把七個角色與 04～06 的資料複製到 `output/v1.5.1/character…：10 個角色已在 `output/v1.5.1/characters/`
- 6.5 官方 Viewer 背景播放擷取：10 個角色 24 段動畫，深淺背景、交界放大、前後對照：`viewer/viewer_evidence.md` 24 段 PASS（commit 5f1d2ee，接觸表、GIF、上半身 2×、與 v1.5.0 前後對照）
- 6.6 兩位獨立審查者各自判定；不一致的重新擷取複審；未通過回到 6.3：沒有審查者判定檔（進行中）
- 7.1a SKILL.md 主流程只列日常指令：主流程已是每種情境一條（7e4cdb9，SKILL.md「日常操作」表，進階在 `references/advanced.md`）
- 7.4 路徑可攜性掃描與實測：內容掃描 PASS（`release/clean_install.md` B3–B5）、中文空白的自訂安裝位置 PASS（I3）、隔離設定檔首次啟動 PASS（A1）、Skill …
- 8.1 deslop；本機 commit 為交付 commit：沒有本輪 deslop 紀錄（第二批清理的程式整理在 2e77eba，之後還有 30 多個 commit）
- 8.3 架構整併的非預期變更檢查：整併前後對同一份設計資料的逐格與算圖比對：只有部分比對（INCREMENTAL_GATE、新舊 expose 與 quality.check 結果相同、3a9bfd1→5f1d2ee 重建逐位元相同）
- 8.5 Clean Install：最終 Setup.exe：`release/clean_install.md`（5f1d2ee 的安裝包）28 PASS、5 FAIL、2 NOT_TESTED：`--selftest` 失敗（S1、S2）…
- 8.6 真實視窗驗收：`ui/acceptance.md` 兩個角色 48 步（47 PASS、1 FAIL），但跑在 3a9bfd1
- 8.7 五個自然語言入口：Claude Code 與 Codex 各自獨立工作階段：沒有證據檔（進行中）
- 8.8 獨立 UI 審查：本輪的審查報告不在磁碟上，只有合併進來的修正（0e69801、6233efd）
- 8.9 `/openspec-verify-change` 與 `/ponytail:ponytail-re…：verify 已做（`openspec_verify.md`），CRITICAL 未處理
- 8.10 `gates.json`、`RELEASE_GATE.md`、`qa_matrix.json`、`A…：`v1.5.1_final/` 底下都沒有
- 8.11 組成 `Character-to-Spine-v1.5.1/` 交付結構並打包 Full-Relea…：沒有交付結構與 Full-Release zip
- 9.1 v1.5.0：完整回歸整輪重跑：同 8.2
- 9.2 v1.5.0：自然語言 (c) 只修一個部件 FAIL、(d) 未跑：(c) 的根因已由 3.5 修好並有測試
- 9.3 v1.5.0：最終 ZIP 的 Clean Install、verify 的 CRITICAL：等 8.5、8.9
- 9.4 v1.5.1：安裝後的 exe 實跑與 Clean Install 需對重建後的安裝包：5f1d2ee 的安裝包已實跑（見 8.5，5 FAIL），要對交付 commit 重建後再跑
- 9.5 v1.5.1：獨立 UI 審查未通過的四項：5.3、5.4 已有測試
- 9.6 v1.5.1：README、CHANGELOG、LICENSES、授權全文：README、CHANGELOG 已更新（f0867c4）
- 9.8 v1.5.1：10 個既有角色逐一以 Assistant 開啟；多頁貼圖同步與還原的實測：UI 驗收只開了 2 個角色
- 9.9 兩份舊提案在本提案驗收完成後標示為由本提案取代：兩份舊提案仍在 `openspec/changes/`，未標示（等本提案驗收完成）
- 10.4 Walk 步態在核心重建：左右腳前後交替、落地、重心轉移、兩次起伏：tasks.md 無現況註記，未完成
- 10.9 固定 release commit：整輪回歸、重新打包：tasks.md 無現況註記，未完成
- 10.10 三份 PDF 依最終版重出並逐頁檢查；Gate 文件、驗收報告、發布資料夾與 `Character-…：tasks.md 無現況註記，未完成

## 同步到主規格的 capability

ai-provider-settings、analysis-cache、architecture-cleanup、art-repair-acceptance、assistant-batch-sync、assistant-progress-feedback、handoff-export、incremental-repair、incremental-update、partial-repair-isolation、path-portability、performance-acceptance、project-lock、readonly-validation（共 14 個，皆為新增的 capability，62 個 Requirement）

## 未同步的 delta 與原因

- `release-v151`：未同步：已由 v1.5.2 的 release-channels 取代。它要求 `Full-Release.zip`、`character-to-spine-v1.5.1.zip`、v1.5.1 名稱的 Setup 與三份 PDF、Skill 帶核心 wheel；v1.5.2 的交付是兩個不壓縮的資料夾（Developer Master／PoC）、Skill 為輕量版，兩者互相矛盾，同步會讓主規格同時有兩套交付要求。檔案移到本資料夾的 `superseded-specs/release-v151/spec.md`，內容保留。

## 同步時加註的地方

- performance-acceptance：量測方法、效能目標以實測回報（2 處）
- art-repair-acceptance：七個重點角色實際修復、舊資產不被覆蓋、兩位獨立審查者與真實 Viewer 播放、兩套基準分開（4 處）
- path-portability：安裝位置、工具位置與專案位置都可變（1 處）
- architecture-cleanup：刪除前有引用檢查，刪除後有回歸（1 處）
- ai-provider-settings：Agent 的寫入權限最小（1 處）
- readonly-validation：唯讀品質檢查（1 處）
- 共 10 處，皆以「現況（v1.5.2 PoC）：」開頭，同時寫在主規格與本資料夾內的 delta。

## 已知疑義

- 原本 14 個 delta 沒有 `## Purpose`，同步前已各補一句；封存後 `openspec validate --all --strict` 對其中 11 個回報用途少於 50 字，已改寫得更完整（主規格與本資料夾的 delta 一致）。
- tasks 9.9「兩份舊提案標示由本提案取代」：由 proposal.md 第 29 行確定是 `2026-12-01-skill-v1-5-0-spine38-viewer` 與 `2026-12-01-skill-v1-5-1-desktop-assistant`（兩份都已在封存區）；已在這兩個資料夾各加 `SUPERSEDED_BY.md` 一行標示。
- FO 8.3（架構整併前後逐格與算圖比對）沒有被 v1.5.2 承接，是缺口；舊版資產被覆蓋的 CRITICAL（`output/v1.5.0/acceptance/人` 11 個檔無證據未還原）沒有解決。
- 未對實作逐條驗證各 delta；加註依 tasks.md 的現況與 `docs/acceptance/v1.5.2/openspec_verify_final.md`，其他 capability 未加註不代表已驗證。
- 第 8、9 組工項的「現況」是 2026-12-01 寫的，之後這些工項由 v1.5.2 final-release 承接（對照見其 tasks.md 的「→ FO」標記），現況文字可能已過期；承接後的最新狀態以 v1.5.2 的 tasks.md 與 `docs/acceptance/v1.5.2/openspec_verify_final.md` 為準。
- 同步由 `openspec archive` 以程式合併（delta 全為 ADDED，無衝突）完成。
