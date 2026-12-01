# Design

## Context

動機見 proposal.md。影響作法的現況（2026-12-01 查到的）：

- 分支 `feat/v1-5-1-final-consolidation` 在 `db4b14d`，`main` 在 `63d2362` 且是它的祖先，可以 fast-forward。工作樹只有一個未追蹤檔 `docs/motion/video_motion_output.txt`。本機領先遠端 42 個 commit，沒有 push。
- 匯出只有 region attachment，沒有任何 mesh 程式。環境裡沒有 scipy、shapely、triangle、earcut；有 OpenCV（`cv2.Subdiv2D` 可做 Delaunay）與 NumPy。
- 沒有 Cython、Nuitka、`cryptography`、PyNaCl。
- Skill 的 `core/` 內含 `character_to_spine-1.5.1-py3-none-any.whl`，也就是完整核心原始碼。這與「Skill 不含核心原始碼」直接衝突。
- 隨包的 `spine38-sampler.jar` 只含本專案程式，執行時連結使用者自己取得的 Viewer jar；產品不散布 Spine Editor、Viewer 或 Runtimes（`LICENSES.md`）。
- 上一輪的實測：High Quality 對被遮住的大缺口有效，對外露部件會補成紋理碎片；純度檢查對已知缺陷命中 6/12；`hq.py:312` 對含空值的歸屬排序會當掉；補圖快取只記最近一個參數值；解析快取命中仍花約 30 秒（逐層 `unpad` 14 秒、查 GPU 的子行程 4 秒）；Skill 在調參數時兩個 Agent 都改跑完整生成；乾淨 checkout 的 `test_layout` 失敗。
- FO 34 項、FC 18 項未完成；verify 17 項 CRITICAL（`docs/acceptance/v1.5.1_final/openspec_verify_fc.md`）。
- 文件審查報告在 `Downloads` 下（審的是 `1085970`）。

## Goals / Non-Goals

**Goals:**
- 每個新能力先有會失敗的行為測試，再實作。
- 新功能預設關閉或不改變既有輸出（Mesh 關閉、Standard 模式），以雜湊證明。
- 一個 release commit 對應全部交付與證據；定版後發現可修的錯誤就修、重新定版、重跑受影響的驗收。
- 結論不在我們手上的事（Spine 授權、商業條款、美術主觀判定）如實標示，不自行宣稱通過。

**Non-Goals:**
- 不保證七個角色通過美術驗收，不保證每個角色到得了 10,000 面，不保證效能目標達成。
- 不做防逆向的對抗手法，不做線上授權，不動遠端版本庫。

## Decisions

### D1. 版本與分支
確認工作樹後把 `feat/v1-5-1-final-consolidation` fast-forward 到本機 `main`（`git merge --ff-only`），合併前後記錄兩個分支的 commit 與一份 `git bundle` 備份到專案內 `output/work/git_backup/`。再從 `main` 開 `v1.5.2`，版本號改為 1.5.2。之後 `main` 不再動。不能 fast-forward 就停下，不改用其他合併方式。

### D2. 工作線與檔案負責人
每個檔案只有一個負責人；跨線需求交給負責人或由主執行緒排序。

| 線 | 內容 | 負責的檔案 |
|---|---|---|
| A | 區域級混合重建、純度、角色重做、Walk | `hq.py`、`ownership.py`、`gen_repair.py`、`quality.py`、`animation_builder.py`、角色輸出 |
| B | Mesh 核心與匯出、Assistant 網格介面 | 新 `mesh.py`、`rig_builder.py`、`spine_exporter.py`、`exposure.py`、`validator.py`、`src/character_to_spine_assistant/*.py` |
| C | 安全修正、授權、核心編譯、發布包稽核 | 新 `license.py`、輸入邊界相關的 `__init__.py`／`workdir_snapshot.py`／`project_lock`、`packaging/`、`build_assistant.py`、新的稽核腳本 |
| D | 快取、Skill 路由、CLI 契約、架構清理 | `cli.py`、`pipeline.py`、`incremental.py`、`seethrough.py`、`skills/**`、`build_skill.py` |
| E | 獨立驗收、審查、文件、交付組裝 | `scripts/release/assemble_*.py`、`docs/`、PDF、Gate 文件、`openspec/` 的勾選 |

`cli.py` 與 `pipeline.py` 由 D 線整合：A、B、C 需要的選項（`--quality`、`mesh` 指令、授權檢查的掛點）以需求清單交給 D。Assistant 檔案由 B 線整合：C 線的授權狀態顯示交給 B。

