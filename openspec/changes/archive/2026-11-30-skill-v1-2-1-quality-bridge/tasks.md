# Tasks

重工作（完整測試、Codex 生成、四張圖重跑）一次只執行一個。每一組結束跑該組相關測試；完整回歸在第 8 組。

## 1. 現況保存與未完成驗收

- [x] 1.1 調查記憶體與程序生命週期，寫入 design.md Context。驗證：有實測數字與程序 ID。
  - 實際：開工時可用 0.7 GB；佔用來自瀏覽器、編輯器與代理程式，pytest／c2s 各只有幾百 MB。上一輪「被停止」的 Codex 驗收其實仍在背景跑完（design.md Context）。
- [x] 1.2 保存 v1.2.0 快照（原始碼、規格、驗收文件、安裝包）。驗證：`output/snapshots/` 內有 ZIP 與 SHA-256。
- [x] 1.3 寫 `scripts/run_tests.py`（分批、檢查點、續跑、記憶體下限、每批記憶體峰值），含自我測試：中斷後續跑只跑未完成的批次。驗證：`tests/test_run_tests.py` 通過。
- [x] 1.4 用 1.3 跑完 v1.2.0 的完整測試。驗證：`output/test_runs/v1.2.0.json` 涵蓋全部測試檔，列出通過數與每批記憶體峰值。
  - 實際：v1.2.0 快照副本上 178 passed（13 批、776 秒），`output/test_runs/v1.2.0.json`。每批的記憶體峰值欄位量到的是 venv 轉接程式（4 MB），不採用，已改記系統可用記憶體。
- [x] 1.5 檢查上一輪改過的三個測試（關鍵格上限、左右交替、旗子穿插）是否仍守住原本要防的錯誤，不足處補獨立回歸測試。驗證：新測試在還原對應修正時會失敗。
  - 實際：新增 `test_new_default_prop_pivot_keeps_flag_out_of_head`（旗子穿插測試改用舊樞軸後缺的另一半）；關鍵格上限 24 仍守可編輯性、左右交替仍比對鏡像，判定足夠。
- [x] 1.6 記錄上一輪殘留的 Codex 一條指令驗收的最終結果。驗證：驗收報告有實際結束狀態與輸出檢查。
  - 實際：上一輪 Codex 驗收在背景跑完：hero.png BLOCKED（Spine 與人工補畫），後髮 ai_repaired 但 Codex 自己回報邊緣殘留花冠色，腿與裙 3 次用盡。

## 2. 中斷續跑

- [x] 2.1 `c2s run --resume`：階段指紋與 `run_state.json`。測試：中斷在動畫前，續跑後結果與一次跑完相同且前段階段未重做；改 parts.json 後受影響階段重做。驗證：`tests/test_resume.py` 通過。
- [x] 2.2 `c2s prepare --begin`、`pending`／`interrupted`、剩餘次數計算。測試：登記後未匯入再登記會計一次中斷；滿 3 次拒絕登記。驗證：新測試通過。
- [x] 2.3 `--reopen` 需理由並保留歷史。測試：用盡後重開可再登記，紀錄含重開理由與先前嘗試。驗證：新測試通過。

## 3. 部件邊界貼齊

- [x] 3.1 `refine_mask.py`：可見邊界窄帶 GrabCut、梯度與面積量測、逐部件還原，結果寫入 metadata。測試：多邊形多框 4 像素的合成案例被貼回；邊界本來準確時圖層不變；被遮住的邊界不動；貼齊變差時還原。驗證：`tests/test_refine_mask.py` 通過，既有 `test_image_processor.py` 不退步。
  - 實際：另加：累積面積變化上限、不得吃掉下層部件超過一半可見像素（预中奖 的裙子曾吃掉 leg_r 全部 471 個可見像素，已由測試重現並修正）。
- [ ] 3.2 四張面試圖重跑，產出貼齊前後的邊界對照圖與量測表。驗證：`docs/acceptance/v1.2.1/mask_refine.md` 附每個部件是否採用與數值，並目視頭髮、手指、裙襬、手與道具交界。
  - 實際：未完成：只在 人.png、预中奖.png 上實測並目視 arm_r；四張的逐部件對照圖未產出。
