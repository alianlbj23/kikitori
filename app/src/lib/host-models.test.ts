import { afterEach, describe, expect, it } from "vitest";

import { describeStatusError, regionNames } from "./format";
import {
  applyHostDownload,
  comboFit,
  comboWarning,
  downloadPercent,
  downloadText,
  catalogBlockedText,
  hostDownloadRows,
  hostInstalledTranslationRows,
  hostManageErrorText,
  hostSlotOptions,
  hostTranslationRows,
  needsOverConfirm,
  overConfirmText,
  setModelArgs,
  slotFit,
  tightHint,
  translationOptions,
  translationPairWarning,
} from "./host-models";
import { joinList, setLocale, t } from "./i18n";
import { translationDescription } from "./models-page";
import type { HostDownloadProgress, HostInfo, TranslationCatalog } from "./remote";

afterEach(() => setLocale("zh-TW"));

/**
 * A compute host's report: each model labelled by the compute host itself as
 * the final model next to its real-time large-v3-turbo (`fit`) and as the
 * real-time model next to its final large-v3 (`fit_as_fast`). The two labels
 * differ on purpose (kotoba, big) so each menu is seen reading its own.
 */
function host(over: Partial<HostInfo> = {}): HostInfo {
  return {
    gpu: { name: "NVIDIA GeForce GTX 1080 Ti", vram_total_mb: 11264 },
    device: "cuda",
    compute_type: "int8",
    current: {
      fast: "large-v3-turbo",
      final: "large-v3",
      translation: { fast: "qwen3.5:4b", final: "qwen3.5:9b" },
    },
    recommended: { fast: "large-v3-turbo", final: "large-v3" },
    models: [
      { id: "large-v3-turbo", downloaded: true, need_mb: 1600, fit: "ok", fit_as_fast: "ok", speed: null },
      { id: "large-v3", downloaded: true, need_mb: 3000, fit: "ok", fit_as_fast: "ok", speed: null },
      { id: "kotoba", downloaded: true, need_mb: 1500, fit: "ok", fit_as_fast: "tight", speed: null },
      { id: "big", downloaded: true, need_mb: 4900, fit: "tight", fit_as_fast: null, speed: null },
      { id: "huge", downloaded: true, need_mb: 9000, fit: "over", fit_as_fast: "over", speed: null },
      { id: "small", downloaded: false, need_mb: 600, fit: "ok", fit_as_fast: "ok", speed: null },
      { id: "heavy", downloaded: false, need_mb: 7000, fit: "over", fit_as_fast: "over", speed: null },
    ],
    translation_model: "qwen3.5:9b",
    translation_models: ["qwen3.5:4b", "qwen3.5:9b"],
    translation_catalog: null,
    ...over,
  };
}

/** A compute host older than `fit_as_fast`: it labels only the final pass. */
function olderHost(): HostInfo {
  return host({ models: host().models.map((m) => ({ ...m, fit_as_fast: null })) });
}

function withFinal(final: string): HostInfo {
  const h = host();
  return { ...h, current: { ...h.current, final } };
}

function withFast(fast: string): HostInfo {
  const h = host();
  return { ...h, current: { ...h.current, fast } };
}

describe("how well a model fits the compute host", () => {
  it("uses the compute host's own label for the final model", () => {
    expect(slotFit(host(), "final", "large-v3")).toBe("ok");
    expect(slotFit(host(), "final", "big")).toBe("tight");
    expect(slotFit(host(), "final", "huge")).toBe("over");
    expect(slotFit(host(), "final", "not-listed")).toBeNull();
    expect(comboFit(host())).toBe("ok");
    expect(comboFit(withFinal("huge"))).toBe("over");
  });

  it("uses the compute host's own label for the real-time model, not an estimate", () => {
    expect(slotFit(host(), "fast", "large-v3-turbo")).toBe("ok");
    // kotoba fits as the final model but is tight as the real-time one: each slot reads its own label.
    expect(slotFit(host(), "fast", "kotoba")).toBe("tight");
    expect(slotFit(host(), "final", "kotoba")).toBe("ok");
    expect(slotFit(host(), "fast", "huge")).toBe("over");
    expect(slotFit(host(), "fast", "big")).toBeNull();
    expect(slotFit(host(), "fast", "not-listed")).toBeNull();
  });

  it("cannot tell the real-time load from an older compute host", () => {
    for (const m of olderHost().models) expect(slotFit(olderHost(), "fast", m.id), m.id).toBeNull();
    // The final pass is still labelled.
    expect(slotFit(olderHost(), "final", "huge")).toBe("over");
  });
});

