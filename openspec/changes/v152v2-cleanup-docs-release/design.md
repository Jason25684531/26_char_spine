# Design：v1.5.2_v2 清理、文件與交付

## Context

動機見 proposal.md。程式事實來自 2026-12-05 的盤點與稽核：

- `deliver.py:31-33` 匯入 `assemble_v151`、`assemble_v152`、`interview_final`。`assemble_v152.py:34-38` 把 `output/v1.5.2`、`docs/acceptance/v1.5.2`、`docs/v1.5.2` 與兩個資料夾名稱寫成常數，`:203` 直接改 `assemble_v151` 的全域變數。
- `deliver.py:171-195` 的 `install` 把整個舊交付資料夾移到暫存再 `rmtree`，只另存舊 APP。
- `assemble_v152.py:148` 的 PoC 掃描會把檔名含面試簡報、路徑含面試角色名的檔判成面試素材並刪掉整個 PoC（`:261`）。
- `assemble_v151.py:65-82` 找 Viewer 擷取時要 `<角色>/<動畫>/` 的子資料夾，現行檔案是平放的 `<角色>/<動畫>.gif`。現有 20 個 GIF 的長度也都不是單圈長度。
- 三份 PDF 的原稿在 `docs/v1.5.2/`，被 `.gitignore:49` 的 `docs/*` 擋在版控外。`md_to_pdf.py` 用無頭瀏覽器列印。
- 程式版本唯一來源是 `src/character_to_spine/__init__.py` 的 `__version__`，Skill 啟動器以字串相等比對版本。
- 建置總計約 5 分鐘，整輪回歸 76 批約 43 分鐘。記憶體限制下一次只能跑一個重工作。

## Goals / Non-Goals

**Goals:**

- `output/v1.5.2_v2/` 有三份完整交付物，`output/v1.5.2/` 逐位元不變。
- 交付腳本下一版不必再複製一支。
- repo 裡沒有被取代的舊文件與沒人引用的腳本。

**Non-Goals:**

- 清 `output/` 與 repo 外的工作資料夾、移除舊的 worktree。那些不在版控內，刪了救不回來，留給使用者決定。
- 安裝檔程式碼簽章、軟體授權系統。
- 把驗收證據整批放進版控。它們含開發機路徑與大量圖片。

## Decisions

### D1 先刪再加，刪除分三批各自驗證

順序是 A 組（不碰行為）→ 交付腳本整理 → 舊歸屬路徑。每批一個 commit，各自跑稽核報告寫的便宜檢查。舊歸屬路徑牽涉 `image_processor.py` 的 5 個分支與兩個測試檔，放最後並跑受影響的測試檔。

舊歸屬路徑的退路理由只剩 K-64（一張圖的裙子在舊路徑目視通過，原因沒查清）。交付版的十個角色都用預設路徑產生，所以刪掉不影響交付。K-64 改寫成「已移除退路」並保留問題描述。

v1.0 時期的報告與 `docs/generalization/` 的 294 個檔一起刪。它們仍在分支 `v1.5.2` 與 git 歷史，CHANGELOG 寫明去哪裡找。`examples/generalization/` 是測試輸入，不刪。

### D2 版本字串

程式版本用 `1.5.2.post2`，交付標籤用 `v1.5.2_v2`。`1.5.2_v2` 不是合法的套件版本字串，打包工具會拒絕；`post2` 是「同一版的第二次發布」的標準寫法。交付說明把兩者並列。

替代方案：程式版本維持 `1.5.2`。否決，因為舊 Skill 配新 CLI 會通過版本檢查，但新 Skill 用到的指令舊 CLI 沒有。

### D3 交付腳本：一個標籤常數，檔名不帶版本

`assemble_v152.py` 改名為 `assemble.py`，`LABEL = "v1.5.2_v2"` 是唯一的標籤來源，輸出、證據與資料夾名稱都由它推得。`assemble_v151.py` 裡被共用的函式搬進 `assemble.py`，`ha_character` 改用參數傳證據路徑，不再改別的模組的全域變數。v1.5.1 專用的流程與它的測試刪掉。`deliver.py`、`interview_final.py` 跟著改匯入。

替代方案：新增 `assemble_v152_v2.py`。否決，這正是下一版又會多一支的做法。

### D4 使用者附加的內容