### D3. 執行順序
1. 既有錯誤與資料安全：`hq.py:312`、`test_layout`、程式審查剩下的 6 項應修正、Skill 路由、兩個快取問題。這些小而確定，先收掉。
2. 區域級混合重建：只在一個吉他角色（人物 拷贝）上做到兩位審查者比較後「沒有區域比重建前差」，再套其他角色。
3. Mesh：核心 → 匯出 → runtime 驗證 → 露出範圍 → 介面。
4. 安全審查與修正、授權、第三方稽核（與 2、3 平行，檔案不重疊）。
5. 核心編譯與打包（要等 1～4 的核心檔穩定）。
6. 定版 → 整輪回歸 → 建置 → 發布包稽核 → Clean Install → UI 與自然語言驗收 → 效能量測（單獨時段）。
7. PDF 與兩個交付資料夾。

### D4. 區域級混合重建
資料形狀：每個部件一張「區域表」，把像素分成 `kept`（原圖可見且歸屬正確）、`moved`（歸屬錯誤，移出）、`gap`（缺失，逐個連通區域編號）、`clear`（合法透明）、`unknown`。每個 `gap` 區域獨立跑候選階梯，候選清單新增「重建前的內容」這一項作為基準；每個候選以該區域的檢查分數（純度、平塗、接縫、與鄰接原圖的連續性）比較，只有嚴格優於基準才採用。結果由 `kept` 加各區域的勝出候選合成，`kept` 逐像素等於原圖。
這直接針對上一輪的失敗：外露區域的紋理拼貼不會優於基準，所以不會被採用；被遮住的大缺口會。
`hq.py:312` 的根因是歸屬陣列含空值時直接排序；改成先把空值歸為 `unknown` 區域。
純度校準：把兩位審查者上一輪的逐部件判定當獨立標註，量每個來源的命中與誤報，結果寫回 `purity_calibration.md`。手臂上的琴弦若仍量不到，維持「需要目視」並如實列出。
停損：每個區域最多三種有根因依據的策略；整個角色兩輪審查後仍未通過的部件進人工補畫清單，走候選 PNG 匯入。
替代方案：整個部件二選一（上一輪的作法，已證實不夠）；以語意分割模型當 Gate（沒有可重現的門檻，只當候選來源）。

### D5. Mesh
- 資料形狀：`rig.json` 的 attachment 多一個選用欄位 `mesh`：`{vertices:[[x,y]...], uvs:[[u,v]...], triangles:[i...], weights:[[(bone,w)...]...], hull:n}`，座標在部件圖片空間。沒有這個欄位就是 region。設定放在 `parts.json` 的 `mesh`：`{enabled, target, mode, per_part:{name:{enabled,density}}}`。
- 產生：取 alpha 輪廓（外擴 1～2 像素以免切到邊）→ 簡化成多邊形 → 內部取樣點（均勻：規則格點；自適應：靠輪廓與關節處加密）→ `cv2.Subdiv2D` 做 Delaunay → 丟掉重心落在透明區的三角形 → 檢查退化與重複。不新增相依。
- 面數分配：各部件的份額依「可變形程度 × 面積 × 輪廓複雜度」比例分配，剛性部件份額為 0（維持 region）。實際面數低於目標時回報實際值與原因，不補假三角形。
- 權重：頂點對所屬骨骼與相鄰骨骼依到骨骼線段的距離取平滑權重，每頂點最多 4 根骨骼，正規化到和為 1；只有一根骨骼的部件輸出不加權的 mesh。
- 匯出：Spine 3.8 JSON 的 `type: "mesh"`，含 `uvs`、`triangles`、`vertices`（加權時為「骨骼數, (骨骼索引, x, y, 權重)…」格式）、`hull`、`width`、`height`。Atlas 打包時 mesh 的 region 不可旋轉、不可裁邊（UV 才對得上）。
- 上限：先用官方 3.8.99 runtime 實測單一 attachment 的頂點上限與各級距能否載入，把結果寫成資料表，程式依表限制。在量到之前不假設 10,000 可行。
- 驗證：沿用取樣器，另加 mesh 檢查（拓樸、UV 範圍、權重和、動畫中三角形面積不變號、初始姿勢算圖與 region 的差）。露出範圍改用變形後的三角形覆蓋計算。
- 關閉時不經過任何新程式路徑，以十個角色的輸出雜湊證明。
替代方案：新增三角化套件（多一個相依與授權項目，OpenCV 夠用）；只做均勻格點（頭髮與關節變形差）。

