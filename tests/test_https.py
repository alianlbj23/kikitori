"""公開 HTTPS 的信任來源測試；模擬 macOS 路徑，不讀取任何憑證檔。"""

import ssl
import unittest
from unittest import mock

from kikitori.https import create_https_context


class HttpsContextTest(unittest.TestCase):
    def setUp(self) -> None:
        # 真正的空 context 可驗證安全屬性，CA 載入則隔離於系統憑證與網路。
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.default = self.enterContext(
            mock.patch(
                "kikitori.https.ssl.create_default_context", return_value=self.context
            )
        )
        self.platform = self.enterContext(
            mock.patch("kikitori.https.sys.platform", "darwin")
        )
        self.enterContext(mock.patch.dict("os.environ", {}, clear=True))
        self.paths = self.enterContext(
            mock.patch(
                "kikitori.https.ssl.get_default_verify_paths",
                return_value=ssl.DefaultVerifyPaths(
                    None,
                    None,
                    "SSL_CERT_FILE",
                    "/build/cert.pem",
                    "SSL_CERT_DIR",
                    "/build/certs",
                ),
            )
        )
        self.exists = self.enterContext(
            mock.patch("kikitori.https.Path.is_file", return_value=True)
        )
        self.load = self.enterContext(
            mock.patch.object(ssl.SSLContext, "load_verify_locations")
        )
        self.alpn = self.enterContext(
            mock.patch.object(ssl.SSLContext, "set_alpn_protocols")
        )

    def test_missing_macos_default_paths_load_system_ca(self) -> None:
        context = create_https_context()
        self.assertIs(context, self.context)
        self.load.assert_called_once_with(cafile="/etc/ssl/cert.pem")
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        self.alpn.assert_called_once_with(["http/1.1"])

    def test_existing_default_file_or_directory_preserves_trust(self) -> None:
        for field, value in (("cafile", "/custom/ca.pem"), ("capath", "/custom/certs")):
            with self.subTest(field=field):
                self.paths.return_value = self.paths.return_value._replace(
                    **{field: value}
                )
                self.assertIs(create_https_context(), self.context)
                self.load.assert_not_called()
                self.exists.assert_not_called()
                self.paths.return_value = self.paths.return_value._replace(
                    **{field: None}
                )

    def test_explicit_ca_environment_is_not_overridden_even_if_empty(self) -> None:
        for key in ("SSL_CERT_FILE", "SSL_CERT_DIR"):
            for value in ("/explicit/not-present", ""):
                with (
                    self.subTest(key=key, empty=not value),
                    mock.patch.dict("os.environ", {key: value}),
                ):
                    self.assertIs(create_https_context(), self.context)
                    self.load.assert_not_called()
                    self.exists.assert_not_called()

    def test_loaded_ca_is_not_replaced_when_paths_are_missing(self) -> None:
        with mock.patch.object(
            ssl.SSLContext, "cert_store_stats", return_value={"x509_ca": 1}
        ):
            self.assertIs(create_https_context(), self.context)
        self.load.assert_not_called()
        self.exists.assert_not_called()

    def test_missing_system_ca_preserves_certificate_verification(self) -> None:
        self.exists.return_value = False
        context = create_https_context()
        self.load.assert_not_called()
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)

    def test_other_platforms_do_not_inspect_macos_ca(self) -> None:
        for platform in ("win32", "linux"):
            with (
                self.subTest(platform=platform),
                mock.patch("kikitori.https.sys.platform", platform),
            ):
                self.assertIs(create_https_context(), self.context)
                self.paths.assert_not_called()
                self.exists.assert_not_called()
                self.load.assert_not_called()
        self.assertEqual(self.alpn.call_count, 2)

    def test_ca_loading_errors_propagate_without_disabling_verification(self) -> None:
        for error in (
            ssl.SSLError("invalid CA data"),
            PermissionError("CA unavailable"),
        ):
            with self.subTest(error=type(error).__name__):
                self.load.side_effect = error
                with self.assertRaises(type(error)) as raised:
                    create_https_context()
                self.assertIs(raised.exception, error)
                self.assertEqual(self.context.verify_mode, ssl.CERT_REQUIRED)
                self.assertTrue(self.context.check_hostname)

    def test_default_context_error_is_not_hidden_by_fallback(self) -> None:
        error = ssl.SSLError("explicit trust store is invalid")
        self.default.side_effect = error
        with self.assertRaises(ssl.SSLError) as raised:
            create_https_context()
        self.assertIs(raised.exception, error)
        self.load.assert_not_called()


if __name__ == "__main__":
    unittest.main()