describe("recognition menus", () => {
  it("lists the downloaded models labelled 建議 and fit, 超出負荷 marked but selectable", () => {
    const options = hostSlotOptions(host(), "final");
    expect(options.map((o) => o.value)).toEqual(["large-v3-turbo", "large-v3", "kotoba", "big", "huge"]);
    // M13: only 建議 and problems are named; a model that fits says nothing.
    expect(options.map((o) => o.label)).toEqual([
      "large-v3-turbo",
      "large-v3（建議）",
      "kotoba",
      "big（⚠ 可能吃緊）",
      "huge（⚠ 超出負荷）",
    ]);
    expect(options.map((o) => o.fit)).toEqual(["ok", "ok", "ok", "tight", "over"]);
    const fast = hostSlotOptions(host(), "fast");
    expect(fast.map((o) => o.label)).toEqual([
      "large-v3-turbo（建議）",
      "large-v3",
      "kotoba（⚠ 可能吃緊）",
      "big",
      "huge（⚠ 超出負荷）",
    ]);
    expect(fast.map((o) => o.fit)).toEqual(["ok", "ok", "tight", null, "over"]);
    expect(hostSlotOptions(olderHost(), "fast").every((o) => o.fit === null)).toBe(true);
  });

  it("marks a final model the compute host measured as too slow, whatever its memory", () => {
    const measured = (fit: "ok" | "tight" | "over") => ({
      measured: true,
      device: "cuda",
      compute_type: "float16",
      speed_fit: fit,
      rtf: 0.5,
      final_busy: 0.5,
      sessions: 2,
      measured_at: "2026-12-02T08:00:00+00:00",
      estimated_cpu_latency_ms: null,
    });
    const slow = host({
      models: host().models.map((m) =>
        m.id === "large-v3-turbo" ? { ...m, speed: measured("over") } : m.id === "kotoba" ? { ...m, speed: measured("ok") } : m,
      ),
    });
    const final = hostSlotOptions(slow, "final");
    expect(final.find((o) => o.value === "large-v3-turbo")?.label).toBe("large-v3-turbo（⚠ 超出負荷）");
    expect(final.find((o) => o.value === "kotoba")?.label).toBe("kotoba");
    // The measurement is of the final pass: the real-time menu keeps to the memory report.
    expect(hostSlotOptions(slow, "fast").find((o) => o.value === "large-v3-turbo")?.label).toBe("large-v3-turbo（建議）");
  });

  it("keeps a current model the compute host no longer lists as downloaded", () => {
    const options = hostSlotOptions(withFinal("small"), "final");
    expect(options[0]).toEqual({ value: "small", label: "small（運算主機上沒有）", fit: null });
  });

  it("asks again only before switching to a 超出負荷 model", () => {
    expect(needsOverConfirm(host(), "final", "huge")).toBe(true);
    expect(needsOverConfirm(host(), "final", "big")).toBe(false);
    expect(needsOverConfirm(host(), "final", "large-v3")).toBe(false);
    // Already the current model: nothing to confirm.
    expect(needsOverConfirm(withFinal("huge"), "final", "huge")).toBe(false);
    expect(needsOverConfirm(host(), "fast", "huge")).toBe(true);
    expect(needsOverConfirm(host(), "fast", "kotoba")).toBe(false);
    // Unknown is not "over": no question, the warning after applying tells.
    expect(needsOverConfirm(host(), "fast", "big")).toBe(false);
    expect(needsOverConfirm(olderHost(), "fast", "huge")).toBe(false);
  });

  it("says what may happen in plain words, naming GPU or system memory", () => {
    expect(overConfirmText(host(), "huge")).toBe(
      "運算主機的顯示卡記憶體可能不夠，字幕可能變慢、跟不上或無法開始。仍要使用 huge 嗎？",
    );
    expect(overConfirmText(host({ device: "cpu", gpu: null }), "huge")).toContain("運算主機的記憶體可能不夠");
    setLocale("en");
    expect(overConfirmText(host(), "huge")).toContain("Use huge anyway?");
  });

  it("notes a tight current model under its menu, without asking", () => {
    expect(tightHint(withFinal("big"), "final")).toBe(t("hostModels.tight", { model: "big" }));
    expect(tightHint(host(), "final")).toBeNull();
    expect(tightHint(withFinal("huge"), "final")).toBeNull();
    expect(tightHint(withFast("kotoba"), "fast")).toBe(t("hostModels.tight", { model: "kotoba" }));
    expect(tightHint(host(), "fast")).toBeNull();
    expect(tightHint(withFast("big"), "fast")).toBeNull();
  });

  it("keeps warning while the current combination is too heavy", () => {
    expect(comboWarning(withFinal("huge"))).toEqual({ tone: "bad", text: t("hostModels.comboOver") });
    expect(comboWarning(withFinal("big"))).toEqual({ tone: "info", text: t("hostModels.comboTight") });
    expect(comboWarning(host())).toBeNull();
    expect(comboWarning(withFinal("not-listed"))).toBeNull();
  });

  it("builds the remote_host_set_models arguments", () => {
    expect(setModelArgs("asr", "final", "large-v3")).toEqual({ asr: { final_model: "large-v3" } });
    expect(setModelArgs("asr", "fast", "kotoba")).toEqual({ asr: { fast_model: "kotoba" } });
    expect(setModelArgs("translation", "final", "qwen3.5:9b")).toEqual({ translation: { final_model: "qwen3.5:9b" } });
  });
});

