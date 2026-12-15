# 進度紀錄

## 2026-11-05 09:57 — 導入 agent-skills 的 8 個 skill 並新增 /progress

**完成**
- 從 addyosmani/agent-skills（commit `301b02b`）挑出 8 個適合本專案的 skill，原樣複製到 `.claude/skills/`：
  spec-driven-development、planning-and-task-breakdown、incremental-implementation、test-driven-development、
  api-and-interface-design、source-driven-development、documentation-and-adrs、debugging-and-error-recovery
- 複製被引用的清單 `.claude/references/definition-of-done.md`
- 新增 `.claude/skills/README.md`：來源 commit、各 skill 用途、未採用的 skill 與理由、MIT 授權全文
- 新增 `.claude/skills/progress/SKILL.md`：`/progress` 指令，把進度追加到 `tasks/progress.md`、勾選 `tasks/todo.md`
- 本筆為第一次執行 `/progress`，建立本檔

**指令與結果**
- `uv run python -m unittest discover -s tests` → 通過（13 個測試）
- `uv run ruff check` → 通過（All checks passed!）
- 尚未 commit 的既有改動（本次對話之前完成）：`pyproject.toml` 新增 `experiment-vad` 依賴群組（`pipecat-ai==1.14.0`）、`uv.lock` 相應更新；`docs/`、`experiments/` 尚未進版控

**未完成 / 卡住**
- `incremental-implementation` 要求每個小步驟都 commit，與「使用者要求才 commit」的習慣衝突；目前保持原檔未改，尚未決定是否在 CLAUDE.md 補規則
- `PreCompact` hook（壓縮前提醒更新進度）未加，需改 `settings.json`，待使用者決定
- 沒有 `tasks/todo.md`，尚未有任務清單

**下一步**
- 決定是否 commit `.claude/skills/`、`.claude/references/`、`tasks/`、`docs/`、`experiments/` 與依賴改動
- 用 `spec-driven-development` 為第一個模組（例如 VAD 切句包裝層）寫規格，再用 `planning-and-task-breakdown` 產生 `tasks/todo.md`

## 2026-11-09 20:41 — 發布 v0.3.0／v0.3.1、撤下 macOS、遠端運算做到 T6

**完成**
- 發布（都已合併到 main，Release 由 workflow 建置）：
  - v0.3.0（PR #3，`fbbb0ef`）：v0.3 G1–G8＋多人說話者標籤（`docs/specs/speaker-labels.md`）。
  - 發布說明改英文（PR #4，`5758a3d`）：`scripts/release.py` 下載表與安裝提示英文化；`docs/release-notes/v0.3.0.md` 改寫成英文。
  - v0.3.1（PR #5，`5aabf13`）：啟動時提醒下載 GPU 加速元件（`app/src/lib/gpu-reminder.ts`）、Ollama 太舊時說明要更新（`app/src/lib/download-error.ts`）。
  - 暫停發布 macOS（PR #6，`0b452c9`）：`RELEASED_PLATFORMS` 只有 windows、linux；`release.yml` 拿掉 macos；README 13 語平台行。
  - 已上架的 v0.3.0、v0.3.1：Release 說明重產、macOS 附件刪除、`latest.json` 拿掉 darwin（手動）。
- 修掉 CI 上的不穩定測試：振假名／說話者標籤引擎測試不再依賴即時字幕時序；OBS 閒置清空改從送出前計時（`app/src-tauri/src/obs.rs`）。
- Linux 實機（alian_server）Ollama 412：原因是舊的 Docker 容器（0.16.3）佔住 11434，新版 systemd 服務起不來；使用者已改用 0.40.15。
- 遠端運算（分支 `feat/remote-compute`，**尚未 commit**）：
  - 研究：`reports/kikitori 遠端運算架構.md`、`research_notes/kikitori 遠端運算架構/`（含資安威脅模型 `security_advisories_threat_model.md`）。
  - 規格 `docs/specs/remote-compute.md`（使用者已確認：一對一、跨網段用 Tailscale、資安參考近年事件；切分改成「A 只擷取、B 跑不改動的 Pipeline」；配對改兩邊比對數字）；任務 `tasks/remote-compute.md`。
  - 依賴（使用者同意）：`websockets==17.4`、`cryptography==50.0.2`。
  - T1 `compute` 設定（`config/settings.py`）、T2 `remote/source.py`（PushSource）、T3 `remote/protocol.py`（嚴格訊息驗證、session 設定白名單）、T4 `remote/identity.py`（P-256、CA:FALSE）、T5 `remote/pairing.py`（兩邊比對數字、配對窗口、信任清單存完整憑證）、T6 `remote/server.py`（雙向 TLS 1.3、私有網段、拒絕 Origin、關壓縮、一對一 busy、接現有 Pipeline）。
  - `engine/events.py`：`subtitle_event` 與 metrics 回報從 `engine/server.py` 搬出，本機引擎與運算主機共用。
  - 實驗：CA:FALSE 自簽憑證當信任錨的雙向 TLS（OpenSSL 3.5.9）——已配對可連、未配對與衍生憑證在握手時被拒。

**指令與結果**
- `uv run python -m unittest discover -s tests` → 通過（1759 個，1 個在 Windows 跳過的 POSIX 權限測試），連跑兩次。
- `uv run ruff check` → 通過。
- `uv run python -m unittest tests.test_remote_server` → 15 個通過（真的 TLS、127.0.0.1、假元件），連跑三次。
- `npx tsc`、`npx vitest run`（1454）、`cargo test`（96）、`cargo fmt --check`、`cargo clippy -D warnings` → v0.3.1 發布前通過。
- 各 PR 的 CI 與 v0.3.0、v0.3.1 的 release workflow → 全部通過。
- `ssh alian_server`（Tailscale 100.88.94.10）→ 可連（密碼登入，沒有金鑰）；Ubuntu 24.04、GTX 1080 Ti 11 GB、Ollama 0.40.15、沒有 uv。

**未完成 / 卡住**
- 遠端運算 T7–T12 未做：A 端客戶端、兩端整合與資安測試、引擎指令與 Rust 橋接、介面（13 語）、斷線重連、兩台實機驗收。
- 遠端運算的改動全部未 commit（使用者未要求）。
- alian_server 用密碼登入且開著 X11 轉發；建議改金鑰登入並換密碼（已提醒，使用者未決定）。部署需要先在那台安裝 uv（使用者家目錄）。
- `tasks/todo.md` 是舊的 vad-segmenter 清單，與這次工作無關，未動。

**下一步**
- T7：`remote/client.py`（`RemotePipeline`，不走 proxy、pin 運算主機憑證）＋引擎 `session.start` 在 `compute.mode == "remote"` 時改走遠端、振假名在 A 標。
- T8：127.0.0.1 兩端整合測試與威脅模型的安全測試清單。
- 之後 T9–T10（引擎指令、Tauri 指令只開給主視窗、介面），再部署到 alian_server 做實機驗收。

## 2026-11-20 12:24 — 遠端運算 T7–T15 完成：規格圖＋Fable 審查、A／B 兩端、斷線續接、介面、實機與 GUI 驗收

