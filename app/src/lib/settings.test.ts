import { describe, expect, it } from "vitest";

import engine from "./testdata/engine-fake-nvidia.json";
import {
  DEFAULT_OVERLAY_STYLE,
  DEFAULT_SETTINGS,
  combinationFieldForEnginePath,
  combinationFormFromSettings,
  combinationPatch,
  devicePatch,
  formFieldForEnginePath,
  formFromSettings,
  overlayStyleFromSubtitle,
  parseAppliedRecommendation,
  SETTINGS_FIELDS,
  defaultAppearancePatch,
  NEW_INSTALL_ORIGINAL_SCALE_PERCENT,
  fieldEffect,
  isStyleField,
  parseSettingsResult,
  settingsFieldDiffers,
  settingsFieldPatch,
  settingsPatchFromForm,
  validateSettingsField,
  uiLocalePatch,
  validateCombinationForm,
  validateSettingsForm,
} from "./settings";
import { ValidationError } from "./validate";

const validForm = () => formFromSettings(DEFAULT_SETTINGS);
const validCombo = () => combinationFormFromSettings(DEFAULT_SETTINGS);

describe("validateSettingsForm", () => {
  it("accepts the defaults", () => {
    expect(validateSettingsForm(validForm())).toEqual({});
  });

  it.each([
    ["base_url", "ftp://x"],
    ["base_url", "not a url"],
    ["base_url", ""],
    ["api_key_env", "1ABC"],
    ["api_key_env", "MY-KEY"],
    ["api_key_env", "sk-actual-secret value"],
    ["font_size", "13"],
    ["font_size", "abc"],
    ["background_opacity_percent", "101"],
    ["background_opacity_percent", "-1"],
    ["position", "left"],
    ["max_lines", "4"],
    ["max_line_em", "5"],
    ["max_line_em", "61"],
    ["max_line_em", "x"],
    ["original_scale_percent", "49"],
    ["original_scale_percent", "151"],
    ["original_position", "left"],
    ["min_display_secs", "10.5"],
    ["min_display_secs", "-1"],
    ["min_display_secs", "1,5"],
    ["min_display_secs", ""],
    ["idle_clear_secs", "601"],
    ["idle_clear_secs", "1.5"],
    ["obs_output", "everything"],
  ] as const)("flags %s = %j", (field, value) => {
    const errors = validateSettingsForm({ ...validForm(), [field]: value });
    expect(errors[field]).toBeTruthy();
  });
});

