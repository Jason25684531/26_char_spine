# Character-to-Spine 製作與開發邏輯及架構說明書 v1.5.1

> 對象：主管、接手的工程師。內容以 2026-11-30 分支 `feat/v1-5-1-desktop-assistant` 上的程式與文件為準。v1.5.1 Desktop Assistant 的部分依 `openspec/changes/skill-v1-5-1-desktop-assistant/` 的設計與規格撰寫，實際行為**以最終驗收報告為準**。

## 1. 產品在做什麼

Character-to-Spine 把**一張** 2D 角色圖（PNG／JPG，人形或 Q 版，全身或半身）變成可以直接放進遊戲的 Spine 動畫素材。

| 項目 | 內容 |
|---|---|
| 給誰用 | 美術（v1.5.1 起用桌面程式 Assistant，不碰命令列）；技術美術與工程師（用 Claude Code／Codex 的 Skill 或 `c2s` 指令） |
| 輸入 | 一張角色圖；選填：同角色參考圖、使用者對動作的描述（「活潑一點、頭髮多擺」） |
| 輸出 | Spine 3.8.99 JSON（`character.json`）、Atlas（`character.atlas`＋`character.png`）、每個部件的透明 PNG（`spine/images/`）、驗收報告（`validation_report.json`）、人工補畫清單（`repair_tasks.md`、`manual/`）、預覽 GIF |
| 動畫 | Idle、Happy，可加 Walk、Shake（半身角色回報 Walk 不適用） |
| 預覽 | 官方 Skeleton Viewer 3.8.99 即時同步（另有 Python 模擬預覽） |

核心原則有三條，後面每個設計都從這裡來：

- **語意判斷交給看得懂圖的 Agent，Python 只處理資料。** 哪裡是頭、手、頭髮由 Agent 寫進 `parts.json`；之後每一步都是可重現、可單獨重跑的程式。
- **只補動畫會露出的那一圈。** 被遮住、但動畫永遠不會露出的地方不補，人工補畫量因此從 v1.2 的 14 個部件降到 6 個以內。
- **不可信就不交付。** 每一步都有量測與門檻，沒過就標 FAIL／BLOCKED，不會假裝成功。

## 2. 架構總覽

```
 使用者
   │
   ├─ Assistant 桌面程式（v1.5.1，PySide6）   app.py ── 只做版面、訊號、背景執行緒
   │        │                                     │
   │        │                               service.py ── UI 與核心之間唯一的一層（不含 Qt，回傳 dict）
   │        │                               agent.py ──── 以 claude -p／codex exec 產生 parts.json
   │        ▼
   ├─ Claude Code／Codex ── Skill（skills/character-to-spine/SKILL.md＋references/）── c2s 指令
   │                                                                                    │
   ▼                                                                                    ▼
 核心套件 character_to_spine（純 Python 函式；cli.py 只是分派）
   analyzer → image_processor／ownership／cleanliness → rig_builder → animation_builder
            → exposure → quality（refine）→ validator → preview／report
   │
   ▼
 匯出器 spine_exporter（3.8.99 JSON，曲線轉換與細分）
   │
   ▼
 Atlas  atlas.pack（預乘 alpha 貼圖頁＋.atlas）
   │
   ▼
 Viewer Bridge  viewer_bridge.open_viewer／sync／validate／close（staging → 驗證 → 發佈 → 回復）
   │
   ▼
 官方 Skeleton Viewer 3.8.99（外部 Java 行程，依檔案修改時間熱更新）
```

三個入口（Assistant、Claude Code、Codex）呼叫的是同一組核心函式；Claude Code 與 Codex 讀同一份 Skill。

### 2.1 模組對照表

