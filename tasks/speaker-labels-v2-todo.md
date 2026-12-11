# 任務清單：speaker-labels-v2

> 規格：`docs/specs/speaker-labels-v2.md`；計畫：`tasks/speaker-labels-v2-plan.md`。
> 每個任務的共同驗證：`uv run python -m unittest discover -s tests` 與 `uv run ruff check` 全部通過。
> 每個任務完成就 commit 一次（branch `feat/speaker-labels-v2`）。

- [x] 1. 評測的純邏輯：場景排程與指標
  - 驗收：
    - 排程：固定 SEED 時結果固定；調參組與報告組的影片不重疊；輪流不平均，同一人會連續說話；約 20% 是短句、約 10% 有重疊。
    - 指標：匈牙利配對；第一次與最終正確率；未標比例；人數誤差；短句誤開新人；修正次數與「對改成錯」比例；依句長分層。
  - 檔案：`experiments/speaker_eval/{scenes.py,metrics.py}`、`tests/test_speaker_eval.py`
- [x] 2. 場景音訊、向量快取、v1 基準與選單
  - 驗收：
    - 選單可以產生場景、建立快取、跑 v1 評測與比較基準。
    - `results/baseline.json` 是 v1 在報告組上的結果。
    - README 寫明方法與限制。
  - 檔案：`experiments/speaker_eval/{audio.py,menu.py,README.md,results/baseline.json}`、`.gitignore`
- [x] 3. 匈牙利演算法
  - 驗收：1–7 階的隨機矩陣與暴力法結果相同；支援非方陣。
  - 檔案：`src/kikitori/speakers/hungarian.py`、`tests/test_speakers_hungarian.py`
- [x] 4. `SpeakerTracker`：分群規則與短句
  - 驗收：
    - 只有可信句子才更新中心；短句不開新的人。
    - 有合併，編號穩定，被併掉的編號可以重用。
    - 記憶體有上限；指定人數時不超過 N。
  - 檔案：`src/kikitori/speakers/tracker.py`、`tests/test_speakers_tracker.py`
- [x] 5. `SpeakerTracker`：回頭修正
  - 驗收：
    - 能修正錯誤的標籤。
    - 有防閃爍機制，每句最多被改 2 次；視窗外的句子不改，合併除外。
    - 指定人數時重新分群會得到恰好 N 群。
  - 檔案：同上
- [ ] 6. 調參與報告
  - 驗收：
    - 常數只用調參組決定。
    - 報告組的結果與成功條件逐項對照，寫進 README；p95 耗時已量測。
  - 檔案：`experiments/speaker_eval/*`、`tracker.py` 的常數
- ~~7. labeler、pipeline 與 engine：`voices` 事件~~（2026-12-11 取消，見下）
- ~~8. 遠端：依版本轉送、驗證、續接快照~~（取消）
- ~~9. Rust 與 TS：驗證與套用修正、名稱合併、浮動字幕~~（取消）
- [ ] 10. 文件：規格、ADR、README，以及 CDP GUI 檢查

## 檢查點 B 的決定（2026-12-11，使用者確認）

調參組上 v2 只比 v1 多約 3 個百分點，事後修正對最終正確率沒有幫助（0.818 vs 0.818），成功條件沒達到。
決定：拿掉事後修正（任務 7–9 取消）；剩下的錯誤集中在 6 人與聲音相近的組合，先用評測集比較更強的說話者向量模型，
確定模型之後再把「模型＋第一次標籤的規則」一起接進 app。

### 階段 2b：比較說話者向量模型

- [x] 11. 候選模型清單與下載
  - 驗收：每個模型固定網址、大小、SHA-256、授權與訓練資料；下載後驗證雜湊；sherpa-onnx 版 CAM++ 和產品版的向量 cosine 中位數 ≥ 0.98。
  - 檔案：`experiments/speaker_eval/models.py`
- [x] 12. 多模型向量快取與只看向量的指標
  - 驗收：沿用 CAM++ 快取的切句邊界，只換向量模型重算；依句長（<1 s、1–2 s、>2 s）算同場景句對的 EER（純函式，先寫測試）；記錄每句耗時。
  - 檔案：`experiments/speaker_eval/{audio.py,metrics.py,menu.py}`、`tests/test_speaker_eval.py`
- [x] 13. 每個模型各自掃門檻（只用調參組），前幾名在報告組上比較，寫進 README
  - 驗收：每個模型的 v1 與 v2（不做修正）門檻各自掃描；報告組上和 CAM++ 同演算法比較；附 CPU 耗時 p50／p95 與授權。
  - 採用條件：報告組平均最終正確率比 CAM++ 高 ≥ 3 個百分點，沒有任何一組（場景類型×人數×條件）差超過 3 個百分點，且 CPU 每句 p95 ≤ 0.3 秒。
  - 檔案：`experiments/speaker_eval/{runner.py,menu.py,README.md}`

  - 結果（2026-12-11）：沒有模型達到採用條件，調參組上最多 +1 個百分點，報告組沒有再跑（見 README）。

### 檢查點 B2：回報模型比較結果，使用者決定接線範圍
