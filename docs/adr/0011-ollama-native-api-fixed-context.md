# ADR-0011：本機翻譯走 Ollama 原生 `/api/chat`，固定 context 長度 8192

## 狀態

已採用（Accepted）。程式：`translate/client.py`（`TranslatorConfig.api`、`num_ctx`）、
`pipeline/factory.py`（`OLLAMA_NUM_CTX`、`_server_options()`）。

## 日期

2026-12-12

## 背景

使用者回報：用 GB10（128 GB 統一記憶體）當運算主機時，開始字幕後記憶體暴增。

- Ollama 在請求沒有指定 context 長度時依顯示記憶體決定：< 24 GiB 給 4k、24–48 GiB 給 32k、≥ 48 GiB 給 256k
  （Ollama 文件 *Context length*）。KV cache 依 context 長度配置。
- kikitori 的翻譯走 OpenAI 相容的 `/v1/chat/completions`，而這個端點**不能設定 context 長度**
  （Ollama 文件 *OpenAI compatibility*；本機 0.40.22 實測 `options.num_ctx` 與頂層 `num_ctx` 都被忽略）。
- 本機實測 `qwen3.5:4b` 的大小：4k 3.1 GB、32k 4.2 GB、256k 14.3 GB。另開一個預設 256k 的 Ollama 模擬 GB10，
  `/v1` 請求確實載入 256k、14.29 GB。即時與完整翻譯用不同模型時各佔一份。
- 先用原生 API 指定 context 載入、之後再送 `/v1` 也不行：`/v1` 請求的參數不同，Ollama 會把模型重新載入成預設值（實測）。

## 決策

1. 翻譯伺服器在本機（loopback，與送 `keep_alive` 的條件相同）時，翻譯器用 Ollama 原生的 `/api/chat`，
   每個請求帶 `options.num_ctx = 8192`：即時、完整、預熱、保溫全部一樣，Ollama 才不會因為參數不同而重新載入。
2. 8192 的依據：用 `qwen3.5:4b` 實測 `prompt_eval_count`。
   - 一般請求 272 token；偏長的真實請求 1317；術語塞滿 8 條最長詞條 2544。
   - 再加上回應上限 256 token，仍有一倍以上的餘裕。12 GB 顯示卡一直用 4k，也沒有出過問題。
   - 理論上限（原文 2000 字的 ASR 失控）約 13.7k，那種請求本來就是錯的，被截斷可以接受。
3. 原生端點回 404／405（本機的服務不是 Ollama，例如 LM Studio）時，同一個請求改送 `/v1`；`/v1` 成功才記住。
   Ollama 對沒安裝的模型也回 404，這時 `/v1` 也失敗，就不記住。
4. 遠端（非 loopback）的翻譯服務照舊只用 `/v1`：可能是付費 API，不送 Ollama 的欄位。

## 考慮過的替代方案

- **請使用者在運算主機設 `OLLAMA_CONTEXT_LENGTH`**：要改系統服務設定，也會影響那台所有用 Ollama 的程式；
  每台大記憶體主機都要記得設，新使用者一定會踩到。
- **用 Modelfile 建 `num_ctx` 固定的衍生模型**：會在使用者的模型清單多出 kikitori 專用的模型，下載、刪除、
  授權顯示都要另外處理。
- **只在預熱時用原生 API 指定 context**：之後的 `/v1` 請求會讓 Ollama 重新載入成預設值，沒有用。

## 後果

- GB10 這類 ≥ 48 GiB 的主機（包括大記憶體的 Mac）上，翻譯模型的記憶體回到和 12 GB 顯示卡相同的量級（`qwen3.5:4b` 約 3.4 GB）。
- 24 GiB 以下的主機原本就是 4k，改成 8192 只多一點（`qwen3.5:4b` 多約 0.2 GB）。
- 翻譯 client 多一條原生路徑（NDJSON 串流、`think`、`options`），兩條路徑都要測。
- 本機的服務不是 Ollama 時，每個翻譯器第一次請求多一趟 404；之後就記住了。
