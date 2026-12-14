/**
 * Typed wrappers around the Tauri commands and events.
 *
 * Role: the only module that calls `invoke` / `listen`. Every result and event
 * payload goes through a validator from `validate.ts` before the UI sees it, and
 * every failure is turned into a sentence in the interface language by `describeError`.
 */

import { Channel, invoke } from "@tauri-apps/api/core";
import { listen, type UnlistenFn } from "@tauri-apps/api/event";
import { openUrl } from "@tauri-apps/plugin-opener";

import { NVIDIA_EULA_URL, canOpenTranslationLicense } from "./combination";
import { MACOS_PRIVACY_SETTINGS_URLS } from "./format";
import { t, tp, type StringKey } from "./i18n";
import { OLLAMA_DOWNLOAD_URL } from "./translation-guide";
import {
  OLLAMA_FAQ_URL,
  OLLAMA_WINDOWS_DOCS_URL,
  parseDeleteOldResult,
  parseStorageCancel,
  parseStorageCheck,
  parseStorageDone,
  parseStorageInfo,
  parseStorageProgress,
  parseStorageStarted,
  type StorageCheck,
  type StorageDone,
  type StorageInfo,
  type StorageMode,
  type StorageProgress,
} from "./storage";
import { parseKeyStatus, type KeyStatus } from "./translation-service";
import type {
  AboutInfo,
  AppliedRecommendation,
  BridgeStatus,
  CombinationCheck,
  DeviceInfo,
  DownloadKind,
  DownloadProgressEvent,
  HardwareReport,
  LanguageChoice,
  LanguageInfo,
  LanguagePreview,
  LicenseFolder,
  LogEvent,
  MetricsEvent,
  Mode,
  ModelDeleteResult,
  ModelsList,
  ObsContent,
  ObsStatus,
  OutputFolder,
  OutputInfo,
  OverlayNotice,
  OverlaySnapshot,
  OverlayStyle,
  RecommendationPreview,
  ShortcutAction,
  StatusEvent,
  SubtitleEvent,
  UpdateDownloadEvent,
  UpdateInfo,
} from "./types";
import { parseLanguageList, parseLanguagePreview } from "./languages";
import {
  parseHostInfoResult,
  parseHostProbeResult,
  parseRemoteEvent,
  parseRemoteStatus,
  type HostInfo,
  type HostProbe,
  type RemoteEvent,
  type RemoteStatus,
  type UnpairRole,
} from "./remote";
import { parseAppliedRecommendation, parseSettingsResult, type SettingsResult } from "./settings";
import type { OverlayStatus } from "./session-health";
import {
  asCommandError,
  parseAbout,
  parseBridgeStatus,
  parseCombinationCheck,
  parseDevices,
  parseDownloadProgress,
  parseHardware,
  parseLog,
  parseMetrics,
  parseModelDeleteResult,
  parseModels,
  parseObsStatus,
  parseOutputInfo,
  parseOverlaySnapshot,
  parseRecommendationPreview,
  parseSavedPath,
  parseOverlayNotice,
  parseShortcutAction,
  parseStatus,
  parseSubtitle,
  parseUpdateDownloadEvent,
  parseUpdateInfo,
  ValidationError,
} from "./validate";

export const EVENTS = {
  subtitle: "engine://subtitle",
  status: "engine://status",
  download: "engine://download-progress",
  log: "engine://log",
  /** Input level, backlog and latency, about once a second (main window only). */
  metrics: "engine://metrics",
  bridge: "bridge://state",
  overlay: "overlay://state",
  /** A global shortcut the main window handles (`toggle_translation`). */
  shortcut: "shortcut://action",
  /** The "clear subtitles" shortcut: the overlay empties its lines. */
  overlayClear: "overlay://clear",
  /** The "pause" and "recent lines" shortcuts (G6), sent to the overlay only. */
  overlayAction: "overlay://action",
  /** A short message the overlay shows for a few seconds (G3 "say that again"). */
  overlayNotice: "overlay://notice",
  /** Remote compute: pairing steps and the compute host's state (main window only; remote-compute.md T13). */
  remote: "engine://remote",
  /** Moving the data folder (docs/specs/model-storage-location.md; main window only). */
  storageProgress: "engine://storage-progress",
  storageDone: "engine://storage-done",
  /** The main window was asked to close while it guards unsaved work (Rust close_guard.rs); payload: request number. */
  closeRequested: "app://close-requested",
} as const;

