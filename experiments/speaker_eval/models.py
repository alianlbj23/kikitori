"""要比較的說話者向量模型：固定版本的下載清單與推論。

位於評測的模型層。產品用的 CAM++ 走產品的推論路徑（`kikitori.speakers.embedding`）；其他模型
用 sherpa-onnx 的 `SpeakerEmbeddingExtractor`，因為它依每個 ONNX 檔的 metadata 自動套用該模型的
前處理（3D-Speaker、WeSpeaker、NeMo 各不相同），不必在 app 裡先實作每一種。sherpa-onnx 只用
`uv run --with sherpa-onnx==2.0.0` 臨時帶入，不是專案依賴。

所有檔案都來自 Hugging Face 上 sherpa-onnx 作者轉好的 ONNX，固定在同一個 revision，大小與
SHA-256 取自 HF 的 LFS 紀錄（2026-12-11），下載時驗證。
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import numpy.typing as npt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from kikitori.asr.registry import ModelFile

MODELS = HERE / "data" / "models"
SHERPA_THREADS = 2
"""與產品的 `INTRA_OP_THREADS` 相同，耗時才能直接比較。"""

_REPO = "csukuangfj/speaker-embedding-models"
_REVISION = "0743f301363dec56491a490f6d6cbc9d67f9a3bf"
PRODUCT = "campplus-zh-en"
"""產品目前用的模型；它的快取就是場景切句的來源。"""
SHERPA_CONTROL = "campplus-zh-en-sherpa"
"""同一個 CAM++ 檔改走 sherpa-onnx：和產品版的差距就是前處理造成的（短於 1 秒的句子向量差異較大），
其他模型都走 sherpa，要和這個對照組比，才不會把前處理的差異算成模型的差異。"""

Embed = Callable[[npt.NDArray[np.int16]], npt.NDArray[np.float32]]


@dataclass(frozen=True)
class EvalModel:
    """一個候選模型。

    Attributes:
        key: 選單與結果檔用的名稱。
        file: 檔名、大小、SHA-256。
        license: 授權。
        data: 訓練資料（決定它對日語、直播聲線可能的表現）。
        frontend: "sherpa"（sherpa-onnx 依 metadata 做前處理）或 "fbank-cmn"（產品的 fbank
            減掉整句平均後直接餵 ONNX）。
    """

    key: str
    file: ModelFile
    license: str
    data: str
    frontend: str = "sherpa"

    @property
    def url(self) -> str:
        return f"https://huggingface.co/{_REPO}/resolve/{_REVISION}/{self.file.name}"

    @property
    def path(self) -> Path:
        return MODELS / self.file.name


_3D = "Apache-2.0（3D-Speaker，ModelScope）"
_WE = "CC BY 4.0（WeSpeaker 預訓練模型沿用 VoxCeleb 的授權）"
# WeSpeaker 的 ONNX 檔沒有 `feature_normalize_type` metadata，sherpa-onnx 2.0.0 因此不做 CMN，
# 但 WeSpeaker 訓練與推論都減掉整句平均。實測（調參組 1/5 場景、乾淨）：ResNet34-LM 的 EER
# sherpa 0.312 → fbank+CMN 0.211，CAM++-LM 0.463 → 0.218。所以這三個模型改走 fbank-cmn。
# 差異：產品的 fbank 用 povey 窗，WeSpeaker 訓練用 hamming 窗（影響應該很小，未量測）。

CANDIDATES: tuple[EvalModel, ...] = (
    EvalModel(
        PRODUCT,
        ModelFile(
            "3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx",
            28281164,
            "aa3cfc16963a10586a9393f5035d6d6b57e98d358b347f80c2a30bf4f00ceba2",
        ),
        _3D,
        "中文＋英文（3D-Speaker common advanced）",
    ),
    EvalModel(
        SHERPA_CONTROL,
        ModelFile(
            "3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx",
            28281164,
            "aa3cfc16963a10586a9393f5035d6d6b57e98d358b347f80c2a30bf4f00ceba2",
        ),
        _3D,
        "同上；同一個檔案改走 sherpa-onnx 的前處理（對照組）",
    ),
    EvalModel(
        "eres2netv2-zh",
        ModelFile(
            "3dspeaker_speech_eres2netv2_sv_zh-cn_16k-common.onnx",
            71441526,
            "bf1a75b9930474cf3389ef415e6e5d38ca96fea4a3a00f7e301d080a58ee2239",
        ),
        _3D,
        "中文 20 萬人（3D-Speaker common）",
    ),
    EvalModel(
        "eres2net-zh",
        ModelFile(
            "3dspeaker_speech_eres2net_sv_zh-cn_16k-common.onnx",
            220623485,
            "2b9c4219b25326473524f006f1a09050ac28ccaf58c1f7dbc53e7631fa2fb1df",
        ),
        _3D,
        "中文 20 萬人（3D-Speaker common，大模型）",
    ),
    EvalModel(
        "eres2net-large-3dspeaker",
        ModelFile(
            "3dspeaker_speech_eres2net_large_sv_zh-cn_3dspeaker_16k.onnx",
            116058710,
            "19547e85b6c14ec44b8add4e7cb9ce353c7e995d4f1c9ffd408176ac3a2d6895",
        ),
        _3D,
        "3D-Speaker 資料集（中文，多種錄音裝置與距離）",
    ),
    EvalModel(
        "wespeaker-campplus-lm",
        ModelFile(
            "wespeaker_en_voxceleb_CAM++_LM.onnx",
            29292687,
            "e197af7e9d473030cf486b3124149a19bf37014d0e4485e4c70c483b0ec10cb2",
        ),
        _WE,
        "VoxCeleb2（YouTube 名人訪談，多語、英語為主）",
        "fbank-cmn",
    ),
    EvalModel(
        "wespeaker-r34-lm",
        ModelFile(
            "wespeaker_en_voxceleb_resnet34_LM.onnx",
            26530550,
            "e9848563da86f263117134dfd7ad63c92355b37de492b55e325400c9d9c39012",
        ),
        _WE,
        "VoxCeleb2",
        "fbank-cmn",
    ),
    EvalModel(
        "wespeaker-r293-lm",
        ModelFile(
            "wespeaker_en_voxceleb_resnet293_LM.onnx",
            114336527,
            "f65dbc820e534eef64ae12d1e289e20244d60e60f7f00d7b092092b1c458be2e",
        ),
        _WE,
        "VoxCeleb2",
        "fbank-cmn",
    ),
    EvalModel(
        "titanet-large",
        ModelFile(
            "nemo_en_titanet_large.onnx",
            101405493,
            "d51abcf31717ef28162f26acb9d44dd4127c3d44c9b8624f699f3425daca8e77",
        ),
        "CC BY 4.0（NVIDIA NeMo）",
        "英文（VoxCeleb1/2、Fisher、Switchboard、LibriSpeech、SRE）",
    ),
)
BY_KEY = {m.key: m for m in CANDIDATES}


def download(model: EvalModel) -> Path:
    """下載並驗證（已存在且大小正確就跳過；中斷的下載會續傳）。"""
    from kikitori.asr.download import download_file

    if model.path.is_file() and model.path.stat().st_size == model.file.size:
        return model.path
    model.path.parent.mkdir(parents=True, exist_ok=True)
    print(f"downloading {model.file.name} ({model.file.size / 1e6:.0f} MB)", flush=True)
    download_file(model.url, model.path, model.file, timeout=60.0)
    return model.path


def load(key: str) -> tuple[Embed, str]:
    """回傳 (embed, 快取用的識別：模型 SHA-256 的前 16 碼，非 sherpa 前處理再加上前處理名稱)。

    產品模型需先在 app 下載；其他模型會先下載並驗證。
    """
    if key == PRODUCT:
        from kikitori.speakers.embedding import SpeakerEmbedder, create_session
        from kikitori.speakers.model import CAMPPLUS_ZH_EN, read_verified_model

        spec = CAMPPLUS_ZH_EN
        session = create_session(read_verified_model(None, spec))
        return SpeakerEmbedder(session, spec.dims).embed, spec.file.sha256
    model = BY_KEY[key]
    if model.frontend == "fbank-cmn":
        return cmn_embedder(download(model)), f"{model.file.sha256[:16]}|fbank-cmn"
    return sherpa_embedder(download(model)), model.file.sha256[:16]


def cmn_embedder(path: Path) -> Embed:
    """產品的 fbank 減掉整句平均，直接餵 ONNX（輸入 [1, T, 80]）。輸出 L2 正規化。"""
    import onnxruntime

    from kikitori.speakers.features import fbank

    options = onnxruntime.SessionOptions()
    options.inter_op_num_threads = 1
    options.intra_op_num_threads = SHERPA_THREADS
    session = onnxruntime.InferenceSession(
        str(path), sess_options=options, providers=["CPUExecutionProvider"]
    )
    name = session.get_inputs()[0].name

    def embed(audio: npt.NDArray[np.int16]) -> npt.NDArray[np.float32]:
        features = fbank(audio.astype(np.float32) / 32768.0)
        features -= features.mean(axis=0, keepdims=True)
        output = session.run(None, {name: features[None, :, :]})[0]
        vector = np.asarray(output, dtype=np.float32).reshape(-1)
        norm = float(np.linalg.norm(vector))
        if not np.isfinite(norm) or norm == 0.0:
            raise ValueError(f"{path.name} returned an invalid embedding")
        return vector / norm

    return embed


def sherpa_embedder(path: Path) -> Embed:
    """sherpa-onnx 的推論（需 `uv run --with sherpa-onnx==2.0.0`）。輸出 L2 正規化。"""
    try:
        import sherpa_onnx
    except ImportError as exc:
        raise RuntimeError(
            "run with: uv run --with sherpa-onnx==2.0.0 python -I -X utf8 "
            "experiments/speaker_eval/menu.py"
        ) from exc
    extractor = sherpa_onnx.SpeakerEmbeddingExtractor(
        sherpa_onnx.SpeakerEmbeddingExtractorConfig(
            model=str(path), num_threads=SHERPA_THREADS
        )
    )

    def embed(audio: npt.NDArray[np.int16]) -> npt.NDArray[np.float32]:
        stream = extractor.create_stream()
        stream.accept_waveform(16_000, audio.astype(np.float32) / 32768.0)
        stream.input_finished()
        vector = np.asarray(extractor.compute(stream), dtype=np.float32)
        norm = float(np.linalg.norm(vector))
        if not np.isfinite(norm) or norm == 0.0:
            raise ValueError(f"{path.name} returned an invalid embedding")
        return vector / norm

    return embed
