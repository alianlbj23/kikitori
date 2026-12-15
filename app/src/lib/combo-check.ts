/**
 * Where the combination check's messages go (v0.5 WP3, M10).
 *
 * Role: `models.validate` answers with errors and warnings about the whole
 * combination; the models page shows each under the field it is about (the
 * device, a model, a precision, a translation model) instead of a list at the
 * bottom, once per field (the same device warning comes for both paths), and
 * only once the user has changed something — a warning nobody asked for (「選
 * 自動時實際會用 CPU」 twice on an untouched form) is noise. Errors always show:
 * they block applying. Device messages that the GPU acceleration component
 * would fix get its download button.
 */

import { t } from "./i18n";
import { formatEngineMessage, type EngineMessage } from "./messages";
import type { CombinationForm } from "./settings";
import type { CombinationCheck } from "./types";

export type ComboField = keyof CombinationForm;

export interface PlacedMessage {
  text: string;
  tone: "error" | "warning";
  /** The GPU acceleration component would fix this: offer its download next to it. */
  offerGpuRuntime: boolean;
}

export interface PlacedChecks {
  byField: Partial<Record<ComboField, PlacedMessage[]>>;
  /** Messages about no single field (memory, translation server), shown under the form. */
  general: PlacedMessage[];
}

/** Device problems the downloadable cuBLAS fixes (hardware.md 訊息碼). */
const GPU_RUNTIME_CODES = new Set(["asr_auto_uses_cpu", "asr_cuda_cublas_missing", "gpu_runtime_missing"]);

function code(m: EngineMessage): string {
  return typeof m === "string" ? "" : m.code;
}

function param(m: EngineMessage, key: string): string | null {
  if (typeof m === "string") return null;
  const v = m.params[key];
  return typeof v === "string" ? v : null;
}

/** The form field a message is about; null when it is about the combination as a whole. */
export function messageField(m: EngineMessage): ComboField | null {
  const c = code(m);
  const field = param(m, "field");
  if (field === "translation_fast" || field === "translation_final") return field;
  // The pair only differs once the final model is chosen, so the warning goes where the second choice is made.
  if (c === "translation_models_differ") return "translation_final";
  if (c === "asr_device_invalid" || c === "asr_auto_uses_cpu" || c.startsWith("asr_cuda") || c.startsWith("asr_mps")) {
    return "device";
  }
  const path = param(m, "path");
  const slot = path === "fast_asr" || path === "asr.fast_model" ? "fast" : path === "final_asr" || path === "asr.final_model" ? "final" : null;
  if (slot === null) return null;
  if (c.startsWith("asr_compute_type")) return slot === "fast" ? "fast_compute_type" : "final_compute_type";
  if (c.startsWith("asr_cpu_threads")) return slot === "fast" ? "fast_cpu_threads" : "final_cpu_threads";
  return slot === "fast" ? "fast_model" : "final_model";
}

/**
 * The check's messages placed by field. `changed`: the user has edited the
 * form; before that only errors are shown. `gpuRuntimeAvailable`: the
 * component can be downloaded here (supported and not installed).
 */
export function placeChecks(check: CombinationCheck, changed: boolean, gpuRuntimeAvailable: boolean): PlacedChecks {
  const placed: PlacedChecks = { byField: {}, general: [] };
  const seen = new Set<string>();
  const add = (m: EngineMessage, tone: PlacedMessage["tone"]) => {
    const field = messageField(m);
    // The device is shared by both paths: name the field, not one path (「運算裝置：選「自動」時…」).
    const shown = field === "device" && typeof m !== "string" && "path" in m.params ? { ...m, params: { ...m.params, path: t("combo.device") } } : m;
    const text = formatEngineMessage(shown);
    // The device warning arrives once per path with the path's name in it: one line is enough.
    const key = `${field ?? ""}|${field === "device" ? code(m) || text : text}`;
    if (seen.has(key)) return;
    seen.add(key);
    const message: PlacedMessage = { text, tone, offerGpuRuntime: gpuRuntimeAvailable && GPU_RUNTIME_CODES.has(code(m)) };
    if (field === null) placed.general.push(message);
    else (placed.byField[field] ??= []).push(message);
  };
  for (const m of check.errors) add(m, "error");
  if (changed) for (const m of check.warnings) add(m, "warning");
  return placed;
}
