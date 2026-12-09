"""遠端運算 B 端的聲音來源：網路收到的音訊交給現有的 Pipeline 讀（docs/specs/remote-compute.md）。"""

import threading
import time
import unittest

import numpy as np

from kikitori.remote.source import PushSource, PushSourceOverflow


def tone(n: int, value: int = 1000) -> np.ndarray:
    return np.full(n, value, dtype=np.int16)


class PushSourceTest(unittest.TestCase):
    def test_reads_what_was_pushed_in_order(self) -> None:
        s = PushSource(max_samples=10_000)
        s.start()
        s.push(tone(100, 1))
        s.push(tone(50, 2))
        chunk = s.read(0.5)
        self.assertEqual(chunk.dtype, np.int16)
        self.assertEqual(len(chunk), 150)
        self.assertTrue(np.all(chunk[:100] == 1) and np.all(chunk[100:] == 2))
        self.assertEqual(len(s.read(0.01)), 0)  # 沒有新音訊：逾時回空陣列
        self.assertEqual(s.received_samples, 150)

    def test_read_waits_for_audio_from_another_thread(self) -> None:
        s = PushSource(max_samples=10_000)
        s.start()
        threading.Timer(0.05, lambda: s.push(tone(10))).start()
        started = time.monotonic()
        self.assertEqual(len(s.read(2.0)), 10)
        self.assertLess(time.monotonic() - started, 1.5)

    def test_close_drains_then_reports_exhausted(self) -> None:
        # Pipeline 讀到空陣列且 exhausted 為 True 時收尾最後一句並結束
        s = PushSource(max_samples=10_000)
        s.start()
        s.push(tone(30))
        s.close()
        self.assertFalse(s.exhausted)
        self.assertEqual(len(s.read(0.1)), 30)
        self.assertEqual(len(s.read(0.1)), 0)
        self.assertTrue(s.exhausted)
        with self.assertRaises(RuntimeError):
            s.push(tone(1))

    def test_stop_wakes_a_waiting_reader(self) -> None:
        s = PushSource(max_samples=10_000)
        s.start()
        threading.Timer(0.05, s.stop).start()
        started = time.monotonic()
        self.assertEqual(len(s.read(5.0)), 0)
        self.assertLess(time.monotonic() - started, 2.0)
        self.assertTrue(s.exhausted)
        s.stop()  # 可重複呼叫

    def test_overflow_is_an_error_not_silent_loss(self) -> None:
        # 丟掉音訊會讓時間軸錯位：讀的一方卡住時讓 session 失敗，而不是悄悄丟資料
        s = PushSource(max_samples=100)
        s.start()
        s.push(tone(80))
        with self.assertRaises(PushSourceOverflow):
            s.push(tone(30))
        self.assertEqual(len(s.read(0.1)), 80)

    def test_before_start_the_oldest_audio_makes_room(self) -> None:
        # 運算主機還在載入模型（冷啟動可能超過緩衝上限）：沒人在讀不代表卡住，
        # 只留最新的音訊，不讓這場失敗
        s = PushSource(max_samples=100)
        s.push(tone(60, 1))
        s.push(tone(60, 2))
        s.push(tone(30, 3))
        self.assertEqual(s.received_samples, 150)  # A 的時間軸照算
        self.assertEqual(s.dropped_samples, 50)
        s.start()
        chunk = s.read(0.1)
        self.assertEqual(len(chunk), 100)
        # 留下的是最後 100 個樣本：第一段只剩結尾 10 個
        self.assertTrue(np.all(chunk[:10] == 1))
        self.assertTrue(np.all(chunk[10:70] == 2) and np.all(chunk[70:] == 3))

    def test_a_push_longer_than_the_limit_keeps_its_tail(self) -> None:
        s = PushSource(max_samples=100)
        s.push(np.arange(130, dtype=np.int16))
        self.assertEqual(s.dropped_samples, 30)
        s.start()
        self.assertEqual(s.read(0.1).tolist(), list(range(30, 130)))

    def test_after_start_nothing_is_dropped(self) -> None:
        # 開始讀之後緩衝滿了才是真的跟不上：照舊讓 session 失敗，丟掉的樣本數不再變
        s = PushSource(max_samples=100)
        s.push(tone(120))
        s.start()
        s.push(tone(0))  # 空的不算
        with self.assertRaises(PushSourceOverflow):
            s.push(tone(1))
        self.assertEqual(s.dropped_samples, 20)

    def test_rejects_bad_audio(self) -> None:
        s = PushSource(max_samples=100)
        s.start()
        for bad in (np.zeros(10, dtype=np.float32), np.zeros((2, 5), dtype=np.int16)):
            with (
                self.subTest(dtype=bad.dtype, shape=bad.shape),
                self.assertRaises(ValueError),
            ):
                s.push(bad)
        with self.assertRaises(ValueError):
            PushSource(max_samples=0)
        s.push(np.zeros(0, dtype=np.int16))  # 空的不算錯
        self.assertEqual(s.received_samples, 0)


if __name__ == "__main__":
    unittest.main()