describe("settings patch", () => {
  it("builds a partial settings object with the licence region and overlay style (languages have their own section)", () => {
    const patch = settingsPatchFromForm({
      ...validForm(),
      base_url: "  https://api.example.com/v1 ",
      allow_restricted: true,
      background_opacity_percent: "30",
      position: "top",
    });
    expect(patch).toEqual({
      translation: {
        base_url: "https://api.example.com/v1",
        api_key_env: "KIKITORI_TRANSLATE_API_KEY",
        allow_restricted: true,
        multi_turn: false,
        partial_prefill: false,
      },
      subtitle: {
        font_size: 32,
        background_opacity: 0.3,
        position: "top",
        max_lines: 2,
        min_display_ms: 1500,
        idle_clear_secs: 8,
        // The form starts from DEFAULT_SETTINGS: a new install's 72 % (X-18).
        pace_by_length: false, max_line_em: 0, original_scale_percent: 72, original_position: "above", furigana_first_only: false,
        obs_output: "off",
      },
      ui: { auto_save_transcripts: false },
      shortcuts: { enabled: true },
    });
  });

  it("stores reading rhythm, the OBS choice and auto-save (seconds become milliseconds)", () => {
    const form = {
      ...validForm(),
      min_display_secs: "2.25",
      idle_clear_secs: "0",
      obs_output: "both",
      auto_save_transcripts: true,
    };
    expect(validateSettingsForm(form)).toEqual({});
    const patch = settingsPatchFromForm(form) as { subtitle: Record<string, unknown>; ui: Record<string, unknown> };
    expect(patch.subtitle).toMatchObject({ min_display_ms: 2250, idle_clear_secs: 0, obs_output: "both" });
    expect(patch.ui).toEqual({ auto_save_transcripts: true });
    // Round trip through the settings the engine stores.
    const back = parseSettingsResult({ settings: { subtitle: patch.subtitle, ui: patch.ui } }).settings;
    expect(formFromSettings(back)).toMatchObject({
      min_display_secs: "2.25",
      idle_clear_secs: "0",
      obs_output: "both",
      auto_save_transcripts: true,
    });
    // obs_output stays out of the style Rust validates (deny_unknown_fields).
    expect(back.subtitle).not.toHaveProperty("obs_output");
  });

  it("stores the reading layout (G7) and reads older settings without it", () => {
    const form = {
      ...validForm(),
      pace_by_length: true,
      max_line_em: "13",
      original_scale_percent: "120",
      original_position: "below",
      furigana_first_only: true,
    };
    expect(validateSettingsForm(form)).toEqual({});
    const patch = settingsPatchFromForm(form) as { subtitle: Record<string, unknown> };
    expect(patch.subtitle).toMatchObject({
      pace_by_length: true,
      max_line_em: 13,
      original_scale_percent: 120,
      original_position: "below",
      furigana_first_only: true,
    });
    const back = parseSettingsResult({ settings: { subtitle: patch.subtitle } }).settings;
    expect(formFromSettings(back)).toMatchObject({ max_line_em: "13", original_position: "below" });
    // An engine file from 0.2.0 has none of these: the old look.
    const old = parseSettingsResult({ settings: { subtitle: { font_size: 32 } } }).settings.subtitle;
    expect(old).toMatchObject({
      pace_by_length: false,
      max_line_em: 0,
      original_scale_percent: 62,
      original_position: "above",
      furigana_first_only: false,
    });
    expect(validateSettingsForm({ ...validForm(), max_line_em: "0" })).toEqual({});
  });

  it("never sends translation models from the settings page", () => {
    const patch = settingsPatchFromForm(validForm()) as { translation: Record<string, unknown> };
    expect(patch.translation).not.toHaveProperty("fast_model");
    expect(patch.translation).not.toHaveProperty("final_model");
  });

  it("defaults allow_restricted to false", () => {
    expect(DEFAULT_SETTINGS.translation.allow_restricted).toBe(false);
    expect(validForm().allow_restricted).toBe(false);
  });

  it("remembers the device per mode", () => {
    expect(devicePatch("interpret", null)).toEqual({ mode: "interpret", interpret: { device_id: null } });
  });
});

describe("one field at a time (WP2)", () => {
  it("checks one field without the others: a wrong URL does not stop the font size", () => {
    const form = { ...validForm(), base_url: "ftp://x", font_size: "40" };
    expect(validateSettingsField(form, "base_url")).toBeTruthy();
    expect(validateSettingsField(form, "font_size")).toBeNull();
    expect(settingsFieldPatch(form, "font_size")).toEqual({ subtitle: { font_size: 40 } });
  });

  it.each([
    ["base_url", { base_url: "  https://x.example/v1 " }, { translation: { base_url: "https://x.example/v1" } }],
    ["api_key_env", { api_key_env: " MY_KEY " }, { translation: { api_key_env: "MY_KEY" } }],
    ["allow_restricted", { allow_restricted: true }, { translation: { allow_restricted: true } }],
    ["multi_turn", { multi_turn: true }, { translation: { multi_turn: true } }],
    ["partial_prefill", { partial_prefill: true }, { translation: { partial_prefill: true } }],
    ["background_opacity_percent", { background_opacity_percent: "30" }, { subtitle: { background_opacity: 0.3 } }],
    ["min_display_secs", { min_display_secs: "2.5" }, { subtitle: { min_display_ms: 2500 } }],
    ["original_position", { original_position: "below" }, { subtitle: { original_position: "below" } }],
    ["furigana_first_only", { furigana_first_only: true }, { subtitle: { furigana_first_only: true } }],
    ["obs_output", { obs_output: "both" }, { subtitle: { obs_output: "both" } }],
    ["auto_save_transcripts", { auto_save_transcripts: true }, { ui: { auto_save_transcripts: true } }],
    ["shortcuts_enabled", { shortcuts_enabled: false }, { shortcuts: { enabled: false } }],
  ] as const)("stores only %s", (field, change, patch) => {
    expect(settingsFieldPatch({ ...validForm(), ...change }, field)).toEqual(patch);
  });

  it("has a patch for every field of the page, and the style fields go to the overlay", () => {
    for (const field of SETTINGS_FIELDS) expect(() => settingsFieldPatch(validForm(), field)).not.toThrow();
    expect(SETTINGS_FIELDS.filter(isStyleField)).toHaveLength(11);
    expect(isStyleField("obs_output")).toBe(false);
  });

  it("tells whether a field differs from the saved settings (1.50 s is the saved 1.5 s)", () => {
    expect(settingsFieldDiffers({ ...validForm(), min_display_secs: "1.50" }, DEFAULT_SETTINGS, "min_display_secs")).toBe(false);
    expect(settingsFieldDiffers({ ...validForm(), font_size: "33" }, DEFAULT_SETTINGS, "font_size")).toBe(true);
    expect(settingsFieldDiffers({ ...validForm(), font_size: "33" }, DEFAULT_SETTINGS, "position")).toBe(false);
  });

  it("says which fields wait for the next start", () => {
    expect(fieldEffect("base_url")).toBe("next_start");
    expect(fieldEffect("multi_turn")).toBe("next_start");
    expect(fieldEffect("font_size")).toBe("now");
    expect(fieldEffect("shortcuts_enabled")).toBe("now");
  });

  it("puts every appearance value back to its default, not the OBS choice", () => {
    expect(defaultAppearancePatch()).toEqual({ subtitle: DEFAULT_OVERLAY_STYLE });
    // X-18: the default is the new install's 72 %, not the 62 % an old settings file without the field keeps.
    expect(DEFAULT_OVERLAY_STYLE.original_scale_percent).toBe(NEW_INSTALL_ORIGINAL_SCALE_PERCENT);
    expect(NEW_INSTALL_ORIGINAL_SCALE_PERCENT).toBe(72);
  });
});