| 檔案 | 職責 | 主要函式 |
|---|---|---|
| `cli.py` | `c2s` 指令解析、結束碼（0 完成／1 失敗／2 需補資料）、`c2s_error.log` | `main` |
| `pipeline.py` | 工作目錄解析、階段串接、續跑（以產物與程式指紋判斷是否可沿用） | `resolve_workdir`、`run`、`STAGES` |
| `analyzer.py` | 讀圖去背、座標格線圖、`parts.json` 格式與 `motion_overrides` 檢查、preset 判定 | `analyze`、`check_parts`、`check_motion_overrides` |
| `ownership.py` | 像素歸屬：每個前景像素歸一個部件或 Unknown，產生 Visible／Amodal／Repair 遮罩 | `build`、`from_masks`、`write` |
| `refine_mask.py` | 部件邊界貼齊、下層縫隙偵測 | `refine_masks`、`find_underlay_gaps` |
| `cleanliness.py` | 圖層去雜訊（小島、小洞、邊緣染色、碎屑）與量測 | `measure`、`absorb_islands`、`close_holes` |
| `image_processor.py` | 切圖、被遮區分級補圖、單一部件重做與替換、修補任務 | `prepare`、`write_reports` |
| `material.py`、`reference.py` | 材質一致性檢查；同角色參考圖對位 | `palette`、`foreign`；`similarity`、`candidate` |
| `seethrough.py`、`inpaint.py`、`fusion.py`、`gen_repair.py` | 補圖來源：See-through 分層、本機 MI-GAN、生成圖對齊融合與判定、自主修正次數與來源紀錄 | `candidate`；`repair`；`fuse`、`judge`；`begin`、`next_strategy` |
| `manual_kit.py` | 人工補畫素材包 `manual/<部件>/` | `write` |
| `rig_builder.py` | 依 preset 與 metadata 推算骨頭、附件、樞軸 | `build_rig` |
| `animation_builder.py` | Idle／Happy／Walk／Shake 範本，依 role 查表、乘上 `motion_overrides`、接觸約束 | `build_animations`、`contact_limits` |
| `exposure.py` | 逐格算出每個部件露出的像素，只保留「看得見的像素＋露出圈」；露出圈補圖來源鏈 | `expose`、`rings`、`RING_SOURCES` |
| `quality.py` | 逐格品質檢查、細縫量測、自動縮幅與歸因 | `refine`、`assess`、`seams` |
| `spine_exporter.py` | 組 Spine 3.8.99 JSON、曲線轉換與細分、（完整版）Spine CLI 往返 | `build_skeleton`、`convert_animations`、`export` |
| `spine38_runtime.py` | 呼叫本專案的取樣器 jar，用官方 3.8 runtime 逐格取樣（驗收用） | `detect`、`sample` |
| `atlas.py` | 貼圖頁打包（不旋轉不裁邊、預乘 alpha）與讀取 | `pack`、`read` |
| `viewer_bridge.py` | 官方 Viewer 的開啟、同步、還原、驗證、關閉 | `open_viewer`、`sync`、`validate`、`close` |
| `spine_bridge.py` | Spine Editor 偵測、`.spine` 匯入（需完整版授權） | `detect`、`import_project` |
| `validator.py` | 檢查實際輸出、動畫壓力量測，寫 `validation_report.json` | `validate`、`stress` |
| `preview.py`、`report.py` | 骨架求值器與 Python 模擬預覽；目視檢查圖 | `world_matrices`、`warp_slots` |
| `doctor.py` | 環境檢查（Python 依賴、See-through、MI-GAN、Java、Skeleton Viewer、Spine） | `doctor`、`viewer_checks` |
| `character_to_spine_assistant/`（v1.5.1） | `service.py` 服務層、`agent.py` Agent Adapter、`app.py` 主視窗 | 見該資料夾 `API.md` |

## 3. 製作邏輯（一張圖到 Viewer）

`pipeline.STAGES` 的順序是 analyze → prepare → rig → animate → expose → refine → validate → preview → report；Atlas 與 Viewer 同步接在匯出之後。每一步讀前一步的檔案、寫自己的檔案，所以任何一步都能單獨重跑或從中斷處續跑（`c2s run --resume`）。