**完成**
- 規格圖與設計審查：`docs/specs/remote-compute.md` 加「實作設計與規格圖」（元件圖、配對時序、session 時序、A 端狀態、斷線續接、B 的兩種宿主、T13 契約）；Fable 5.2 唯讀審查 17 項發現全部套用（決定表在規格「設計審查」）。任務清單依審查重拆為 T7–T15，全部勾選。
- Python（`src/kikitori/remote/`）：`link.py`（單一寫入執行緒＋看門狗）、`client.py`（A 端 `RemoteClientSession`，含 60 秒未確認緩衝、退避重連、`session.resume`、8 倍限速補送、依 `utterance_id` 去重）、`server.py` 改寫（session 屬於伺服器、同一台電腦取代舊連線、保留 45 秒、最近 64 則完整字幕補送、`num_tickets = 0`）、`pair_net.py`（B 輸入 A 的數字＋A 確認、`sig_A` 持有私鑰證明；agent 實作）、`sockets.py`、`network.py`、`paths.py`、`host.py`（`kikitori` 選單 →「運算主機」）；`engine/remote_service.py` 與 `engine/server.py`（`remote.*` 方法、遠端 session、GPU 使用權共用）；`config` 新增 `compute.listen_host`。
- Rust（agent）：8 個 `remote_*` 指令只進 `main.json`、`engine://remote` 事件只送主視窗、`metrics.rtt_ms`；UI（agent）：`app/src/lib/remote.ts`、左側欄「運算位置」、設定頁兩個區段、配對對話框、重新連線提示與「改用這台電腦處理」、13 種語言。
- 實驗工具：`experiments/remote_compute/menu.py`（配對、實機量延遲、斷線轉送、B 本機基準）、`wav_engine.py`、`gui_cdp.mjs`。
- 修掉的根本原因：Windows socket handle 重用（讀取執行緒還活著就關 socket）、TLS 1.3 session ticket 讓兩條執行緒同時用同一個 SSL 物件（偶發握手逾時與 segfault）、B 端 `Pipeline.start/stop` 競態、結束後仍送回呼、`open_host()` 沒 `load()` 就寫入設定、Windows `monotonic` 解析度讓 RTT 變 0、B 終端機卡在已結束的配對、code-reviewer（haiku）的 10 項發現。

**指令與結果**
- `uv run python -m unittest discover -s tests` → Windows 1871 個 OK（skipped=1）；alian_server（Linux）1866 個 OK（skipped=2，那次在本機最後修正之前）。
- remote 相關 6 個測試組連跑 10 次 → 10 次全過（修掉 handle 重用與 session ticket 之後）。
- `uv run ruff check`、`ruff format --check` → 通過；`npx tsc --noEmit` → 通過；`npx vitest run` → 39 檔 1505 個通過；`cargo fmt --check`、`cargo clippy --all-targets -- -D warnings`、`cargo test` → 106 個通過。
- 實機（A＝這台 Windows、B＝alian_server GTX 1080 Ti）：端到端中位數 B 本機 1935 ms／區網 1941 ms（+6）／Tailscale 1973 ms（+38）；斷線 5 秒（無感）、15 秒（重連續接、13 句不重複）、40 秒（`remote_lost`）；GUI 驗收 `gui_cdp.mjs` ALL PASS（13 句、延遲 3 ms）。

**未完成 / 卡住**
- 全部改動尚未 commit（使用者沒有要求）。`app/src-tauri/permissions/autogenerated/*.toml` 顯示為修改，只是 tauri-build 重新產生時的換行差異。
- 小問題（不擋功能，之後再修）：遠端模式下頂端仍顯示本機的「有更適合這台電腦的組合」建議；遠端模式下說話者選單仍可能在 A 下載說話者模型（實際在 B 跑）；A 的連線埠與 B 的監聽埠共用 `compute.port`；翻譯 chunk 超過 vite 的 1024 kB 警告上限（建置照常成功）；`remote.identity_reset`（重建本機憑證）這版沒做。
- 實驗時曾誤用 `pkill -x sleep`（server 上屬於 user 的其他 sleep 也可能被結束），之後改用 PID 檔。alian_server 的設定曾被無介面主機的 bug 蓋成預設值，ASR 設定已依先前讀到的值還原（large-v3-turbo／large-v3、cuda、int8）；`subtitle`／`ui` 兩段若原本有內容已遺失。

**下一步**
- 使用者決定是否 commit／開 PR；之後修上面的小問題。

## 2026-11-20 20:45 — 遠端運算：角色三選一（白話）、五個小問題、審查修正

**完成**
- 左側欄「運算位置」改成三選一：只用這台電腦／用另一台電腦處理／讓別台電腦用這台處理（使用者要求非資工背景也看得懂）。選第三個時只有一個位址就自動用、多個時就地問「要讓哪個網路上的電腦連進來？」並標「這個網路（家裡或公司）」「Tailscale（不在同一個地方也能連）」；`local_addresses()` 有實際路由的位址時只列它們（排除 fe80::、VirtualBox／WSL 虛擬網卡），這台從 8 個減成 2 個。UI 與 Rust 由 agent 實作（`app/src/lib/remote.ts`、`main.ts`、`index.html`、`main.css`、13 個 locale、`commands.rs`）。
- 原本五個小問題：遠端模式不再顯示本機推薦組合與 GPU 元件提醒；遠端模式選說話者標籤不在 A 下載模型（無介面主機「準備模型」一律備好說話者模型）；新增 `compute.listen_port`（舊檔沿用 `port`，65535 時用預設）；vite 每個語系各自一個 chunk（無大小警告）；`remote.identity_reset`＋Rust `remote_identity_reset`＋設定頁按鈕＋無介面主機選單「6) 重建這台電腦的身分」（返回改成 7）。
- `remote.server_set {enabled: true}` 同時把 `mode` 設成 local；遠端字幕進行中回 `session_active`。
- code-reviewer（haiku）審查後修正：**`_EngineDriver` 沒讀設定檔就 `settings.apply_recommendation`，「準備模型」會把整份設定蓋成預設值**（alian_server 設定被蓋掉的真正原因，回歸測試已加）；重建身分改成先清配對清單再換身分；身分資料夾 OSError 不再讓 `remote.status`／引擎啟動失敗；有電腦正在用這台時不重建身分；引擎擋 `0.0.0.0`／`::`／公用位址當監聽位址；Rust 埠上限 65534；`_remote_active` 改名 `_serving_peer`；TS 參數方向統一。

**指令與結果**
- `uv run python -m unittest discover -s tests` → 1888 個 OK（skipped=1）；`uv run ruff check`、`ruff format --check` → 通過。
- `npx tsc --noEmit` → 通過；`npx vitest run` → 39 檔 1512 個通過；`npm run build` → 無 chunk 大小警告。
- `cargo fmt --check`、`cargo clippy --all-targets -- -D warnings` → 通過；`cargo test` → 106 個通過。
- 正式版建置後以 CDP 截圖驗證三種角色（本機、未設定的遠端、挑位址、提供運算中、停止）。

**未完成 / 卡住**
- 全部改動尚未 commit。
- 審查列為「待確認」未處理：`TrustStore._load` 讀檔 OSError 時回空清單，之後 `add()` 會覆寫掉所有配對（既有程式，不在這次範圍）；GUI 引擎與 CLI 主機同時跑時，CLI 重建身分不會通知 GUI 引擎。
- 遠端模式說話者標籤在 B 實機上還沒跑過（B 沒有模型時只會不標，字幕照常）。

**下一步**
- 使用者決定 commit／PR；之後可在 alian_server 重跑一次「準備模型」確認設定不再被蓋掉。

## 2026-11-24 — 運算能力與負荷：運算主機可用的模型、會不會超出負荷、負荷圖

**完成**
- 規格 `docs/specs/compute-capacity.md`（使用者要求：知道連上的電腦能用什麼模型、會不會超出負荷；本機與遠端都要圖形化負荷）。三塊由 agent 平行實作後整合：
  - 負荷量測：`pipeline/metrics.py` `BusyMeter`（完整辨識忙碌度，30 秒窗、分母至少 10 秒）、`RtfMeter`；`hardware/nvidia.py` `sample_gpu_usage`；`engine/events.py` `GpuSampler`（CUDA 時每 5 秒）；metrics 事件新增 `final_busy`、`rtf`、`gpu`，B 的 metrics 經遠端轉送。
  - 運算主機能力：`remote/capacity.py` `HostInfo`（顯示卡、建議組合、每個模型跑得動／可能吃緊／超出負荷；扣掉同一台的翻譯模型）；hello `intent: probe`（先握手後佔 GPU，B 忙碌時也回答）；`remote.host_info`／`remote_host_info`；A 可指定 B 上的完整辨識模型（`compute.remote_*_model`，B 只接受已下載的 registry 模型）；無介面主機選單「選擇模型」與提供運算中按 `s` 看負荷。
  - 介面：`app/src/lib/load.ts`；左側欄「運算負荷」（色條＋折線＋白話）；遠端角色顯示運算主機的顯示卡與模型選單；13 種語言。
