/**
 * Shared types for data crossing the Rust ↔ webview boundary.
 *
 * Role: the TypeScript mirror of the engine protocol (docs/specs/app-architecture.md,
 * docs/specs/pipeline-engine.md) and of the bridge/overlay payloads defined in
 * app/src-tauri/src. Values of these types only exist after passing the
 * validators in `validate.ts`.
 */

import type { UiLocalePreference } from "./i18n";
import type { DownloadErrorCode } from "./download-error";
import type { EngineMessage } from "./messages";
import type { ModelSpeed, SpeedFit, SpeedRecord } from "./perf";
import type { ComputeSettings } from "./remote";
import type { RubySpan } from "./ruby";
import type { OverlayStatus } from "./session-health";

export type Mode = "media" | "interpret";

/** Who said a line in interpret mode (G3). */
export type Speaker = "self" | "partner";

export interface SubtitleEvent {
  utterance_id: number;
  original: string;
  translation: string;
  source_language: string;
  target_language: string;
  is_final: boolean;
  start_sample: number;
  end_sample: number;
  session_id: number | null;
  /**
   * Partials only: code points at the start of `original` that will not change
   * any more (competitive-features.md F2). null for finals and older engines.
   */
  stable_chars: number | null;
  /**
   * Partials only: code points at the start of `translation` that match the
   * previous complete partial translation (docs/specs/v0.3-features.md G1).
   * Absent or null for finals and older engines.
   */
  translation_stable_chars?: number | null;
  /**
   * Interpret mode only (G3): who said this line — "self" when the original
   * is the user's own language, "partner" otherwise. Absent or null in media mode.
   */
  speaker?: Speaker | null;
  /**
   * Media-mode finals with speaker labels on (docs/specs/speaker-labels.md):
   * which speaker said the line, from 1, numbered afresh each session. Absent
   * or null when unlabelled.
   */
  voice?: number | null;
  /** Finals only: end of speech → final sent, in ms (F4); null when unknown. */
  latency_ms: number | null;
  /**
   * Furigana over the kanji of a Japanese `original` (docs/specs/furigana.md):
   * code-point offsets and hiragana readings. null when the engine did not
   * annotate the line (furigana off, not Japanese, older engine) or sent an
   * invalid list.
   */
  ruby: readonly RubySpan[] | null;
}

/** `metrics` event (F4): about once a second while a session runs. */
export interface MetricsEvent {
  session_id: number | null;
  /** Input level (RMS), -120 (silence) to 0 dBFS. */
  level_dbfs: number;
  /** Complete sentences waiting for the final pass. */
  backlog: number;
  /** Median of recent final latencies in ms; null before the first final. */
  latency_ms_median: number | null;
  /** v0.3 G8: level inside sentences over ~10 s; null when there were none (or an older engine). */
  speech_level_dbfs?: number | null;
  /** v0.3 G8: level between sentences (music, game sounds) over the same window. */
  background_level_dbfs?: number | null;
  /** Remote compute: round trip to the compute host in ms; null/absent when local or unknown. */
  rtt_ms?: number | null;
  /**
   * compute-capacity.md: share of the last 30 s the final pass spent computing (0–1);
   * null before the first final sentence, from an older engine, or when out of range.
   */
  final_busy?: number | null;
  /** Median compute seconds per audio second of the last 10 finals (< 1 keeps up); null when unknown. */
  rtf?: number | null;
  /** The recognition GPU's memory and load; null on CPU, when sampling failed, or when malformed. */
  gpu?: GpuUsage | null;
}

/** `metrics.gpu` (compute-capacity.md): one `nvidia-smi` sample, every 5 s. */
export interface GpuUsage {
  /** ≤ 64 characters, e.g. "NVIDIA GeForce GTX 1080 Ti". */
  name: string;
  vram_used_mb: number;
  vram_total_mb: number;
  /** 0–100; null when the driver does not report it. */
  util_pct: number | null;
}

export type EngineState = "idle" | "loading" | "running" | "error";