describe("translation menus", () => {
  it("lists what the compute host's translation server has installed", () => {
    expect(translationOptions(host(), "final")?.map((o) => o.value)).toEqual(["qwen3.5:4b", "qwen3.5:9b"]);
  });

  it("keeps a current model that is not installed, and an unset one", () => {
    const h = host();
    const missing = { ...h, current: { ...h.current, translation: { fast: "gone:1b", final: "" } } };
    expect(translationOptions(missing, "fast")?.[0]).toEqual({
      value: "gone:1b",
      label: "gone:1b（運算主機上沒有安裝）",
      fit: null,
    });
    expect(translationOptions(missing, "final")?.[0]).toEqual({ value: "", label: "（還沒設定）", fit: null });
  });

  it("offers nothing when the translation server did not answer", () => {
    expect(translationOptions(host({ translation_models: null }), "fast")).toBeNull();
  });
});

describe("translation models installed on the compute host", () => {
  it("lists each installed model in the server's order with what it is good at", () => {
    const rows = hostInstalledTranslationRows(host({ translation_models: ["qwen3.5:9b", "hy-mt1.5-7b"] }));
    expect(rows?.map((r) => r.name)).toEqual(["qwen3.5:9b", "hy-mt1.5-7b"]);
    expect(rows?.[0]?.description).toBe(translationDescription("qwen3.5:9b"));
    // A name without a tag is Ollama's :latest, as in the menus.
    expect(rows?.[1]?.description).toBe(translationDescription("hy-mt1.5-7b:latest"));
    expect(rows?.[0]?.known).toBe(true);
  });

  it("says kikitori has not evaluated a model it does not know", () => {
    const [row] = hostInstalledTranslationRows(host({ translation_models: ["deepseek-r1:14b"] })) ?? [];
    expect(row?.known).toBe(false);
    expect(row?.description).toBe(t("hostModels.installedUnknown"));
  });

  it("marks the models in use, by role, the same model with or without :latest", () => {
    const h = host({ translation_models: ["qwen3.5:4b", "qwen3.5:9b", "hy-mt1.5-7b:latest"] });
    const both = { ...h, current: { ...h.current, translation: { fast: "hy-mt1.5-7b", final: "hy-mt1.5-7b" } } };
    const rows = hostInstalledTranslationRows(both) ?? [];
    expect(rows.map((r) => r.inUse)).toEqual([
      null,
      null,
      t("tr.inUse", { roles: joinList([t("role.fast"), t("role.final")]) }),
    ]);
    const split = hostInstalledTranslationRows(host()) ?? [];
    expect(split.map((r) => r.inUse)).toEqual([
      t("tr.inUse", { roles: t("role.fast") }),
      t("tr.inUse", { roles: t("role.final") }),
    ]);
  });

  it("lists nothing when no model is installed, and is null when the server did not answer", () => {
    expect(hostInstalledTranslationRows(host({ translation_models: [] }))).toEqual([]);
    expect(hostInstalledTranslationRows(host({ translation_models: null }))).toBeNull();
  });

  it("marks nothing in use for an older compute host without translation settings", () => {
    const h = host();
    const rows = hostInstalledTranslationRows({ ...h, current: { ...h.current, translation: null } }) ?? [];
    expect(rows.map((r) => r.inUse)).toEqual([null, null]);
  });
});

