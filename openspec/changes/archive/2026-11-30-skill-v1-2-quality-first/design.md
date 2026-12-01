# Design

## Context

動機見 proposal.md。以下是 2026-11-27 實際查到的現況，設計都建立在這些事實上。

**程式現況（已讀）**

- `c2s run` 依序 analyze → prepare → rig → animate → refine → validate → preview（`pipeline.py`）。
- 補圖只有一個 provider：`providers/__init__.py` 的 `opencv_repair`（Telea）。被遮擋超過 35% 或補圖不可靠且露出的部件變成 `needs_manual`。
- 外部圖檔匯回的接縫已存在：`c2s prepare --replace NAME=PNG` → `_apply_override` → 永久保存到 `<圖名>.overrides/<部件>.png`。它接受整張畫布大小或與自動圖層同大小的 PNG，**整個取代圖層**，不保證原始可見像素不變。
- 動畫只有 `TEMPLATES = {"idle", "happy"}` 各一個模板，Happy 是站姿跳躍（K-37）。頭髮、裙襬已有次要動作但沒有延遲。
- 沒有 CHANGELOG 檔。`skill-v1-2-quality-first` 變更目錄原本不存在，本次新建。

**Codex 環境（已查，尚未實測生成）**

| 項目 | 查到的事實 | 性質 |
|---|---|---|
| Codex CLI | `codex-cli 0.172.0` 已安裝 | 實測 |
| 功能旗標 | `codex features list`：`image_generation stable true`、`view_image stable true` | 實測 |
| ImageGen Skill | `~/.codex/skills/.system/imagegen/` 存在 | 實測 |
| 能否真的生成檔案 | 未執行 | **未驗證**，任務 1.x |

官方 ImageGen SKILL.md（本機複本）對設計有約束力的四點：

1. 內建 `image_gen` 不需要 `OPENAI_API_KEY`；CLI fallback 需要，且只有使用者明確要求才可用。
2. 內建工具**沒有可依賴的輸出路徑參數**：檔案落在 `$CODEX_HOME/generated_images/...`，要用就得事後複製進專案。
3. 編輯本機圖片要先用 `view_image` 把圖載入對話；**不承諾任意檔案路徑編輯**。
4. **遮罩是 CLI fallback 專屬參數**，內建工具沒有精確遮罩控制。

第 2、4 點決定了分工：對齊、裁切、遮罩、融合全部由 Python 在生成之後完成。

**限制**

- 使用者在 `.gitignore` 新增了 `openspec/*`（未提交）。本變更的規劃文件因此不會進版控；不更動這個設定。
- `.spine` 原生專案仍需完整版 Spine（K-01）。

## Goals / Non-Goals

**Goals:**

- 生成式補圖以最小改動接進現有流程：一個新的匯入入口，其餘沿用 overrides 機制。
- 生成像素永遠不能改到原始可見像素，這件事由程式保證，不靠 Prompt。
- 每一階段結束都有可重跑的檢查；品質沒被證明之前不改正式流程。
- Claude Code 上的行為與 v1.1.0 相同。

**Non-Goals:**

- Python 直接呼叫任何圖像生成 API。
- 圖像生成 provider 抽象層或多引擎分流。只有一條路徑：Agent 生成檔案 → Python 匯入。
- Spine draw-order 時間軸、IK、Mesh 變形（需要時另案）。
- 半身構圖支援（K-40）。

## Decisions

### D1. 邊界：Python 只收檔案，不知道 ImageGen 存在

新增 `c2s prepare --generated NAME=PNG`。Python 的輸入是「一張 PNG＋來源紀錄」，輸出是圖層與判定。ImageGen 的呼叫、`view_image`、從 `$CODEX_HOME` 複製檔案都寫在 SKILL.md 的 Agent 步驟。

- 為什麼：內建工具沒有 Python API（官方第 2、3 點）。這條邊界也讓同一個入口可以收「取自其他參考圖的真實部件」與未來任何來源。
- 替代方案：在 `REPAIR_PROVIDERS` 註冊 imagegen provider。否決，因為 provider 介面是同步的 `repair(rgb, unknown)`，Python 無法呼叫 Agent 工具；硬做會變成必須 API Key 的 CLI fallback。

