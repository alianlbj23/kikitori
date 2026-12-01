"""翻譯模組的對外合約：pipeline 只透過這裡的型別使用翻譯器。

定義照抄 `docs/specs/app-architecture.md` 的 translate 一節；要改合約必須先改
架構規格。驗證放在實作端（`languages.validate_request`），因為支援哪些語言
組合取決於模型。
"""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class TranslationRequest:
    """一句要翻譯的原文。

    Attributes:
        text: 原文（一句字幕）。
        source_language: 原文語言碼，ISO 639-1（例如 "ja"）；中文為 "zh"。
        target_language: 譯文語言碼，預設 "zh-TW"。
        context: 前幾句原文（由舊到新），只供參考、不翻譯，提升連貫性。
        background: 本場資訊（v0.3 G5）：使用者填的主播名、遊戲名、直播說明等，只供參考、
            不翻譯；空字串表示沒有。只有 generic 格式放進提示詞（HY-MT、Sakura 照官方範本）。
        history: 前幾句的（原文, 譯文），由舊到新（T3）。generic 格式有歷史時改用多輪對話
            （每句一輪 user＋assistant），不再放 `context`；其他格式忽略它。空的時候與以前相同。
        prefix: 譯文已確定的開頭（T4）：模型從這段文字接著生成（assistant prefill），回傳的
            譯文以它開頭。空字串表示從頭生成。只有本機 Ollama 的 generic 格式支援。
    """

    text: str
    source_language: str
    target_language: str = "zh-TW"
    context: tuple[str, ...] = ()
    background: str = ""
    history: tuple[tuple[str, str], ...] = ()
    prefix: str = ""


class Translator(Protocol):
    """把一句原文翻成字幕用的譯文。"""

    def translate(self, request: TranslationRequest) -> str:
        """一次回傳完整譯文。"""
        ...

    def stream(self, request: TranslationRequest) -> Iterator[str]:
        """逐段回傳累積中的譯文：每次產出都是「到目前為止的完整譯文」。"""
        ...
