# Design

## Context

動機見 proposal.md。以下是 2026-11-27 開工時實測到的事實。

| 項目 | 事實 | 來源 |
|---|---|---|
| 記憶體 | 整機 15.7 GB，開工時可用 0.7 GB。佔用來自 Chrome、多個 VS Code、三個 Claude 程序、Headroom proxy；pytest 與 c2s 各只有幾百 MB | `Get-CimInstance Win32_OperatingSystem`、程序清單 |
| 上一輪「被停止」的 Codex 驗收 | 外層 shell 被終止，但 `codex exec` 與 `c2s run` 的程序樹仍在執行並持續寫 log | PID 15628、35076 |
| Spine | 試用版 4.3.08（Editor 4.3.26），裝在 `C:\Software\spine\Spine Trial`，只有安裝登錄找得到；現有 `find_spine()` 只查 `Program Files`，偵測不到 | 登錄 Uninstall 機碼 |
| 整合指南 | 專案內沒有 PDF；`Downloads` 有同名 `.docx`，已讀 | 檔案搜尋 |
| v1.2.0 程式狀態 | 全部未提交（使用者未要求提交）。已打包快照 | `output/snapshots/v1.2.0-source-and-specs.zip` |
| E1 正式計次 | `人.png` body：第一輪 3 次是方法開發（已封存），第二輪 3 次是正式計次並已用盡 | `examples/real/人.overrides/provenance.json`、`output/experiments/round1_provenance/` |

## Goals / Non-Goals

**Goals:**

- 每個「自主修正」行為都有一個程式入口與一個會失敗的測試，不只寫在 SKILL.md。
- 任何中斷後都能從最近的檢查點續跑。
- 數值通過不等於通過：目視判定是狀態的一部分。
- Spine 相關動作在沒有授權時誠實回報 BLOCKED，程式路徑仍以模擬執行檔測試。

**Non-Goals:**

- 桌面面板、Tkinter Launcher、Skeleton Viewer 整合（只做評估，寫入報告）。
- 為了達成人工部件數目標而放寬任何門檻。
- 在 Python 內呼叫圖像生成。

## Decisions

### D1. 重工作一次只跑一個，測試分批並留檢查點

`scripts/run_tests.py` 以測試檔為一批，逐批啟動 pytest 子程序。每批結束把通過數、失敗清單、耗時與該程序的記憶體峰值寫入 `output/test_runs/<名稱>.json`。開始下一批前讀可用實體記憶體，低於下限就存檔並以特定結束碼停止。`--resume` 只跑沒有通過紀錄的批次。

- 替代方案：`pytest-xdist` 或單一 pytest 程序。否決，前者增加並行記憶體，後者中斷後要全部重跑。
- 開發期間的規則：Codex 生成、完整測試、四張圖重跑三者不同時進行。

### D2. 流程續跑用階段指紋

`pipeline.run(..., resume=True)` 讀寫 `<工作目錄>/run_state.json`。每個階段的指紋是「c2s 版本、該階段讀取的輸入檔內容雜湊、動作參數」。指紋相同且該階段的輸出檔存在才跳過。預設（不帶 `--resume`）行為不變，仍然每次從頭重建，保持既有「重跑結果相同」的保證。

- 替代方案：預設就續跑。否決，使用者在工作目錄手改檔案時會被舊成果蓋住判斷。

### D3. 邊界貼齊放在遮罩產生之後、切圖之前

新模組 `refine_mask.py`。對每個多邊形部件：

1. 取「看得見的邊界」：多邊形邊界上沒有被更高 z 的遮罩蓋住的部分，向兩側各擴 `BAND` 像素成窄帶。
2. 窄帶內跑 GrabCut：遮罩內縮區為確定前景，遮罩外擴區以外為確定背景，窄帶為待定。
3. 量測：貼齊前後，可見邊界像素上的影像梯度平均值，以及面積變化比例。
4. 梯度沒有提高，或面積變化超過上限，就還原成原多邊形。結果寫入 `metadata.json` 的 `mask_refine`。

