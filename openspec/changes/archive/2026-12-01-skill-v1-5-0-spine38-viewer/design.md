# Design：v1.5.0 Spine 3.8.99 輸出與 Skeleton Viewer 即時預覽

## Context

- v1.4.1（commit `8e0f33e`）輸出 Spine 4.3 JSON。`rig.json`（骨架、插槽、附件）與 `animations.json`（4.x 絕對座標 bezier，每個 channel 一條）是設計來源；`spine_exporter.build_skeleton` 幾乎原樣把它們組成 `spine/character.json`。
- `preview.py`、`validator.stress`、`report.py` 讀 `spine/character.json`；`exposure.py`、`quality.py` 讀寫 `animations.json`。
- 既有 `spine_bridge.py` 是 Spine **Editor** 的橋接（匯入、開啟、單張圖片替換），因為只有試用版而長期 BLOCKED。它已有「原子替換＋歷史＋還原」的做法。
- 官方 Skeleton Viewer 3.8.99 的實測行為與 3.8 格式差異見 proposal.md「調查結果」。
- 限制：不新增 Python 套件；不重新散布 Viewer 與 JRE；不 push；`output/v1.4.1/` 唯讀；使用者只做最終驗收。

## Goals / Non-Goals

**Goals**

- `c2s export` 輸出能被官方 3.8 runtime 正確解析的 JSON，動畫與 v1.4.1 在凍結門檻內一致。
- 生成完成後自動在官方 Viewer 顯示；動畫與素材的修改在 Viewer 不重啟下生效；失敗自動回復。
- Agent 以自然語言完成整套流程並自行驗收；交付 `Character-to-Spine-v1.5.0.zip`。

**Non-Goals**

- 不同時維護 4.3 輸出。不做 Mesh、IK、GUI、EXE、新動畫系統。
- 不重新生圖／拆圖／補圖。不修 v1.4.1 既有的美術問題（只歸類、不退步）。
- 不解除 Spine Editor 的 BLOCKED。

## Decisions

### D1｜設計來源不變，只在匯出時轉成 3.8

`rig.json`、`animations.json` 的格式與內容不動（仍是 4.x 語意的絕對座標 bezier）。轉換只發生在 `spine_exporter.build_skeleton`。

- 理由：`exposure`、`quality.refine`、動作量測都以 `animations.json` 為準，已經驗收過；改來源格式會讓全部既有成果重算。
- 放棄的做法：把 `animations.json` 改成 3.8 格式（牽動面大，且失去每個 channel 各自的曲線）；新增第三種中間格式（沒有需要）。

### D2｜曲線轉換：能精確就精確，否則細分，不改線性

每個區段（相鄰兩個關鍵格）：

1. **正規化**：`cx = (t − t0)/(t1 − t0)`、`cy = (v − v0)/(v1 − v0)`，寫成 `curve, c2, c3, c4`。rotate 鍵名 `value → angle`。
2. **可精確表示**（仍須通過誤差檢查：3.8 的 10 段折線近似若超過細分門檻，單一 channel 的區段也要細分）：只有一個 channel；或 x、y 正規化後的控制點相同；或其中一個 channel 整段不變。
3. **不可精確表示**（x、y 曲線不成比例，或起訖值相同但中間有起伏）：在區段中點以 de Casteljau 分割插入關鍵格，遞迴到「以 3.8 取樣規則算出的值」與原 4.x 曲線的最大差低於 D3 的局部門檻，最多細分到 1/240 秒（實測 1/60 在收緊後的細分門檻下不足）；仍不滿足時匯出失敗並指出動畫、骨頭、時間（不靜默輸出）。
4. 相鄰 rotate 關鍵格差值的絕對值大於 180° 時插入中間關鍵格，避免 3.8 走最短路徑而反向（目前資料為 0 個，仍以測試保護）。
5. 原本的 `stepped` 與沒有 `curve`（線性）的關鍵格原樣保留。

- 理由：實測每個角色有 12～118 個 x／y 曲線不同的區段，3.8 無法用一條曲線表示；細分後每段仍是 bezier，Editor 內仍可編輯。
- 代價：部分 translate／scale timeline 的關鍵格會變多；原有關鍵格的時間與數值全部保留，新增的關鍵格在差異報告中列出數量。
- 放棄的做法：全部烘成 30 fps 線性關鍵格（使用者明確禁止，且之後無法編輯）；只取 x 的曲線套用到 y（會改變動作）。

### D3｜凍結的一致性門檻（量測前決定，不得放寬）

以 60 fps 取樣每段動畫的全部時間點（含所有原關鍵格時間與循環接縫的首尾格）：

