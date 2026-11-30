# v1.5.1 效能報告（草稿，代理 B：效能與增量更新）

分支 `agent-b/incremental`（從 252e31b 開出）。原始數字在同資料夾的 `PERFORMANCE_FINAL.json`（由 `scripts/release/perf_final.py`
整理，本文由 `scripts/release/perf_report.py` 產生）。

## 結論

{{VERDICT}}

## 怎麼量的

- 優化前＝基準程式 `C:\Project\char_spine\c2s_v151_base\src`（commit 0ef6b91，未修改），優化後＝本分支。
- 同一台電腦（i7-13620H，10 核 16 執行緒，記憶體可用約 2～3 GB），同一支量測腳本（`scripts/release/perf.py`，由 `perf_ab.py` 驅動）。
- **交錯量測**：每一輪先跑一個「優化前」子程序，再跑一個「優化後」子程序（A、B、A、B…），兩邊遇到同樣的背景負載。
  量測時這台電腦另有其他代理的基準量測在跑（每個子程序開始前記下的 CPU 負載列在表的最後一欄），
  所以絕對秒數比安靜的電腦慢；前後比較以交錯的成對結果為準。
- 每個角色都是 `output/v1.5.0/acceptance` 的新副本（在 `C:\Project\char_spine\perf_work\agent_b\`），原資料沒有被寫到。
- 不開 Skeleton Viewer，同步走「發佈到資料夾」的路徑；官方 3.8 runtime 的驗證（`viewer._check`）照常執行。
- 失敗的執行不計入耗時，失敗次數列在 n 旁邊。
- 「冷」＝新副本第一次套用：優化後的程式還沒有增量紀錄與快取，等於全部重做。之後的套用是「暖」。
- 幅度與「四個參數」在每個子程序裡先套用一個**沒算過的新值**（快取不可能命中，最壞情況），再**調回原值**（算過的值），兩種分開列。

## 前後對照（秒）

{{TABLE}}

圖：`before_after.png`（每個情境前後中位數，細線到 P95）、`stages.png`（各階段中位秒數）。

## 目標達成情況

{{TARGETS}}

## 每個數字的限制因素

{{LIMITERS}}

## 輸出逐位元相同（正確性 Gate）

增量路徑與「關閉快取、每個階段都重做」的完整路徑，對同一份資料做同樣的修改，每一步之後比對
`spine/character.json`、`character.atlas`、貼圖頁、`spine/images/`、`layers/`、`masks/`、`repair_masks/` 與 `metadata.json` 的位元組。
腳本：`scripts/release/incremental_gate.py`（可重跑）；合成角色的同一組情境在 `tests/test_incremental.py`。

{{GATE}}

另外兩項「與舊程式相同」的比對：
- 新的 `expose`（每段動畫分開算、只更新部件畫到的範圍）與舊實作在人物 拷贝 上的 98 個輸出檔（layers、masks、repair_masks、gen_inputs、metadata.json）位元組全部相同。
- `quality.check`（細縫與逐格量測）新舊兩版在人物 拷贝 上輸出的結果 JSON 完全相同。

## 做了什麼（依省下的秒數排序）

1. **只改速度不重算露出範圍**：露出範圍改用「去掉速度的姿勢路徑」計算，速度只改時間軸，所以只改速度時只做 animate、export 與 Viewer 驗證，
   不拆圖、不算露出圈、不補圖、不重寫貼圖頁。速度 ≠ 1 時，露出範圍以速度 1 的時間軸每秒 30 格取樣（與速度 1 的專案同樣的取樣）；
   速度 1 的專案指紋與 v1.5.0 完全相同。
2. **每段動畫的露出圈分開快取**（`expose/cache/`，鍵＝骨架＋該段動畫＋圖層＋被遮區＋畫面＋演算法版本＋程式指紋），
   **每個部件的補圖結果也以全部輸入為鍵快取**：只改 Happy 時 Idle、Walk 的露出圈沿用；幅度調回算過的值時不再補圖。
3. **曲線轉換一次套用只算一次**（原本 expose、export、Viewer 同步各算一次）。
4. **內容沒變的檔案不重寫**（images、貼圖頁、Atlas、JSON；Viewer 只發佈有變的檔案，有變就連 JSON 一起換，history 仍是完整的上一版）。
5. **露出圈計算本身**：透光圖只更新部件畫到的範圍（範圍外乘的是 1），結果逐位元相同；人物 拷贝 冷啟動 expose 116 s → 71 s（各一次、負載下）。
   補圖融合（fuse）先裁再轉灰底、遮罩不重建，逐位元相同。
6. **品質檢查**：細縫量測不再變形補圖遮罩、不算各部件可見比例；畫面不透明度逐張相乘、不先疊成大陣列。人物 拷贝 的
   `quality.check` 在剖析器下 374 s → 194 s（各一次、負載下，不是報告用的計時），結果 JSON 相同。
7. **incremental.py**：一張階段輸入表、`plan`、`update`；Assistant 的「套用參數」改走它，多個參數＝一個交易、一次匯出、一次 Viewer 同步，
   進度逐階段回報「重做／沿用」。`c2s expose --no-cache`。
8. 回修紀錄的資料與小函式（`repair_log.py`）：缺陷清單格式、根因 → 重做階段表、同部件同根因合併、預算與續跑、失敗過的策略不再試。

## 決策紀錄

### 共用 MI-GAN 模型載入／常駐工作程序：不做

{{MIGAN}}

### 3.8 關鍵格簡化：不採用

門檻：世界位置 ≤0.5 px、旋轉 ≤0.1°、縮放 ≤0.002、附件四角 ≤0.5 px（官方 3.8 runtime 每秒 60 格取樣，與目前的輸出比）。
原型把曲線細分門檻放寬到 design D3 原本的 0.05°／0.05 px／0.001（`scripts/release/keyframe_prototype.py`）。

{{KEYFRAMES}}

### 會改變輸出位元的加速（沒有採用，只記錄）

{{ALGO}}

## 尚未驗證或需要其他人處理

{{OPEN}}
