"""藍牙耳機免持端點判斷的測試：名稱與 PulseAudio id 的特徵、同一副耳機的比對、立體聲替代。

裝置名稱取自實機（zh-TW Windows 11 + WH-1000XM5）與各語系 Windows 常見的命名。
"""

import unittest

from kikitori.capture.hands_free import (
    Endpoint,
    hands_free_flags,
    headset_key,
    is_hands_free_endpoint,
    stereo_alternative,
    stereo_alternatives,
)


def loop(name: str, native_id: str = "") -> Endpoint:
    return Endpoint(name, "loopback", native_id)


def mic(name: str, native_id: str = "") -> Endpoint:
    return Endpoint(name, "microphone", native_id)


class IsHandsFreeEndpointTest(unittest.TestCase):
    def test_windows_hands_free_names_in_any_language(self) -> None:
        for name in (
            "耳機 (WH-1000XM5 Hands-Free) [Loopback]",  # zh-TW Windows 11 實機
            "Headset (WH-1000XM4 Hands-Free AG Audio) [Loopback]",  # Windows 10
            "Headset (AirPods Pro Hands-Free)",
            "ヘッドセット (WF-1000XM3 Hands-Free AG Audio)",
            "headset (jabra handsfree)",
            "Headset (Buds Hands‑Free)",  # 不換行連字號（NFKC 後是 U+2010）
            "Kopfhörer (Freisprechen Galaxy Buds)",
            "耳機 (Galaxy Buds 免持)",
            "耳机 (Galaxy Buds 免提)",
        ):
            with self.subTest(name=name):
                self.assertTrue(is_hands_free_endpoint(loop(name)))
                self.assertTrue(is_hands_free_endpoint(mic(name)))

    def test_stereo_and_ordinary_outputs_are_not_hands_free(self) -> None:
        for name in (
            "耳機 (WH-1000XM5) [Loopback]",
            "Headphones (WH-1000XM4 Stereo) [Loopback]",
            "ヘッドホン (WF-1000XM3 Stereo) [Loopback]",
            "喇叭 (4- Sum-16) [Loopback]",
            "Speakers (Corsair VOID Wireless Gaming Headset) [Loopback]",
            # 有線耳麥的輸出：只有「Headset」字樣不算（播放端只在名稱帶 Hands-Free 時才算）
            "Headset (Jabra Evolve 20) [Loopback]",
            "頭戴式耳機 (USB Audio) [Loopback]",
        ):
            with self.subTest(name=name):
                self.assertFalse(is_hands_free_endpoint(loop(name)))

    def test_bluetooth_headset_microphones_by_form_factor(self) -> None:
        for name in (
            "耳機 (WH-1000XM5)",  # zh-TW Windows 11 實機：藍牙耳機的麥克風
            "Headset (WH-1000XM5)",
            "頭戴式耳機 (AirPods)",
            "头戴式耳机 (AirPods)",
            "ヘッドセット (AirPods)",
            "헤드셋 (Galaxy Buds2)",
            "Головной телефон (AirPods)",
        ):
            with self.subTest(name=name):
                self.assertTrue(is_hands_free_endpoint(mic(name)))

    def test_ordinary_and_wired_microphones_are_not_hands_free(self) -> None:
        for name in (
            "麥克風 (4- Sum-16)",
            "耳麥式麥克風 (DualSense Wireless Controller)",  # zh-TW 實機：有線耳麥
            "Headset Microphone (Realtek(R) Audio)",
            "Headset Earphone (HyperX Cloud Stinger)",
            "Microphone (Logitech BRIO)",
            "Headset Mic",
            "MacBook Pro Microphone",
            "",
        ):
            with self.subTest(name=name):
                self.assertFalse(is_hands_free_endpoint(mic(name)))

    def test_pulseaudio_and_pipewire_profiles(self) -> None:
        for native_id in (
            "bluez_sink.AC_80_0A_12_34_56.headset_head_unit.monitor",
            "bluez_sink.AC_80_0A_12_34_56.handsfree_head_unit.monitor",
            "bluez_output.AC_80_0A_12_34_56.headset-head-unit.monitor",
            "bluez_source.AC_80_0A_12_34_56.headset_head_unit",
        ):
            with self.subTest(native_id=native_id):
                self.assertTrue(is_hands_free_endpoint(loop("WH-1000XM5", native_id)))
        # 藍牙麥克風本身：開它會讓 WirePlumber／PulseAudio 把耳機切到免持模式
        self.assertTrue(
            is_hands_free_endpoint(mic("WH-1000XM5", "bluez_input.AC_80_0A_12_34_56.0"))
        )
        for native_id in (
            "bluez_sink.AC_80_0A_12_34_56.a2dp_sink.monitor",
            "bluez_output.AC_80_0A_12_34_56.1.monitor",
            # 手機透過 A2DP 把聲音送進電腦：不是耳機
            "bluez_source.AC_80_0A_12_34_56.a2dp_source",
            "alsa_output.pci.analog-stereo.monitor",
            "alsa_input.pci.analog-stereo",
        ):
            with self.subTest(native_id=native_id):
                self.assertFalse(is_hands_free_endpoint(mic("WH-1000XM5", native_id)))