### D2. 融合演算法：對齊 → 原圖蓋回 → 窄帶羽化

資料形狀（`<圖名>.overrides/provenance.json`，一個角色一份）：

```json
{
  "image": "人.png",
  "cloud_consent": {"granted": true, "date": "2026-11-27", "scope": "codex-builtin-image_gen"},
  "parts": {
    "body": {
      "source": "generated | reference",
      "tool": "codex image_gen (built-in)",
      "reference_image": null,
      "prompt": "...",
      "attempts": [
        {"file": "generated/body_1.png", "visible_mae": 0.031, "seam_delta": 0.08,
         "outside_ratio": 0.0, "verdict": "pass | reject", "reason": null}
      ],
      "accepted": "generated/body_1.png"
    }
  }
}
```

步驟：

1. **對齊**：以該部件原本看得見的像素為錨，在生成圖上估計相似變換（縮放＋位移，不含旋轉以外的形變）。用 OpenCV 既有功能（特徵比對或 ECC），不加套件。
2. **拒絕整張重繪**：對齊後可見區域誤差 `visible_mae` 超過門檻即拒絕。這同時擋掉「ImageGen 重畫了整個角色」。
3. **合成**：圖層＝生成像素（僅限該部件的多邊形範圍內、被遮擋區）＋**原圖可見像素原樣蓋回**。可見像素與原圖差異為 0 是合成方式的必然結果，另以測試斷言。
4. **接縫**：只在被遮擋側的窄帶內做顏色匹配與羽化，帶寬有上限，不往可見側滲透。
5. **判定**：`visible_mae`、`seam_delta`（接縫兩側色差）、`outside_ratio`（生成內容超出部件範圍的比例）。通過 → 存入 overrides，狀態 `ai_repaired`；不通過 → 不寫圖層，記一筆 attempt。
6. **重做上限**：`attempts` 滿 3 筆且沒有通過 → `needs_manual`。次數由 `provenance.json` 計算，Agent 無法繞過。

- 為什麼不直接用 `--replace`：它整個取代圖層，生成圖會改到可見像素，違反「維持原始可見像素」。
- 替代方案：讓 ImageGen 直接輸出透明部件。否決為唯一手段，因為內建工具無遮罩、座標不可控；但 Prompt 仍會要求透明背景以減少對齊誤差。
- 門檻數值在第二階段用三項實驗校準後凍結，寫入 `docs/DECISIONS.md`；之後不得為個別角色調整。

### D3. 雲端許可是結構性檢查

`prepare --generated` 在 `provenance.json` 沒有 `cloud_consent.granted: true` 時直接失敗（來源為 `reference` 的不需要）。Agent 依 SKILL.md 詢問使用者一次，得到同意才用 `c2s consent <圖片>` 寫入。SKILL.md 的規則由「不要上傳到其他服務」改為「未經許可不上傳；許可只涵蓋 Codex 內建 image_gen」。

- 為什麼：只寫在 SKILL.md 的規則曾被 session 違反（K-36）。把檢查放進程式，違規時流程會停。

### D4. 先實驗、後整合：實驗不碰正式流程

第二階段用獨立腳本 `scripts/repair_experiment.py`（輸入：圖片、部件、生成圖；輸出：融合結果、前後對照圖、量測值）跑三項實驗。它 import 之後要進 `image_processor.py` 的同一個融合函式，所以實驗證明的就是正式程式。三項中至少兩項通過且目視確認沒有破壞角色設計，才進第三階段把入口接到 `prepare` 與 SKILL.md；否則停下回報，不整合。

- 三項實驗對應的角色與部件在任務 3.1 逐張檢視四張面試圖後決定（KNOWN_ISSUES K-07 已知 `人.png` 有 body、hair_back、leg_l、leg_r 被大面積遮擋）。

### D5. 拆圖邊界：窄帶貼齊，量測通過才留

在 parts.json 多邊形邊界兩側固定寬度的窄帶內，用影像邊緣把交界線貼到實際輪廓（OpenCV GrabCut 或 watershed，以多邊形內外為種子）。以面試角色的「動畫中接縫／多帶相鄰部件像素」量測前後比較；沒有改善就不合併這段程式。

- 替代方案：SAM 等分割模型。依使用者指示不列為依賴，除非這個做法實測無效。

