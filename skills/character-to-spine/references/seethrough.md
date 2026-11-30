# 本機拆補圖（See-through）

> 何時讀：`c2s doctor` 的 See-through 為 PASS（`--engine auto` 會用它）、有部件狀態是 `st_repaired`、`visual_review` 為 NOT_TESTED，或某個部件補不起來要排錯時。

`c2s run` 的 auto 引擎做三件事，全部以凍結的門檻判定，結果比 v1.2.1 原有引擎差時自動保留原有結果：

- **構圖**：看得到鞋＝全身；只有腿沒有鞋＝截切式；兩者都沒有＝半身。截切式與半身用 `humanoid-bust`（不建腿、不跳躍、被切斷的下緣不會往上露出）。parts.json 寫了 `preset` 時以它為準。
- **像素歸屬**（v1.3.1）：每個像素依圖層證據歸一個部件或 Unknown（證據不足，不強制分給最近的部件）。多邊形只用來辨識、定位、命名與分左右（`_l`／`_r` 共用圖層、依位置分），不影響部件的完整輪廓。結果在 `masks/`：`ownership_preview.png`（黑＝Unknown）、`confidence.png`、`<部件>.visible|amodal|repair.png`（保留 alpha）、`ownership.json`。
- **補圖**：每個被遮住的部件都試圖層候選（範圍＝完整輪廓中被擋住的部分），接著是「換材質」版本（只把抄自前面部件的顏色改成部件自己的紋理）。沒採用任何候選的部件，由原有引擎在 v1.2.1 的範圍內補。狀態 `st_repaired`，原圖看得見的像素不變。
- **露出圈重判**（v1.4.1）：prepare 時沒採用的候選（包含以整個被遮區判定沒通過的），expose 算出露出圈後只看圈內再判一次，通過就採用那一圈（狀態仍是 `auto_repaired`，`metadata.json` 的 `exposed.source` 為 `seethrough`，試過的來源在 `exposed.sources`）。
- **同角色參考圖**：`c2s run <圖> --reference <同角色已處理過的工作目錄>`（可重複）。只用相似變換對位，原貌、輪廓、材質三項驗收，只在本機處理；姿勢差太多時會被拒絕。
- **人工補畫素材包**：自動方法都沒通過的部件，在 `manual/<部件>/` 有原圖裁切、可見像素、要畫的範圍、完整輪廓參考、最佳候選與 README（含放回指令）。
- **記憶體**：可用實體記憶體 < 4 GB 或 commit < 6 GB 時不啟動分解並回報「可用記憶體不足」，稍後再試；不要關閉系統的記憶體保護。第一個 seed 涵蓋所有部件就不跑第二個。

## 目視判定（不可省略）

`st_repaired` 和生成式補圖一樣**必須目視判定**：開 `visual_review/<部件>.png` 放大檢查遮擋物殘留、碎片、色塊、輪廓，再 `c2s review <部件> --verdict pass|fail|unsure --note "<看到什麼>" --by <你的模型名>`。沒判定的部件驗證報告是 NOT_TESTED。判 fail 會撤回並退回原有引擎的結果。

## 某個部件補不起來時

依序查（`metadata.json` 的 `seethrough.parts.<部件>` 與 overrides 的 `provenance.json`）：

1. **圖層分類**：`picks` 是空的＝沒有任何圖層畫出這個部件（3D 算圖風常見，例如頭髮）。
2. **遮罩**：`visible_uncovered` 高＝多邊形包進了別的部件，改 parts.json 的範圍；`coverage` 低＝多邊形畫的被遮範圍大於圖層實際有內容的範圍。
3. **座標**：`visible_mae_covered` 高＝圖層把這個部件重畫了（紋理不同），不是對位問題。
4. **Alpha、前後處理**：看 `seethrough_candidates/<部件>_*.png` 是否乾淨；乾淨但融合結果有殘留，問題在分界，改 parts.json。

最多三輪不同的修正，仍不行就照實列為人工修補。不要放寬門檻、不要縮小動作。