- 整合時修正：`fit` 可為 null（偵測失敗）三方一致；`remote_error` 白話說明；開字幕的握手只用快取的偵測結果；agent 對無關檔案（docs/learning、packaging/engine/build.py）的格式化已還原。code-reviewer 第二輪：id 驗證改 fullmatch、忙碌度分母下限、socket 洩漏、查模型例外範圍、命名統一、`invalidate` 接上。

**指令與結果**
- `uv run python -m unittest discover -s tests` → 2013 個 OK（skipped=1）；`ruff check`、`ruff format --check` → 通過。
- `npx tsc --noEmit`、`npx vitest run`（40 檔 1536 個）、`npm run build`（無大小警告）→ 通過；`cargo fmt --check`、`cargo clippy -D warnings`、`cargo test`（110 個）→ 通過。
- 實機：這台 RTX 5070 的 HostInfo 正確；硬體偵測耗時這台 0.13 秒、alian_server 0.02 秒。

**未完成 / 卡住**
- 尚未 commit／push；alian_server 上還是舊版，遠端「主機資訊／負荷圖」尚未實機驗證。
- 未處理（低）：`gpu` 欄位在 Python A、Rust、TS 對 `used > total` 的判斷不完全一致；nvidia-smi 卡住時第一次 probe 可能超過 A 的 10 秒。

**下一步**
- commit／push 後在 alian_server `git pull`、重開 app，實機看主機資訊與負荷圖。

## 2026-11-24 — 用戶端管理運算主機的模型、運算主機畫面、三種模式的模式列

**完成**（規格 `docs/specs/compute-capacity.md` 第七～九節）
- 用戶端（A）直接改運算主機（B）的辨識與翻譯模型（持久，寫進 B 的設定，下一場生效），也可以在 A 上要求 B 下載辨識模型並看進度。hello `intent: manage`（不佔 GPU）、`host.set_models`／`host.download`；A 端 `remote.host_set_models`／`remote.host_download`。超出負荷照樣可選：介面跳確認、白話說明後果，套用後持續顯示警示；B 不因負荷拒絕。`models[].fit_as_fast` 由 B 回報（即時模型的負荷）。移除先前的「A 只改這一場」設定（`compute.remote_*_model`，舊檔讀到時忽略）。
- B 的畫面：`remote` 事件 `serving`（每秒；不含字幕內容）、`host_changed` 通知；字幕頁「運算主機」面板（狀態、這台的負荷、模型、配對與停止按鈕）；有電腦連著時「開始」停用並說明。
- 三種模式的模式列（顏色＋圖示＋文字）：本機靛藍「這台電腦處理」、用戶端天藍「使用運算主機：…」＋連線狀態、運算主機紫「運算主機模式：…」；模式色也用在邊框、選中的角色與開始按鈕外框。
- code-reviewer 修正：模式列跟著 serving 更新、翻譯名稱規則三方一致且逐欄容錯、即時模型負荷改由 B 回報、偵測最多一次、下載執行緒啟動失敗撤銷登記、headless 改設定的 lost update、設定檔損毀時拒絕遠端改設定、回給 A 的錯誤不含 B 的路徑（含下載失敗）、命名。

**指令與結果**
- `uv run python -m unittest discover -s tests` → 2081 個 OK（skipped=1）；`ruff check`／`ruff format --check` → 通過。
- `npx tsc --noEmit`、`npx vitest run`（43 檔 1567 個）、`npm run build` → 通過；`cargo fmt --check`、`cargo clippy -D warnings`、`cargo test`（116 個）→ 通過。
- 正式版建置後以 CDP 截圖確認三種模式的模式列、運算主機面板、遠端模式的模型頁。

**未完成 / 卡住**
- 尚未 commit／push；alian_server 上的 GUI 還是 `d8aa339`。「在用戶端改運算主機的模型／下載」與「運算主機面板的連線中狀態」尚未實機驗證（截圖用的是沒配對的設定資料夾）。

**下一步**
- push 後在 alian_server `git pull` 並重開 app，用這台當用戶端實測。

## 2026-12-02 — v0.5.0：介面全面改版、效能與翻譯、macOS（Preview）

**完成**（分支 feat/ux-perf-mac；計畫與審查紀錄在 scratchpad/ui-audit，正式文件見 docs/specs/ui.md、hardware.md、ADR 0005–0007）
- UI 審查：5 個 agent 分區（字幕頁、側欄、模型頁、設定頁、跨頁面）依 Vercel Web Interface Guidelines 與 frontend-design 準則實機截圖審查；Fable 5.2 審計畫後修訂（提醒三類、逐欄改了就存、側欄三段、準備清單、無聲音偵測、字幕視窗狀態列）。
- 實作 WP0（共用基礎）→ WP1a–1d（開始競態、提醒系統、側欄、字幕頁）→ WP2（設定改了就存、配對對話框）→ WP3（模型頁、效能告知、下載錯誤代碼與取消、翻譯模型下載）→ WP4a（清理、引擎小修正、文件）→ WP4b（11 語言翻譯）→ 最後修正。
- WP5 macOS：release 恢復（Preview）、Info.plist、macOS 14、⌃⌥ 與全域快速鍵開關、hardened runtime 關、權限錯誤碼、被動速度校正；CI macOS python 測試 28 → 3 分鐘（local_addresses 名稱解析）。
- WP6：CTranslate2 4.9.1（large-v3 完整路徑中位 537→488 ms、P90 1023→783 ms，輸出相同）、keep_alive 30m、mps（實驗性）、CPS 只記 log、T3／T4 開關預設關（實測沒有變好）。
- 版本 0.5.0、英文 release notes（3,957 字元）。

**指令與結果**
- Python 2213 OK（skip 1）、ruff check／format 通過；vitest 1944、tsc、build 通過；cargo fmt／clippy／test 124 通過。
- CI 試建置（89e31db，[release-dry-run]）：test、app、release 三平台全綠，含 macOS 打包與冒煙測試。
- 驗收：五份審查的高／中 46 項 → 修正後全部已修；新發現 12 項已修；全部情境無 JS 例外。

**未完成 / 卡住**
- 尚未合併、尚未發布。Mac 相關項目未在實機驗證（清單：tasks/acceptance-report.md）。
- 可延後：關視窗保護在 macOS ⌘Q／更新重啟時不經過；全域快速鍵在讀到設定前先註冊；新增設定欄位的降版相容（release notes 已註明）。
- 使用者決定是否刪除：D:\tmp_old_main.ts（審查 agent 產生）、app/src/lib/auto-dismiss.ts（已無引用）、Documents\kikitori\transcripts 裡驗收時產生的測試字幕檔。

**下一步**
- 使用者確認 PR 後合併到 main，CI 會發布 v0.5.0。

## 2026-12-02 15:42 — Mac 下載失敗調查與 HTTPS 修法草案

**完成**
- 讀取交接與專案規則；目前實際工作區為 Windows，`main`／`958e2c7`／0.5.0。使用者交接已說明 v0.5.0 發布，前一筆的「尚未合併／發布」是歷史狀態。
- 依使用者授權派三個 agent 唯讀盤點 HTTPS 呼叫、TLS 錯誤分類及 Mac 驗收／打包條件。
- 新增待確認草案 `docs/specs/https-trust.md`：不新增依賴的 macOS CA 後備與 truststore 替代方案、三處公開 HTTPS 接入、TLS 代碼、13 語系與驗收條件。尚未修改程式、依賴、版本或 CI。
- 已重現 TLS 被誤分為 network／other，以及 HTTPS Ollama 包裝遺失例外成因；尚未證實 Mac 下載失敗的根因。沒有勾選任何實作任務。

