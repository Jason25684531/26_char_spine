# Proposal

## Why

v1.1.0 的補圖只有 OpenCV 邊緣延伸，大面積遮擋一律變成 `needs_manual`（六張全身角色共 19 個人工補畫部件，面試角色的吉他後身體、頭髮後手臂、裙下腿部都在其中），動畫也只有一個站姿跳躍模板（K-37）。Codex 內建 `image_gen` 不需要 API Key 就能生成遮擋部件，而專案既有的 `<圖名>.overrides/` 與 `c2s prepare --replace` 已經是「外部圖檔匯回」的接縫，所以只要補上「對齊、保留原始可見像素、融合、來源紀錄」這一段，就能把生成式補圖接進現有 Python Core，不必重建系統。

## What Changes

- **Codex-first 操作**：Skill 在 Codex 以一條 Command 完成全流程；先以實測（真的生成檔案）確認內建 `image_gen` 可用，不可用時照實回報並退回 v1.1 的 OpenCV＋人工補畫流程，不自動改用付費 API 或 CLI fallback。
- **生成式補圖**：新增「Codex 呼叫 `image_gen` → Python 接收圖檔 → 對齊原圖座標 → 保留原始可見像素、只在被遮擋區使用生成像素 → 接縫融合 → 品質判定」流程。新狀態 `ai_repaired`；不合格重做最多 3 次，仍不合格為 `needs_manual`。
- **來源紀錄**：每個生成部件在永久素材目錄留下原圖、部件、Prompt、工具、檔案路徑、雲端處理許可與品質判定。
- **雲端處理許可**：角色圖片預設仍不外傳。**BREAKING（規則放寬）**：使用者對該角色明確許可後，才可把圖片交給 Codex 內建 ImageGen；沒有許可紀錄時 Python 拒絕匯入生成圖。
- **指定部件修正**：自然語言「重新補齊吉他後方的身體，其他部件保持不變」只重做該部件，其餘圖層檔案內容不變。
- **優先使用真實素材**：其他姿勢參考圖中有看得見的同一部件時，先用原始像素，不生成。
- **拆圖邊界**：多邊形邊界在窄帶內貼齊影像邊緣（僅 OpenCV），以面試角色的接縫量測證明有改善才納入。
- **動作設計**：四支參考影片產出含時間點與影格的動作分析報告；Idle／Happy 依姿勢選擇動作變體（不再全部站姿跳躍）；頭髮、裙襬、飾品延遲跟隨；新增循環接縫與「舉手被頭髮遮住」的自動檢查；自然語言可調整動作活潑度與擺動量。
- **交付**：v1.2.0 Skill ZIP、v1.1.0 基準與新舊比較報告、README、CHANGELOG（新建）。

不做：Web、模型訓練、本機大型模型、多引擎分流；See-through／SAM／LaMa／Qwen-Image-Layered／OCS 不列為依賴。不刪除 Claude Code 相容性與 OpenCV 流程。

## Capabilities

### New Capabilities

- `generative-repair`：生成式補圖的匯入契約——對齊、原始可見像素保留、融合、品質判定、有限重做、來源紀錄、雲端許可、單一部件修正。
- `codex-skill-experience`：Codex 上的安裝、一條 Command、`image_gen` 可用性實測與降級行為、自然語言操作。
- `reference-motion`：參考影片動作分析報告、依姿勢選擇動作變體、延遲跟隨、循環接縫與遮擋順序檢查、自然語言動作調整。

### Modified Capabilities

- `generalization-test-set`：「使用者圖片不外傳」改為「未經使用者明確許可不外傳」，泛化測試執行器本身仍不得對外連線。

## Impact

- 程式：`image_processor.py`（融合匯入、`ai_repaired` 狀態、邊界貼齊）、`cli.py`（`prepare --generated`）、`animation_builder.py`（動作變體表、延遲跟隨）、`quality.py`（循環接縫、遮擋檢查）、`report.py`（來源與比較）、`analyzer.py`（parts.json 新增選填欄位）。
- Skill：`skills/character-to-spine/SKILL.md`、`references/parts-format.md`，新增 `references/generative-repair.md`；`scripts/build_skill.py` 版本 1.2.0。
- 資料格式：`parts.json` 只新增選填欄位（`motion_style`、`motion_overrides`），既有檔案不必修改；`<圖名>.overrides/` 新增 `provenance.json`。
- 依賴：不新增 Python 套件（OpenCV、NumPy、Pillow 已足夠）。執行期新增對 Codex 內建 `image_gen` 的選用依賴。
- 外部阻礙不變：`.spine` 原生專案仍需完整版 Spine（K-01），沒有授權時記為 BLOCKED。
