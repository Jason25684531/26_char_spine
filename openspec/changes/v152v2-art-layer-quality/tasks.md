# Tasks

## 1. 計分表與基準

- [ ] 1.1 新增 `scripts/release/art_scorecard.py`：逐圖層量不透明像素數、離體區塊數與面積、硬邊比例，輸出 JSON 與 Markdown；可讀入逐部件判定檔並列。驗證：`tests/test_art_scorecard.py` 用合成圖層通過（空圖層、一塊離體、重跑結果相同、不改寫輸入資料夾）
- [ ] 1.2 計分表加兩版比較：列出雜湊不同的圖層與每項量測的變化，有項目變壞時結束碼非零。驗證：同一測試檔的「只改一個部件」「離體面積變大」兩個案例通過
- [ ] 1.3 在 `output/v1.5.2/characters/` 跑出基準，存 `docs/acceptance/v1.5.2_v2/art/baseline.json` 與 `baseline.md`，並與 `docs/acceptance/v1.5.2/review_1203/REVIEW.json` 並列。驗證：104 個部件都有一列；06_ 的 `fx` 標為空圖層；「人物 拷贝」的 head 列出離體區塊

## 2. 圖層清理

- [ ] 2.1 空圖層不產生：特效圖層沒有足夠可見內容時不寫出圖層、不建插槽。先寫失敗測試（特效框內前景全歸別的部件時仍產生圖層），再修。驗證：新測試通過；跑到匯出後官方 runtime 取樣測試仍通過
- [ ] 2.2 驗收對所有角色類別檢查空圖層，回報部件名稱與「空圖層」。驗證：`tests/test_cli.py` 或 `tests/test_cleanliness.py` 新增的既有專案帶空圖層案例通過
- [ ] 2.3 離體區塊不論大小都量測並進品質報告。驗證：測試中一塊佔 10% 的離體區塊出現在報告；`tests/test_guardrails.py` 的凍結門檻不變且通過
- [ ] 2.4 大型離體區塊緊貼另一部件且材質像對方時改歸對方。先把 `tests/test_cleanliness.py:49` 的斷言改成依相鄰與材質判斷並確認它在改程式前失敗，再修。驗證：「臉外圍的一圈頭髮」歸頭髮、「被頭隔開的後髮」兩塊都留、各圖層重組與原圖一致
- [ ] 2.5 High Quality 重建後重新量測雜訊。驗證：`tests/test_hq.py` 新增案例中重建留下的碎片出現在品質紀錄
- [ ] 2.6 更新 `docs/KNOWN_ISSUES.md` 對應條目與 `CHANGELOG.md` 的 v1.5.2_v2 一節。驗證：`python scripts/release/check_layout.py` 通過

## 3. 純度校準

- [ ] 3.1 以基準與逐部件判定量出現行純度關卡的命中與誤報，寫 `docs/acceptance/v1.5.2_v2/art/purity_calibration.md`。驗證：報告列出每種判定（foreign、overfill、review）的筆數、命中數、誤報數與樣本部件
- [ ] 3.2 只有在誤報下降且 `tests/test_purity.py` 全部通過時才調整規則；否則不改程式，把數字寫進已知問題。驗證：調整時新增一條近黑對近黑的失敗測試並通過；不調整時校準報告寫明原因

## 4. 十個角色重跑與採用

- [ ] 4.1 把十個角色複製到 `output/v1.5.2_v2/characters/`，改寫複本裡所有絕對路徑與 `source`，記下舊版的雜湊清單。驗證：grep 複本的 JSON 找不到指向 `output\v1.5.2\`、`output\v1.5.0\`、`output\v1.4.1\` 的路徑；舊版清單存 `docs/acceptance/v1.5.2_v2/art/v1_hashes.json`
- [ ] 4.2 逐角色用新程式重跑（一次一個，拿重工作鎖，沿用原本的動畫清單與品質模式），跑完用計分表與 `c2s validate` 比較新舊。驗證：每個角色有 `docs/acceptance/v1.5.2_v2/art/<角色>/compare.json`
- [ ] 4.3 評估已通過關卡但沒進交付版的候選（12/03 晚的「人物 拷贝」hair_back、12/04 的「人」arm_r）：在複本上以 `c2s prepare --replace` 套用。驗證：每個候選的關卡結果與其他圖層雜湊不變寫進 compare.json
- [ ] 4.4 道具與後方頭髮的 Codex 產圖：照 `c2s imagegen plan` 的清單逐一 prepare、run、apply，每個部件最多 3 次，一次一個。驗證：每次嘗試的結果（通過、被擋、BLOCKED）寫進 `docs/acceptance/v1.5.2_v2/art/imagegen_log.md`；稽核只上傳隔離資料夾的 `input.png`
- [ ] 4.5 盲測：兩個沒參與開發的 subagent 各自看新舊並排拼圖（不標示新舊），逐角色、逐變動部件判定較好、相同或較差。驗證：兩份判定檔存 `docs/acceptance/v1.5.2_v2/art/review_A.json`、`review_B.json`
- [ ] 4.6 依六條標準採用或還原，寫 `docs/acceptance/v1.5.2_v2/art/ADOPTION.md`（每個角色、每個變動部件一列，含原因）。驗證：被還原的角色與舊版逐檔雜湊相同；`output/v1.5.2/characters/` 的雜湊與 4.1 的清單相同
- [ ] 4.7 對定案的十個角色跑 `c2s validate` 與 `c2s check`，更新預覽 GIF 與 `deliver/`。驗證：十個角色的 `validation_report.json` 都比 `spine/character.json` 新；沒有項目相對舊版從 PASS 變成 FAIL 或 BLOCKED
- [ ] 4.8 用計分表比較定案的 v2 與 v1，寫 `docs/acceptance/v1.5.2_v2/art/final_compare.md`。驗證：沒有變壞的項目；空圖層數為 0

## Workflow follow-up

- 三個 change 都完成後執行 verify 與 ponytail-review，再同步主規格並封存。