export interface StatusEvent {
  state: EngineState;
  detail: string | null;
  session_id: number | null;
  code: string | null;
  /**
   * Translation models the session needs but the Ollama server lacks
   * (`code: "translation_model_missing"`, `data.models`); empty otherwise.
   */
  missing_translation_models: string[];
  /**
   * Remote compute, `running` only: true while the link to the compute host is
   * being re-established, false once it is back (`data.reconnecting`); null otherwise.
   */
  reconnecting: boolean | null;
  /**
   * `loading` only: the step that just finished (`data.step`/`done`/`total`,
   * pipeline-engine.md 載入進度); null on the first loading and when not said.
   */
  progress: LoadProgress | null;
}

/** One finished loading step: `done` of `total` steps, `step` the one just done (asr_fast, asr_final, translation). */
export interface LoadProgress {
  step: string;
  done: number;
  total: number;
}

export type DownloadState = "downloading" | "done" | "error";

/** What a `download_progress` event is about; null from engines older than Milestone 13. */
export type DownloadKind = "asr" | "gpu_runtime" | "translation" | "furigana" | "speaker";

export interface DownloadProgressEvent {
  model: string;
  /** ASR and translation models may share a name, so the kind tells them apart. */
  kind: DownloadKind | null;
  downloaded_bytes: number;
  total_bytes: number;
  state: DownloadState;
  error: string | null;
  /**
   * Why it failed (`state: "error"`; engine/download_errors.py); null otherwise
   * and from older engines (lib/download-error.ts guesses from `error` then).
   */
  code: DownloadErrorCode | null;
}

export type LogLevel = "debug" | "info" | "warning" | "error";

export interface LogEvent {
  level: LogLevel;
  message: string;
}

export type BridgePhase = "starting" | "ready" | "restarting" | "stopped" | "failed";

export interface EngineInfo {
  version: string;
  protocol_version: number;
  platform: string;
  fake: boolean;
}

export interface BridgeStatus {
  phase: BridgePhase;
  detail: string | null;
  restarts: number;
  command: string | null;
  source: "env" | "dev_uv" | "sidecar" | null;
  info: EngineInfo | null;
}

export type OverlayPosition = "top" | "bottom";

export interface OverlayStyle {
  font_size: number;
  background_opacity: number;
  position: OverlayPosition;
  max_lines: number;
  /** A line stays at least this long before a newer one pushes it out (0 = never wait). */
  min_display_ms: number;
  /** Seconds after the last change before the overlay fades out; 0 = never. */
  idle_clear_secs: number;
  /** G7: long lines stay longer (characters ÷ reading speed). */
  pace_by_length: boolean;
  /** G7: widest line in em; 0 = no limit. */
  max_line_em: number;
  /** G7: original size as a percentage of the translation's (62 = the old fixed size). */
  original_scale_percent: number;
  /** G7: the original above or below the translation. */
  original_position: OriginalPosition;
  /** G7: furigana only on a word's first appearance in the session (overlay only). */
  furigana_first_only: boolean;
}

/** Where the original sits relative to the translation on the overlay (G7). */
export type OriginalPosition = "above" | "below";

/** What a global shortcut does (Rust `ShortcutAction`). */
export type ShortcutAction =
  | "click_through"
  | "toggle_translation"
  | "clear_subtitles"
  /** Interpret mode: "could you say that again?" in the partner's language (G3). */
  | "say_again"
  /** Freeze / unfreeze the overlay (G6). */
  | "pause_subtitles"
  /** Briefly show the last final lines on the overlay (G6). */
  | "show_history";

export interface ShortcutInfo {
  action: ShortcutAction;
  keys: string;
  /** False when another app owns the combination. */
  registered: boolean;
}

/** `overlay://notice` (G3): shown on the overlay for a few seconds. */
export interface OverlayNotice {
  text: string;
  /** Language tag of `text` (HTML `lang`). */
  lang: string;
}

/** Which text the OBS file holds (`settings.subtitle.obs_output`). */
export type ObsContent = "off" | "original" | "translation" | "both";

/** `obs_set_output` result. */
export interface ObsStatus {
  content: ObsContent;
  /** Full path of the text file; null when the Documents folder is unknown. */
  path: string | null;
  error: string | null;
}

/** `output_info`: where transcripts and the OBS text go (null without a Documents folder). */
export interface OutputInfo {
  transcripts_dir: string | null;
  obs_file: string | null;
}

/** Argument of `open_output_folder`. */
export type OutputFolder = "transcripts" | "obs";

