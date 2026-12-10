# 任務清單：speaker-labels-v2

> 規格：`docs/specs/speaker-labels-v2.md`；計畫：`tasks/speaker-labels-v2-plan.md`。
> 每個任務的共同驗證：`uv run python -m unittest discover -s tests` 與 `uv run ruff check` 全部通過。
> 每個任務完成就 commit 一次（branch `feat/speaker-labels-v2`）。

- [ ] 1. 評測的純邏輯：場景排程與指標
  - 驗收：
    - 排程：固定 SEED 時結果固定；調參組與報告組的影片不重疊；輪流不平均，同一人會連續說話；約 20% 是短句、約 10% 有重疊。
    - 指標：匈牙利配對；第一次與最終正確率；未標比例；人數誤差；短句誤開新人；修正次數與「對改成錯」比例；依句長分層。
  - 檔案：`experiments/speaker_eval/{scenes.py,metrics.py}`、`tests/test_speaker_eval.py`
- [ ] 2. 場景音訊、向量快取、v1 基準與選單
  - 驗收：
    - 選單可以產生場景、建立快取、跑 v1 評測與比較基準。
    - `results/baseline.json` 是 v1 在報告組上的結果。
    - README 寫明方法與限制。
  - 檔案：`experiments/speaker_eval/{audio.py,menu.py,README.md,results/baseline.json}`、`.gitignore`
- [ ] 3. 匈牙利演算法
  - 驗收：1–7 階的隨機矩陣與暴力法結果相同；支援非方陣。
  - 檔案：`src/kikitori/speakers/hungarian.py`、`tests/test_speakers_hungarian.py`
- [ ] 4. `SpeakerTracker`：分群規則與短句
  - 驗收：
    - 只有可信句子才更新中心；短句不開新的人。
    - 有合併，編號穩定，被併掉的編號可以重用。
    - 記憶體有上限；指定人數時不超過 N。
  - 檔案：`src/kikitori/speakers/tracker.py`、`tests/test_speakers_tracker.py`
- [ ] 5. `SpeakerTracker`：回頭修正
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
- [ ] 7. labeler、pipeline 與 engine：`voices` 事件
- [ ] 8. 遠端：依版本轉送、驗證、續接快照
- [ ] 9. Rust 與 TS：驗證與套用修正、名稱合併、浮動字幕
- [ ] 10. 文件：規格、ADR、README，以及 CDP GUI 檢查
