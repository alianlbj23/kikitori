"""運算主機一對多的實測（互動選單）：同一台電腦上起一個 `RemoteServer` 與 1–N 台 A（127.0.0.1）。

暫時性實驗工具，不屬於正式程式碼，也不會被 unittest 收集（docs/specs/remote-compute.md
「一對多」→「實測」）。量的是「多台 A 同時用一台 B」時每台 A 的完整字幕延遲，以及整張卡的
顯示記憶體峰值，用來決定 CTranslate2 的 `inter_threads`（並行解碼數）要不要提高。

- B 用真的 `SharedSessionComponents`（共用一組辨識模型）與這台電腦設定檔裡的模型組合；
  身分與信任清單都是暫存資料夾裡新產生的，不碰 app 的配對資料。
- 每台 A 用 `RemoteClientSession` 以即時速度送同一個音檔，同時開始。
- 延遲：e2e＝收到完整字幕的時刻 −（開始送音訊的時刻＋句尾樣本 ÷ 16000），與
  `experiments/remote_compute/menu.py` 相同。
- 顯示記憶體：背景每 0.5 秒用 nvidia-smi 取樣整張卡的已用量（含其他程式），記峰值與開始前的值。
- 模型池會留著閒置的模型（佔顯示記憶體），所以每一種組合在獨立的子行程裡跑。

用法：
  uv run python -X utf8 experiments/multi_client/menu.py
  uv run python -X utf8 experiments/multi_client/menu.py --batch one <clients> <workers|0> <translate:0|1> [wav]
  uv run python -X utf8 experiments/multi_client/menu.py --batch all [wav]
"""

from __future__ import annotations

import dataclasses
import json
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RESULTS = HERE / "results"
DEFAULT_WAV = ROOT / "experiments" / "e2e_acceptance" / "data" / "final_ja.wav"
WARMUP_WAV = ROOT / "experiments" / "e2e_acceptance" / "data" / "tts_en.wav"
SAMPLE_SECS = 0.5
RUN_TIMEOUT_SECS = 900.0
"""一場最多等多久（音檔 142 秒＋載入）；超過就當失敗，不無限等。"""

sys.path.insert(0, str(ROOT / "src"))

from kikitori.capture import FileSource
from kikitori.config import Settings, SettingsStore, default_settings_path
from kikitori.engine.server import engine_version
from kikitori.hardware.nvidia import find_nvidia_smi, sample_gpu_usage
from kikitori.hardware.system import os_name
from kikitori.pipeline import factory
from kikitori.pipeline.factory import SharedSessionComponents
from kikitori.remote.client import RemoteClientSession, RemoteError
from kikitori.remote.identity import Identity, load_or_create_identity
from kikitori.remote.pairing import TrustStore
from kikitori.remote.server import RemoteServer

MENU = """
運算主機一對多實測（同一台電腦上的 B 與多台 A）
  1) 跑一種組合（台數、worker 數、要不要翻譯）
  2) 全部組合各跑一次（各自的子行程）並印出比較表
  3) 列出已存的結果
  4) 離開
"""

# 「全部」的組合：(台數, worker 數（0＝現狀）, 翻譯)
ALL_CASES: tuple[tuple[int, int, bool], ...] = (
    (1, 0, False),
    (2, 0, False),
    (2, 2, False),
    (1, 0, True),
    (2, 0, True),
)


def _settings(translate: bool) -> Settings:
    store = SettingsStore(default_settings_path())
    store.load()  # 沒 load() 的 store 是預設值
    settings = store.get()
    translation = dataclasses.replace(settings.translation, enabled=translate)
    return dataclasses.replace(settings, translation=translation)


def _force_workers(workers: int) -> None:
    """讓這個行程載入的每個 ASR 模型都用 `workers` 個 CTranslate2 worker（`inter_threads`）。"""
    original = factory.create_transcriber

    def patched(*args: Any, **kwargs: Any) -> Any:
        kwargs["workers"] = workers
        return original(*args, **kwargs)

    factory.create_transcriber = patched  # type: ignore[assignment]


class VramSampler:
    """背景取樣整張卡的已用顯示記憶體（MiB）。"""

    def __init__(self) -> None:
        self._exe = find_nvidia_smi(os_name(sys.platform))
        self.samples: list[int] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def sample(self) -> int | None:
        if self._exe is None:
            return None
        usage = sample_gpu_usage(0, executable=self._exe)
        return None if usage is None else usage.vram_used_mb

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(5)

    def _loop(self) -> None:
        while not self._stop.wait(SAMPLE_SECS):
            used = self.sample()
            if used is not None:
                self.samples.append(used)