describe("different live and final translation models on the compute host", () => {
  const ollama: TranslationCatalog = { pull: "ok", models: [] };
  const withPair = (fast: string, final: string, catalog: TranslationCatalog | null = ollama): HostInfo => {
    const h = host({ translation_catalog: catalog });
    return { ...h, current: { ...h.current, translation: { fast, final } } };
  };

  it("names both models and says it costs more when the host's Ollama runs two models", () => {
    expect(translationPairWarning(withPair("qwen3.5:4b", "qwen3.5:9b"))).toBe(
      t("engine.translation_models_differ", { fast_model: "qwen3.5:4b", final_model: "qwen3.5:9b" }),
    );
  });

  it("says nothing for one model, including the same model with and without :latest", () => {
    expect(translationPairWarning(withPair("qwen3.5:9b", "qwen3.5:9b"))).toBeNull();
    expect(translationPairWarning(withPair("hy-mt1.5-7b", "hy-mt1.5-7b:latest"))).toBeNull();
  });

  it("says nothing while either model is unset", () => {
    expect(translationPairWarning(withPair("", "qwen3.5:9b"))).toBeNull();
    expect(translationPairWarning(withPair("qwen3.5:4b", ""))).toBeNull();
  });

  it("says nothing for a cloud service, or when the host cannot tell what its server is", () => {
    expect(translationPairWarning(withPair("deepseek-a", "deepseek-b", { pull: "not_ollama", models: [] }))).toBeNull();
    expect(translationPairWarning(withPair("qwen3.5:4b", "qwen3.5:9b", { pull: "unreachable", models: [] }))).toBeNull();
    expect(translationPairWarning(withPair("qwen3.5:4b", "qwen3.5:9b", null))).toBeNull();
  });

  it("says nothing to an older compute host without translation settings", () => {
    const h = host({ translation_catalog: ollama });
    expect(translationPairWarning({ ...h, current: { ...h.current, translation: null } })).toBeNull();
  });
});