- [ ] 3.3 診斷「左手與吉他之間的白色細縫」的實際來源圖層並修正。驗證：修正前後同一影格的放大圖；逐格品質檢查沒有新增異常。
  - 實際：部分：白縫來源為 hair_back 補圖底線水平、與 body 草稿之間只被手臂蓋住的縫（D-66）；改為 `underlay_gaps` 回報，未自動補；根本解仍是 body 補圖（E1）。

## 4. 生成式補圖品質

- [x] 4.1 SHA-256 與原始檔比對（`raw_source`）。測試：雜湊相同的檔案在輸出目錄時記錄路徑，否則為空並在報告標示。驗證：新測試通過。
- [ ] 4.2 遮擋物殘留量測與門檻，用 v1.2.0 既有生成檔校準後凍結。測試：合成案例中補圖留有遮擋物顏色被拒；顏色不同的補圖殘留接近 0。驗證：新測試通過；校準表寫入 `docs/DECISIONS.md`。
  - 實際：不採用：校準後沒有鑑別力（D-64），規格改為由目視判定把關。
- [x] 4.3 對齊錨點改用洋紅區以外的全圖，可見像素不足時不以部件自身對齊。測試：部件只剩少量可見像素、其餘畫面不變的合成案例可對齊。驗證：新測試通過，既有融合測試不退步。
- [x] 4.4 退步保護與 `--rollback`。測試：較差的新通過結果不取代現有成果；還原回到上一個成果。驗證：新測試通過。
- [x] 4.5 拒絕時回傳下一個策略，`mask-local` 的局部 `gen_inputs`。測試：連續拒絕時建議策略不重複。驗證：新測試通過。
- [x] 4.6 E3 回歸：固定 `人.png` leg_r 已通過的原始生成檔，測試其融合結果的量測仍通過且圖層雜湊不變。驗證：新測試通過。
- [x] 4.7 更新 `references/generative-repair.md` 與實驗腳本的 Prompt：完整描述目標部件，明確禁止遮擋物與其他非目標物件。驗證：文件與 `scripts/repair_experiment.py` 一致。

## 5. 四層品質關卡

- [x] 5.1 `c2s review` 與 `visual_review` 驗證項，目視不通過會撤回補圖並計次。測試：未判定為 NOT_TESTED、不確定為 BLOCKED、不通過為 FAIL 並撤回。驗證：新測試通過。
- [x] 5.2 採用生成圖時輸出 `visual_review/<部件>.png`。驗證：測試檢查檔案存在與三個畫面的尺寸。
- [x] 5.3 動畫壓力量測（循環接縫、腳下沉、縮幅下限）進入 `quality_report.json` 與驗證。測試：刻意讓腳下沉的動畫不是 PASS。驗證：新測試通過。
- [x] 5.4 `scripts/release_gate.py` 彙整 11 項關卡。驗證：缺證據的項目顯示 NOT_TESTED，整體顯示候選版本。

## 6. 實際補圖與驗收

- [x] 6.1 凍結方法與門檻後，四張面試圖以 Codex 內建 image_gen 序列執行：E1（重開並附理由）、E2、其餘 needs_manual 部件。每個部件生成前登記。驗證：每個部件的 `provenance.json` 有 Prompt、SHA-256、原始檔比對、量測與判定。
  - 實際：31 次生成，全部有 Prompt、SHA-256、原始檔比對、量測與判定；15 次數值通過、0 次目視通過（ACCEPTANCE_REPORT 第 1 節）。
  - 實際：見驗收報告：E2 預中獎 arm_r 本輪 5 次生成全部不合格；E1 結果見報告。