### D6. Skill 路由與 CLI 契約
- 新增 `c2s mesh`（設定並更新網格）與 `c2s license status|install`。
- `c2s run` 對已有 `spine/character.json` 的工作目錄預設拒絕，要 `--regenerate` 才重跑；`--resume` 行為不變。拒絕訊息列出各操作的對應指令。這是擋住「調參數變成重新生成」的結構性作法，不只是改文件。
- Skill 改為輕量版：`SKILL.md`、`references/`、啟動腳本只做「找到已安裝的 CLI、核對版本、轉呼叫」。找 CLI 的順序：環境變數、安裝程式登記的位置、可攜版同層。移除 `core/` wheel 與自建 venv 的流程。
- `install.ps1` 更新前把目的地既有的 Skill 整個複製到帶時間戳記的備份資料夾，並提供 `-Restore`。不刪除任何既有資料夾。使用者層級的舊 Skill 由使用者執行更新或明確授權後才動。
- CLI 由 APP 的同一個安裝提供（安裝資料夾內的 `c2s.exe`，與 APP 共用同一份編譯核心）。

### D7. 快取
- 補圖快取：鍵＝（部件圖層內容雜湊、露出圈遮罩雜湊、演算法版本、模型識別）。現在只留一份的地方改成以鍵為檔名存在 `expose/cache/inpaint/`，最近使用時間記在索引檔，超過上限（預設 2 GB 或 200 筆）淘汰最舊的。先重現「1.2→1.4→1.2 第三次重跑」並找出覆寫的位置再改。
- 解析快取：`seethrough.load_layers` 改成只讀清單與需要的圖層；`unpad` 的結果在第一次算出後存回快取（以雜湊驗證）；GPU 查詢只在真的要推論時才做。完整性檢查保留（讀到的檔案仍比對雜湊）。

### D8. 核心保護
首選：Cython 把 `character_to_spine` 套件中的專有模組編成 `.pyd`，APP 與 CLI 仍由 PyInstaller 打包，打包時排除這些模組的 `.py` 與 `.pyc`。備案：Nuitka 編整個核心套件。
先做原型：編兩個模組（一個純邏輯、一個大量用 NumPy／OpenCV），跑它們的測試並實際打包一次，確認動態匯入、`__file__` 取資源、型別註記與 dataclass 都正常，再決定方案。判準：整輪回歸在編譯版上通過，發布包稽核命中 0。
不編譯的部分：Assistant 的介面程式（PySide 的訊號槽與 Cython 相容性風險高、專有演算法價值低）先維持 bytecode，若稽核認定它含核心邏輯再移入核心。這一點會寫進曝露報告。
稽核腳本 `scripts/release/audit_package.py`：對 Setup 解出的內容、可攜版、安裝後資料夾、Skill 逐檔檢查——核心模組名對應的 `.py`／`.pyc`、wheel、`.c`、`.pdb`、`.git`、`tests/`、PEM 私鑰樣式、開發機路徑與使用者名稱（含二進位檔中的字串）。它是 Gate，也是 Developer Master 的一部分。
建置需要 C 編譯器；沒有時這條線 BLOCKED 並回報，不自行安裝大型工具鏈以外的東西（MSVC Build Tools 是免費的，安裝前會先說明）。

### D9. 軟體授權（DEFERRED）
本輪定位為 PoC，不實作授權系統；APP 與 Skill 不需要授權檔。之後要做時再開新的 change。

### D10. 安全審查
- 工具：Claude-BugHunter 先讀它的 README、授權與要用的 Skill，固定 commit，只取方法與報告格式，不執行它的安裝腳本、不啟用它的網路或攻擊類工具。本機掃描用 `pip-audit`（只查套件名稱與版本）、`bandit`、以及專案自己的秘密與路徑掃描。原始碼不送任何外部服務。
- 邊界修正集中在一處：新增一個「把路徑解析到專案內」的函式（解析連結與重新解析點後必須仍在專案根之下），所有由 JSON 或使用者輸入來的路徑都經過它；圖片在解碼前檢查宣告尺寸；JSON 以結構檢查載入；壓縮檔解開前檢查每個成員路徑。
- 每個問題記在 `docs/acceptance/v1.5.2/security/findings.json`：編號、等級、影響、重現、修正 commit、測試名稱、修正後驗證。`SECURITY_REPORT.md` 由它產生。

### D11. 第三方授權
- SBOM 由建置環境實際安裝的套件與打包結果產生（CycloneDX JSON），不手寫。
- 稽核表逐元件一列。Spine 的部分：取官方現行的 Runtimes License 與 Editor License 全文，逐條對照本產品的三個行為——產生 Spine 格式的骨架與動畫資料、連結使用者自己的 Viewer jar 做取樣、不散布任何 Esoteric 的程式——寫出每條的事實與「符合／不符合／不明確」。我無法查證需求中提到的 2026-11-14 條款更新，會以取得的官方原文為準並記下取得日期。結論為不明確時列為發布阻擋項，附給 Esoteric Software 的詢問信草稿。
- 模型權重（See-through、MI-GAN）與測試圖片分別列授權與可否散布；確認前不進 PoC 操作版。
- EULA 與隱私說明只出草稿，開頭標示待核准。