describe("downloads on the compute host", () => {
  const progress = (over: Partial<HostDownloadProgress> = {}): HostDownloadProgress => ({
    model: "heavy",
    downloaded_bytes: 50,
    total_bytes: 200,
    state: "downloading",
    error: null,
    code: null,
    model_kind: "asr",
    ...over,
  });

  it("lists the models not downloaded yet, a heavy one flagged but still offered", () => {
    const rows = hostDownloadRows(host(), new Map([["heavy", progress()]]));
    expect(rows.map((r) => [r.id, r.need, r.fitText, r.heavy])).toEqual([
      ["small", "需要 0.6 GB", "跑得動", false],
      ["heavy", "需要 6.8 GB", "超出負荷", true],
    ]);
    expect(rows[1]?.progress?.downloaded_bytes).toBe(50);
    // Memory and speed as two labels; an unmeasured model never reads as smooth.
    expect(rows.map((r) => r.tags.map((x) => x.text))).toEqual([
      ["記憶體夠", "還沒測過"],
      ["記憶體不夠", "還沒測過"],
    ]);
  });

  it("follows the progress events and forgets a finished download", () => {
    let map = applyHostDownload(new Map(), progress());
    expect(downloadPercent(map.get("heavy")!)).toBe(25);
    expect(downloadText(map.get("heavy")!)).toBe("運算主機下載中 25%");
    expect(downloadText(progress({ total_bytes: 0 }))).toBe("運算主機下載中…");
    expect(downloadPercent(progress({ total_bytes: 0 }))).toBeNull();
    map = applyHostDownload(map, progress({ state: "error", error: "disk full" }));
    // An older compute host sends no code: its own words are all there is.
    expect(downloadText(map.get("heavy")!)).toBe("運算主機下載 heavy 失敗：disk full");
    // Item 10: with the code, the same plain sentence as this computer's own downloads.
    expect(downloadText(progress({ state: "error", error: "x", code: "disk_full" }))).toBe(
      "運算主機下載 heavy 失敗：硬碟空間不足。清出空間後按「重新下載」。",
    );
    map = applyHostDownload(map, progress({ state: "done" }));
    expect(map.has("heavy")).toBe(false);
  });
});

