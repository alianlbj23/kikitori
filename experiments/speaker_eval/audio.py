"""合成場景的音訊與說話者向量快取。

把 `scenes.py` 排好的場景拼成音訊（YODAS 日語片段＋MUSAN 背景音樂），用產品的切句器切句，
再用產品的 CAM++ 推論算每句的向量。音訊只在記憶體中拼出來，不寫到磁碟（10 小時以上的
WAV 會占掉數 GB）；磁碟上只留場景描述（JSON）與向量快取（npz）。快取的鍵包含模型雜湊、
切句設定與場景描述，任一項改變就重算。
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
import time
import wave
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import scenes

DATA = HERE / "data"
CACHE = DATA / "cache"
YODAS = ROOT / "experiments" / "vtuber_eval" / "data" / "clips" / "yodas"
SR = 16_000
SEED = 20261210
SPLITS = ("tune", "report")
SPEAKER_COUNTS = (2, 3, 4, 5, 6)
SCENES_PER_COUNT = 8
SIMILAR_COUNTS = (2, 3, 4)
SIMILAR_SCENES = 4
TURNS = (40, 60)
CONDITIONS = ("clean", "music10", "music5")
FADE = SR // 100
CENTROID_CLIPS = 5
MIN_CLIP_RMS = 300
"""比這更小聲的片段當成靜音丟掉：YODAS 池裡有整支幾乎靜音的影片（RMS 0–270）。"""
MIN_CLIPS = 20
"""影片至少要有這麼多可用片段：片段太少時同一段會在場景中重複出現，分群變得過於容易。"""
POOL = f"rms>={MIN_CLIP_RMS},clips>={MIN_CLIPS}"

Embed = Callable[[npt.NDArray[np.int16]], npt.NDArray[np.float32]]


# --------------------------------------------------------------------------- 純計算


def crop_short(clip: npt.NDArray[np.int16], secs: float) -> npt.NDArray[np.int16]:
    """剪出最大聲的 `secs` 秒（模擬「うん」「えー」這類短反應），頭尾 10 ms 淡入淡出。"""
    n = round(secs * SR)
    if len(clip) <= n:
        return clip.copy()
    energy = np.concatenate([[0.0], np.cumsum(clip.astype(np.float64) ** 2)])
    starts = np.arange(0, len(clip) - n + 1, SR // 100)
    best = int(starts[np.argmax(energy[starts + n] - energy[starts])])
    out = clip[best : best + n].astype(np.float32)
    fade = min(FADE, n // 2)
    out[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
    out[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
    return out.astype(np.int16)


def mix(
    parts: Sequence[npt.NDArray[np.int16]],
    truth: Sequence[Sequence[int]],
    total: int,
) -> npt.NDArray[np.int16]:
    """把每句放到時間軸上相加（重疊處相加），超出範圍的削波而不是溢位繞回。"""
    out = np.zeros(total, dtype=np.float32)
    for part, (start, end, _) in zip(parts, truth, strict=True):
        out[start:end] += part.astype(np.float32)
    return np.clip(out, -32768, 32767).astype(np.int16)


# --------------------------------------------------------------------------- 讀檔


def read_wav(path: Path) -> npt.NDArray[np.int16]:
    with wave.open(str(path), "rb") as w:
        if w.getframerate() != SR or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError(f"{path.name}: expected 16 kHz mono 16-bit")
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).copy()


def write_wav(path: Path, audio: npt.NDArray[np.int16]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(audio.tobytes())


def clips_by_video() -> dict[str, list[Path]]:
    """YODAS 片段依影片分組（檔名 `<影片>-<序號>-<起>-<迄>.wav`）。"""
    if not YODAS.is_dir():
        raise FileNotFoundError(f"YODAS clips not found: {YODAS}")
    videos: dict[str, list[Path]] = {}
    for path in sorted(YODAS.glob("*.wav")):
        video = path.stem.rsplit("-", 3)[0]
        videos.setdefault(video, []).append(path)
    return videos


def eligible_videos() -> dict[str, list[Path]]:
    """可用的影片與片段：去掉靜音片段，再去掉可用片段太少的影片（`POOL`）。"""
    out: dict[str, list[Path]] = {}
    for video, paths in clips_by_video().items():
        loud = [
            p
            for p in paths
            if float(np.sqrt(np.mean(read_wav(p).astype(np.float64) ** 2)))
            >= MIN_CLIP_RMS
        ]
        if len(loud) >= MIN_CLIPS:
            out[video] = loud
    return out


def _music() -> list[Path]:
    sys.path.insert(0, str(ROOT / "experiments" / "vtuber_eval"))
    from build_sets import music_files  # 與 vtuber_eval 相同的 MUSAN 清單

    return music_files()


# --------------------------------------------------------------------------- 產品的切句與向量


def utterances(audio: npt.NDArray[np.int16]) -> list[tuple[int, int]]:
    """和 app 影片翻譯模式相同的切句：Silero VAD＋PauseEndpoint，pause 結束的句子裁掉句尾靜音。"""
    from kikitori.config.settings import Settings
    from kikitori.pipeline.pipeline import KEEP_TAIL_SECS
    from kikitori.vad import PauseEndpoint, Segmenter, SileroVad, UtteranceEnded

    mode = Settings().media
    segmenter = Segmenter(
        SileroVad(), endpoint=PauseEndpoint(mode.pause_secs, mode.max_secs)
    )
    trim = max(0, round((mode.pause_secs - KEEP_TAIL_SECS) * SR))
    keep_tail = round(KEEP_TAIL_SECS * SR)
    out: list[tuple[int, int]] = []
    for event in segmenter.process(audio) + segmenter.flush():
        if not isinstance(event, UtteranceEnded):
            continue
        length = event.end_sample - event.start_sample
        if event.reason == "pause" and trim:
            length = max(length - trim, min(length, keep_tail))
        out.append((event.start_sample, event.start_sample + length))
    return out


def load_embedder() -> tuple[Embed, str]:
    """產品的 CAM++ 推論（需先在 app 下載模型）；回傳 (embed, 模型雜湊)。"""
    from kikitori.speakers.embedding import SpeakerEmbedder, create_session
    from kikitori.speakers.model import CAMPPLUS_ZH_EN, read_verified_model

    spec = CAMPPLUS_ZH_EN
    session = create_session(read_verified_model(None, spec))
    return SpeakerEmbedder(session, spec.dims).embed, spec.file.sha256


def _segmenter_key() -> str:
    from kikitori.config.settings import Settings
    from kikitori.pipeline.pipeline import KEEP_TAIL_SECS

    mode = Settings().media
    return f"pause={mode.pause_secs},max={mode.max_secs},tail={KEEP_TAIL_SECS}"


# --------------------------------------------------------------------------- 場景


def specs_path(split: str) -> Path:
    return DATA / f"scenes-{split}.json"


def _centroids(
    videos: dict[str, list[Path]], names: Sequence[str], embed: Embed
) -> dict[str, Any]:
    out = {}
    for name in names:
        vectors = [embed(read_wav(p)) for p in videos[name][:CENTROID_CLIPS]]
        mean = np.mean(vectors, axis=0)
        out[name] = mean / max(float(np.linalg.norm(mean)), 1e-9)
    return out


def _similar_set(
    rng: random.Random, centroids: dict[str, Any], count: int
) -> list[str]:
    """從隨機一支影片出發，每次加入和已選影片平均最像的那支：聲音最相近、最難分的一組人。"""
    names = sorted(centroids)
    chosen = [rng.choice(names)]
    while len(chosen) < count:
        rest = [n for n in names if n not in chosen]
        chosen.append(
            max(
                rest,
                key=lambda n: float(
                    np.mean([centroids[n] @ centroids[c] for c in chosen])
                ),
            )
        )
    return chosen


def _scene(
    rng: random.Random,
    name: str,
    split: str,
    kind: str,
    chosen: list[str],
    videos: dict[str, list[Path]],
    music: list[Path],
) -> dict[str, Any]:
    turns = scenes.schedule(rng, len(chosen), rng.randint(*TURNS))
    pools = {i: rng.sample(videos[v], len(videos[v])) for i, v in enumerate(chosen)}
    used = dict.fromkeys(pools, 0)
    planned = []
    lengths = []
    for t in turns:
        pool = pools[t.speaker]
        clip = pool[used[t.speaker] % len(pool)]
        used[t.speaker] += 1
        audio = read_wav(clip)
        if t.short_secs is not None:
            audio = crop_short(audio, t.short_secs)
        lengths.append(len(audio))
        planned.append(
            {
                "speaker": t.speaker,
                "clip": clip.name,
                "short_secs": t.short_secs,
                "gap_secs": t.gap_secs,
            }
        )
    truth, total = scenes.place(turns, lengths)
    return {
        "name": name,
        "split": split,
        "kind": kind,
        "speakers": len(chosen),
        "videos": chosen,
        "turns": planned,
        "truth": truth,
        "samples": total + SR // 2,
        "music": music[rng.randrange(len(music))].name,
    }


def build_specs(embed: Embed) -> dict[str, list[dict[str, Any]]]:
    """依 SEED 產生兩組的場景描述並存檔；已存在就重用。"""
    videos = eligible_videos()
    music = _music()
    tune, report = scenes.split_videos(videos, SEED)
    out: dict[str, list[dict[str, Any]]] = {}
    for split, names in (("tune", tune), ("report", report)):
        path = specs_path(split)
        if path.exists():
            stored = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(stored, dict) and stored.get("pool") == POOL:
                out[split] = stored["scenes"]
                continue
        rng = random.Random(f"{SEED}-{split}")
        specs = []
        for count in SPEAKER_COUNTS:
            for k in range(SCENES_PER_COUNT):
                chosen = rng.sample(names, count)
                specs.append(
                    _scene(
                        rng,
                        f"{split}-n{count}-{k:02d}",
                        split,
                        "normal",
                        chosen,
                        videos,
                        music,
                    )
                )
        centroids = _centroids(videos, names, embed)
        for count in SIMILAR_COUNTS:
            for k in range(SIMILAR_SCENES):
                chosen = _similar_set(rng, centroids, count)
                specs.append(
                    _scene(
                        rng,
                        f"{split}-s{count}-{k:02d}",
                        split,
                        "similar",
                        chosen,
                        videos,
                        music,
                    )
                )
        DATA.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"pool": POOL, "scenes": specs}, indent=1), encoding="utf-8"
        )
        out[split] = specs
        print(f"{split}: {len(specs)} scenes from {len(names)} videos")
    return out


def render(spec: dict[str, Any], condition: str) -> npt.NDArray[np.int16]:
    """依場景描述拼出音訊（決定性：同一描述永遠得到同樣的樣本）。"""
    sys.path.insert(0, str(ROOT / "experiments" / "vtuber_eval"))
    from build_sets import MUSAN, mix_at_snr

    parts = []
    for turn in spec["turns"]:
        audio = read_wav(YODAS / turn["clip"])
        if turn["short_secs"] is not None:
            audio = crop_short(audio, turn["short_secs"])
        parts.append(audio)
    speech = mix(parts, spec["truth"], spec["samples"])
    if condition == "clean":
        return speech
    snr = {"music10": 10, "music5": 5}[condition]
    active = (
        np.concatenate([speech[a:b] for a, b, _ in spec["truth"]]).astype(np.float32)
        / 32768.0
    )
    track = next(MUSAN.glob(f"music/*/{spec['music']}"))
    bed = read_wav(track).astype(np.float32) / 32768.0
    bed = np.tile(bed, int(np.ceil(len(speech) / len(bed))))[: len(speech)]
    mixed, _ = mix_at_snr(speech, bed, float(np.mean(active**2)), snr)
    return mixed


# --------------------------------------------------------------------------- 快取


def _cache_key(spec: dict[str, Any], model_sha: str) -> str:
    digest = hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:16]
    return f"{model_sha[:16]}|{_segmenter_key()}|{digest}"


def cache_path(spec: dict[str, Any], condition: str) -> Path:
    return CACHE / spec["split"] / f"{spec['name']}-{condition}.npz"


def build_cache(specs: Sequence[dict[str, Any]], embed: Embed, model_sha: str) -> None:
    """每個場景與條件：切句、算向量、存 npz（鍵相同就跳過）。"""
    for spec in specs:
        key = _cache_key(spec, model_sha)
        for condition in CONDITIONS:
            path = cache_path(spec, condition)
            if path.exists():
                with np.load(path) as old:
                    if str(old["key"]) == key:
                        continue
            audio = render(spec, condition)
            spans = utterances(audio)
            if not spans:
                print(
                    f"  warning: {spec['name']}-{condition} has no utterances",
                    flush=True,
                )
            vectors = []
            embed_ms = []
            for a, b in spans:
                started = time.perf_counter()
                vectors.append(embed(audio[a:b]))
                embed_ms.append((time.perf_counter() - started) * 1000)
            path.parent.mkdir(parents=True, exist_ok=True)
            np.savez(
                path,
                key=np.array(key),
                spans=np.array(spans, dtype=np.int64).reshape(-1, 2),
                embeddings=(
                    np.stack(vectors).astype(np.float32)
                    if vectors
                    else np.zeros((0, 0), dtype=np.float32)
                ),
                embed_ms=np.array(embed_ms, dtype=np.float64),
            )
        print(f"  cached {spec['name']}", flush=True)


def load_cache(spec: dict[str, Any], condition: str) -> dict[str, Any]:
    """讀快取；不存在時丟 FileNotFoundError（先跑「建立向量快取」）。"""
    path = cache_path(spec, condition)
    with np.load(path) as data:
        return {k: data[k] for k in ("spans", "embeddings", "embed_ms")}


def load_specs(split: str) -> list[dict[str, Any]]:
    """讀一組的場景描述。Raises FileNotFoundError／ValueError：還沒產生或片段池的條件已經改變。"""
    path = specs_path(split)
    stored = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(stored, dict) or stored.get("pool") != POOL:
        raise ValueError(
            f"{path.name} was built with another clip pool: rebuild the scenes"
        )
    return stored["scenes"]


# --------------------------------------------------------------------------- 其他向量模型


def model_cache_path(model: str, spec: dict[str, Any], condition: str) -> Path:
    """模型的向量快取；產品模型就是上面的快取（切句的來源）。"""
    from models import PRODUCT

    if model == PRODUCT:
        return cache_path(spec, condition)
    return CACHE / "models" / model / spec["split"] / f"{spec['name']}-{condition}.npz"


def build_model_cache(
    specs: Sequence[dict[str, Any]],
    model: str,
    embed: Embed,
    model_id: str,
    conditions: Sequence[str],
) -> None:
    """沿用產品快取的切句邊界（同樣的句子），只換向量模型重算。產品快取要先建好。

    `model_id` 是 `models.load()` 回傳的識別（模型雜湊＋前處理），整串放進快取的鍵。
    """
    for spec in specs:
        for condition in conditions:
            with np.load(cache_path(spec, condition)) as source:
                spans = source["spans"]
                key = f"{model_id}|{source['key']}"
            path = model_cache_path(model, spec, condition)
            if path.exists():
                with np.load(path) as old:
                    if str(old["key"]) == key:
                        continue
            audio = render(spec, condition)
            vectors = []
            embed_ms = []
            for a, b in spans:
                started = time.perf_counter()
                vectors.append(embed(audio[a:b]))
                embed_ms.append((time.perf_counter() - started) * 1000)
            path.parent.mkdir(parents=True, exist_ok=True)
            np.savez(
                path,
                key=np.array(key),
                spans=spans,
                embeddings=(
                    np.stack(vectors).astype(np.float32)
                    if vectors
                    else np.zeros((0, 0), dtype=np.float32)
                ),
                embed_ms=np.array(embed_ms, dtype=np.float64),
            )
        print(f"  {model}: cached {spec['name']}", flush=True)


def model_loader(model: str) -> Callable[[dict[str, Any], str], dict[str, Any]]:
    """`runner.evaluate` 用的讀取函式。"""

    def load(spec: dict[str, Any], condition: str) -> dict[str, Any]:
        with np.load(model_cache_path(model, spec, condition)) as data:
            return {k: data[k] for k in ("spans", "embeddings", "embed_ms")}

    return load
