"""被動速度校正（docs/specs/hardware.md「效能告知與速度校正」）。

每場 session 實際的 `rtf`／`final_busy` 依（模型, 裝置, 精度）存在設定資料夾的 `speed.json`；
沒有實測時只能說「記憶體夠不夠」，不能說「順暢」。
"""

import json
import tempfile
import threading
import unittest
from datetime import UTC, datetime
from pathlib import Path

from kikitori.hardware import speed as sp


def _store(tmp: str, when: str = "2026-12-02T08:00:00+00:00") -> sp.SpeedStore:
    return sp.SpeedStore(
        Path(tmp) / sp.SPEED_FILENAME, clock=lambda: datetime.fromisoformat(when)
    )


def _sampler(
    rtf: float, busy: list[float], finals: int = sp.MIN_FINALS
) -> sp.SpeedSampler:
    sampler = sp.SpeedSampler()
    for value in busy:
        sampler.add(rtf, value, finals)
    return sampler


class SpeedFitTest(unittest.TestCase):
    def test_thresholds_match_the_load_chart(self) -> None:
        # 忙碌度與 app/src/lib/load.ts 的負荷等級相同（≥ 0.7 接近上限、≥ 0.9 跟不上）
        self.assertEqual(sp.speed_fit(0.3, 0.5), "ok")
        self.assertEqual(sp.speed_fit(0.3, 0.7), "tight")
        self.assertEqual(sp.speed_fit(0.3, 0.9), "over")
        # 即時倍率：≥ 0.7 可能跟不上、≥ 1.0 一定跟不上；取兩者較差的
        self.assertEqual(sp.speed_fit(0.7, 0.1), "tight")
        self.assertEqual(sp.speed_fit(1.0, 0.1), "over")
        self.assertEqual(sp.speed_fit(0.69, 0.69), "ok")