### D6. 動作變體用表格，不用條件分支

`TEMPLATES` 由 `{motion: 模板}` 擴成 `{motion: {style: 模板}}`。`motion_style` 的預設值由骨架事實推導（雙手 attach 同一道具 → 不舉手的變體；站姿空手 → 現有跳躍；其餘 → 回報不適用），parts.json 可選填 `motion_style` 覆寫。每個變體的週期、幅度註明參考影片分析報告的段落。

- 現有站姿跳躍模板原樣保留為其中一列，既有測試不用改。
- 延遲跟隨：次要部件的關鍵影格依骨頭鏈深度加相位延遲，一個參數。
- 自然語言調整：Agent 把「更活潑」「頭髮多擺」寫成 parts.json 的選填 `motion_overrides`（例如 `{"happy": {"energy": 1.3, "hair_swing": 1.5}}`），乘在模板幅度上。使用者不碰 JSON；值有上下限，超出即報錯。

### D7. 兩個新品質檢查

- `loop_seam`：最後一格與第一格的骨頭位置差與速度差。
- `occluded_limb`：動作中肢體可見面積相對 setup pose 的下降比例（偵測 K-39）。修正方式是 Agent 調整 parts.json 的 `z`；refine 的自動縮幅**不**處理這一項，避免用降低幅度達成驗收。

### D8. Spine-SKILL 規則的落實方式

每條採用的規則必須落在三處之一並留下對照表（`docs/` 內）：品質檢查（程式）、模板參數（程式）、SKILL.md 第 5 步的目視檢查項目。只寫進文件而沒有對應檢查或結果的規則，在對照表標為「未落實」。

### D9. Codex 上的一條 Command

預定寫法：`codex exec "$character-to-spine 請將 <圖片> 拆補圖、建立骨架，製作 Idle／Happy 動畫並輸出 Spine。"`，互動模式則直接輸入同一句。`$<skill 名稱>` 的呼叫語法與 `codex exec` 下內建 `image_gen` 是否可用，都在任務 1.x 實測後才寫進 README；實測不符就以實測為準。

## Risks / Trade-offs

- [內建 `image_gen` 在 `codex exec` 或目前帳號方案下不可用] → 第一階段就實測；不可用即停在第一階段回報，後續退回 v1.1 流程，不引入其他服務。
- [ImageGen 無遮罩，容易重畫整個角色、改變比例] → D2 的 `visible_mae` 拒絕＋原圖蓋回；最壞情況是三次都被拒、部件維持 `needs_manual`，不會比 v1.1 差。
- [3D 算圖風角色的光影接縫難以匹配] → 接縫只在被遮擋側處理，量測不過就不採用；19 → 9 是目標不是保證，達不到時照實回報數字。
- [生成結果不可重現] → 通過的生成檔存進永久素材，重跑不再生成（generative-repair 的「刪除 output 後重建」）。
- [自動對齊在可見區域很小時不穩定] → 可見像素少於門檻時不嘗試對齊，直接拒絕並記錄原因。
- [放寬「不上傳」規則] → 預設仍是不上傳；許可逐角色、寫入紀錄、報告揭露。
- [動作變體增加後模板維護成本上升] → 只做參考影片與四張面試圖需要的變體，其餘姿勢回報不適用。
- [Skill 驗收需要真的跑 Codex，耗時且消耗使用者額度] → 驗收腳本沿用 `acceptance.py` 的做法，多一個 Codex 執行器；次數控制在面試四張圖。

## Migration Plan

- `parts.json` 只新增選填欄位，既有檔案與 `--replace` 行為不變。
- 沒有 `provenance.json` 的既有 overrides 視為人工修補圖（狀態 `replaced`），行為與 v1.1.0 相同。
- 回退：移除 SKILL.md 的生成步驟即回到 v1.1 行為；`dist/character-to-spine-skill-v1.1.0.zip` 保留。

## Open Questions

- Spine-SKILL 的實際位置（專案內沒有找到）。不影響第一到第三階段；第四階段開始前需要使用者提供路徑或連結，沒有的話 D8 的對照表記為 NOT_TESTED。
- 兩張陌生角色尚未提供，記為 NOT_TESTED，不阻擋。
