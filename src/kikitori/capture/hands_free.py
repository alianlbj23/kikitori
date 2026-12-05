"""藍牙耳機「免持（HFP／HSP）」端點的判斷：只看裝置名稱與原生 id 的純函式。

位於各平台後端（`_wasapi_backend.py`、`_soundcard_backend.py`）之下，給 `DeviceInfo.hands_free`
與 `DeviceInfo.stereo_device_id`（介面建議改選的同一副耳機立體聲端點）用。為什麼需要：有程式開啟藍牙耳機的免持端點（或它的麥克風）時，
系統會把整副耳機從 A2DP（立體聲）切成通話模式（單聲道窄頻），使用者看影片的音質跟著變差。
系統 API 沒有直接說「這是藍牙免持端點」，PortAudio／soundcard 也只給名稱與 id，所以靠命名特徵判斷。
規則與關鍵字的理由見 `docs/specs/capture.md` 的「藍牙耳機與免持端點」。
"""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from kikitori.capture.types import DeviceKind

# Windows 的藍牙音訊驅動把服務名稱（"Hands-Free"、"Hands-Free AG Audio"）原樣接在裝置名稱後，
# 各語系都不翻譯（zh-TW Windows 11 實機：「耳機 (WH-1000XM5 Hands-Free)」）；其餘是各語系
# 「免持」的說法，給可能被翻譯的驅動或 Linux 的描述用。都夠特定，出現在哪裡都算。
# U+2010：名稱裡的不換行連字號（U+2011）經 NFKC 會變成它，不是 ASCII 的 "-"。
_HANDS_FREE_MARKER = re.compile(
    r"hands[\s\-‐]?free|免持|免提|ハンズフリー|핸즈프리|freisprech|mains[\s-]libres"
    r"|manos\s+libres|mãos\s+livres|แฮนด์ฟรี|rảnh\s+tay|bebas\s+genggam"
)

# 麥克風端點的「外型」字樣（括號前那段）恰好是耳機本身時，代表它是耳機的麥克風；Windows 把藍牙
# 耳機的麥克風這樣命名（實機：「耳機 (WH-1000XM5)」），有線耳麥則多是「耳麥式麥克風」
# 「Headset Microphone」這類，所以要求整段完全相等。只用在麥克風：播放端的「耳機 (…)」是立體聲。
_HEADSET_MIC_FORMS = frozenset(
    {
        # 「Headset」
        "headset",
        "頭戴式耳機",
        "头戴式耳机",
        "耳麦",
        "ヘッドセット",
        "헤드셋",
        "головной телефон",
        "гарнитура",
        # 「Headphones」：zh-TW Windows 11 的藍牙耳機麥克風就叫「耳機」
        "耳機",
        "耳机",
        "headphones",
        "ヘッドホン",
        "헤드폰",
        "kopfhörer",
        "наушники",
    }
)

# PulseAudio／PipeWire 的藍牙裝置名稱帶 profile：headset_head_unit、handsfree_head_unit、
# headset-head-unit(-msbc/-cvsd)、audio_gateway；舊版也有 hsp／hfp 字樣。
_PULSE_HANDS_FREE = re.compile(
    r"head[_-]?unit|hands[_-]?free|audio[_-]?gateway|(?:^|[._-])h[fs]p(?:$|[._-])"
)
# 藍牙的輸入端（PipeWire `bluez_input.*`、PulseAudio `bluez_source.*`）在 A2DP 模式下不存在，
# 有它就是免持模式的麥克風；錄它也會讓 WirePlumber 自動切到免持模式。A2DP source 是手機把聲音
# 送進電腦（電腦當喇叭），不是耳機。
_PULSE_BT_INPUT = re.compile(r"^bluez_(?:input|source)\.")
_BT_ADDRESS = re.compile(r"((?:[0-9a-f]{2}[_:]){5}[0-9a-f]{2})")

_LOOPBACK_SUFFIX = re.compile(r"\s*\[loopback\]\s*$")
_FORM_AND_INNER = re.compile(r"^([^()]*)\((.*)\)\s*$")
# 同一副耳機不同端點的名稱差在這些字樣（"Stereo" 是 Windows 10 立體聲端點的後綴）。
_PROFILE_WORDS = re.compile(
    r"hands[\s\-‐]?free(?:\s+ag\s+audio)?|\bag\s+audio\b|\bstereo\b|"
    + _HANDS_FREE_MARKER.pattern
)
# Windows 為同名裝置加的「2- 」前綴。
_DUPLICATE_PREFIX = re.compile(r"^\d+-\s*")


