import { afterEach, describe, expect, it } from "vitest";

import { setLocale } from "./i18n";
import { readyChecklist, type ChecklistInput } from "./ready-checklist";
import type { ComputeSettings } from "./remote";
import { DEFAULT_SETTINGS } from "./settings";
import type { AsrModel, DownloadProgressEvent, Settings, TranslationModel } from "./types";

afterEach(() => setLocale("zh-TW"));

const GB = 1e9;

function asr(id: string, downloaded: boolean, size = GB): AsrModel {
  return {
    id,
    size_bytes: size,
    downloaded,
    license: "MIT",
    speed_tier: "fast",
    no_speech_reliable: true,
    cpu_ram_mb: null,
    vram_mb: null,
    vram_int8_mb: null,
    recommended_for: [],
    disk_bytes: null,
    speed: null,
    fit: null,
    fit_as_fast: null,
  };
}

function tr(name: string, installed: boolean | null, gb: number | null = 6): TranslationModel {
  return {
    name,
    label: name,
    installed,
    known: true,
    recommended_for: [],
    license: null,
    license_url: null,
    commercial_use: null,
    excluded_regions: [],
    approx_vram_gb: gb,
  };
}

const settings: Settings = {
  ...DEFAULT_SETTINGS,
  source_language: "ja",
  target_language: "zh-TW",
  asr: { ...DEFAULT_SETTINGS.asr, fast_model: "small", final_model: "large-v3-turbo" },
  translation: { ...DEFAULT_SETTINGS.translation, fast_model: "qwen3:8b", final_model: "qwen3:8b" },
};

function input(extra: Partial<ChecklistInput> = {}): ChecklistInput {
  return {
    mode: "media",
    settings,
    asrModels: [asr("small", true), asr("large-v3-turbo", true)],
    translationModels: [tr("qwen3:8b", true)],
    downloads: new Map(),
    server: { base_url: "http://localhost:11434", is_local: true, reachable: true },
    serverUnreachable: false,
    hostInfoCode: null,
    readiness: { canPress: true, reason: null, action: null },
    ...extra,
  };
}

const states = (i: ChecklistInput) => readyChecklist(i).map((r) => [r.id, r.state]);

