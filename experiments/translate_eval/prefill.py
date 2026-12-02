"""T4（2026-12）：即時路徑用已穩定的譯文前綴當 assistant prefill 的模擬評測。

評測資料只有完整句子，沒有 ASR 的即時結果，所以把每句原文切成逐步變長的前綴（40%、60%、
80%、100% 的字數），依序當成同一句的即時辨識結果，照 pipeline 的即時路徑處理：
`PartialStability` 算原文與譯文的穩定前綴，每一步用正式的翻譯器（前文保險、前兩句原文當
前文）串流翻譯；`prefill=True` 時請求帶 `prefix`＝上一則顯示的譯文中已穩定的部分。

記錄每一步的首字與總延遲、新生成的字數、畫面上被改掉的字數（normalized erasure 的分子），
以及原文完整時那一則即時譯文（寫進 `outputs/<設定>/<資料集>.jsonl`，可用選單的計分算
chrF／COMET）。逐句寫入 `results/prefill/<設定>/<資料集>.jsonl`，中斷後可續跑。
"""

import json
import math
import time
from pathlib import Path
from typing import Any

from common import (
    CONTEXT_LINES,
    EVAL_SETS,
    RESULTS_DIR,
    SystemConfig,
    output_path,
    read_json,
    read_jsonl,
    set_path,
    system_applies,
    write_json,
)
from run import make_translator, warmup

from kikitori.pipeline.stability import (
    PartialStability,
    common_prefix_length,
    prefill_prefix,
)
from kikitori.translate import TranslationError, TranslationRequest
from kikitori.translate.postprocess import to_script

PREFILL_DIR = RESULTS_DIR / "prefill"
FRACTIONS = (0.4, 0.6, 0.8, 1.0)
"""即時辨識結果的長度（原文字數的比例）；最後一步就是完整原文。"""


def partial_sources(text: str) -> list[str]:
    """一句原文的逐步前綴（去掉重複的長度；很短的句子可能只有一兩步）。"""
    steps: list[str] = []
    for fraction in FRACTIONS:
        piece = text[: max(1, math.ceil(len(text) * fraction))]
        if not steps or piece != steps[-1]:
            steps.append(piece)
    return steps


def erased_chars(before: str, after: str) -> int:
    """畫面從 `before` 換成 `after` 時被改掉（刪除或替換）的字數。"""
    return len(before) - common_prefix_length(before, after)


def simulate_segment(
    translator: Any,
    text: str,
    target: str,
    context: tuple[str, ...],
    prefill: bool,
) -> dict[str, Any]:
    """模擬一句的即時路徑；翻譯錯誤記在該步的 `error`，不中斷。"""
    stability = PartialStability()
    shown = ""
    erased = 0
    steps: list[dict[str, Any]] = []
    for index, piece in enumerate(partial_sources(text)):
        stable = stability.observe(1, piece)
        stability.mark_requested(piece, stable)
        prefix = (
            prefill_prefix(stability.translation, stability.translation_stable)
            if prefill
            else ""
        )
        request = TranslationRequest(piece, "ja", target, context, prefix=prefix)
        start = time.perf_counter()
        ttft: float | None = None
        error: str | None = None
        last = ""
        try:
            for chunk in translator.stream(request):
                if ttft is None:
                    ttft = time.perf_counter() - start
                last = chunk
                current, _ = stability.show_translation(chunk)
                erased += erased_chars(shown, current)
                shown = current
            if last:
                current, _ = stability.finish_translation()
                erased += erased_chars(shown, current)
                shown = current
        except TranslationError as exc:
            error = f"{type(exc).__name__}: {exc}"
        steps.append(
            {
                "step": index,
                "source": piece,
                "prefix": prefix,
                "output": last,
                "generated_chars": max(0, len(last) - len(prefix.rstrip())),
                "ttft": ttft,
                "total": time.perf_counter() - start,
                "error": error,
            }
        )
    final = steps[-1]
    return {
        "steps": steps,
        "raw": final["output"],
        "output": to_script(final["output"], target) if final["output"] else "",
        "error": final["error"],
        "erased_chars": erased,
        "shown_chars": len(shown),
        "ttft": final["ttft"],
        "total": final["total"],
    }