| 步驟 | 輸入 | 輸出 | 為什麼這樣做 |
|---|---|---|---|
| 1. 分析 | 角色圖 | `source_rgba.png`、`grid_overlay.png`、`analysis.json` | 去背並畫座標格線，讓 Agent 用座標描述部件 |
| 2. 部件定義（Agent） | 格線圖、`references/parts-format.md` | `parts.json`（部件多邊形、圖層順序、role、選填 `motion_overrides`） | 「哪裡是左手」是語意判斷，交給看得懂圖的模型；`analyze` 再檢查格式 |
| 3. 拆圖與像素歸屬 | `parts.json`、原圖 | `masks/`（Visible／Amodal／Repair）、`layers/`、`metadata.json`、`layer_preview.png` | 多邊形只當提示；每個像素依顏色、結構、材質證據歸給一個部件，Unknown 不硬分。左右成對部件依位置分 |
| 4. 補圖 | 被遮區 | 補好的部件、`repair_tasks.md`、`missing_parts.json`、`<圖名>.overrides/provenance.json` | 先把整個被遮區補成草稿（`expose/draft/`），露出範圍確定後再裁掉看不到的部分 |
| 5. 骨架 | `metadata.json`、preset | `rig.json` | 由部件位置推算骨頭與樞軸；非必要部件的樞軸放在與父部件相接處 |
| 6. 動畫 | `rig.json`、`parts.json` 的 `motion_overrides` | `animations.json` | 範本依參考影片校準（Idle 1.3 秒、Happy 蹲→跳→落地緩衝）；倍率由覆寫決定，接觸約束（腳不沉地）優先 |
| 7. 露出範圍 | 圖層、骨架、全部動畫 | `masks/<部件>.exposed.png`、`expose/state.json` | 最長邊 1024 的畫面逐格（30 fps＋全部關鍵影格）重建，反算每個部件實際露出的像素並外擴接縫餘量 |
| 8. 品質檢查與自我修正 | 全部產物 | `quality/quality_report.json`、`quality/seams/` | 逐格量穿插、細縫、腳下沉、循環接縫；可自動修的在範圍內縮幅或換補圖策略，修不了的列人工 |
| 9. 匯出 | `rig.json`、`animations.json`、`layers/` | `spine/character.json`、`spine/images/` | 3.8.99 是唯一正式格式（見 3.2） |
| 10. Atlas | `spine/images/` | `spine/character.atlas`、`spine/character.png` | 不旋轉、不裁邊；貼圖頁預乘 alpha，對應 Viewer 預設設定（D-104） |
| 11. 驗收 | 實際輸出 | `validation_report.json` | 逐項 PASS／FAIL／BLOCKED／NOT_TESTED，逐段動畫各自一個結論 |
| 12. Viewer 同步 | 工作目錄 | 發佈到 `spine/`、`spine/history/` | 見第 5 節 |

### 3.1 補圖的來源鏈

露出圈先用邊緣延伸補；判定不可靠時依 `exposure.RING_SOURCES` 依序嘗試，第一個通過判定的採用：

```
See-through 圖層（只取圈內） → 成對部件鏡射 → 本機補圖模型 MI-GAN → 雲端生圖（Agent，需使用者許可）→ 人工補畫
```

每次嘗試都記在 `provenance.json`（來源、SHA-256、量測、判定）。生成圖只取被遮住的像素，原圖看得見的像素不變；連續三次未通過才列人工。新結果比目前採用的差時不取代（退步保護）。

### 3.2 Spine 3.8.99 匯出：曲線轉換與細分

內部動畫用每個 channel 一條絕對座標 bezier。3.8 的格式是 `curve/c2/c3/c4` 正規化曲線，而且 x、y 必須共用同一條。匯出器的做法：

- rotate 鍵名改為 `angle`，曲線正規化。
- x／y 無法共用一條曲線、或 3.8 的 10 段折線近似誤差超過門檻的區段，插入中間關鍵格（細分），**不改成線性**。
- `rig.json`、`animations.json`、圖片完全不變；關鍵格數量約為原本的 2.2～2.9 倍。

## 4. 工作目錄與單一事實來源

每個角色一個工作目錄（預設 `./output/<圖檔名>/`）。