describe("readyChecklist", () => {
  it("ticks every row and asks for 開始 when all is in place", () => {
    const rows = readyChecklist(input());
    expect(rows.map((r) => [r.id, r.state])).toEqual([
      ["languages", "done"],
      ["models", "done"],
      ["translation", "done"],
      ["start", "todo"],
    ]);
    expect(rows[0]?.text).toBe("語言：日文譯成繁體中文");
    expect(rows[0]?.actions).toEqual(["change_languages"]);
    expect(rows[3]?.text).toBe("按「開始」，字幕會出現在這裡");
    expect(rows[3]?.actions).toEqual(["start"]);
  });

  it("says how much is still to download and offers the download (fresh install)", () => {
    const rows = readyChecklist(input({ asrModels: [asr("small", false, 0.5 * GB), asr("large-v3-turbo", false, 1.6 * GB)] }));
    const models = rows[1];
    expect(models?.state).toBe("todo");
    expect(models?.text).toMatch(/^還要下載辨識模型（約 /);
    expect(models?.actions).toEqual(["download_models"]);
    expect(models?.detail).toBe("small、large-v3-turbo；按「開始」時也會先自動下載。");
    // 開始 downloads them itself, so it can still be pressed.
    expect(rows[3]?.actions).toEqual(["start"]);
  });

  it("shows a download's progress, and a failure with 重新下載", () => {
    const missing = [asr("small", true), asr("large-v3-turbo", false)];
    const progress = (state: DownloadProgressEvent["state"], error: string | null = null) =>
      new Map([["large-v3-turbo", { model: "large-v3-turbo", kind: "asr" as const, downloaded_bytes: 4e8, total_bytes: 8e8, state, error, code: null }]]);
    const busy = readyChecklist(input({ asrModels: missing, downloads: progress("downloading") }))[1];
    expect(busy?.state).toBe("busy");
    expect(busy?.text).toBe("正在下載 large-v3-turbo 50%");
    const failed = readyChecklist(input({ asrModels: missing, downloads: progress("error", "disk full") }))[1];
    expect(failed?.state).toBe("error");
    expect(failed?.actions).toEqual(["download_models"]);
    expect(failed?.detail).toContain("large-v3-turbo");
  });

  it("waits while the settings and the model list are not known yet", () => {
    expect(states(input({ settings: null }))).toEqual([
      ["languages", "busy"],
      ["models", "busy"],
      ["translation", "busy"],
      ["start", "todo"],
    ]);
    expect(readyChecklist(input({ asrModels: null }))[1]?.state).toBe("busy");
  });

  it("offers Ollama or original-only when the translation service cannot be reached", () => {
    const row = readyChecklist(input({ serverUnreachable: true }))[2];
    expect(row?.state).toBe("error");
    expect(row?.text).toBe("連不上翻譯服務（http://localhost:11434）");
    expect(row?.actions).toEqual(["install_ollama", "original_only"]);
    const remoteServer = readyChecklist(
      input({ serverUnreachable: true, server: { base_url: "http://10.0.0.2:11434", is_local: false, reachable: false } }),
    )[2];
    expect(remoteServer?.actions).toEqual(["original_only"]);
  });

  it("says a translation model is pulled on Start, and that translation is off when it is", () => {
    const pull = readyChecklist(input({ translationModels: [tr("qwen3:8b", false, 5.2)] }))[2];
    expect(pull?.state).toBe("done");
    // The engine's own approximation of a pull (hardware.md preview_languages: approx_vram_gb × 10⁹), said as 約.
    expect(pull?.detail).toBe("翻譯模型 qwen3:8b（約 5.2\u00A0GB）會在按「開始」時下載。");
    // A model the engine knows no size of: no size is claimed.
    const unknown = readyChecklist(input({ translationModels: [tr("qwen3:8b", false, null)] }))[2];
    expect(unknown?.detail).toBe("翻譯模型 qwen3:8b 會在按「開始」時下載。");
    const off = readyChecklist(input({ settings: { ...settings, translation: { ...settings.translation, enabled: false } } }))[2];
    expect(off?.state).toBe("off");
    expect(off?.text).toBe("只顯示原文（不翻譯）");
  });

  it("hands models and translation to the compute host in the remote role, with the fixes it needs", () => {
    const compute = (host: string): ComputeSettings => ({ ...DEFAULT_SETTINGS.compute, mode: "remote", host, port: 47100 });
    const remote = (host: string, code: string | null = null) =>
      readyChecklist(input({ settings: { ...settings, compute: compute(host) }, asrModels: null, hostInfoCode: code }));
    expect(remote("")[1]?.actions).toEqual(["open_remote_settings"]);
    expect(remote("10.0.0.5", "remote_not_paired")[1]).toMatchObject({ state: "todo", actions: ["pair"] });
    expect(remote("10.0.0.5", "remote_unreachable")[1]).toMatchObject({ state: "error", actions: ["refresh_host", "use_local"] });
    expect(remote("10.0.0.5")[1]).toMatchObject({ state: "done", text: "由運算主機 10.0.0.5 辨識" });
    expect(remote("10.0.0.5")[2]).toMatchObject({ state: "done", text: "由運算主機翻譯" });
    const named = readyChecklist(
      input({ settings: { ...settings, compute: { ...compute("10.0.0.5"), host_label: "家裡桌機" } }, asrModels: null }),
    );
    expect(named[1]).toMatchObject({ state: "done", text: "由運算主機 家裡桌機（10.0.0.5） 辨識" });
  });

  it("does not repeat the compute host's fix on the 開始 row", () => {
    const compute: ComputeSettings = { ...DEFAULT_SETTINGS.compute, mode: "remote", host: "10.0.0.5", port: 47100 };
    const rows = readyChecklist(
      input({
        settings: { ...settings, compute },
        hostInfoCode: "remote_not_paired",
        readiness: { canPress: false, reason: "remote_not_paired", action: "pair" },
      }),
    );
    expect(rows[1]?.actions).toEqual(["pair"]);
    expect(rows[3]).toMatchObject({ state: "todo", text: "完成上面的步驟後就可以開始", actions: [] });
  });

  it("repeats why 開始 waits, with the same fix as the rail (lib/start-readiness.ts)", () => {
    const starting = readyChecklist(input({ readiness: { canPress: false, reason: "engine_starting", action: null } }))[3];
    expect(starting).toMatchObject({ state: "busy", text: "正在啟動辨識引擎…", actions: [] });
    const failed = readyChecklist(input({ readiness: { canPress: false, reason: "engine_failed", action: "restart_engine" } }))[3];
    // The rail's start note keeps the one 重新啟動引擎 button.
    expect(failed).toMatchObject({ state: "todo", text: "辨識引擎沒有啟動。", actions: [] });
  });

  it("follows the interface language", () => {
    setLocale("en");
    expect(readyChecklist(input())[1]?.text).toBe("Speech models are downloaded");
  });
});
