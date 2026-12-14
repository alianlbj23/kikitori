"""翻譯 API 金鑰的存放（config 模組的機密層；docs/specs/translation-api-key.md）。

使用者在 app 裡填的金鑰只存在他自己的機器，絕不進設定檔、log 或 repo：

- **app 金鑰**：桌面 app 從系統鑰匙圈讀出，啟動引擎時放在環境變數 `APP_KEY_ENV` 交過來；
  引擎啟動時就取出（`take_app_key_from`），之後開的子程序不會繼承。執行中換金鑰走引擎指令
  `secrets.set_translation_key`（`set_app_key`）。
- **檔案金鑰**：設定資料夾的 `secrets.json`，給沒有桌面環境的運算主機（`kikitori host` 的選單寫入）。

送不送、送哪一把由 `hardware.translation_server.read_api_key` 決定（只送往 https）；
這裡只負責保管與驗證。
"""

import json
import logging
import os
import stat
import sys
import tempfile
import threading
from collections.abc import Mapping, MutableMapping
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from kikitori.config.paths import default_settings_path

APP_KEY_ENV = "KIKITORI_APP_TRANSLATE_KEY"
"""桌面 app 啟動引擎時放金鑰的環境變數（引擎一啟動就取出）。"""
SECRETS_FILENAME = "secrets.json"
FILE_FIELD = "translation_api_key"
MAX_KEY_CHARS = 512
HINT_MIN_CHARS = 12
"""金鑰至少這麼長才顯示最後 4 碼；太短的金鑰露 4 碼等於露一大半。"""

KeySource = Literal["app", "file"]

logger = logging.getLogger(__name__)


def check_key(value: object) -> str:
    """驗證並去頭尾空白；回傳可放進 HTTP 標頭的金鑰。

    Raises:
        TypeError: 不是字串。
        ValueError: 空的、超過 `MAX_KEY_CHARS`、或含 ASCII 可見字元以外的字元（訊息不含金鑰本身）。
    """
    if not isinstance(value, str):
        raise TypeError("api key must be a string")
    key = value.strip()
    if not key:
        raise ValueError("api key is empty")
    if len(key) > MAX_KEY_CHARS:
        raise ValueError(f"api key is longer than {MAX_KEY_CHARS} characters")
    if not all("!" <= ch <= "~" for ch in key):
        raise ValueError("api key may only contain visible ASCII characters")
    return key


def key_hint(key: str) -> str | None:
    """介面顯示用的最後 4 碼；金鑰太短時 None。"""
    return key[-4:] if len(key) >= HINT_MIN_CHARS else None


def default_secrets_path() -> Path:
    """`secrets.json` 的位置：與 `settings.json` 同一個設定資料夾。"""
    return default_settings_path().parent / SECRETS_FILENAME