### D12. 交付與定版
- `assemble_v151.py` 的共用函式沿用，新增 `assemble_v152.py` 產生兩個資料夾；前置檢查加上：發布包稽核通過、安全報告沒有未解決的 Critical／High、SBOM 與內容一致。任一不過，PoC 操作版 不產生安裝檔。
- PoC 操作版 的 `Samples/` 只放稽核表中標為可散布的素材，否則留一份說明。
- 發布狀態由 Gate 檔決定並寫進兩個資料夾的 README：`正式發布`、`RC（待授權確認）`、`RC`、`內部驗收`。
- 定版後只允許文件 commit；發現產品錯誤就修、重新定版、重跑受影響的 Gate（規則沿用 FC D11）。
- 效能正式量測在回歸與角色重做都結束後單獨執行，每項 10 次以上。

### D13. 既有工項的對應
本提案的工項以「→ FC x.y」「→ FO x.y」指向既有未完成項；`docs/acceptance/v1.5.2/openspec_reconcile.md` 列出 FO 34 項、FC 18 項、17 個 CRITICAL、文件審查報告每一項各由哪個工項處理、延後或 BLOCKED。三個 change 都只在對應工項確實完成後才同步與封存。

### D14. 代理的自主規則
沿用 FC D12（每份派工第一行讀 `worker.md`；先重現再改；行為測試；同一作法失敗兩次先驗證前提；有限回修預算；不放寬門檻；只改自己的檔案；`PYTHONPATH` 指向自己的 worktree；不在使用者桌面開 Viewer；程式碼不寫絕對路徑）。新增：
- 視覺審查的送圖授權沿用上一輪的範圍（只限 Claude 審查代理目視本專案角色圖）；雲端產圖仍未授權。
- 回到使用者的情況：上傳圖片或原始碼、購買授權或憑證、決定商業條款與權利歸屬、修改使用者層級的 Skill、覆寫歷史成果、授權範圍外的 Git 操作、安裝編譯工具鏈。

### D15. PoC 範圍與時間預算（2026-12-01 17:50）
交付期限 20:20。優先順序：美術拆補品質 > 流程順暢與效能 > 安全與打包內容 > 清理 > 文件與交付。安全審查縮為基本檢查與一份 `SECURITY_CHECK.md`；第三方授權為一份元件清單與聲明；不做 Spine 授權逐條稽核與詢問信。交付資料夾為 Developer Master 與 PoC 操作版，PDF 三份。組裝腳本在定版前完成。做不完的工項維持未完成並列在 Gate，不勾選。

## Risks / Trade-offs

- [Spine 授權的結論不在我們手上] → 本輪做到事實稽核與詢問信草稿；確認前維持「RC（待授權確認）」。
- [美術仍不通過] → 區域級混合保證不比重建前差；仍不通過的部件走人工或經授權的外部候選；發布狀態如實。
- [編譯核心破壞動態行為或打包] → 先原型；判準是整輪回歸與稽核；備案 Nuitka；兩者都不行則該 Gate 為 FAIL，不以未保護的包冒充。
- [10,000 面超過 runtime 上限] → 先實測上限再定限制；介面顯示實際值與原因。
- [Skill 改成依賴已安裝的 CLI，沒裝 APP 的人不能用] → 這是保護原始碼的必然結果；訊息明確指向安裝方式；可攜版也可作為 CLI 來源。
- [授權檢查擋到合法使用者] → 開啟、檢視、匯出永遠可用；訊息寫明原因；測試建置有明顯標示。
- [GitHub 遠端已有核心原始碼] → 只記錄風險；是否改為私有或清理歷史由權利人決定。
- [範圍很大] → 依 D3 的順序交付；每一階段結束都有可驗證的狀態；做不完的維持未完成並列在 Gate。

## Migration Plan

1. 備份與 fast-forward `main`，開 `v1.5.2`。
2. 依 D3 的階段進行；每階段結束跑受影響的測試並併回整合分支。
3. 定版後依 D12 產生兩個資料夾。
回復：`main` 的合併可用備份的 bundle 與記錄的 commit 還原（不重寫歷史，必要時由使用者決定）；`v1.5.2` 未合併到 `main`；既有交付資料夾不覆蓋；舊專案沒有 mesh 與授權欄位，格式向下相容。

## Open Questions

- 正式的授權政策（類型、期限、功能、價格）與正式金鑰的保管方式：由權利人決定；本輪只完成機制與內部測試模式。
- Spine 授權的最終結論：等權利人或 Esoteric Software。
- 01～06 與模型權重能否隨產品散布：稽核後由權利人確認。
- 是否授權雲端產圖用於仍未通過的部件：不授權也能完成，只是那些部件會留在人工清單。