**指令與結果**
- `git status --short`、`git diff --stat`（寫本紀錄前）→ 乾淨；`git branch --show-current`、`git log -10` → main 最新為 v0.5.0 合併 commit。
- 既有 `.venv/Scripts/python.exe -B -` 記憶體內重現 → 直接憑證錯誤為 other，URLError／ASR 包裝為 network；假的 Ollama TLS 連線錯誤未保留 cause，分類 network。
- 同一 Python 模擬不載入預設 CA → context 建立成功、CA 數 0，`CERT_REQUIRED` 與主機名稱檢查仍開啟；不是 Mac 實機數據。
- `.venv/Scripts/python.exe -B -m unittest discover -s tests -p test_engine_download_errors.py -v` → 8 個分類測試通過，7 個整合測試因 Windows 暫存目錄清理 `WinError 5` 失敗；另單獨重跑分類 class，8 個通過。
- 未進入實作驗收，尚未跑完 AGENTS.md 的全部必要檢查。

**未完成 / 卡住**
- 使用者要求「修法先跟我討論再做」；草案尚未批准，沒有開始實作或升版。
- 目前沒有可操作的 Mac，也沒有下載失敗「詳細資料」原文；Mac 實機項目全部保持待驗證。
- 既有打包引擎不能直接跑 Python `-c`，self-check 未測 HTTPS；重新驗收須帶入重新建置的 Python 引擎與 sidecar resources。

**下一步**
- 取得 Mac 原始錯誤與可操作方式，確認 A／B 修法；批准規格後拆任務、先寫失敗測試，再實作。
- 後續整合測試先診斷暫存目錄權限，限制測試暫存位置在工作區；不刪除外部殘留檔案。
- 修正與 Mac 驗收完成後再回報；等待使用者確認才準備 0.5.1。日文直播翻譯研究仍在前兩項之後。

## 2026-12-02 17:02 — A 方案實作與 Windows 驗收完成

**完成**
- 使用者確認「照你建議的做」後，依 A 方案實作；三個 agent 分別負責 HTTPS 接線、TLS 分類與前端／語系，並互相審查。任務見 `tasks/https-trust.md`，決策見 ADR 0008。
- 新增共用公開 HTTPS context；限定 macOS 缺預設 CA 且無明確覆寫時使用系統 CA 檔案後備，保留驗證與 ALPN，不新增依賴。
- 下載器、翻譯探測／請求與 Ollama 使用共用設定；連線建立與握手失敗保留原始成因。配對 TLS／mTLS 不受影響。
- `tls` 代碼從 Python 分類、遠端轉送到前端提示完整接通；13 語系同步。先寫失敗測試再修正，也修正審查發現的 `tls:443`／`ssl:443` DNS 誤判。
- 同步六份相關規格、HTTPS 規格、ADR、任務清單與 `tasks/acceptance-report.md`。

**指令與結果**
- Python 全套 2247 個，OK（既有 POSIX 權限測試在 Windows 略過 1 個）；Ruff check、210 檔格式檢查與版本一致性全部通過。
- TypeScript 通過；Vitest 65 檔／1978 個通過；前端 build 通過。
- Rust fmt、Clippy 全 target 且 warnings 視為錯誤通過；133 個測試通過。
- 最終 `npx tauri build --no-bundle` 通過。用正式版＋假引擎操作繁中、日文、英文 TLS 錯誤提示與詳細資料，六張截圖驗證通過，無橫向溢出、無 JS 錯誤。
- 證據：`experiments/ui-audit/results/tls-20261202-v5/`；完整 Python 紀錄在其 `python-tests/python-full.log`。暫存目錄權限問題使用核准的沙箱外測試執行解決；沒有新增略過或刪除檔案。
- 建置產生的 autogenerated permissions 純換行差異已還原；版本維持 0.5.0，沒有 commit／push、依賴或 CI 變更。

**未完成 / 下一步**
- 此工作區是 Windows，沒有可操作 Mac 與原始錯誤，Mac 真正根因仍待確認；模擬 CA 缺失及假引擎 UI 驗證不能替代真實下載。
- 取得 Mac 的錯誤原文與操作方式後，重新打包包含新引擎的完整 app，安裝到「應用程式」驗證 tiny／base，再接續 Mac 全面驗收。
- 工作一驗收回報後，仍待使用者確認才準備 0.5.1；日文直播翻譯研究尚未開始。

## 2026-12-02 17:40 — 免記指令的通用測試入口

**完成**
- 使用者先要求升版，隨即改採 Mac 原始碼測試，最後要求通用互動腳本；升版前即停止，版本仍為 0.5.0。
- 新增 `quick-test.command`／`quick-test.cmd`、`scripts/quick_test.py`、26 個測試及 `QUICK-TEST.md`；規格與驗證順序見 `docs/specs/quick-test.md`，沒有覆寫既有任務計畫。
- 選單自動同步鎖定依賴並啟動真實 app，可選擇先重新打包 Python 引擎；清除假模式覆寫，分開設定與 Windows WebView2 profile，保留 CA／代理設定。缺少工具、準備失敗、建置失敗與逾時都有回報。
- Windows 雙擊入口、兩種完整啟動流程均實測通過；取得真實模型清單後正常退出。新工具採 TDD，審查找到的清理錯誤分支與實測發現的 WebView2 衝突皆先補失敗測試再修正。
- 準備包含目前未提交修改的原始碼測試 ZIP，保留 Mac 入口執行權限；不用先發布才能測試。

**驗證與後續**
- 前端 TypeScript、1978 個測試與 build 通過；Rust fmt／Clippy／133 個測試通過；Ruff、212 檔格式與 0.5.0 版本一致性通過。新工具 26 個測試通過。
- 最終完整 Python 2273 個通過（既有 POSIX 權限測試略過 1 個），紀錄 `build/quick-test/python-final.log`。
- `dist/kikitori-quick-test-20261202.zip` 已建立：941 檔、約 12.2 MB，驗證完整性與 Mac 入口 `100755`；解壓到含空白路徑後的 Windows 入口也通過。ZIP 使用工作區內容，包含 intent-to-add 入口的完整內容。
- 實際啟動證據：`build/quick-test/source-audit.json/png`、`frozen-audit.json/png`；完整紀錄與交付說明見 `tasks/acceptance-report.md`。
- Mac 需拿到本輪原始碼測試包，雙擊 `quick-test.command` 選 2，再到模型頁下載 tiny／base。Finder、Mac frozen HTTPS 與完整安裝版驗收仍待實機，未標通過。
- 未改版本、依賴或 CI，未 commit／push。新 `.command` 只以 intent-to-add 保留 Git executable bit，內容未暫存。

## 2026-12-02 — 改以 Git 測試分支交付

- 使用者要求直接 clone，授權將本輪 HTTPS 修正與快速測試入口提交並推送；目標分支 `fix/macos-https-quick-test`，基於與遠端一致的 `main`／`958e2c7`。
- `QUICK-TEST.md` 補充分支取得方式；Mac 入口以 Git mode `100755` 保存，clone 後可雙擊。
- 使用本輪已通過的驗證：Python 2273（既有略過 1）、前端 1978、Rust 133，以及 lint、格式、版本檢查、正式版 TLS UI 和快速啟動實測。此輪交付只補文件，未變更受測程式。
- 版本維持 0.5.0；不合併 main、不觸發正式發布，Mac 實際下載仍待測試。

## 2026-12-02 — 修正 Actions 的快速測試路徑比較

