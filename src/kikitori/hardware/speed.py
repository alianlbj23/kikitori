"""被動速度校正：把每場 session 實際的辨識速度存起來，之後的告知以實測為準。

位於 hardware 模組的量測層（docs/specs/hardware.md「效能告知與速度校正」）。ASR 速度的參考值
（registry 的 `approx_cpu_latency_ms`）只在一台 Ryzen 上量過；Apple Silicon 與其他 CPU 沒有
實測，所以不主動跑測速，而是記下使用者實際開過的 session：

- `SpeedSampler`：session 執行中每秒收一次 metrics 的 `rtf`／`final_busy`／完整辨識句數
  （`MetricsReporter` 的 observer），結束時算出這場的代表值（`SessionSpeed`）；時間太短或
  完整字幕少於 `MIN_FINALS` 句時不算。
- `SpeedStore`：依（完整辨識模型, 裝置, 精度）把最近幾場的結果存在設定資料夾的 `speed.json`；
  檔案壞掉時忽略、下次覆寫，寫不進去只記 warning（不影響字幕，也不跳錯誤提醒）。
- `speed_fit()`：實測值 → `ok`／`tight`／`over`，門檻與介面的負荷圖（`app/src/lib/load.ts`）
  相同。**沒有實測時沒有 speed_fit**：介面只能說記憶體夠不夠，不能說「順暢」。
- `model_speed()`：`models.list`／`HostInfo` 每個模型的 `speed` 欄位。

量的是完整辨識路徑（`rtf`、`final_busy` 都只看它），包含與即時路徑搶 CPU 的影響；即時路徑每次
呼叫的延遲沒有量，所以這裡的紀錄不能拿來判斷即時模型（介面對即時模型一律當「還沒測過」，
只給估計值並標示「估計」）。
"""

import json
import logging
import math
import statistics
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from kikitori.asr.registry import MODELS

logger = logging.getLogger(__name__)

Fit = Literal["ok", "tight", "over"]
SpeedDevice = Literal["cpu", "cuda"]

SPEED_FILENAME = "speed.json"
"""放在設定資料夾（與 settings.json 同一層）。"""
FILE_VERSION = 1
MIN_SAMPLES = 30
"""一場至少要有幾個有完整辨識資料的 metrics（約幾秒）才存：太短的 session 量不準。"""
MIN_FINALS = 5
"""一場至少要有幾句完整字幕才存：只說了一兩句時 rtf 只是那一兩句的值、忙碌度幾乎都是 0，
會把「太慢」的模型量成「順暢」。"""
RECENT_SESSIONS = 5
"""每個（模型, 裝置, 精度）保留最近幾場；回報值是它們的中位數，一場異常不會帶偏。"""
BUSY_PERCENTILE = 0.9
"""一場的忙碌度取 90 百分位：說話稀疏的時段不該把整場拉低，但也不取偶發的尖峰。"""
BUSY_TIGHT = 0.7
BUSY_OVER = 0.9
"""與 `app/src/lib/load.ts` 的負荷等級相同（≥ 0.7 接近上限、≥ 0.9 跟不上）。"""
RTF_TIGHT = 0.7
RTF_OVER = 1.0
"""完整辨識的即時倍率：≥ 1 一定跟不上；≥ 0.7 時句子一密就會排隊。"""
MAX_RECORDS = 64
MAX_TEXT = 64
_DEVICES: tuple[SpeedDevice, ...] = ("cpu", "cuda")
_RTF_MAX = 1000.0
"""與遠端 metrics 的驗證範圍相同（compute-capacity「一」）。"""


def speed_fit(rtf: float, final_busy: float) -> Fit:
    """實測的即時倍率與忙碌度 → 順暢／可能跟不上／跟不上（取兩者較差的）。"""
    if rtf >= RTF_OVER or final_busy >= BUSY_OVER:
        return "over"
    if rtf >= RTF_TIGHT or final_busy >= BUSY_TIGHT:
        return "tight"
    return "ok"


def _valid_rtf(value: object) -> bool:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
        and 0.0 <= value <= _RTF_MAX
    )


def _valid_busy(value: object) -> bool:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
        and 0.0 <= value <= 1.0
    )