export interface OverlaySnapshot {
  style: OverlayStyle;
  click_through: boolean;
  visible: boolean;
  shortcut: string;
  shortcut_registered: boolean;
  /** UI locale the main window chose; null until it has sent one (follow the OS). */
  locale: string | null;
  /** Settings `translation.enabled`; false = show originals in the primary style. */
  show_translation: boolean;
  /** Every global shortcut; older Rust builds list only `shortcut` (click-through). */
  shortcuts: ShortcutInfo[];
  /** Names given to the speaker labels this session; index i names voice i + 1 ("" = default). */
  speaker_names: string[];
  /** The subtitle window's status line (lib/session-health.ts); "none" hides it. */
  status: OverlayStatus;
  /** The global shortcuts are switched on (`shortcuts.enabled`, WP5); older Rust builds: true. */
  shortcuts_enabled: boolean;
  /**
   * Rust has not applied `shortcuts.enabled` yet (launch: it waits for the main window's
   * first `shortcuts_set_enabled`, or its fallback), so nothing is registered; older Rust builds: false.
   */
  shortcuts_pending: boolean;
}

export interface DeviceInfo {
  id: string;
  name: string;
  kind: "loopback" | "microphone";
  /** The system default (what `device_id: null` opens). */
  is_default: boolean;
  /**
   * A Bluetooth headset's hands-free (HFP/HSP) endpoint or its microphone: opening it turns the
   * whole headset into call quality (docs/specs/capture.md 「藍牙耳機與免持端點」).
   */
  hands_free: boolean;
  /** For a hands-free endpoint: the same headset's stereo endpoint (its `id`), to suggest by name; null when there is none. */
  stereo_device_id: string | null;
}

/** `hardware.gpus[]` (docs/specs/hardware.md `GpuInfo`). Memory is in MiB. */
export interface GpuInfo {
  index: number;
  name: string;
  memory_total_mb: number;
  memory_used_mb: number | null;
  driver_version: string | null;
  compute_capability: string | null;
}

export interface CpuInfo {
  model: string | null;
  physical_cores: number | null;
  logical_cores: number | null;
  architecture: string | null;
  /** Apple Silicon's performance cores (`sysctl hw.perflevel0.physicalcpu`); null elsewhere. */
  performance_cores: number | null;
}

/** cuBLAS 12 availability for GPU speech recognition. */
export interface CublasInfo {
  supported_platform: boolean;
  available: boolean;
  library_dirs: string[];
  /** Where it was found (e.g. the downloaded GPU runtime); null when missing. */
  source: string | null;
}

export interface TranslationServerInfo {
  base_url: string;
  is_local: boolean;
  reachable: boolean;
  /** Model names the server reported; null when it could not be asked. */
  models: string[] | null;
  error: string | null;
}

/** `hardware.detect.hardware` (`HardwareInfo.to_dict()`). */
export interface HardwareInfo {
  os: string;
  os_version: string;
  machine: string;
  cpu: CpuInfo;
  cpu_count: number | null;
  memory: { total_bytes: number | null; available_bytes: number | null };
  gpus: GpuInfo[];
  apple_silicon: boolean;
  cublas: CublasInfo;
  translation_server: TranslationServerInfo | null;
  /** Probes that failed; detection still returns what it could find. */
  errors: string[];
}

/** `mps`: Apple's GPU through Metal (experimental, Apple Silicon only). */
export type AsrDevice = "auto" | "cpu" | "cuda" | "mps";

/** One ASR path of a recommended combination (docs/specs/hardware.md). */
export interface AsrChoice {
  model: string;
  device: string;
  compute_type: string | null;
  /** 0 means automatic (always 0 on CUDA). */
  cpu_threads: number;
}

/** `ModelCombination.to_dict()`: the recommendation for this machine. */
export interface Recommendation {
  tier: string;
  fast_asr: AsrChoice;
  final_asr: AsrChoice;
  /** null when the translation server is not local, so nothing can be recommended. */
  translation_fast: string | null;
  translation_final: string | null;
  /** GB of (V)RAM left for the translation model; null when unknown. */
  translation_budget_gb: number | null;
  gpu_runtime_missing: boolean;
  /** Plain strings from older engines, `{code, params, message}` from newer ones. */
  reasons: EngineMessage[];
  warnings: EngineMessage[];
  /**
   * Why translation models are (not) recommended: `recommended`, `remote`
   * (server not on this computer), `not_needed` (same spoken language) or
   * `unsupported` (no model supports the pair); null from older engines.
   */
  translation_status: TranslationStatus | null;
}