- 首次 push `6487ba1` 的 [test workflow](https://github.com/alianlbj23/kikitori/actions/runs/46855910082) 在 Windows／macOS 各有 8 個失敗，全部來自 `tests/test_quick_test.py`；Ubuntu Python、三平台引擎打包與 app workflow 均通過。
- 原因是測試暫存根目錄未 `resolve()`，但啟動器會解析實際路徑：macOS `/var` 對 `/private/var`、Windows `RUNNER~1` 對 `runneradmin`。除了命令字串比較，也讓模擬缺檔的路徑比對失效。
- 在工作區建立 junction 暫存別名，先重現相同的 8 個失敗，再將 fixture 根目錄改為解析後路徑；26 個相關測試全部通過。保留全部測試與斷言，沒有修改啟動器、下載邏輯或 CI。
- Ruff、212 檔格式與版本一致性通過；重現紀錄在 `build/ci-path-alias/red.log`／`green.log`，完整 Python 紀錄在 `python-full.log`。修正推送至同一測試分支，由既有 Actions 再驗證三平台。

## 2026-12-02 — 修正 Ollama 整體模型下載進度被忽略

- 使用者在 Mac 的 kikitori 模型頁看到 Qwen 下載一直是 0。對照官方 Ollama 原始碼，發現 tensor／transfer 路徑使用固定的 `sha256:model` 回報整體進度，原解析器只接受 64 位十六進位雜湊，會忽略所有數值；官方來源與固定 commit 記在 `docs/specs/hardware.md`。
- 先以本機 HTTP 的 NDJSON 回應重現：即使已下載 1 GB／4 GB，回呼仍是空的。修正只精確接受官方固定識別字，原有逐層加總、數值驗證、取消、逾時與成功條件不變。
- 新增三個測試，涵蓋整體進度與重複回報、到達 100% 後錯誤／斷線、非法識別字與數值。修正前有三個斷言失敗，修正後 Ollama 45 個測試通過。
- 完整 Python 2276 個通過（既有 POSIX 權限測試在 Windows 略過 1 個）；前端型別、1978 個測試與 build，Rust fmt／Clippy／133 個測試，Ruff、212 檔格式與 0.5.0 版本檢查也通過。紀錄在 `build/ollama-progress/`，另經 agent 唯讀審查確認修改範圍與官方互斥下載路徑。
- 目前證明的是官方回應格式的相容性缺陷；尚未取得 Mac 的 Ollama 版本與原始串流，更新後仍需實機確認。沒有修改版本、依賴、UI 或 CI。

## 2026-12-02 — Mac 實機（M1 8 GB）驗證與修正

- **口譯模式在 Mac 完全不能開始**：soundcard 的 CoreAudio 要求區塊 ≤ 512 frames，原本 20 ms（960）一開就 `TypeError`。macOS 改用 10 ms 區塊（`MACOS_BLOCK_SECONDS`），實機錄音正常。
- **麥克風權限**：新增 `capture/_macos_permission.py`（pyobjc-core 動態載入 AVFoundation，不加依賴）。被拒直接報 `microphone_permission_denied`；尚未詢問時等使用者回答 120 秒，按「不允許」或逾時也報權限錯誤。
- **停止不再卡住引擎**：`ThreadedSource.start()` 等開啟時可被 `stop()` 中斷；引擎把開啟中的來源記在 session，`session.stop` 不等鎖就先停它（本機與遠端路徑都是），以 idle 結束。獨立審查後再修兩點：ScreenCaptureKit 的 start／stop 同時執行時不會留下沒人停的串流（加鎖）；開啟還卡在系統呼叫時 `stop()` 不再 join 2 秒。
- **介面**：Mac 系統聲音來源名稱改依介面語言顯示（`device.macSystemAudio`，13 語）；越南語複數補 `one`，測試容許 CLDR 版本差異（Node ICU 79 有 `one`，WebKit 沒有）。
- **快速測試入口**：PATH 補 Homebrew keg-only 的 rustup、node@24。
- 實機驗證：系統聲音、麥克風、引擎端到端（影片翻譯與口譯各 3/3 句）、打包引擎、正式版 app 啟動、Ollama 下載進度、ASR 速度；細節見 `tasks/acceptance-report.md` 的「macOS 實機驗證」。
- 檢查：Python 2293（略過 3）、ruff、format、版本一致；tsc、vitest 1979、build；cargo fmt、clippy、test 133。尚未 commit。

## 2026-12-11 19:54 — 說話者標籤 v2 接進 app，發布 v0.8.0

**完成**
- 比較 8 個說話者向量模型（`experiments/speaker_eval/models.py`，EER 與各自掃門檻）：沒有一個達到採用條件，調參組最多 +1 個百分點，保留 CAM++。WeSpeaker 的 ONNX 缺 `feature_normalize_type`，sherpa-onnx 不做 CMN，改用產品的 fbank＋減平均才正常。
- 檢查點 B2（使用者確認）：只把 v2 的第一次標籤規則接進 app，不做事後修正、不改協定。
  - `SpeakerTracker` 預設常數改成調參組選出的值（margin 0、可信句長 3 秒），評測加 `v2-first`（`src/kikitori/speakers/tracker.py`、`experiments/speaker_eval/runner.py`）。
  - `VoiceLabeler` 改用 `SpeakerTracker.assign()`（`src/kikitori/speakers/labeler.py`）；`OnlineSpeakers` 只留給評測當 v1 基準。
- 報告組結果（乾淨＋BGM 10 dB）：正確率 0.774 → 0.789；三個條件 0.764 → 0.768；標錯 21.4% → 20.1%；沒標 3.2% → 6.5%；短句開人 0.77／場 → 0；自動模式多開人的場景 51% → 39%。規格的「3–6 人 +8 個百分點或 0.90」沒有達到（+1.2）。寫進 `experiments/speaker_eval/README.md`、規格「結果與範圍」、`docs/adr/0010-speaker-labels-first-label-only.md`；13 份 README 的說話者正確率改用新數字。
- 調查報告 `reports/多人說話者區分改善調查.md` 與 `research_notes/` 筆記 commit 進 repo。
- 發布 v0.8.0：`sync_version.py bump minor`、`docs/release-notes/v0.8.0.md`（涵蓋 #20–#24）；PR #24 squash 合併為 `35b3528`，Release v0.8.0 建立並標為 Latest；`feat/speaker-labels-v2` 分支已刪（本機與 GitHub）。

**指令與結果**
- `uv run python -m unittest discover -s tests` → 2523 通過（略過 17）
- `uv run ruff check` → 通過
- 真實 CAM++ 走 `load_labeler()`，報告組 426 句 → 與評測 `v2-first` 標籤完全一致
- `uv run python scripts/sync_version.py check` → 全部 0.8.0
- PR #24 CI（三平台 python／app／engine bundle／licenses）→ 通過
- 試建置 `[release-dry-run]`（run 48768610150）→ 三平台 build、assemble 通過，publish 依設計略過
- main 發布（run 48770493850）→ 全部成功；附件與 v0.7.1 同一組，`latest.json` 版本 0.8.0、7 個平台

**未完成 / 卡住**
- 尚未實機驗證：app 內說話者標籤（新的人要說 ≥ 1.5 秒才出現、短附和不標）；GX10 冷啟動時遠端連線不斷；`server.cmd`／`server.command` 雙擊啟動。
- 第一次跑全套測試時（CPU 被快取佔滿）有 3 個 error，重跑都沒重現，沒能確認是哪幾個測試。
- 評測只有合成場景，沒有真實連動錄音。

**下一步**
- 實機確認上面三項。
- 說話者標籤要再進步：錄真實連動當評測，或主播聲音註冊（enrollment），需另寫規格。

## 2026-12-13 18:28 — 修 GB10 記憶體暴增、遠端下載翻譯模型，發布 v0.9.0

**完成**
- GB10 開字幕後記憶體持續上升：Ollama 依 VRAM 自動給 256k context，`/v1` 不能設定。翻譯改走 Ollama 原生 `/api/chat`，`num_ctx` 固定 8192（`OLLAMA_NUM_CTX`），伺服器回 404/405 時退回 `/v1`（`src/kikitori/translate/client.py`、`src/kikitori/pipeline/factory.py`、`docs/adr/0011-ollama-native-api-fixed-context.md`）。PR #25 合併為 `948be15`。
- 從用戶端在運算主機下載翻譯模型（規格 `docs/specs/host-translation-download.md`）。PR #26 合併為 `640b317`：
  - 協定：`HostInfo.translation_catalog`、`host.pull_translation`、三個新 `host.error` 代碼（`src/kikitori/remote/protocol.py`、`manage.py`）。
  - 運算主機：`remote/capacity.py` 組清單與負荷，`remote/server.py` 處理請求，GUI 引擎（`engine/server.py`、`engine/remote_service.py`）與無介面主機（`remote/host.py`）都能下載。
  - Tauri：`remote_host_pull_translation`（`app/src-tauri/src/commands.rs`、`protocol.rs`）；順手修掉 `host_download.code` 在 Rust 被丟掉的既有問題。
  - 介面：模型頁列出未安裝的翻譯模型、下載按鈕與進度條、超出負荷先確認、伺服器不能下載時顯示原因（`app/src/lib/host-models.ts`、`remote.ts`、`api.ts`、`app/src/main/main.ts`、13 種語言）。
  - 獨立審查找到並修掉：偵測進行中被 `invalidate()` 時舊結果寫回快取（加世代計數）；TS 對缺少 `fit` 的處理與 Python／Rust 不同。
- 修掉不穩定測試 `KeepWarmTest`（真實時鐘比較微秒級差距，CI 偶發失敗），改成先閒置 50 ms（`tests/test_pipeline_factory.py`）。
- 發布 v0.9.0：`sync_version.py bump minor`、`docs/release-notes/v0.9.0.md`、13 份 README 版本連結；PR #27 合併為 `6accebf`，Release v0.9.0 為 Latest。

**指令與結果**
- 本機 Ollama 設成 256k 預設 context 實測 → 記憶體 14.29 GB → 3.36 GB
- `uv run python -m unittest discover -s tests` → 2573 通過（略過 17）
- `uv run ruff check` → 通過；`ruff format --check` 列出 4 個既有檔案（docs/learning、packaging），不是這次改的
- `npm run typecheck`、`npm test`（2021 通過）、`npm run build` → 通過
- `cargo fmt --check`、`cargo clippy --all-targets -- -D warnings`、`cargo test`（140 通過）→ 通過
- `KeepWarmTest` 本機連跑 20 次 → 全部通過
- PR #25 CI → `python (ubuntu-latest)` 一次失敗（`KeepWarmTest` 時序），重跑通過；PR #26、#27 CI → 全部通過
- main 發布（run 49089772265）→ 全部成功；10 個附件，`latest.json` 版本 0.9.0、7 個平台

**未完成 / 卡住**
- 尚未實機驗證：GB10 上 `ollama ps` 的 CONTEXT 是 8192、記憶體不再上升；Windows → GB10 下載翻譯模型（進度條、完成後出現在選單、GB10 畫面或終端機的訊息）。
- 主播聲音過濾評測（`feat/streamer-focus`，未 push）停在檢查點 A，等真實錄音。
- 本機分支 `fix/ollama-context-length`、`feat/host-translation-download`、`release/v0.9.0` 及 GitHub 上同名分支都還在，沒有刪。

**下一步**
- 實機確認上面兩項。
- 使用者提供真實直播錄音後，繼續主播聲音過濾的檢查點 A。

## 2026-12-14 17:55 — 修 HY-MT1.5 下載失敗、下載卡住逾時、翻譯模型加一行介紹

**完成**
- 確認 GX10 只是 kikitori server 重開（2026-12-13 18:29，v0.9.0），機器本身沒重開機，也不需要。
- HY-MT1.5 1.8B／7B 下載必定失敗（`pull model manifest: file does not exist`）：`hy-mt1.5-*` 不在 Ollama registry，開發機上的版本是當初手動從官方 GGUF 建的，本機與遠端都會失敗。預設組加 `OllamaBuild` 配方：先 pull 騰訊官方 GGUF（`hf.co/tencent/HY-MT1.5-1.8B-GGUF:Q8_0`、`-7B-GGUF:Q4_K_M`，sha256 與評測權重相同），`/api/create` 建出原名稱並套上實測範本與參數，再刪掉暫用的 hf.co 名稱（使用者原本就有則保留）（`src/kikitori/translate/presets.py`、`src/kikitori/hardware/ollama.py` 的 `install_model()`、`src/kikitori/engine/services.py`）。
- Ollama 下載卡住時介面停在 99%：Ollama 某段卡住會無限重試、仍每 60 ms 送同樣進度，閒置逾時不會觸發。改成下載量最大值 300 s 沒增加、也沒新階段就失敗；重新下載會接續（`hardware/ollama.py` 的 `stall_timeout`）。
- 每個內建翻譯模型加一行介紹（`tr.desc.<名稱>`，13 種語言，內容只取評測結論）：模型頁清單、運算主機可下載清單、組合表單與運算主機翻譯選單下方（`app/src/lib/models-page.ts` 的 `translationDescription()`、`host-models.ts`、`app/src/main/main.ts`、`app/index.html`、`app/src/styles/main.css`、`app/src/locales/*.ts`）。
- 規格：`docs/specs/translate.md`（HY-MT1.5 的下載、介面介紹）、`docs/specs/hardware.md`（`install_model`、卡住逾時）、`docs/specs/host-translation-download.md`（修正紀錄）。
- 以上在 branch `fix/hy-mt-download`，PR #29（3 個 commit）合併為 `ec5461f`。
- GX10 更新到 `ec5461f`（`git pull --ff-only`、`uv sync --locked --no-dev` 無套件變動），重開 kikitori server，`100.112.132.126:47100` 提供運算中。
- GX10：用 branch 的程式裝好 `hy-mt1.5-1.8b:latest`，模型 ID `ffc6393dd162` 與開發機手動建的相同；實際翻一句正常。暫存資料夾 `~/tmp/kikitori-hyfix` 已刪。

**指令與結果**
- Ollama registry 查詢 → `hy-mt1.5-1.8b`、`hy-mt1.5-7b` 404，其他 5 個預設組 200（Sakura 307 轉址）
- 本機 Ollama 0.40.22 實測 `/api/create`（from＋template＋parameters）200、`/api/show`／`/api/delete` 找不到回 404
- `install_model()` 對本機 Ollama 建 `kikitori-probe` → 範本與參數與原本相同，測完已刪
- GX10 安裝 1.8B → 第一次卡在 0.3 GB、重跑後卡在 1.90/1.91 GB 約 13 分鐘後完成（Ollama 的 `part N stalled; retrying`）；同一台 curl 抓 HF 約 40 MB/s
- `uv run python -m unittest discover -s tests` → 2609 通過（略過 17）
- `uv run ruff check` → 通過；`ruff format --check` 只剩既有的 `tests/test_remote_capacity.py`
- `npm run typecheck`、`npm test`（2024 通過）、`npm run build` → 通過
- PR #29 CI（最後一個 commit `b7768b5`）→ 20 項通過、6 項發布專用工作跳過；squash 合併

**未完成 / 卡住**
- 尚未實機驗證：從 Windows 在 GX10 下載 HY-MT1.5 7B（進度條、完成後出現在選單）。
- 介面上的介紹排版還沒實機看過（模型頁清單、組合表單、運算主機選單）。
- Sakura 的 HF repo 已改名為 `-v3.7`（舊網址 307），沒有驗證 Ollama 下載時會跟隨轉址。
- 主播聲音過濾評測（`feat/streamer-focus`）仍停在檢查點 A。

**下一步**
- 從 Windows 在 GX10 下載 HY-MT1.5 7B 確認。
- 實機看三處翻譯模型介紹的排版。
- 檢查 Sakura 在 Ollama 下載是否正常，不行就改預設組名稱。

## 2026-12-14 18:35 — 準備發布 v0.10.0，GX10 實測下載 HY-MT1.5 7B

**完成**
- PR #29（HY-MT1.5 下載、下載卡住逾時、翻譯模型介紹）合併為 `ec5461f`；PR #30（上一筆進度紀錄）合併為 `b4b42ca`。
- GX10 更新到 `ec5461f`，kikitori server 重開，`100.112.132.126:47100` 提供運算中。
- 發布分支 `release/v0.10.0`（本機，尚未 push）：`scripts/sync_version.py bump minor` → 0.10.0（pyproject、uv.lock、app 套件檔、Cargo、tauri.conf.json）；13 份 README 版本連結；英文發布說明 `docs/release-notes/v0.10.0.md`。commit `cd9d8a5`。
- 理由：有新功能（翻譯模型介紹）加兩個修正，升 minor。

**指令與結果**
- PR #29、#30 CI → 各 20 項通過、6 項發布專用工作跳過
- `uv run python -m unittest tests.test_release` → 74 通過
- `uv run python -m unittest discover -s tests` → 2609 通過（略過 17）
- `uv run ruff check` → 通過
- `npm run typecheck`、`npm test`（2024 通過）、`npm run build` → 通過
- `cargo fmt --check`、`cargo clippy --all-targets -- -D warnings`、`cargo test`（140 通過）→ 通過
- GX10 用新版程式下載 HY-MT1.5 7B（`DefaultTranslationModels().pull`，log 在 GX10 `/tmp/hymt7b.log`）→ 18:32 為 1.78/4.62 GB（38%），走走停停：Ollama 一直記錄 `part N stalled; retrying`，每段停頓都不到 5 分鐘且之後有增加，所以沒觸發新的逾時（符合設計）
- GX10 上 curl 16 條並行 range 抓同一個 HF 檔案 → 全部 206、合計約 68 MB/s，CDN 沒有擋並行下載；卡住比較像 Ollama 的下載程式

**未完成 / 卡住**
- 7B 還沒下載完；完成後要測一句翻譯並確認暫用的 hf.co 名稱已刪。
- v0.10.0 還沒 push、沒發布；發布後要更新 GX10 到 v0.10.0 並重開 server。
- Ollama 從 hf.co 下載在 GX10 上很慢（實際只用到一小部分頻寬），原因未查明。
- 介面上翻譯模型介紹的排版還沒實機看過；Sakura 的 HF repo 改名（307）未驗證。

**下一步**
- 7B 下載完 → 測翻譯 → push `release/v0.10.0`、開 PR、CI 通過後合併 → 確認 Release 與 `latest.json` → 更新 GX10。

## 2026-12-14 19:05 — HY-MT1.5 7B 在 GX10 下載成功，發布 v0.10.0，GX10 更新

**完成**
- GX10 用新版下載流程裝好 `hy-mt1.5-7b:latest`（18:14 開始、18:58 完成，約 44 分鐘）：模型 ID `9069cca2b3dd`，與開發機手動建的版本相同；暫用的 hf.co 名稱已刪。GX10 現在有 HY-MT1.5 1.8B 與 7B。
- 發布 PR #31（版號 0.10.0、發布說明、README 連結、上一筆進度紀錄）合併為 `c3914f5`，release workflow（run 49271445460）全部成功，Release v0.10.0 為 Latest。
- GX10 更新到 `c3914f5`（`uv sync` 把 kikitori 0.9.0 → 0.10.0），19:14 重開 kikitori server，`100.112.132.126:47100` 提供運算中。

**指令與結果**
- GX10 `/api/chat` 用 `hy-mt1.5-7b:latest` 翻「みんな、今日も配信に来てくれてありがとう！スパチャもありがとうね。」→「大家，感謝你們今天還來參加直播！也感謝斯帕查。」：模型正常。スパチャ 音譯成「斯帕查」是 HY-MT 7B 已知的弱點（`translate/glossary.py`），字幕裡由術語表處理；這次直接呼叫模型，沒經過術語表。
- 7B 下載過程：前 40 分鐘走走停停（Ollama 一直 `part N stalled; retrying`），最後約 1 分鐘抓完剩下的 1.6 GB；每次停頓都不到 5 分鐘且之後有增加，沒觸發新的逾時（符合設計）。
- PR #31 CI → 20 項通過、6 項發布專用工作跳過
- release workflow（run 49271445460）→ gate、三個平台的 build／Python 測試／engine bundle／app、licenses、assemble、publish 全部成功
- `gh release view v0.10.0` → 非 draft、非 prerelease，10 個附檔（exe、dmg、app.tar.gz、AppImage、deb、4 個 .sig、latest.json）；`releases/latest` 為 v0.10.0；`latest.json` 版本 0.10.0、7 個平台
- GX10 重開前確認 47100 沒有連線；重開後只有一組 19:14:05 啟動的 server 行程，`importlib.metadata` 版本 0.10.0

**未完成 / 卡住**
- Ollama 從 hf.co 下載在 GX10 上很慢、時快時慢，原因未查明（curl 16 條並行約 68 MB/s）。
- 介面上翻譯模型介紹的排版還沒實機看過；Sakura 的 HF repo 改名（307）未驗證。

**下一步**
- Windows 端更新到 v0.10.0（app 內更新或下載安裝檔）。
- 從 Windows 實機看翻譯模型介紹，並在運算主機的選單選用 HY-MT1.5 7B 跑一場字幕。

## 2026-12-15 00:50 — 翻譯 API 金鑰（系統鑰匙圈、主機選單）完成，準備發布 v0.11.0

**完成**
- 金鑰掃描（gitleaks：pre-commit／pre-push hook、Claude Code hook、CI `secrets` job）已在 PR #33 合併（`9ef852b`）。
- `feat/translation-api-key`：規格 `docs/specs/translation-api-key.md`；Python `config/secrets.py`（app 金鑰在記憶體、主機 `secrets.json` 0600、存起來的金鑰只送 https）；引擎 `secrets.set_translation_key`／`secrets.translation_key_status`；Rust `secrets.rs`（keyring 4.2.0，系統鑰匙圈，啟動引擎時以環境變數交出）與 `translation_key_*` 指令；DeepSeek 預設組關閉思考（`reasoning_effort="none"`）。
- 設定頁「翻譯服務」選單（本機 Ollama／DeepSeek／其他）與 API 金鑰欄（`app/src/lib/translation-service.ts`、`main.ts`、13 語系）。
- 主機選單新增「6) 設定翻譯服務」（`remote/host.py`；之後的編號往後移：監聽位址 7、重建身分 8、返回 9）。
- README（13 語系）與規格更新；版號 0.11.0、`docs/release-notes/v0.11.0.md`。

