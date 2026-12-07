"""公開 HTTPS 的共用信任來源；不影響遠端運算的配對憑證與 mTLS。"""

import logging
import os
import ssl
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

_MACOS_CA_FILE = "/etc/ssl/cert.pem"


def create_https_context() -> ssl.SSLContext:
    """建立驗證憑證與主機名稱的 HTTPS context，必要時載入 macOS 系統 CA。

    明確設定的 CA 來源與有效預設來源一律優先；後備只處理打包後預設路徑不存在
    的 macOS 環境。載入失敗保留原始例外，由呼叫端的連線錯誤通道回報。
    """
    context = ssl.create_default_context()
    if sys.platform == "darwin" and not any(
        key in os.environ for key in ("SSL_CERT_FILE", "SSL_CERT_DIR")
    ):
        paths = ssl.get_default_verify_paths()
        # OpenSSL 找不到預設 CA 不一定拋錯；有效 capath 也可能在握手時才載入，
        # 因此不能只依建立成功或目前 CA 數量判斷。Python 3.12 的行為依據：
        # https://docs.python.org/3.12/library/ssl.html#ssl.SSLContext.set_default_verify_paths
        if (
            paths.cafile is None
            and paths.capath is None
            and context.cert_store_stats()["x509_ca"] == 0
            and Path(_MACOS_CA_FILE).is_file()
        ):
            context.load_verify_locations(cafile=_MACOS_CA_FILE)
            logger.info("using macOS system CA for HTTPS: default CA paths unavailable")
    # urllib/http.client 的預設 context 會宣告 HTTP/1.1；自訂 context 需明確保留。
    # https://docs.python.org/3.12/library/http.client.html#http.client.HTTPSConnection
    context.set_alpn_protocols(["http/1.1"])
    return context