class SecretStore:
    """一個行程內的翻譯金鑰：app 金鑰（記憶體）優先，其次是 `secrets.json`。執行緒安全。"""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._app_key: str | None = None
        # (mtime_ns, size) → 讀到的金鑰；主機選單或別的行程改了檔案就重讀
        self._file_cache: tuple[tuple[int, int], str | None] | None = None
        self._warned: set[str] = set()

    @property
    def path(self) -> Path:
        """`secrets.json` 的路徑（沒指定時第一次用到才決定，跟著 `KIKITORI_CONFIG_DIR`）。"""
        if self._path is None:
            self._path = default_secrets_path()
        return self._path

    def take_app_key_from(self, env: MutableMapping[str, str]) -> None:
        """從環境變數取出 app 交來的金鑰（一律移除該變數）；不合格時記警告、不採用。"""
        raw = env.pop(APP_KEY_ENV, None)
        if raw is None:
            return
        try:
            key = check_key(raw)
        except ValueError as exc:
            logger.warning("ignoring the API key passed by the app: %s", exc)
            return
        with self._lock:
            self._app_key = key

    def set_app_key(self, key: str | None) -> None:
        """換掉或清除 app 金鑰（引擎指令 `secrets.set_translation_key`）。

        Raises:
            ValueError: 金鑰不合格（見 `check_key`）；原本的金鑰不變。
        """
        checked = None if key is None else check_key(key)
        with self._lock:
            self._app_key = checked

    def file_key(self) -> str | None:
        """`secrets.json` 裡的金鑰；沒有檔案、壞掉或金鑰不合格時 None（記一次警告）。"""
        path = self.path
        try:
            info = path.stat()
        except FileNotFoundError:
            with self._lock:
                self._file_cache = None
            return None
        except OSError as exc:
            self._warn_once("stat", "cannot read %s: %s", path, exc)
            return None
        stamp = (info.st_mtime_ns, info.st_size)
        with self._lock:
            if self._file_cache is not None and self._file_cache[0] == stamp:
                return self._file_cache[1]
        key = self._read_file(path, info.st_mode)
        with self._lock:
            self._file_cache = (stamp, key)
        return key

    def _read_file(self, path: Path, mode: int) -> str | None:
        if sys.platform != "win32" and stat.S_IMODE(mode) & 0o077:
            self._warn_once(
                "mode",
                "%s can be read by other users; run `chmod 600` on it",
                path,
            )
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            self._warn_once("read", "ignoring %s: %s", path, type(exc).__name__)
            return None
        value = data.get(FILE_FIELD) if isinstance(data, dict) else None
        if value is None:
            return None
        try:
            return check_key(value)
        except (TypeError, ValueError) as exc:
            self._warn_once("key", "ignoring the API key in %s: %s", path, exc)
            return None

    def save_file_key(self, key: str | None) -> None:
        """寫入或刪除 `secrets.json` 的金鑰（暫存檔＋取代；POSIX 權限 0600）；保留檔內其他欄位。

        Raises:
            ValueError: 金鑰不合格（見 `check_key`）。
            OSError: 寫不進設定資料夾。
        """
        checked = None if key is None else check_key(key)
        path = self.path
        data: dict[str, object] = {}
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as exc:
            # 壞掉的檔案直接蓋掉：裡面只會有我們寫的金鑰
            logger.warning("replacing unreadable %s: %s", path, type(exc).__name__)
        if checked is None:
            data.pop(FILE_FIELD, None)
        else:
            data[FILE_FIELD] = checked
        if not data:
            path.unlink(missing_ok=True)
        else:
            _write_private(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        with self._lock:
            self._file_cache = None
            self._warned.clear()

    def stored_key(self) -> str | None:
        """存起來的金鑰：app 金鑰優先，其次是檔案金鑰。"""
        with self._lock:
            app_key = self._app_key
        return app_key if app_key is not None else self.file_key()

    def source(self) -> KeySource | None:
        """`stored_key()` 來自哪裡（介面與主機選單顯示用）。"""
        with self._lock:
            if self._app_key is not None:
                return "app"
        return "file" if self.file_key() is not None else None

    def _warn_once(self, kind: str, message: str, *args: object) -> None:
        with self._lock:
            if kind in self._warned:
                return
            self._warned.add(kind)
        logger.warning(message, *args)


def _write_private(path: Path, text: str) -> None:
    """只有擁有者讀得到的檔案：先在同資料夾寫暫存檔（建立時就是 0600）再取代。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".secrets-", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        if sys.platform != "win32":
            os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def resolve_api_key(
    env: Mapping[str, str], api_key_env: str, *, base_url: str
) -> str | None:
    """這次請求要送的金鑰（docs/specs/translation-api-key.md「解析順序」）。

    `base_url` 是 https 時先用存起來的金鑰（app → `secrets.json`）；都沒有、或不是 https
    時才讀環境變數 `api_key_env`（空字串表示不讀）。存起來的金鑰只送往 https：切回本機
    Ollama 或區網的 http 伺服器時，不會把雲端服務的金鑰以明文送出去。

    Raises:
        ValueError: 環境變數的值含非 ASCII 或控制字元（不能放進 HTTP 標頭）。
    """
    if urlsplit(base_url.strip()).scheme.lower() == "https":
        stored = STORE.stored_key()
        if stored is not None:
            return stored
    if not api_key_env:
        return None
    key = env.get(api_key_env, "").strip()
    if not key:
        return None
    if not key.isascii() or not key.isprintable():
        raise ValueError(f"environment variable {api_key_env} has invalid characters")
    return key


STORE = SecretStore()
"""這個行程的金鑰（引擎、運算主機各一份）。測試以 `mock.patch.object` 換成暫存路徑的實例。"""