export const api = {
  async bridgeStatus(): Promise<BridgeStatus> {
    return parseBridgeStatus(await invoke("bridge_status"));
  },
  async restartEngine(): Promise<BridgeStatus> {
    return parseBridgeStatus(await invoke("engine_restart"));
  },
  async hardwareDetect(): Promise<HardwareReport> {
    return parseHardware(await invoke("hardware_detect"));
  },
  async modelsList(): Promise<ModelsList> {
    return parseModels(await invoke("models_list"));
  },
  /**
   * Starts a download. `acceptLicense` is only for the GPU runtime and must
   * come from the user ticking the NVIDIA CUDA EULA box.
   */
  async modelsDownload(model: string, acceptLicense = false): Promise<void> {
    await invoke("models_download", acceptLicense ? { model, acceptLicense } : { model });
  },
  /**
   * Deletes a downloaded speech recognition model (F7). Rejects with
   * `unknown_model`, `model_not_downloaded` or `model_in_use`.
   */
  async modelsDelete(model: string): Promise<ModelDeleteResult> {
    return parseModelDeleteResult(await invoke("models_delete", { model }));
  },
  /** Checks partial settings against this machine without saving them. */
  async modelsValidate(settings: Record<string, unknown> | null): Promise<CombinationCheck> {
    return parseCombinationCheck(await invoke("models_validate", settings ? { settings } : {}));
  },
  /**
   * Writes the engine's recommendation into the settings (the engine owns the
   * rules). `onlyIfNew` is the first-run auto-apply: the engine writes nothing
   * (`applied: null`) if settings were saved in the meantime.
   */
  async applyRecommendation(onlyIfNew = false): Promise<AppliedRecommendation> {
    return parseAppliedRecommendation(
      await invoke("settings_apply_recommendation", onlyIfNew ? { onlyIfNew: true } : {}),
    );
  },
  /**
   * What `applyRecommendation` would write and whether it differs from the
   * saved settings, without saving: the UI never compares settings itself.
   */
  async previewRecommendation(): Promise<RecommendationPreview> {
    return parseRecommendationPreview(await invoke("settings_preview_recommendation"));
  },
  /**
   * Downloads a translation model on the user's Ollama server. Rejects with
   * `pull_unsupported` (not Ollama), `translation_server_unreachable` or
   * `translation_server_auth_failed`; progress arrives as `download_progress`
   * events with `kind: "translation"`.
   */
  async modelsPullTranslation(model: string): Promise<void> {
    await invoke("models_pull_translation", { model });
  },
  /**
   * Stops a download in progress (`models.cancel_download`); resolves to whether
   * one was running. Its last `download_progress` says `code: "cancelled"`.
   */
  async modelsCancelDownload(model: string, kind: DownloadKind): Promise<boolean> {
    const result = await invoke("models_cancel_download", { model, kind });
    return typeof result === "object" && result !== null && (result as { cancelled?: unknown }).cancelled === true;
  },
  /** The engine's listening / subtitle language list (the UI keeps no copy). */
  async languagesList(): Promise<LanguageInfo[]> {
    return parseLanguageList(await invoke("languages_list"));
  },
  /** The models a language combination would use and what is not installed yet (nothing is saved). */
  async previewLanguages(languages: Partial<LanguageChoice>): Promise<LanguagePreview> {
    return parseLanguagePreview(await invoke("settings_preview_languages", { languages }));
  },
  async devicesList(): Promise<DeviceInfo[]> {
    return parseDevices(await invoke("devices_list"));
  },
  async settingsGet(): Promise<SettingsResult> {
    return parseSettingsResult(await invoke("settings_get"));
  },
  async settingsSet(patch: Record<string, unknown>): Promise<SettingsResult> {
    return parseSettingsResult(await invoke("settings_set", { patch }));
  },
  async sessionStart(mode: Mode, deviceId: string | null): Promise<number | null> {
    const result = (await invoke("session_start", { mode, deviceId })) as Record<string, unknown>;
    const id = result?.session_id;
    return typeof id === "number" && Number.isSafeInteger(id) ? id : null;
  },
  async sessionStop(): Promise<void> {
    await invoke("session_stop");
  },
  /** "顯示翻譯": saves `translation.enabled` and switches a running session at once. */
  async sessionSetTranslation(enabled: boolean): Promise<SettingsResult> {
    return parseSettingsResult(await invoke("session_set_translation", { enabled }));
  },
  /**
   * Furigana: saves `furigana.enabled` and switches a running session at once.
   * Turning it on rejects with `model_not_downloaded` until the dictionary
   * (`models.download` of `furigana-dictionary`) is downloaded.
   */
  async sessionSetFurigana(enabled: boolean): Promise<SettingsResult> {
    return parseSettingsResult(await invoke("session_set_furigana", { enabled }));
  },
  /** Whether a translation API key is in the system keychain (never the key itself). */
  async translationKeyStatus(): Promise<KeyStatus> {
    return parseKeyStatus(await invoke("translation_key_status"));
  },
  /** Saves the key in the system keychain and hands it to the running engine. */
  async translationKeySet(key: string): Promise<KeyStatus> {
    return parseKeyStatus(await invoke("translation_key_set", { key }));
  },
  /** Removes the key from the system keychain and from the running engine. */
  async translationKeyClear(): Promise<KeyStatus> {
    return parseKeyStatus(await invoke("translation_key_clear"));
  },
  async about(): Promise<AboutInfo> {
    return parseAbout(await invoke("app_about"));
  },
  /** Opens a bundled license folder; Rust computes the path from the name. */
  async openThirdPartyLicenses(folder: LicenseFolder): Promise<void> {
    await invoke("open_third_party_licenses", { folder });
  },
  /**
   * Checks `latest.json` for a newer version. Goes through Rust (not the
   * updater plugin's JavaScript API) so installing can stop the engine first.
   */
  async updateCheck(timeoutMs: number): Promise<UpdateInfo | null> {
    return parseUpdateInfo(await invoke("update_check", { timeoutMs }));
  },
  /** Downloads and verifies the update found by `updateCheck`; Rust keeps it for `updateInstall`. */
  async updateDownload(onEvent: (event: UpdateDownloadEvent) => void, timeoutMs: number): Promise<void> {
    const channel = new Channel<unknown>();
    channel.onmessage = (message) => {
      let event: UpdateDownloadEvent;
      try {
        event = parseUpdateDownloadEvent(message);
      } catch (e) {
        console.error("dropping malformed update progress:", e);
        return;
      }
      onEvent(event);
    };
    await invoke("update_download", { onEvent: channel, timeoutMs });
  },
  /**
   * Installs the update `updateDownload` fetched. On Windows the app exits during
   * this call (the engine is shut down first), so the page saves before it.
   */
  async updateInstall(): Promise<void> {
    await invoke("update_install");
  },
  /** Opens the NVIDIA CUDA EULA (one of the two URLs the opener permission allows). */
  async openNvidiaEula(): Promise<void> {
    await openUrl(NVIDIA_EULA_URL);
  },
  /** Opens Ollama's official download page (the other allowed URL). */
  async openOllamaDownload(): Promise<void> {
    await openUrl(OLLAMA_DOWNLOAD_URL);
  },
  /** Opens a translation preset's license page; anything else is refused here, before the opener. */
  async openTranslationLicense(url: string): Promise<void> {
    if (!canOpenTranslationLicense(url)) throw new Error(`not an allowed license page: ${url}`);
    await openUrl(url);
  },
  /** Opens Ollama's own steps for keeping its models elsewhere (lib/storage.ts ollamaGuide); nothing else. */
  async openOllamaDocs(url: string): Promise<void> {
    if (url !== OLLAMA_WINDOWS_DOCS_URL && url !== OLLAMA_FAQ_URL) throw new Error(`not an allowed Ollama page: ${url}`);
    await openUrl(url);
  },
  /** Opens a macOS 「隱私權與安全性」 pane for a permission error (lib/format.ts privacySettingsUrl). */
  async openPrivacySettings(url: string): Promise<void> {
    if (!(Object.values(MACOS_PRIVACY_SETTINGS_URLS) as string[]).includes(url)) {
      throw new Error(`not an allowed settings pane: ${url}`);
    }
    await openUrl(url);
  },
  /** Where transcripts and the OBS text file go. */
  async outputInfo(): Promise<OutputInfo> {
    return parseOutputInfo(await invoke("output_info"));
  },
  /**
   * Saves a transcript into `<Documents>/kikitori/transcripts/`; Rust validates
   * the name and picks the folder. Resolves to the saved file's full path.
   */
  async transcriptSave(fileName: string, contents: string): Promise<string> {
    return parseSavedPath(await invoke("transcript_save", { fileName, contents }));
  },
  /** Opens the transcripts or OBS folder; Rust computes the path from the name. */
  async openOutputFolder(folder: OutputFolder): Promise<void> {
    await invoke("open_output_folder", { folder });
  },
  /** Turns the OBS text file on or off and chooses what it holds. */
  async obsSetOutput(content: ObsContent): Promise<ObsStatus> {
    return parseObsStatus(await invoke("obs_set_output", { content }));
  },
  async overlayState(): Promise<OverlaySnapshot> {
    return parseOverlaySnapshot(await invoke("overlay_get_state"));
  },
  async overlaySetStyle(style: OverlayStyle): Promise<OverlaySnapshot> {
    return parseOverlaySnapshot(await invoke("overlay_set_style", { style }));
  },
  async overlaySetClickThrough(enabled: boolean): Promise<OverlaySnapshot> {
    return parseOverlaySnapshot(await invoke("overlay_set_click_through", { enabled }));
  },
  async overlaySetVisible(visible: boolean): Promise<OverlaySnapshot> {
    return parseOverlaySnapshot(await invoke("overlay_set_visible", { visible }));
  },
  /** Tells the overlay window which interface language to use. */
  async overlaySetLocale(locale: string): Promise<OverlaySnapshot> {
    return parseOverlaySnapshot(await invoke("overlay_set_locale", { locale }));
  },
  /** Tells the overlay whether translations are shown (originals are promoted when not). */
  async overlaySetShowTranslation(enabled: boolean): Promise<OverlaySnapshot> {
    return parseOverlaySnapshot(await invoke("overlay_set_show_translation", { enabled }));
  },
  /** Hands the overlay this session's speaker names (index i names voice i + 1; speaker-labels.md). */
  async overlaySetSpeakerNames(names: string[]): Promise<OverlaySnapshot> {
    return parseOverlaySnapshot(await invoke("overlay_set_speaker_names", { names }));
  },
  /** The subtitle window's status line (lib/session-health.ts); Rust keeps it for a reopened window. */
  async overlaySetStatus(status: OverlayStatus): Promise<OverlaySnapshot> {
    return parseOverlaySnapshot(await invoke("overlay_set_status", { status }));
  },
  /** Shows `text` (in language `lang`) on the overlay for a few seconds (G3). */
  async overlayNotice(text: string, lang: string): Promise<void> {
    await invoke("overlay_notice", { text, lang });
  },
  /** Moves the overlay back to the primary monitor at its default size and shows it (G6). */
  async overlayResetPosition(): Promise<OverlaySnapshot> {
    return parseOverlaySnapshot(await invoke("overlay_reset_position"));
  },
  /** Turns every global shortcut on or off (settings `shortcuts.enabled`, which the engine stores). */
  async shortcutsSetEnabled(enabled: boolean): Promise<OverlaySnapshot> {
    return parseOverlaySnapshot(await invoke("shortcuts_set_enabled", { enabled }));
  },
  /** While true, closing the main window asks the page first (unsaved settings, WP2). */
  async closeGuard(enabled: boolean): Promise<void> {
    await invoke("app_close_guard", { enabled });
  },
  /** The page got close request `request` and handles it; without this Rust quits after 3 s. */
  async closeAck(request: number): Promise<void> {
    await invoke("app_close_ack", { request });
  },
  /** Quits kikitori (after the page saved or the user chose to close). */
  async exitApp(): Promise<void> {
    await invoke("app_exit");
  },
  /** Opens the folder of settings.json, as the engine reports it. */
  async openSettingsFolder(): Promise<void> {
    await invoke("open_settings_folder");
  },
  /** Remote compute (docs/specs/remote-compute.md T13): identity, server, paired lists, pairing. */
  async remoteStatus(): Promise<RemoteStatus> {
    return parseRemoteStatus(await invoke("remote_status"));
  },
  /**
   * Turns "提供運算給其他電腦" on or off. `listenHost` (an IP of this computer)
   * and `port` are sent only when given; the engine saves them in `compute`.
   */
  async remoteServerSet(enabled: boolean, listenHost: string | null, port: number | null): Promise<RemoteStatus> {
    const args: Record<string, unknown> = { enabled };
    if (listenHost) args.listenHost = listenHost;
    if (port !== null) args.port = port;
    return parseRemoteStatus(await invoke("remote_server_set", args));
  },
  /** Drops the computer connected to this compute host; resolves to whether one was connected. */
  /**
   * Replaces this computer's identity with a new one and clears both lists of
   * paired computers (they no longer recognise it). Fails with `session_active`
   * while a session runs on a compute host.
   */
  async remoteIdentityReset(): Promise<RemoteStatus> {
    return parseRemoteStatus(await invoke("remote_identity_reset"));
  },
  /** Disconnects the computer with this fingerprint from this compute host, or every one without it. */
  async remoteDisconnect(fingerprint?: string): Promise<boolean> {
    const result = (await invoke("remote_disconnect", fingerprint === undefined ? {} : { fingerprint })) as Record<
      string,
      unknown
    > | null;
    return result?.disconnected === true;
  },
  /** Opens this compute host's pairing window (5 minutes, one computer); steps arrive as `remote` events. */
  async remotePairOpen(): Promise<RemoteStatus> {
    return parseRemoteStatus(await invoke("remote_pair_open"));
  },
  /** Starts pairing with the compute host at `host` (`port` = its main port); steps arrive as `remote` events. */
  async remotePair(host: string, port: number | null): Promise<void> {
    await invoke("remote_pair", port === null ? { host } : { host, port });
  },
  /** Compute host: the 6 digits shown on the other computer (ASCII, see `normalizeDigits`). */
  async remotePairConfirmDigits(digits: string): Promise<void> {
    await invoke("remote_pair_confirm", { digits });
  },
  /** Other computer: whether the compute host showed "paired". */
  async remotePairConfirmSame(same: boolean): Promise<void> {
    await invoke("remote_pair_confirm", { same });
  },
  async remotePairCancel(): Promise<void> {
    await invoke("remote_pair_cancel");
  },
  /**
   * What the configured compute host can run (docs/specs/compute-capacity.md):
   * one probe connection that does not take its GPU, so it also answers while
   * the compute host is busy. `host` is null when the compute host sent no
   * usable report (an older version, or a malformed one); `serving` (how many
   * computers use it, ADR 0008) is null from a v0.5 compute host or when malformed.
   */
  async remoteHostInfo(): Promise<HostProbe> {
    return parseHostProbeResult(await invoke("remote_host_info"));
  },
  /**
   * Changes the compute host's own models (compute-capacity.md 七): saved on
   * the compute host, used from its next session. `args` is built by
   * lib/host-models.ts `setModelArgs` (`{asr?: {fast_model?, final_model?},
   * translation?: {…}}`). Resolves to its updated report (null when it sent no usable one).
   */
  async remoteHostSetModels(args: Record<string, unknown>): Promise<HostInfo | null> {
    return parseHostInfoResult(await invoke("remote_host_set_models", args));
  },
  /** Starts downloading a speech model on the compute host; progress arrives as `host_download` events. */
  async remoteHostDownload(model: string): Promise<boolean> {
    const result = (await invoke("remote_host_download", { model })) as Record<string, unknown> | null;
    return result?.started === true;
  },
  /** `remote_host_pull_translation`: the compute host downloads a built-in translation model into its Ollama. */
  async remoteHostPullTranslation(model: string): Promise<boolean> {
    const result = (await invoke("remote_host_pull_translation", { model })) as Record<string, unknown> | null;
    return result?.started === true;
  },
  /** Where kikitori keeps its downloads: place, sizes, free space, leftovers in old places. */
  async storageInfo(): Promise<StorageInfo> {
    return parseStorageInfo(await invoke("storage_info"));
  },
  /** What moving to `dir` would take and what is in the way (`""` = the default place). */
  async storageCheck(dir: string): Promise<StorageCheck> {
    return parseStorageCheck(await invoke("storage_check", { dir }));
  },
  /** Starts moving; progress and the result arrive as `storageProgress` / `storageDone` events. */
  async storageMove(dir: string, mode: StorageMode): Promise<boolean> {
    return parseStorageStarted(await invoke("storage_move", { dir, mode }));
  },
  /** Back to the default place, moving the files or not. */
  async storageReset(mode: StorageMode): Promise<boolean> {
    return parseStorageStarted(await invoke("storage_reset", { mode }));
  },
  /** Whether a move was running (it ends with `storageDone` `code: "cancelled"`). */
  async storageCancel(): Promise<boolean> {
    return parseStorageCancel(await invoke("storage_cancel"));
  },
  /** Removes kikitori's files from places no longer used; resolves to what is still left. */
  async storageDeleteOld(): Promise<number> {
    return parseDeleteOldResult(await invoke("storage_delete_old"));
  },
  /** The system's folder picker (run by the app); null when the user closes it. */
  async storagePickFolder(title: string): Promise<string | null> {
    const picked = await invoke("storage_pick_folder", { title });
    if (picked === null) return null;
    if (typeof picked !== "string" || picked.length === 0 || picked.length > 4096) {
      throw new ValidationError("storage_pick_folder", "expected a folder path or null");
    }
    return picked;
  },
  async storageOpenFolder(): Promise<void> {
    await invoke("storage_open_folder");
  },
  /** Removes a paired computer (`peer`) or compute host (`server`). */
  async remoteUnpair(spki: string, role: UnpairRole): Promise<RemoteStatus> {
    return parseRemoteStatus(await invoke("remote_unpair", { spki, role }));
  },
};