export type TranslationStatus = "recommended" | "remote" | "not_needed" | "unsupported";

export interface HardwareReport {
  hardware: HardwareInfo;
  recommendation: Recommendation;
  /** What this computer measured in real sessions (`speed.json`, lib/perf.ts); empty from older engines. */
  speed: SpeedRecord[];
}

export type ModelRole = "fast" | "final";

export interface AsrModel {
  id: string;
  size_bytes: number;
  downloaded: boolean;
  license: string;
  speed_tier: string;
  /** Whether the model's no_speech probability can filter non-speech; null = unknown. */
  no_speech_reliable: boolean | null;
  cpu_ram_mb: number | null;
  vram_mb: number | null;
  vram_int8_mb: number | null;
  /** Paths the hardware recommendation picks this model for. */
  recommended_for: ModelRole[];
  /** Space the downloaded model takes on disk (F7); null when not downloaded or unknown. */
  disk_bytes: number | null;
  /** Measured speed on this computer (lib/perf.ts); null from older engines (shown as not measured). */
  speed: ModelSpeed | null;
  /** Memory as the final model next to the current real-time model; null when it cannot be judged. */
  fit: SpeedFit | null;
  /** Memory as the real-time model next to the current final model. */
  fit_as_fast: SpeedFit | null;
}

/** `models.delete` result. */
export interface ModelDeleteResult {
  model: string;
  freed_bytes: number;
}

/** Optional NVIDIA cuBLAS runtime the engine can download (hardware.md). */
export interface GpuRuntime {
  id: string;
  supported: boolean;
  installed: boolean;
  package: string | null;
  version: string | null;
  path: string | null;
  download_bytes: number | null;
  installed_bytes: number | null;
  license: string | null;
  license_url: string | null;
  cublas_available: boolean;
  cublas_source: string | null;
}

/** `models.list.translation.models[]`: presets plus whatever the server has. */
export interface TranslationModel {
  name: string;
  label: string;
  /** null when the server could not be asked. */
  installed: boolean | null;
  /** false for models the engine has no license information about. */
  known: boolean;
  recommended_for: ModelRole[];
  license: string | null;
  license_url: string | null;
  commercial_use: boolean | null;
  /** Region codes the license does not cover (e.g. EU, UK, KR). */
  excluded_regions: string[];
  approx_vram_gb: number | null;
}

/** `models.list.furigana`: the furigana dictionary (docs/specs/furigana.md). */
export interface FuriganaDictionary {
  /** `models.download` / `models.delete` id (`furigana-dictionary`). */
  id: string;
  installed: boolean;
  edition: string;
  version: string;
  download_bytes: number;
  installed_bytes: number;
  /** Measured disk use when installed, else null. */
  disk_bytes: number | null;
  path: string | null;
  license: string;
  license_url: string;
  /** Opened by the running session (cannot be deleted until furigana is off). */
  in_use: boolean;
}

/** `models.list.speaker_model`: the speaker embedding model (docs/specs/speaker-labels.md). */
export interface SpeakerModel {
  /** `models.download` / `models.delete` id (`speaker-embedding`). */
  id: string;
  name: string;
  installed: boolean;
  download_bytes: number;
  installed_bytes: number;
  /** Measured disk use when installed, else null. */
  disk_bytes: number | null;
  path: string | null;
  license: string;
  license_url: string;
}

export interface ModelsList {
  asr: AsrModel[];
  gpu_runtime: GpuRuntime;
  /** null from engines without furigana. */
  furigana: FuriganaDictionary | null;
  /** null from engines without speaker labels. */
  speaker_model: SpeakerModel | null;
  translation: {
    server: { base_url: string; is_local: boolean; reachable: boolean; error: string | null };
    models: TranslationModel[];
  };
}

/** `models.validate` result; messages are shown with `formatEngineMessage`. */
export interface CombinationCheck {
  ok: boolean;
  errors: EngineMessage[];
  warnings: EngineMessage[];
}