- [x] 6.2 Layer 2：逐部件目視判定，並以 Codex 做第二次獨立審查；不一致取較嚴。驗證：每個採用部件有兩筆判定紀錄；無法獨立審查的項目如實揭露。
  - 實際：claude-opus-5.5 判定 v1.2 的 5 個部件；Codex（不同廠商）判定 15 次數值通過的候選與兩條腿的複審；不一致取較嚴。
  - 實際：目視判定：我（claude-opus-5.5）判定 v1.2 的 5 個 AI 部件（2 pass、3 fail），Codex 在 E2 自行判定 2 次 fail。不同廠商的第二審查只在 Codex 參與的部件上成立。
- [x] 6.3 四張圖以最終程式重跑，產出 v1.1／v1.2／v1.2.1 比較表。驗證：`docs/acceptance/v1.2.1/compare_interview.md` 由 `scripts/v12_compare.py` 產生。
  - 實際：`compare_v11_v121.md`、`compare_v12_v121.md`。
- [ ] 6.4 選定面試主角色，逐格檢查預覽沒有重大破圖、錯誤肢體、道具穿插。驗證：驗收報告附關鍵影格圖與結論。
  - 實際：FAIL：主角色 人.png 的 body、hair_back、兩條腿仍是草稿，Happy 約 0.43～0.5 秒琴頭後方露出淺色草稿。

## 7. Spine Bridge 與安裝

- [x] 7.1 `spine_bridge.detect()` 含登錄查找。測試：以注入的登錄資料與假安裝路徑驗證；本機實測找得到 `C:\Software\spine\Spine Trial`。驗證：新測試通過，`c2s doctor` 實際輸出存檔。
- [x] 7.2 `c2s spine import|open|sync`。測試：假執行檔驗證指令列、版本遞增、不覆蓋、試用版 BLOCKED、圖片原子替換與還原、尺寸不同拒絕。驗證：`tests/test_spine_bridge.py` 通過。
- [x] 7.3 查閱官方 CLI、圖片與 Skeleton Viewer 文件，連同本機試用版實測寫成預研報告。驗證：`docs/acceptance/v1.2.1/SPINE_BRIDGE_RESEARCH.md` 逐項標 PASS／BLOCKED／NOT_TESTED。
- [x] 7.4 `install.ps1` 與啟動器候選順序。測試：安裝到暫存位置兩次結果相同、移除不動專案檔、啟動器優先使用共用執行環境。驗證：`tests/test_install.py` 通過。
- [x] 7.5 `c2s doctor`：Python、套件、Codex、image_gen 旗標、Spine、Skill 位置，中文提示。驗證：測試覆蓋缺 Codex 與缺 Spine 的輸出。

## 8. 發佈關卡與交付

- [x] 8.1 版本改為 1.2.1，更新 SKILL.md（自主修正流程、續跑、目視判定、Spine 指令）、README、CHANGELOG、KNOWN_ISSUES、AGENT_STATE。驗證：`test_delivery`、`test_skill_copies_identical` 通過。
- [x] 8.2 完整回歸：`scripts/run_tests.py` 跑完全部批次。驗證：`output/test_runs/v1.2.1.json` 無失敗。
  - 實際：241 passed、0 failed、1 skipped（`output/test_runs/v1.2.1.json`）。
  - 實際：見 `output/test_runs/v1.2.1.json`。
- [x] 8.3 乾淨位置安裝後，在 Codex 以一條指令完整執行，並實測一次指定部件修正後其他圖層雜湊不變。驗證：log 與輸出檢查存入 `docs/acceptance/v1.2.1/`。
  - 實際：一條指令：乾淨沙盒、不開網路、共用執行環境，完整跑完並誠實回報 BLOCKED；指定部件修正：兩次實測其他圖層雜湊不變。
- [x] 8.4 建立可交付快照（被 .gitignore 排除的規格與驗收文件）、檢查交付目錄沒有失效引用與開發機絕對路徑。驗證：`scripts/release_gate.py` 的交付項目。
- [x] 8.5 `openspec validate skill-v1-2-1-quality-bridge --strict` 與發佈關卡彙整。驗證：兩者輸出存檔；未全通過時標示候選版本。
  - 實際：發佈關卡：候選版本（8 PASS、2 FAIL、1 BLOCKED）。