| 檔案／資料夾 | 誰產生 | 誰讀取 |
|---|---|---|
| `source_rgba.png`、`grid_overlay.png`、`analysis.json` | analyze | Agent、prepare |
| `parts.json`（工作目錄與圖片旁 `<圖名>.parts.json` 各一份） | Agent；Assistant 的 `set_param` 只改 `motion_overrides` | analyze、prepare、animate |
| `masks/`、`layers/`、`metadata.json`、`layer_preview.png` | prepare、expose | rig、expose、export、Viewer 同步 |
| `missing_parts.json`、`repair_tasks.md`、`manual/`、`gen_inputs/`、`visual_review/` | prepare、expose | Agent、美術 |
| `<圖名>.overrides/provenance.json` | 補圖流程 | prepare、validate |
| `rig.json` | rig | animate、expose、export |
| `animations.json` | animate、refine（縮幅） | expose、export、quality |
| `expose/state.json`、`expose/draft/` | expose | validate（`exposure_scope`） |
| `quality/` | refine | validate、Agent |
| `spine/character.json`、`spine/images/`、`spine/character.atlas`、`spine/character*.png` | export、Viewer 同步 | Skeleton Viewer、遊戲 |
| `spine/history/`、`spine/.viewer.json`（狀態） | Viewer 同步 | 還原 |
| `validation_report.json` | validate | 美術、Release Gate |
| `.assistant.lock` | Assistant | Assistant 與 CLI 互斥 |

**單一事實來源**：骨架只看 `rig.json`，動畫只看 `animations.json`，動畫調整的唯一入口是 `parts.json` 的 `motion_overrides`。Assistant 的滑桿不另存參數，讀寫的就是 `motion_overrides`；改完重跑 animate → expose → export → Viewer 同步。`spine/` 底下的檔案一律是產物，手改會在下次同步被覆蓋。

## 5. Viewer 即時同步

Skeleton Viewer 每 0.25 秒檢查 JSON 與 Atlas 的修改時間，任一改變就重新載入 JSON、Atlas 與全部貼圖頁，並依名稱保留目前播放的動畫；只換貼圖頁不會觸發（D-103 實測）。`viewer_bridge.sync` 依此設計：

```
1. 取得同步鎖 spine/.viewer.lock（同一工作目錄同時只有一個同步）
2. 比對輸入指紋（rig.json、animations.json、layers/）與已發佈檔的雜湊；都沒變 → unchanged，不寫任何檔
3. staging：在 spine/.staging/ 產生 JSON、複製圖片、打包 Atlas
4. 驗證 staging（官方 3.8 runtime 能解析、貼圖頁與 Atlas 一致）；沒過 → 不發佈，Viewer 仍顯示上一版
5. 保存：現行檔先複製到 spine/history/<時間>/
6. 發佈順序：有變的圖片 → 貼圖頁 → Atlas（沿用舊修改時間）→ JSON（最後寫入，只觸發一次重新載入）
7. 任一替換失敗 → 依反序還原已替換的檔案，回報 FAIL
8. 移除多出來的舊貼圖頁（先存進 history）；history 只留最近 20 份
```

- **熱更新**：Viewer 行程不重啟（PID 不變），實測重新載入延遲 1.1～1.5 秒；回傳 `reload: hot`。
- **還原**：`sync(restore=True)` 取最近一份可還原的 history，整組（圖片、全部貼圖頁、Atlas、JSON）放回，現行版另存 `.before-restore`。Assistant 的還原同時把 `motion_overrides` 回到該版。
- **自動播放**：`open_viewer` 只對 Viewer 子行程以 `JAVA_TOOL_OPTIONS=-Duser.home=<獨立資料夾>` 換偏好檔，寫入第一段動畫名稱、速度 1.0×、關閉骨頭除錯線；不動使用者自己的 Viewer 偏好（D-106）。
- **非 ASCII 路徑**：cwd 設為角色的 `spine/`、參數只傳 `character.json`，中文資料夾可直接載入（D-105）。

## 6. 驗收方法

