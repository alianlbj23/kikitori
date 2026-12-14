/**
 * Plain words for the models page (v0.5 WP3: M1, M4, M6, M7, M8).
 *
 * Role: the pure decisions behind the page's head card (「目前使用」: which
 * models, translation and device are in use), the one-line hardware summary
 * (「NVIDIA 8 GB（顯示卡還不能用，先用 CPU）」), each recognition model's
 * description, the download progress with its total, and when the GPU
 * acceleration block applies at all. `main.ts` renders them.
 */

import { formatBytes, percent, speedTierLabel } from "./format";
import { t, tDynamic } from "./i18n";
import type { GpuRuntime, HardwareInfo, Recommendation, Settings } from "./types";

const GIB = 1024 ** 3;

export interface CurrentUseRow {
  label: string;
  value: string;
}

type CurrentSettings = Pick<Settings, "asr" | "translation">;

/** Where recognition runs, in words: the saved device, or for 自動 the one the recommendation found usable. */
export function deviceText(device: string, rec: Pick<Recommendation, "final_asr" | "gpu_runtime_missing"> | null): string {
  // 自動 before the recommendation is known: say 自動, not a device that may be wrong.
  if (device === "auto" && rec === null) return t("common.auto");
  const actual = device === "auto" ? (rec?.final_asr.device ?? "cpu") : device;
  if (actual === "cuda") return t("models.current.onGpu");
  if (actual === "mps") return t("models.current.onMps");
  return rec?.gpu_runtime_missing ? t("models.current.onCpuGpuMissing") : t("models.current.onCpu");
}

/** The translation part of 「目前使用」. */
export function translationText(s: CurrentSettings): string {
  if (!s.translation.enabled) return t("models.current.translationOff");
  const { fast_model: fast, final_model: final } = s.translation;
  if (fast === "" && final === "") return t("models.current.translationUnset");
  if (fast === final || fast === "" || final === "") return t("models.current.translationSame", { model: final || fast });
  return t("models.current.translationSplit", { fast, final });
}

/** 「即時字幕 base・完整字幕 small・翻譯 qwen3.5:4b・用處理器（CPU）」 as label/value rows. */
export function currentUseRows(
  s: CurrentSettings,
  rec: Pick<Recommendation, "final_asr" | "gpu_runtime_missing"> | null,
): CurrentUseRow[] {
  return [
    { label: t("models.current.fast"), value: s.asr.fast_model },
    { label: t("models.current.final"), value: s.asr.final_model },
    { label: t("models.current.translation"), value: translationText(s) },
    { label: t("models.current.device"), value: deviceText(s.asr.device, rec) },
  ];
}

function gigabytes(bytes: number): number {
  return Math.max(1, Math.round(bytes / GIB));
}

/**
 * This computer in one line, saying what it means for recognition (M6):
 * 「NVIDIA 8 GB（顯示卡還不能用，先用 CPU）」 rather than a tier name that seems
 * to contradict the CPU the recommendation chose.
 */
export function hardwareSummary(hw: HardwareInfo, rec: Pick<Recommendation, "final_asr" | "gpu_runtime_missing"> | null): string {
  if (hw.apple_silicon && hw.memory.total_bytes !== null) {
    return t("models.hw.apple", { gb: gigabytes(hw.memory.total_bytes) });
  }
  const gpu = hw.gpus.reduce<HardwareInfo["gpus"][number] | null>(
    (best, g) => (best === null || g.memory_total_mb > best.memory_total_mb ? g : best),
    null,
  );
  if (gpu && !hw.apple_silicon) {
    const gb = Math.max(1, Math.round(gpu.memory_total_mb / 1024));
    if (rec?.final_asr.device === "cuda") return t("models.hw.gpuReady", { gb });
    if (rec?.gpu_runtime_missing) return t("models.hw.gpuMissing", { gb });
    return t("models.hw.gpuUnusable", { gb });
  }
  if (hw.memory.total_bytes !== null) return t("models.hw.cpu", { gb: gigabytes(hw.memory.total_bytes) });
  return t("models.hw.cpuUnknown");
}

/** One plain line per recognition model (M7): what it is good for; unknown models say their speed tier. */
export function asrDescription(id: string, speedTier: string): string {
  return tDynamic(`asr.desc.${id}`) ?? t("asr.desc.other", { speed: speedTierLabel(speedTier) });
}

/**
 * One plain line per built-in translation model: what it is good at, from the
 * project's own evaluations (experiments/translate_eval; the reasons are in
 * `translate/presets.py`). Null for a name kikitori does not know. A name without
 * a tag means `:latest`, as in Ollama (and `normalize_model_name` in the engine).
 */
export function translationDescription(name: string): string | null {
  const trimmed = name.trim();
  const last = trimmed.slice(trimmed.lastIndexOf("/") + 1);
  return tDynamic(`tr.desc.${last.includes(":") ? trimmed : `${trimmed}:latest`}`);
}

/** 「40%，1.2 GB／3.1 GB」 (M8); without a total yet, 「40%，1.2 GB」. */
export function progressText(done: number, total: number): string {
  const pct = percent(done, total);
  if (total > 0) return t("asr.progressFull", { percent: pct, done: formatBytes(done), total: formatBytes(total) });
  return t("asr.progress", { percent: pct, done: formatBytes(done) });
}

/**
 * Whether the GPU acceleration block belongs on this page (M4): only where it
 * can be used — a supported platform with an NVIDIA card (or already
 * installed, so it can be seen and its state checked). While the hardware is
 * not known yet it stays, so the page does not jump.
 */
export function showsGpuRuntime(hw: HardwareInfo | null, runtime: GpuRuntime | null): boolean {
  if (!runtime || !runtime.supported) return false;
  if (runtime.installed) return true;
  if (!hw) return true;
  return !hw.apple_silicon && hw.gpus.length > 0;
}

export type GpuBlocked = "consent" | "engine" | null;

/** Why 「下載 GPU 加速元件」 cannot be pressed now, said under it (M4). */
export function gpuDownloadBlocked(consented: boolean, engineReady: boolean): GpuBlocked {
  if (!engineReady) return "engine";
  if (!consented) return "consent";
  return null;
}
