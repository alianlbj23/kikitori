import { beforeEach, describe, expect, it } from "vitest";

import { setLocale, UI_LOCALES } from "./i18n";
import {
  asrDescription,
  currentUseRows,
  deviceText,
  gpuDownloadBlocked,
  hardwareSummary,
  progressText,
  showsGpuRuntime,
  translationDescription,
  translationText,
} from "./models-page";
import { DEFAULT_SETTINGS } from "./settings";
import engine from "./testdata/engine-fake-nvidia.json";
import type { GpuRuntime, HardwareInfo } from "./types";
import { parseHardware, parseModels } from "./validate";

beforeEach(() => setLocale("zh-TW"));

const report = () => parseHardware(engine["hardware.detect"]);
const runtime = (): GpuRuntime => parseModels(engine["models.list"]).gpu_runtime;
const cpuRec = { final_asr: { model: "small", device: "cpu", compute_type: "int8", cpu_threads: 4 }, gpu_runtime_missing: false };

describe("目前使用", () => {
  it("lists the models, translation and device in plain words", () => {
    const rows = currentUseRows(DEFAULT_SETTINGS, cpuRec);
    expect(rows.map((r) => r.label)).toEqual(["即時字幕", "完整字幕", "翻譯", "運算"]);
    expect(rows[0]?.value).toBe(DEFAULT_SETTINGS.asr.fast_model);
    expect(rows[3]?.value).toBe("用處理器（CPU）");
  });

  it("says why the CPU is used on an NVIDIA machine without the component", () => {
    expect(deviceText("auto", { ...cpuRec, gpu_runtime_missing: true })).toBe("用處理器（CPU）：顯示卡還不能用");
    expect(deviceText("auto", { ...cpuRec, final_asr: { ...cpuRec.final_asr, device: "cuda" } })).toBe("用顯示卡（NVIDIA）");
    expect(deviceText("cuda", null)).toBe("用顯示卡（NVIDIA）");
    expect(deviceText("mps", null)).toBe("用 Apple 顯示卡（實驗性）");
    expect(deviceText("auto", null)).toBe("自動");
  });

  it("describes translation", () => {
    const tr = (enabled: boolean, fast: string, final: string) =>
      translationText({ ...DEFAULT_SETTINGS, translation: { ...DEFAULT_SETTINGS.translation, enabled, fast_model: fast, final_model: final } });
    expect(tr(false, "a", "a")).toBe("不翻譯（只顯示原文）");
    expect(tr(true, "qwen3.5:4b", "qwen3.5:4b")).toBe("qwen3.5:4b");
    expect(tr(true, "qwen3.5:4b", "qwen3.5:9b")).toBe("即時 qwen3.5:4b、完整 qwen3.5:9b");
    expect(tr(true, "", "")).toBe("還沒選翻譯模型");
  });
});

describe("hardwareSummary", () => {
  it("says what an NVIDIA card means for recognition", () => {
    const { hardware } = report();
    expect(hardwareSummary(hardware, { ...cpuRec, gpu_runtime_missing: true })).toBe("NVIDIA 8\u00A0GB（顯示卡還不能用，先用 CPU）");
    expect(hardwareSummary(hardware, { ...cpuRec, final_asr: { ...cpuRec.final_asr, device: "cuda" } })).toBe(
      "NVIDIA 8\u00A0GB（用顯示卡辨識）",
    );
    expect(hardwareSummary(hardware, cpuRec)).toContain("不能用來辨識");
  });

  it("covers a Mac and a computer without NVIDIA", () => {
    const base = report().hardware;
    const mac: HardwareInfo = { ...base, apple_silicon: true, gpus: [], memory: { total_bytes: 8 * 1024 ** 3, available_bytes: null } };
    expect(hardwareSummary(mac, cpuRec)).toBe("Apple Silicon・8\u00A0GB 統一記憶體（辨識用處理器）");
    const cpu: HardwareInfo = { ...base, gpus: [], memory: { total_bytes: 16 * 1024 ** 3, available_bytes: null } };
    expect(hardwareSummary(cpu, cpuRec)).toBe("沒有 NVIDIA 顯示卡，用處理器辨識（16\u00A0GB 記憶體）");
    expect(hardwareSummary({ ...cpu, memory: { total_bytes: null, available_bytes: null } }, null)).toBe("用處理器辨識");
  });
});

describe("model table", () => {
  it("describes each model in plain words", () => {
    expect(asrDescription("base", "fast")).toBe("很快、準確度普通");
    expect(asrDescription("large-v3-turbo", "medium")).toContain("建議有顯示卡");
    expect(asrDescription("fake-missing", "fast")).toBe("速度：快");
  });

  it("describes every built-in translation model in every interface language", () => {
    const presets = parseModels(engine["models.list"]).translation.models.filter((m) => m.known);
    expect(presets.length).toBeGreaterThanOrEqual(7);
    for (const locale of UI_LOCALES) {
      setLocale(locale);
      for (const m of presets) expect(translationDescription(m.name), `${locale} ${m.name}`).toBeTruthy();
    }
  });

  it("describes a translation model with or without the :latest tag, and nothing unknown", () => {
    expect(translationDescription("hy-mt1.5-1.8b:latest")).toContain("幻覺");
    expect(translationDescription("hy-mt1.5-1.8b")).toBe(translationDescription("hy-mt1.5-1.8b:latest"));
    expect(translationDescription("hf.co/tencent/Hy-MT3-7B-GGUF:Q4_K_M")).toContain("前文");
    expect(translationDescription("llama3.2:3b")).toBeNull();
  });

  it("shows the progress with the total", () => {
    expect(progressText(1.2e9, 3.1e9)).toBe("38%，1.2\u00A0GB／3.1\u00A0GB");
    expect(progressText(5e6, 0)).toBe("0%，5.0\u00A0MB");
  });
});

describe("GPU acceleration block", () => {
  it("is shown only where it can be used", () => {
    const { hardware } = report();
    expect(showsGpuRuntime(hardware, runtime())).toBe(true);
    expect(showsGpuRuntime(hardware, { ...runtime(), supported: false })).toBe(false);
    expect(showsGpuRuntime({ ...hardware, gpus: [] }, runtime())).toBe(false);
    expect(showsGpuRuntime({ ...hardware, gpus: [] }, { ...runtime(), installed: true })).toBe(true);
    expect(showsGpuRuntime({ ...hardware, apple_silicon: true }, runtime())).toBe(false);
    expect(showsGpuRuntime(null, runtime())).toBe(true);
    expect(showsGpuRuntime(hardware, null)).toBe(false);
  });

  it("says why the download button waits", () => {
    expect(gpuDownloadBlocked(false, true)).toBe("consent");
    expect(gpuDownloadBlocked(true, false)).toBe("engine");
    expect(gpuDownloadBlocked(true, true)).toBeNull();
  });
});