只處理窄帶，所以最大影響是邊界移動 `BAND` 像素。遮罩部件（`mask` 欄位）與被遮住的邊界不處理。

- 替代方案：整個部件跑 GrabCut。否決，多色部件（上衣加花朵）會被切碎。
- 這一步也是 E1 的前置：部件可見像素純淨，對齊與接縫量測才準。

### D4. 生成式補圖的狀態改用事件紀錄推導

`provenance.json` 每個部件的 `attempts` 仍是唯一事實來源，新增三種事件與欄位：

```json
{"parts": {"body": {
  "attempts": [
    {"verdict": "reject", "source": "generated", "strategy": "mask", "sha256": "…", "raw_source": "…/exec-….png", "metrics": {}, "reasons": []},
    {"verdict": "interrupted", "strategy": "mask-local", "prompt": "…"},
    {"verdict": "pending", "strategy": "reference", "prompt": "…"},
    {"verdict": "pass", "review": {"verdict": "fail", "note": "殘留琴弦", "by": "codex"}}
  ],
  "reopened": [{"after_attempt": 3, "reason": "…", "date": "…"}],
  "accepted": null
}}}
```

- 剩餘次數＝3 −「最後一次重開或最後一次有效通過之後」的 reject、interrupted 與被目視判為 fail 的 pass。
- `c2s prepare --begin <部件> --prompt "…"` 寫入 `pending`（若已有 `pending` 先改成 `interrupted`），回傳剩餘次數、建議策略與 `gen_inputs` 路徑。`--generated` 匯入時填入這筆 `pending`；沒有 `pending` 時維持 v1.2.0 行為（直接新增一筆），所以舊流程與舊測試不變。
- `--reopen <部件> --reason "…"` 只加一筆 `reopened`。
- 原始檔比對：匯入時算 SHA-256，在 `$CODEX_HOME/generated_images`（預設 `~/.codex/generated_images`）找大小相同且雜湊相同的檔案，找到記 `raw_source`，找不到記 `null`。

### D5. 下一個策略用一張表

`STRATEGIES = ["mask", "mask-local", "reference"]`。拒絕時回傳清單中下一個尚未用過的策略與針對失敗原因的一句提示。`mask-local` 把 `gen_inputs` 裁到部件範圍加邊距，讓生成工具只看局部、解析度更高。`reference` 另外附上同角色、該部件看得見的參考圖。策略只是建議與紀錄欄位，實際 Prompt 由 Agent 依 `references/generative-repair.md` 組合。

### D6. 遮擋物殘留量測

補上的像素若「低頻顏色接近同位置的原遮擋物」而且「不接近該部件由可見像素延伸出來的顏色（現有的 OpenCV 草稿）」，算殘留。`occluder_residue` 是這類像素佔補圖區的比例。門檻用 v1.2.0 已有的生成檔校準（已知目視結果：c4 arm_r 有花瓣、c1 hair_back 頂端混入花冠、三條腿乾淨），凍結後用本輪新生成的部件驗證。

### D7. 目視判定是一等資料

`c2s review <部件> --verdict pass|fail|unsure --note "…" --by "<判定者>"` 寫入該部件已採用嘗試的 `review`。`fail` 會撤回 override（還原上一個成果或刪除）、把該嘗試計為失敗。`validate` 新增 `visual_review` 檢查，規則見 quality-gates 規格。檢查圖由 `prepare` 在採用生成圖時輸出到 `visual_review/<部件>.png`（原圖、圖層、移開遮擋物後的合成）。

第二審查者用 Codex（`codex exec -i <檢查圖>`），它是不同廠商的模型；四張面試圖已有交給 Codex 的許可。判定者欄位如實記錄。

### D8. Spine Bridge 是薄層

`spine_bridge.py`：