class SamplerTest(unittest.TestCase):
    def test_needs_enough_running_time(self) -> None:
        self.assertIsNone(_sampler(0.4, [0.5] * (sp.MIN_SAMPLES - 1)).result())
        result = _sampler(0.4, [0.5] * sp.MIN_SAMPLES).result()
        assert result is not None
        self.assertEqual(result.samples, sp.MIN_SAMPLES)
        self.assertEqual(result.rtf, 0.4)

    def test_needs_enough_final_sentences(self) -> None:
        # 只說了一兩句的 session：rtf 只是一兩句的值，忙碌度幾乎都是 0，不算一次有效樣本
        self.assertEqual(sp.MIN_FINALS, 5)
        busy = [0.5] * (sp.MIN_SAMPLES * 2)
        self.assertIsNone(_sampler(0.4, busy, finals=sp.MIN_FINALS - 1).result())
        self.assertIsNotNone(_sampler(0.4, busy, finals=sp.MIN_FINALS).result())
        # 句數取整場最大值（之後的 metrics 不會讓它變少）
        sampler = _sampler(0.4, busy, finals=sp.MIN_FINALS)
        sampler.add(0.4, 0.5, 0)
        self.assertIsNotNone(sampler.result())

    def test_busy_is_the_sustained_peak_and_rtf_the_last_median(self) -> None:
        # 忙碌度取 90 百分位（說話稀疏的時段不該把整場拉低）；rtf 已是最近 10 句的中位數，取最後一個
        sampler = sp.SpeedSampler()
        for i in range(100):
            sampler.add(0.2 + i / 1000, i / 100, i)
        sampler.add(None, None, 0)  # 還沒有完整辨識的時刻不算
        result = sampler.result()
        assert result is not None
        self.assertEqual(result.samples, 100)
        self.assertAlmostEqual(result.final_busy, 0.9, delta=0.02)
        self.assertAlmostEqual(result.rtf, 0.299, places=3)

    def test_rejects_values_out_of_range(self) -> None:
        sampler = sp.SpeedSampler()
        for _ in range(sp.MIN_SAMPLES):
            sampler.add(float("nan"), 1.5, sp.MIN_FINALS)
            sampler.add(-1.0, -0.1, sp.MIN_FINALS)
        self.assertIsNone(sampler.result())

    def test_thread_safe(self) -> None:
        sampler = sp.SpeedSampler()
        threads = [
            threading.Thread(
                target=lambda: [
                    sampler.add(0.5, 0.5, sp.MIN_FINALS) for _ in range(200)
                ]
            )
            for _ in range(4)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(10)
        result = sampler.result()
        assert result is not None
        self.assertEqual(result.samples, 800)


class StoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = self._tmp.name

    def _record(
        self, store: sp.SpeedStore, rtf: float, busy: float, threads: int | None = None
    ) -> sp.SpeedRecord:
        sample = sp.SessionSpeed(rtf=rtf, final_busy=busy, samples=60)
        return store.record(
            model="small",
            device="cpu",
            compute_type="int8",
            cpu_threads=threads,
            fast_model="base",
            sample=sample,
        )

    def test_nothing_measured_yet(self) -> None:
        store = _store(self.tmp)
        self.assertIsNone(store.get("small", "cpu", "int8"))
        self.assertEqual(store.records(), [])

    def test_first_session_is_saved_and_survives_a_restart(self) -> None:
        record = self._record(_store(self.tmp), 0.31, 0.42)
        self.assertEqual(record.sessions, 1)
        self.assertEqual(record.fit, "ok")
        again = _store(self.tmp).get("small", "cpu", "int8")
        self.assertEqual(again, record)
        data = json.loads(
            (Path(self.tmp) / sp.SPEED_FILENAME).read_text(encoding="utf-8")
        )
        self.assertEqual(data["version"], sp.FILE_VERSION)
        self.assertEqual(
            data["records"][0],
            {
                "model": "small",
                "device": "cpu",
                "compute_type": "int8",
                "cpu_threads": None,
                "fast_model": "base",
                "rtf": 0.31,
                "final_busy": 0.42,
                "sessions": 1,
                "measured_at": "2026-12-02T08:00:00+00:00",
                "recent": [[0.31, 0.42]],
            },
        )

    def test_later_sessions_use_the_median_of_the_recent_ones(self) -> None:
        store = _store(self.tmp)
        for rtf, busy in ((0.3, 0.4), (0.9, 0.95), (0.35, 0.5)):
            record = self._record(store, rtf, busy)
        self.assertEqual(record.sessions, 3)
        self.assertEqual((record.rtf, record.final_busy), (0.35, 0.5))
        for _ in range(sp.RECENT_SESSIONS + 2):
            record = self._record(store, 0.8, 0.8)
        self.assertEqual(len(record.recent), sp.RECENT_SESSIONS)
        self.assertEqual(record.fit, "tight")
        self.assertEqual(record.sessions, 3 + sp.RECENT_SESSIONS + 2)

    def test_changing_the_thread_count_starts_over(self) -> None:
        store = _store(self.tmp)
        self._record(store, 0.9, 0.95)
        record = self._record(store, 0.3, 0.4, threads=4)
        self.assertEqual(record.recent, ((0.3, 0.4),))
        self.assertEqual(record.cpu_threads, 4)
        self.assertEqual(record.sessions, 1)

    def test_each_model_device_and_precision_is_separate(self) -> None:
        store = _store(self.tmp)
        self._record(store, 0.3, 0.4)
        self.assertIsNone(store.get("small", "cuda", "int8"))
        self.assertIsNone(store.get("small", "cpu", "float32"))
        self.assertIsNone(store.get("base", "cpu", "int8"))

    def test_broken_file_is_ignored_and_replaced(self) -> None:
        path = Path(self.tmp) / sp.SPEED_FILENAME
        for raw in (
            b"{not json",
            b'{"version": 99, "records": []}',
            b"[]",
            b'{"version": 1, "records": [' + bytes([0xFF, 0xFE]) + b"]}",  # 不是 UTF-8
        ):
            with self.subTest(raw=raw):
                path.write_bytes(raw)
                with self.assertLogs(sp.logger, "WARNING"):
                    store = _store(self.tmp)
                    self.assertEqual(store.records(), [])
                self._record(store, 0.3, 0.4)
                self.assertEqual(len(_store(self.tmp).records()), 1)

    def test_invalid_records_are_dropped_one_by_one(self) -> None:
        good = {
            "model": "small",
            "device": "cpu",
            "compute_type": "int8",
            "cpu_threads": 2,
            "fast_model": "base",
            "rtf": 0.3,
            "final_busy": 0.4,
            "sessions": 2,
            "measured_at": "2026-12-01T00:00:00+00:00",
            "recent": [[0.3, 0.4]],
        }
        bad = [
            {**good, "model": "x" * 200},
            {**good, "rtf": "fast"},
            {**good, "final_busy": 3},
            {**good, "device": "metal"},
            {**good, "sessions": 0},
            {**good, "recent": "oops"},
            "not an object",
        ]
        path = Path(self.tmp) / sp.SPEED_FILENAME
        path.write_text(
            json.dumps({"version": 1, "records": [good, *bad]}), encoding="utf-8"
        )
        with self.assertLogs(sp.logger, "WARNING"):
            records = _store(self.tmp).records()
        self.assertEqual([r.to_dict() for r in records], [good])

    def test_write_failure_is_logged_and_kept_in_memory(self) -> None:
        # 存不進去（例如資料夾唯讀）不影響字幕：只記 warning（速度校正是輔助，介面不該跳錯誤
        # 提醒），這次執行期間仍回報實測值
        blocker = Path(self.tmp) / "file"
        blocker.write_text("x", encoding="utf-8")
        store = sp.SpeedStore(blocker / sp.SPEED_FILENAME)
        with self.assertLogs(sp.logger, "WARNING") as logs:
            record = self._record(store, 0.3, 0.4)
        self.assertEqual({r.levelname for r in logs.records}, {"WARNING"})
        self.assertEqual(store.get("small", "cpu", "int8"), record)


class ModelSpeedTest(unittest.TestCase):
    """`models.list`／`HostInfo` 每個模型的 `speed` 欄位。"""

    def test_not_measured_cpu_has_only_an_estimate(self) -> None:
        self.assertEqual(
            sp.model_speed("small", "cpu", "int8", None),
            {
                "measured": False,
                "device": "cpu",
                "compute_type": "int8",
                "speed_fit": None,
                "rtf": None,
                "final_busy": None,
                "sessions": 0,
                "measured_at": None,
                "estimated_cpu_latency_ms": 1360,
            },
        )

    def test_cuda_has_no_cpu_estimate(self) -> None:
        self.assertIsNone(
            sp.model_speed("small", "cuda", "float16", None)["estimated_cpu_latency_ms"]
        )

    def test_measured(self) -> None:
        record = sp.SpeedRecord(
            model="small",
            device="cpu",
            compute_type="int8",
            cpu_threads=None,
            fast_model="base",
            rtf=1.2,
            final_busy=0.97,
            sessions=2,
            measured_at=datetime(2026, 12, 2, tzinfo=UTC).isoformat(),
            recent=((1.2, 0.97),),
        )
        speed = sp.model_speed("small", "cpu", "int8", record)
        self.assertTrue(speed["measured"])
        self.assertEqual(speed["speed_fit"], "over")
        self.assertEqual((speed["rtf"], speed["final_busy"]), (1.2, 0.97))
        self.assertEqual(speed["sessions"], 2)


if __name__ == "__main__":
    unittest.main()