describe("translation models the compute host can download (host-translation-download)", () => {
  const SAKURA = "hf.co/SakuraLLM/Sakura-GalTransl-7B-v3:IQ4_XS";
  const catalog = (over: Partial<TranslationCatalog> = {}): TranslationCatalog => ({
    pull: "ok",
    models: [
      {
        name: "qwen3.5:9b",
        label: "Qwen3.5 9B",
        approx_gb: 6.6,
        license: "Apache-2.0",
        commercial_use: true,
        excluded_regions: [],
        recommended_for: ["final"],
        fit: "ok",
      },
      {
        name: SAKURA,
        label: "Sakura-GalTransl 7B v3",
        approx_gb: 4.3,
        license: "CC BY-NC-SA 4.0",
        commercial_use: false,
        excluded_regions: [],
        recommended_for: [],
        fit: "over",
      },
      {
        name: "hy-mt1.5-7b:latest",
        label: "hy-mt1.5-7b:latest",
        approx_gb: null,
        license: "Tencent HY Community License",
        commercial_use: true,
        excluded_regions: ["EU", "UK", "KR"],
        recommended_for: ["fast", "final"],
        fit: null,
      },
    ],
    ...over,
  });
  const pulling = (over: Partial<HostDownloadProgress> = {}): HostDownloadProgress => ({
    model: SAKURA,
    downloaded_bytes: 30,
    total_bytes: 100,
    state: "downloading",
    error: null,
    code: null,
    model_kind: "translation",
    ...over,
  });

  it("lists each model with its size, recommendation, license notes and load", () => {
    const rows = hostTranslationRows(host({ translation_catalog: catalog() }), new Map())!;
    expect(rows.map((r) => [r.name, r.label, r.showName, r.size, r.recommended, r.notes, r.license, r.heavy])).toEqual([
      ["qwen3.5:9b", "Qwen3.5 9B", true, "約 6.6 GB", "建議：完整", [], "授權 Apache-2.0", false],
      [SAKURA, "Sakura-GalTransl 7B v3", true, "約 4.3 GB", null, ["不可商用"], "授權 CC BY-NC-SA 4.0", true],
      [
        "hy-mt1.5-7b:latest",
        "hy-mt1.5-7b:latest",
        false,
        null,
        t("common.recommendedFor", { roles: joinList([t("role.fast"), t("role.final")]) }),
        [t("tr.regionExcluded", { regions: regionNames(["EU", "UK", "KR"]) })],
        "授權 Tencent HY Community License",
        false,
      ],
    ]);
    // Only the memory label: the compute host has not measured a translation model's speed.
    expect(rows.map((r) => r.tags.map((x) => x.text))).toEqual([["記憶體夠"], ["記憶體不夠"], []]);
  });

  it("gives each built-in model its short description, and none to a name kikitori does not know", () => {
    const unknown = { ...catalog().models[0]!, name: "someone/custom:7b", label: "someone/custom:7b" };
    const rows = hostTranslationRows(host({ translation_catalog: catalog({ models: [...catalog().models, unknown] }) }), new Map())!;
    expect(rows.map((r) => r.description)).toEqual([
      translationDescription("qwen3.5:9b"),
      translationDescription(SAKURA),
      translationDescription("hy-mt1.5-7b:latest"),
      null,
    ]);
    expect(rows[0]!.description).toBeTruthy();
  });

  it("shows the pull in flight on its row", () => {
    const rows = hostTranslationRows(host({ translation_catalog: catalog() }), new Map([[SAKURA, pulling()]]))!;
    expect(rows.map((r) => r.progress?.downloaded_bytes ?? null)).toEqual([null, 30, null]);
    expect(downloadText(rows[1]!.progress!)).toBe("運算主機下載中 30%");
  });

  it("is null for a compute host too old to download translation models", () => {
    expect(hostTranslationRows(host(), new Map())).toBeNull();
    expect(catalogBlockedText(host())).toBeNull();
  });

  it("says why the buttons are off when the translation server cannot download", () => {
    expect(catalogBlockedText(host({ translation_catalog: catalog() }))).toBeNull();
    expect(catalogBlockedText(host({ translation_catalog: catalog({ pull: "unreachable" }) }))).toBe(
      "運算主機連不上它的翻譯伺服器（Ollama），請先在那台啟動 Ollama。",
    );
    expect(catalogBlockedText(host({ translation_catalog: catalog({ pull: "auth_failed" }) }))).toBe(
      t("hostModels.pull.authFailed"),
    );
    expect(catalogBlockedText(host({ translation_catalog: catalog({ pull: "not_ollama" }) }))).toBe(
      t("hostModels.pull.notOllama"),
    );
  });
});

describe("errors from the compute host", () => {
  it("explains the management codes and the connection codes in plain words", () => {
    expect(hostManageErrorText("remote_model_not_downloaded", "x")).toBe(t("hostModels.error.notDownloaded"));
    expect(hostManageErrorText("remote_translation_model_missing", "x")).toBe(t("hostModels.error.translationMissing"));
    expect(hostManageErrorText("remote_download_in_progress", "x")).toBe(t("hostModels.error.downloadInProgress"));
    expect(hostManageErrorText("remote_unknown_model", "x")).toBe(t("hostModels.error.unknownModel"));
    expect(hostManageErrorText("remote_error", "x")).toBe(t("hostModels.error.other"));
    // host-translation-download: the same words as the disabled buttons.
    expect(hostManageErrorText("remote_translation_server_unreachable", "x")).toBe(t("hostModels.pull.unreachable"));
    expect(hostManageErrorText("remote_translation_server_auth_failed", "x")).toBe(t("hostModels.pull.authFailed"));
    expect(hostManageErrorText("remote_pull_unsupported", "x")).toBe(t("hostModels.pull.notOllama"));
    expect(hostManageErrorText("remote_unreachable", "x")).toBe(describeStatusError("remote_unreachable", null));
    expect(hostManageErrorText("internal_error", "fallback")).toBe("fallback");
    expect(hostManageErrorText(null, "fallback")).toBe("fallback");
  });
});