@dataclass(frozen=True)
class SessionSpeed:
    """一場 session 的代表值。

    Attributes:
        rtf: 最後一次回報的即時倍率（本身已是最近 10 句的中位數）。
        final_busy: 整場忙碌度的 90 百分位。
        samples: 用了幾個 metrics（約等於有完整辨識資料的秒數）。
    """

    rtf: float
    final_busy: float
    samples: int


class SpeedSampler:
    """收集一場 session 的 metrics；`add()` 由 metrics 執行緒呼叫，`result()` 在結束時呼叫。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._busy: list[float] = []
        self._rtf: float | None = None
        self._finals = 0

    def add(self, rtf: float | None, final_busy: float | None, finals: int) -> None:
        """記一次 metrics；還沒有完整辨識（None）或超出範圍的值不算。

        Args:
            rtf: metrics 的即時倍率。
            final_busy: metrics 的完整辨識忙碌度。
            finals: 到目前為止完成的完整辨識句數（`PipelineMetrics.finals`，整場累計）。
        """
        with self._lock:
            if _valid_busy(final_busy):
                self._busy.append(float(final_busy))  # type: ignore[arg-type]
            if _valid_rtf(rtf):
                self._rtf = float(rtf)  # type: ignore[arg-type]
            if isinstance(finals, int) and not isinstance(finals, bool):
                # 累計值只增不減；取最大值，順序錯亂的回報不會讓句數變少
                self._finals = max(self._finals, finals)

    def result(self) -> SessionSpeed | None:
        """這場的代表值；資料不足（少於 `MIN_SAMPLES`、少於 `MIN_FINALS` 句或沒有 rtf）時 None。"""
        with self._lock:
            busy = sorted(self._busy)
            rtf = self._rtf
            finals = self._finals
        if rtf is None or len(busy) < MIN_SAMPLES or finals < MIN_FINALS:
            return None
        index = min(len(busy) - 1, int(BUSY_PERCENTILE * len(busy)))
        return SessionSpeed(
            rtf=round(rtf, 3), final_busy=round(busy[index], 3), samples=len(busy)
        )


@dataclass(frozen=True)
class SpeedRecord:
    """一個（完整辨識模型, 裝置, 精度）的實測結果（`speed.json` 的一筆）。

    Attributes:
        model: ASR 模型 id。
        device: 實際載入的裝置。
        compute_type: 實際使用的精度。
        cpu_threads: 完整路徑實際用的 CPU 執行緒數（CUDA 時 None）；改了就重新累積。
        fast_model: 最近一場同時跑的即時模型（兩者搶同一顆 CPU，只供參考）。
        rtf: 最近幾場即時倍率的中位數。
        final_busy: 最近幾場忙碌度的中位數。
        sessions: 這個執行緒數下量過幾場。
        measured_at: 最近一次的時間（ISO 8601，UTC）。
        recent: 最近 `RECENT_SESSIONS` 場的 `(rtf, final_busy)`，舊的在前。
    """

    model: str
    device: SpeedDevice
    compute_type: str
    cpu_threads: int | None
    fast_model: str | None
    rtf: float
    final_busy: float
    sessions: int
    measured_at: str
    recent: tuple[tuple[float, float], ...]

    @property
    def fit(self) -> Fit:
        """以實測值判斷的速度等級。"""
        return speed_fit(self.rtf, self.final_busy)

    def to_dict(self) -> dict[str, Any]:
        """`speed.json` 與 `hardware.detect` 的形狀。"""
        return {
            "model": self.model,
            "device": self.device,
            "compute_type": self.compute_type,
            "cpu_threads": self.cpu_threads,
            "fast_model": self.fast_model,
            "rtf": self.rtf,
            "final_busy": self.final_busy,
            "sessions": self.sessions,
            "measured_at": self.measured_at,
            "recent": [list(pair) for pair in self.recent],
        }


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not 0 < len(value) <= MAX_TEXT:
        raise ValueError(f"{name} must be 1-{MAX_TEXT} characters")
    return value


def _record_from(data: object) -> SpeedRecord:
    """驗證 `speed.json` 的一筆；不合格丟 `ValueError`（不是物件時 `TypeError`）。"""
    if not isinstance(data, Mapping):
        raise TypeError("record is not an object")
    device = data.get("device")
    if device not in _DEVICES:
        raise ValueError(f"device must be one of {list(_DEVICES)}")
    threads = data.get("cpu_threads")
    if threads is not None and (
        not isinstance(threads, int) or isinstance(threads, bool) or not 0 <= threads
    ):
        raise ValueError("cpu_threads must be a non-negative integer or null")
    fast = data.get("fast_model")
    rtf, busy = data.get("rtf"), data.get("final_busy")
    if not _valid_rtf(rtf) or not _valid_busy(busy):
        raise ValueError("rtf or final_busy is out of range")
    sessions = data.get("sessions")
    if not isinstance(sessions, int) or isinstance(sessions, bool) or sessions < 1:
        raise ValueError("sessions must be a positive integer")
    measured_at = _text(data.get("measured_at"), "measured_at")
    datetime.fromisoformat(measured_at)  # ValueError when it is not a timestamp
    raw_recent = data.get("recent")
    if not isinstance(raw_recent, list) or not 0 < len(raw_recent) <= RECENT_SESSIONS:
        raise ValueError(f"recent must be a list of 1-{RECENT_SESSIONS} pairs")
    recent: list[tuple[float, float]] = []
    for pair in raw_recent:
        if (
            not isinstance(pair, list)
            or len(pair) != 2
            or not _valid_rtf(pair[0])
            or not _valid_busy(pair[1])
        ):
            raise ValueError("recent must hold [rtf, final_busy] pairs")
        recent.append((float(pair[0]), float(pair[1])))
    return SpeedRecord(
        model=_text(data.get("model"), "model"),
        device=device,  # type: ignore[arg-type]
        compute_type=_text(data.get("compute_type"), "compute_type"),
        cpu_threads=threads,
        fast_model=None if fast is None else _text(fast, "fast_model"),
        rtf=float(rtf),  # type: ignore[arg-type]
        final_busy=float(busy),  # type: ignore[arg-type]
        sessions=sessions,
        measured_at=measured_at,
        recent=tuple(recent),
    )


def _key(model: str, device: str, compute_type: str) -> tuple[str, str, str]:
    return (model, device, compute_type)


class SpeedStore:
    """`speed.json` 的讀寫；可從 metrics、session 與方法執行緒同時呼叫。

    第一次用到時才讀檔；壞掉的檔案（不是 JSON、版本不認得）整個忽略並記 warning，下次
    `record()` 覆寫；個別不合格的紀錄逐筆丟掉。
    """

    def __init__(
        self, path: Path, *, clock: Callable[[], datetime] | None = None
    ) -> None:
        """
        Args:
            path: `speed.json` 的位置（通常是 `speed_path_for(settings_path)`）。
            clock: 目前時間（測試注入）；預設 UTC 現在。
        """
        self._path = path
        self._clock = clock or (lambda: datetime.now(UTC))
        self._lock = threading.Lock()
        self._records: dict[tuple[str, str, str], SpeedRecord] | None = None

    @property
    def path(self) -> Path:
        """`speed.json` 的位置。"""
        return self._path

    def _loaded(self) -> dict[tuple[str, str, str], SpeedRecord]:
        # 呼叫端持有 self._lock
        if self._records is None:
            self._records = self._read()
        return self._records

    def _read(self) -> dict[tuple[str, str, str], SpeedRecord]:
        try:
            text = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}
        except (OSError, UnicodeDecodeError) as exc:
            # 不是 UTF-8 也當成壞檔：忽略，下次 record() 覆寫（不能讓 models.list 一直失敗）
            logger.warning(
                "cannot read %s; speed measurements start over: %s", self._path, exc
            )
            return {}
        try:
            data = json.loads(text)
        except ValueError as exc:
            logger.warning("%s is not JSON; ignoring it: %s", self._path, exc)
            return {}
        if (
            not isinstance(data, Mapping)
            or data.get("version") != FILE_VERSION
            or not isinstance(data.get("records"), list)
        ):
            logger.warning(
                "%s is not a version %d speed file; ignoring it",
                self._path,
                FILE_VERSION,
            )
            return {}
        records: dict[tuple[str, str, str], SpeedRecord] = {}
        for i, raw in enumerate(data["records"][:MAX_RECORDS]):
            try:
                record = _record_from(raw)
            except (TypeError, ValueError) as exc:
                logger.warning("ignoring speed record %d in %s: %s", i, self._path, exc)
                continue
            records[_key(record.model, record.device, record.compute_type)] = record
        return records

    def get(self, model: str, device: str, compute_type: str) -> SpeedRecord | None:
        """這個組合的實測結果；還沒量過時 None。"""
        with self._lock:
            return self._loaded().get(_key(model, device, compute_type))

    def records(self) -> list[SpeedRecord]:
        """全部實測結果（`hardware.detect` 的 `speed`）。"""
        with self._lock:
            return list(self._loaded().values())

    def record(
        self,
        *,
        model: str,
        device: SpeedDevice,
        compute_type: str,
        cpu_threads: int | None,
        fast_model: str | None,
        sample: SessionSpeed,
    ) -> SpeedRecord:
        """加入一場的結果並存檔；回傳更新後的紀錄。

        執行緒數改了就從這場重新累積（`sessions` 也從 1 算起：舊的數字不再代表現在的設定）。
        寫檔也在鎖內：兩場同時結束時，舊的內容不會蓋掉新的。存檔失敗只記 error：這次執行
        期間仍回報新的值，下次成功存檔時一起寫出。同一個設定資料夾同時有兩個行程（GUI 與
        無介面主機）在記錄時，最後寫的那一方為準（各自只會少掉對方這次執行的新紀錄）。
        """
        # 延後匯入：config 匯入 hardware 之外的模組，避免載入順序的循環
        from kikitori.config.store import write_json_atomic

        with self._lock:
            records = self._loaded()
            key = _key(model, device, compute_type)
            old = records.get(key)
            pair = (sample.rtf, sample.final_busy)
            if old is None or old.cpu_threads != cpu_threads:
                recent: tuple[tuple[float, float], ...] = (pair,)
                sessions = 1
            else:
                recent = (*old.recent, pair)[-RECENT_SESSIONS:]
                sessions = old.sessions + 1
            record = SpeedRecord(
                model=model,
                device=device,
                compute_type=compute_type,
                cpu_threads=cpu_threads,
                fast_model=fast_model,
                rtf=round(statistics.median(r for r, _ in recent), 3),
                final_busy=round(statistics.median(b for _, b in recent), 3),
                sessions=sessions,
                measured_at=self._clock().isoformat(),
                recent=recent,
            )
            records[key] = record
            payload = {
                "version": FILE_VERSION,
                "records": [r.to_dict() for r in list(records.values())[-MAX_RECORDS:]],
            }
            try:
                write_json_atomic(self._path, payload)
            except OSError as exc:
                # 速度校正只是輔助：記 warning 就好，error 會變成介面上的錯誤提醒
                logger.warning(
                    "cannot save the speed measurement to %s: %s", self._path, exc
                )
        return record


def speed_path_for(settings_path: Path) -> Path:
    """與設定檔同一個資料夾的 `speed.json`。"""
    return settings_path.with_name(SPEED_FILENAME)


def model_speed(
    model: str, device: str, compute_type: str, record: SpeedRecord | None
) -> dict[str, Any]:
    """`models.list` 與 `HostInfo` 每個 ASR 模型的 `speed` 欄位。

    `measured` 為 False 時 `speed_fit`、`rtf`、`final_busy` 都是 null：沒有實測就不判斷速度。
    `estimated_cpu_latency_ms` 是 registry 的參考值（只有 CPU；別台電腦量的），介面顯示時必須
    標「估計」。

    Args:
        model: ASR 模型 id。
        device: 這台電腦會用的裝置（`auto` 已依硬體決定）。
        compute_type: 這個裝置上會用的精度。
        record: `SpeedStore.get()` 的結果。
    """
    spec = MODELS.get(model)
    estimate = (
        spec.approx_cpu_latency_ms if spec is not None and device == "cpu" else None
    )
    return {
        "measured": record is not None,
        "device": device,
        "compute_type": compute_type,
        "speed_fit": None if record is None else record.fit,
        "rtf": None if record is None else record.rtf,
        "final_busy": None if record is None else record.final_busy,
        "sessions": 0 if record is None else record.sessions,
        "measured_at": None if record is None else record.measured_at,
        "estimated_cpu_latency_ms": estimate,
    }
