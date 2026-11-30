# v1.5.1 清理紀錄

依據：`audit.md`（全專案稽核，附錄 B）。原則：全專案找不到引用才刪；有疑慮的保留。

## 第一批（分支起點 0ef6b91 之後的第一個 commit）

| 刪除 | 行數 | 引用檢查 | 結果 |
|---|---|---|---|
| `scripts/dev/export_generalization_docs.py` | 51 | `git grep -l <名稱>`（排除檔案本身） | 只有歷史文件提到 |
| `scripts/dev/manual_compare.py` | 83 | 同上 | 只有 CHANGELOG 與歷史文件 |
| `scripts/dev/own_color_fill.py` | 54 | 同上 | 只有 CHANGELOG 與 DECISIONS |
| `scripts/dev/repair_sources.py` | 51 | 同上 | README 的連結指向同名的 .md 報告，不是這支腳本 |
| `scripts/dev/review_sheets.py` | 91 | 同上 | `image_processor._write_review_sheets` 是同名的不同函式，不是引用 |
| `scripts/dev/showcase.py` | 84 | 同上 | README 引用的是它產生過的圖片（圖片保留） |
| `scripts/dev/version_gallery.py` | 173 | 同上 | 只有 CHANGELOG 與歷史文件 |
| `scripts/dev/video_motion.py` | 199 | 同上 | 只有 CHANGELOG |

合計 786 行。這些是 v1.4.x 驗收時用過一次的工具，程式與測試都不呼叫；需要時可從 git 歷史取回。

## 保留（稽核列為候選，但決定不刪）

| 項目 | 原因 |
|---|---|
| Spine Editor 橋接（`spine_bridge.py`、`c2s spine`、`--spine-exe`） | 有程式引用，是給有完整版 Spine 授權的使用者用的功能；本機只有試用版所以驗收為 BLOCKED，不代表沒人用 |
| `app.py` 的 `--selftest` | 安裝後的 exe 沒有原始碼，Clean Install 靠它驅動核心流程 |
| `preview` 的 4.x 取樣 | `animations.json` 內部格式是 4.x 語意，匯出器的誤差計算與基準比對都在用 |
| `scripts/dev` 其餘 5 支 | 有測試或被核心註解引為門檻來源 |

## 第二批（合併核心安全與介面的修改之後處理）

`--format`、`--spine-version` 參數鏈；`viewer_bridge.PUBLISHED`；`grant_consent` 轉出口；`providers/` 單一產品的登記表；`inpaint`／`seethrough` 重複的 `home`／`python_exe`。這些檔案正由其他代理修改，合併後再刪並在此補上紀錄。
