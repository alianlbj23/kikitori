import { beforeEach, describe, expect, it } from "vitest";

import { messageField, placeChecks } from "./combo-check";
import { setLocale } from "./i18n";
import type { EngineMessage } from "./messages";

beforeEach(() => setLocale("zh-TW"));

function m(code: string, params: Record<string, string> = {}): EngineMessage {
  return { code, params, message: code };
}

describe("messageField", () => {
  it("puts device messages under the device", () => {
    expect(messageField(m("asr_auto_uses_cpu", { path: "fast_asr" }))).toBe("device");
    expect(messageField(m("asr_cuda_cublas_missing", { path: "final_asr" }))).toBe("device");
    expect(messageField(m("asr_mps_experimental", { path: "final_asr" }))).toBe("device");
  });

  it("puts the different-translation-models warning under the final translation, where the second model is chosen", () => {
    expect(messageField(m("translation_models_differ", { fast_model: "qwen3.5:4b", final_model: "qwen3.5:9b" }))).toBe(
      "translation_final",
    );
  });

  it("puts model, precision and thread messages under their path's field", () => {
    expect(messageField(m("asr_model_slow_on_cpu", { path: "fast_asr", model: "medium" }))).toBe("fast_model");
    expect(messageField(m("asr_model_not_downloaded", { path: "asr.final_model", model: "x" }))).toBe("final_model");
    expect(messageField(m("asr_compute_type_not_string", { path: "final_asr" }))).toBe("final_compute_type");
    expect(messageField(m("asr_cpu_threads_invalid", { path: "fast_asr" }))).toBe("fast_cpu_threads");
    expect(messageField(m("translation_vram_insufficient", { field: "translation_final" }))).toBe("translation_final");
  });

  it("leaves messages about the whole combination general", () => {
    expect(messageField(m("memory_unknown"))).toBeNull();
    expect(messageField("舊引擎的文字")).toBeNull();
  });
});

describe("placeChecks", () => {
  const check = {
    ok: true,
    errors: [m("asr_model_not_downloaded", { path: "asr.final_model", model: "large-v3" })],
    warnings: [m("asr_auto_uses_cpu", { path: "fast_asr" }), m("asr_auto_uses_cpu", { path: "final_asr" }), m("memory_unknown")],
  };

  it("shows warnings only after the user changed something (M10), errors always", () => {
    const untouched = placeChecks(check, false, true);
    expect(untouched.byField.device).toBeUndefined();
    expect(untouched.general).toEqual([]);
    expect(untouched.byField.final_model?.map((x) => x.tone)).toEqual(["error"]);
    const changed = placeChecks(check, true, true);
    expect(changed.general).toHaveLength(1);
  });

  it("says the shared device warning once, naming the device, with the GPU component's button", () => {
    const device = placeChecks(check, true, true).byField.device;
    expect(device).toHaveLength(1);
    expect(device?.[0]?.text.startsWith("運算裝置")).toBe(true);
    expect(device?.[0]?.offerGpuRuntime).toBe(true);
    // Not downloadable here (installed, unsupported): no button.
    expect(placeChecks(check, true, false).byField.device?.[0]?.offerGpuRuntime).toBe(false);
  });
});