class Client:
    """一台 A：連上 B、即時送音檔、記下每句完整字幕的 e2e。"""

    def __init__(
        self,
        name: str,
        identity: Identity,
        servers: TrustStore,
        port: int,
        settings: Settings,
    ) -> None:
        self.name = name
        self.ended = threading.Event()
        self.finals: list[dict[str, Any]] = []
        self.end_state: tuple[str, str | None, str | None] | None = None
        self.final_busy: list[float] = []
        self._audio_t0 = 0.0
        self.session = RemoteClientSession(
            identity=identity,
            servers=servers,
            host="127.0.0.1",
            port=port,
            app_version=engine_version(),
            mode="media",
            settings=settings,
            on_status=self._on_status,
            on_event=self._on_event,
            capture_code=lambda exc: "capture_error",
        )

    def _on_status(
        self, state: str, detail: str | None, code: str | None, data: Any
    ) -> None:
        if state in ("idle", "error"):
            self.end_state = (state, code, detail)
            if state == "error":
                print(f"[{self.name}] error {code} {detail}", flush=True)
            self.ended.set()

    def _on_event(self, name: str, data: dict[str, Any]) -> None:
        if name == "metrics" and data.get("final_busy") is not None:
            self.final_busy.append(float(data["final_busy"]))
        if name == "subtitle" and data["is_final"] and data["original"]:
            now = time.monotonic()
            e2e = (now - self._audio_t0 - data["end_sample"] / 16000) * 1000
            self.finals.append(
                {"utterance_id": data["utterance_id"], "e2e_ms": round(e2e)}
            )
            print(
                f"[{self.name}] #{data['utterance_id']} e2e {round(e2e)} ms", flush=True
            )

    def connect(self) -> None:
        self.session.connect()

    def start(self, wav: Path) -> None:
        # 音訊位置的牆鐘時間＝開始送出的時刻＋樣本數 ÷ 16000
        self._audio_t0 = time.monotonic()
        self.session.start(FileSource(wav, realtime=True))

    def finish(self) -> None:
        if not self.ended.wait(RUN_TIMEOUT_SECS):
            print(f"[{self.name}] 逾時（{RUN_TIMEOUT_SECS:.0f} 秒）", flush=True)
        self.session.stop(5.0)


def _make_clients(
    root: Path, count: int, server_id: Identity, trust: TrustStore
) -> list[tuple[str, Identity, TrustStore]]:
    made = []
    for i in range(count):
        name = f"A{i + 1}"
        identity = load_or_create_identity(root / name)
        trust.add(identity.cert_path.read_bytes(), name)
        servers = TrustStore(root / name / "servers.json")
        servers.add(server_id.cert_path.read_bytes(), "B")
        made.append((name, identity, servers))
    return made


def run_case(clients: int, workers: int, translate: bool, wav: Path) -> dict[str, Any]:
    """在這個行程裡跑一種組合，回傳並存下結果。`workers` 0 表示用現狀的 worker 數。"""
    if workers:
        _force_workers(workers)
    settings = _settings(translate)
    vram = VramSampler()
    baseline = vram.sample()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        server_id = load_or_create_identity(root / "B")
        trust = TrustStore(root / "B" / "trusted.json")
        # 信任錨在伺服器啟動時載入：A 要先加進去（含暖機那台）
        made = _make_clients(root, clients + 1, server_id, trust)
        server = RemoteServer(
            identity=server_id,
            trust=trust,
            settings=lambda: settings,
            components=SharedSessionComponents(),
            acquire_gpu=lambda: True,
            release_gpu=lambda: None,
            host="127.0.0.1",
            port=0,
            app_version=engine_version(),
            # 暖機那場結束後模型留在模型池；保留期縮短，量測那幾場才不會被它佔名額
            retain_secs=1.0,
        )
        server.start()
        vram.start()
        try:
            # 暖機：載入模型（之後從模型池取用），量測時不含載入時間
            print("暖機（載入模型）…", flush=True)
            warm = Client(*made[0], server.port, settings)
            warm.connect()
            warm.start(WARMUP_WAV)
            warm.finish()
            print(f"暖機結束：{warm.end_state}", flush=True)
            measured = [Client(*m, server.port, settings) for m in made[1:]]
            for client in measured:
                client.connect()
            print(f"開始量測：{clients} 台同時", flush=True)
            for client in measured:
                client.start(wav)
            for client in measured:
                client.finish()
        except RemoteError as exc:
            print(f"連線失敗：{exc.code}：{exc}", flush=True)
            return {"error": exc.code}
        finally:
            vram.stop()
            server.stop()
    all_e2e = [f["e2e_ms"] for c in measured for f in c.finals]
    result = {
        "clients": clients,
        "workers": workers or "default",
        "translate": translate,
        "wav": wav.name,
        "models": {"fast": settings.asr.fast_model, "final": settings.asr.final_model},
        "compute_type": {
            "fast": settings.asr.fast_compute_type,
            "final": settings.asr.final_compute_type,
        },
        "translation_model": settings.translation.final_model if translate else None,
        "e2e_ms": _stats(all_e2e),
        "per_client": {
            c.name: {
                "finals": len(c.finals),
                "e2e_ms": _stats([f["e2e_ms"] for f in c.finals]),
                "final_busy_max": max(c.final_busy, default=None),
                "end": c.end_state,
            }
            for c in measured
        },
        "vram_mb": {
            "before": baseline,
            "peak": max(vram.samples, default=None),
            "samples": len(vram.samples),
        },
    }
    RESULTS.mkdir(exist_ok=True)
    label = f"{clients}c_w{workers or 'def'}_{'tr' if translate else 'asr'}"
    path = RESULTS / (time.strftime("%Y%m%d-%H%M%S") + f"_{label}.json")
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False), flush=True)
    print(f"結果：{path}", flush=True)
    return result


