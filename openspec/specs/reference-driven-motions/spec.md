# reference-driven-motions Specification

## Purpose

在 Idle 與 Happy 之外提供 Walk 與 Shake 兩種動作，並讓所有動作的節奏與幅度以參考影片的量測值為依據，同時保留每個角色原有的 Idle 與 Happy。

## Requirements

### Requirement: 可為一張圖指定多個動作
系統 SHALL 接受為一張圖指定一個以上的動作，輸出的骨架資料 MUST 包含每個指定的動作；未指定時 MUST 產生 Idle 與 Happy。

#### Scenario: 指定三個動作
- **WHEN** 對一張全身角色指定 Idle、Happy 與 Walk
- **THEN** 輸出含三段動畫，各有自己的預覽

#### Scenario: 未指定動作
- **WHEN** 沒有指定動作
- **THEN** 輸出含 Idle 與 Happy

### Requirement: Walk 是原地踏步循環
Walk SHALL 是首尾相接的循環：雙腳交替抬起、每一步身體下沉一次、身體左右輕擺、頭髮的擺動晚於頭部；雙手持物時，手與道具 MUST 鎖在軀幹上。

#### Scenario: 捧著東西的全身角色
- **WHEN** 對雙手捧物的全身角色產生 Walk
- **THEN** 兩腳的抬起相位相反，道具相對軀幹沒有自己的晃動，最後一格接回第一格沒有跳動

#### Scenario: 沒有腿的角色
- **WHEN** 對半身角色指定 Walk
- **THEN** 系統回報這個動作不適用，不產生假的腿部動作，其他動作照常產生

### Requirement: Shake 是左右搖擺循環
Shake SHALL 是首尾相接的循環：頭部左右歪、身體左右側傾；雙手持物時，手與道具 MUST 維持鎖定。

#### Scenario: 抱著樂器的角色
- **WHEN** 對雙手抱著樂器的角色產生 Shake
- **THEN** 頭與身體左右搖擺，雙手與樂器沒有分離

### Requirement: 動作的節奏與幅度以參考影片為依據
每個動作 SHALL 有對應的參考影片段落與基準範圍；系統 MUST 逐項比對並回報達標、未達或不適用。

#### Scenario: Walk 對照踏步影片
- **WHEN** 產生 Walk 並執行比對
- **THEN** 報告列出週期、每步下沉幅度、左右擺幅與頭髮延遲各自的成品數值與基準範圍

### Requirement: 新增動作不影響既有動作
新增動作 SHALL 與既有的 Idle、Happy 一起輸出：Idle 一律產生，Happy 與新增的動作依指定加入（例如 `--motion happy,walk`），新增動作 MUST NOT 取代或改變 Idle 與 Happy 的模板。

> 修訂（2026-11-30）：原條文另要求「某個動作未通過時，其他動作仍可交付」（逐動作各自的驗收結論）。v1.4.0 沒有實作：一張圖只有一個驗收結論。這部分由 `skill-v1-4-1-delivery-quality` 的「逐動作各自驗收」（ring-repair-fallbacks）承接。

#### Scenario: 加入 Walk
- **WHEN** 對一張全身角色指定 `happy,walk`
- **THEN** 輸出含 Idle、Happy 與 Walk 三段動畫，Idle 與 Happy 用的是與只指定 `happy` 時相同的模板

### Requirement: 動作幅度受保護
每個動作的幅度上限 SHALL 納入保護測試；任何調整 MUST 留下紀錄，且 MUST NOT 以縮小幅度來避免露出缺陷。

#### Scenario: 有人把幅度調小
- **WHEN** 某動作的幅度被調到低於保護表的值
- **THEN** 保護測試失敗