/**
 * Subscribes to an event, validating each payload. Invalid payloads are logged
 * and dropped: one bad event must not stop the subtitle stream.
 */
async function on<T>(name: string, parse: (v: unknown) => T, handler: (v: T) => void): Promise<UnlistenFn> {
  return listen<unknown>(name, (event) => {
    let value: T;
    try {
      value = parse(event.payload);
    } catch (e) {
      console.error(`dropping invalid ${name} payload:`, e);
      return;
    }
    handler(value);
  });
}

export const events = {
  subtitle: (h: (v: SubtitleEvent) => void) => on(EVENTS.subtitle, parseSubtitle, h),
  status: (h: (v: StatusEvent) => void) => on(EVENTS.status, parseStatus, h),
  download: (h: (v: DownloadProgressEvent) => void) => on(EVENTS.download, parseDownloadProgress, h),
  log: (h: (v: LogEvent) => void) => on(EVENTS.log, parseLog, h),
  metrics: (h: (v: MetricsEvent) => void) => on(EVENTS.metrics, parseMetrics, h),
  bridge: (h: (v: BridgeStatus) => void) => on(EVENTS.bridge, parseBridgeStatus, h),
  overlay: (h: (v: OverlaySnapshot) => void) => on(EVENTS.overlay, parseOverlaySnapshot, h),
  shortcut: (h: (v: ShortcutAction) => void) => on(EVENTS.shortcut, parseShortcutAction, h),
  overlayClear: (h: () => void) => on(EVENTS.overlayClear, () => undefined, () => h()),
  overlayAction: (h: (v: ShortcutAction) => void) => on(EVENTS.overlayAction, parseShortcutAction, h),
  overlayNotice: (h: (v: OverlayNotice) => void) => on(EVENTS.overlayNotice, parseOverlayNotice, h),
  remote: (h: (v: RemoteEvent) => void) => on(EVENTS.remote, parseRemoteEvent, h),
  storageProgress: (h: (v: StorageProgress) => void) => on(EVENTS.storageProgress, parseStorageProgress, h),
  storageDone: (h: (v: StorageDone) => void) => on(EVENTS.storageDone, parseStorageDone, h),
  closeRequested: (h: (request: number) => void) => on(EVENTS.closeRequested, parseCloseRequest, h),
};

