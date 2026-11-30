# 架構

完整設計與決策理由見 `openspec/changes/archive/2026-11-30-character-to-spine-mvp/design.md`。這份是摘要。

## 分工

```
Agent（Skill）          看圖 → 寫 parts.json → 檢視 layer_preview / 預覽 GIF → 修正
                                     │
                                     ▼
Python Core（c2s）  analyze → prepare → rig → animate → expose → refine（含 export）→ validate → preview
                                     │
                                     ▼
Spine CLI（完整版）            JSON → .spine → 匯出回 JSON 比對
```

語意判斷（哪裡是頭、手）只發生在 Agent 層；Python 只處理資料，可以獨立執行。Claude Code 與 Codex 使用同一份 Skill。

## 模組

| 檔案 | 職責 |
|---|---|
| `cli.py` | 指令解析、結束碼（0 完成／1 失敗／2 需補資料）、錯誤紀錄 `c2s_error.log` |
| `pipeline.py` | 工作目錄解析、`run` 串接全部步驟 |
| `analyzer.py` | 讀圖、去背、座標格線圖、`parts.json` 檢查 |
| `image_processor.py` | 切圖、遮擋分級修補、單一部件重做與替換、修補任務、檢查圖 |
| `providers/` | 修補函式介面 `repair(rgb, unknown) -> rgb`，目前只有 OpenCV 實作 |
| `rig_builder.py` | preset、由 metadata 推算骨頭與附件 |
| `animation_builder.py` | Idle／Happy／Walk／Shake 模板（依 role 查表、乘上 motion）；`--motion` 可指定多個 |
| `cleanliness.py` | 圖層雜訊：切圖時清理（小島、範圍裡的小洞、邊緣染色、碎屑），寫出後量測 |
| `exposure.py` | v1.4.0：逐格算出每個部件在交付動畫中露出的像素，圖層只留看得見的像素與露出圈；記錄補圖適用的動畫 |
| `spine_exporter.py` | Spine JSON 組裝、Spine CLI 匯入與往返驗證 |
| `preview.py` | 骨架求值器：驗證用的初始姿勢算圖、Python Simulation Preview |
| `validator.py` | 檢查實際輸出，產生 `validation_report.json` |

## 工作目錄

每個角色一個目錄，每一步讀前一步的檔案、寫自己的檔案，可以從任何一步接續：

`source_rgba.png`、`grid_overlay.png`、`analysis.json`、`parts.json` → `layers/`、`metadata.json`、`missing_parts.json`、`repair_tasks.md`、`layer_preview.png`、`overrides/` → `rig.json` → `animations.json` → `spine/character.json`、`spine/images/`、`spine/character.spine`（完整版）、`export_report.json` → `validation_report.json` → `preview/*_python_simulation_preview.gif`

## v1.4.0：被遮住的區域只補露出圈

```
prepare   整個被遮區先補成草稿（expose/draft/ 會留一份）
animate   產生所有指定的動畫
expose    30 fps 加全部關鍵影格逐格重建畫面：
            前方圖層還讓多少光透過來 ──反算回部件圖層座標──► 所有影格取聯集 ──外擴接縫餘量──► 露出圈
          圖層 ＝ 原圖看得見的像素 ＋ 露出圈；其餘透明
          露出圈的可靠度（留出驗證誤差、輪廓露出比例）決定是自動通過還是列人工
refine    逐格品質檢查。露出不靠縮小動作處理；關節縫隙的基準用裁切前的草稿算
validate  exposure_scope：動畫或圖層順序和補圖當時不同就 FAIL；layer_cleanliness：圖層雜訊
```

設計理由見 `docs/DECISIONS.md` D-90～D-96；規格在 `openspec/specs/`（變更原文在 `openspec/changes/archive/2026-11-30-skill-v1-4-0-exposure-driven-pipeline/`）。