export type ComputeType =
  | "int8"
  | "int8_float32"
  | "int8_float16"
  | "int8_bfloat16"
  | "int16"
  | "float16"
  | "bfloat16"
  | "float32";

/** The subset of the engine settings (pipeline-engine.md "config", schema 3) the UI edits. */
export interface Settings {
  mode: Mode;
  /** Media mode's listening language (language list code) or "auto". */
  source_language: string;
  /** Media mode's subtitle language; in interpret mode, "my language". */
  target_language: string;
  /** Interpret mode's other language. */
  partner_language: string;
  media_device_id: string | null;
  interpret_device_id: string | null;
  asr: {
    fast_model: string;
    final_model: string;
    /** Shared by both paths: the ASR layer stops trying CUDA after one failure. */
    device: AsrDevice;
    /** null = the default for the device actually used (CPU int8, CUDA float16). */
    fast_compute_type: ComputeType | null;
    final_compute_type: ComputeType | null;
    /** null = automatic. */
    fast_cpu_threads: number | null;
    final_cpu_threads: number | null;
    cuda_library_dirs: string[];
  };
  translation: {
    /** false = original only: the engine translates nothing. */
    enabled: boolean;
    base_url: string;
    fast_model: string;
    final_model: string;
    api_key_env: string;
    /** User confirmed they are outside the EU, UK and South Korea. */
    allow_restricted: boolean;
    /** Full path translates as a multi-turn chat with the previous lines (WP6 T3; experimental, off). */
    multi_turn: boolean;
    /** Live path prefills the stable start of the translation (WP6 T4; local Ollama only, off). */
    partial_prefill: boolean;
    /** `translation.glossary` (docs/specs/vtuber-profile.md); edited on the settings page. */
    glossary: GlossarySettings;
    /** Stream info for the translator, reference only (v0.3 G5); edited in the rail. */
    session_info: string;
  };
  /** Furigana over Japanese originals; switched at once with `session.set_furigana`. */
  furigana: { enabled: boolean };
  /**
   * Speaker labels in media mode (docs/specs/speaker-labels.md); read when a
   * session starts. `count` null = guess how many people; 2–6 = that many.
   */
  speakers: { enabled: boolean; count: number | null };
  subtitle: OverlayStyle;
  /** `subtitle.obs_output`: the OBS text file (stored next to the style, but not sent as style). */
  obs_output: ObsContent;
  /** Where recognition and translation run (docs/specs/remote-compute.md; lib/remote.ts). */
  compute: ComputeSettings;
  /** Global shortcuts (docs/specs/ui.md「全域快速鍵」): the engine stores it, Rust applies it (`shortcuts_set_enabled`). */
  shortcuts: { enabled: boolean };
  /** The UI's own state in the engine's opaque `ui` object (the engine never reads it). */
  ui: UiState;
}

/** One user glossary entry (`translation.glossary.entries[]`). */
export interface GlossaryEntry {
  source: string;
  target: string;
  /** Subtitle language the entry applies to; null = every language. */
  target_language: string | null;
}

/** An ASR correction rule (`translation.glossary.corrections`, v0.3 G4). */
export interface CorrectionEntry {
  /** How the recogniser writes it. */
  wrong: string;
  /** What to show (and translate) instead. */
  right: string;
}

export interface GlossarySettings {
  /** The engine's built-in livestream glossary is used. */
  builtin: boolean;
  entries: GlossaryEntry[];
  /** ASR correction rules (G4); empty when the engine has none. */
  corrections: CorrectionEntry[];
}

export interface UiState {
  /**
   * Fingerprints of recommendations the user answered with "don't remind me"
   * (`settings.preview_recommendation`); a different recommendation prompts again.
   */
  dismissed_recommendations: string[];
  /** Interface language (`ui.locale`); "system" follows the OS. */
  locale: UiLocalePreference;
  /** Save SRT and TXT of every session when it ends (`ui.auto_save_transcripts`). */
  auto_save_transcripts: boolean;
  /** "Don't remind me" on the startup reminder to download the GPU acceleration component. */
  gpu_reminder_dismissed: boolean;
  /** The app version that showed the first card on a Mac (lib/perf.ts); null = not shown yet. */
  performance_notice_seen: string | null;
  /** 「這個組合不要再問」 before 開始: the combination (lib/perf.ts comboKey) the user confirmed. */
  performance_confirmed_combo: string | null;
}