| 方法 | 做法 | v1.5.0 結果 |
|---|---|---|
| 不可變基準 | 遷移前把 `output/v1.4.1/` 全部檔案的 SHA-256 存成基準，結束時重新核對 | 1936 個檔案相同 |
| 官方 runtime 逐格比對 | 用 Viewer jar 內的官方 3.8 runtime 取樣，和 v1.4.1 基準比關鍵格、中間格、循環首尾；門檻凍結在測試裡（座標 0.5 px、旋轉 0.1°、縮放 0.002、附件四角 0.5 px） | 24／24 段 PASS，最大差 0.144 px、0.020° |
| 算圖比對 | 新舊算圖逐格比差異像素（門檻 0.1%） | 24／24，最高 0.0025% |
| 真實 Viewer 擷取 | 啟動官方 Viewer，以 `PrintWindow` 擷取實際 OpenGL 畫面，量循環週期與動態 | 10 個角色、24 段全部載入並播放 |
| 同步實測 | 幅度、速度、部件 PNG、Atlas、還原，每步擷取畫面比對發佈檔 | 兩個角色各 16 步、同一行程 |
| 獨立目視審查 | 另開子代理只看圖、不看程式與結論，逐段判定 | A：24 段通過；B：21 通過、2 不通過（判定為 v1.4.1 既有）、1 看不清楚 |
| Zero New Regression | 每個問題對照新舊版本，遷移新增且未修正的必須為 0 | 0 項 |
| Release Gate | `scripts/release/release_gate.py` 彙整，任何一項不是 PASS 就只能稱候選版本 | v1.5.0 為 RC |

四種狀態的定義：**PASS** 有實際測試證據；**FAIL** 實際測試失敗；**BLOCKED** 受環境或權限限制無法測；**NOT_TESTED** 沒有執行。證據檔不存在的 PASS 會被 Release Gate 降為 NOT_TESTED。

## 7. 開發流程

- **OpenSpec**：每個版本先寫提案（proposal、design、specs、tasks），實作後 `openspec validate --strict` 與 verify，完成後封存到 `openspec/changes/archive/`。規格在 `openspec/specs/`。
- **平行子代理**：主代理拆工作、寫簡報；子代理各自負責不重疊的檔案（例如 v1.5.1 的服務層、UI、打包各一位），用兩個工作樹隔開回歸測試與新開發（design D1）。
- **TDD 與保護測試**：凍結門檻、動畫幅度、角色專用規則都寫在 `tests/test_guardrails.py`，改門檻要改測試並寫決策。完整回歸由 `scripts/release/run_tests.py` 分批、可續跑。
- **審查**：獨立程式審查（ponytail review）、獨立目視審查、`/openspec-verify-change`；每個發現寫進 `docs/DECISIONS.md`（D-編號）或 `docs/KNOWN_ISSUES.md`（K-編號）。

### 7.1 版本沿革

| 版本 | 日期 | 重點 |
|---|---|---|
| 1.0.0 | 2026-11-24 | 第一個可安裝的 Skill：分析、拆圖、OpenCV 補圖、骨架、Idle／Happy、逐格品質檢查、Spine JSON、Python 預覽 |
| 1.1.0 | 2026-11-27 | 特效圖層、邊緣細節併入部件、Happy 舉手依初始姿勢 |
| 1.2.0 | 2026-11-27 | Codex-first：生成式補圖、使用者許可、來源紀錄、`motion_overrides`、依參考影片重寫 Idle／Happy |
| 1.2.1 | 2026-11-28 | 自主修正循環、目視判定、續跑、動畫壓力量測、Spine Bridge 原型、`install.ps1` |
| 1.3.1 | 2026-11-29 | 像素歸屬、材質檢查、參考圖對位、人工補畫素材包 |
| 1.4.0 | 2026-11-29 | 只補露出圈、圖層去雜訊、Walk／Shake |
| 1.4.1 | 2026-11-30 | 部件交界細縫量測、逐段動畫結論、補圖來源鏈（See-through、鏡射、MI-GAN） |
| 1.5.0 | 2026-11-30 | Spine 3.8.99 輸出、Atlas、官方 Skeleton Viewer 即時同步、`doctor` 檢查 Java 與 Viewer（RC） |
| 1.5.1 | 進行中 | v1.5.0 收尾；Desktop Assistant 桌面程式與 Windows 安裝程式 |

## 8. 安裝與部署