- `detect()`：環境變數、PATH、登錄 Uninstall 機碼、常見路徑、`~/SpineTrial`、`~/Spine`。回傳路徑、Launcher 版本、Editor 版本、是否試用版。
- `import_project(wd)`：呼叫 `Spine -i <json> -o <spine/projects/character_vNNN.spine> -r`，版本號取現有檔案最大值加一，不覆蓋。試用版回 BLOCKED。
- `open_project(wd)`：以偵測到的執行檔開啟最新專案。
- `sync_image(wd, part)`：把 `layers/<部件>.png` 寫到 `spine/images/`，先寫暫存檔再 `os.replace`，舊檔移到 `spine/history/<時間>/`。尺寸不同就拒絕。`--restore` 還原。
- 測試用一個假的 `Spine.com`（Python 腳本包成 `.cmd`）驗證指令列、版本遞增與不覆蓋。真實匯入的驗收依授權為 BLOCKED。

CLI：`c2s doctor`、`c2s spine import|open|sync`。既有 `c2s export` 行為不變。

### D9. 安裝腳本只做引導，檢查邏輯放 Python

`install.ps1` 隨 ZIP 發佈：找 Python 3.11 以上 → 把 Skill 複製到 `~/.agents/skills`（Codex）與 `~/.claude/skills`（存在時）→ 在 `%LOCALAPPDATA%\character-to-spine\runtime` 建 venv 並安裝內附 wheel → 執行 `c2s doctor` 印出中文結果。`-Uninstall` 只刪這三個位置。`-SkillRoot`、`-RuntimeRoot` 參數供測試與自訂位置使用。啟動器 `venv_dir()` 的候選順序改為：共用執行環境、Skill 內、專案 `.c2s-runtime/`。

- 共用執行環境在沙盒外建立，沙盒內只需讀取，所以 Codex 不必開網路權限。這一點要在一條指令驗收中實測。

### D10. E1 的處理順序

1. 先套用 D3，重新產生 `gen_inputs`，看 body 的可見像素是否變乾淨。
2. 對齊改用「洋紅區以外的整張圖」當錨點（生成工具被要求不改動這些像素），部件可見像素只用來判定是否被改畫。可見像素少於門檻時不再用部件自身對齊。
3. 以 `--reopen` 留下理由後，依 D5 的策略順序最多再試 3 次。
4. 仍不通過就維持 needs_manual，報告寫明每次的量測與目視結果。不調整門檻。

## Risks / Trade-offs

- [GrabCut 在純色合成角色上行為不穩] → 逐部件還原機制加上「邊界本來就準確時輸出不變」的測試；既有測試全部要過。
- [殘留量測在部件與遮擋物同色時失效（手腕花環與花束）] → 它只是 Layer 1 的一項，Layer 2 目視判定才是最後關卡；報告如實列出校準結果。
- [目視判定者是模型，可能誤判] → 不確定時標 BLOCKED；用第二個不同廠商的模型複審；兩者不一致時取較嚴的一方。
- [Codex 生成耗時且這台機器記憶體吃緊] → 序列執行，生成前登記，隨時可中斷續跑。
- [試用版無法驗證真實匯入] → 指令列以假執行檔測試，真實驗收標 BLOCKED，不產生任何 `.spine`。
- [安裝腳本寫入使用者層目錄] → 只寫三個固定位置，可用參數改向，移除只刪自己建立的東西。

## Migration Plan

- `provenance.json` 舊檔沒有新欄位時視為：無 `pending`、無 `reopened`、`review` 未判定。v1.2.0 已通過的部件在 v1.2.1 的 `visual_review` 會是 NOT_TESTED，直到補上判定。
- 回退：`output/snapshots/v1.2.0-source-and-specs.zip` 與 `dist/character-to-spine-skill-v1.2.0.zip` 保留。

## Open Questions

- 完整版 Spine 授權到位後，`-e json` 往返與「編輯、儲存、重新開啟」驗收（K-01、K-10）。
- Ref_pic 六張的雲端許可。未取得前相關項目為 NOT_TESTED。