class HeadsetKeyTest(unittest.TestCase):
    def test_same_headset_regardless_of_profile_and_form_factor(self) -> None:
        keys = {
            headset_key(loop("耳機 (WH-1000XM5) [Loopback]")),
            headset_key(loop("耳機 (WH-1000XM5 Hands-Free) [Loopback]")),
            headset_key(mic("耳機 (WH-1000XM5)")),
            headset_key(loop("Headphones (WH-1000XM5 Stereo) [Loopback]")),
            headset_key(loop("Headset (WH-1000XM5 Hands-Free AG Audio) [Loopback]")),
            headset_key(loop("耳機 (2- WH-1000XM5) [loopback]")),
        }
        self.assertEqual(keys, {"wh-1000xm5"})

    def test_different_headsets_differ(self) -> None:
        self.assertNotEqual(
            headset_key(loop("耳機 (WH-1000XM5) [Loopback]")),
            headset_key(loop("耳機 (WH-1000XM4 Hands-Free) [Loopback]")),
        )

    def test_bluetooth_address_wins_over_name(self) -> None:
        a2dp = loop(
            "Monitor of WH-1000XM5", "bluez_sink.AC_80_0A_12_34_56.a2dp_sink.monitor"
        )
        hfp = loop(
            "Monitor of Headset",
            "bluez_sink.ac:80:0a:12:34:56.headset_head_unit.monitor",
        )
        self.assertEqual(headset_key(a2dp), headset_key(hfp))
        self.assertEqual(headset_key(a2dp), "ac:80:0a:12:34:56")

    def test_name_without_parentheses(self) -> None:
        self.assertEqual(headset_key(mic("  AirPods   Pro Hands-Free ")), "airpods pro")


class HandsFreeFlagsTest(unittest.TestCase):
    def test_microphone_of_a_hands_free_headset_is_flagged(self) -> None:
        # 英文、德文等語系的藍牙麥克風名稱可能看不出是耳機；同一副耳機有免持端點就算
        endpoints = [
            loop("Kopfhörer (WH-1000XM5) [Loopback]"),
            loop("Kopfhörer (WH-1000XM5 Hands-Free) [Loopback]"),
            mic("Mikrofon (WH-1000XM5)"),
            mic("Mikrofon (Realtek(R) Audio)"),
        ]
        self.assertEqual(hands_free_flags(endpoints), [False, True, True, False])

    def test_stereo_loopback_of_the_same_headset_stays_stereo(self) -> None:
        endpoints = [
            loop("耳機 (WH-1000XM5) [Loopback]"),
            loop("耳機 (WH-1000XM5 Hands-Free) [Loopback]"),
        ]
        self.assertEqual(hands_free_flags(endpoints), [False, True])

    def test_empty(self) -> None:
        self.assertEqual(hands_free_flags([]), [])


class StereoAlternativeTest(unittest.TestCase):
    endpoints = (
        loop("喇叭 (4- Sum-16) [Loopback]"),
        loop("耳機 (WH-1000XM5 Hands-Free) [Loopback]"),
        mic("耳機 (WH-1000XM5)"),
        loop("耳機 (WH-1000XM5) [Loopback]"),
        loop("耳機 (WH-1000XM4) [Loopback]"),
    )

    def test_finds_the_stereo_endpoint_of_the_same_headset(self) -> None:
        flags = hands_free_flags(self.endpoints)
        self.assertEqual(stereo_alternative(self.endpoints, flags, 1), 3)

    def test_none_when_the_headset_has_no_stereo_endpoint(self) -> None:
        endpoints = [
            loop("喇叭 (4- Sum-16) [Loopback]"),
            loop("Headset (WH-1000XM4 Hands-Free AG Audio) [Loopback]"),
        ]
        self.assertIsNone(stereo_alternative(endpoints, hands_free_flags(endpoints), 1))

    def test_none_for_endpoints_that_are_not_hands_free(self) -> None:
        flags = hands_free_flags(self.endpoints)
        self.assertIsNone(stereo_alternative(self.endpoints, flags, 0))
        self.assertIsNone(stereo_alternative(self.endpoints, flags, 3))

    def test_every_endpoint_at_once(self) -> None:
        flags = hands_free_flags(self.endpoints)
        self.assertEqual(
            stereo_alternatives(self.endpoints, flags), [None, 3, None, None, None]
        )

    def test_rejects_mismatched_lengths_and_bad_index(self) -> None:
        with self.assertRaises(ValueError):
            stereo_alternative(self.endpoints, [False], 0)
        with self.assertRaises(IndexError):
            stereo_alternative(self.endpoints, hands_free_flags(self.endpoints), 9)


if __name__ == "__main__":
    unittest.main()
