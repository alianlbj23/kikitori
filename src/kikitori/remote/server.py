"""遠端運算的運算主機（B）：接受一台已配對的電腦，把它送來的音訊交給現有的 `Pipeline`。

位於 remote 模組的伺服器層（docs/specs/remote-compute.md「架構」「安全」）。資安設定逐項對應
`research_notes/kikitori 遠端運算架構/security_advisories_threat_model.md`：

- **雙向 TLS 1.3**：只有信任清單上的電腦（完整憑證當信任錨）能完成握手；握手後再比對 SPKI，
  移除配對的電腦就算還有舊連線也立刻失效。
- **只收私有網段**（區網、Tailscale）：其他來源在 HTTP 升級前就回 403。
- **只接受沒有 `Origin` 的連線**（瀏覽器一定會帶 → 跨站 WebSocket 劫持被擋）、關閉壓縮
  （壓縮炸彈）、不送版本標頭、訊息大小上限、握手與閒置逾時。
- **只認得 `remote.protocol` 的幾種訊息**：不沿用 stdio 引擎的指令表（那裡有下載、刪除模型與改設定）。
- **一對多**（docs/specs/remote-compute.md「一對多」、ADR 0008）：最多 `compute.max_clients`
  台電腦同時使用（斷線後保留中的也算），共用**一組**辨識模型（第一場載入、之後的場次以
  `with_options()` 換成自己的語言，最後一場結束才放回模型池）；每場自己的 VAD、翻譯器等各一份。
  與 B 自己的字幕 session 仍共用同一個「GPU 使用權」（`acquire_gpu`，本機與遠端二選一）。
  每台電腦（SPKI）最多一條連線、一場 session；同一台的新連線取代舊連線：Wi-Fi 斷線通常沒有
  FIN／RST，不取代的話 A 重連時會被自己還沒逾時的舊連線擋成 `busy`（設計審查第 1 點）。
- **先握手、後佔 GPU**（docs/specs/compute-capacity.md「三」）：`hello {intent: probe}` 只回
  `welcome`（含這台的能力 `host`，見 `remote.capacity`）就關閉，不佔 GPU、忙碌時也回答。
- **A 管理這台的模型**（compute-capacity「七」）：`hello {intent: manage}` 之後只處理一則
  `host.set_models`／`host.download`／`host.pull_translation` 就關閉，同樣不佔 GPU。這裡只檢查
  registry、已下載、翻譯模型已安裝、要下載的翻譯模型在內建清單（docs/specs/host-translation-download.md）（不看 `fit`：超出負荷由 A 的介面警告，使用者執意要選仍然可以），實際寫設定
  與下載交給宿主（`remote.manage.HostManager`）；下載是這台自己的，A 斷線不中斷。
- 每場用的一律是這台設定裡的模型；`session_models()` 記下實際載入的（場中被 A 改了設定
  也一樣），`peers()`／`current_load()` 給這台的畫面顯示「正在替哪些電腦處理」與整台的負荷
  （compute-capacity「八」，只有句數、不含字幕內容）。別台在用時不接受 `host.set_models`。
- **送出只經過 `Link`**（單一寫入執行緒、有上限的佇列、看門狗）：pipeline 的 worker 執行緒
  與 metrics 不直接碰網路，連線卡住時不會把 pipeline 一起卡死（設計審查第 2 點）。
- **log 不記**音訊與字幕內容。
"""

import logging
import ssl
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any, Literal

from websockets.exceptions import ConnectionClosed
from websockets.http11 import Request, Response
from websockets.sync.server import Server, ServerConnection, serve

from kikitori.asr.registry import MODELS
from kikitori.config import Settings
from kikitori.engine.events import (
    MetricsReporter,
    SpeedRecorder,
    gpu_sampler_for,
    metrics_event,
    speed_recorder_for,
    subtitle_event,
)
from kikitori.hardware.speed import SpeedStore
from kikitori.pipeline import Pipeline, PipelineState, SubtitleUpdate
from kikitori.pipeline.factory import (
    SharedAsr,
    SharedComponentBuilder,
    pipeline_config,
)
from kikitori.pipeline.types import Mode, PipelineComponents, release_components
from kikitori.remote import protocol as rp
from kikitori.remote.capacity import HostCapacitySource, default_downloaded
from kikitori.remote.identity import Identity, spki_sha256_der
from kikitori.remote.link import Link
from kikitori.remote.manage import (
    DOWNLOAD_START_DETAIL,
    LIST_MODELS_DETAIL,
    SETTINGS_SAVE_DETAIL,
    HostManageError,
    HostManager,
    ProgressFn,
    ProgressRelay,
)
from kikitori.remote.network import is_allowed_source
from kikitori.remote.pairing import TrustStore
from kikitori.remote.sockets import SafeServerConnection
from kikitori.remote.source import PushSource, PushSourceOverflow
from kikitori.translate.presets import PRESETS, normalize_model_name

logger = logging.getLogger(__name__)

PATH = rp.PATH
HANDSHAKE_TIMEOUT = 5.0
HELLO_TIMEOUT = 10.0
IDLE_TIMEOUT = 10.0
"""A 每 3 秒送心跳、執行中持續送音訊；這麼久沒有任何訊息就斷開（斷線、慢速連線攻擊、當掉的客戶端）。

與 A 判定斷線的時間相同（規格「斷線重連」）。
"""
SEND_QUEUE = 256
"""B → A 待送訊息上限（字幕、狀態、metrics、ack）；滿了表示 A 收不動或連線已斷。"""
TAKEOVER_TIMEOUT = 10.0
"""同一台電腦重連時，最多等舊連線收拾（停止 pipeline、釋放模型）多久。"""
MAX_PENDING_SAMPLES = 30 * rp.SAMPLE_RATE
"""B 還沒處理的音訊上限。載入中超過時丟掉最舊的（冷啟動可能更久），執行中超過則 session 失敗。"""
SKIP_MESSAGE = (
    "this computer is still loading its models; "
    "only the last {secs} s of audio from before it was ready will be subtitled"
)
"""載入中丟掉開頭音訊時給 A 的 `log`（A 的使用者才知道開頭為什麼沒有字幕）。"""
ACK_EVERY_SAMPLES = rp.SAMPLE_RATE
STOP_TIMEOUT = 5.0
RETAIN_SECS = 45.0
"""斷線後保留 session 多久（從最後收到訊息起算）：必須比 A 放棄重連的 30 秒長（規格「斷線重連」）。"""
MAX_REPLAY = 64
"""續接時最多補送幾則完整字幕。"""
PROGRESS_SECS = 1.0
"""`host.download_progress` 的間隔：進度沒變也送，A 才分得出「還在下載」與「斷線」。"""
GROUP_POLL_SECS = 0.1
"""等共用模型載入時多久看一次「這場是不是已被停止」（停止後要立刻回 idle）。"""
BUSY_REASON = "this computer is busy (it is running subtitles itself)"
FULL_REASON = "this computer is serving as many computers as it allows"
"""已達 `compute.max_clients` 時給 A 的 `busy` 原因（docs/specs/remote-compute.md「一對多」）。"""
OTHERS_USING_DETAIL = "other computers are using this computer's models"
"""別台在用時拒絕 `host.set_models` 的 `settings_error` 說明（不新增錯誤碼：v0.5 的 A 會把
不認得的 code 當成協定錯誤）。"""

PeerState = Literal["connected", "waiting_resume"]


