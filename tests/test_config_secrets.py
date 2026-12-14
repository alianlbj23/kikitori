"""翻譯 API 金鑰的存放與解析（`kikitori.config.secrets`、`read_api_key`）。

假金鑰在執行時才組出來：原始碼裡不能出現像真金鑰的字串（gitleaks 會擋）。
"""

import json
import logging
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kikitori.config import secrets as secrets_module
from kikitori.config.secrets import (
    APP_KEY_ENV,
    MAX_KEY_CHARS,
    SecretStore,
    check_key,
    key_hint,
)
from kikitori.hardware.translation_server import read_api_key


def fake_key(*parts: str) -> str:
    """組出假金鑰（原始碼裡只有片段）。"""
    return "-".join(parts)


KEY = fake_key("sk", "unit", "test", "key", "0001", "abcd")
OTHER = fake_key("sk", "other", "test", "key", "0002", "wxyz")
ENV_KEY = fake_key("env", "test", "key", "0003")


class CheckKeyTest(unittest.TestCase):
    def test_accepts_and_trims(self):
        self.assertEqual(check_key(f"  {KEY}\n"), KEY)

    def test_rejects_bad_values_without_echoing_them(self):
        bad = [
            "",
            "   ",
            "a" * (MAX_KEY_CHARS + 1),
            KEY + "é",
            KEY[:5] + " " + KEY[5:],
            KEY + "\x00",
        ]
        for value in bad:
            with self.subTest(value=repr(value)[:20]):
                with self.assertRaises(ValueError) as ctx:
                    check_key(value)
                if isinstance(value, str) and value.strip():
                    self.assertNotIn(value.strip()[:12], str(ctx.exception))

    def test_rejects_non_strings(self):
        for value in (None, 123, b"key"):
            with self.subTest(value=value), self.assertRaises(TypeError):
                check_key(value)

    def test_hint_is_the_last_four_characters_of_long_keys(self):
        self.assertEqual(key_hint(KEY), KEY[-4:])
        self.assertIsNone(key_hint("short-key"))


class SecretStoreTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "secrets.json"
        self.store = SecretStore(self.path)

    def test_takes_the_app_key_out_of_the_environment(self):
        env = {APP_KEY_ENV: KEY, "OTHER": "x"}
        self.store.take_app_key_from(env)
        self.assertNotIn(APP_KEY_ENV, env)
        self.assertEqual(env, {"OTHER": "x"})
        self.assertEqual(self.store.stored_key(), KEY)
        self.assertEqual(self.store.source(), "app")

    def test_invalid_app_key_is_dropped_and_logged_without_the_key(self):
        env = {APP_KEY_ENV: KEY + "é"}
        with self.assertLogs("kikitori.config.secrets", logging.WARNING) as logs:
            self.store.take_app_key_from(env)
        self.assertNotIn(APP_KEY_ENV, env)
        self.assertIsNone(self.store.stored_key())
        self.assertNotIn(KEY[:12], "\n".join(logs.output))

    def test_set_and_clear_the_app_key(self):
        self.store.set_app_key(KEY)
        self.assertEqual(self.store.stored_key(), KEY)
        self.store.set_app_key(None)
        self.assertIsNone(self.store.stored_key())
        with self.assertRaises(ValueError):
            self.store.set_app_key("bad key")

    def test_file_key_round_trip(self):
        self.assertIsNone(self.store.file_key())
        self.store.save_file_key(KEY)
        self.assertEqual(
            json.loads(self.path.read_text("utf-8")), {"translation_api_key": KEY}
        )
        self.assertEqual(SecretStore(self.path).file_key(), KEY)
        self.assertEqual(self.store.source(), "file")
        if sys.platform != "win32":
            self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.store.save_file_key(None)
        self.assertFalse(self.path.exists())
        self.assertIsNone(self.store.file_key())

    def test_file_key_follows_changes_made_by_another_process(self):
        self.store.save_file_key(KEY)
        self.assertEqual(self.store.file_key(), KEY)
        SecretStore(self.path).save_file_key(OTHER)
        # 同一秒內再寫，修改時間可能相同：快取也看檔案大小與內容長度以外的 mtime_ns
        os.utime(self.path, ns=(1, 1))
        self.assertEqual(self.store.file_key(), OTHER)

    def test_app_key_wins_over_the_file_key(self):
        self.store.save_file_key(OTHER)
        self.store.set_app_key(KEY)
        self.assertEqual(self.store.stored_key(), KEY)

    def test_broken_file_is_ignored_and_logged_once(self):
        self.path.write_text('{"translation_api_key": ', encoding="utf-8")
        # 權限設成 save_file_key 寫出的 0600：否則 POSIX 上另有一則「別人讀得到」的警告
        # （test_world_readable_file_is_used_with_a_warning 專門測那一則）
        self.path.chmod(0o600)
        with self.assertLogs("kikitori.config.secrets", logging.WARNING) as logs:
            self.assertIsNone(self.store.file_key())
            self.assertIsNone(self.store.file_key())
        self.assertEqual(len(logs.output), 1, logs.output)

    def test_invalid_key_in_the_file_is_ignored_without_logging_it(self):
        self.path.write_text(
            json.dumps({"translation_api_key": KEY + " x"}), encoding="utf-8"
        )
        with self.assertLogs("kikitori.config.secrets", logging.WARNING) as logs:
            self.assertIsNone(self.store.file_key())
        self.assertNotIn(KEY[:12], "\n".join(logs.output))

    @unittest.skipIf(sys.platform == "win32", "POSIX permissions")
    def test_world_readable_file_is_used_with_a_warning(self):
        self.store.save_file_key(KEY)
        self.path.chmod(0o644)
        fresh = SecretStore(self.path)
        with self.assertLogs("kikitori.config.secrets", logging.WARNING):
            self.assertEqual(fresh.file_key(), KEY)

    def test_save_rejects_invalid_keys(self):
        with self.assertRaises(ValueError):
            self.store.save_file_key("")
        self.assertFalse(self.path.exists())

    def test_save_keeps_other_entries(self):
        self.path.write_text(json.dumps({"other": 1}), encoding="utf-8")
        self.store.save_file_key(KEY)
        self.store.save_file_key(None)
        self.assertEqual(json.loads(self.path.read_text("utf-8")), {"other": 1})


