# Tasks

## 1. 刪除不碰行為的死碼與過期檔（稽核 A 組）

- [ ] 1.1 刪 `tools/spine38-sampler/mesh_levels.py`、`mesh_limits.py` 與 `scripts/release/perf_ab.py`、`perf_final.py`、`perf_report.py`、`perf_charts.py`、`perf_report_template.md`、`perf_report_text.json`，改 `perf.py` 開頭的說明。驗證：這些檔名在 src、scripts、tests 的 `git grep` 無命中；`python -m py_compile scripts/release/perf.py scripts/release/incremental_gate.py`；`python scripts/release/check_layout.py` 通過
- [ ] 1.2 刪 `doctor.py` 的「執行環境」檢查（保留 `shared_runtime`）與 `requirements-lock.txt` 的 `defusedxml`。驗證：`pytest tests/test_doctor.py` 通過；`.venv` 的 `pip show defusedxml` 沒有被其他套件需要
- [ ] 1.3 刪 `docs/AGENT_STATE.md`、`docs/ARCHITECTURE_v1.5.1.md`、`docs/acceptance/v1.5.1_final/` 的 4 個追蹤檔、`docs/img/v1.4.1/`、`docs/motion/video_motion_output.txt`，並改 `docs/motion/reference_analysis.md` 提到它的那一句。驗證：`pytest tests/test_guardrails.py tests/test_motion_compare.py` 通過；`check_layout.py` 通過
- [ ] 1.4 刪 v1.0 時期的報告：`docs/SKILL_V1_REPORT.md`、`docs/TEST_RESULTS.md`、`docs/GENERALIZATION_TEST_REPORT.md`、`docs/acceptance/music_fan_*`、`examples/acceptance/`、`docs/generalization/`；改掉 `docs/KNOWN_ISSUES.md`、`DECISIONS.md`、`REQUIREMENTS.md` 指向它們的連結。驗證：這四個名稱在 openspec 與 CHANGELOG 以外的 `git grep` 無命中；`pytest tests/test_generalization.py` 通過

## 2. 交付腳本整理

- [ ] 2.1 `assemble_v152.py` 改名 `assemble.py`，加 `LABEL` 當唯一標籤來源；共用函式從 `assemble_v151.py` 搬入，`ha_character` 改用參數；刪掉 v1.5.1 專用流程與 `assemble_v151.py`；`deliver.py`、`interview_final.py` 與測試跟著改。驗證：`pytest tests/test_release_scripts.py tests/test_assemble_v152_final.py tests/test_deliver.py` 通過（測試檔可改名）；`git grep -n assemble_v15 -- scripts tests` 無命中
- [ ] 2.2 重跑交付不刪未知檔案：先在 `tests/test_deliver.py` 寫「舊交付資料夾多一個檔時停下來且檔案還在」的失敗測試，再修 `deliver.py`。驗證：新測試通過
- [ ] 2.3 附加資料夾：組裝在 PoC 掃描後帶入 `PoC-extras/`，另寫 `SHA256SUMS-extras.txt`，說明文件列出附加項目。先寫失敗測試。驗證：新測試通過；`deliver.py --check` 對含附加內容的 PoC 不報「沒列進清單」
- [ ] 2.4 PoC 說明文件改寫（這是什麼、五分鐘試用、頂層項目各一行、已知限制、發布狀態與 release commit、程式版本與交付標籤並列）。先寫「每個頂層項目都有一行說明」的失敗測試。驗證：新測試通過
- [ ] 2.5 Viewer 擷取認得平放結構：先寫失敗測試（平放的 GIF 被找到並通過或被拒，不是列為缺），再修。驗證：新測試與組裝測試檔通過

## 3. 刪除舊的像素歸屬路徑（稽核 B1）

- [ ] 3.1 刪 `C2S_OWNERSHIP` 的判斷、`seethrough.py` 的舊函式、`image_processor.py` 的 5 個分支，以及只測舊路徑的測試（`_scene` 留給 `test_ownership_replacement.py`）。驗證：`git grep -n C2S_OWNERSHIP -- src scripts tests skills` 無命中；`pytest tests/test_seethrough.py tests/test_seethrough_prepare.py tests/test_ownership.py tests/test_ownership_replacement.py tests/test_only_what_it_says.py` 通過
- [ ] 3.2 更新 `docs/KNOWN_ISSUES.md` 的 K-64 與 `skills/character-to-spine/references/` 提到退路的地方。驗證：`tests/test_skill_docs.py` 與 `check_layout.py` 通過

## 4. 文件