附加資料夾是 `output/<標籤>/PoC-extras/`。組裝在 PoC 掃描之後把它複製進 PoC，雜湊清單另寫一份 `SHA256SUMS-extras.txt`，說明文件自動產生「使用者附加」一節列出頂層項目。`install` 在刪舊資料夾之前比對：舊資料夾裡不在舊清單、也不在附加資料夾裡的檔案存在時，停下來列出路徑。

這一輪的附加內容由主執行緒準備：從 `output/v1.5.2/Character-to-Spine-v1.5.2-PoC/` 複製 `video/` 與 `回信.txt`；`Pre-ren_Characters/` 用 v2 定案的角色重新產生；面試簡報 PDF 用 v2 的版本。

PoC 原本禁止面試素材的規則因此改成只約束組裝流程自己放的內容。這是照使用者 12/04 的實際做法調整，最後回報時標出來。

### D5 Viewer 擷取

`viewer_captures` 同時認平放結構。擷取長度改成單圈長度後重拍。重拍用隔離桌面，一次一個角色，拿重工作鎖。記憶體不足或擷取失敗的角色在建置清單列為缺並寫原因，不拿舊檔充數。

### D6 文件單一來源

- `docs/ARCHITECTURE.md`：公開版架構說明，PoC 的 `Architecture.pdf` 原稿。內容以 `docs/v1.5.2/Architecture-Public.md` 為底，更新到 v2。
- `docs/ARCHITECTURE_INTERNAL.md`：完整版，Developer-Master 用。以 `docs/v1.5.2/Architecture.md` 為底。
- `docs/USER_GUIDE.md`：`User-Guide.pdf` 原稿。以 `docs/v1.5.2/User-Guide.md` 為底，更新 APP 開放的功能與 `c2s imagegen plan`。
- 圖片放 `docs/img/`，那裡本來就在版控內。
- `.gitignore` 的 `docs/*` 保留，加上 `!docs/*.md`。根目錄的 Markdown 進版控，子資料夾的驗收證據與 PDF 照舊忽略。`.gitignore` 第 2 行的說明與 DECISIONS 的 D-96 改成符合現況。
- 刪掉 `docs/ARCHITECTURE_v1.5.1.md`、`docs/USER_GUIDE_v1.5.1.md`、`docs/AGENT_STATE.md`。`docs/screenshots/` 若 `USER_GUIDE.md` 沒引用就一起刪。
- 文件的寫法照使用者的要求：結論先行、表格與圖、白話，並說明為什麼這樣做。

### D7 發布關卡與已知問題

`docs/acceptance/v1.5.2_v2/gates.json` 以 v1.5.2 的為底，逐項更新結果與證據。每項說明限一到兩句，細節放證據檔。沒有重新驗證的項目照實寫「沿用 v1.5.2」或 NOT_TESTED。`docs/KNOWN_ISSUES.md` 不重編號：新增 v1.5.2 與 v1.5.2_v2 兩節，已解決的項目移到已解決區。

### D8 定案順序

其他三個 change 的程式都合併後才開始：改版本 → 整輪回歸（分三組，一次一組）→ 建置核心、APP、Skill → 發布包稽核 → 組裝交付 → 核對雜湊與內容 → 可攜版自我檢查。任何一步失敗就修到通過，或把該項在發布關卡標為未通過並說明。

## Risks / Trade-offs

- [刪掉舊歸屬路徑後某個角色重跑結果不同] → 交付角色本來就走預設路徑；art 那個 change 的逐角色比較會抓到差異。
- [交付腳本改名弄壞測試匯入] → `tests/test_release_scripts.py`、`test_assemble_v152_final.py`、`test_deliver.py` 一併改名或改匯入，三個檔都要通過。
- [整輪回歸被系統因記憶體不足中止] → 用 `run_tests.py` 的分組與 `--resume`；開始前關掉非必要的程式。
- [重拍 Viewer 擷取搶走前景] → 只用隔離桌面；失敗就列為缺。
- [附加內容含面試素材] → 分開列示，說明文件標明是使用者附加。
- [PDF 逐頁沒有人看] → 自動檢查文字層與頁數，轉圖抽看首頁與含圖的頁；照實寫沒有真人逐頁看。

## Migration Plan

`output/v1.5.2/` 與分支 `v1.5.2` 不動，回退就是繼續用舊交付。分支 `v1.5.2_v2` 每個工項一個 commit。這一輪不合併回 `main`、不 push。
