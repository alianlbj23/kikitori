"""說話者標籤評測（互動選單）：合成連動場景、產品的切句與向量、v1／v2 分群的回歸比較。

說明與結果見同目錄的 README.md；規格見 `docs/specs/speaker-labels-v2.md`。

用法：
  uv run python -I -X utf8 experiments/speaker_eval/menu.py
  uv run python -I -X utf8 experiments/speaker_eval/menu.py --batch prepare
  uv run python -I -X utf8 experiments/speaker_eval/menu.py --batch eval v1 report
比較向量模型（需要 sherpa-onnx，不是專案依賴）：
  uv run --with sherpa-onnx==2.0.0 python -I -X utf8 experiments/speaker_eval/menu.py
  uv run --with sherpa-onnx==2.0.0 python -I -X utf8 experiments/speaker_eval/menu.py \
      --batch model-cache eres2netv2-zh tune
  uv run python -I -X utf8 experiments/speaker_eval/menu.py --batch models tune
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for path in (HERE, ROOT / "src"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import audio
import models
import runner


def choose(prompt: str, options: list[str]) -> int | None:
    for i, option in enumerate(options, 1):
        print(f"  {i}) {option}")
    answer = input(prompt).strip()
    if answer.isdigit() and 1 <= int(answer) <= len(options):
        return int(answer) - 1
    return None


def prepare() -> None:
    """產生兩組場景描述並建立向量快取（已存在且沒變就跳過）。"""
    embed, model_sha = audio.load_embedder()
    specs = audio.build_specs(embed)
    for split in audio.SPLITS:
        print(f"caching {split} ({len(specs[split])} scenes × {len(audio.CONDITIONS)})")
        audio.build_cache(specs[split], embed, model_sha)


def load_specs(split: str) -> list[dict]:
    if not audio.specs_path(split).exists():
        raise FileNotFoundError("run “產生場景與向量快取” first")
    return audio.load_specs(split)


def run_eval(algorithm: str, split: str) -> None:
    result = runner.evaluate(
        load_specs(split), algorithm, audio.load_cache, audio.CONDITIONS
    )
    path = runner.result_path(algorithm, split)
    runner.save(result, path)
    print("\n".join(runner.summary_table(result)))
    print(f"\nsaved {path.relative_to(ROOT)}")


def run_compare(algorithm: str, split: str) -> int:
    path = runner.result_path(algorithm, split)
    if not runner.BASELINE.exists():
        print("還沒有基準：先跑 v1 報告組，再「存為基準」")
        return 0
    result = json.loads(path.read_text(encoding="utf-8"))
    baseline = json.loads(runner.BASELINE.read_text(encoding="utf-8"))
    lines, worse = runner.compare(result, baseline)
    print("\n".join(lines))
    print(f"\n{worse} 格比基準差（❌）" if worse else "\n沒有比基準差的格子")
    return worse


def save_baseline() -> None:
    source = runner.result_path("v1", "report")
    if not source.exists():
        print("先跑 v1 報告組")
        return
    runner.BASELINE.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"saved {runner.BASELINE.relative_to(ROOT)}")


def export_scene() -> None:
    split = audio.SPLITS[choose("哪一組：", list(audio.SPLITS)) or 0]
    specs = load_specs(split)
    names = [s["name"] for s in specs]
    pick = choose("哪個場景：", names)
    if pick is None:
        return
    condition = audio.CONDITIONS[choose("條件：", list(audio.CONDITIONS)) or 0]
    out = audio.DATA / "listen" / f"{names[pick]}-{condition}.wav"
    audio.write_wav(out, audio.render(specs[pick], condition))
    print(f"wrote {out}")


def run_sweep() -> None:
    """只用調參組掃描 v2 的常數，結果存到 results/sweep-tune.json。"""
    result = runner.sweep(
        load_specs("tune"), audio.load_cache, runner.SWEEP_BASE, runner.SWEEP_GRID
    )
    path = runner.RESULTS / "sweep-tune.json"
    runner.save(result, path)
    print(f"best {result['objective']:.4f}: {result['best']}")
    print(f"saved {path.relative_to(ROOT)}")


def model_conditions(split: str) -> tuple[str, ...]:
    """調參組只用掃描的兩個條件（省時間）；報告組三個條件都跑。"""
    return runner.SWEEP_CONDITIONS if split == "tune" else audio.CONDITIONS


def model_cache(key: str, split: str) -> None:
    """用一個候選模型重算某一組的向量（沿用產品快取的切句）。"""
    if key == models.PRODUCT:
        # 產品模型的快取就是切句的來源，由「產生場景與向量快取」建立；在這裡重寫會改掉它的鍵
        print(f"{key} is cached by “產生場景與向量快取”")
        return
    embed, sha = models.load(key)
    specs = load_specs(split)
    print(f"{key}: caching {split} ({len(specs)} scenes)", flush=True)
    audio.build_model_cache(specs, key, embed, sha, model_conditions(split))


def run_models(split: str, keys: list[str] | None = None) -> None:
    """比較已建好快取的模型：只看向量的 EER，以及各自掃門檻後的分群結果。"""
    keys = keys or [m.key for m in models.CANDIDATES]
    specs = load_specs(split)
    ready = [
        k
        for k in keys
        if all(
            audio.model_cache_path(k, s, c).exists()
            for s in specs
            for c in model_conditions(split)
        )
    ]
    missing = sorted(set(keys) - set(ready))
    if missing:
        print(f"skipping models without a complete {split} cache: {missing}")
    result = runner.compare_models(
        specs,
        {k: audio.model_loader(k) for k in ready},
        model_conditions(split),
        fixed=runner.load_model_choice() if split == "report" else None,
    )
    path = runner.RESULTS / f"models-{split}.json"
    runner.save(result, path)
    print("\n".join(runner.models_table(result)))
    print(f"\nsaved {path.relative_to(ROOT)}")


def batch(args: list[str]) -> int:
    what = args[0] if args else "prepare"
    if what == "prepare":
        prepare()
    elif what == "eval":
        run_eval(args[1], args[2])
    elif what == "sweep":
        run_sweep()
    elif what == "compare":
        return 1 if run_compare(args[1], args[2]) else 0
    elif what == "model-cache":
        model_cache(args[1], args[2])
    elif what == "models":
        run_models(args[1], args[2:] or None)
    else:
        raise SystemExit(f"unknown batch command {what!r}")
    return 0


def main() -> None:
    if "--batch" in sys.argv:
        raise SystemExit(batch(sys.argv[sys.argv.index("--batch") + 1 :]))
    algorithms = list(runner.ALGORITHMS)
    while True:
        print("\n說話者標籤評測")
        pick = choose(
            "選擇（Enter 結束）：",
            [
                "產生場景與向量快取",
                "跑評測",
                "和基準比較",
                "把 v1 報告組的結果存成基準",
                "調參（只用調參組）",
                "匯出一個場景的音訊（試聽）",
                "比較向量模型：建立某個模型的向量快取",
                "比較向量模型：EER 與各自掃門檻（調參組選門檻，報告組驗證）",
            ],
        )
        if pick is None:
            return
        if pick == 0:
            prepare()
        elif pick in (1, 2):
            a = choose("演算法：", algorithms)
            s = choose("哪一組（調參用 tune，報告用 report）：", list(audio.SPLITS))
            if a is None or s is None:
                continue
            if pick == 1:
                run_eval(algorithms[a], audio.SPLITS[s])
            else:
                run_compare(algorithms[a], audio.SPLITS[s])
        elif pick == 3:
            save_baseline()
        elif pick == 4:
            run_sweep()
        elif pick == 5:
            export_scene()
        elif pick == 6:
            keys = [m.key for m in models.CANDIDATES]
            m = choose("模型：", keys)
            s = choose("哪一組：", list(audio.SPLITS))
            if m is not None and s is not None:
                model_cache(keys[m], audio.SPLITS[s])
        else:
            s = choose("哪一組：", list(audio.SPLITS))
            if s is not None:
                run_models(audio.SPLITS[s])


if __name__ == "__main__":
    main()
