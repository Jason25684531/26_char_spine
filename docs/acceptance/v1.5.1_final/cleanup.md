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

## 第二批（分支 `chore/v1-5-1-cleanup-batch2`，起點 25df56c）


引用檢查一律用 `git grep`，範圍 src、tests、scripts、skills、packaging、pyproject（docs 不在 git 內，另外用 grep 查主檢出的 docs）；字串與動態參照另外查 `getattr`、`monkeypatch.setattr`、`scripts/release/perf.py` 的計時目標表。

| 項目 | 引用檢查 | 結果 |
|---|---|---|
| `viewer_bridge.PUBLISHED` | `git grep -n -w PUBLISHED`：只有定義行；docs 只有 audit.md 與本檔 | 刪除（29516e7，-1 行） |
| `image_processor` 的 `grant_consent` 轉出口（「沿用舊的匯入位置」） | `git grep -n grant_consent`：`cli.py:14`、`tests/test_exposure_fallback.py:8`、`tests/test_generative.py:11`、`tests/test_ring_sources.py:13` 從 image_processor 匯入；沒有 `image_processor.grant_consent` 的屬性存取或 monkeypatch | cli 改用已匯入的 `gen_repair.grant_consent`，三個測試改從 `gen_repair` 匯入，轉出口與 `noqa: F401` 刪除（3d2d9a4）。`load_provenance`、`overrides_dir` 本檔自己有用，保留 |
| `providers/`（`REPAIR_PROVIDERS`） | 登記表有兩個實作（`opencv`、`inpaint`），不是單一產品；`exposure._fill_key` 把 `REPAIR_PROVIDERS.items()` 的 `模組.函式名` 放進補圖快取鍵；`perf.py` 的計時目標表寫死 `character_to_spine.providers.opencv_repair` | 保留。搬家會改掉快取鍵（既有專案的補圖快取全部失效）並要改效能量測腳本，不符合「純轉手、只有一個實作」的條件 |
| `inpaint`／`seethrough` 重複的 `python_exe`、`home` | 兩份 `python_exe` 內容完全相同；`home` 各自讀不同的環境變數（`C2S_INPAINT`／`C2S_SEETHROUGH`）與資料夾名；`character_to_spine_assistant` 沒有這兩個函式的副本（重複其實在核心的兩個模組之間）。測試分別 monkeypatch `inpaint.python_exe`（test_ring_sources）與 `seethrough.python_exe`（test_seethrough），兩個名字都還在 | `seethrough` 刪掉自己的 `python_exe`，改成 `from .inpaint import python_exe`（9377616，-3 行）。`home` 兩份都保留：值不同，抽成共用函式不會比現在短。`skills/.../scripts/c2s.py` 的 `shared_runtime` 是刻意留的副本（只能用標準函式庫），不動 |
| Assistant `set_param` 與 `set_params` | `set_param` 不是 `set_params` 的包裝，兩者各有完整實作，回傳的訊息也不同；`set_param` 的外部呼叫者：`scripts/release/perf.py`、`scripts/release/incremental_gate.py`、`tests/test_assistant_service.py`、`tests/test_project_lock.py`、`tests/test_partial_repair.py`；API.md 兩個都列為公開介面 | 保留。改成包裝會改變回傳訊息，也要動另一位代理負責的 test_partial_repair |
| `scripts/release/assistant_evidence.py` 的調參數步驟 | 介面改成按 `win.btnApply`（`app.py:617` → `apply_pending`）才寫入與同步；放開滑桿只在勾了「自動同步」時才開始計時 | `slider()` 改成 `setValue` 後按 `win.btnApply.click()`（64c8222）。只做了匯入檢查與 test_release_scripts，沒有對真的視窗執行 |
| 稽核附錄 B 其餘候選 | `--format`、`--spine-version`：CLI 參數在本批之前已刪除（`git grep -- --spine-version` 只剩 test_skill_docs 裡的反例）。剩下的 `spine_exporter.export/build_skeleton(spine_version=...)` 與 `_check_version` 有測試在用（`test_export_validate.py::test_spine_version_option`；`test_spine38_export.py:150` 傳 4.3.26，預期被拒）；`pipeline.py` 的 refine 指紋也帶著版本字串。`app.py --selftest`、Spine 橋接、`scripts/dev` 其餘 5 支、`scripts/release`：第一批已寫明保留原因 | 保留。刪掉 `spine_version` 參數就得刪測試，而且 quality.py 由另一位代理負責 |
| 程式整理（`git diff 0ef6b91..HEAD -- src scripts tests skills`） | 用 `ast` 寫了一支小工具，列出新增行裡沒用到的匯入與區域變數、`noqa`、`print`、被註解掉的程式、帶版本或變更歷史的註解 | 刪掉沒用到的 `statistics`（perf_ab.py）、`json`（test_incremental.py），以及函式內重複的 `import json as _j`（perf.py）；兩則註解拿掉「v1.5.1」標記（76a9d35）。新增的 `noqa` 全部還需要（`sys.path` 之後才匯入的 E402、BLE001、E731）；`print` 都是 CLI 或腳本的正式輸出；沒有找到被註解掉的程式。其餘註解寫的是原因，保留 |

合計：11 個檔案，+14／-19 行（淨 -5）。

測試（PYTHONPATH 指向 worktree 的 src，已確認匯入的是 worktree 的套件）：test_cli、test_skill_docs、test_assistant_app、test_assistant_service、test_viewer_bridge、test_gen_repair、test_image_processor、test_exposure_fallback、test_generative、test_ring_sources、test_seethrough、test_seethrough_prepare、test_doctor、test_release_scripts、test_incremental 一起跑：270 passed、1 skipped（16 分 18 秒，Qt offscreen）。另外 `perf.py --selftest` 通過，perf、perf_ab、assistant_evidence 可以正常匯入。