/** `settings.preview_recommendation`: what applying would write, without saving. */
export interface RecommendationPreview {
  /** Exactly the partial settings `settings.apply_recommendation` would write. */
  patch: Record<string, unknown>;
  recommendation: Recommendation;
  /** Saving the patch would change the current settings. */
  differs: boolean;
  /** Stable id of the patch, remembered when the user dismisses the offer. */
  fingerprint: string;
}

/** `settings.apply_recommendation` result. */
export interface AppliedRecommendation {
  settings: Settings;
  path: string | null;
  /** Settings fields that were malformed and replaced by defaults. */
  warnings: string[];
  /** Always false after a save; kept so the shape matches `settings.get`. */
  isNew: boolean;
  /** The engine's settings revision (see lib/settings-revision.ts); null when not reported. */
  revision: number | null;
  /**
   * The partial settings the engine actually wrote; null when `only_if_new`
   * was sent and settings had already been saved (nothing written).
   */
  applied: Record<string, unknown> | null;
  recommendation: Recommendation;
}

/** One entry of `languages.list` (the engine's language catalog). */
export interface LanguageInfo {
  /** Language list code used in settings and subtitles (e.g. `zh-TW`). */
  code: string;
  english_name: string;
  native_name: string;
  /** Whisper's code; zh-TW and zh-CN are both `zh`. */
  whisper_code: string;
  /** Written right to left (Arabic). */
  rtl: boolean;
  /** Written without spaces between words (ja, zh, th). */
  no_space: boolean;
}

/** A language combination as `settings.preview_languages` normalized it. */
export interface LanguageChoice {
  mode: Mode;
  source_language: string;
  target_language: string;
  partner_language: string;
}

/** One model of a previewed combination. */
export interface PreviewModel {
  model: string;
  roles: ModelRole[];
  /** null when the translation server could not be asked. */
  installed: boolean | null;
  size_bytes: number | null;
  /** Bytes to download before first use; 0 when installed. */
  download_bytes: number | null;
  /** Translation sizes are the preset's weight size, so only approximate. */
  size_approximate: boolean;
}

/** `settings.preview_languages`: what choosing these languages would use (nothing is saved). */
export interface LanguagePreview {
  languages: LanguageChoice;
  recommendation: Recommendation;
  /** Model settings that applying the recommendation would write. */
  patch: Record<string, unknown>;
  asr: PreviewModel[];
  translation: PreviewModel[];
  /** false when only originals are shown or both languages are the same spoken language. */
  translation_needed: boolean;
  download_bytes: number;
  download_size_known: boolean;
  /** Notes about the preview itself (e.g. `translation_disabled`). */
  messages: EngineMessage[];
}

/** `app_about`: license facts for the settings page. */
export interface AboutInfo {
  license: string;
  /** kikitori's LICENSE plus Rust/npm notices (`<resources>/licenses`); null in development builds. */
  app_licenses: string | null;
  /** Bundled engine's third-party license folder; null in development builds. */
  engine_licenses: string | null;
  /** The platform the app was built for (Rust `std::env::consts::OS`); null when unknown. Needs no engine. */
  platform: AppPlatform | null;
}

export type AppPlatform = "windows" | "macos" | "linux";

/** `update_check` result: a newer version announced by `latest.json`. */
export interface UpdateInfo {
  version: string;
  currentVersion: string;
  notes: string | null;
}

/** Progress reported by `update_install` (same events as the updater plugin's). */
export type UpdateDownloadEvent =
  | { event: "Started"; contentLength: number | null }
  | { event: "Progress"; chunkLength: number }
  | { event: "Finished" };

/** Argument of `open_third_party_licenses`: which bundled folder to open. */
export type LicenseFolder = "app" | "engine";

/** Error object returned by every Tauri command (Rust `RequestError`). */
export type CommandError =
  | { kind: "engine"; code: string; message: string }
  | { kind: "timeout"; method: string; timeout_ms: number }
  | { kind: "disconnected"; detail: string }
  | { kind: "invalid_input"; message: string };