describe("parseSettingsResult", () => {
  it("reads the WP6 translation experiments and the global shortcuts switch", () => {
    const { settings, warnings } = parseSettingsResult({
      settings: { translation: { multi_turn: true, partial_prefill: true }, shortcuts: { enabled: false } },
    });
    expect(settings.translation).toMatchObject({ multi_turn: true, partial_prefill: true });
    expect(settings.shortcuts).toEqual({ enabled: false });
    expect(warnings).toEqual([]);
    const fallback = parseSettingsResult({ settings: { translation: { multi_turn: "yes" }, shortcuts: { enabled: 1 } } });
    expect(fallback.settings.translation.multi_turn).toBe(false);
    expect(fallback.settings.shortcuts.enabled).toBe(true);
    expect(fallback.warnings).toEqual(["translation.multi_turn", "shortcuts.enabled"]);
    expect(formFromSettings(settings)).toMatchObject({ multi_turn: true, partial_prefill: true, shortcuts_enabled: false });
  });

  it("reads the revision, and null when it is missing or not a non-negative integer", () => {
    expect(parseSettingsResult({ settings: {}, revision: 7 }).revision).toBe(7);
    expect(parseSettingsResult({ settings: {}, revision: 0 }).revision).toBe(0);
    for (const bad of [undefined, null, -1, 1.5, "7", Number.NaN, Number.MAX_SAFE_INTEGER + 1]) {
      expect(parseSettingsResult({ settings: {}, revision: bad }).revision).toBeNull();
    }
  });

  it("reads the engine result and falls back on bad fields with warnings", () => {
    const { settings, warnings, path } = parseSettingsResult({
      settings: {
        mode: "interpret",
        partner_language: "<b>",
        interpret: { device_id: "mic-1" },
        asr: { fast_model: "tiny", final_model: "small", device: "cuda" },
        translation: { base_url: "http://h/v1", fast_model: "a", final_model: "b", api_key_env: "K" },
        subtitle: { font_size: 500, background_opacity: "x", position: "top" },
      },
      path: "C:/x/settings.json",
    });
    expect(path).toBe("C:/x/settings.json");
    expect(settings.mode).toBe("interpret");
    expect(settings.partner_language).toBe("ja");
    expect(warnings).toContain("partner_language");
    expect(settings.interpret_device_id).toBe("mic-1");
    expect(settings.subtitle).toEqual({
      font_size: 96,
      background_opacity: DEFAULT_OVERLAY_STYLE.background_opacity,
      position: "top",
      max_lines: DEFAULT_OVERLAY_STYLE.max_lines,
      min_display_ms: DEFAULT_OVERLAY_STYLE.min_display_ms,
      idle_clear_secs: DEFAULT_OVERLAY_STYLE.idle_clear_secs,
      pace_by_length: false, max_line_em: 0, original_scale_percent: 62, original_position: "above", furigana_first_only: false,
    });
  });

  it("reads reading rhythm and the OBS choice, clamping and falling back", () => {
    const { settings, warnings } = parseSettingsResult({
      settings: {
        subtitle: { min_display_ms: 99_999, idle_clear_secs: -3, obs_output: "translation" },
        ui: { auto_save_transcripts: true },
      },
    });
    expect(settings.subtitle.min_display_ms).toBe(10_000);
    expect(settings.subtitle.idle_clear_secs).toBe(0);
    expect(settings.obs_output).toBe("translation");
    expect(settings.ui.auto_save_transcripts).toBe(true);
    expect(warnings).toEqual([]);
    const bad = parseSettingsResult({ settings: { subtitle: { obs_output: "all" }, ui: { auto_save_transcripts: "yes" } } });
    expect(bad.settings.obs_output).toBe("off");
    expect(bad.settings.ui.auto_save_transcripts).toBe(false);
    expect(bad.warnings).toEqual(expect.arrayContaining(["subtitle.obs_output", "ui.auto_save_transcripts"]));
  });

  it("reads schema 2 fields", () => {
    const { settings, warnings } = parseSettingsResult(engine["settings.apply_recommendation"]);
    expect(warnings).toEqual([]);
    expect(settings.asr).toEqual({
      fast_model: "base",
      final_model: "small",
      device: "cpu",
      fast_compute_type: "int8",
      final_compute_type: "int8",
      fast_cpu_threads: 4,
      final_cpu_threads: 4,
      cuda_library_dirs: [],
    });
    expect(settings.translation.allow_restricted).toBe(false);
  });

  it("warns about malformed schema 2 fields instead of failing", () => {
    const { settings, warnings } = parseSettingsResult({
      settings: {
        asr: { fast_compute_type: "int4", fast_cpu_threads: 0, final_cpu_threads: 1.5, cuda_library_dirs: "C:/x" },
        translation: { allow_restricted: "yes" },
      },
    });
    expect(settings.asr.fast_compute_type).toBeNull();
    expect(settings.asr.fast_cpu_threads).toBeNull();
    expect(settings.asr.cuda_library_dirs).toEqual([]);
    expect(settings.translation.allow_restricted).toBe(false);
    expect(warnings).toEqual(
      expect.arrayContaining([
        "asr.fast_compute_type",
        "asr.fast_cpu_threads",
        "asr.final_cpu_threads",
        "asr.cuda_library_dirs",
        "translation.allow_restricted",
      ]),
    );
  });

  it("reports whether the settings file is new (first run)", () => {
    expect(parseSettingsResult(engine["settings.get"]).isNew).toBe(true);
    expect(parseSettingsResult(engine["settings.apply_recommendation"]).isNew).toBe(false);
    // An older engine does not send is_new: never treat that as a first run.
    expect(parseSettingsResult({ settings: {} }).isNew).toBe(false);
    expect(parseSettingsResult({ settings: {}, is_new: "yes" }).isNew).toBe(false);
  });

  it("reads the glossary the engine reports, and defaults it for older engines", () => {
    const fromEngine = parseSettingsResult(engine["settings.get"]);
    expect(fromEngine.settings.translation.glossary).toEqual({ builtin: true, entries: [], corrections: [] });
    expect(fromEngine.warnings).toEqual([]);
    const old = parseSettingsResult({ settings: { translation: {} } });
    expect(old.settings.translation.glossary).toEqual({ builtin: true, entries: [], corrections: [] });
    expect(old.warnings).toEqual([]);
    const custom = parseSettingsResult({
      settings: { translation: { glossary: { builtin: false, entries: [{ source: "a", target: "b", target_language: "en" }] } } },
    });
    expect(custom.settings.translation.glossary).toEqual({
      builtin: false,
      entries: [{ source: "a", target: "b", target_language: "en" }],
      corrections: [],
    });
  });

  it("reads speaker labels, defaulting them for older engines (speaker-labels.md)", () => {
    expect(parseSettingsResult({ settings: {} }).settings.speakers).toEqual({ enabled: false, count: null });
    expect(DEFAULT_SETTINGS.speakers).toEqual({ enabled: false, count: null });
    const on = parseSettingsResult({ settings: { speakers: { enabled: true, count: 4 } } });
    expect(on.settings.speakers).toEqual({ enabled: true, count: 4 });
    expect(on.warnings).toEqual([]);
    for (const count of [1, 7, 2.5, "3"]) {
      const bad = parseSettingsResult({ settings: { speakers: { enabled: true, count } } });
      expect(bad.settings.speakers).toEqual({ enabled: true, count: null });
      expect(bad.warnings.length).toBeGreaterThan(0);
    }
  });

  it("reads dismissed recommendations from the opaque ui object", () => {
    expect(parseSettingsResult(engine["settings.get"]).settings.ui).toEqual({
      dismissed_recommendations: [],
      locale: "system",
      auto_save_transcripts: false,
      gpu_reminder_dismissed: false,
      performance_notice_seen: null,
      performance_confirmed_combo: null,
    });
    expect(parseSettingsResult({ settings: { ui: { gpu_reminder_dismissed: true } } }).settings.ui.gpu_reminder_dismissed).toBe(true);
    const badGpu = parseSettingsResult({ settings: { ui: { gpu_reminder_dismissed: "yes" } } });
    expect(badGpu.settings.ui.gpu_reminder_dismissed).toBe(false);
    expect(badGpu.warnings).toContain("ui.gpu_reminder_dismissed");
    const ok = parseSettingsResult({ settings: { ui: { dismissed_recommendations: ["0123456789abcdef"], other: 1 } } });
    expect(ok.settings.ui.dismissed_recommendations).toEqual(["0123456789abcdef"]);
    expect(ok.warnings).toEqual([]);
    const bad = parseSettingsResult({ settings: { ui: { dismissed_recommendations: ["x", 3] } } });
    expect(bad.settings.ui.dismissed_recommendations).toEqual([]);
    expect(bad.warnings).toContain("ui.dismissed_recommendations");
  });

  it("reads the interface language from ui.locale, keeping unknown future locales quiet", () => {
    const read = (locale: unknown) => parseSettingsResult({ settings: { ui: { locale } } });
    expect(read(undefined).settings.ui.locale).toBe("system");
    expect(read("system").settings.ui.locale).toBe("system");
    expect(read("pt-BR").settings.ui.locale).toBe("pt-BR");
    expect(read("en").warnings).toEqual([]);
    // A locale added by a later version: follow the system, without a "bad field" notice.
    const future = read("sw");
    expect(future.settings.ui.locale).toBe("system");
    expect(future.warnings).toEqual([]);
    const bad = read(42);
    expect(bad.settings.ui.locale).toBe("system");
    expect(bad.warnings).toContain("ui.locale");
  });

  it("stores the interface language under ui without touching other ui keys", () => {
    // The engine deep-merges settings.set, so sending only ui.locale keeps dismissed_recommendations.
    expect(uiLocalePatch("ja")).toEqual({ ui: { locale: "ja" } });
    expect(uiLocalePatch("system")).toEqual({ ui: { locale: "system" } });
  });

  it("uses defaults for an empty subtitle object, keeping the old original size for an old file", () => {
    // A settings file without original_scale_percent was saved before X-18: its overlay keeps looking the same.
    const old = { ...DEFAULT_OVERLAY_STYLE, original_scale_percent: 62 };
    expect(overlayStyleFromSubtitle({})).toEqual(old);
    expect(overlayStyleFromSubtitle(null)).toEqual(old);
    // A new install's file has it (the engine's NEW_INSTALL_SUBTITLE).
    expect(overlayStyleFromSubtitle({ original_scale_percent: 72 }).original_scale_percent).toBe(72);
  });
});