- [x] 4.1 `.gitignore` 加 `!docs/*.md`，改掉第 2 行與 `docs/DECISIONS.md` D-96 不符現況的說明。驗證：在 `docs/` 根目錄新增一個測試用的 `.md` 時 `git status` 顯示未追蹤，確認後刪掉 〔實際：commit 95f0bf8〕
- [x] 4.2 寫 `docs/ARCHITECTURE.md`（公開版）與 `docs/ARCHITECTURE_INTERNAL.md`（完整版），以 `docs/v1.5.2/` 的原稿為底更新到 v2；圖放 `docs/img/`。驗證：`check_layout.py` 通過；文中提到的檔案路徑與指令都存在；沒有開發機路徑與使用者名稱 〔實際：commit 6a7adb7；9 張流程圖由 scripts/dev/doc_diagrams.py 產生到 docs/img/v1.5.2_v2/〕
- [x] 4.3 寫 `docs/USER_GUIDE.md`，以 `docs/v1.5.2/User-Guide.md` 為底，更新 APP 開放的功能、`c2s imagegen plan`、v2 的已知限制；刪 `docs/USER_GUIDE_v1.5.1.md`，`docs/screenshots/` 沒被引用就刪。驗證：`check_layout.py` 通過；文中每條指令在 `c2s --help` 找得到 〔實際：commit 2b12a97；離屏重拍 3 張操作畫面，沿用 2 張沒改的對話框並註明；docs/screenshots/ 已刪〕
- [x] 4.4 `README.md` 更新到 v2：版本、連結到 `docs/ARCHITECTURE.md` 與 `docs/USER_GUIDE.md`、APP 段落、已知限制、專案結構；拿掉指向版控外檔案的句子。驗證：`check_layout.py` 的連結檢查 0 問題 〔實際：commit 7fe53bb；docs/assets/readme/app_main.png 已離屏重拍〕
- [x] 4.5 `docs/KNOWN_ISSUES.md` 新增 v1.5.2 與 v1.5.2_v2 兩節（取自 CHANGELOG 的已知待優化與四個 change 的 Non-Goals），已解決的項目移到已解決區，不重編號。驗證：CHANGELOG 1.5.2 各段的「已知待優化」每一條在 KNOWN_ISSUES 找得到或標為已解決 〔實際：commit b680b15；v1.5.2 為 K-93 到 K-103，v1.5.2_v2 為 K-104 到 K-120〕
- [ ] 4.6 逐元件授權稽核表 `docs/acceptance/v1.5.2_v2/licenses_audit.md`：以建置產生的元件清單為底，每個元件一列（授權、可否商用、可否散布、署名、本產品如何符合），素材使用權照實寫未確認。驗證：元件清單的每個元件都有一列，沒有空白結論
- [ ] 4.7 `CHANGELOG.md` 加「1.5.2_v2」一節，彙整四個 change 的改動、沒做的事、被刪檔案去哪裡找。驗證：四個 change 的 tasks 每一組在 CHANGELOG 有對應的一行

## 5. 版本與定案

- [ ] 5.1 版本改為 `1.5.2.post2`（`__init__.py` 與 `SKILL.md`），修掉寫死 `1.5.2` 的測試與腳本。驗證：`c2s --version` 與 Skill 啟動器的版本相同；`pytest tests/test_install.py tests/test_skill_docs.py tests/test_release_gate.py` 通過
- [ ] 5.2 在 release commit 的乾淨 worktree 跑整輪回歸，分三組、一次一組。驗證：`output/test_runs/` 的 v2 release 結果檔記錄 0 failed
- [ ] 5.3 建置核心（Cython）、APP（可攜版與安裝檔）、Skill，輸出到 `output/v1.5.2_v2/build/`。驗證：建置紀錄的 commit 等於 release commit；`audit_package.py` 命中 0
- [ ] 5.4 重拍官方 Viewer 擷取（隔離桌面、單圈長度、一次一個角色）。驗證：每段擷取通過長度與多影格檢查；失敗的角色在建置清單列為缺並寫原因
- [ ] 5.5 產生三份 PDF（公開版架構、使用說明、面試簡報）與 Visual-Report，內容反映 v2 定案的角色。驗證：每份 PDF 的頁數與文字層檢查通過，文字層沒有開發機路徑；抽看首頁與兩頁含圖的頁
- [ ] 5.6 寫 `docs/acceptance/v1.5.2_v2/gates.json`：以 v1.5.2 的為底逐項更新，每項一到兩句加證據路徑，沒重新驗證的照實標示。驗證：每個 PASS 的證據檔存在
- [ ] 5.7 準備 `output/v1.5.2_v2/PoC-extras/`（`video/`、`回信.txt` 取自舊 PoC；`Pre-ren_Characters/` 用 v2 定案角色產生；面試簡報 PDF），執行交付組出三份交付物。驗證：`deliver.py --check` 通過；三份交付物的雜湊清單核對無誤
- [ ] 5.8 交付物最終核對：可攜版自我檢查通過；PoC 的 Skill 經相對位置找到可攜版 CLI 且版本相同；十個角色的 `character.json` 能被官方 runtime 解析；`output/v1.5.2/` 三份交付物的雜湊清單與開始前相同。驗證：結果寫進 `docs/acceptance/v1.5.2_v2/FINAL_CHECK.md`，每一項有實際輸出

## Workflow follow-up

- 四個 change 都完成後執行 `/openspec-verify-change` 與 `/ponytail:ponytail-review`，必須修正的項目修完。
- 先同步主規格，再以 `/openspec-bulk-archive-change` 封存四個 change。