@dataclass(frozen=True)
class Endpoint:
    """判斷用的端點描述。

    `native_id` 只放 PulseAudio／PipeWire 的 source 名稱（Linux）；Windows 的原生 id 就是名稱，
    macOS 的是不含資訊的數字，兩者都傳空字串。
    """

    name: str
    kind: DeviceKind
    native_id: str = ""


def _normalize(text: str) -> str:
    # NFKC：全形括號與 macOS 的 NFD 名稱都轉成同一種寫法再比對。
    return unicodedata.normalize("NFKC", text).casefold()


def _split_name(name: str) -> tuple[str | None, str]:
    """回傳（括號前的外型字樣或 None, 括號內的裝置名稱或整個名稱），已去掉 "[Loopback]"。"""
    text = _LOOPBACK_SUFFIX.sub("", _normalize(name)).strip()
    match = _FORM_AND_INNER.match(text)
    if match is None:
        return None, text
    return match.group(1).strip(), match.group(2).strip()


def is_hands_free_endpoint(endpoint: Endpoint) -> bool:
    """只看這個端點本身的名稱與原生 id，是否為藍牙耳機的免持端點（或免持模式的麥克風）。

    同一副耳機的其他端點能提供的線索（例如名稱看不出來的藍牙麥克風）由 `hands_free_flags()` 補上。
    """
    if endpoint.native_id:
        native = _normalize(endpoint.native_id)
        if _PULSE_HANDS_FREE.search(native):
            return True
        if _PULSE_BT_INPUT.match(native) and "a2dp" not in native:
            return True
    form, _ = _split_name(endpoint.name)
    if _HANDS_FREE_MARKER.search(_normalize(endpoint.name)):
        return True
    return endpoint.kind == "microphone" and form in _HEADSET_MIC_FORMS


def headset_key(endpoint: Endpoint) -> str:
    """辨認「同一副耳機」的鍵：原生 id 有藍牙位址就用位址，否則用去掉外型與 profile 字樣的名稱。

    名稱沒有可比對的內容時回傳空字串（呼叫端不得拿空字串配對）。
    """
    address = _BT_ADDRESS.search(_normalize(endpoint.native_id))
    if address is not None:
        return address.group(1).replace("_", ":")
    _, inner = _split_name(endpoint.name)
    inner = _PROFILE_WORDS.sub(" ", inner)
    inner = _DUPLICATE_PREFIX.sub("", inner.strip())
    return " ".join(inner.split())


def hands_free_flags(endpoints: Sequence[Endpoint]) -> list[bool]:
    """每個端點是否為免持端點；與 `endpoints` 同順序。

    除了 `is_hands_free_endpoint()`，麥克風若與某個免持端點屬於同一副耳機也算：德文、英文等語系的
    藍牙麥克風可能只叫「Mikrofon (WH-1000XM5)」，但開它一樣會把耳機切到通話模式。
    """
    own = [is_hands_free_endpoint(e) for e in endpoints]
    keys = [headset_key(e) for e in endpoints]
    hands_free_keys = {k for k, flag in zip(keys, own, strict=True) if flag and k}
    return [
        flag or (e.kind == "microphone" and bool(k) and k in hands_free_keys)
        for e, k, flag in zip(endpoints, keys, own, strict=True)
    ]


def stereo_alternative(
    endpoints: Sequence[Endpoint], hands_free: Sequence[bool], target: int
) -> int | None:
    """`endpoints[target]` 是免持端點時，同一副耳機、同類型的非免持端點索引；沒有就 None。

    `hands_free` 是 `hands_free_flags(endpoints)` 的結果。長度不符拋 `ValueError`，索引超出範圍拋
    `IndexError`。
    """
    if len(hands_free) != len(endpoints):
        raise ValueError(
            f"hands_free has {len(hands_free)} flags for {len(endpoints)} endpoints"
        )
    if not 0 <= target < len(endpoints):
        raise IndexError(f"endpoint index out of range: {target}")
    if not hands_free[target]:
        return None
    wanted = endpoints[target]
    key = headset_key(wanted)
    if not key:
        return None
    for i, e in enumerate(endpoints):
        if (
            i != target
            and not hands_free[i]
            and e.kind == wanted.kind
            and headset_key(e) == key
        ):
            return i
    return None


def stereo_alternatives(
    endpoints: Sequence[Endpoint], hands_free: Sequence[bool]
) -> list[int | None]:
    """每個端點的 `stereo_alternative()`；與 `endpoints` 同順序，非免持端點為 None。"""
    return [stereo_alternative(endpoints, hands_free, i) for i in range(len(endpoints))]