describe("parseAppliedRecommendation", () => {
  it("reads what the engine wrote, the new settings and the recommendation", () => {
    const r = parseAppliedRecommendation(engine["settings.apply_recommendation"]);
    expect(r.path).toBe("C:/fake/settings.json");
    expect(r.settings.asr.device).toBe("cpu");
    expect(r.applied).toMatchObject({ asr: { device: "cpu", fast_cpu_threads: 4 } });
    expect(r.recommendation.tier).toBe("cpu");
  });

  it("accepts applied = null (only_if_new and settings were already saved)", () => {
    const r = parseAppliedRecommendation({ ...engine["settings.apply_recommendation"], applied: null });
    expect(r.applied).toBeNull();
  });

  it("rejects a result without applied or recommendation", () => {
    const { applied: _a, ...noApplied } = engine["settings.apply_recommendation"];
    expect(() => parseAppliedRecommendation(noApplied)).toThrow(ValidationError);
    const { recommendation: _r, ...noRec } = engine["settings.apply_recommendation"];
    expect(() => parseAppliedRecommendation(noRec)).toThrow(ValidationError);
  });
});

describe("validateCombinationForm", () => {
  it("accepts the defaults (automatic precision and threads)", () => {
    expect(validateCombinationForm(validCombo())).toEqual({});
  });

  it.each([
    ["fast_model", ""],
    ["final_model", "../x"],
    ["device", "tpu"],
    ["translation_fast", "  "],
    ["translation_final", "m".repeat(201)],
    ["fast_compute_type", "int4"],
    ["fast_cpu_threads", "0"],
    ["final_cpu_threads", "257"],
    ["final_cpu_threads", "2.5"],
    ["cuda_library_dirs", "relative\\bin"],
    ["cuda_library_dirs", Array.from({ length: 17 }, (_, i) => `C:\\cuda${i}`).join("\n")],
  ] as const)("flags %s = %j", (field, value) => {
    const errors = validateCombinationForm({ ...validCombo(), [field]: value });
    expect(errors[field]).toBeTruthy();
  });

  it("accepts Windows, UNC and POSIX absolute library folders", () => {
    const dirs = "C:\\CUDA\\bin\n\n  \\\\server\\cuda  \n/usr/local/cuda/lib64";
    expect(validateCombinationForm({ ...validCombo(), cuda_library_dirs: dirs })).toEqual({});
  });
});