/** The close request's number (a positive integer from Rust). */
export function parseCloseRequest(v: unknown): number {
  if (typeof v !== "number" || !Number.isSafeInteger(v) || v < 1) {
    throw new ValidationError("close-requested", "expected a request number");
  }
  return v;
}

const ENGINE_CODES: Readonly<Record<string, StringKey>> = {
  invalid_settings: "error.code.invalid_settings",
  settings_io_error: "error.code.settings_io_error",
  session_active: "error.code.session_active",
  device_not_found: "error.code.device_not_found",
  capture_unavailable: "error.code.capture_unavailable",
  capture_error: "error.code.capture_error",
  unknown_model: "error.code.unknown_model",
  model_not_downloaded: "error.code.model_not_downloaded",
  model_in_use: "error.code.model_in_use",
  download_in_progress: "error.code.download_in_progress",
  license_not_accepted: "error.code.license_not_accepted",
  gpu_runtime_unsupported: "error.code.gpu_runtime_unsupported",
  pull_unsupported: "error.code.pull_unsupported",
  translation_server_unreachable: "error.code.translation_server_unreachable",
  translation_server_auth_failed: "error.code.translation_server_auth_failed",
  unknown_method: "error.code.unknown_method",
  invalid_params: "error.code.invalid_params",
  invalid_request: "error.code.invalid_request",
  internal_error: "error.code.internal_error",
  remote_no_listen_host: "error.code.remote_no_listen_host",
  remote_port_in_use: "error.code.remote_port_in_use",
  remote_pairing_busy: "error.code.remote_pairing_busy",
  remote_identity_error: "error.code.remote_identity_error",
  remote_pairing_closed: "error.code.remote_pairing_closed",
  remote_not_found: "error.code.remote_not_found",
  // Raised by the app itself (src-tauri/src/secrets.rs), not the engine, in the same shape.
  keychain_unavailable: "error.code.keychain_unavailable",
  keychain_failed: "error.code.keychain_failed",
  storage_busy: "error.code.storage_busy",
  storage_unavailable: "error.code.storage_unavailable",
  storage_invalid_dir: "error.code.storage_invalid_dir",
  storage_no_space: "error.code.storage_no_space",
  storage_failed: "error.code.storage_failed",
};

/** User-facing explanation for any error thrown by the wrappers above. */
export function describeError(e: unknown): string {
  const ce = asCommandError(e);
  if (ce) {
    switch (ce.kind) {
      case "engine": {
        const key = ENGINE_CODES[ce.code];
        const head = key ? t(key) : t("error.code.other", { code: ce.code });
        return ce.code === "invalid_settings"
          ? t("error.engineDetail", { head, message: ce.message })
          : t("error.engineSentence", { head });
      }
      case "timeout":
        return tp("error.timeout", Math.round(ce.timeout_ms / 1000));
      case "disconnected":
        return t("error.disconnected");
      case "invalid_input":
        return t("error.invalidInput", { message: ce.message });
    }
  }
  if (e instanceof Error) return t("error.generic", { message: e.message });
  return t("error.generic", { message: String(e) });
}