class ReadApiKeyTest(unittest.TestCase):
    """解析順序：https 時先用存起來的金鑰（app → 檔案），否則才是環境變數。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = SecretStore(Path(tmp.name) / "secrets.json")
        patcher = mock.patch.object(secrets_module, "STORE", self.store)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.env = {"KIKITORI_TRANSLATE_API_KEY": ENV_KEY}

    def read(self, base_url: str) -> str | None:
        return read_api_key(self.env, "KIKITORI_TRANSLATE_API_KEY", base_url=base_url)

    def test_stored_key_goes_to_https_services(self):
        self.store.set_app_key(KEY)
        self.assertEqual(self.read("https://api.deepseek.com"), KEY)
        self.store.set_app_key(None)
        self.store.save_file_key(OTHER)
        self.assertEqual(self.read("https://api.deepseek.com/v1"), OTHER)

    def test_stored_key_never_goes_over_plain_http(self):
        self.store.set_app_key(KEY)
        for url in (
            "http://localhost:11434/v1",
            "http://192.168.1.5:8000/v1",
            "HTTP://api.example.com",
            "",
        ):
            with self.subTest(url=url):
                self.assertEqual(self.read(url), ENV_KEY)

    def test_environment_variable_when_nothing_is_stored(self):
        self.assertEqual(self.read("https://api.deepseek.com"), ENV_KEY)
        self.env = {}
        self.assertIsNone(self.read("https://api.deepseek.com"))

    def test_without_a_variable_name_only_the_stored_key_counts(self):
        self.store.set_app_key(KEY)
        self.assertEqual(read_api_key(self.env, "", base_url="https://x.test"), KEY)
        self.assertIsNone(read_api_key(self.env, "", base_url="http://x.test"))

    def test_invalid_environment_value_still_raises(self):
        self.env = {"KIKITORI_TRANSLATE_API_KEY": "café"}
        with self.assertRaises(ValueError):
            self.read("http://localhost:11434/v1")


if __name__ == "__main__":
    unittest.main()


class TranslatorKeyTest(unittest.TestCase):
    """翻譯器每次請求都走同一個解析：https 用存起來的金鑰，錯誤訊息遮蔽兩個來源。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = SecretStore(Path(tmp.name) / "secrets.json")
        patcher = mock.patch.object(secrets_module, "STORE", self.store)
        patcher.start()
        self.addCleanup(patcher.stop)

    def translator(self, base_url: str):
        from kikitori.translate import OpenAICompatibleTranslator, TranslatorConfig

        config = TranslatorConfig(
            model="deepseek-chat",
            base_url=base_url,
            api_key_env="KIKITORI_TEST_KEY_ENV",
        )
        return OpenAICompatibleTranslator(config)

    def test_uses_the_stored_key_for_https_and_redacts_it(self):
        self.store.set_app_key(KEY)
        with mock.patch.dict(os.environ, {"KIKITORI_TEST_KEY_ENV": ENV_KEY}):
            cloud = self.translator("https://api.deepseek.com")
            self.assertEqual(cloud._api_key(), KEY)
            message = cloud._redact(f"rejected {KEY} and {ENV_KEY}")
            self.assertNotIn(KEY, message)
            self.assertNotIn(ENV_KEY, message)
            local = self.translator("http://localhost:11434/v1")
            self.assertEqual(local._api_key(), ENV_KEY)