**指令與結果**
- `uv run python -m unittest discover -s tests` → 2658 通過（18 略過）
- `uv run ruff check` → 通過（`ruff format --check` 只列出本分支沒動的 `tests/test_remote_capacity.py`）
- app：`npm run typecheck`、`npm test`（2036 通過）、`npm run build` → 通過
- Rust：`cargo fmt --check`、`cargo clippy --all-targets -- -D warnings`、`cargo test`（146 通過、1 略過）→ 通過；略過的 `real_keychain_round_trip` 先前以 `--ignored` 在 Windows 認證管理員跑過
- 實機（`tauri dev`、正式引擎假模式、暫存設定資料夾、WebView2 CDP）：切換服務會寫入 `base_url`；空白與不合格金鑰顯示錯誤；儲存後只顯示結尾 4 碼、引擎有收到；刪除確認可按 Esc 取消；http 網址顯示不送金鑰；log 與設定檔都沒有金鑰內容；測試金鑰已從認證管理員刪除

**未完成 / 卡住**
- 還沒用真的 DeepSeek 金鑰測（要使用者自己設定）。
- GX10 的 `GODEBUG=http2client=0` 要 sudo 密碼，等使用者執行。

**下一步**
- push、開 PR、CI 通過後合併，確認 Release v0.11.0 與 `latest.json`，更新 GX10 並重開 kikitori server。
- 使用者新需求：模型與 Ollama 可以不放 C 槽（預設 C 槽、可選位置）→ 先寫規格。
- 之後再測 DeepSeek（API 與本機 MoE／蒸餾版比較，`exp/moe-deepseek-translation`）。