| 量測 | 門檻 |
|---|---|
| 骨頭世界座標（x、y）差 | ≤ 0.5 px |
| 骨頭世界旋轉差 | ≤ 0.1° |
| 骨頭世界縮放差 | ≤ 0.002 |
| 附件四個角的世界座標差 | ≤ 0.5 px |
| 動畫名稱、數量、長度；骨頭名稱、父子關係、setup 值；插槽順序與附件 | 完全相同 |
| 循環接縫：首格與尾格的姿勢差 | 不大於 v1.4.1 的差 |
| 匯出器內部的細分門檻（局部值） | 0.01 px／0.01°／0.0002（原訂 0.05／0.05／0.001 實測使附件四角差達 0.68 px，已收緊），須使上面各項成立 |

基準值由 v1.4.1 的 `character.json` 以原有的三次 bezier 解法取樣（v1.4.1 所有驗收數值用的同一個解法）；新值由官方 3.8 runtime 取樣。限制：本機沒有獨立的 4.3 runtime，基準端是 Python 解法，這一點寫入驗收報告。

### D4｜獨立的 3.8 runtime：用官方 Viewer jar 內的 runtime 寫一個取樣器

`tools/spine38-sampler/Sampler.java`（約 80 行）：`SkeletonJson` 讀 JSON（自訂 `AttachmentLoader`，不需要 OpenGL 與貼圖）→ 對每段動畫以固定時間間隔 `Animation.apply` + `updateWorldTransform` → 輸出每根骨頭的 `worldX, worldY, a, b, c, d` 與動畫長度（JSON）。執行：`java -cp <viewer.jar>;<sampler.jar> com.esotericsoftware.spine.Sampler character.json 60`（Viewer jar 經過縮減，取樣器需放在同一套件內讀取套件層級欄位）。

- 理由：這是官方 runtime 本身，不是我們重寫的 3.8 解讀，能同時驗證「解析得過」與「取樣數值」。
- 取樣器以 `--release 8` 編譯後的 class 隨 Skill 發佈（只含本專案程式）；執行時才連結使用者機器上的 Viewer jar，所以只需要 JRE。
- Python 端另有約 40 行的 3.8 曲線取樣（`preview.py`，供預覽與壓力量測使用），其結果必須與取樣器在 1e-3 內一致，由測試保護。
- 先做原型確認 jar 內的 runtime 能在沒有視窗的情況下讀 JSON；不行時改用 `LwjglApplication` 隱藏視窗執行同一段程式。
- 放棄的做法：spine-ts 3.8＋Node（多一個執行環境與下載）；只用 Python 重寫（不獨立）。

### D5｜Atlas：自製簡單打包，圖片不變形

`atlas.py`（Pillow）：依高度排序的 shelf 打包；不旋轉、不裁透明邊（`orig` = `size`、`offset` 0）；每個 region 四周 2 px 間距並把邊緣像素外擴，避免線性取樣時相鄰 region 滲色；單頁上限 2048×2048，超過就分頁（`character.png`、`character2.png`…）；輸出 3.8 的 libgdx atlas 文字格式；region 名稱 = 附件名稱。

- PMA：Viewer 的 Premultiplied alpha 選項預設開啟，因此貼圖頁輸出為預乘 alpha。`spine/images/` 保留原始的非預乘 PNG 給 Editor。是否正確以真實 Viewer 截圖的部件邊緣（不得有黑邊或白邊）判定；若實測 Viewer 預設值不同，改為配合實測並記錄。
- 驗證：把每個 region 從貼圖頁還原成非預乘後，與來源 PNG 在 alpha > 0 的像素上顏色差乘上 alpha 後 ≤ 1/255、alpha 完全相同、不透明像素完全相同（8 位元預乘在低 alpha 時無法還原到 1/255），尺寸完全相同。
- 放棄的做法：Spine 的 Texture Packer（需要完整版 Editor）；libgdx `TexturePacker`（jar 內未必有，且多一層 Java 呼叫）。

### D6｜Viewer Bridge：staging → 驗證 → 發佈 → 回復

新模組 `viewer_bridge.py`，沿用 `spine_bridge` 的原子替換做法（抽出共用的 `_atomic_copy`）。

- **偵測**：Java 依序為 `C2S_JAVA` → 共用執行環境內的可攜式 JRE → PATH → 常見安裝位置（Adoptium 等）；Viewer 依序為 `C2S_SKELETON_VIEWER` → 共用執行環境內的 jar。jar 的 SHA-256 必須符合釘選值。
- **同步的一次交易**：
  1. 在 `spine/.staging/` 產生新的 `character.json`、Atlas、貼圖頁。
  2. 驗證：JSON 通過 3.8 檢查並能被取樣器解析；Atlas 的 region 涵蓋全部附件、尺寸相符；貼圖頁能解碼。
  3. 把目前發佈的三類檔案存到 `spine/history/<時間>/`。
  4. 發佈順序：貼圖頁 → Atlas → JSON（JSON 最後，因為它觸發重新載入）；每個檔案 `os.replace`，檔案被占用時短暫重試；只有圖片改變時也重寫 JSON 的修改時間。
  5. 任何一步失敗：從 history 還原已替換的檔案，回報 `FAIL` 與原因；Viewer 持續顯示上一個可用版本。
