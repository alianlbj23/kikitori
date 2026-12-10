"""說話者標籤評測（互動選單）：合成連動場景、產品的切句與向量、v1／v2 分群的回歸比較。

說明與結果見同目錄的 README.md；規格見 `docs/specs/speaker-labels-v2.md`。

用法：
  uv run python -I -X utf8 experiments/speaker_eval/menu.py
  uv run python -I -X utf8 experiments/speaker_eval/menu.py --batch prepare
  uv run python -I -X utf8 experiments/speaker_eval/menu.py --batch eval v1 report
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
        else:
            export_scene()


if __name__ == "__main__":
    main()
