# v1.3.0 新增元件的授權（2026-11-28 查閱）

| 元件 | 來源 | 授權 | 使用限制 |
|---|---|---|---|
| See-through 程式 | https://github.com/shitagaki-lab/see-through（commit `fc4440db`） | Apache-2.0（Repo 根目錄 `LICENSE`） | 保留授權與著作權聲明 |
| LayerDiff 3D NF4 權重 | https://huggingface.co/24yearsold/seethroughv0.0.2_layerdiff3d_nf4 | 作者貢獻部分 Apache-2.0，另繼承上游授權；模型頁 metadata 標為 `openrail++` | 模型頁寫明「Commercial use is permitted」。Open RAIL 授權第 5 段與 Attachment A 的使用限制適用於任何使用；**散佈權重或以服務形式提供時**，必須把這些限制寫進自己的條款並告知使用者 |
| Marigold 深度 NF4 權重 | https://huggingface.co/24yearsold/seethroughv0.0.1_marigold_nf4 | 同一作者、同一授權模式 | 同上 |
| 上游：Animagine XL 4.0、SDXL 1.0 | Hugging Face | CreativeML Open RAIL++-M | 同上 |
| 上游：LayerDiffuse | GitHub | CreativeML Open RAIL-M | 同上 |
| 上游：SDXL-VAE-FP16-Fix | Hugging Face | MIT | — |

## 本專案的做法

- 權重**不**放進 Skill 安裝 ZIP，也不在交付資料夾中散佈：由使用者執行 `install.ps1 -SeeThrough` 後，第一次分解時自行從 Hugging Face 下載到本機 `hf_cache`。因此本專案不屬於「散佈權重」或「提供服務」。
- 使用者若要把 See-through 權重或以它為基礎的服務提供給他人，須自行遵守上表的 Open RAIL 使用限制。
- 角色圖片與衍生圖層只在本機處理；唯一的網路存取是下載程式與權重。離線狀態下已下載的權重可照常使用。