def run_prefill(system: SystemConfig, set_names: list[str]) -> None:
    """對一組 `prefill` 設定跑指定資料集（可續跑）。"""
    if system.prefill is None:
        raise ValueError(f"{system.key} is not a prefill simulation setting")
    translator = make_translator(system)
    loaded = False
    for name in set_names:
        eval_set = EVAL_SETS[name]
        if not system_applies(system, eval_set):
            continue
        data = read_json(set_path(name))
        path = PREFILL_DIR / system.key / f"{name}.jsonl"
        done = {row["id"] for row in read_jsonl(path)}
        todo = [s for s in data["segments"] if s["id"] not in done]
        if not todo:
            print(f"{system.key} / {name}：已完成（{len(done)} 句）")
            _write_outputs(system, name)
            continue
        if not loaded:
            print(f"暖機 {warmup(translator, eval_set.target):.1f} s")
            loaded = True
        contexts: dict[str, tuple[str, ...]] = {}
        history: dict[str, list[str]] = {}
        for seg in data["segments"]:
            prev = history.setdefault(seg["doc"], [])
            contexts[seg["id"]] = tuple(prev[-CONTEXT_LINES:])
            prev.append(seg["src"])
        path.parent.mkdir(parents=True, exist_ok=True)
        print(f"{system.key} / {name}：{len(todo)} 句待模擬（已完成 {len(done)}）")
        with path.open("a", encoding="utf-8") as fh:
            for i, seg in enumerate(todo, 1):
                result = simulate_segment(
                    translator,
                    seg["src"],
                    eval_set.target,
                    contexts[seg["id"]],
                    bool(system.prefill),
                )
                fh.write(json.dumps({"id": seg["id"], **result}, ensure_ascii=False))
                fh.write("\n")
                fh.flush()
                if i % 50 == 0 or i == len(todo):
                    print(
                        f"  {i}/{len(todo)}  {seg['src'][:20]} → {result['output'][:30]}"
                    )
        _write_outputs(system, name)


def _write_outputs(system: SystemConfig, name: str) -> None:
    """原文完整時的即時譯文寫成品質評測的輸出格式，讓選單的計分把它算進去。"""
    rows = read_jsonl(PREFILL_DIR / system.key / f"{name}.jsonl")
    path = output_path(system.key, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    keys = ("id", "raw", "output", "error", "ttft", "total")
    path.write_text(
        "".join(
            json.dumps({k: row[k] for k in keys}, ensure_ascii=False) + "\n"
            for row in rows
        ),
        encoding="utf-8",
    )


def summarize(keys: list[str]) -> dict[str, Any]:
    """每組設定、每個資料集的延遲、生成字數、erasure 與可疑輸出；寫 `prefill/summary.json`。"""
    summary: dict[str, Any] = {}
    for key in keys:
        for name in EVAL_SETS:
            rows = read_jsonl(PREFILL_DIR / key / f"{name}.jsonl")
            if not rows:
                continue
            steps = [s for r in rows for s in r["steps"]]
            ok = [s for s in steps if s["error"] is None and s["output"]]
            later = [s for s in ok if s["step"] > 0]
            summary[f"{key}/{name}"] = {
                "sentences": len(rows),
                "requests": len(steps),
                "errors": len(steps) - len(ok),
                "prefilled_requests": sum(1 for s in steps if s["prefix"]),
                "ttft_p50": _pct([s["ttft"] for s in ok if s["ttft"] is not None], 50),
                "total_p50": _pct([s["total"] for s in ok], 50),
                "total_p90": _pct([s["total"] for s in ok], 90),
                "later_total_p50": _pct([s["total"] for s in later], 50),
                "generated_chars": sum(s["generated_chars"] for s in ok),
                "normalized_erasure": sum(r["erased_chars"] for r in rows)
                / max(1, sum(r["shown_chars"] for r in rows)),
                "think_tags": sum(1 for s in ok if "think>" in s["output"]),
                "double_spaces": sum(1 for s in ok if "  " in s["output"]),
                "glued_prefix": sum(1 for s in ok if _glued(s)),
            }
    write_json(PREFILL_DIR / "summary.json", summary)
    return summary


def _glued(step: dict[str, Any]) -> bool:
    """英文前綴與接續的字黏在一起（前綴結尾是字母、接續開頭也是字母，而且原本的前綴
    結尾有空白）：TrimSpace 處理不當時會出現。"""
    prefix: str = step["prefix"]
    if not prefix.endswith(" "):
        return False
    rest = step["output"][len(prefix.rstrip()) :]
    return bool(rest) and rest[0].isalpha()


def _pct(values: list[float], q: int) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * q / 100))]


def read_summary() -> dict[str, Any]:
    """上次 `summarize()` 的結果；沒有時空的。"""
    path = PREFILL_DIR / "summary.json"
    return read_json(path) if Path(path).exists() else {}