def server_ssl_context(identity: Identity, trust: TrustStore) -> ssl.SSLContext:
    """TLS 1.3、出示自己的憑證、**一定要**用戶端出示信任清單上的憑證。

    信任清單是空的時候不載入任何信任錨：所有握手都失敗（還沒配對過任何電腦）。
    """
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    # 不送 TLS 1.3 session ticket：它在握手之後才送，A 的讀取執行緒處理 ticket 時另一條執行緒
    # 正在送第一則訊息，同一個 OpenSSL SSL 物件被兩條執行緒同時使用（負載高時訊息消失、甚至
    # segfault，2026-11-20 實測）。A 每次都完整握手，本來就不續用 session。
    context.num_tickets = 0
    context.load_cert_chain(identity.cert_path, identity.key_path)
    context.verify_mode = ssl.CERT_REQUIRED
    trusted = trust.trusted_pem()
    if trusted:
        context.load_verify_locations(cadata=trusted)
    return context


class _Session:
    """一場遠端字幕：B 的 pipeline、聲音來源與 metrics，以及目前接著的連線（可以換）。

    屬於 `RemoteServer`，不屬於某一條連線（設計審查第 3 點）：連線斷了 session 照樣跑、保留
    `RETAIN_SECS` 秒，同一台電腦重連後以 `session.resume` 接回。送出一律經 `send*()`：沒有
    接著的連線時丟掉（即時字幕、metrics 斷線期間沒有意義），但完整字幕與結束狀態另外留著，
    續接時補送。
    """

    def __init__(
        self,
        session_id: int,
        mode: Mode,
        owner: bytes,
    ) -> None:
        self.id = session_id
        self.mode = mode
        self.owner = owner
        self.models: tuple[str, str] | None = None
        """這一場用的（即時, 完整）ASR 模型（給「使用中」判斷）：加入共用模型時設定。場中
        A 可能改了 B 的設定，但這場仍用共用的那組。"""
        self.group: _AsrGroup | None = None
        """這場加入的共用辨識模型；離開時清掉（受 `RemoteServer._lock` 保護）。"""
        self.overlapped = False
        """這場曾和別的 session 同時跑過（受 `RemoteServer._lock` 保護）：共用模型時的速度
        比較慢，不記進這台的實測速度（docs/specs/remote-compute.md「一對多」第 6 點）。"""
        self.final_busy: float | None = None
        """最近一則 metrics 裡這場自己的 `final_busy`（彙總整台的負荷用；受 `RemoteServer._lock`
        保護）。"""
        self.started_at_ms = int(time.time() * 1000)
        """開始的時間（Unix 毫秒；B 的畫面顯示處理了多久）。"""
        self.sentences = 0
        """這場送出的完整字幕句數（只計數，B 的畫面不顯示 A 的字幕內容）；受 `_out_lock` 保護。"""
        self.gpu: dict[str, Any] | None = None
        """最近一則 metrics 的 GPU 使用量（B 的畫面用，不另外跑 nvidia-smi）。"""
        self.source = PushSource(MAX_PENDING_SAMPLES)
        self.cancelled = threading.Event()
        self.pipeline: Pipeline | None = None
        self.components: PipelineComponents | None = None
        self.metrics: MetricsReporter | None = None
        self.speed: SpeedRecorder | None = None
        """B 這台的被動速度校正（hardware.md「速度校正」）；釋放時存檔。"""
        self.next_seq = 0
        self.audio_ended = False
        self.skip_reported = False
        """已告訴 A 載入中丟掉了開頭的音訊（只說一次；只在連線執行緒上讀寫）。"""
        self.acked = 0
        self.ended = threading.Event()
        self.lock = threading.Lock()
        """保護 pipeline 的建立、啟動與停止、元件的釋放（載入執行緒與連線執行緒）。"""
        self.last_rx = time.monotonic()
        """最後一次收到 A 的訊息（保留時間從這裡起算）。"""
        self.retain: threading.Timer | None = None
        self._out_lock = threading.Lock()
        self._out: Link | None = None
        self._finals: deque[tuple[int, str]] = deque(maxlen=MAX_REPLAY)
        self._state = "loading"
        self._final_status: str | None = None

    @property
    def attached(self) -> bool:
        """目前有連線接著。"""
        with self._out_lock:
            return self._out is not None

    def attach(self, link: Link) -> None:
        """第一條連線：之後的訊息送到 `link`；音訊序號從 0 開始。"""
        with self._out_lock:
            self._out = link
            self.next_seq = 0

    def detach(self, link: Link) -> bool:
        """`link` 斷了：之後的即時訊息丟掉。回傳 `link` 是否就是接著的那一條。"""
        with self._out_lock:
            if self._out is not link:
                return False
            self._out = None
            return True

    def resume(self, link: Link, last_final_id: int) -> None:
        """重連：接上 `link`，送 `resumed`、補送 A 沒收到的完整字幕與結束狀態。

        全部在同一把鎖內放進佇列：補送的訊息不會和新的字幕交錯。
        """
        with self._out_lock:
            self._out = link
            self.next_seq = 0  # 每條連線的音訊序號從 0 開始；時間軸靠 start_sample
            link.send(rp.resumed(self.id, self.source.received_samples, self._state))
            for utterance_id, text in self._finals:
                if utterance_id > last_final_id:
                    link.send(text)
            if self._final_status is not None:
                link.send(self._final_status)

    def send(self, text: str) -> None:
        """即時訊息（即時字幕、metrics、ack、log）：沒有連線時丟掉。"""
        with self._out_lock:
            out = self._out
        if out is not None:
            out.send(text)

    def send_subtitle(self, update: SubtitleUpdate) -> None:
        """字幕；完整字幕另外留在環狀緩衝（斷線前剛送出的那幾則可能沒到）。

        pipeline 的樣本位置從它讀到的第一個樣本起算；載入中丟掉的開頭加回去，A 看到的仍是
        自己的時間軸。
        """
        skipped = self.source.dropped_samples
        if skipped:
            update = replace(
                update,
                start_sample=update.start_sample + skipped,
                end_sample=update.end_sample + skipped,
            )
        text = rp.event("subtitle", subtitle_event(update, self.id))
        with self._out_lock:
            if update.is_final:
                self._finals.append((update.utterance_id, text))
                # 原文與譯文都是空的完整結果是「清掉即時字幕」，不是一句
                if update.original or update.translation:
                    self.sentences += 1
            out = self._out
        if out is not None:
            out.send(text)

    def info(self) -> dict[str, Any]:
        """`{started_at_ms, sentences, mode}`（serving 事件每台電腦的 `session`）。"""
        with self._out_lock:
            sentences = self.sentences
        return {
            "started_at_ms": self.started_at_ms,
            "sentences": sentences,
            "mode": self.mode,
        }

    def send_metrics(self, name: str, data: Mapping[str, Any]) -> None:
        """metrics（即時訊息）；順便記下 GPU 使用量給這台的畫面。"""
        self.gpu = data.get("gpu")
        self.send(rp.event(name, dict(data)))

    def send_status(
        self,
        state: str,
        detail: str | None,
        code: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> None:
        """狀態；結束狀態（idle／error）留著，斷線期間結束的話續接時補送。"""
        text = rp.status(state, detail, code, data)
        with self._out_lock:
            self._state = state
            if state in ("idle", "error"):
                self._final_status = text
            out = self._out
        if out is not None:
            out.send(text)


class _AsrGroup:
    """一組共用的辨識模型與正在用（或等它載入）的 session（ADR 0008）。

    同一時間最多一組（`RemoteServer._group`）。第一場開始時建立並由那場的載入執行緒載入；
    之後開始的場次加入同一組，載入中就等同一次載入。所有欄位受 `RemoteServer._lock` 保護，
    `ready` 設定之後 `shared`／`error` 不再改變。
    """

    def __init__(self, models: tuple[str, str]) -> None:
        self.models = models
        self.users: dict[int, _Session] = {}
        """加入這組的 session（以 session 編號為鍵）；最後一個離開時關閉共用模型。"""
        self.ready = threading.Event()
        """載入結束（成功或失敗）。"""
        self.shared: SharedAsr | None = None
        self.error: tuple[str, str] | None = None
        """載入失敗時的 `(code, detail)`：等著的每一場都收到同一個 `status error`。"""
        self.cancelled = threading.Event()
        """載入中所有等著的 session 都停止了：ASR 載入完不預熱（載入本身不能中斷）。"""
        self.retired = False
        """這組已經決定收掉（失敗、被放棄或最後一場離開）；受 `RemoteServer._lock` 保護，
        確保只收一次。"""


@dataclass(frozen=True)
class ServingPeer:
    """正在使用這台電腦的一台電腦（連線中，或斷線後 session 保留中）。

    Attributes:
        spki: 對方憑證的 SPKI SHA-256。
        state: `"connected"`（有連線）或 `"waiting_resume"`（斷線，session 等續接）。
        session: 這台電腦這一場的 `{started_at_ms, sentences, mode}`；還沒開始時 None。
    """

    spki: bytes
    state: PeerState
    session: dict[str, Any] | None


class RemoteServer:
    """一對多的遠端運算伺服器（ADR 0008）。`start()` 在背景執行緒接受連線，`stop()` 關閉。"""

    def __init__(
        self,
        *,
        identity: Identity,
        trust: TrustStore,
        settings: Callable[[], Settings],
        components: SharedComponentBuilder,
        acquire_gpu: Callable[[], bool],
        release_gpu: Callable[[], None],
        host: str,
        port: int,
        app_version: str,
        metrics_interval: float = 1.0,
        retain_secs: float = RETAIN_SECS,
        on_change: Callable[[], None] | None = None,
        capacity: HostCapacitySource | None = None,
        manager: HostManager | None = None,
        progress_interval: float = PROGRESS_SECS,
        speed: SpeedStore | None = None,
    ) -> None:
        """
        Args:
            identity: B 自己的憑證。
            trust: 已配對的電腦。
            settings: 讀取 B 目前的設定（模型組合、翻譯伺服器、`compute.max_clients` 用 B 的）。
            components: 載入共用的辨識模型、從它建每一場的元件
                （`pipeline.factory.SharedSessionComponents`）。
            acquire_gpu: 取得 GPU 使用權（B 自己在跑字幕時回 False）。第一台電腦連上時呼叫一次，
                最後一台離開後才 `release_gpu`。
            release_gpu: 歸還 GPU 使用權。
            host: 監聽位址（例如 Tailscale IP；來源仍會檢查）。
            port: 監聽埠；0 表示由系統挑（測試用）。
            app_version: 握手時告訴 A 的版本。
            metrics_interval: metrics 的間隔（秒）。
            retain_secs: 斷線後保留 session 多久（從最後收到訊息起算；測試用較短的值）。
            on_change: 連線中的電腦或它們的狀態改變時呼叫（有電腦連上、斷線、等待續接、
                離開、一場開始或結束）；給介面更新「目前連線中的電腦」。在連線執行緒上呼叫，
                不能阻塞。
            capacity: B 的能力（`welcome.host`）、已下載的模型與已安裝的翻譯模型（檢查 A 要改的
                模型）；通常是 `remote.capacity.HostCapacity`。None 時 `host` 為 null、已下載的
                模型直接查這台電腦的模型快取、翻譯模型一律當作沒安裝。
            manager: 套用 A 要改的模型、開始下載（`hello intent manage`）；None 時這類請求一律
                回 `settings_error`。
            progress_interval: 轉送下載進度的間隔（秒；測試用較短的值）。
            speed: B 的實測速度（替別台跑的每一場也記下來；`HostInfo.models[*].speed`）；
                None 時不記。和別場同時跑過的場次不記。
        """
        self._speed = speed
        self._capacity = capacity
        self._manager = manager
        self._progress_interval = progress_interval
        self._identity = identity
        self._trust = trust
        self._settings = settings
        self._components = components
        self._acquire_gpu = acquire_gpu
        self._release_gpu = release_gpu
        self._host = host
        self._port = port
        self._app_version = app_version
        self._metrics_interval = metrics_interval
        self._retain_secs = retain_secs
        self._on_change = on_change
        self._server: Server | None = None
        self._thread: threading.Thread | None = None
        self._ssl_context: ssl.SSLContext | None = None
        self._next_session_id = 1
        self._lock = threading.Lock()
        # 以下受 _lock 保護。每台電腦（SPKI）最多一條連線、一場 session；連線還在、或 session
        # 還在等續接的電腦都算「正在使用」（佔 `max_clients` 的名額）。GPU 使用權在第一台
        # 開始使用時取得、最後一台離開後才歸還（本機與遠端仍是二選一）。
        self._conns: dict[bytes, tuple[Link, threading.Event]] = {}
        """目前的連線：SPKI →（Link, 收拾完成的事件）。"""
        self._sessions: dict[bytes, _Session] = {}
        """每台電腦的那一場（含斷線後保留中的）。"""
        self._gpu_held = False
        self._group: _AsrGroup | None = None
        """目前的共用辨識模型（載入中或已載入）；最後一場離開後清掉。"""
        self._closing_groups = 0
        """已經收掉、但模型還沒關完的組數：關完之前不歸還 GPU 使用權（模型還在顯示卡上）。"""
        self._closing = False

    @property
    def port(self) -> int:
        """實際監聽的埠（`start()` 之後）。"""
        if self._server is None:
            raise RuntimeError("the server is not running")
        return int(self._server.socket.getsockname()[1])

    def start(self) -> None:
        """開始監聽（背景執行緒）。

        Raises:
            OSError: 埠被佔用或無法監聽。
        """
        # 留著同一個 context：配對新電腦後 `trust_changed()` 把它加進去（接受的連線都用它握手）
        self._ssl_context = server_ssl_context(self._identity, self._trust)
        self._closing = False
        self._server = serve(
            self._handle,
            self._host,
            self._port,
            ssl=self._ssl_context,
            # None：只接受沒有 Origin 標頭的請求（瀏覽器發起的連線一定帶 Origin）
            origins=[None],
            compression=None,
            server_header=None,
            process_request=self._process_request,
            open_timeout=HANDSHAKE_TIMEOUT,
            # 心跳由應用層的 ping／pong 處理（順便量來回時間）
            ping_interval=None,
            close_timeout=2.0,
            max_size=rp.MAX_TEXT_BYTES,
            max_queue=64,
            # 關閉前先等讀取執行緒結束（見 remote.sockets：Windows 的 handle 重用）
            create_connection=SafeServerConnection,
        )
        self._thread = threading.Thread(
            target=self._server.serve_forever, name="remote-server", daemon=True
        )
        self._thread.start()
        logger.info("remote compute server listening on %s:%d", self._host, self.port)

    def stop(self) -> None:
        """停止接受連線、關閉現有連線並結束所有 session（包括等待續接的）。可重複呼叫。"""
        with self._lock:
            self._closing = True  # 關閉造成的斷線不保留 session
        server, self._server = self._server, None
        if server is not None:
            server.shutdown()
        if self._thread is not None:
            self._thread.join(5.0)
            self._thread = None
        self._drop_retained(None)

    def trust_changed(self) -> None:
        """信任清單改了（配對或移除）：新配對的電腦立刻能連，被移除的電腦立刻斷線。

        OpenSSL 的信任錨只能增加不能移除，所以移除靠握手後的 SPKI 比對（`_peer_spki`）：
        被移除的電腦即使還能完成 TLS 握手，也在交換任何應用層訊息之前被斷開。它等待續接的
        session 也一併結束；其他電腦不受影響。
        """
        context = self._ssl_context
        trusted = self._trust.trusted_pem()
        if context is not None and trusted:
            context.load_verify_locations(cadata=trusted)
        for spki in self._holders():
            if not self._trust.is_trusted(spki):
                self._kick(spki, "this computer was unpaired")

    def peers(self) -> list[ServingPeer]:
        """正在使用這台電腦的電腦（連線中或等待續接），依開始使用的先後。"""
        with self._lock:
            entries = [
                (spki, spki in self._conns, self._sessions.get(spki))
                for spki in self._holder_keys()
            ]
        return [
            ServingPeer(
                spki=spki,
                state="connected" if connected else "waiting_resume",
                session=None if session is None else session.info(),
            )
            for spki, connected, session in entries
        ]

    def serving(self, spki: bytes | None = None) -> dict[str, int]:
        """`welcome.serving`：`{computers, others, max}`（docs/specs/remote-compute.md「一對多」）。

        Args:
            spki: 問的那台電腦；它自己正在使用時不算在 `others` 裡。probe 不佔名額，
                所以它問的時候通常不在裡面。
        """
        with self._lock:
            holders = self._holder_keys()
        computers = len(holders)
        return {
            "computers": computers,
            "others": computers - (1 if spki in holders else 0),
            "max": self._max_clients(),
        }

    def session_models(self) -> tuple[str, ...]:
        """各場（含等待續接的）與目前共用的 ASR 模型（不重複）；沒有時空的。

        是載入共用模型時這台設定裡的模型：場中 A 可以改這台的設定（之後重新載入才生效），
        所以不一定等於現在的設定；B 的引擎據此判斷模型「使用中」。
        """
        with self._lock:
            pairs = [s.models for s in self._sessions.values() if s.models is not None]
            if self._group is not None:
                pairs.append(self._group.models)
        return tuple(dict.fromkeys(model for pair in pairs for model in pair))

    def current_load(self) -> dict[str, Any] | None:
        """整台的負荷 `{final_busy, rtf, backlog, gpu}`；沒有執行中的 pipeline 時 None。

        `final_busy` 是各場的加總（上限 1）、`rtf` 與 `backlog` 取各場的最大值（「一對多」
        第 5 點）；`gpu` 是整張卡，用最近一則 metrics 取樣的。範圍與 metrics 事件相同。
        """
        with self._lock:
            sessions = list(self._sessions.values())
        loads: list[tuple[dict[str, Any], dict[str, Any] | None]] = []
        for session in sessions:
            pipeline = session.pipeline
            if pipeline is None or pipeline.state != "running":
                continue
            loads.append((metrics_event(pipeline.metrics(), 0, None), session.gpu))
        if not loads:
            return None
        rtfs = [event["rtf"] for event, _ in loads if event["rtf"] is not None]
        return {
            "final_busy": _total_busy(event["final_busy"] for event, _ in loads),
            "rtf": max(rtfs) if rtfs else None,
            "backlog": max(event["backlog"] for event, _ in loads),
            "gpu": next((gpu for _, gpu in loads if gpu is not None), None),
        }

    def disconnect(self, spki: bytes | None = None) -> bool:
        """斷開正在使用這台的電腦（連線中或等待續接）：指定 `spki` 時只斷那一台，否則全部。

        Returns:
            是否斷開了至少一台。
        """
        targets = self._holders() if spki is None else [spki]
        kicked = [
            target
            for target in targets
            if self._kick(target, "disconnected by the compute host")
        ]
        return bool(kicked)

    # --- 連線 ---------------------------------------------------------------

    def _process_request(
        self, connection: ServerConnection, request: Request
    ) -> Response | None:
        host = connection.remote_address[0] if connection.remote_address else ""
        if not is_allowed_source(str(host)):
            logger.warning("refused a remote compute connection from a public address")
            return connection.respond(403, "Forbidden\n")
        if request.path != PATH:
            return connection.respond(404, "Not Found\n")
        return None

    def _peer_spki(self, connection: ServerConnection) -> bytes | None:
        """對方憑證的 SPKI；不在目前的信任清單上時為 None。"""
        sock = connection.socket
        if not isinstance(sock, ssl.SSLSocket):
            return None
        der = sock.getpeercert(binary_form=True)
        if not der:
            return None
        spki = spki_sha256_der(der)
        return spki if self._trust.is_trusted(spki) else None

    def _holder_keys(self) -> list[bytes]:
        """正在使用這台的電腦（連線中或 session 保留中）；呼叫端持有 `_lock`。"""
        return list(dict.fromkeys([*self._conns, *self._sessions]))

    def _holders(self) -> list[bytes]:
        with self._lock:
            return self._holder_keys()

    def _max_clients(self) -> int:
        return self._settings().compute.max_clients

    def _kick(self, spki: bytes, reason: str) -> bool:
        """結束 `spki` 的 session（不保留：B 的使用者要它走）並中斷它的連線；回傳是否有它。"""
        with self._lock:
            conn = self._conns.get(spki)
            session = self._sessions.get(spki)
        if conn is None and session is None:
            return False
        if session is not None:
            self._end_session(session)
        if conn is not None:
            conn[0].abort(reason)
        self._release_if_idle()
        return True

    def _claim(self, spki: bytes, link: Link, done: threading.Event) -> str | None:
        """取得服務名額：同一台電腦的舊連線先被中斷並收拾完。

        Returns:
            None 表示成功；不行時是給 A 的 `busy` 原因（B 自己在跑字幕、已達上限）。
        """
        with self._lock:
            current = self._conns.get(spki)
        if current is not None:
            old_link, old_done = current
            old_link.abort("the same computer reconnected")
            if not old_done.wait(TAKEOVER_TIMEOUT):
                logger.warning("the previous connection did not finish in time")
                return BUSY_REASON
        max_clients = self._max_clients()
        with self._lock:
            if self._closing or spki in self._conns:
                return BUSY_REASON
            holders = self._holder_keys()
            # 斷線後保留中的 session 也佔名額；同一台電腦重連（續接）不是新的一台
            if spki not in holders and len(holders) >= max_clients:
                logger.info(
                    "refused a computer: already serving %d of %d",
                    len(holders),
                    max_clients,
                )
                return FULL_REASON
            if not self._gpu_held:
                if not self._acquire_gpu():
                    return BUSY_REASON
                self._gpu_held = True
            self._conns[spki] = (link, done)
        self._changed()
        return None

    def _changed(self) -> None:
        if self._on_change is None:
            return
        try:
            self._on_change()
        except Exception:
            # 只是給介面的通知：出錯不能影響連線
            logger.exception("the remote server change callback failed")

    def _unclaim(self, spki: bytes, link: Link) -> None:
        with self._lock:
            current = self._conns.get(spki)
            mine = current is not None and current[0] is link
            if mine:
                del self._conns[spki]
        self._release_if_idle()
        if mine:
            self._changed()

    def _release_if_idle(self) -> None:
        """沒有連線、等待續接的 session、也沒有共用模型（載入中或還沒關完）時歸還 GPU 使用權。

        共用模型的載入不能中斷：所有場次都走了、模型還在載入或關閉中就歸還的話，這台自己的
        字幕會在同一張卡上同時載入另一份。
        """
        with self._lock:
            if (
                not self._gpu_held
                or self._conns
                or self._sessions
                or self._group is not None
                or self._closing_groups
            ):
                return
            self._gpu_held = False
        self._release_gpu()
        self._changed()

    def _handle(self, connection: ServerConnection) -> None:
        # 握手時已驗證過憑證；這裡再比對目前的信任清單（移除配對之後的舊連線立刻失效）
        spki = self._peer_spki(connection)
        if spki is None:
            logger.warning(
                "closing a remote compute connection from an unpaired computer"
            )
            connection.close(1008, "not paired")
            return
        link = Link(connection, max_queue=SEND_QUEUE, name="remote-server")
        link.start()
        # 先握手、後佔 GPU（compute-capacity 三）：probe 只查能力，B 忙碌時也要回答，而且不能
        # 因為「同一台電腦的新連線」把它正在跑的字幕連線取代掉
        hello = self._handshake(connection, link)
        if hello is None:
            link.join(5.0)
            return
        if hello.intent == "probe":
            link.send(self._welcome(spki, detect=True))
            link.close(1000, "probe answered")
            link.join(5.0)
            return
        if hello.intent == "manage":
            try:
                self._manage(connection, link, spki, hello)
            finally:
                link.close(1000, "request handled")
                link.join(5.0)
            return
        done = threading.Event()
        refused = self._claim(spki, link, done)
        if refused is not None:
            link.send(rp.busy(refused))
            link.close(1013, "busy")
            link.join(5.0)
            return
        session: _Session | None = None
        lost = False
        try:
            # 開字幕時不重新偵測硬體（nvidia-smi、翻譯伺服器要數秒）：用快取，沒有就不帶
            link.send(self._welcome(spki, detect=False))
            while True:
                message = connection.recv(timeout=IDLE_TIMEOUT)
                if session is not None:
                    session.last_rx = time.monotonic()
                if isinstance(message, bytes):
                    self._on_audio(session, message)
                    continue
                parsed = rp.parse_client(message)
                if isinstance(parsed, rp.SessionStart):
                    if session is not None:
                        if not session.ended.is_set():
                            raise rp.ProtocolViolation("a session is already running")
                        # 上一場自己結束了（pipeline 回 idle）：先放掉它的元件與共用模型的
                        # 名額，否則最後一台離開時模型也不會關閉
                        self._end_session(session)
                    session = self._start_session(link, spki, parsed)
                elif isinstance(parsed, rp.SessionResume):
                    if session is not None:
                        raise rp.ProtocolViolation("this connection has a session")
                    session = self._resume(link, spki, parsed)
                elif isinstance(parsed, rp.SessionStop):
                    if session is not None:
                        self._end_session(session)
                elif isinstance(parsed, rp.EndAudio):
                    if session is None:
                        raise rp.ProtocolViolation("end of audio without a session")
                    # 之後再送音訊是協定錯誤（PushSource 已關閉）；pipeline 處理完剩下的就 idle
                    session.audio_ended = True
                    session.source.close()
                elif isinstance(parsed, rp.SetTranslation):
                    if session is not None and session.pipeline is not None:
                        session.pipeline.set_translation_enabled(parsed.enabled)
                elif isinstance(parsed, rp.Ping):
                    link.send(rp.pong(parsed.nonce))
                else:  # 第二次 hello、session 連線上的管理請求
                    raise rp.ProtocolViolation(f"unexpected {type(parsed).__name__}")
        except TimeoutError:
            logger.info("remote client idle for %.0f s; closing", IDLE_TIMEOUT)
            lost = True
            link.abort("idle")
        except rp.ProtocolViolation as exc:
            # 不保留 session：送壞訊息的對象不值得等
            logger.warning("remote client sent an invalid message: %s", exc)
            link.close(1008, "protocol violation")
        except ConnectionClosed:
            logger.info("remote client disconnected")
            lost = True
        finally:
            try:
                if session is not None:
                    self._leave(session, link, lost)
            finally:
                self._unclaim(spki, link)
                done.set()
                link.close()
                link.join(5.0)

    def _leave(self, session: _Session, link: Link, lost: bool) -> None:
        """連線結束：斷線（不是 A 主動停止）時保留還在跑的 session 等續接，否則結束它。"""
        with self._lock:
            closing = self._closing
        detached = session.detach(link)
        if lost and detached and not closing and not session.ended.is_set():
            self._retain(session)
        elif detached or not session.attached:
            self._end_session(session)

    def _handshake(self, connection: ServerConnection, link: Link) -> rp.Hello | None:
        """等 A 的 hello（還沒佔 GPU）；不合格、版本不同或斷線時關閉連線並回 None。"""
        try:
            hello = rp.parse_client(_text(connection.recv(timeout=HELLO_TIMEOUT)))
            if not isinstance(hello, rp.Hello):
                raise rp.ProtocolViolation("expected hello")
        except TimeoutError:
            logger.info("remote client sent no hello in %.0f s; closing", HELLO_TIMEOUT)
            link.abort("no hello")
            return None
        except rp.ProtocolViolation as exc:
            logger.warning("remote client sent an invalid hello: %s", exc)
            link.close(1008, "protocol violation")
            return None
        except ConnectionClosed:
            logger.info("remote client disconnected before the handshake")
            link.close()
            return None
        if hello.protocol_version != rp.PROTOCOL_VERSION:
            link.send(
                rp.incompatible(f"this computer speaks protocol {rp.PROTOCOL_VERSION}")
            )
            link.close(1002, "incompatible")
            return None
        return hello

    def _welcome(self, spki: bytes, *, detect: bool) -> str:
        asr = self._settings().asr
        return rp.welcome(
            self._app_version,
            {"fast": asr.fast_model, "final": asr.final_model},
            self._host_info(detect=detect),
            self.serving(spki),
        )

    def _host_info(self, *, detect: bool) -> dict[str, Any] | None:
        """這台的能力；查不到（程式錯誤）時 None——能力只是參考資訊，不能讓握手失敗。"""
        if self._capacity is None:
            return None
        try:
            return self._capacity.host_info(detect=detect)
        except Exception:
            logger.exception("cannot describe this computer's capabilities")
            return None

    def _peer_name(self, spki: bytes) -> str:
        """配對時記下的名稱（給「〇〇 把辨識模型改成…」）；找不到時 `?`。"""
        return next((p.name for p in self._trust.peers() if p.spki == spki), "?")

    # --- 管理（compute-capacity 七） ------------------------------------------------

    def _manage(
        self, connection: ServerConnection, link: Link, spki: bytes, hello: rp.Hello
    ) -> None:
        """`hello intent manage` 之後：讀一則請求、處理、回覆（呼叫端關閉連線）。不佔 GPU。"""
        link.send(self._welcome(spki, detect=False))
        try:
            request = rp.parse_client(_text(connection.recv(timeout=IDLE_TIMEOUT)))
        except TimeoutError:
            logger.info("remote client sent no manage request in %.0f s", IDLE_TIMEOUT)
            return
        except rp.ProtocolViolation as exc:
            logger.warning("remote client sent an invalid manage request: %s", exc)
            link.close(1008, "protocol violation")
            return
        except ConnectionClosed:
            logger.info("remote client left before its manage request")
            return
        by = self._peer_name(spki)
        if isinstance(request, rp.HostSetModels):
            link.send(self._set_models(by, spki, request))
        elif isinstance(request, rp.HostDownload):
            self._download(
                link,
                by,
                request.model,
                with_codes=rp.understands_download_codes(hello.app_version),
            )
        elif isinstance(request, rp.HostPullTranslation):
            # 只有新版 A 會送這則（它認得下載錯誤代碼）
            self._pull_translation(link, by, request.model)
        else:
            logger.warning(
                "remote client sent %s on a manage connection", type(request).__name__
            )
            link.close(1008, "protocol violation")

    def _set_models(self, by: str, spki: bytes, request: rp.HostSetModels) -> str:
        """檢查後交給宿主套用；回 `host.updated`（新的能力，fit 依新組合重算）或 `host.error`。

        別台電腦（不同 SPKI）的 session 在進行或保留中時拒絕：它們共用這組模型，換掉會影響
        別人（「一對多」第 3 點）。只有提出的那台自己在用時照舊可以換（下一場生效）。
        """
        with self._lock:
            others = [owner for owner in self._sessions if owner != spki]
        if others:
            logger.warning(
                "refused to change this computer's models: %d other computer(s) use them",
                len(others),
            )
            return rp.host_error("settings_error", OTHERS_USING_DETAIL)
        problem = self._asr_problem(request.asr.values()) if request.asr else None
        if problem is None and request.translation:
            problem = self._translation_problem(request.translation.values())
        if problem is not None:
            code, detail = problem
            logger.warning("refused to change this computer's models: %s", detail)
            return rp.host_error(code, detail)
        if self._manager is None:
            return rp.host_error(
                "settings_error", "this computer cannot change its models remotely"
            )
        try:
            self._manager.set_models(by, dict(request.asr), dict(request.translation))
        except HostManageError as exc:
            logger.warning("cannot change this computer's models: %s", exc.detail)
            return rp.host_error(exc.code, exc.detail)
        except Exception:
            # 宿主的程式錯誤也要回答 A（否則 A 只看到連線中斷）；例外原文可能含這台的
            # 檔案路徑，只留在 log
            logger.exception("changing this computer's models failed")
            return rp.host_error("settings_error", SETTINGS_SAVE_DETAIL)
        logger.info(
            "%s changed this computer's models: asr %s, translation %s",
            by,
            request.asr,
            request.translation,
        )
        # fit 依新的組合重算，A 的介面才能顯示目前組合會不會超出負荷。檢查翻譯模型時快取已經
        # 是新的（用了快取或剛重新偵測），不再偵測；只改 ASR 時這是這個請求唯一一次可能的
        # 偵測（快取有效時也不會真的偵測），不讓過期的快取把 fit 變成「無法判斷」
        return rp.host_updated(self._host_info(detect=not request.translation))

    def _asr_problem(self, models: Iterable[str]) -> tuple[str, str] | None:
        """ASR 模型能不能設成這台的模型：`(code, detail)`，可以時 None。

        只接受 registry 裡、這台已下載的：A 不能叫 B 載入任意路徑。不看 `fit`。
        """
        wanted = list(dict.fromkeys(models))
        unknown = [m for m in wanted if m not in MODELS]
        if unknown:
            return (
                "unknown_model",
                f"this computer does not know the model {unknown[0]}",
            )
        try:
            downloaded = (
                default_downloaded()
                if self._capacity is None
                else self._capacity.downloaded_models()
            )
        except Exception:
            # 判斷不了是否已下載時保守地當作沒有：設成沒下載的模型，下一場會載入失敗。
            # 例外原文（可能含模型資料夾的路徑）只留在 log
            logger.exception("cannot list the downloaded ASR models")
            return "model_not_downloaded", LIST_MODELS_DETAIL
        missing = [m for m in wanted if m not in downloaded]
        if missing:
            return (
                "model_not_downloaded",
                f"{', '.join(missing)} is not downloaded on the compute host",
            )
        return None

    def _translation_problem(self, names: Iterable[str]) -> tuple[str, str] | None:
        """翻譯模型是否已安裝在這台的翻譯伺服器：`(code, detail)`，可以時 None。

        已安裝的清單先看快取（不偵測）；不在清單裡、或沒有快取時才重新偵測一次再判斷：使用者
        剛在這台拉完的模型不會被誤判成沒安裝，一個請求也最多偵測一次（每次數秒，A 在等）。
        """
        wanted = list(dict.fromkeys(names))
        missing = self._missing_translation_models(wanted, detect=False)
        if missing != [] and self._capacity is not None:
            self._capacity.invalidate()
            missing = self._missing_translation_models(wanted, detect=True)
        if missing is None:
            return (
                "translation_model_missing",
                "cannot reach the translation server on the compute host",
            )
        if missing:
            return (
                "translation_model_missing",
                f"{', '.join(missing)} is not installed on the compute host",
            )
        return None

    def _missing_translation_models(
        self, wanted: list[str], *, detect: bool
    ) -> list[str] | None:
        """`wanted` 裡沒安裝的；不知道已安裝哪些（沒有快取、連不上翻譯伺服器）時 None。"""
        info = self._host_info(detect=detect)
        installed = None if info is None else info.get("translation_models")
        if installed is None:
            return None
        have = {normalize_model_name(str(name)) for name in installed}
        return [m for m in wanted if normalize_model_name(m) not in have]

    def _download(
        self, link: Link, by: str, model: str, *, with_codes: bool = False
    ) -> None:
        """請宿主下載 `model`，把進度轉給 A 直到結束；A 離開就不再轉送（下載照常）。

        `with_codes`：A 認得下載錯誤代碼（0.5 起），失敗時附上；舊版 A 不送（它拒絕不認得的欄位）。
        """
        if model not in MODELS:
            link.send(
                rp.host_error(
                    "unknown_model", f"this computer does not know the model {model}"
                )
            )
            return
        if self._manager is None:
            link.send(
                rp.host_error(
                    "settings_error", "this computer cannot download models remotely"
                )
            )
            return
        self._start_and_relay(
            link, by, model, self._manager.start_download, with_codes=with_codes
        )

    def _pull_translation(self, link: Link, by: str, model: str) -> None:
        """請宿主的翻譯伺服器下載內建清單裡的 `model`，把進度轉給 A 直到結束。

        只接受內建清單（`PRESETS`）：配對過的電腦也不能叫這台下載任意模型。快取顯示已安裝時
        直接回 done（不重下）；快取不知道（連不上翻譯伺服器）時交給宿主，由它回報伺服器的問題。
        """
        name = normalize_model_name(model)
        if name not in PRESETS:
            link.send(
                rp.host_error(
                    "unknown_model",
                    f"this computer does not offer the translation model {model}",
                )
            )
            return
        if self._manager is None:
            link.send(
                rp.host_error(
                    "settings_error", "this computer cannot download models remotely"
                )
            )
            return
        if self._missing_translation_models([name], detect=False) == []:
            logger.info("%s asked for %s, which is already installed", by, name)
            link.send(rp.host_download_started(name))
            link.send(rp.host_download_progress(name, 0, 0, "done", None))
            return
        self._start_and_relay(
            link, by, name, self._manager.start_translation_pull, with_codes=True
        )

    def _start_and_relay(
        self,
        link: Link,
        by: str,
        model: str,
        start: Callable[[str, str, ProgressFn], None],
        *,
        with_codes: bool,
    ) -> None:
        """請宿主開始下載（`start`），回 `host.download_started` 後轉送進度直到結束。"""
        relay = ProgressRelay()
        try:
            start(by, model, relay.update)
        except HostManageError as exc:
            logger.warning("cannot download %s for %s: %s", model, by, exc.detail)
            link.send(rp.host_error(exc.code, exc.detail))
            return
        except Exception:
            # 例外原文可能含這台的檔案路徑：只留在 log
            logger.exception("starting the download of %s failed", model)
            link.send(rp.host_error("settings_error", DOWNLOAD_START_DETAIL))
            return
        logger.info("%s asked this computer to download %s", by, model)
        link.send(rp.host_download_started(model))
        while True:
            snapshot = relay.wait(self._progress_interval)
            with self._lock:
                closing = self._closing
            if link.closed or closing:
                logger.info("stopped reporting the download of %s; it goes on", model)
                return
            if snapshot is None:
                # 宿主還沒回報：照樣送一則，A 才知道 B 還在（A 沒收到任何訊息 60 秒就放棄）
                link.send(rp.host_download_progress(model, 0, 0, "downloading", None))
                continue
            link.send(
                rp.host_download_progress(
                    model,
                    snapshot.downloaded,
                    snapshot.total,
                    snapshot.state,
                    snapshot.error,
                    snapshot.code if with_codes else None,
                )
            )
            if snapshot.state != "downloading":
                return

    # --- session -----------------------------------------------------------

    def _start_session(
        self, link: Link, owner: bytes, start: rp.SessionStart
    ) -> _Session:
        """開始一場（模型用這台的設定；A 只帶白名單內的設定）。"""
        settings = rp.session_settings(self._settings(), start)
        # A 不續接、直接開新的一場：這台電腦保留中的舊 session 先結束（別台的不動）
        self._drop_retained(owner)
        with self._lock:
            session = _Session(self._next_session_id, start.mode, owner)
            self._next_session_id += 1
            self._sessions[owner] = session
            running = [s for s in self._sessions.values() if not s.ended.is_set()]
            if len(running) > 1:
                # 同時跑的場次共用模型、互相拖慢：這段期間量到的速度都不是這台的真實速度
                for other in running:
                    other.overlapped = True
        session.attach(link)
        link.send(rp.session_started(session.id))
        try:
            threading.Thread(
                target=self._load,
                args=(session, settings),
                name=f"remote-session-{session.id}",
                daemon=True,
            ).start()
        except RuntimeError:
            # 開不了執行緒：這場不留在 `_sessions`，否則 GPU 使用權永遠不會歸還
            logger.exception("cannot start remote session %d", session.id)
            self._end_session(session)
            raise
        self._changed()  # 這台的畫面立刻顯示「正在替〇〇處理」
        return session

    def _resume(
        self, link: Link, owner: bytes, resume: rp.SessionResume
    ) -> _Session | None:
        """接回這台電腦保留中的 session；不行（過期、編號不符）時回 `resume_failed`。"""
        with self._lock:
            session = self._sessions.get(owner)
            ok = (
                session is not None
                and session.id == resume.session_id
                and not session.attached
            )
            if ok and session is not None and session.retain is not None:
                session.retain.cancel()
                session.retain = None
        if not ok or session is None:
            link.send(rp.resume_failed("there is no session to resume"))
            return None
        session.last_rx = time.monotonic()
        session.resume(link, resume.last_final_id)
        logger.info("remote session %d resumed", session.id)
        return session

    def _retain(self, session: _Session) -> None:
        """斷線：保留 session `retain_secs` 秒（從最後收到訊息起算），等同一台電腦續接。"""
        delay = max(0.0, self._retain_secs - (time.monotonic() - session.last_rx))
        timer = threading.Timer(delay, self._expire, args=(session,))
        timer.daemon = True
        with self._lock:
            if self._sessions.get(session.owner) is not session:
                return
            session.retain = timer
        logger.info(
            "remote client lost; keeping session %d for %.0f s", session.id, delay
        )
        timer.start()

    def _expire(self, session: _Session) -> None:
        with self._lock:
            if (
                self._sessions.get(session.owner) is not session
                or session.attached
                # `_resume` 已在鎖內取消這個計時器、正要在鎖外接上連線：不能結束它
                or session.retain is None
            ):
                return
            # 在同一把鎖內摘掉：之後到的 session.resume 一定看到「沒有可接回的 session」，
            # 不會剛接上就被結束（審查第 9 點）
            del self._sessions[session.owner]
        logger.info("remote session %d was not resumed in time; ending it", session.id)
        self._changed()
        self._end_session(session)
        self._release_if_idle()

    def _drop_retained(self, owner: bytes | None) -> None:
        """結束等待續接的 session（沒有連線接著的）：`owner` 指定時只結束那台電腦的。"""
        with self._lock:
            sessions = [
                session
                for spki, session in self._sessions.items()
                if owner is None or spki == owner
            ]
        for session in sessions:
            if not session.attached:
                self._end_session(session)
        self._release_if_idle()

    # --- 共用的辨識模型（ADR 0008） -------------------------------------------------

    def _join_group(
        self, session: _Session, settings: Settings
    ) -> tuple[_AsrGroup, bool]:
        """加入目前的共用模型；沒有時建立一組。回傳（那一組, 是否由這場負責載入）。

        已有一組時一律加入，即使這台設定裡的模型已經被改掉：同時只能有一組（顯示記憶體），
        新的設定在這組被最後一場放掉、下次重新載入時才生效。
        """
        with self._lock:
            group = self._group
            loader = group is None
            if group is None:
                group = _AsrGroup((settings.asr.fast_model, settings.asr.final_model))
                self._group = group
            group.users[session.id] = session
            # 載入中所有人都停了、又有新的一場加入：載入完照樣要用，預熱也不必省
            group.cancelled.clear()
            session.group = group
            session.models = group.models
        return group, loader

    def _leave_group(self, session: _Session) -> None:
        """這場不再用共用模型；最後一場離開時關閉它（載入中則交給載入的那場關閉）。"""
        with self._lock:
            group, session.group = session.group, None
            if group is None:
                return
            group.users.pop(session.id, None)
            if group.users:
                return
            if not group.ready.is_set():
                group.cancelled.set()
                return
            retired, shared = self._retire_group(group)
        if retired:
            self._finish_retire(shared)

    def _retire_group(self, group: _AsrGroup) -> tuple[bool, SharedAsr | None]:
        """收掉這組（呼叫端持有 `_lock`）：回傳（這次是否真的收掉, 要關閉的模型）。

        關閉在鎖外做（`_finish_retire`）；`_closing_groups` 讓關完之前不歸還 GPU 使用權。
        """
        if group.retired:
            return False, None
        group.retired = True
        shared, group.shared = group.shared, None
        if self._group is group:
            self._group = None
        self._closing_groups += 1
        return True, shared

    def _finish_retire(self, shared: SharedAsr | None) -> None:
        """關閉收掉的那組模型，再看 GPU 使用權能不能歸還。"""
        if shared is not None:
            self._close_shared(shared)
        with self._lock:
            self._closing_groups -= 1
        self._release_if_idle()

    @staticmethod
    def _close_shared(shared: SharedAsr) -> None:
        try:
            shared.close()
        except Exception:
            # 收尾失敗只記錄：最壞情況是模型物件不回到模型池，交給參照計數釋放
            logger.exception("releasing the shared ASR models failed")
        else:
            logger.info("released the shared ASR models %s", "/".join(shared.models))

    def _load_group(self, group: _AsrGroup, settings: Settings, mode: Mode) -> None:
        """載入共用模型（在第一場的載入執行緒上；載入本身不能中斷），結果交給等著的每一場。"""

        def progress(step: str, done: int, total: int) -> None:
            with self._lock:
                waiting = list(group.users.values())
            data = {"step": step, "done": done, "total": total}
            for waiter in waiting:
                waiter.send_status("loading", None, None, data)

        shared: SharedAsr | None = None
        error: tuple[str, str] | None = None
        try:
            shared = self._components.load_shared(
                settings, mode, progress=progress, cancelled=group.cancelled
            )
        except FileNotFoundError as exc:
            error = ("model_not_downloaded", str(exc))
        except Exception as exc:
            logger.exception("loading the shared ASR models failed")
            error = ("load_error", f"{type(exc).__name__}: {exc}")
        abandoned: SharedAsr | None = None
        retired = False
        with self._lock:
            group.shared = shared
            group.error = error
            if error is not None or not group.users:
                # 失敗、或載入中每一場都停了：下一場重新載入
                retired, abandoned = self._retire_group(group)
            group.ready.set()
        if retired:
            self._finish_retire(abandoned)

    def _wait_group(self, session: _Session, group: _AsrGroup) -> bool:
        """等共用模型載入結束；這場先被停止時回 False（它離開那組由 `_end_session` 處理）。"""
        while not group.ready.wait(GROUP_POLL_SECS):
            if session.cancelled.is_set():
                return False
        return True

    def _load(self, session: _Session, settings: Settings) -> None:
        status = session.send_status
        status("loading", None)
        group, loader = self._join_group(session, settings)
        if loader:
            self._load_group(group, settings, session.mode)
        if not self._wait_group(session, group) or session.cancelled.is_set():
            self._leave_group(session)
            return
        with self._lock:
            shared, error = group.shared, group.error
        if error is not None or shared is None:
            code, detail = error or ("load_error", "the shared models were released")
            status("error", detail, code)
            session.ended.set()
            self._leave_group(session)
            return
        try:
            components = self._components.build_session(shared, settings, session.mode)
        except Exception as exc:
            session.ended.set()
            self._leave_group(session)
            if session.cancelled.is_set():
                # 建立途中被停止：共用模型可能剛被最後一場放掉；這場已回過 idle，不再報錯
                logger.info("remote session %d stopped while starting", session.id)
                return
            logger.exception("building a remote session failed")
            status("error", f"{type(exc).__name__}: {exc}", "load_error")
            return

        def on_log(level: str, message: str) -> None:
            # 可恢復的警告（例如翻譯失敗）讓 A 的使用者看得到；內容是錯誤說明，不含字幕
            session.send(rp.event("log", {"level": level, "message": message[:2000]}))

        def on_status(state: PipelineState, detail: str | None) -> None:
            if state in ("idle", "error"):
                session.ended.set()
            status(state, detail, None if state != "error" else "pipeline_error")

        def on_metrics(name: str, data: Mapping[str, Any]) -> None:
            self._send_metrics(session, name, data)

        # 「檢查停止 → 建立並啟動 pipeline」與 `_end_session` 互斥：Pipeline.stop() 不能與
        # start() 同時進行（會 join 還沒啟動的執行緒），停止後也不能再啟動
        with session.lock:
            session.components = components
            if session.cancelled.is_set():
                self._release(session)
                return
            pipeline = Pipeline(
                components,
                pipeline_config(settings, session.mode),
                # 只放進佇列：pipeline 的 worker 執行緒不能卡在網路上
                on_subtitle=session.send_subtitle,
                on_status=on_status,
                on_log=on_log,
            )
            session.pipeline = pipeline
            # B 用 CUDA 時 metrics 帶 B 的 GPU 使用量，A 的負荷圖顯示的就是 B 的負荷
            sampler = gpu_sampler_for(components)
            session.speed = speed_recorder_for(components, settings, self._speed)
            session.metrics = MetricsReporter(
                session.id,
                pipeline,
                on_metrics,
                self._metrics_interval,
                gpu_usage=None if sampler is None else sampler.get,
                observer=None if session.speed is None else session.speed.observe,
            )
            session.metrics.start()
            try:
                pipeline.start(session.source)
            except Exception as exc:
                logger.exception("starting a remote session failed")
                status("error", f"{type(exc).__name__}: {exc}", "load_error")
                session.ended.set()

    def _send_metrics(
        self, session: _Session, name: str, data: Mapping[str, Any]
    ) -> None:
        """送這場的 metrics，但 `final_busy` 換成整台的（各場加總、上限 1；「一對多」第 5 點）。

        A 的負荷圖因此看得到 B 整體忙不忙；`backlog` 等其他欄位仍是這場自己的。
        """
        own = data.get("final_busy")
        with self._lock:
            session.final_busy = (
                float(own)
                if isinstance(own, int | float) and not isinstance(own, bool)
                else None
            )
            others = [
                s.final_busy
                for s in self._sessions.values()
                if s is not session and not s.ended.is_set()
            ]
        total = _total_busy([session.final_busy, *others])
        session.send_metrics(name, {**data, "final_busy": total})

    def _on_audio(self, session: _Session | None, data: bytes) -> None:
        if session is None or session.ended.is_set() or session.audio_ended:
            raise rp.ProtocolViolation("audio without a running session")
        frame = rp.decode_audio(data)
        # 時間軸靠樣本計數：序號（每條連線從 0 起）與起始樣本必須接續，否則字幕時間會錯位
        if (
            frame.seq != session.next_seq
            or frame.start_sample != session.source.received_samples
        ):
            raise rp.ProtocolViolation("audio frames are out of order")
        session.next_seq += 1
        try:
            session.source.push(frame.audio)
        except PushSourceOverflow as exc:
            logger.error("remote audio is piling up: %s", exc)
            raise rp.ProtocolViolation("this computer cannot keep up") from exc
        except RuntimeError as exc:
            # 另一條執行緒剛結束這一場（斷開、過期、停止）：PushSource 已關閉
            raise rp.ProtocolViolation("the session has ended") from exc
        if not session.skip_reported and session.source.dropped_samples:
            # 只說一次：之後載入中每個訊框都會再丟一點
            session.skip_reported = True
            message = SKIP_MESSAGE.format(secs=MAX_PENDING_SAMPLES // rp.SAMPLE_RATE)
            logger.warning("remote session %d: %s", session.id, message)
            session.send(rp.event("log", {"level": "warning", "message": message}))
        received = session.source.received_samples
        if received - session.acked >= ACK_EVERY_SAMPLES:
            session.acked = received
            session.send(rp.ack(received))

    def _end_session(self, session: _Session) -> None:
        with self._lock:
            if session.retain is not None:
                session.retain.cancel()
                session.retain = None
            current = self._sessions.get(session.owner) is session
            if current:
                del self._sessions[session.owner]
        if current:
            self._changed()
        session.cancelled.set()
        with session.lock:  # 等進行中的 pipeline.start() 完成（見 `_load`）
            pipeline = session.pipeline
        if pipeline is not None:
            pipeline.stop(STOP_TIMEOUT)  # 它的 on_status 送出 idle
        else:
            session.source.stop()
            if not session.ended.is_set():
                # 還在載入就被停止：pipeline 不存在、不會送 idle，A 會白等（審查第 7 點）
                session.send_status("idle", None)
        with session.lock:
            self._release(session)
        session.ended.set()

    def _release(self, session: _Session) -> None:
        """釋放這場的元件（呼叫端持有 `session.lock`），再離開共用模型。"""
        if session.metrics is not None:
            session.metrics.stop()
            session.metrics = None
        recorder, session.speed = session.speed, None
        if recorder is not None:
            with self._lock:
                overlapped = session.overlapped
            if overlapped:
                logger.info(
                    "session %d ran alongside others; not recording its speed",
                    session.id,
                )
            else:
                try:
                    recorder.save()
                except Exception:
                    # 速度校正只是輔助：記 warning 後照常釋放（error 會在 A 端變成錯誤提醒）
                    logger.warning("saving the speed measurement failed", exc_info=True)
        components, session.components = session.components, None
        if components is not None:
            release_components(components)
        # 這場的 ASR 副本已關閉；最後一場離開時共用模型才放回模型池
        self._leave_group(session)


def _total_busy(values: Iterable[float | None]) -> float | None:
    """各場 `final_busy` 的加總（上限 1，與 metrics 事件同樣取到小數三位）；都沒有時 None。"""
    known = [value for value in values if value is not None]
    if not known:
        return None
    return round(min(sum(known), 1.0), 3)


def _text(message: str | bytes) -> str:
    if not isinstance(message, str):
        raise rp.ProtocolViolation("expected a text message")
    return message