## 2026-12-15 03:30 — 下載位置（模型存放位置）完成：引擎、app 設定頁、主機選單、13 語系文件

**完成**
- 任務 8：設定頁「下載位置」（`app/index.html`、`app/src/main/main.ts`、`app/src/lib/storage.ts` 的 `storageControls`／`storageFailureReason`、CSS）、13 語系 77 條字串、開始／關閉／模型頁在搬移中的處理、Ollama 官方說明兩個 opener 網址（cfce40b、1a04763）
- 任務 9：`src/kikitori/remote/host_storage.py`，主機選單「9) 變更模型存放位置」（返回改 0）、主機打開時收拾中斷的搬移、大小 1000 進位與 app 一致（a210482、ea781f7）
- 任務 10：13 份 README「下載位置」與主機選單第 9 項，順手修正 README 監聽位址的舊編號（6→7）；NSIS 預設範本已有選安裝資料夾頁，不改打包設定（7ce1476）

**指令與結果**
- `uv run python -m unittest discover -s tests` → 2770 OK（18 skipped）；`uv run ruff check` → 通過
- `npm run typecheck`／`npm test`（2066）／`npm run build`、`cargo fmt --check`／`cargo clippy --all-targets -- -D warnings`／`cargo test`（153）→ 全部通過
- 檢查點 B（release 版 app＋真的引擎，scratchpad `ui-audit/storage_ckb.mjs`）→ 32/32；搬完開始一場字幕（`storage_session.mjs`）→ 通過
- `kikitori host` 實跑（stdin）把 814 MB 模型搬到另一個資料夾 → 通過