def run_all(wav: Path) -> int:
    """每種組合各開一個子行程（模型池的閒置模型不跨組合），最後印比較表。"""
    started = time.time()
    for clients, workers, translate in ALL_CASES:
        args = [
            sys.executable,
            "-X",
            "utf8",
            str(Path(__file__).resolve()),
            "--batch",
            "one",
            str(clients),
            str(workers),
            "1" if translate else "0",
            str(wav),
        ]
        print(
            f"\n=== {clients} 台、workers {workers or '現狀'}、翻譯 {translate} ===",
            flush=True,
        )
        done = subprocess.run(args, check=False, timeout=RUN_TIMEOUT_SECS * 2)
        if done.returncode != 0:
            print(f"這個組合失敗（結束碼 {done.returncode}）", flush=True)
    print_table(lambda p: p.stat().st_mtime >= started)
    return 0


def print_table(keep: Callable[[Path], bool] = lambda p: True) -> None:
    rows = []
    for path in sorted(RESULTS.glob("*.json")) if RESULTS.exists() else []:
        if not keep(path):
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if "error" in data or not data.get("e2e_ms"):
            continue
        rows.append(
            f"{data['clients']} 台  workers {data['workers']!s:7}  翻譯 {data['translate']!s:5}  "
            f"e2e 中位數 {data['e2e_ms']['median']:7.0f} ms  p90 {data['e2e_ms']['p90']:7.0f} ms  "
            f"句數 {data['e2e_ms']['n']:3}  VRAM 開始前 {data['vram_mb']['before']} → 峰值 "
            f"{data['vram_mb']['peak']} MiB  ({path.name})"
        )
    print("\n".join(rows) if rows else "（沒有結果）")


def _stats(values: list[float]) -> dict[str, float] | None:
    if not values:
        return None
    ordered = sorted(values)
    return {
        "n": len(ordered),
        "median": round(statistics.median(ordered), 1),
        "p90": round(ordered[min(len(ordered) - 1, int(len(ordered) * 0.9))], 1),
        "max": round(ordered[-1], 1),
    }


def _ask_int(prompt: str, default: int, low: int, high: int) -> int:
    while True:
        text = input(f"{prompt}[{default}]：").strip()
        if not text:
            return default
        if text.isdigit() and low <= int(text) <= high:
            return int(text)
        print(f"請輸入 {low}–{high} 的整數")


def _one_in_subprocess(clients: int, workers: int, translate: bool, wav: Path) -> None:
    args = [
        sys.executable,
        "-X",
        "utf8",
        str(Path(__file__).resolve()),
        "--batch",
        "one",
        str(clients),
        str(workers),
        "1" if translate else "0",
        str(wav),
    ]
    subprocess.run(args, check=False, timeout=RUN_TIMEOUT_SECS * 2)


def menu() -> int:
    while True:
        print(MENU)
        try:
            choice = input("請輸入編號：").strip()
        except EOFError:
            return 0
        if choice == "1":
            clients = _ask_int("同時幾台 A", 2, 1, 8)
            workers = _ask_int("CTranslate2 worker 數（0＝現狀）", 0, 0, 4)
            translate = input("要翻譯嗎？(y/N)：").strip().lower() == "y"
            _one_in_subprocess(clients, workers, translate, DEFAULT_WAV)
        elif choice == "2":
            run_all(DEFAULT_WAV)
        elif choice == "3":
            print_table()
        elif choice == "4":
            return 0


def main(argv: list[str]) -> int:
    if argv[:2] == ["--batch", "one"]:
        clients, workers, translate = int(argv[2]), int(argv[3]), argv[4] == "1"
        wav = Path(argv[5]) if len(argv) > 5 else DEFAULT_WAV
        result = run_case(clients, workers, translate, wav)
        return 0 if "error" not in result else 1
    if argv[:2] == ["--batch", "all"]:
        return run_all(Path(argv[2]) if len(argv) > 2 else DEFAULT_WAV)
    return menu()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