| 交付物 | 內容 | 不含 |
|---|---|---|
| Skill 安裝包 `character-to-spine-skill-v<版本>.zip` | `SKILL.md`、`references/`、`scripts/c2s.py`、`install.ps1`、核心 wheel（含本專案取樣器 jar）、`constraints.txt` 版本釘選 | Python 本身、Viewer、Java、模型權重 |
| Assistant 安裝程式 `Character-to-Spine-Assistant-v1.5.1-Setup.exe` | PyInstaller 資料夾形式打包的 Python、PySide6、OpenCV、numpy、Pillow、核心套件、Assistant、取樣器 jar、`skill/SKILL.md` 與 `skill/references/` | Viewer jar、Java、See-through、MI-GAN 權重 |
| Portable ZIP `Character-to-Spine-Assistant-v1.5.1-Portable.zip` | 與安裝程式相同的資料夾，解壓即可執行 | 同上 |

- 安裝程式由 Inno Setup 建置：每使用者安裝、不需系統管理員，預設 `%LOCALAPPDATA%\Programs\Character-to-Spine Assistant`，可改路徑，建立開始功能表捷徑與可選的桌面捷徑。解除安裝只刪程式目錄，不動 `%APPDATA%\character-to-spine`、`%LOCALAPPDATA%\character-to-spine` 與使用者專案。
- 建置：`scripts/release/build_assistant.py` 一條指令完成 PyInstaller → 內容掃描 → Portable ZIP → Setup.exe → SHA-256（說明見 `packaging/README.md`）。內容掃描擋第三方 jar、Java、權重、金鑰樣式字串、開發機絕對路徑，連 exe 內嵌的 `.pyc` 也解開掃描。
- **第三方元件為何不隨包散布**：Skeleton Viewer 與 Spine runtime 屬 Esoteric Software 的授權範圍，Java（Temurin）、See-through 程式與權重、MI-GAN 權重各有授權，本專案沒有重新散布的權利。程式在使用者同意後從官方網址下載並核對釘選的 SHA-256，放在 `%LOCALAPPDATA%\character-to-spine\`，或由使用者指定既有路徑（`C2S_JAVA`、`C2S_SKELETON_VIEWER`）。
- **授權注意**：把 Spine runtime 整合進遊戲產品需要 Spine 授權；本專案的取樣器只在本機呼叫使用者自己取得的 Viewer jar。See-through 的授權揭露在 `references/seethrough-licenses.md`。雲端生圖需要使用者明確許可（`c2s consent`）。

## 9. 已知限制與後續方向

取自 `docs/KNOWN_ISSUES.md` 與 v1.5.0 驗收報告，如實列出：

- v1.5.0 是候選版本：完整回歸測試沒有在交付前跑完、最終安裝包沒有重跑完整 Clean Install、Codex 與獨立 headless session 的一句話實測沒有做、四個角色的品質報告沿用 v1.4.1 量測。
- 3.8 曲線表示能力有限，關鍵格數量約為原本的 2.2～2.9 倍。
- v1.4.1 既有的美術問題仍在：03_cyber_gambler／happy 袖口分離、04_jester／happy 辮子碎片、05_／06_ 的圖層乾淨度。
- 合成角色的手臂與身體白縫 Agent 無法自動修好（K-89），需人工改遮罩讓相鄰部件重疊。
- 只改動畫幅度後要重算露出範圍，可能改到露出圈的像素（K-88，預期行為）。
- 重跑 `c2s refine` 在部分角色會改寫圖層與動畫（K-87，原因未查明）。
- `c2s doctor` 的 Skill 安裝位置只看預設位置（K-85）。
- Spine Editor `.spine` 匯入、儲存、編輯為 BLOCKED，只有試用版（K-90）；4.3 輸出不再維護（K-91）；Viewer 與 Java 需另外下載（K-92）。
- Viewer 左側控制面板會遮住角色左緣的特效。
- Assistant（v1.5.1）的 Agent 產生 `parts.json` 依賴本機已登入的 Claude Code 或 Codex；品質不穩時由 `analyze` 驗證並提示改用既有 `parts.json`。實際驗收結果以 v1.5.1 最終驗收報告為準。

後續方向（`docs/ROADMAP.md`）：拆補圖品質仍最優先；Mesh／IK、Spine 4.x 正式支援、內嵌 Viewer、多人同時編輯同一專案目前列為非目標。