**未完成 / 卡住**
- 任務 8 commit 時沒跑 Python 測試，`test_release` 的 opener 網址清單因此失敗了一個 commit，已在 1a04763 修正
- 系統選資料夾對話框只能自動驗證「打開、取消」；在對話框裡實際選一個資料夾要實機手動確認
- `ruff format --check` 指出 `tests/test_remote_capacity.py`（PR #26 帶進來）格式不符，與本功能無關，沒改
- 分支 `feat/model-storage-location` 尚未 push

**下一步**
- 使用者同意後 push 並開 PR（PR 內文草稿：scratchpad `pr-storage.md`，含下一版 release notes 草稿）
- 另開分支做「即時翻譯與完整翻譯用不同模型時提醒消耗較大」

## 2026-12-15 02:50 — 即時／完整翻譯用不同模型時提醒消耗比較大（`feat/translation-pair-warning`）

**完成**
- 引擎 `translation_models_differ`（`src/kikitori/hardware/recommend.py`、`messages.py`）：帶出兩個模型名稱，說明消耗比較大（Ollama 兩個都載入，或每次切換 1.5–18 秒）；只在本機翻譯伺服器（`is_local`）時提醒，雲端服務不提醒。VRAM 估算改成兩個不同模型相加（原本取較大者）。
- 13 種語言的 `engine.translation_models_differ` 改寫；`app/src/lib/testdata/engine-message-codes.json` 重新產生；`combo-check.ts` 把這則提醒放在「完整翻譯」欄位下。
- 運算主機：app 模型頁 `translationPairWarning`（`app/src/lib/host-models.ts`，主機回報 Ollama 時）顯示在翻譯選單下；`kikitori host` 選完翻譯模型時印出中文提醒（`src/kikitori/remote/host.py`）。
- 規格 `docs/specs/hardware.md` 的 VRAM 說明與訊息表更新。
- commit：c0472ae、a77cef7（先寫測試確認失敗再實作：Python 2 個、`messageField` 1 個、`translationPairWarning` 5 個、主機選單 1 個）。

**指令與結果**
- `uv run python -m unittest discover -s tests` → 2664 OK（18 skipped）
- `uv run ruff check` → 通過
- `npm run typecheck`／`npm test`（2042 passed）／`npm run build` → 通過
- `cargo fmt --check`、`cargo clippy --all-targets -- -D warnings`、`cargo test`（146 passed）→ 通過

**未完成 / 卡住**
- 沒有在真的 app 畫面上看過提醒（邏輯與位置有單元測試）；需手動確認：本機 Ollama、設定頁把即時與完整翻譯選成不同模型 → 「完整翻譯」下出現提醒；連運算主機時模型頁翻譯選單下出現同一句。
- `feat/model-storage-location` 與本 branch 都還沒 push。

**下一步**
- 經使用者同意後 push 兩個 branch、開 PR。

## 2026-12-15 — 修 Windows CI 配對測試偶發崩潰：同一條 TLS 連線一次只給一條執行緒用（`fix/serialized-tls`）

**完成**
- 從 #36 第一次 CI 的 Windows log 找到崩潰當下的執行緒：配對伺服器的讀取執行緒在 `SSL_read`，同一條連線的處理執行緒在 `SSL_write` 送關閉訊框，另一條在關監聽 socket → access violation。CPython 與 OpenSSL 都不支援同一個 SSLSocket 被兩條執行緒同時使用，而 websockets 同步 API 就是這樣設計的。
- `src/kikitori/remote/sockets.py`：新增 `SerializedTLSSocket`（非阻塞、每次 OpenSSL 呼叫在同一把鎖裡、鎖外 `select` 等待、逾時語意同 socket）、`peer_certificate()`；`SafeServerConnection`／`SafeClientConnection` 在讀取執行緒啟動前換上它（主埠、配對埠、兩台電腦都涵蓋）；`shutdown_socket` 接受包裝。
- `client.py` `_check_server_identity`、`server.py` `_peer_spki` 改用 `peer_certificate()`。
- 測試：新增 `tests/test_remote_sockets.py`（11 個）；探針記錄 `SSLSocket.read`／`send` 是否被兩條執行緒同時進入，修正前連跑 5 次都失敗、修正後通過。`test_remote_pair_net`、`test_remote_server` 的 session ticket 測試改成確認連線是 `SerializedTLSSocket`。
- 規格 `docs/specs/remote-compute.md` 新增「同一條 TLS 連線的讀與寫」一節。
- commit：455ba45、規格一筆。

**指令與結果**
- 本機重現：stress 腳本 20×300 回合、24 個平行程序×500 回合，都沒崩潰（重現失敗兩次，依規則停止，改用探針測試）。
- 包裝後同一個 stress 腳本 24 個平行程序×500 回合 → 全部正常結束。
- 效能（loopback）：大量傳輸約 760 MB/s（原本約 700）；64 位元組來回約 105 µs（原本約 70 µs）。
- remote 相關測試 4 個程序平行跑 20 輪：socket／配對／主埠／用戶端測試都沒有失敗；失敗全是 `test_engine_remote_methods`（與一次 `test_remote_host`）的 `remote_port_in_use`，是平行跑時固定埠互搶。
- `uv run python -m unittest discover -s tests` → 2788 OK（18 skipped）；`uv run ruff check` → 通過
- app：typecheck、`npm test`（2072 passed）、build 通過；Rust：fmt、clippy、`cargo test`（153 passed）通過

**未完成 / 卡住**
- 本機重現不出崩潰，最終確認要靠 CI 多跑幾次。
- 另一個偶發失敗來源（沒修）：測試的 `free_port_pair()` 用作業系統的臨時埠範圍，檢查完到真的使用之間可能被別的連線占走；#35 第一次 CI 的 `[Errno 13]`（埠 64140）就是這類。只有一次 CI 證據。

**下一步**
- 經使用者同意後 push、開 PR，CI 重跑數次確認。
- 視情況另修測試的選埠方式（改用臨時埠範圍以外的埠）。