- **變更偵測**：比對 `rig.json`、`animations.json`、`layers/*.png` 的雜湊與上次發佈的紀錄（`spine/viewer_state.json`）；沒有變更回報 `unchanged`，不碰檔案。
- **行程管理**：`viewer_state.json` 記錄 PID、啟動時間、開啟的檔案。`open` 時若該 PID 仍在且是同一個 Viewer，就只同步、不開新視窗。`close` 結束它。
- **熱更新的認定**：同步後 PID 不變，且真實視窗畫面出現預期的變化，才記為 `hot_reload: PASS`。需要重開才生效時記為 `fallback: restart`。
- **非 ASCII 路徑**：以角色的 `spine/` 為工作目錄、參數只傳 `character.json`，不讓中文路徑經過命令列。原型實測三個簡體中文資料夾；若仍失敗，改為在 `%LOCALAPPDATA%\character-to-spine\viewer\<雜湊>\` 建立 ASCII 路徑的發佈副本（發佈流程相同，只是目的地不同），並記錄在決策文件。
- 放棄的做法：直接覆寫 `spine/` 內的檔案（Viewer 可能讀到寫一半的檔）；另寫檔案監看常駐程式（Viewer 自己會監看，`c2s viewer sync` 由 Agent 在修改後呼叫即可）。

### D7｜輸出位置沿用 `spine/`

Atlas 與貼圖頁放在既有的 `<工作目錄>/spine/`，與 `character.json`、`images/` 同層；發佈包的角色資料夾同時放入 `validation_report.json`。需求列的 `character/` 結構由 `spine/` 滿足，不搬動既有路徑（`preview`、`validator`、`report`、發佈腳本都依賴它）。

### D8｜CLI

- `c2s viewer open|sync|validate|close [-w 工作目錄]`；`sync --restore` 回到上一個發佈版本。
- `c2s run … --viewer`：流程成功後 `open`（已開啟則 `sync`）。沒有 Java 或 Viewer 時整體流程仍成功，Viewer 步驟回報 BLOCKED 與補救方式。
- `c2s export` 一併產生 Atlas。`c2s doctor` 增加 Java、Skeleton Viewer 兩項。
- `c2s spine …`（Editor 橋接）保留，行為不變。
- `--spine-version`：預設 `3.8.99`，只接受 `3.8.x`。

### D9｜真實 Viewer 的證據擷取

`scripts/release/viewer_evidence.py`：以 `c2s viewer open` 啟動 → 用 ctypes 找到視窗、置前 → Pillow `ImageGrab` 擷取視窗區域的連續畫面（每段動畫至少兩個循環）→ 存 PNG 序列與接觸表 → 自動檢查（角色區域非空、沒有大面積純白方塊、畫面隨時間變化、Viewer 行程存活）。

- 切換動畫：先做原型，優先以滑鼠點選 Viewer 的動畫清單；若不穩定，改用證據專用副本把目標動畫排在第一個（Viewer 載入後播放第一個動畫），副本與正式輸出只差動畫順序，並在證據中註明。
- 同步測試的可量測變化：PNG 以明顯標記色替換一個部件（檢查畫面出現／消失該顏色）；幅度以連續畫面的輪廓包絡大小判定；速度以連續畫面的週期判定。
- 這些畫面是官方 Viewer 的真實視窗，與 Python 模擬預覽分開存放、分開標示。

### D10｜驗收狀態與正式版判定

- 四層（Technical／Animation／Visual／Integration）× 10 個角色 × 24 段動畫，結果寫入 `docs/acceptance/v1.5.0/gates.json`，沿用 `release_gate.py` 產生 `RELEASE_GATE.md`。
- **正式版必要門檻**：R1 全部、R2 全部（含不重啟的熱更新）、R3 的四層驗收、Zero New Regression、Clean Install、既有回歸測試全數通過。
- **不列為必要**（如實標示狀態，不影響正式版）：Spine Editor 的 `.spine` 匯入／儲存／編輯（BLOCKED，無授權）；v1.4.1 既有且歸類為「既有」的美術盲審未通過項目；Codex 端的實跑（Codex 無法使用時 BLOCKED，Claude Code 端必須 PASS）。
- 任何必要門檻不是 PASS → 交付標為 `v1.5.0 Release Candidate`。

### D11｜獨立審查（Subagent）

| 時點 | 審查者 | 交付給它的東西 |
|---|---|---|
| R1 實作後 | 架構審查 | 匯出器 diff 與 3.8 runtime 原始行為，不給結論 |
| R2 實作後 | 程式審查 | Viewer Bridge、Atlas 的 diff |
| R3 驗收 | 美術目視審查 ×2（有視覺能力，互不知道對方結論） | 真實 Viewer 畫面與 3.8 逐格算圖、v1.4.1 對應畫面；不給數值報告 |
| 交付前 | 驗收稽核 | `gates.json` 與證據檔，檢查每個 PASS 是否真有證據 |

Subagent 無法使用時改由獨立的檢查腳本與另開的 session 執行，並在報告中註明。

## Risks / Trade-offs

- [3.8 的 10 段折線讓大幅度曲線誤差超過門檻] → D2 的細分以 3.8 取樣規則計算誤差，自動加關鍵格；關鍵格增加量寫入差異報告。
- [jar 內的 runtime 無法在沒有視窗時執行] → D4 的原型是第一個工項；備案是隱藏視窗執行。
- [Viewer 在 Java 17 或本機顯示卡上無法啟動] → 第一個 R2 工項就實際啟動；必要時安裝可攜式 Java 8 再試；仍失敗則 R2 標為 BLOCKED 並交付 RC。
- [簡體中文路徑經過 Java 命令列變亂碼] → D6 的工作目錄相對路徑；備案 ASCII 發佈副本；三個實際角色都要實測。
- [Viewer 讀到寫一半的檔案] → 原子替換、JSON 最後發佈、驗證在 staging 完成；10 次以上連續同步測試，每次檢查行程存活與畫面正常。
- [PMA 設定不符造成黑邊／白邊] → 以真實截圖的部件邊緣判定，並由目視審查者檢查局部放大圖。
- [螢幕擷取被其他視窗遮住] → 擷取前把 Viewer 置前並核對視窗矩形；擷取失敗就重試，不以模擬畫面代替。
- [取樣器連結 Spine Runtimes 的授權] → 只在本機呼叫使用者自己取得的官方 jar，不散布任何 Esoteric 的程式；寫入 `LICENSES.md`。把 runtime 整合進產品需要 Spine 授權，屬使用者的授權事項，交付報告中註明。
- [官方下載網址或雜湊與本機 jar 不同] → 安裝時核對釘選的 SHA-256；不符就不安裝並說明，可用 `-ViewerJar <路徑>` 指定使用者自己的檔案（同樣核對版本）。
- [關鍵格變多影響之後在 Editor 內編輯] → 只有無法精確表示的 translate／scale 區段會細分；rotate 在折線誤差低於細分門檻時精確換算，否則同樣細分。

## Migration Plan

1. 自 `8e0f33e` 建立分支 `feat/v1-5-0-spine38-viewer`；建立基準（commit、SHA-256 清單、矩陣、完整測試結果）。
2. R1：原型（取樣器）→ 匯出器與 3.8 取樣 → 改寫受影響的測試 → 把 `output/v1.4.1/acceptance/` 的 10 個工作目錄複製到 `output/v1.5.0/acceptance/` 後只重跑 `export`／`validate`／`preview` → 逐格比對 → R1 Gate。
3. R2：Viewer 啟動原型 → Atlas → Viewer Bridge 與 CLI → 安裝腳本 → 全角色載入與熱更新實測 → R2 Gate。
4. R3：Skill 文件 → 四層驗收與獨立目視審查 → 問題歸類 → 修正遷移造成的問題並重驗 → R3 Gate。
5. Release：版本號 1.5.0、文件、打包、Clean Install Test、release gate、最終報告。
6. 回復方式：所有變更都在新分支的本機 commit；v1.4.1 的分支、輸出與安裝包不動，放棄時切回原分支即可。已安裝的 v1.4.1 Skill 只在 Clean Install Test 的獨立資料夾內測試，不覆蓋使用者現有安裝，直到使用者驗收後自行安裝。

## Open Questions

以下都以原型實測決定，不需要使用者回答；結果寫入 `docs/DECISIONS.md`。

- Viewer 動畫切換用滑鼠點選還是「目標動畫排第一」的證據副本（D9）。
- 非 ASCII 路徑用工作目錄相對路徑是否足夠，或需要 ASCII 發佈副本（D6）。
- Viewer 的 Premultiplied alpha 實際預設值（D5）。
- 官方 Viewer jar 的下載網址與雜湊是否與本機檔案一致（安裝腳本釘選值）。
- 報告中「17 段」的出處（基準工項追查）。