describe("combinationPatch", () => {
  it("sends every field, with automatic values as explicit null", () => {
    expect(combinationPatch(validCombo())).toEqual({
      asr: {
        fast_model: "base",
        final_model: "small",
        device: "auto",
        fast_compute_type: null,
        final_compute_type: null,
        fast_cpu_threads: null,
        final_cpu_threads: null,
        cuda_library_dirs: [],
      },
      translation: { fast_model: "qwen3.5:4b", final_model: "qwen3.5:4b" },
    });
  });

  it("converts advanced inputs", () => {
    const patch = combinationPatch({
      ...validCombo(),
      device: "cuda",
      final_compute_type: "int8_float16",
      fast_cpu_threads: " 6 ",
      cuda_library_dirs: "C:\\a\r\n\r\nD:\\b ",
      translation_final: " qwen3.5:9b ",
    }) as { asr: Record<string, unknown>; translation: Record<string, unknown> };
    expect(patch.asr).toMatchObject({
      device: "cuda",
      fast_compute_type: null,
      final_compute_type: "int8_float16",
      fast_cpu_threads: 6,
      cuda_library_dirs: ["C:\\a", "D:\\b"],
    });
    expect(patch.translation.final_model).toBe("qwen3.5:9b");
  });

  it("round-trips through the form", () => {
    const settings = parseSettingsResult(engine["settings.apply_recommendation"]).settings;
    const patch = combinationPatch(combinationFormFromSettings(settings)) as { asr: Record<string, unknown> };
    expect(patch.asr).toEqual({ ...settings.asr });
  });
});

describe("engine field paths", () => {
  it("maps settings page paths", () => {
    expect(formFieldForEnginePath("translation.base_url: must be http or https")).toBe("base_url");
    expect(formFieldForEnginePath("translation.allow_restricted: expected a boolean")).toBe("allow_restricted");
    expect(formFieldForEnginePath("subtitle.font_size: too big")).toBe("font_size");
    expect(formFieldForEnginePath("pipeline.context_lines: bad")).toBeNull();
  });

  it("maps combination paths, including list items", () => {
    expect(combinationFieldForEnginePath("asr.fast_cpu_threads: expected an integer in [1, 256], got 0")).toBe(
      "fast_cpu_threads",
    );
    expect(combinationFieldForEnginePath("asr.cuda_library_dirs[2]: expected an absolute path")).toBe(
      "cuda_library_dirs",
    );
    expect(combinationFieldForEnginePath("translation.final_model: empty")).toBe("translation_final");
    expect(combinationFieldForEnginePath("translation.base_url: bad")).toBeNull();
  });
});
