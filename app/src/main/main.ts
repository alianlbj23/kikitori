/**
 * Main window controller.
 *
 * Role: wires the static markup in index.html to the engine (through `lib/api`)
 * and keeps it in sync with engine/bridge/overlay events. Pure decisions
 * (subtitle ordering, validation, wording, combination-check rules) live in
 * `lib/`; this file only holds UI state and renders it. Every text comes from
 * the i18n dictionary, and every render function can run again after the
 * interface language changes (`onLocaleChanged`). The language section, the
 * downloads before starting and the "顯示翻譯" switch follow the same split
 * (`lib/languages.ts`, `lib/start-downloads.ts`, `lib/translation-toggle.ts`),
 * as do transcript export, the translation-server guide and the diagnostics
 * report (`lib/export.ts`, `lib/translation-guide.ts`, `lib/diagnostics.ts`),
 * the glossary editor, the status-bar metrics, model deletion and the
 * end-of-session auto-save wait (`lib/glossary.ts`, `lib/metrics.ts`,
 * `lib/model-delete.ts`, `lib/session-end.ts`). Remote compute (the rail's
 * "運算位置", both settings sections and the pairing dialog) keeps its rules in
 * `lib/remote.ts`. Notices are data (`lib/notices.ts`, built by
 * `lib/notice-catalog.ts`) drawn by `main/notice-bar.ts`; whether 開始 can be
 * pressed, the start race and the subtitle window's status line live in
 * `lib/start-readiness.ts`, `lib/session-start.ts` and `lib/session-health.ts`.
 */

import { getVersion } from "@tauri-apps/api/app";

import { api, describeError, events } from "../lib/api";
import {
  Latest,
  afterGpuRuntimeInstalled,
  canOpenLicenseUrl,
  canOpenTranslationLicense,
  canSave,
  type CheckView,
} from "../lib/combination";
import { RecentLog, buildDiagnostics } from "../lib/diagnostics";
import { byId, h, replace, setAttributeIfChanged, setIfChanged } from "../lib/dom";
import {
  EXPORT_CONTENTS,
  EXPORT_FORMATS,
  EXPORT_MAX_LINES,
  exportTranscript,
  hasExportableLines,
  interpretNamer,
  transcriptFileName,
  type ExportContent,
  type ExportFormat,
  type LineNamer,
} from "../lib/export";
import {
  computeTypeLabel,
  describeStatus,
  loadingText,
  describeStatusError,
  deviceLabel,
  formatBytes,
  formatMiB,
  formatTimecode,
  htmlLang,
  languageShort,
  osName,
  percent,
  privacySettingsUrl,
  regionNames,
  threadsLabel,
  tierLabel,
} from "../lib/format";
import {
  NATIVE_NAMES,
  UI_LOCALES,
  applyStatic,
  getLocale,
  htmlLangForLocale,
  isUiLocale,
  joinList,
  languageName,
  localeForPreference,
  onLocaleChange,
  setLocale,
  systemLanguages,
  t,
  tp,
  type StringKey,
  type UiLocalePreference,
} from "../lib/i18n";
import {
  filterFindsNothing,
  filterLanguageOptions,
  languageFormFromSettings,
  languageOptions,
  languagesSave,
  previewMatches,
  previewNotes,
  previewRequest,
  previewRows,
  previewSummary,
  validateLanguageForm,
  type LanguageErrors,
  type LanguageField,
  type LanguageForm,
} from "../lib/languages";
import {
  GLOSSARY_MAX_CSV_BYTES,
  GLOSSARY_MAX_SOURCE_CHARS,
  glossaryErrorForEnginePath,
  glossaryFileName,
  glossaryPatch,
  glossaryToCsv,
  hasGlossaryErrors,
  mergeGlossary,
  parseGlossaryCsv,
  validateGlossary,
  type GlossaryErrorTarget,
  type GlossaryField,
  type GlossaryRowErrors,
} from "../lib/glossary";
import { formatEngineMessage } from "../lib/messages";
import {
  applyMetrics,
  dismissMetricsWarning,
  emptyMetrics,
  metricsSessionState,
  meterTransform,
  metricsView,
  noAudioDueAt,
  type MetricsState,
  type MetricsWarning,
} from "../lib/metrics";
import { applyLoad, emptyLoad, loadView, type LoadState, type LoadView } from "../lib/load";
import {
  applyHostDownload,
  catalogBlockedText,
  comboWarning,
  currentTranslation,
  downloadPercent,
  downloadText,
  hostDownloadRows,
  hostManageErrorText,
  hostSlotOptions,
  hostInstalledTranslationRows,
  hostTranslationRows,
  needsOverConfirm,
  overConfirmText,
  setModelArgs,
  tightHint,
  translationOptions,
  translationPairWarning,
  type HostModelOption,
  type ModelKind,
  type ModelSlot,
} from "../lib/host-models";
import { modeBarView } from "../lib/mode-bar";
import {
  applyServing,
  emptyServing,
  hostChangedText,
  servePanelView,
  startBlocked,
  type ServeModels,
  type ServePanelView,
  type ServePeerRow,
  type ServingState,
} from "../lib/serve";
import { deleteBlockedText, deleteConfirmText, deleteOffer } from "../lib/model-delete";
import {
  FURIGANA_DICTIONARY_ID,
  afterFuriganaDownload,
  furiganaBlockView,
  furiganaEnableAction,
  furiganaSwitchView,
  isFuriganaDownload,
  type StatusLine,
} from "../lib/furigana";
import {
  PAIR_ACTIONS,
  addressLabel,
  applyPairingEvent,
  computeModePatch,
  computeRailView,
  computeRole,
  digitsInputError,
  formatHostPort,
  hostInfoActions,
  hostInfoErrorText,
  isExpectedHostInfoFailure,
  trustedNames,
  hostInfoShortError,
  hostModelsShared,
  hostSummary,
  isPairDialogFinished,
  listenHostOptions,
  needsLocalModels,
  normalizeDigits,
  openPairDialog,
  othersUsingText,
  pairAnswering,
  pairCommandDone,
  pairCommandFailed,
  pairDialogView,
  pairedDate,
  parseListenPort,
  portRangeError,
  primaryPairAction,
  reconnectNotice,
  remoteErrorActions,
  remoteFieldForEnginePath,
  remoteFormDiffers,
  remoteFormFromSettings,
  remoteFormPatch,
  roleChange,
  MAX_CLIENTS_RANGE,
  serverPeerText,
  serverStateText,
  validateRemoteForm,
  withServerEvent,
  type ComputeRole,
  type ComputeSettings,
  type HostChangedEvent,
  type HostDownloadProgress,
  type HostInfo,
  type ServingCounts,
  type PairAction,
  type PairDialog,
  type PairDialogContext,
  type RemoteEvent,
  type RemoteForm,
  type RemoteFormErrors,
  type RemoteStatus,
  type TrustedEntry,
  type UnpairRole,
} from "../lib/remote";
import { rubyKey, segmentNodes } from "../lib/ruby";
import {
  FirstRunGate,
  autoAppliedNotice,
  changesText,
  dismissedWith,
  missingModels,
  offerText,
  recommendationChanges,
  runFirstRun,
  shouldOfferRecommendation,
  undoPatch,
} from "../lib/recommend";
import {
  OverStreak,
  comboKey,
  firstCardVerdict,
  measuredRows,
  modelTags,
  fastPathSpeed,
  needsStartConfirm,
  showsFirstCard,
  slowModels,
  verdictText,
} from "../lib/perf";
import {
  asrDescription,
  translationDescription,
  currentUseRows,
  gpuDownloadBlocked,
  hardwareSummary,
  progressText,
  showsGpuRuntime,
} from "../lib/models-page";
import { placeChecks, type ComboField } from "../lib/combo-check";
import {
  COMPUTE_TYPES,
  DEFAULT_SETTINGS,
  SETTINGS_FIELDS,
  combinationFieldForEnginePath,
  combinationFormFromSettings,
  combinationPatch,
  defaultAppearancePatch,
  devicePatch,
  fieldEffect,
  formFieldForEnginePath,
  formFromSettings,
  isStyleField,
  settingsFieldDiffers,
  settingsFieldPatch,
  uiLocalePatch,
  validateCombinationForm,
  validateSettingsField,
  type CombinationErrors,
  type CombinationForm,
  type SettingsForm,
} from "../lib/settings";
import { FieldEdits, FieldSaves, fieldsToRefill } from "../lib/autosave";
import {
  closeGuardNeeded,
  prepareToQuit,
  remoteUnsubmitted,
  unsavedAtQuit,
  type QuitSteps,
  type UnsavedItem,
} from "../lib/close-guard";
import { FieldStatus, fieldStatusDom } from "../lib/field-status";
import { canTakeFocus, firstFocusable, rememberFocus, wrapTabTarget, type FocusReturn } from "../lib/focus-return";
import { setRadioDisabled, wireRadioGroup, type RadioGroup } from "../lib/radio-group";
import { SessionEndSave } from "../lib/session-end";
import { StartDownloads, startDownloadsView, type StartItemRequest } from "../lib/start-downloads";
import { correctionsToText, parseCorrectionsText } from "../lib/corrections";
import { downloadErrorDetails, downloadErrorText } from "../lib/download-error";
import { showGpuReminder } from "../lib/gpu-reminder";
import { sayAgainPhrase, voiceColor, voiceName } from "../lib/speaker";
import {
  SPEAKER_CHOICES,
  SPEAKER_MODEL_ID,
  afterSpeakerDownload,
  isSpeakerDownload,
  parseChoice,
  speakerBlockView,
  speakerChoiceAction,
  speakerSelectView,
  speakersPatch,
  type SpeakerChoice,
} from "../lib/speaker-model";
import { MAX_SPEAKER_NAME_CHARS } from "../lib/validate";
import { applySubtitle, emptySubtitles, lineDisplay, type SubtitleLine, type SubtitleState } from "../lib/subtitles";
import { isTranslationServerLog, translationGuide, type GuideView } from "../lib/translation-guide";
import { CUSTOM_TRANSLATION_MODEL, translationPicker } from "../lib/translation-picker";
import { setShowTranslation } from "../lib/translation-toggle";
import {
  baseUrlFor,
  checkKeyInput,
  keyField,
  sendsTextAway,
  serviceOf,
  type KeyStatus,
  type TranslationService,
} from "../lib/translation-service";
import type {
  AboutInfo,
  AppPlatform,
  AppliedRecommendation,
  AsrChoice,
  AsrModel,
  BridgeStatus,
  DeviceInfo,
  DownloadKind,
  DownloadProgressEvent,
  EngineState,
  GlossaryEntry,
  HardwareReport,
  LanguageInfo,
  LanguagePreview,
  LoadProgress,
  LicenseFolder,
  MetricsEvent,
  Mode,
  ModelsList,
  ObsStatus,
  OutputFolder,
  OutputInfo,
  OverlaySnapshot,
  RecommendationPreview,
  Settings,
  ShortcutAction,
} from "../lib/types";
import { busyButton, isAriaDisabled } from "../lib/busy-button";
import { watchLineStart } from "../lib/line-start";
import {
  NOTICE_KEYS,
  downloadDoneNotice,
  downloadFailedKey,
  downloadFailedNotice,
  engineFailedNotice,
  engineInterruptedNotice,
  engineLogNotice,
  failureNotice,
  gpuReminderNotice,
  handsFreeNoticeKey,
  offerNotice,
  savedFileNotice,
  sessionErrorNotice,
  updateDownloadingNotice,
  updateFailedNotice,
  updateInstalledNotice,
  updateOfferNotice,
  updateProgressText,
} from "../lib/notice-catalog";
import {
  NoticeStore,
  msg,
  raw,
  resolveText,
  type NoticeAction,
  type NoticeInput,
  type NoticeText,
} from "../lib/notices";
import {
  deviceMenuView,
  handsFreeAdvice,
  pendingHandsFreeReminder,
  modeNoteText,
  railSummary,
  scrollHints,
  sessionInfoPreview,
} from "../lib/rail";
import { readyChecklist, type ChecklistAction, type ChecklistRow } from "../lib/ready-checklist";
import { platformOf, shortcutNoteView } from "../lib/shortcuts";
import { ClearUndo, mergeLogs } from "../lib/transcript-clear";
import { NewLinesTracker, nearBottom, panelAlign, showsLanguageTags } from "../lib/transcript-view";
import {
  interruptedByBridge,
  interruptedByStatus,
  overlayStatus,
  restartedMidSession,
  type OverlayStatus,
} from "../lib/session-health";
import { SessionStatusSeen, runSessionStart } from "../lib/session-start";
import { SettingsRevision } from "../lib/settings-revision";
import {
  startNoteView,
  startReadiness,
  type StartNoteAction,
  type StartReadiness,
} from "../lib/start-readiness";
import {
  doneView,
  ollamaGuide,
  planView,
  progressView,
  storageControls,
  storageFailureReason,
  type Line,
  type StorageCheck,
  type StorageControls,
  type StorageDone,
  type StorageInfo,
  type StorageMode,
  type StorageProgress,
} from "../lib/storage";
import { updateNotesBlocks } from "../lib/update-notes";
import { NoticeBar } from "./notice-bar";
import { asCommandError } from "../lib/validate";
import { checkForUpdate, type UpdateUi } from "./updater";

const TRANSCRIPT_MAX_LINES = 300;
/**
 * This computer's platform: how the shortcut note writes the keys (Ctrl+Alt or ⌃⌥, lib/shortcuts.ts)
 * and which firewall question the rail prepares the user for (R8).
 */
const PLATFORM = platformOf(navigator.userAgent);
/** Pause after the last keystroke before asking the engine to check the combination. */
const CHECK_DEBOUNCE_MS = 350;
const GPU_RUNTIME_ID = "gpu-runtime";

type Page = "transcript" | "models" | "settings";

/** Settings → 翻譯服務: what is known about the stored API key (never the key itself). */
interface TranslationKeyView {
  status: KeyStatus | null;
  /** Reading the status failed (shown under the field). */
  statusError: unknown;
  /** The last save or delete failed, or what was typed is not a key. */
  actionError: unknown;
  busy: boolean;
  /** 刪除金鑰 is asking to confirm. */
  confirmClear: boolean;
}

/** Settings › 下載位置: what the engine said and what the user is doing there. */
interface StorageUi {
  /** The last `storage.info`; null before it was read. */
  info: StorageInfo | null;
  loadError: NoticeText | null;
  /** The checked folder ("" = the default place) and what choosing it would do. */
  plan: { dir: string; check: StorageCheck } | null;
  /** A move this window started or heard about; `info.moving` covers one already running. */
  moving: boolean;
  progress: StorageProgress | null;
  /** A check, start or delete request is waiting for the engine. */
  busy: boolean;
  cancelling: boolean;
  /** 刪除舊檔案 is asking to confirm. */
  deleteConfirm: boolean;
  /** The result of the last action, under the buttons. */
  status: { text: NoticeText; tone: "ok" | "error" } | null;
}

interface State {
  bridge: BridgeStatus | null;
  sessionState: EngineState;
  sessionId: number | null;
  /** A start/stop request is in flight. */
  busy: boolean;
  mode: Mode;
  settings: Settings | null;
  settingsPath: string | null;
  devices: DeviceInfo[];
  subtitles: SubtitleState;
  overlay: OverlaySnapshot | null;
  models: ModelsList | null;
  hardware: HardwareReport | null;
  downloads: Map<string, DownloadProgressEvent>;
  page: Page;
  /** Live `models.validate` result for the combination form. */
  check: CheckView;
  /** The combination form differs from the saved settings; reloads keep the edits. */
  comboDirty: boolean;
  /** The user ticked "I agree to the NVIDIA CUDA EULA" (per download, never stored). */
  gpuLicenseAccepted: boolean;
  about: AboutInfo | null;
  /** The user saved a model combination in this window: first run must not override it. */
  userChoseModels: boolean;
  /** The first-run auto-apply is in progress; the offer waits for it. */
  firstRunActive: boolean;
  /** Latest `settings.preview_recommendation` answer. */
  preview: RecommendationPreview | null;
  /** Offers closed with 關閉 in this window (not stored; "不要再提醒" is). */
  closedOffers: Set<string>;
  /** The GPU acceleration reminder was closed during this launch (lib/gpu-reminder.ts). */
  gpuReminderClosed: boolean;
  /** What the first run chose ("已依這台電腦套用…"), shown under the ready-to-start checklist; null otherwise. */
  firstRunSummary: NoticeText | null;
  /** Interface language preference shown in the settings page menu. */
  uiLocale: UiLocalePreference;
  /** A language chosen while the engine was not ready; saved once it is. */
  uiLocaleUnsaved: boolean;
  /** `languages.list` (null until the engine answered). */
  languages: LanguageInfo[] | null;
  /** The language section's current choice (selects may be filtered, so it lives here). */
  langForm: LanguageForm | null;
  /** The language section differs from the saved settings; reloads keep the edits. */
  langDirty: boolean;
  /** Text typed into each language menu's filter. */
  langFilters: Record<LanguageField, string>;
  /** What the language section shows below the menus. */
  langPreview: LanguagePreviewView;
  /** The "顯示翻譯" switch is being applied. */
  translationBusy: boolean;
  /** Every line of the session for export (the visible log keeps only the last 300). */
  exportLog: SubtitleState;
  /** When the current (or last) session started, and in which mode: names exported files. */
  sessionStartedAt: Date | null;
  sessionMode: Mode;
  /** Session whose transcript was auto-saved (once per session). */
  autoSavedSession: string | null;
  /** `output_info`: where transcripts and the OBS text go. */
  output: OutputInfo | null;
  /** Last `obs_set_output` answer. */
  obs: ObsStatus | null;
  /** The translation-server guide is shown (its notice appears once per appearance). */
  guideShown: boolean;
  appVersion: string | null;
  /** Level meter, latency and warnings of the running session (lib/metrics.ts). */
  metrics: MetricsState;
  /** The glossary editor (settings page). */
  glossary: GlossaryEditor;
  /** ASR models with a `models.delete` in flight. */
  deleting: Set<string>;
  /** The model whose delete confirmation is open (one at a time). */
  confirmDelete: string | null;
  /** Furigana (lib/furigana.ts): a `session.set_furigana` is in flight. */
  furiganaBusy: boolean;
  /** The user turned furigana on and the dictionary is downloading for it. */
  furiganaPendingEnable: boolean;
  /** Last `download_progress` of the dictionary (cleared when it is done). */
  furiganaDownload: DownloadProgressEvent | null;
  furiganaDeleting: boolean;
  furiganaConfirmDelete: boolean;
  /** Speaker labels (lib/speaker-model.ts): a `settings.set` of `speakers` is in flight. */
  speakersBusy: boolean;
  /** The choice waiting for the speaker model to finish downloading. */
  speakersPending: SpeakerChoice | null;
  /** Last `download_progress` of the speaker model (cleared when it is done). */
  speakerDownload: DownloadProgressEvent | null;
  speakerDeleting: boolean;
  speakerConfirmDelete: boolean;
  /** Names the user gave the speaker labels this session; index i names voice i + 1. */
  speakerNames: string[];
  /** Remote compute (lib/remote.ts): last `remote.status`; null until the engine answered. */
  remote: RemoteStatus | null;
  /** Why `remote.status` could not be read (shown in both settings sections). */
  remoteLoadError: string | null;
  /** The compute host form differs from the saved settings; reloads keep the edits. */
  remoteDirty: boolean;
  /** A save of the compute host form (or the pairing it starts) is in flight. */
  remoteSaving: boolean;
  /** A role change from the rail (`compute.mode` and/or serving) is in flight. */
  computeBusy: boolean;
  /**
   * The rail's address question while choosing "讓別台電腦用這台處理": the
   * addresses to pick from (empty = none, which says so); null when not asked.
   */
  addressChoice: string[] | null;
  /** "提供運算給其他電腦" or 中斷連線 is being applied. */
  serveBusy: boolean;
  /** `compute.max_clients` is being saved (its menu waits). */
  maxClientsSaving: boolean;
  /** The pairing dialog (either role); null when closed. */
  pairDialog: PairDialog | null;
  /** The paired entry whose removal is being confirmed (`role:spki`). */
  confirmUnpair: string | null;
  /** 重設配對: false, asking to confirm, or the reset in flight. */
  identityReset: "idle" | "confirm" | "busy";
  /** Settings › 下載位置 (lib/storage.ts). */
  storage: StorageUi;
  /** 恢復預設外觀 is asking to confirm / being applied. */
  appearanceConfirm: boolean;
  /** The translation API key in the system keychain (Settings → 翻譯服務). */
  translationKey: TranslationKeyView;
  appearanceBusy: boolean;
  /** 術語表「還原」 is asking to confirm (S13). */
  glossaryResetConfirm: boolean;
  /** The role the 「多台電腦一起用」 section was last opened for (it opens when the role stops being local). */
  multiRole: ComputeRole | null;
  /** Round trip to the compute host from the latest `metrics` of a remote session. */
  rttMs: number | null;
  /** The running session's computing load (lib/load.ts; the compute host's on a remote session). */
  load: LoadState;
  /** The compute host's capacity report (`remote_host_info`, compute-capacity.md). */
  hostInfo: HostInfoState;
  /** A 超出負荷 model (to use, or to download on the compute host) waiting for the second yes. */
  hostConfirm: HostConfirm | null;
  /** A `remote_host_set_models` is in flight. */
  hostModelSaving: boolean;
  /** What applying a model did ("已套用…"); null before, or after a failure (a notice says why). */
  hostModelStatus: string | null;
  /** Downloads this computer asked the compute host for (`host_download` events), by model. */
  hostDownloads: Map<string, HostDownloadProgress>;
  /** This computer as a compute host: the latest `serving` events (lib/serve.ts). */
  serving: ServingState;
  /** The running remote session lost its link and is reconnecting (the mode bar's dot). */
  reconnecting: boolean;
  /** The last loading step of the starting session (`status loading` data, T2); null otherwise. */
  loadProgress: LoadProgress | null;
  /** The last session's subtitles stopped without the user (T4; lib/session-health.ts); cleared by the next start. */
  interrupted: boolean;
  /** What a download, cancel or delete did, said in that model's own row of the models page (M2, M15). */
  rowNotes: Map<string, RowNote>;
  /** Ollama pulls started from the models page or the combination (`download_progress` kind translation), by model. */
  translationPulls: Map<string, DownloadProgressEvent>;
  /** A translation model's own line (pull failed, not Ollama), by model. */
  translationNotes: Map<string, RowNote>;
  /** The compute host's last report, kept (locked, 「上次的資訊」) while it cannot be reached (M12). */
  lastHost: HostInfo | null;
  /** The first card on a new Mac (lib/perf.ts), waiting for 「使用建議組合」; null when not shown. */
  perfCard: HardwareReport | null;
  /** 「套用建議組合」 is in flight. */
  applyingRecommendation: boolean;
  /** What the last 套用建議組合 replaced, for 復原 (M5); null when there is nothing to undo. */
  recUndo: { patch: Record<string, unknown>; text: NoticeText } | null;
  /** 復原 just put the previous combination back (said under the card until the next 套用). */
  recUndone: boolean;
  /** The custom combination is open (「自己選…」, or it has edits). */
  comboOpen: boolean;
  /** Downloads whose 取消 was pressed and not yet reported back (`kind:model`). */
  cancelling: Set<string>;
  /** The combination was just applied: say which chosen translation model still needs downloading (M9). */
  comboShowMissing: boolean;
}

/** One line in a row of the models page: what just happened to that model. */
interface RowNote {
  text: NoticeText;
  tone: "ok" | "bad";
  /** The engine's own words, under 「詳細資料」. */
  details: string | null;
}

/** The second "yes" a 超出負荷 choice needs (lib/host-models.ts). */
type HostConfirm =
  | { kind: "set"; model: ModelKind; slot: ModelSlot; id: string }
  | { kind: "download"; id: string }
  | { kind: "pull"; id: string };

/** `remote_host_info` as the screens need it: never asked, in flight, answered or failed. */
interface HostInfoState {
  status: "idle" | "loading" | "ready" | "error";
  /** null when not asked, failed, or the compute host sent no usable report. */
  host: HostInfo | null;
  /** `error`: why, in plain words. */
  error: string | null;
  /** `error`: the engine's code (`remote_not_paired` keeps 開始 waiting for pairing, lib/start-readiness.ts). */
  code: string | null;
  /** How many computers use the compute host (`welcome.serving`, ADR 0008); null when not said. */
  serving: ServingCounts | null;
}

/** One table row; `id` keeps the row's elements when others are added or removed. */
interface GlossaryRow {
  id: number;
  entry: GlossaryEntry;
}

interface GlossaryEditor {
  builtin: boolean;
  rows: GlossaryRow[];
  /** The table differs from the saved settings; reloads keep the edits. */
  dirty: boolean;
  /** The engine's rejection of the last save, until the user edits that place. */
  engineError: { target: GlossaryErrorTarget; message: string } | null;
  /** A `settings.set` is in flight (Save stays disabled). */
  saving: boolean;
  /** Counts edits, so a save does not overwrite rows changed while it was in flight. */
  revision: number;
  /** The ASR correction rules as typed in their text box (G4; lib/corrections.ts). */
  corrections: string;
}

/** State of the recommended-combination preview under the language menus. */
type LanguagePreviewView =
  | { state: "unavailable" }
  | { state: "local_errors" }
  | { state: "checking" }
  | { state: "ready"; preview: LanguagePreview }
  | { state: "error"; message: string };

const state: State = {
  bridge: null,
  sessionState: "idle",
  sessionId: null,
  busy: false,
  mode: "media",
  settings: null,
  settingsPath: null,
  devices: [],
  subtitles: emptySubtitles(),
  overlay: null,
  models: null,
  hardware: null,
  downloads: new Map(),
  page: "transcript",
  check: { state: "unavailable", message: t("check.engineNotReady") },
  comboDirty: false,
  gpuLicenseAccepted: false,
  about: null,
  userChoseModels: false,
  firstRunActive: false,
  preview: null,
  closedOffers: new Set(),
  gpuReminderClosed: false,
  firstRunSummary: null,
  uiLocale: "system",
  uiLocaleUnsaved: false,
  languages: null,
  langForm: null,
  langDirty: false,
  langFilters: { source: "", target: "", partner: "" },
  langPreview: { state: "unavailable" },
  translationBusy: false,
  exportLog: emptySubtitles(),
  sessionStartedAt: null,
  sessionMode: "media",
  autoSavedSession: null,
  output: null,
  obs: null,
  guideShown: false,
  appVersion: null,
  metrics: emptyMetrics(),
  glossary: { builtin: true, rows: [], dirty: false, engineError: null, saving: false, revision: 0, corrections: "" },
  deleting: new Set(),
  confirmDelete: null,
  furiganaBusy: false,
  furiganaPendingEnable: false,
  furiganaDownload: null,
  furiganaDeleting: false,
  furiganaConfirmDelete: false,
  speakersBusy: false,
  speakersPending: null,
  speakerDownload: null,
  speakerDeleting: false,
  speakerConfirmDelete: false,
  speakerNames: [],
  remote: null,
  remoteLoadError: null,
  remoteDirty: false,
  remoteSaving: false,
  computeBusy: false,
  addressChoice: null,
  serveBusy: false,
  maxClientsSaving: false,
  pairDialog: null,
  confirmUnpair: null,
  identityReset: "idle",
  storage: {
    info: null,
    loadError: null,
    plan: null,
    moving: false,
    progress: null,
    busy: false,
    cancelling: false,
    deleteConfirm: false,
    status: null,
  },
  appearanceConfirm: false,
  appearanceBusy: false,
  translationKey: { status: null, statusError: null, actionError: null, busy: false, confirmClear: false },
  glossaryResetConfirm: false,
  multiRole: null,
  rttMs: null,
  load: emptyLoad(),
  hostInfo: { status: "idle", host: null, error: null, code: null, serving: null },
  interrupted: false,
  hostConfirm: null,
  hostModelSaving: false,
  hostModelStatus: null,
  hostDownloads: new Map(),
  serving: emptyServing(),
  reconnecting: false,
  loadProgress: null,
  rowNotes: new Map(),
  translationPulls: new Map(),
  translationNotes: new Map(),
  lastHost: null,
  perfCard: null,
  applyingRecommendation: false,
  recUndo: null,
  recUndone: false,
  comboOpen: false,
  cancelling: new Set(),
  comboShowMissing: false,
};

/** The load block's 「跟不上？看看怎麼改善」 (hardware.md 效能告知 ④), at most once a session. */
const overStreak = new OverStreak();

/** Last engine messages for "複製診斷資訊". */
const recentLog = new RecentLog();
/** Session state the engine reported, so the reply to session.start does not overwrite it (lib/session-start.ts). */
const statusSeen = new SessionStatusSeen();

const firstRunGate = new FirstRunGate();

/** The rail's two radio groups (lib/radio-group.ts); set by wire(), re-synced by the renders that set aria-checked. */
const radioGroups: { modes?: RadioGroup; compute?: RadioGroup } = {};

const el = {
  modes: Array.from(document.querySelectorAll<HTMLButtonElement>(".mode")),
  railScroll: byId("rail-scroll"),
  railSummary: byId("rail-summary"),
  railSummaryLines: byId("rail-summary-lines"),
  railLocked: byId("rail-locked"),
  computeFirewall: byId("compute-firewall"),
  sessionInfoPreview: byId("session-info-preview"),
  transcriptPage: byId("page-transcript"),
  transcriptHeading: byId("transcript-heading"),
  glossaryHint: byId("glossary-hint"),
  shortcutSummary: byId("shortcut-summary"),
  shortcutList: byId("shortcut-list"),
  shortcutProblem: byId("shortcut-problem"),
  transcriptCleared: byId("transcript-cleared"),
  transcriptClearedText: byId("transcript-cleared-text"),
  transcriptUndo: byId<HTMLButtonElement>("transcript-undo"),
  emptyTitle: byId("empty-title"),
  emptyBody: byId("empty-body"),
  emptyProgress: byId<HTMLProgressElement>("empty-progress"),
  readyList: byId("ready-list"),
  readyFirstRun: byId("ready-first-run"),
  newLines: byId<HTMLButtonElement>("transcript-new-lines"),
  modeNotes: {
    media: document.querySelector<HTMLElement>('[data-mode-note="media"]'),
    interpret: document.querySelector<HTMLElement>('[data-mode-note="interpret"]'),
  },
  device: byId<HTMLSelectElement>("device"),
  deviceHint: byId("device-hint"),
  start: byId<HTMLButtonElement>("start"),
  startNote: byId("start-note"),
  startNoteText: byId("start-note-text"),
  startNoteAction: byId<HTMLButtonElement>("start-note-action"),
  modeBar: byId("mode-bar"),
  modeIcons: Array.from(document.querySelectorAll<SVGElement>(".mode-icon")),
  modeText: byId("mode-text"),
  modeLink: byId("mode-link"),
  modeLinkText: byId("mode-link-text"),
  servePanel: byId("serve-panel"),
  serveTitle: byId("serve-title"),
  serveDetail: byId("serve-detail"),
  servePeerList: byId("serve-peer-list"),
  serveLoad: byId("serve-load"),
  serveLoadBar: byId("serve-load-bar"),
  serveLoadFill: byId("serve-load-fill"),
  serveLoadLine: svgPathById("serve-load-line"),
  serveLoadText: byId("serve-load-text"),
  serveLoadDetail: byId("serve-load-detail"),
  serveAsr: byId("serve-asr"),
  serveTranslation: byId("serve-translation"),
  servePair: byId<HTMLButtonElement>("serve-pair"),
  serveStop: byId<HTMLButtonElement>("serve-stop"),
  navItems: Array.from(document.querySelectorAll<HTMLButtonElement>(".nav-item")),
  statusDot: byId("status-dot"),
  statusLabel: byId("status-label"),
  statusDetail: byId("status-detail"),
  notices: byId("notices"),
  pages: {
    transcript: byId("page-transcript"),
    models: byId("page-models"),
    settings: byId("page-settings"),
  } as Record<Page, HTMLElement>,
  transcript: byId<HTMLOListElement>("transcript"),
  transcriptEmpty: byId("transcript-empty"),
  noAudio: byId("no-audio"),
  noAudioBody: byId("no-audio-body"),
  noAudioSource: byId<HTMLButtonElement>("no-audio-source"),
  modelsSuggestions: byId("models-suggestions"),
  overlayVisible: byId<HTMLInputElement>("overlay-visible"),
  overlayClick: byId<HTMLInputElement>("overlay-click-through"),
  showTranslation: byId<HTMLInputElement>("show-translation"),
  settingsShowTranslation: byId<HTMLInputElement>("f-show-translation"),
  furiganaSwitch: byId<HTMLInputElement>("f-furigana"),
  furiganaStatus: byId("furigana-status"),
  furiganaHelp: byId("furigana-help"),
  furiganaBlock: byId("furigana-dictionary"),
  speakersBlock: byId("speakers-block"),
  speakersSelect: byId<HTMLSelectElement>("f-speakers"),
  speakersHelp: byId("speakers-help"),
  speakersStatus: byId("speakers-status"),
  speakerBlock: byId("speaker-model"),
  voiceRename: byId<HTMLFormElement>("voice-rename"),
  voiceRenameInput: byId<HTMLInputElement>("voice-rename-input"),
  startDownloads: byId("start-downloads"),
  startDownloadsItems: byId("startdl-items"),
  startDownloadsMessage: byId("startdl-message"),
  startDownloadsRetry: byId<HTMLButtonElement>("startdl-retry"),
  startDownloadsCancel: byId<HTMLButtonElement>("startdl-cancel"),
  languagesForm: byId<HTMLFormElement>("languages-form"),
  languagesModeNote: byId("languages-mode-note"),
  langFields: {
    source: byId("field-source"),
    target: byId("field-target"),
    partner: byId("field-partner"),
  } as Record<LanguageField, HTMLElement>,
  langSelects: {
    source: byId<HTMLSelectElement>("f-source"),
    target: byId<HTMLSelectElement>("f-target"),
    partner: byId<HTMLSelectElement>("f-partner"),
  } as Record<LanguageField, HTMLSelectElement>,
  langFilters: {
    source: byId<HTMLInputElement>("f-source-filter"),
    target: byId<HTMLInputElement>("f-target-filter"),
    partner: byId<HTMLInputElement>("f-partner-filter"),
  } as Record<LanguageField, HTMLInputElement>,
  labelTarget: byId("label-target"),
  helpTarget: byId("help-target"),
  languagePreview: byId("language-preview"),
  applyRecommended: byId<HTMLInputElement>("f-apply-recommended"),
  languagesSave: byId<HTMLButtonElement>("languages-save"),
  languagesStatus: byId("languages-status"),
  shortcutNote: byId("shortcut-note"),
  content: document.querySelector<HTMLElement>(".content") ?? document.body,
  resetOverlay: byId<HTMLButtonElement>("reset-overlay"),
  oOrigScale: byId("o-orig-scale"),
  sessionInfo: byId<HTMLTextAreaElement>("session-info"),
  sessionInfoBlock: byId<HTMLDetailsElement>("session-info-block"),
  sessionInfoStatus: byId("session-info-status"),
  clear: byId<HTMLButtonElement>("clear-transcript"),
  hardware: byId("hardware"),
  hardwareErrors: byId("hardware-errors"),
  hwSummary: byId("hw-summary"),
  perfMeasured: byId("perf-measured"),
  recommendation: byId("recommendation"),
  currentList: byId("current-list"),
  currentMatch: byId("current-match"),
  applyRecommendation: byId<HTMLButtonElement>("apply-recommendation"),
  chooseOwn: byId<HTMLButtonElement>("choose-own"),
  recNote: byId("rec-note"),
  recStatus: byId("rec-status"),
  comboBlock: byId("combo-block"),
  comboUnapplied: byId("combo-unapplied"),
  comboAfter: byId("combo-after"),
  gpuBlock: byId("gpu-block"),
  gpuRuntime: byId("gpu-runtime"),
  trGuide: byId("tr-guide"),
  perfCard: byId("perf-card"),
  perfCardTitle: byId("perf-card-title"),
  perfCardApply: byId<HTMLButtonElement>("perf-card-apply"),
  perfCardPair: byId<HTMLButtonElement>("perf-card-pair"),
  perfCardFacts: byId("perf-card-facts"),
  perfCardCopy: byId<HTMLButtonElement>("perf-card-copy"),
  perfCardStatus: byId("perf-card-status"),
  perfConfirm: byId<HTMLDialogElement>("perf-confirm"),
  perfConfirmModels: byId("perf-confirm-models"),
  perfConfirmDontAsk: byId<HTMLInputElement>("perf-confirm-dont-ask"),
  perfConfirmStart: byId<HTMLButtonElement>("perf-confirm-start"),
  perfConfirmRecommended: byId<HTMLButtonElement>("perf-confirm-recommended"),
  perfConfirmCancel: byId<HTMLButtonElement>("perf-confirm-cancel"),
  loadHelp: byId<HTMLButtonElement>("load-help"),
  aboutPreview: byId("about-preview"),
  asrModels: byId("asr-models"),
  modelsRefresh: byId<HTMLButtonElement>("models-refresh"),
  trSource: byId("tr-source"),
  trPresets: byId("tr-presets"),
  comboForm: byId<HTMLFormElement>("combo-form"),
  comboCheck: byId("combo-check"),
  comboSave: byId<HTMLButtonElement>("combo-save"),
  comboReset: byId<HTMLButtonElement>("combo-reset"),
  comboStatus: byId("combo-status"),
  settingsForm: byId<HTMLFormElement>("settings-form"),
  translationService: byId<HTMLSelectElement>("f-translation-service"),
  translationCloudNote: byId("translation-cloud-note"),
  apiKeyField: byId("api-key-field"),
  apiKey: byId<HTMLInputElement>("f-api-key"),
  apiKeySave: byId<HTMLButtonElement>("api-key-save"),
  apiKeyError: byId("api-key-error"),
  apiKeyStatus: byId("api-key-status"),
  apiKeyClear: byId("api-key-clear"),
  apiKeyHttps: byId("api-key-https"),
  settingsPath: byId("settings-path"),
  uiLocale: byId<HTMLSelectElement>("f-ui-locale"),
  settingsNav: byId("settings-nav"),
  settingsAnnounce: byId("settings-announce"),
  settingsMulti: byId<HTMLDetailsElement>("settings-multi"),
  languagesUnapplied: byId("languages-unapplied"),
  glossaryUnapplied: byId("glossary-unapplied"),
  glossaryActions: byId("glossary-actions"),
  appearanceReset: byId("appearance-reset"),
  openSettingsFolder: byId<HTMLButtonElement>("open-settings-folder"),
  aboutProtocol: byId("about-protocol"),
  leaveDialog: byId<HTMLDialogElement>("leave-dialog"),
  leaveText: byId("leave-text"),
  leaveError: byId("leave-error"),
  leaveApply: byId<HTMLButtonElement>("leave-apply"),
  leaveDiscard: byId<HTMLButtonElement>("leave-discard"),
  leaveStay: byId<HTMLButtonElement>("leave-stay"),
  quitDialog: byId<HTMLDialogElement>("quit-dialog"),
  quitTitle: byId("quit-title"),
  quitText: byId("quit-text"),
  quitItems: byId<HTMLUListElement>("quit-items"),
  quitStay: byId<HTMLButtonElement>("quit-stay"),
  quitClose: byId<HTMLButtonElement>("quit-close"),
  preview: byId("style-preview"),
  oFontSize: byId<HTMLOutputElement>("o-font-size"),
  oOpacity: byId<HTMLOutputElement>("o-opacity"),
  aboutVersion: byId("about-version"),
  aboutEngine: byId("about-engine"),
  aboutLicense: byId("about-license"),
  aboutThirdParty: byId("about-third-party"),
  openAppLicenses: byId<HTMLButtonElement>("open-app-licenses"),
  openEngineLicenses: byId<HTMLButtonElement>("open-engine-licenses"),
  checkUpdate: byId<HTMLButtonElement>("check-update"),
  updateStatus: byId("update-status"),
  exportMenu: byId<HTMLDetailsElement>("export-menu"),
  exportContent: byId<HTMLSelectElement>("export-content"),
  exportFormats: byId("export-formats"),
  exportHelp: byId("export-help"),
  transcriptsPath: byId("transcripts-path"),
  openTranscripts: byId<HTMLButtonElement>("open-transcripts"),
  obsPath: byId("obs-path"),
  openObs: byId<HTMLButtonElement>("open-obs"),
  guide: byId("translation-guide"),
  guideText: byId("translation-guide-text"),
  guideInstall: byId<HTMLButtonElement>("guide-install"),
  guideOriginal: byId<HTMLButtonElement>("guide-original"),
  guideRecheck: byId<HTMLButtonElement>("guide-recheck"),
  copyDiagnostics: byId<HTMLButtonElement>("copy-diagnostics"),
  diagnosticsStatus: byId("diagnostics-status"),
  diagnosticsText: byId<HTMLTextAreaElement>("diagnostics-text"),
  metrics: byId("metrics"),
  levelMeter: byId("level-meter"),
  levelFill: byId("level-fill"),
  latency: byId("latency"),
  glossaryForm: byId<HTMLFormElement>("glossary-form"),
  glossaryBuiltin: byId<HTMLInputElement>("f-glossary-builtin"),
  glossaryRows: byId("glossary-rows"),
  glossaryEmpty: byId("glossary-empty"),
  glossaryListError: byId("glossary-list-error"),
  glossaryAdd: byId<HTMLButtonElement>("glossary-add"),
  glossaryImport: byId<HTMLButtonElement>("glossary-import"),
  glossaryFile: byId<HTMLInputElement>("glossary-file"),
  glossaryExport: byId<HTMLButtonElement>("glossary-export"),
  glossarySave: byId<HTMLButtonElement>("glossary-save"),
  glossaryReset: byId<HTMLButtonElement>("glossary-reset"),
  glossaryStatus: byId("glossary-status"),
  correctionsInput: byId<HTMLTextAreaElement>("f-corrections"),
  correctionsError: byId("corrections-error"),
  addToGlossary: byId<HTMLButtonElement>("add-to-glossary"),
  computeChoices: Array.from(document.querySelectorAll<HTMLButtonElement>(".compute-choice")),
  computeHint: byId("compute-hint"),
  computeRtt: byId("compute-rtt"),
  computeSettings: byId<HTMLButtonElement>("compute-settings"),
  computePair: byId<HTMLButtonElement>("compute-pair"),
  computeAddresses: byId("compute-addresses"),
  computeHostInfo: byId("compute-host-info"),
  remoteHostInfo: byId("remote-host-info"),
  loadBlock: byId("load-block"),
  loadHeading: byId("load-heading"),
  loadBar: byId("load-bar"),
  loadFill: byId("load-fill"),
  loadLine: svgPathById("load-line"),
  loadText: byId("load-text"),
  loadDetail: byId("load-detail"),
  modelsHost: byId("models-host"),
  modelsHostBody: byId("models-host-body"),
  remoteForm: byId<HTMLFormElement>("remote-form"),
  remoteBlock: byId("remote-block"),
  remoteHost: byId<HTMLInputElement>("f-remote-host"),
  remoteHostLabel: byId<HTMLInputElement>("f-remote-host-label"),
  remotePort: byId<HTMLInputElement>("f-remote-port"),
  remoteSave: byId<HTMLButtonElement>("remote-save"),
  remotePair: byId<HTMLButtonElement>("remote-pair"),
  remoteStatus: byId("remote-status"),
  remoteServers: byId("remote-servers"),
  serveBlock: byId("serve-block"),
  serveIdentity: byId("serve-identity"),
  serveIdentityActions: byId("serve-identity-actions"),
  storageBlock: byId("settings-storage"),
  storageRoot: byId("storage-root"),
  storageDefaultTag: byId("storage-default-tag"),
  storageUsed: byId("storage-used"),
  storageFree: byId("storage-free"),
  storageLoadError: byId("storage-load-error"),
  storageUnavailable: byId("storage-unavailable"),
  storageUnavailableText: byId("storage-unavailable-text"),
  storageRetry: byId<HTMLButtonElement>("storage-retry"),
  storageOld: byId("storage-old"),
  storageOldText: byId("storage-old-text"),
  storageOldActions: byId("storage-old-actions"),
  storageChange: byId<HTMLButtonElement>("storage-change"),
  storageReset: byId<HTMLButtonElement>("storage-reset"),
  storageOpen: byId<HTMLButtonElement>("storage-open"),
  storagePlan: byId("storage-plan"),
  storagePlanTarget: byId("storage-plan-target"),
  storagePlanDetail: byId("storage-plan-detail"),
  storagePlanProblems: byId("storage-plan-problems"),
  storagePlanActions: byId("storage-plan-actions"),
  storagePlanHelp: byId("storage-plan-help"),
  storageProgress: byId("storage-progress"),
  storageProgressBar: byId<HTMLProgressElement>("storage-progress-bar"),
  storageProgressText: byId("storage-progress-text"),
  storageCancel: byId<HTMLButtonElement>("storage-cancel"),
  storageStatus: byId("storage-status"),
  storageOllamaSteps: byId("storage-ollama-steps"),
  storageOllamaExtra: byId("storage-ollama-extra"),
  storageOllamaDocs: byId<HTMLButtonElement>("storage-ollama-docs"),
  modelsStorageNote: byId("models-storage-note"),
  serveHost: byId<HTMLSelectElement>("f-serve-host"),
  serveHostError: byId("serve-host-error"),
  servePort: byId<HTMLInputElement>("f-serve-port"),
  servePortError: byId("serve-port-error"),
  servePairHelp: byId("serve-pair-help"),
  serveTech: byId<HTMLDetailsElement>("serve-tech"),
  serveEnabled: byId<HTMLInputElement>("f-serve-enabled"),
  serveState: byId("serve-state"),
  servePairOpen: byId<HTMLButtonElement>("serve-pair-open"),
  serveCurrent: byId("serve-current"),
  serveMaxClients: byId<HTMLSelectElement>("f-serve-max-clients"),
  servePeers: byId("serve-peers"),
  pairDialog: byId<HTMLDialogElement>("pair-dialog"),
  pairTitle: byId("pair-title"),
  pairText: byId("pair-text"),
  pairSteps: byId("pair-steps"),
  pairAddress: byId("pair-address"),
  pairHost: byId("pair-host"),
  pairPort: byId("pair-port"),
  pairCopyHost: byId<HTMLButtonElement>("pair-copy-host"),
  pairCopyPort: byId<HTMLButtonElement>("pair-copy-port"),
  pairCountdown: byId("pair-countdown"),
  pairDigits: byId("pair-digits"),
  pairDigitsForm: byId<HTMLFormElement>("pair-digits-form"),
  pairDigitsInput: byId<HTMLInputElement>("pair-digits-input"),
  pairDigitsError: byId("pair-digits-error"),
  pairActions: byId("pair-actions"),
};

/** The chart's `<path>` (an SVG element, which `byId` does not cover). */
function svgPathById(id: string): SVGPathElement {
  const node = document.getElementById(id);
  if (!(node instanceof SVGPathElement)) throw new Error(`missing <path> #${id}`);
  return node;
}

// ---------------------------------------------------------------- settings answers

const settingsRevision = new SettingsRevision();

/**
 * Puts an engine answer's settings on screen unless a newer one is already there
 * (lib/settings-revision.ts). Returns the settings now on screen: forms filled after
 * a save use it, so a late answer does not put old values back into them either.
 */
function adoptSettings(settings: Settings, revision: number | null): Settings {
  if (settingsRevision.acceptIfNotOlder(revision)) {
    state.settings = settings;
    return settings;
  }
  console.info(`settings revision ${revision} arrived after a newer one; kept the newer settings`);
  return state.settings ?? settings;
}

// ---------------------------------------------------------------- notices

/**
 * Every notice of the main window (lib/notices.ts holds them as data, lib/notice-catalog.ts
 * builds them, main/notice-bar.ts draws the bar, the 「模型」 dot and the models page card).
 */
const notices = new NoticeStore();
const noticeBar = new NoticeBar(
  notices,
  {
    bar: el.notices,
    navItem: (page) => el.navItems.find((item) => item.dataset.page === page) ?? null,
    card: (page) => (page === "models" ? el.modelsSuggestions : null),
    heading: () => el.pages[state.page].querySelector<HTMLElement>("h1"),
    closeText: () => ({ label: t("notice.close"), aria: t("notice.closeLabel") }),
    detailsText: () => t("notice.details"),
  },
  () => ({ page: state.page, running: sessionActive() }),
);

/** Shows "<context>: <reason>" as an error; `context` is a dictionary key such as `error.start`. */
function reportError(context: StringKey, e: unknown, params?: Record<string, string>): void {
  console.error(context, describeError(e), e);
  notices.add(failureNotice(context, () => describeError(e), params));
}

/** A one-line confirmation that closes by itself. */
function confirmNotice(text: NoticeText, extra: Partial<NoticeInput> = {}): void {
  notices.add({ kind: "confirm", text, ...extra });
}

function engineCode(e: unknown): string | null {
  const ce = asCommandError(e);
  return ce?.kind === "engine" ? ce.code : null;
}

// ---------------------------------------------------------------- status & controls

function sessionActive(): boolean {
  return state.sessionState === "running" || state.sessionState === "loading";
}

function engineReady(): boolean {
  return state.bridge?.phase === "ready";
}

/** Auto-save waits for the engine's "idle" (or 2 s) so a final sent after Stop is included. */
const sessionEnd = new SessionEndSave(() => saveAtSessionEnd(), {
  set: (run, ms) => window.setTimeout(run, ms),
  clear: (handle) => window.clearTimeout(handle),
});

/**
 * The end-of-session auto-save. Right after 「清除整份紀錄」 it waits until the
 * clear can no longer be undone, so it never locks in the emptied log (T3).
 */
function saveAtSessionEnd(): void {
  if (!clearUndo.deferSave(runAutoSave)) runAutoSave();
  syncCloseGuard();
}

/** The session-end auto-save in progress, so closing the window can wait for it (item 4). */
let autoSaveRun: Promise<void> = Promise.resolve();

function runAutoSave(): void {
  autoSaveRun = autoSaveTranscript();
  syncCloseGuard();
}

/** How long quitting waits for the session-end auto-save before it goes anyway. */
const CLOSE_SAVE_WAIT_MS = 5000;

/**
 * Quitting: a session-end save waiting out the 10 s undo window of 「清除整份紀錄」
 * (or the 2 s for the last final) would be lost with the window. Nobody can press
 * 復原 once the window is gone, so the clear is kept and the save runs now. The
 * close guard (syncCloseGuard) is up while such a save waits, so the close
 * request comes here instead of quitting at once.
 */
async function finishAutoSaveBeforeClosing(): Promise<void> {
  sessionEnd.flush();
  clearUndo.keepClear();
  await Promise.race([autoSaveRun, new Promise((r) => window.setTimeout(r, CLOSE_SAVE_WAIT_MS))]);
}

/**
 * Every change of the session state goes through here, so the end of a
 * session (stop, engine error, engine restart) is noticed in one place.
 * `fromEngine`: the engine itself reported the state (or is gone), so no
 * subtitle of the ended session can still arrive.
 */
function setSessionState(next: EngineState, fromEngine: boolean): void {
  const wasActive = sessionActive();
  state.sessionState = next;
  if (wasActive && !sessionActive()) sessionEnd.ended(fromEngine);
  else if (fromEngine && !sessionActive()) sessionEnd.engineIdle();
  // A save waiting for the engine's idle: closing the window lets it run first (item 4).
  syncCloseGuard();
  if (!sessionActive()) {
    // A remote session that ended cannot be reconnecting any more, and its round trip is history.
    notices.removeByKey(NOTICE_KEYS.reconnect);
    state.reconnecting = false;
    state.rttMs = null;
    state.load = emptyLoad();
    // The 「跟不上？」 line belongs to the session that ended (hardware.md 效能告知 ④).
    overStreak.reset();
    el.loadHelp.hidden = true;
  }
  // The engine saved this session's speed (speed.json): the models page's labels can say 實測 now.
  if (wasActive && !sessionActive() && state.page === "models") void loadModels();
  state.metrics = metricsSessionState(state.metrics, next, state.sessionId);
  renderMetrics();
  // Some notices wait while subtitles run (lib/notices.ts barNotices).
  noticeBar.render();
}

/** 開始／停止 shows 「啟動中…」 or 「停止中…」 and keeps keyboard focus while busy (X-01, lib/busy-button.ts). */
const startBusy = busyButton(el.start, { onIdle: () => renderStatus() });

/** What 開始 can do now and why not (lib/start-readiness.ts). */
function currentStartReadiness(): StartReadiness {
  const c = computeSettings();
  return startReadiness({
    bridgePhase: state.bridge?.phase ?? null,
    sessionActive: sessionActive(),
    startFlowActive: startFlow.active,
    compute: c,
    // Another computer holds this one's GPU (compute-capacity.md 八): starting here would only fail.
    servingOther: startBlocked(state.serving, state.remote?.server ?? null),
    hostInfoCode: state.hostInfo.code,
    storageMoving: storageMoving(),
    storageUnavailable: storageUnavailable(),
  });
}

/** The line under 開始: why it waits and, where it can be fixed here, the button that fixes it (R4/R5/T12). */
function renderStartNote(readiness: StartReadiness): void {
  const view = startNoteView(readiness, computeSettings());
  el.startNote.hidden = view === null;
  setIfChanged(el.startNoteText, "textContent", view?.text ?? "");
  el.startNoteAction.hidden = view?.actionLabel == null;
  setIfChanged(el.startNoteAction, "textContent", view?.actionLabel ?? "");
  el.startNoteAction.dataset.action = readiness.action ?? "";
}

function runStartNoteAction(): void {
  switch (el.startNoteAction.dataset.action as StartNoteAction | "") {
    case "restart_engine":
      void restartEngine();
      break;
    case "open_remote_settings":
      void openRemoteSettings();
      break;
    case "pair":
      void startClientPairing();
      break;
    case "open_storage_settings":
      void openStorageSettings();
      break;
    case "":
      break;
  }
}

function renderStatus(): void {
  const view = describeStatus(state.bridge, state.sessionState, state.reconnecting);
  el.statusDot.dataset.tone = view.tone;
  el.statusLabel.textContent = view.label;
  const phase = state.bridge?.phase;
  const showDetail = phase === "failed" || phase === "restarting" || phase === "stopped";
  el.statusDetail.hidden = !(showDetail && state.bridge?.detail);
  el.statusDetail.textContent = showDetail ? (state.bridge?.detail ?? "") : "";
  // 重新啟動引擎 is the start note's button (lib/start-readiness.ts engine_failed): one in the rail, not two.

  const ready = engineReady();
  // While models are downloaded for a start, the start happens by itself.
  const waiting = startFlow.active;
  const readiness = currentStartReadiness();
  // aria-disabled, never disabled: a disabled button drops keyboard focus to <body> (X-01). While busy,
  // busyButton owns the text and aria-disabled; it calls renderStatus again when it lets go.
  if (!startBusy.busy) {
    setIfChanged(el.start, "textContent", sessionActive() ? t("start.stop") : t("start.start"));
    if (readiness.canPress) el.start.removeAttribute("aria-disabled");
    else el.start.setAttribute("aria-disabled", "true");
  }
  setIfChanged(el.start.dataset, "state", state.busy || waiting ? "busy" : sessionActive() ? "running" : "idle");
  renderStartNote(readiness);
  for (const button of el.modes) {
    const mode = button.dataset.mode as Mode;
    button.setAttribute("aria-checked", String(mode === state.mode));
    // aria-disabled, not disabled: the focused choice keeps focus when a session starts (lib/radio-group.ts).
    setRadioDisabled(button, sessionActive() || state.busy);
  }
  radioGroups.modes?.sync();
  el.device.disabled = sessionActive() || state.busy || !ready;
  renderComputeRail();
  renderSessionHealth();
  renderTranscriptEmpty();

  const info = state.bridge?.info;
  el.aboutEngine.textContent = info
    ? t(info.fake ? "about.engineVersionFake" : "about.engineVersion", { version: info.version })
    : t("about.engineOffline");
  el.aboutProtocol.textContent = info ? t("about.protocol", { protocol: info.protocol_version }) : "";
  el.openSettingsFolder.disabled = !engineReady();
}

// ---------------------------------------------------------------- status bar metrics

/** Warnings shown as notices; "no sound" is told in the transcript itself (renderNoAudio). */
const METRICS_NOTICES: Readonly<Record<Exclude<MetricsWarning, "no_audio">, { key: string; text: StringKey }>> = {
  backlog: { key: "metrics-backlog", text: "metrics.backlog" },
  bgm: { key: "metrics-bgm", text: "metrics.bgm" },
};
/**
 * Warnings whose notice was shown for the current occurrence, so one the user
 * closed is not added again every second.
 */
const shownMetricsWarnings = new Set<MetricsWarning>();
let noAudioTimer: number | undefined;

function onMetrics(ev: MetricsEvent): void {
  state.metrics = applyMetrics(state.metrics, ev, Date.now());
  if (ev.session_id === null || ev.session_id === state.sessionId) {
    state.rttMs = ev.rtt_ms ?? null;
    state.load = applyLoad(state.load, ev);
    renderComputeRail();
    renderLoadHelp();
  }
  renderMetrics();
}

/**
 * Meter, median latency and the two warnings (lib/metrics.ts). The no-audio
 * hint is re-checked by a timer too: metrics may stop arriving.
 */
function renderMetrics(): void {
  const now = Date.now();
  const view = metricsView(state.metrics, now);
  el.metrics.hidden = !view.visible;
  const level = view.level ?? 0;
  // Called every second while a session runs: write only what changed (see setIfChanged).
  setIfChanged(el.levelFill.style, "transform", meterTransform(view.level));
  setIfChanged(el.levelMeter.dataset, "quiet", String(view.level === null || level === 0));
  setAttributeIfChanged(el.levelMeter, "aria-valuenow", String(Math.round(view.levelDbfs ?? -120)));
  setAttributeIfChanged(
    el.levelMeter,
    "aria-valuetext",
    view.levelDbfs === null ? t("metrics.levelUnknown") : t("metrics.levelValue", { db: Math.round(view.levelDbfs) }),
  );
  setIfChanged(el.levelMeter, "title", t("metrics.levelLabel"));
  setIfChanged(
    el.latency,
    "textContent",
    view.latencyMs === null ? t("metrics.latencyUnknown") : t("metrics.latency", { seconds: (view.latencyMs / 1000).toFixed(1) }),
  );
  setIfChanged(el.latency, "title", t("metrics.latencyHelp"));

  for (const warning of ["backlog", "bgm"] as const) {
    const { key, text } = METRICS_NOTICES[warning];
    const show = view.warnings.includes(warning);
    if (!show) {
      notices.removeByKey(key);
      shownMetricsWarnings.delete(warning);
      continue;
    }
    if (shownMetricsWarnings.has(warning)) continue;
    shownMetricsWarnings.add(warning);
    // A confirmation that waits to be read: it asks for a change, and it is shown while subtitles run.
    notices.add({
      kind: "confirm",
      key,
      autoDismiss: false,
      text: msg(text),
      actions: warning === "backlog" ? [{ id: "models", label: msg("metrics.openModels"), run: () => void showPage("models") }] : [],
      onClose: () => {
        state.metrics = dismissMetricsWarning(state.metrics, warning);
      },
    });
  }
  renderNoAudio(view.warnings.includes("no_audio") && !state.reconnecting);
  renderSessionHealth();

  window.clearTimeout(noAudioTimer);
  const due = noAudioDueAt(state.metrics, now);
  if (due !== null) noAudioTimer = window.setTimeout(renderMetrics, due - now + 50);
  renderLoad();
}

// ---------------------------------------------------------------- subtitles that stopped, no sound

/** The subtitle window's status line as last sent, so it is sent only when it changes. */
let sentOverlayStatus: OverlayStatus | null = null;
/** Counts overlay_set_status calls: only the newest answer may update `state.overlay`. */
let overlayStatusRequests = 0;

/**
 * The subtitle window's one-line status (loading, stopped, cannot keep up;
 * lib/session-health.ts), pushed through Rust because only this window sees
 * the engine's metrics.
 */
function renderSessionHealth(): void {
  const status = overlayStatus({
    sessionState: state.sessionState,
    interrupted: state.interrupted,
    behind: state.sessionState === "running" && state.metrics.backlogHigh,
  });
  if (status === sentOverlayStatus) return;
  sentOverlayStatus = status;
  void pushOverlayStatus(status);
}

async function pushOverlayStatus(status: OverlayStatus): Promise<void> {
  const request = ++overlayStatusRequests;
  try {
    const snapshot = await api.overlaySetStatus(status);
    if (request === overlayStatusRequests) state.overlay = snapshot;
  } catch (e) {
    // Only the subtitle window's status line is lost; a notice for it would repeat with every change.
    console.error("overlay_set_status failed:", describeError(e), e);
    recentLog.push("error", `overlay_set_status(${status}) failed: ${describeError(e)}`);
    // Sent again by the next render (metrics arrive every second while subtitles run).
    if (request === overlayStatusRequests) sentOverlayStatus = null;
  }
}

/**
 * Subtitles stopped without the user pressing 停止 (lib/session-health.ts): the
 * transcript gets a 「— 字幕中斷 —」 row and the subtitle window says so; when
 * the engine restarted itself (T4), an error notice offers 開始.
 */
function markInterrupted(restarted: boolean): void {
  state.interrupted = true;
  if (restarted) notices.add(engineInterruptedNotice(() => void startAgain()));
  renderTranscript();
  renderSessionHealth();
}

/** A new session starts: the previous interruption is history. */
function forgetInterruption(): void {
  notices.removeByKey(NOTICE_KEYS.engineInterrupted);
  if (!state.interrupted) return;
  state.interrupted = false;
  renderTranscript();
  renderSessionHealth();
}

/** 「開始」 in the T4 notice: starts when it can, otherwise shows 開始 and the line saying why it waits. */
async function startAgain(): Promise<void> {
  if (sessionActive() || isAriaDisabled(el.start)) {
    el.start.focus();
    return;
  }
  await toggleSession();
}

/** 「沒有聽到聲音」 in the transcript (lib/metrics.ts no_audio); it goes away by itself once there is sound. */
function renderNoAudio(show: boolean): void {
  // 即時口譯 listens to a microphone: 「確認影片正在播放」 would be the wrong advice there (N4).
  setIfChanged(el.noAudioBody, "textContent", t(state.mode === "interpret" ? "noAudio.bodyMic" : "noAudio.body"));
  if (el.noAudio.hidden === !show) return;
  el.noAudio.hidden = !show;
  // 「正在聆聽…」 gives way to 「沒有聽到聲音」 instead of saying the opposite next to it.
  renderTranscriptEmpty();
}

/**
 * 「換聲音來源」: the source is read when a session starts, so a running one
 * (silent anyway) is stopped first; then the menu has focus.
 */
async function changeSoundSource(): Promise<void> {
  if (sessionActive()) await toggleSession();
  if (!el.device.disabled) el.device.focus();
}

function renderModeNotes(): void {
  const s = state.settings ?? DEFAULT_SETTINGS;
  if (el.modeNotes.media) el.modeNotes.media.textContent = modeNoteText("media", s);
  if (el.modeNotes.interpret) el.modeNotes.interpret.textContent = modeNoteText("interpret", s);
  // The checklist's language row says the same.
  renderTranscriptEmpty();
}

/** Hands-free devices already pointed out in this run (lib/rail.ts pendingHandsFreeReminder). */
const remindedHandsFree = new Set<string>();

function renderDevices(): void {
  const selected = state.mode === "media" ? state.settings?.media_device_id : state.settings?.interpret_device_id;
  // X-13: the default entry carries the device's own name; 「使用系統預設的裝置」 moved to the hint.
  const view = deviceMenuView(state.mode, state.devices, selected, PLATFORM);
  const options = [
    h("option", { value: "" }, view.defaultLabel),
    ...view.options.map((o) => h("option", { value: o.id }, o.label)),
  ];
  replace(el.device, ...options);
  const known = view.options.some((o) => o.id === selected);
  el.device.value = selected && known ? selected : "";
  el.deviceHint.textContent = view.hint;
  // The 171 px menu cuts long names off: the whole name on hover.
  el.device.title = deviceName();
  remindHandsFree(selected);
}

/**
 * A Bluetooth headset's hands-free endpoint or microphone keeps the headset in
 * call quality for as long as it is open: say once what to do about it, the
 * first time the mode would use it. The menu's warning and hint stay; this
 * notice is the one that is seen. A reminder about a device no longer in use
 * (another source chosen, the system default changed, the other mode) is
 * taken down: its advice no longer applies.
 */
function remindHandsFree(selected: string | null | undefined): void {
  const inUse = pendingHandsFreeReminder(state.mode, state.devices, selected, new Set());
  for (const id of remindedHandsFree) {
    if (id !== inUse) notices.removeByKey(handsFreeNoticeKey(id));
  }
  const id = pendingHandsFreeReminder(state.mode, state.devices, selected, remindedHandsFree);
  const device = state.devices.find((d) => d.id === id);
  if (!device) return;
  remindedHandsFree.add(device.id);
  // The list of the moment: the advice names the stereo endpoint it had, in whatever language is current when drawn.
  const devices = state.devices;
  const chosen = device.id === selected;
  notices.add({
    kind: "confirm",
    key: handsFreeNoticeKey(device.id),
    autoDismiss: false,
    text: { lazy: () => handsFreeAdvice(devices, device, PLATFORM, chosen) },
  });
}

/** The sound source the menu shows (its option text). */
function deviceName(): string {
  return el.device.selectedOptions[0]?.textContent ?? "";
}

async function setMode(mode: Mode): Promise<void> {
  if (mode === state.mode || sessionActive()) return;
  state.mode = mode;
  renderStatus();
  renderDevices();
  renderSpeakerSelect();
  // The language section shows the languages of the selected mode.
  if (state.langForm) state.langForm = { ...state.langForm, mode };
  renderLanguages();
  scheduleLanguagePreview(0);
  const deviceId = mode === "media" ? state.settings?.media_device_id : state.settings?.interpret_device_id;
  try {
    const { settings, revision } = await api.settingsSet(devicePatch(mode, deviceId ?? null));
    adoptSettings(settings, revision);
  } catch (e) {
    reportError("error.saveMode", e);
  }
}

async function setDevice(deviceId: string | null): Promise<void> {
  try {
    const { settings, revision } = await api.settingsSet(devicePatch(state.mode, deviceId));
    adoptSettings(settings, revision);
    renderDevices();
  } catch (e) {
    reportError("error.saveDevice", e);
  }
}

async function toggleSession(): Promise<void> {
  if (state.busy) return;
  let stopping = sessionActive();
  if (!stopping) {
    // Before 啟動中… and before any download: a combination with a model measured too slow here asks
    // first (hardware.md 效能告知 ③); a model never run here has no measurement and asks nothing.
    if (!(await confirmSlowStart())) return;
    // The question waited for an answer: a session may have started meanwhile (a shortcut, a notice's
    // 開始). The answer was 「開始」, so a running session is left alone, never stopped.
    stopping = sessionActive();
    if (stopping) return;
  }
  if (state.busy) return;
  state.busy = true;
  startBusy.start(t(stopping ? "start.stopping" : "start.starting"));
  renderStatus();
  try {
    if (stopping) {
      await api.sessionStop();
      setSessionState("idle", false);
    } else {
      startFlow.reset();
      // Chosen speech models that are not downloaded yet (or still downloading):
      // fetch them first, then start by itself. Translation models are checked by
      // the engine (only it knows whether the server is Ollama) and reported as
      // translation_model_missing, which lands in the same flow.
      const missing = asrStartItems();
      if (missing.length) {
        startFlow.begin(missing);
        return;
      }
      await startSession();
    }
  } catch (e) {
    if (stopping) reportError("error.stop", e);
    else reportStartError(e);
  } finally {
    state.busy = false;
    // Re-renders through onIdle once the spinner has had its minimum time.
    startBusy.stop();
    renderStatus();
  }
}

/**
 * A failed `session.start`. `session_active` while this computer serves another
 * one (remote compute) is not "already running here": say who holds it.
 */
function reportStartError(e: unknown): void {
  const code = engineCode(e);
  // A permission the OS refused: the same sentence and 「打開系統設定」 as when the session reports it.
  if (code === "screen_recording_permission_denied" || code === "microphone_permission_denied") {
    notifyStatusError(code, null);
    return;
  }
  if (code === "session_active" && state.remote?.server.peers.length) {
    notices.add({
      kind: "error",
      text: msg("remote.busyServing"),
      actions: [{ id: "serve-settings", label: msg("compute.openServeSettings"), run: () => void openServeSettings() }],
    });
    return;
  }
  reportError("error.start", e);
}

// ---------------------------------------------------------------- stream info (G5)

/** Saves the stream info this long after the last keystroke. */
const SESSION_INFO_SAVE_MS = 800;
let sessionInfoTimer: number | undefined;
/** The text box differs from the saved settings. */
let sessionInfoDirty = false;

/** Shows the saved stream info, unless the user is typing in the box. */
function fillSessionInfo(settings: Settings): void {
  if (sessionInfoDirty) return;
  el.sessionInfo.value = settings.translation.session_info;
  // Open the block when there is something in it, so it is not forgotten between streams.
  if (settings.translation.session_info !== "") el.sessionInfoBlock.open = true;
  renderSessionInfoPreview();
}

/** The closed 「本場資訊」 heading says what is in it: 「未填」 or its first words (R15). */
function renderSessionInfoPreview(): void {
  setIfChanged(el.sessionInfoPreview, "textContent", sessionInfoPreview(el.sessionInfo.value));
}

function onSessionInfoInput(): void {
  renderSessionInfoPreview();
  sessionInfoDirty = true;
  // Closing within the 800 ms would lose the text: quitting saves it first (lib/close-guard.ts).
  syncCloseGuard();
  el.sessionInfoStatus.textContent = "";
  window.clearTimeout(sessionInfoTimer);
  sessionInfoTimer = window.setTimeout(() => void saveSessionInfo(), SESSION_INFO_SAVE_MS);
}

/**
 * Saves the box now if it has unsaved text (also before a session starts, so it
 * takes effect, and before quitting). A failure is reported and the text stays
 * unsaved (`sessionInfoDirty`), so quitting lists it.
 */
async function saveSessionInfo(): Promise<void> {
  window.clearTimeout(sessionInfoTimer);
  if (!sessionInfoDirty || !engineReady()) return;
  const value = el.sessionInfo.value;
  try {
    const { settings, revision } = await api.settingsSet({ translation: { session_info: value } });
    adoptSettings(settings, revision);
    // Typed more while saving: keep the newer text and save again later.
    if (el.sessionInfo.value === value) sessionInfoDirty = false;
    syncCloseGuard();
    el.sessionInfoStatus.textContent = sessionActive() ? t("rail.sessionInfoSavedNext") : t("rail.sessionInfoSaved");
  } catch (e) {
    reportError("error.saveSessionInfo", e);
  }
}

/** `session.start` with the current mode and device; resets the transcript. */
async function startSession(): Promise<void> {
  await saveSessionInfo();
  const deviceId = el.device.value === "" ? null : el.device.value;
  // A previous session still waiting for its last final is saved before its log is reset; a clear that
  // could still be undone is kept (its auto-save, if it waited, runs now with what is left).
  sessionEnd.flush();
  clearUndo.keepClear();
  await runSessionStart({
    request: () => api.sessionStart(state.mode, deviceId),
    seen: statusSeen,
    adopt: (sessionId, loading) => {
      state.sessionId = sessionId;
      // Subtitles of this session may have arrived before the reply (lib/session-start.ts): keep them.
      if (state.subtitles.sessionId !== sessionId) state.subtitles = emptySubtitles(sessionId);
      if (state.exportLog.sessionId !== sessionId) state.exportLog = emptySubtitles(sessionId);
      state.sessionStartedAt = new Date();
      state.sessionMode = state.mode;
      forgetInterruption();
      // Speaker labels are numbered afresh each session, so last session's names would be wrong.
      if (state.speakerNames.length) void setSpeakerNames([]);
      // Only when the engine has not reported this session yet: its `running` may already be here.
      if (loading) setSessionState("loading", false);
    },
  });
  renderStatus();
  renderTranscript();
  if (state.overlay && !state.overlay.visible) {
    await setOverlayVisible(true);
  }
}

/** The chosen ASR models the latest model list says are not downloaded. */
function asrStartItems(): StartItemRequest[] {
  // Remote compute: the compute host has (or downloads) its own models; nothing is fetched here.
  if (!state.settings || !state.models || !needsLocalModels(state.settings.compute)) return [];
  return missingModels(state.settings.asr, state.models.asr).map((m) => ({
    kind: "asr",
    model: m.id,
    sizeBytes: m.size_bytes,
  }));
}

// ---------------------------------------------------------------- downloads before starting

const startFlow = new StartDownloads({
  downloadAsr: (model) => api.modelsDownload(model),
  pullTranslation: (model) => api.modelsPullTranslation(model),
  start: async () => {
    // Reported here; the flow only needs to know the round is over.
    try {
      await startSession();
    } catch (e) {
      reportStartError(e);
    }
    renderStatus();
  },
  errorCode: engineCode,
  describe: describeError,
  onChange: () => {
    renderStartDownloads();
    renderStatus();
    renderTranslationGuide();
    renderTranscriptEmpty();
  },
});

/** Approximate size of a translation preset (weights), for the progress before Ollama reports one. */
function translationSize(model: string): number | null {
  const gb = state.models?.translation.models.find((m) => m.name === model)?.approx_vram_gb;
  return gb === undefined || gb === null ? null : Math.round(gb * 1e9);
}

function renderStartDownloads(): void {
  const view = startDownloadsView(startFlow.state, state.settings?.translation.base_url ?? "");
  el.startDownloads.hidden = view === null;
  if (!view) return;
  el.startDownloads.dataset.tone = view.tone;
  replace(
    el.startDownloadsItems,
    ...view.items.map((item) =>
      h(
        "li",
        { "data-tone": item.tone },
        h("span", { class: "model-id" }, item.label),
        item.percent === null ? h("span") : h("progress", { max: 100, value: item.percent, "aria-label": item.label }),
        h("span", {}, item.text),
      ),
    ),
  );
  el.startDownloadsMessage.textContent = view.message;
  el.startDownloadsRetry.hidden = !view.canRetry;
  setIfChanged(el.startDownloadsRetry, "textContent", view.retryLabel);
  el.startDownloadsRetry.disabled = !engineReady();
  el.startDownloadsCancel.hidden = !view.canCancel;
}

// ---------------------------------------------------------------- transcript

const lineElements = new Map<number, HTMLLIElement>();
/** 「— 字幕中斷 —」 after the last line of a session that stopped without the user (T4). */
const transcriptBreak = h("li", { class: "utt-break" });

function showsTranslation(): boolean {
  return state.settings?.translation.enabled ?? true;
}

// Called for every row on every subtitle event (several per second): only values that
// changed are written, or each redraw would replace hundreds of text nodes (renderer memory
// grew ~8 MiB/min in the v0.2.0 GUI soak).
function updateLineElement(li: HTMLLIElement, line: SubtitleLine): void {
  const shown = lineDisplay(line, showsTranslation());
  li.classList.toggle("is-partial", !line.isFinal);
  li.classList.toggle("is-original-only", shown.originalOnly);
  const [time, lang, text] = li.children as unknown as [HTMLElement, HTMLElement, HTMLElement];
  setIfChanged(time, "textContent", formatTimecode(line.startSample));
  setIfChanged(lang, "textContent", languageShort(line.sourceLanguage));
  setIfChanged(
    lang,
    "title",
    t("transcript.langTitle", {
      source: languageName(line.sourceLanguage),
      target: languageName(line.targetLanguage),
    }),
  );
  const [voice, orig, tr, partial] = text.children as unknown as [HTMLButtonElement, HTMLElement, HTMLElement, HTMLElement];
  // X-15: the yellow edge and the grey tail are not read out; this is.
  setIfChanged(partial, "textContent", line.isFinal ? "" : t("transcript.partial"));
  // Media mode speaker labels (speaker-labels.md): on every row, like the interpret chip; click to rename.
  const voiceText = line.voice === null ? "" : speakerName(line.voice);
  voice.hidden = line.voice === null;
  setIfChanged(voice, "textContent", voiceText);
  const voiceKey = line.voice === null ? "" : String(line.voice);
  if ((voice.dataset.voice ?? "") !== voiceKey) voice.dataset.voice = voiceKey;
  const voiceClass = line.voice === null ? "utt-voice" : `utt-voice c${voiceColor(voiceText)}`;
  setIfChanged(voice, "className", voiceClass);
  setIfChanged(voice, "title", t("speaker.rename"));
  // Settled prefix at normal emphasis, the tail that may still change faded (F2).
  const [stable, unstable] = orig.children as unknown as [HTMLElement, HTMLElement];
  if (shown.originalRuby) {
    // Furigana: rebuilt only when the words, readings or the cut changed (same reason as setIfChanged).
    const key = rubyKey(shown.originalRuby);
    if (stable.dataset.ruby !== key) {
      replace(stable, ...segmentNodes(shown.originalRuby.stable));
      replace(unstable, ...segmentNodes(shown.originalRuby.unstable));
      stable.dataset.ruby = key;
    }
  } else {
    if (stable.dataset.ruby !== undefined) {
      // Was drawn with furigana: textContent below replaces the <ruby> children.
      delete stable.dataset.ruby;
      stable.textContent = null;
      unstable.textContent = null;
    }
    setIfChanged(stable, "textContent", shown.originalParts.stable);
    setIfChanged(unstable, "textContent", shown.originalParts.unstable);
  }
  setIfChanged(orig, "lang", htmlLang(line.sourceLanguage));
  // Interpret mode: who said it (G3). Every row is labelled: the log is scanned, not read in one go.
  const who = line.speaker ? t(line.speaker === "self" ? "speaker.self" : "speaker.partner") : "";
  if ((orig.dataset.who ?? "") !== who) {
    if (who) orig.dataset.who = who;
    else delete orig.dataset.who;
  }
  li.classList.toggle("is-self", line.speaker === "self");
  li.classList.toggle("is-partner", line.speaker === "partner");
  // Settled prefix of the translation and its tail that may still change (G1).
  const [trStable, trUnstable] = tr.children as unknown as [HTMLElement, HTMLElement];
  setIfChanged(trStable, "textContent", shown.translationParts.stable);
  setIfChanged(trUnstable, "textContent", shown.translationParts.unstable);
  tr.classList.toggle("is-empty", shown.translation === "");
  setIfChanged(tr, "lang", htmlLang(line.targetLanguage));
  // Shown by CSS when the translation is empty (not translated yet, or failed).
  const empty = line.isFinal ? t("transcript.noTranslation") : t("transcript.translating");
  if (tr.dataset.empty !== empty) tr.dataset.empty = empty;
}

function newLineElement(): HTMLLIElement {
  return h(
    "li",
    { class: "utt" },
    h("span", { class: "utt-time" }),
    h("span", { class: "utt-lang" }),
    // dir="auto": Arabic runs right to left, line by line.
    // The two spans carry no dir of their own: the paragraph's direction orders them.
    h(
      "div",
      { class: "utt-text" },
      h("button", { type: "button", class: "utt-voice", hidden: true }),
      h("p", { class: "utt-orig", dir: "auto" }, h("span", { class: "utt-stable" }), h("span", { class: "utt-unstable" })),
      h("p", { class: "utt-tr", dir: "auto" }, h("span", { class: "utt-stable" }), h("span", { class: "utt-unstable" })),
      h("span", { class: "visually-hidden" }),
    ),
  );
}

/** Rows that arrived while the user read further up (T8, lib/transcript-view.ts). */
const newLines = new NewLinesTracker();

/** The log follows new rows: the user is at the bottom (or was, when they left the page). */
function followingTranscript(): boolean {
  if (state.page !== "transcript") return pageScroll.transcript === undefined || pageScroll.transcript === "bottom";
  return nearBottom(el.content);
}

function renderTranscript(): void {
  const following = followingTranscript();
  const keep = new Set<number>();
  let previous: HTMLLIElement | null = null;
  for (const line of state.subtitles.lines) {
    keep.add(line.utteranceId);
    let li = lineElements.get(line.utteranceId);
    if (!li) {
      li = newLineElement();
      // Lets a selection find its line again (G4 "add to glossary").
      li.dataset.id = String(line.utteranceId);
      lineElements.set(line.utteranceId, li);
    }
    updateLineElement(li, line);
    const expectedNext: ChildNode | null = previous ? previous.nextSibling : el.transcript.firstChild;
    if (expectedNext !== li) el.transcript.insertBefore(li, expectedNext);
    previous = li;
  }
  for (const [id, li] of lineElements) {
    if (!keep.has(id)) {
      // An open rename box goes with the row it sits in: keep what was typed and park the box.
      if (li.contains(el.voiceRename)) parkVoiceRename();
      li.remove();
      lineElements.delete(id);
    }
  }
  // T4: subtitles stopped without the user; the row stays at the end until the next session.
  if (state.interrupted && state.subtitles.lines.length > 0) {
    setIfChanged(transcriptBreak, "textContent", t("transcript.break"));
    if (el.transcript.lastElementChild !== transcriptBreak) el.transcript.appendChild(transcriptBreak);
  } else transcriptBreak.remove();
  // T20: each row's language tag only when the log mixes languages.
  el.transcript.classList.toggle("one-language", !showsLanguageTags(state.subtitles.lines));
  // Once there are rows the sticky header drops its explanation, leaving more room for them (T8).
  setIfChanged(el.transcriptPage.dataset, "hasLines", String(state.subtitles.lines.length > 0));
  renderTranscriptEmpty();
  if (following && state.page === "transcript") el.content.scrollTop = el.content.scrollHeight;
  newLines.update(
    state.subtitles.lines.map((l) => l.utteranceId),
    following,
  );
  renderNewLines();
  el.clear.disabled = state.subtitles.lines.length === 0 && state.exportLog.lines.length === 0;
  renderExport();
}

/** 「↓ 有 N 句新字幕」 while the user reads further up (T8). */
function renderNewLines(): void {
  const count = newLines.unseen;
  el.newLines.hidden = count === 0;
  if (count > 0) setIfChanged(el.newLines, "textContent", tp("transcript.newLines", count));
}

function jumpToNewest(): void {
  // The button hides itself: keep the keyboard on the page (the sticky heading) instead of <body>.
  if (document.activeElement === el.newLines) el.transcriptHeading.focus({ preventScroll: true });
  el.content.scrollTop = el.content.scrollHeight;
  newLines.caughtUp();
  renderNewLines();
}

/**
 * What the transcript area says without subtitles (T2, PLAN 修訂・新增): loading,
 * listening, or before a session the ready-to-start checklist. In the serve
 * role the 運算主機 panel takes its place; 「沒有聽到聲音」 replaces the
 * listening line rather than repeating it.
 */
function renderTranscriptEmpty(): void {
  const serving = computeRole(computeSettings()) === "serve";
  const show = !serving && state.subtitles.lines.length === 0 && el.noAudio.hidden;
  el.transcriptEmpty.hidden = !show;
  if (!show) return;
  const loading = state.sessionState === "loading";
  const running = state.sessionState === "running";
  renderLoadingProgress(loading);
  if (loading || running) {
    // N5: the compute host is gone: 「正在聆聽」 would not be true.
    const title = loading ? loadingText(state.loadProgress) : state.reconnecting ? t("remote.reconnecting") : t("ready.listening");
    setIfChanged(el.emptyTitle, "textContent", title);
    setIfChanged(el.emptyBody, "textContent", t(running ? "ready.listeningBody" : "ready.loadingBody"));
    el.emptyBody.hidden = running && state.reconnecting;
    el.readyList.hidden = true;
    el.readyFirstRun.hidden = true;
    return;
  }
  setIfChanged(el.emptyTitle, "textContent", t("ready.title"));
  el.emptyBody.hidden = true;
  el.readyList.hidden = false;
  renderReadyChecklist();
  renderFirstRunSummary();
}

/**
 * The bar under 「正在載入模型（1/2：即時字幕模型）…」 (T2): moving with each finished
 * step; without a step yet it has no value (the browser shows it as working).
 */
function renderLoadingProgress(loading: boolean): void {
  el.emptyProgress.hidden = !loading;
  if (!loading) return;
  const p = state.loadProgress;
  if (p) {
    el.emptyProgress.max = p.total;
    el.emptyProgress.value = p.done;
  } else {
    el.emptyProgress.removeAttribute("value");
  }
}

/** The checklist rows as last drawn, so a redraw with the same rows keeps the buttons (and focus). */
let drawnChecklist = "";

function renderReadyChecklist(): void {
  if (el.readyList.hidden) return;
  const rows = readyChecklist({
    mode: state.mode,
    settings: state.settings,
    asrModels: state.models?.asr ?? null,
    translationModels: state.models?.translation.models ?? null,
    downloads: state.downloads,
    server: state.models?.translation.server ?? state.hardware?.hardware.translation_server ?? null,
    serverUnreachable: currentGuide() !== null,
    hostInfoCode: state.hostInfo.code,
    readiness: currentStartReadiness(),
  });
  const signature = JSON.stringify([getLocale(), engineReady(), rows]);
  if (signature === drawnChecklist) return;
  drawnChecklist = signature;
  // A redraw (a download's progress, the row turning busy) replaces the buttons: the keyboard stays with the
  // same button when it is still there, otherwise on the checklist's title, never on <body>.
  const focused = document.activeElement;
  const had = focused instanceof HTMLElement && el.readyList.contains(focused) ? focused.dataset.action : undefined;
  const hadRow = had ? focused?.closest<HTMLElement>("li")?.dataset.id : undefined;
  replace(el.readyList, ...rows.map(checklistRow));
  if (had === undefined) return;
  const again = el.readyList.querySelector<HTMLButtonElement>(`li[data-id="${hadRow}"] button[data-action="${had}"]`);
  if (again && !again.disabled) again.focus();
  else el.emptyTitle.focus();
}

const CHECKLIST_MARK: Readonly<Record<ChecklistRow["state"], string>> = {
  done: "✓",
  todo: "→",
  busy: "…",
  error: "✗",
  off: "–",
};

/** The marks are aria-hidden: each row says its state in words for screen readers. */
const CHECKLIST_STATE: Readonly<Record<ChecklistRow["state"], StringKey>> = {
  done: "ready.state.done",
  todo: "ready.state.todo",
  busy: "ready.state.busy",
  error: "ready.state.error",
  off: "ready.state.off",
};

const CHECKLIST_LABEL: Readonly<Record<ChecklistAction, StringKey>> = {
  change_languages: "ready.changeLanguages",
  download_models: "ready.download",
  use_local: "remote.useLocal",
  refresh_host: "host.refresh",
  install_ollama: "guide.install",
  original_only: "guide.originalOnly",
  start: "start.start",
  restart_engine: "engine.restart",
  open_remote_settings: "compute.goSettings",
  pair: "start.action.pair",
  open_storage_settings: "storage.goSettings",
};

function checklistRow(row: ChecklistRow): HTMLLIElement {
  const buttons = row.actions.map((action) => {
    const label = action === "download_models" && row.state === "error" ? t("common.redownload") : t(CHECKLIST_LABEL[action]);
    const button = h(
      "button",
      { type: "button", class: action === "start" ? "primary" : "ghost", "data-action": action },
      label,
    );
    // 開始 explains itself when it cannot start (startAgain); the others need the engine.
    if (action !== "start" && action !== "restart_engine") button.disabled = !engineReady();
    button.addEventListener("click", () => runChecklistAction(action));
    return button;
  });
  return h(
    "li",
    { "data-id": row.id, "data-state": row.state },
    h("span", { class: "ready-mark", "aria-hidden": "true" }, CHECKLIST_MARK[row.state]),
    h(
      "div",
      { class: "ready-body" },
      h("span", { class: "ready-text" }, h("span", { class: "visually-hidden" }, `${t(CHECKLIST_STATE[row.state])}: `), row.text),
      row.detail ? h("span", { class: "ready-detail" }, row.detail) : null,
      buttons.length ? h("div", { class: "ready-actions" }, ...buttons) : null,
    ),
  );
}

function runChecklistAction(action: ChecklistAction): void {
  switch (action) {
    case "change_languages":
      void openLanguageSettings();
      break;
    case "download_models":
      downloadMissingModels();
      break;
    case "use_local":
      void setComputeRole("local");
      break;
    case "refresh_host":
      void refreshHostInfo();
      break;
    case "install_ollama":
      void openOllamaDownload();
      break;
    case "original_only":
      void changeShowTranslation(false);
      break;
    case "start":
      void startAgain();
      break;
    case "restart_engine":
      void restartEngine();
      break;
    case "open_remote_settings":
      void openRemoteSettings();
      break;
    case "pair":
      void startClientPairing();
      break;
    case "open_storage_settings":
      void openStorageSettings();
      break;
  }
}

/** What the first run chose, under the checklist instead of a notice on top of it (PLAN 修訂). */
function renderFirstRunSummary(): void {
  const summary = state.firstRunSummary;
  el.readyFirstRun.hidden = summary === null;
  if (!summary) return;
  const text = resolveText(summary);
  if (el.readyFirstRun.dataset.text === `${getLocale()}|${text}`) return;
  el.readyFirstRun.dataset.text = `${getLocale()}|${text}`;
  const review = h("button", { type: "button", class: "link-button" }, t("firstRun.review"));
  review.addEventListener("click", () => void showPage("models"));
  replace(el.readyFirstRun, text, review);
}

/** 「更改語言」: the settings page's language section. */
async function openLanguageSettings(): Promise<void> {
  await showPage("settings");
  revealInPage(el.languagesForm);
  el.langSelects.source.focus({ preventScroll: true });
}

/**
 * Brings a section into view: opens every collapsed <details> around it
 * first (the settings page folds some sections), then scrolls it to the top.
 */
function revealInPage(target: HTMLElement): void {
  for (let d = target.closest("details"); d; d = d.parentElement?.closest("details") ?? null) d.open = true;
  target.scrollIntoView({ block: "start" });
}

// ---------------------------------------------------------------- 清除整份紀錄 (T3)

/** Undo of the last 「清除整份紀錄」 (lib/transcript-clear.ts). */
const clearUndo = new ClearUndo(
  {
    set: (run, ms) => window.setTimeout(run, ms),
    clear: (handle) => window.clearTimeout(handle),
  },
  () => renderCleared(),
);

function clearTranscript(): void {
  if (state.subtitles.lines.length === 0 && state.exportLog.lines.length === 0) return;
  clearUndo.start({ subtitles: state.subtitles, exportLog: state.exportLog });
  state.subtitles = emptySubtitles(state.subtitles.sessionId);
  // Export follows the log: what was cleared is not exported (or auto-saved) later, unless it is undone.
  state.exportLog = emptySubtitles(state.exportLog.sessionId);
  renderTranscript();
  // The button may now be unavailable: the keyboard goes to 復原.
  el.transcriptUndo.focus();
}

/** 「復原」: the cleared lines come back, merged with any that arrived since. */
function undoClear(): void {
  const cleared = clearUndo.undo();
  if (!cleared) return;
  state.subtitles = mergeLogs(cleared.subtitles, state.subtitles, TRANSCRIPT_MAX_LINES);
  state.exportLog = mergeLogs(cleared.exportLog, state.exportLog, EXPORT_MAX_LINES);
  renderTranscript();
  el.clear.focus();
  // A session that ended meanwhile saves the restored log now.
  clearUndo.runDeferredSave();
}

function renderCleared(): void {
  // Read before hiding: the browser may move focus away from a hidden button at any point after.
  const hadFocus = document.activeElement === el.transcriptUndo;
  el.transcriptCleared.hidden = !clearUndo.pending;
  if (clearUndo.pending) {
    setIfChanged(el.transcriptClearedText, "textContent", tp("ready.cleared", clearUndo.clearedLines));
  } else if (hadFocus) {
    // The window ran out under the keyboard: keep it on the page.
    el.transcriptHeading.focus();
  }
}

// ---------------------------------------------------------------- transcript export

function exportFormatButtons(): HTMLButtonElement[] {
  return Array.from(el.exportFormats.querySelectorAll<HTMLButtonElement>("button[data-format]"));
}

function renderExport(): void {
  if (exportFormatButtons().length === 0) {
    // Format names are file types, not interface text.
    replace(
      el.exportFormats,
      ...EXPORT_FORMATS.map((format) => h("button", { type: "button", class: "ghost", "data-format": format }, format.toUpperCase())),
    );
    for (const button of exportFormatButtons()) {
      button.addEventListener("click", () => void exportAs(button.dataset.format as ExportFormat));
    }
  }
  const any = hasExportableLines(state.exportLog.lines);
  for (const button of exportFormatButtons()) button.disabled = !any;
  // Runs on every subtitle event (renderTranscript).
  setIfChanged(el.exportHelp, "textContent", any ? t("export.help") : t("export.empty"));
}

function exportContent(): ExportContent {
  const v = el.exportContent.value;
  return (EXPORT_CONTENTS as readonly string[]).includes(v) ? (v as ExportContent) : "both";
}

/** What one export writes: taken at once, so a new session starting mid-save cannot mix in. */
interface TranscriptSnapshot {
  lines: readonly SubtitleLine[];
  startedAt: Date;
  mode: Mode;
  speakerNames: readonly string[];
}

function transcriptSnapshot(): TranscriptSnapshot {
  return {
    lines: state.exportLog.lines,
    startedAt: state.sessionStartedAt ?? new Date(),
    mode: state.sessionMode,
    speakerNames: [...state.speakerNames],
  };
}

/** Writes one format through Rust; resolves to the saved path. */
async function saveTranscript(snap: TranscriptSnapshot, format: ExportFormat, content: ExportContent): Promise<string> {
  const name = transcriptFileName(snap.startedAt, snap.mode, format);
  // Who said each line: "You"/"Them" in interpret sessions (G3), the speaker labels in media sessions.
  const nameOf: LineNamer =
    snap.mode === "interpret"
      ? interpretNamer({ self: t("speaker.self"), partner: t("speaker.partner") })
      : (line) => (line.voice === null ? null : voiceName(line.voice, snap.speakerNames, speakerFallback));
  return api.transcriptSave(name, exportTranscript(snap.lines, format, content, nameOf));
}

/** T14: a confirmation that closes by itself and names only the file (the folder is one click away). */
function notifySaved(what: "export.saved" | "export.savedAuto" | "glossary.exported", path: string): void {
  notices.add(savedFileNotice(what, path, () => void openOutputFolder("transcripts")));
}

async function exportAs(format: ExportFormat): Promise<void> {
  if (!hasExportableLines(state.exportLog.lines)) return;
  for (const button of exportFormatButtons()) button.disabled = true;
  try {
    const path = await saveTranscript(transcriptSnapshot(), format, exportContent());
    el.exportMenu.open = false;
    notifySaved("export.saved", path);
  } catch (e) {
    reportError("error.export", e);
  } finally {
    renderExport();
  }
}

/** "每次結束時自動存檔": SRT and TXT (both languages) once per session. */
async function autoSaveTranscript(): Promise<void> {
  if (!state.settings?.ui.auto_save_transcripts || !hasExportableLines(state.exportLog.lines)) return;
  const session = `${state.exportLog.sessionId ?? "-"}@${state.sessionStartedAt?.getTime() ?? 0}`;
  if (state.autoSavedSession === session) return;
  state.autoSavedSession = session;
  const snap = transcriptSnapshot();
  try {
    const srt = await saveTranscript(snap, "srt", "both");
    await saveTranscript(snap, "txt", "both");
    notifySaved("export.savedAuto", srt);
  } catch (e) {
    reportError("error.autoSave", e);
  }
}

async function openOutputFolder(folder: OutputFolder): Promise<void> {
  try {
    await api.openOutputFolder(folder);
  } catch (e) {
    reportError("error.openFolder", e);
  }
}

function renderOutputPaths(): void {
  const o = state.output;
  el.transcriptsPath.textContent = o?.transcripts_dir
    ? t("output.transcriptsPath", { path: o.transcripts_dir })
    : o
      ? t("output.noDocuments")
      : "";
  el.openTranscripts.hidden = !o?.transcripts_dir;
  const obsFile = state.obs?.path ?? o?.obs_file ?? null;
  const obsError = state.obs && state.obs.content !== "off" ? state.obs.error : null;
  el.obsPath.textContent = obsError
    ? t("output.obsError", { error: obsError })
    : obsFile
      ? t("output.obsPath", { path: obsFile })
      : o
        ? t("output.noDocuments")
        : "";
  el.obsPath.classList.toggle("warning", obsError !== null);
  el.openObs.hidden = !obsFile;
}

/** Sends the saved OBS choice to Rust (engine start, settings saved). */
async function pushObsOutput(): Promise<void> {
  if (!state.settings) return;
  try {
    state.obs = await api.obsSetOutput(state.settings.obs_output);
  } catch (e) {
    reportError("error.applyObs", e);
  }
  renderOutputPaths();
}

// ---------------------------------------------------------------- overlay controls

function renderOverlay(): void {
  const o = state.overlay;
  el.overlayVisible.checked = o?.visible ?? false;
  el.overlayClick.checked = o?.click_through ?? false;
  // T6: one line, the full list folded, and every problem in one more line; keys as this platform writes them.
  const view = shortcutNoteView(o, PLATFORM);
  el.shortcutNote.hidden = view === null;
  if (!view) return;
  setIfChanged(el.shortcutSummary, "textContent", view.summary);
  replace(el.shortcutList, ...view.items.map((item) => h("li", {}, item)));
  el.shortcutProblem.hidden = view.problem === null;
  setIfChanged(el.shortcutProblem, "textContent", view.problem ?? "");
}

/** A global shortcut handled here (Rust forwards it; see lib.rs `run_shortcut`). */
function onShortcut(action: ShortcutAction): void {
  if (action === "say_again") {
    void sayAgain();
    return;
  }
  if (action !== "toggle_translation") return;
  // Same rules as the switches: not while the engine is down or a switch is in flight.
  if (!engineReady() || state.translationBusy || !state.settings) return;
  void changeShowTranslation(!showsTranslation());
}

/**
 * Interpret mode (G3): shows "could you say that again?" in the partner's
 * language on the overlay. Does nothing outside a running interpret session.
 */
async function sayAgain(): Promise<void> {
  const settings = state.settings;
  if (!settings || settings.mode !== "interpret" || state.sessionState !== "running") return;
  const phrase = sayAgainPhrase(settings.partner_language);
  try {
    // The other person has to see it: bring a hidden subtitle window back first.
    if (state.overlay && !state.overlay.visible) await setOverlayVisible(true);
    await api.overlayNotice(phrase.text, phrase.lang);
  } catch (e) {
    reportError("error.sayAgain", e);
  }
}

/** Moves the subtitle window back onto the main screen (G6). */
async function resetOverlayPosition(): Promise<void> {
  try {
    state.overlay = await api.overlayResetPosition();
  } catch (e) {
    reportError("error.resetOverlay", e);
  }
  renderOverlay();
}

async function setOverlayVisible(visible: boolean): Promise<void> {
  try {
    state.overlay = await api.overlaySetVisible(visible);
  } catch (e) {
    reportError(visible ? "error.showOverlay" : "error.hideOverlay", e);
  }
  renderOverlay();
}

// ---------------------------------------------------------------- "顯示翻譯"

function renderTranslationSwitches(): void {
  const on = showsTranslation();
  for (const input of [el.showTranslation, el.settingsShowTranslation]) {
    input.checked = on;
    input.disabled = state.translationBusy || !engineReady();
  }
}

/**
 * Both switches (subtitle log and settings page) change `translation.enabled`;
 * a running session switches at once (lib/translation-toggle.ts).
 */
async function changeShowTranslation(enabled: boolean): Promise<void> {
  state.translationBusy = true;
  renderTranslationSwitches();
  try {
    const result = await setShowTranslation(enabled, state.sessionState, {
      sessionSetTranslation: (on) => api.sessionSetTranslation(on),
      settingsSet: (patch) => api.settingsSet(patch),
      overlaySetShowTranslation: (on) => api.overlaySetShowTranslation(on),
    });
    adoptSettings(result.settings.settings, result.settings.revision);
    if (result.overlay) state.overlay = result.overlay;
    else reportError("error.setTranslation", result.overlayError);
    renderTranscript();
    renderModeNotes();
    renderTranslationGuide();
    // The preview says whether a translation model is needed at all.
    scheduleLanguagePreview(0);
  } catch (e) {
    reportError("error.setTranslation", e);
  } finally {
    state.translationBusy = false;
    renderTranslationSwitches();
  }
}

/** Sends the saved "顯示翻譯" to the overlay (engine start, reconnect). */
async function pushOverlayShowTranslation(): Promise<void> {
  if (!state.settings) return;
  try {
    state.overlay = await api.overlaySetShowTranslation(state.settings.translation.enabled);
  } catch (e) {
    reportError("error.setTranslation", e);
  }
}

// ---------------------------------------------------------------- furigana (settings + models page)

function statusText(line: StatusLine): string {
  return t(line.key, line.params);
}

/** The settings-page switch and its status line (download progress, errors). */
function renderFuriganaSwitch(): void {
  const view = furiganaSwitchView({
    enabled: state.settings?.furigana.enabled ?? false,
    dictionary: state.models?.furigana ?? null,
    modelsLoaded: state.models !== null,
    download: state.furiganaDownload,
    pendingEnable: state.furiganaPendingEnable,
    busy: state.furiganaBusy,
    engineReady: engineReady(),
  });
  el.furiganaSwitch.checked = view.checked;
  el.furiganaSwitch.disabled = view.disabled;
  const size = state.models?.furigana?.download_bytes ?? null;
  setIfChanged(el.furiganaHelp, "textContent", t("settings.furiganaHelp", { size: formatBytes(size) }));
  if (!view.status) {
    replace(el.furiganaStatus);
    el.furiganaStatus.hidden = true;
    return;
  }
  el.furiganaStatus.hidden = false;
  el.furiganaStatus.classList.toggle("field-error", view.status.error);
  replace(
    el.furiganaStatus,
    view.percent === null
      ? null
      : h("progress", { max: 100, value: view.percent, "aria-label": t("furigana.progressLabel") }),
    h("span", {}, statusText(view.status)),
  );
}

/** Models page: version, disk use, license and Delete with an in-page confirmation. */
function renderFuriganaBlock(): void {
  const dictionary = state.models?.furigana ?? null;
  const section = el.furiganaBlock.closest("section");
  if (section) section.hidden = state.models !== null && dictionary === null;
  if (!dictionary) {
    replace(el.furiganaBlock, h("p", { class: "rail-hint" }, t("common.loading")));
    return;
  }
  const view = furiganaBlockView(dictionary, {
    downloading: state.furiganaDownload?.state === "downloading",
    deleting: state.furiganaDeleting,
    engineReady: engineReady(),
  });
  const lines = view.lines.map((line) => h("p", { class: "gpu-state" }, statusText(line)));
  const deletable = view.deletable;
  if (!deletable) {
    // M11: not a dead end — turning furigana on from here downloads the dictionary first.
    const download = state.furiganaDownload;
    let action: HTMLElement | null = null;
    if (download?.state === "downloading") {
      action = h(
        "div",
        { class: "progress" },
        h("progress", { max: 100, value: percent(download.downloaded_bytes, download.total_bytes), "aria-label": t("furigana.progressLabel") }),
        h("span", {}, progressText(download.downloaded_bytes, download.total_bytes)),
      );
    } else if (!dictionary.installed) {
      const enable = h("button", { type: "button", class: "ghost" }, t("furigana.enableDownload", { size: formatBytes(dictionary.download_bytes) }));
      enable.disabled = !engineReady() || state.furiganaBusy;
      enable.addEventListener("click", () => void changeFurigana(true));
      action = h("div", { class: "gpu-actions" }, enable);
    }
    replace(el.furiganaBlock, ...lines, action);
    return;
  }
  if (state.furiganaConfirmDelete && !deletable.enabled) state.furiganaConfirmDelete = false;
  if (state.furiganaConfirmDelete) {
    const yes = h("button", { type: "button", class: "danger" }, t("asr.deleteYes"));
    yes.addEventListener("click", () => void deleteFuriganaDictionary());
    const no = h("button", { type: "button", class: "ghost" }, t("asr.deleteNo"));
    no.addEventListener("click", () => {
      state.furiganaConfirmDelete = false;
      renderFuriganaBlock();
    });
    const size = formatBytes(dictionary.disk_bytes ?? dictionary.installed_bytes);
    replace(
      el.furiganaBlock,
      ...lines,
      h(
        "div",
        { class: "delete-confirm", role: "group" },
        h("p", {}, t("furigana.deleteConfirm", { size })),
        h("div", { class: "gpu-actions" }, yes, no),
      ),
    );
    return;
  }
  const del = h(
    "button",
    { type: "button", class: "ghost", title: deletable.reason ? statusText(deletable.reason) : null },
    state.furiganaDeleting ? t("asr.deleting") : t("furigana.delete"),
  );
  del.disabled = !deletable.enabled;
  del.addEventListener("click", () => {
    state.furiganaConfirmDelete = true;
    renderFuriganaBlock();
    // Keyboard users land on the safe choice (only when it opens, not on every redraw).
    el.furiganaBlock.querySelector<HTMLButtonElement>(".delete-confirm .ghost")?.focus();
  });
  replace(
    el.furiganaBlock,
    ...lines,
    deletable.reason ? h("p", { class: "gpu-state" }, statusText(deletable.reason)) : null,
    h("div", { class: "gpu-actions" }, del),
  );
}

function renderFurigana(): void {
  renderFuriganaSwitch();
  renderFuriganaBlock();
}

/** Re-reads `models.list` (the furigana dictionary and the speaker model live there too). */
async function refreshModels(): Promise<void> {
  try {
    state.models = await api.modelsList();
  } catch (e) {
    reportError("error.readModels", e);
  }
  renderModels();
}

/** `session.set_furigana`; the running session switches at once. */
async function setFurigana(enabled: boolean): Promise<void> {
  state.furiganaBusy = true;
  renderFuriganaSwitch();
  try {
    const result = await api.sessionSetFurigana(enabled);
    adoptSettings(result.settings, result.revision);
  } catch (e) {
    reportError("error.setFurigana", e);
    if (engineCode(e) === "model_not_downloaded") void refreshModels();
  } finally {
    state.furiganaBusy = false;
    renderFuriganaSwitch();
  }
}

/** The settings switch: turning it on downloads the dictionary first when it is missing. */
async function changeFurigana(enabled: boolean): Promise<void> {
  if (!enabled) {
    state.furiganaPendingEnable = false;
    await setFurigana(false);
    return;
  }
  const action = furiganaEnableAction(state.models?.furigana ?? null);
  if (action === "enable") {
    await setFurigana(true);
    return;
  }
  if (action === "unsupported") {
    renderFuriganaSwitch();
    return;
  }
  state.furiganaPendingEnable = true;
  state.furiganaDownload = {
    model: FURIGANA_DICTIONARY_ID,
    kind: "furigana",
    downloaded_bytes: 0,
    total_bytes: state.models?.furigana?.download_bytes ?? 0,
    state: "downloading",
    error: null,
    code: null,
  };
  renderFurigana();
  try {
    await api.modelsDownload(FURIGANA_DICTIONARY_ID);
  } catch (e) {
    if (engineCode(e) === "download_in_progress") return; // progress events follow
    state.furiganaPendingEnable = false;
    state.furiganaDownload = null;
    reportError("error.setFurigana", e);
    renderFurigana();
  }
}

/** `download_progress` of the dictionary: progress, then furigana on (if asked) or the error. */
function onFuriganaDownload(p: DownloadProgressEvent): void {
  state.furiganaDownload = p.state === "done" ? null : p;
  const next = afterFuriganaDownload(p, state.furiganaPendingEnable);
  if (p.state !== "downloading") state.furiganaPendingEnable = false;
  if (next === "failed") {
    notices.add({
      kind: "error",
      text: msg("furigana.downloadFailed", { error: p.error ? { lazy: () => downloadErrorText(p.error, p.code) } : msg("common.unknownReason") }),
      details: p.error ? raw(p.error) : undefined,
    });
  }
  if (p.state === "done") {
    void refreshModels().then(async () => {
      if (next !== "enable") return;
      await setFurigana(true);
      if (state.settings?.furigana.enabled) confirmNotice(msg("furigana.ready"));
    });
  }
  renderFurigana();
}

/** `models.delete` of the dictionary after the user confirmed. */
async function deleteFuriganaDictionary(): Promise<void> {
  state.furiganaConfirmDelete = false;
  state.furiganaDeleting = true;
  renderFuriganaBlock();
  try {
    const result = await api.modelsDelete(FURIGANA_DICTIONARY_ID);
    // M2/M15: the block on the models page says it too.
    confirmNotice(msg("furigana.deleted", { size: formatBytes(result.freed_bytes) }), { hideOnPages: ["models"] });
  } catch (e) {
    reportError("error.deleteFurigana", e);
  } finally {
    state.furiganaDeleting = false;
  }
  await refreshModels();
}

// ---------------------------------------------------------------- speaker labels (settings + models page + transcript)

function speakerFallback(voice: number): string {
  return t("speaker.voice", { n: voice });
}

/** The shown name of `voice` (from 1) this session. */
function speakerName(voice: number): string {
  return voiceName(voice, state.speakerNames, speakerFallback);
}

/** Saves this session's names and hands them to the overlay; redraws the transcript. */
async function setSpeakerNames(names: string[]): Promise<void> {
  state.speakerNames = names;
  renderTranscript();
  try {
    state.overlay = await api.overlaySetSpeakerNames(names);
  } catch (e) {
    reportError("error.setSpeakers", e);
  }
}

/** Commits an open rename and moves the box back out of the transcript rows. */
function parkVoiceRename(): void {
  commitVoiceRename();
  el.transcript.after(el.voiceRename);
}

/** Opens the inline rename box in the row of the clicked chip. */
function openVoiceRename(chip: HTMLButtonElement, voice: number): void {
  const row = chip.closest("li");
  if (!row) return;
  // A box still open for another speaker keeps its text for that speaker.
  commitVoiceRename();
  el.voiceRename.dataset.voice = String(voice);
  // Appended after the row's three parts, which updateLineElement reads by position.
  row.append(el.voiceRename);
  el.voiceRename.hidden = false;
  el.voiceRenameInput.value = (state.speakerNames[voice - 1] ?? "").trim() || speakerName(voice);
  el.voiceRenameInput.focus();
  el.voiceRenameInput.select();
}

function closeVoiceRename(): void {
  delete el.voiceRename.dataset.voice;
  el.voiceRename.hidden = true;
}

/** Enter or leaving the box: the typed name (blank = back to "Speaker N"). */
function commitVoiceRename(): void {
  const voice = Number(el.voiceRename.dataset.voice);
  if (el.voiceRename.hidden || !Number.isInteger(voice) || voice < 1) return;
  closeVoiceRename();
  // Same limits as Rust (`overlay::validate_speaker_names`): one line, at most 40 characters.
  const typed = Array.from(el.voiceRenameInput.value.replace(/\p{Cc}+/gu, " ").trim())
    .slice(0, MAX_SPEAKER_NAME_CHARS)
    .join("");
  const names = [...state.speakerNames];
  while (names.length < voice) names.push("");
  names[voice - 1] = typed === speakerFallback(voice) ? "" : typed;
  while (names.length && names[names.length - 1] === "") names.pop();
  void setSpeakerNames(names);
}

/** The rail select (under the audio source) and its status line (download progress, errors). */
function renderSpeakerSelect(): void {
  // Interpret mode already says who spoke ("You" / "Them"); the labels are for media mode only.
  el.speakersBlock.hidden = state.mode !== "media";
  if (el.speakersSelect.options.length === 0 || el.speakersSelect.dataset.locale !== getLocale()) {
    el.speakersSelect.dataset.locale = getLocale();
    replace(
      el.speakersSelect,
      ...SPEAKER_CHOICES.map((choice) =>
        h(
          "option",
          { value: choice },
          choice === "off"
            ? t("settings.speakersOff")
            : choice === "auto"
              ? t("settings.speakersAuto")
              : t("settings.speakersCount", { n: Number(choice) }),
        ),
      ),
    );
  }
  const view = speakerSelectView({
    speakers: state.settings?.speakers ?? DEFAULT_SETTINGS.speakers,
    model: state.models?.speaker_model ?? null,
    modelsLoaded: state.models !== null,
    download: state.speakerDownload,
    pending: state.speakersPending,
    busy: state.speakersBusy,
    engineReady: engineReady(),
    remote: !needsLocalModels(computeSettings()),
  });
  el.speakersSelect.value = view.value;
  el.speakersSelect.disabled = view.disabled;
  const size = state.models?.speaker_model?.download_bytes ?? null;
  // R12: one line in the rail (data-i18n); the whole explanation on hover and for screen readers.
  setIfChanged(el.speakersHelp, "title", t("settings.speakersHelp", { size: formatBytes(size) }));
  setIfChanged(el.speakersSelect, "title", t("settings.speakersHelp", { size: formatBytes(size) }));
  if (!view.status) {
    replace(el.speakersStatus);
    el.speakersStatus.hidden = true;
    return;
  }
  el.speakersStatus.hidden = false;
  el.speakersStatus.classList.toggle("field-error", view.status.error);
  replace(
    el.speakersStatus,
    view.percent === null
      ? null
      : h("progress", { max: 100, value: view.percent, "aria-label": t("speakers.progressLabel") }),
    h("span", {}, statusText(view.status)),
  );
}

/** Models page: model name, disk use, license and Delete with an in-page confirmation. */
function renderSpeakerBlock(): void {
  const model = state.models?.speaker_model ?? null;
  const section = el.speakerBlock.closest("section");
  if (section) section.hidden = state.models !== null && model === null;
  if (!model) {
    replace(el.speakerBlock, h("p", { class: "rail-hint" }, t("common.loading")));
    return;
  }
  // M11: with another computer doing the work, it labels the speakers with its own model.
  if (!needsLocalModels(computeSettings())) {
    replace(el.speakerBlock, h("p", { class: "gpu-state" }, t("speakers.remoteBlock")));
    return;
  }
  const view = speakerBlockView(model, {
    downloading: state.speakerDownload?.state === "downloading",
    deleting: state.speakerDeleting,
    engineReady: engineReady(),
  });
  const lines = view.lines.map((line) => h("p", { class: "gpu-state" }, statusText(line)));
  const deletable = view.deletable;
  if (!deletable) {
    // M11: the choice lives in the rail (media mode); this takes the user there.
    const download = state.speakerDownload;
    let action: HTMLElement | null = null;
    if (download?.state === "downloading") {
      action = h(
        "div",
        { class: "progress" },
        h("progress", { max: 100, value: percent(download.downloaded_bytes, download.total_bytes), "aria-label": t("speakers.progressLabel") }),
        h("span", {}, progressText(download.downloaded_bytes, download.total_bytes)),
      );
    } else if (!model.installed && state.mode === "media" && !sessionActive()) {
      const choose = h("button", { type: "button", class: "ghost" }, t("speakers.chooseInRail"));
      choose.addEventListener("click", () => {
        el.speakersBlock.scrollIntoView({ block: "nearest" });
        el.speakersSelect.focus();
      });
      action = h("div", { class: "gpu-actions" }, choose);
    }
    replace(el.speakerBlock, ...lines, action);
    return;
  }
  if (state.speakerConfirmDelete && !deletable.enabled) state.speakerConfirmDelete = false;
  if (state.speakerConfirmDelete) {
    const yes = h("button", { type: "button", class: "danger" }, t("asr.deleteYes"));
    yes.addEventListener("click", () => void deleteSpeakerModel());
    const no = h("button", { type: "button", class: "ghost" }, t("asr.deleteNo"));
    no.addEventListener("click", () => {
      state.speakerConfirmDelete = false;
      renderSpeakerBlock();
    });
    const size = formatBytes(model.disk_bytes ?? model.installed_bytes);
    replace(
      el.speakerBlock,
      ...lines,
      h(
        "div",
        { class: "delete-confirm", role: "group" },
        h("p", {}, t("speakers.deleteConfirm", { size })),
        h("div", { class: "gpu-actions" }, yes, no),
      ),
    );
    return;
  }
  const del = h("button", { type: "button", class: "ghost" }, state.speakerDeleting ? t("asr.deleting") : t("speakers.delete"));
  del.disabled = !deletable.enabled;
  del.addEventListener("click", () => {
    state.speakerConfirmDelete = true;
    renderSpeakerBlock();
    el.speakerBlock.querySelector<HTMLButtonElement>(".delete-confirm .ghost")?.focus();
  });
  replace(el.speakerBlock, ...lines, h("div", { class: "gpu-actions" }, del));
}

function renderSpeakers(): void {
  renderSpeakerSelect();
  renderSpeakerBlock();
}

/** `settings.set` of `speakers`; read by the next session. */
async function saveSpeakers(choice: SpeakerChoice): Promise<void> {
  state.speakersBusy = true;
  renderSpeakerSelect();
  try {
    const result = await api.settingsSet(speakersPatch(choice));
    adoptSettings(result.settings, result.revision);
  } catch (e) {
    reportError("error.setSpeakers", e);
  } finally {
    state.speakersBusy = false;
    renderSpeakerSelect();
  }
}

/** The settings select: choosing labels downloads the model first when it is missing. */
async function changeSpeakers(choice: SpeakerChoice): Promise<void> {
  // A compute host makes the labels with its own model: nothing to download here.
  const action = speakerChoiceAction(choice, state.models?.speaker_model ?? null, !needsLocalModels(computeSettings()));
  if (action === "save") {
    state.speakersPending = null;
    await saveSpeakers(choice);
    return;
  }
  if (action === "unsupported") {
    renderSpeakerSelect();
    return;
  }
  state.speakersPending = choice;
  state.speakerDownload = {
    model: SPEAKER_MODEL_ID,
    kind: "speaker",
    downloaded_bytes: 0,
    total_bytes: state.models?.speaker_model?.download_bytes ?? 0,
    state: "downloading",
    error: null,
    code: null,
  };
  renderSpeakers();
  try {
    await api.modelsDownload(SPEAKER_MODEL_ID);
  } catch (e) {
    if (engineCode(e) === "download_in_progress") return; // progress events follow
    state.speakersPending = null;
    state.speakerDownload = null;
    reportError("error.setSpeakers", e);
    renderSpeakers();
  }
}

/** `download_progress` of the speaker model: progress, then the waiting choice saved, or the error. */
function onSpeakerDownload(p: DownloadProgressEvent): void {
  state.speakerDownload = p.state === "done" ? null : p;
  const pending = state.speakersPending;
  const next = afterSpeakerDownload(p, pending);
  if (p.state !== "downloading") state.speakersPending = null;
  if (next === "failed") {
    notices.add({
      kind: "error",
      text: msg("speakers.downloadFailed", { error: p.error ? { lazy: () => downloadErrorText(p.error, p.code) } : msg("common.unknownReason") }),
      details: p.error ? raw(p.error) : undefined,
    });
  }
  if (p.state === "done") {
    void refreshModels().then(async () => {
      if (next !== "save" || pending === null) return;
      await saveSpeakers(pending);
      if (state.settings?.speakers.enabled) confirmNotice(msg("speakers.ready"));
    });
  }
  renderSpeakers();
}

/** `models.delete` of the speaker model after the user confirmed. */
async function deleteSpeakerModel(): Promise<void> {
  state.speakerConfirmDelete = false;
  state.speakerDeleting = true;
  renderSpeakerBlock();
  try {
    const result = await api.modelsDelete(SPEAKER_MODEL_ID);
    confirmNotice(msg("speakers.deleted", { size: formatBytes(result.freed_bytes) }), { hideOnPages: ["models"] });
    // The engine turned speaker labels off with the model; read the saved settings back.
    const current = await api.settingsGet();
    adoptSettings(current.settings, current.revision);
  } catch (e) {
    reportError("error.deleteSpeakers", e);
  } finally {
    state.speakerDeleting = false;
  }
  await refreshModels();
}

// ---------------------------------------------------------------- models page: hardware

const CUBLAS_SOURCE: Readonly<Record<string, StringKey>> = {
  runtime: "hw.cublasSource.runtime",
  configured: "hw.cublasSource.configured",
  system: "hw.cublasSource.system",
};

/** "text（note）" in the interface language's punctuation. */
function withNote(text: string, note: string): string {
  return t("common.parenthetical", { text, note });
}

/**
 * 這台電腦 (M6): one plain line saying what the hardware means for recognition;
 * the specs (driver, compute capability, the cuBLAS source) fold under 硬體資訊,
 * and what this computer measured in real sessions follows (hardware.md 效能告知 ②).
 */
function renderHardware(): void {
  const hw = state.hardware;
  renderMeasured();
  if (!hw) {
    el.hwSummary.textContent = t("models.hw.detecting");
    replace(el.hardware, h("dt", {}, t("hw.status")), h("dd", {}, t("hw.detecting")));
    el.hardwareErrors.hidden = true;
    replace(el.recommendation, h("p", { class: "block-lede" }, t("rec.pending")));
    renderCurrent();
    return;
  }
  const x = hw.hardware;
  el.hwSummary.textContent = hardwareSummary(x, hw.recommendation);
  const cores =
    x.cpu.physical_cores && x.cpu.logical_cores
      ? t("hw.cores", { physical: x.cpu.physical_cores, logical: x.cpu.logical_cores })
      : x.cpu_count
        ? tp("hw.threads", x.cpu_count)
        : t("hw.coresUnknown");
  const gpus = x.apple_silicon
    ? t("hw.appleSilicon")
    : x.gpus.length
      ? joinList(
          x.gpus.map((g) => {
            const extra = [
              t("hw.gpuVram", { size: formatMiB(g.memory_total_mb) }),
              g.driver_version ? t("hw.gpuDriver", { version: g.driver_version }) : null,
              g.compute_capability ? t("hw.gpuCompute", { capability: g.compute_capability }) : null,
            ].filter((s): s is string => s !== null);
            return withNote(g.name, extra.join(t("common.clauseSeparator")));
          }),
        )
      : t("hw.noNvidia");
  const cublasSource = CUBLAS_SOURCE[x.cublas.source ?? ""];
  const ts = x.translation_server;
  const server = !ts
    ? t("hw.serverNotDetected")
    : ts.reachable
      ? t("hw.serverReachable", {
          url: ts.base_url,
          where: ts.is_local ? t("hw.serverLocal") : t("hw.serverRemote"),
          models: ts.models === null ? t("hw.serverModelsUnknown") : tp("hw.serverModelCount", ts.models.length),
        })
      : ts.error
        ? t("hw.serverUnreachableError", { url: ts.base_url, error: ts.error })
        : t("hw.serverUnreachable", { url: ts.base_url });
  const memory =
    x.memory.total_bytes === null
      ? t("common.unknown")
      : x.memory.available_bytes === null
        ? formatBytes(x.memory.total_bytes)
        : t("hw.memoryAvailable", {
            total: formatBytes(x.memory.total_bytes),
            available: formatBytes(x.memory.available_bytes),
          });
  // 「GPU 加速元件：未安裝［下載］」 instead of a cuBLAS row (M6); the library's source stays as technical detail.
  const runtime = state.models?.gpu_runtime ?? null;
  const gpuRuntimeRow: (HTMLElement | null)[] = [];
  if (x.cublas.supported_platform && x.gpus.length > 0 && !x.apple_silicon) {
    const value = h(
      "dd",
      {},
      x.cublas.available
        ? withNote(t("hw.gpuRuntimeInstalled"), cublasSource ? t(cublasSource) : (x.cublas.source ?? t("hw.cublasSourceUnknown")))
        : t("hw.gpuRuntimeMissing"),
    );
    if (!x.cublas.available && runtime?.supported) {
      const get = h("button", { type: "button", class: "link-button" }, t("hw.gpuRuntimeGet"));
      get.addEventListener("click", () => void openGpuRuntime());
      value.append(" ", get);
    }
    gpuRuntimeRow.push(h("dt", {}, t("hw.gpuRuntime")), value);
  }
  replace(
    el.hardware,
    h("dt", {}, t("hw.os")),
    h("dd", {}, x.os_version.startsWith(osName(x.os)) ? x.os_version : `${osName(x.os)} ${x.os_version}`.trim()),
    h("dt", {}, t("hw.cpu")),
    h("dd", {}, t("hw.cpuValue", { model: x.cpu.model ?? x.machine ?? t("common.unknown"), cores })),
    h("dt", {}, t("hw.memory")),
    h("dd", {}, memory),
    h("dt", {}, t("hw.gpu")),
    h("dd", {}, gpus),
    ...gpuRuntimeRow,
    h("dt", {}, t("hw.server")),
    h("dd", {}, server),
  );
  el.hardwareErrors.hidden = x.errors.length === 0;
  replace(el.hardwareErrors, ...x.errors.map((e) => h("li", { class: "warning" }, t("hw.incomplete", { error: e }))));
  renderRecommendation();
  renderCurrent();
}

/** 實測速度: every (model, device, precision) this computer ran, or that nothing is measured yet. */
function renderMeasured(): void {
  const rows = measuredRows(state.hardware?.speed ?? []);
  if (!rows.length) {
    replace(el.perfMeasured, h("li", { class: "field-help" }, t("perf.models.empty")));
    return;
  }
  replace(el.perfMeasured, ...rows.map((row) => h("li", { "data-tone": row.tone }, row.text)));
}

function describeChoice(c: AsrChoice): string {
  const parts = [deviceLabel(c.device), computeTypeLabel(c.compute_type)];
  if (c.device !== "cuda") parts.push(threadsLabel(c.cpu_threads));
  return withNote(c.model, parts.join(t("common.clauseSeparator")));
}

/** 為什麼這樣建議？: the recommended combination in full (precision, threads) and the engine's reasons. */
function renderRecommendation(): void {
  const rec = state.hardware?.recommendation;
  if (!rec) return;
  const notLocal = t("rec.notLocal");
  const dl = h(
    "dl",
    { class: "facts" },
    h("dt", {}, t("rec.tier")),
    h("dd", {}, tierLabel(rec.tier)),
    h("dt", {}, t("rec.fastAsr")),
    h("dd", {}, describeChoice(rec.fast_asr)),
    h("dt", {}, t("rec.finalAsr")),
    h("dd", {}, describeChoice(rec.final_asr)),
    h("dt", {}, t("rec.fastTranslation")),
    h("dd", {}, rec.translation_fast ?? notLocal),
    h("dt", {}, t("rec.finalTranslation")),
    h("dd", {}, rec.translation_final ?? notLocal),
    rec.translation_budget_gb === null ? null : h("dt", {}, t("rec.budget")),
    rec.translation_budget_gb === null
      ? null
      : h("dd", {}, t("common.approxGb", { gb: rec.translation_budget_gb.toFixed(1) })),
  );
  const notes = h(
    "ul",
    { class: "notes" },
    ...rec.reasons.map((r) => h("li", {}, formatEngineMessage(r))),
    ...rec.warnings.map((w) => h("li", { class: "warning" }, formatEngineMessage(w))),
  );
  replace(el.recommendation, notes, dl);
}

/**
 * 目前使用 (M1): the models, translation and device in use, whether that is the
 * recommendation (and if not, exactly what applying would change, M5), and
 * the GPU component when it is all that keeps the graphics card idle.
 */
function renderCurrent(): void {
  const s = state.settings;
  if (!s) {
    replace(el.currentList, h("dt", {}, t("models.current.loading")));
    el.currentMatch.textContent = "";
    return;
  }
  const rec = state.hardware?.recommendation ?? null;
  replace(el.currentList, ...currentUseRows(s, rec).flatMap((row) => [h("dt", {}, row.label), h("dd", {}, row.value)]));
  const preview = state.preview;
  const changes = preview && preview.differs ? recommendationChanges(preview.patch, s, autoDevice()) : [];
  const parts: (HTMLElement | string)[] = [];
  // The suggestion cards right below say the same with their own buttons: not twice.
  const offered = notices.byKey(NOTICE_KEYS.offer) !== null;
  const gpuOffered = notices.byKey(NOTICE_KEYS.gpuReminder) !== null;
  if (preview && !(changes.length && offered)) {
    parts.push(changes.length ? t("models.current.differs", { changes: changesText(changes) }) : t("models.current.matches"));
  }
  if (
    !gpuOffered &&
    rec?.gpu_runtime_missing &&
    showsGpuRuntime(state.hardware?.hardware ?? null, state.models?.gpu_runtime ?? null)
  ) {
    const go = h("button", { type: "button", class: "link-button" }, t("rec.gotoGpu"));
    go.addEventListener("click", () => void openGpuRuntime());
    parts.push(" ", t("rec.gpuRuntimeMissing"), " ", go);
  }
  replace(el.currentMatch, ...parts);
  // The offer card has its own 套用: 「套用建議組合」 next to it would be the same button twice (M5).
  // Not while it is busy or showing its result, so focus and 復原 stay where they are.
  el.applyRecommendation.hidden = offered && !applyBusy.busy && !state.recUndo;
  if (!applyBusy.busy) el.applyRecommendation.setAttribute("aria-disabled", String(!engineReady() || !rec || storageMoving()));
  renderRecStatus();
}

/** After 套用: what changed and 復原 (M5); after 復原, that it went back. */
function renderRecStatus(): void {
  const undo = state.recUndo;
  if (!undo) {
    replace(el.recStatus, state.recUndone ? t("rec.undone") : "");
    return;
  }
  const button = h("button", { type: "button", class: "link-button" }, t("rec.undo"));
  button.addEventListener("click", () => void undoRecommendation());
  replace(el.recStatus, h("span", {}, resolveText(undo.text)), " ", button);
}

/** 「套用建議組合」 with its 套用中… state (M14), kept across redraws of the card. */
const applyBusy = busyButton(el.applyRecommendation, { onIdle: () => renderCurrent() });

async function applyRecommendation(): Promise<void> {
  if (state.applyingRecommendation || !engineReady() || !state.hardware || storageMoving()) return;
  state.applyingRecommendation = true;
  applyBusy.start(t("models.applying"));
  const before = state.settings;
  try {
    const result = await api.applyRecommendation();
    showAppliedSettings(result, true);
    const r = result.recommendation;
    const device = r.fast_asr.device;
    const text = msg(sessionActive() ? "rec.appliedWhileRunning" : "rec.applied", {
      fast: r.fast_asr.model,
      final: r.final_asr.model,
      device: { lazy: () => deviceLabel(device) },
    });
    const patch = before ? undoPatch(result.applied, before) : null;
    state.recUndone = false;
    state.recUndo = patch ? { patch, text } : null;
    renderRecStatus();
    // On the models page the card says it (with 復原); elsewhere (the offer from another page) a confirmation does.
    confirmNotice(text, {
      hideOnPages: ["models"],
      actions: patch ? [{ id: "undo", label: msg("rec.undo"), run: () => void undoRecommendation() }] : undefined,
    });
    await offerMissingModels();
  } catch (e) {
    reportError("error.applyRecommendation", e);
  } finally {
    state.applyingRecommendation = false;
    applyBusy.stop();
  }
}

/** 復原: writes back what the last 套用建議組合 replaced. */
async function undoRecommendation(): Promise<void> {
  const undo = state.recUndo;
  if (!undo || !engineReady()) return;
  state.recUndo = null;
  renderRecStatus();
  try {
    const { settings, revision } = await api.settingsSet(undo.patch);
    state.recUndone = true;
    const saved = adoptSettings(settings, revision);
    forgetPreview();
    fillCombo(saved, true);
    renderModels();
    renderCurrent();
    void checkRecommendation();
    void offerMissingModels();
  } catch (e) {
    state.recUndo = undo;
    renderRecStatus();
    reportError("error.undoRecommendation", e);
  }
}

/**
 * Puts the result of `settings.apply_recommendation` on screen. `force`
 * replaces unsaved edits in the combination form: right for the user's own
 * "套用", not for the automatic first-run apply.
 */
function showAppliedSettings(result: AppliedRecommendation, force: boolean): void {
  const settings = adoptSettings(result.settings, result.revision);
  if (state.hardware) state.hardware = { ...state.hardware, recommendation: result.recommendation };
  if (result.warnings.length) console.warn("settings fields replaced by defaults:", result.warnings);
  // The saved settings now equal the recommendation: drop the offer, and any
  // preview still in flight (computed against the old settings).
  forgetPreview();
  fillCombo(settings, force);
  renderHardware();
  renderModels();
  scheduleCheck(0);
}

/** 「自己選…」: opens the custom combination under the card and puts the keyboard in it (M1). */
function openCustomCombination(): void {
  state.comboOpen = true;
  renderComboOpen();
  revealInPage(el.comboBlock);
  namedField(el.comboForm, "fast_model").focus({ preventScroll: true });
}

function renderComboOpen(): void {
  const open = state.comboOpen || state.comboDirty;
  el.comboBlock.hidden = !open;
  el.chooseOwn.setAttribute("aria-expanded", String(open));
  el.comboUnapplied.hidden = !state.comboDirty;
}

// ---------------------------------------------------------------- performance notice (docs/specs/hardware.md 效能告知)

/** The first card on a new Mac: one conclusion, one button, the rest under 詳細 (①). */
function renderPerfCard(): void {
  const report = state.perfCard;
  el.perfCard.hidden = report === null;
  if (!report) return;
  const rec = report.recommendation;
  const reasons = [...rec.reasons, ...rec.warnings].map((m) => (typeof m === "string" ? {} : { code: m.code }));
  el.perfCardTitle.textContent = verdictText(firstCardVerdict(reasons, rec.final_asr, report.speed));
  const x = report.hardware;
  const gb = x.memory.total_bytes === null ? null : Math.max(1, Math.round(x.memory.total_bytes / 1024 ** 3));
  const chip = x.cpu.model ?? "Apple Silicon";
  const chipLine =
    gb === null
      ? chip
      : x.cpu.physical_cores && x.cpu.performance_cores
        ? t("perf.card.chip", { chip, cores: x.cpu.physical_cores, performance: x.cpu.performance_cores, gb })
        : t("perf.card.chipShort", { chip, gb });
  const tagsOf = (id: string) => {
    const model = state.models?.asr.find((m) => m.id === id);
    if (!model) return null;
    // speed.json is the final pass's: as the real-time model only, it is 還沒測過.
    const speed = id === rec.final_asr.model ? model.speed : fastPathSpeed(model.speed);
    return t("perf.card.modelTags", { model: id, tags: joinList(modelTags(model.fit, speed).map((tag) => tag.text)) });
  };
  const ids = [...new Set([rec.fast_asr.model, rec.final_asr.model])];
  replace(
    el.perfCardFacts,
    h("li", {}, chipLine),
    h("li", {}, t("perf.card.models", { fast: rec.fast_asr.model, final: rec.final_asr.model })),
    ...ids.map((id) => tagsOf(id)).filter((line): line is string => line !== null).map((line) => h("li", {}, line)),
    ...rec.warnings.map((w) => h("li", { class: "warning" }, formatEngineMessage(w))),
    h("li", {}, t("perf.card.cpuOnly")),
  );
  if (!perfCardBusy.busy) el.perfCardApply.setAttribute("aria-disabled", String(!engineReady()));
}

const perfCardBusy = busyButton(el.perfCardApply, { onIdle: () => renderPerfCard() });

/** 「使用建議組合」 on the first card: the first run's apply, only if nothing was saved meanwhile. */
async function applyFromPerfCard(): Promise<void> {
  const report = state.perfCard;
  if (!report || isAriaDisabled(el.perfCardApply)) return;
  perfCardBusy.start(t("perf.card.applying"));
  try {
    const result = await api.applyRecommendation(true);
    if (result.applied !== null) {
      showAppliedSettings(result, false);
      state.firstRunSummary = { lazy: () => autoAppliedNotice(report.hardware, result.recommendation) };
    }
    state.perfCard = null;
    renderPerfCard();
    renderTranscriptEmpty();
    await savePerfNoticeSeen();
    await offerMissingModels();
    await checkRecommendation();
  } catch (e) {
    reportError("error.applyRecommendation", e);
  } finally {
    perfCardBusy.stop();
  }
}

/** `ui.performance_notice_seen`: the card is shown once (the app version that showed it). */
async function savePerfNoticeSeen(): Promise<void> {
  try {
    const { settings, revision } = await api.settingsSet({ ui: { performance_notice_seen: state.appVersion ?? "seen" } });
    adoptSettings(settings, revision);
  } catch (e) {
    reportError("error.saveDismissal", e);
  }
}

type PerfConfirmChoice = "start" | "recommended" | "cancel";

let perfConfirmAnswer: ((choice: PerfConfirmChoice) => void) | null = null;
let perfConfirmFocus: FocusReturn | null = null;

function answerPerfConfirm(choice: PerfConfirmChoice): void {
  const answer = perfConfirmAnswer;
  perfConfirmAnswer = null;
  if (el.perfConfirm.open) el.perfConfirm.close();
  perfConfirmFocus?.restore(el.perfConfirm);
  perfConfirmFocus = null;
  answer?.(choice);
}

/**
 * Before 開始 on this computer (③): when the combination has a model this
 * computer measured as 太慢, ask once — 仍要開始 or 改用建議組合; 「這個組合不要
 * 再問」 remembers it. It never blocks. Resolves true to go on starting.
 */
async function confirmSlowStart(): Promise<boolean> {
  // Already asking (the dialog is modal, but a notice's 開始 could still call in): not a second question.
  if (perfConfirmAnswer !== null) return false;
  const s = state.settings;
  if (!s || !state.models || !needsLocalModels(s.compute)) return true;
  const slow = slowModels(s.asr, state.models.asr);
  const key = comboKey(s.asr);
  if (!needsStartConfirm(slow, key, s.ui.performance_confirmed_combo)) return true;
  replace(
    el.perfConfirmModels,
    ...slow.map((m) =>
      h("li", {}, t("perf.confirm.measured", { path: t(m.path === "fast" ? "perf.path.fast" : "perf.path.final"), model: m.model })),
    ),
  );
  el.perfConfirmDontAsk.checked = false;
  perfConfirmFocus = rememberFocus(document, () => [el.start]);
  el.perfConfirm.showModal();
  // Like the other confirmations, the safe choice has focus (N6): Enter does not start a slow combination.
  el.perfConfirmRecommended.focus();
  const choice = await new Promise<PerfConfirmChoice>((resolve) => {
    perfConfirmAnswer = resolve;
  });
  if (choice === "recommended") {
    await applyRecommendation();
    return false;
  }
  if (choice === "start" && el.perfConfirmDontAsk.checked) {
    try {
      const { settings, revision } = await api.settingsSet({ ui: { performance_confirmed_combo: key } });
      adoptSettings(settings, revision);
    } catch (e) {
      // Starting matters more than remembering the answer: say it and go on.
      reportError("error.saveDismissal", e);
    }
  }
  return choice === "start";
}

/** ④: the load has been 跟不上 for a minute; one line under the load block, until the session ends. */
function renderLoadHelp(): void {
  const running = state.sessionState === "running";
  if (running) overStreak.observe(loadView(state.load).level, Date.now());
  el.loadHelp.hidden = !(running && overStreak.shown);
}

// ---------------------------------------------------------------- automatic recommendation

const previews = new Latest();

/** Saved settings changed: hide the offer and ignore previews still in flight. */
function forgetPreview(): void {
  previews.invalidate();
  state.preview = null;
  notices.removeByKey(NOTICE_KEYS.offer);
}

/**
 * First run (no settings file yet): wait for detection, apply the engine's
 * recommendation and say what was chosen. Never runs once the user has saved
 * a combination; failures keep the engine's safe defaults and say so.
 */
async function firstRunFlow(): Promise<void> {
  state.firstRunActive = true;
  const reviewAction = { id: "review", label: msg("firstRun.review"), run: () => void showPage("models") };
  try {
    const outcome = await runFirstRun(
      {
        detect: () => api.hardwareDetect(),
        apply: () => api.applyRecommendation(true),
        userChoseModels: () => state.userChoseModels,
        describe: describeError,
        // A new Mac sees the first card before anything is applied; its button applies (lib/perf.ts).
        defer: (report) =>
          showsFirstCard({
            isNew: true,
            appleSilicon: report.hardware.apple_silicon,
            seen: state.settings?.ui.performance_notice_seen ?? null,
          }),
      },
      state.settings ?? DEFAULT_SETTINGS,
    );
    switch (outcome.kind) {
      case "applied":
        state.hardware = outcome.report;
        showAppliedSettings(outcome.applied, false);
        // Not a notice any more (PLAN 修訂・新增): the checklist says what is still needed, and this line
        // under it what was chosen, in the current language (a lazy text, redrawn on a language switch).
        state.firstRunSummary = outcome.notice;
        await offerMissingModels();
        break;
      case "kept_defaults":
        if (outcome.report) state.hardware = outcome.report;
        renderHardware();
        notices.add({ kind: "error", key: NOTICE_KEYS.firstRun, text: outcome.notice, actions: [reviewAction] });
        // A timed-out apply may still have been written: show what is saved.
        await reloadSettings();
        break;
      case "deferred":
        state.hardware = outcome.report;
        state.perfCard = outcome.report;
        renderHardware();
        renderPerfCard();
        // The card's 詳細 lists each recommended model's memory and speed labels from models.list.
        void refreshModels().then(renderPerfCard);
        break;
      case "skipped":
        break;
    }
  } finally {
    state.firstRunActive = false;
  }
  await checkRecommendation();
}

/** Re-reads the saved settings into the UI (form edits are kept). */
async function reloadSettings(): Promise<void> {
  try {
    const { settings, revision } = await api.settingsGet();
    fillCombo(adoptSettings(settings, revision));
    renderModels();
  } catch (e) {
    reportError("error.readSettings", e);
  }
}

/**
 * Asks the engine whether applying its recommendation would change the saved
 * settings, and shows or hides the offer. Background check: a failure is
 * logged, not shown (the models page reports detection problems itself).
 */
async function checkRecommendation(): Promise<void> {
  if (!engineReady() || state.firstRunActive) return;
  const token = previews.next();
  let preview: RecommendationPreview;
  try {
    preview = await api.previewRecommendation();
  } catch (e) {
    console.error("settings.preview_recommendation failed:", describeError(e), e);
    return;
  }
  if (!previews.isCurrent(token)) return;
  state.preview = preview;
  renderOffer();
  renderCurrent();
}

/**
 * The startup reminder to download the GPU acceleration component (lib/gpu-reminder.ts):
 * an NVIDIA machine without cuBLAS recognises on the CPU until the user accepts the
 * NVIDIA license on the Models page. Shown again on every launch until it is installed
 * or the user picks "don't remind me".
 */
function renderGpuReminder(): void {
  const runtime = state.models?.gpu_runtime ?? null;
  const show = showGpuReminder({
    remote: !needsLocalModels(computeSettings()),
    runtimeMissing:
      state.preview?.recommendation.gpu_runtime_missing ?? state.hardware?.recommendation.gpu_runtime_missing ?? null,
    runtime,
    downloading: state.downloads.get(runtime?.id ?? GPU_RUNTIME_ID)?.state === "downloading",
    dismissed: state.settings?.ui.gpu_reminder_dismissed ?? false,
    closed: state.gpuReminderClosed,
  });
  if (!show) {
    notices.removeByKey(NOTICE_KEYS.gpuReminder);
    return;
  }
  if (notices.byKey(NOTICE_KEYS.gpuReminder)) return;
  // A suggestion: the 「模型」 dot and the models page card show it, never the notice bar (PLAN 修訂・提醒).
  notices.add(
    gpuReminderNotice(
      () => void openGpuRuntime(),
      () => void dismissGpuReminder(),
      () => {
        state.gpuReminderClosed = true;
        renderCurrent();
      },
    ),
  );
}

/** "前往模型頁": the Models page, scrolled to the GPU acceleration component and its license. */
async function openGpuRuntime(): Promise<void> {
  const loaded = showPage("models");
  const reveal = () => {
    // Centred: the block and its consent box are seen together, not cut at the top edge.
    el.gpuBlock.scrollIntoView({ block: "center" });
    const target =
      el.gpuRuntime.querySelector<HTMLInputElement>("#gpu-eula-consent") ?? el.gpuRuntime.querySelector<HTMLElement>("button");
    target?.focus({ preventScroll: true });
  };
  reveal();
  // The page grows while the models list and the recommendation load; show the block again after.
  await loaded;
  reveal();
}

/** "不要再提醒": saved in the settings' opaque `ui` object, so it holds across launches. */
async function dismissGpuReminder(): Promise<void> {
  state.gpuReminderClosed = true;
  notices.removeByKey(NOTICE_KEYS.gpuReminder);
  renderCurrent();
  try {
    const { settings, revision } = await api.settingsSet({ ui: { gpu_reminder_dismissed: true } });
    adoptSettings(settings, revision);
  } catch (e) {
    reportError("error.saveDismissal", e);
  }
}

/** The device 自動 uses on this computer now: the recommendation's (models-page.ts deviceText). */
function autoDevice(): string | null {
  return state.preview?.recommendation.final_asr.device ?? state.hardware?.recommendation.final_asr.device ?? null;
}

function renderOffer(): void {
  renderGpuReminder();
  const preview = state.preview;
  const dismissed = state.settings?.ui.dismissed_recommendations ?? [];
  const remote = !needsLocalModels(computeSettings());
  const settings = state.settings;
  // The first card on a new Mac already offers the recommendation (lib/perf.ts): not twice.
  if (
    state.perfCard !== null ||
    !preview ||
    !shouldOfferRecommendation(preview, dismissed, remote, settings, autoDevice()) ||
    state.closedOffers.has(preview.fingerprint)
  ) {
    notices.removeByKey(NOTICE_KEYS.offer);
    return;
  }
  // Already showing this one: leave it where it is.
  if (notices.byKey(NOTICE_KEYS.offer)?.tag === preview.fingerprint) return;
  notices.add(
    offerNotice(
      preview.fingerprint,
      () => offerText(preview, settings),
      () => void applyRecommendation(),
      () => void dismissOffer(preview.fingerprint),
      () => {
        state.closedOffers.add(preview.fingerprint);
        renderCurrent();
      },
    ),
  );
}

/** "不要再提醒": remembered per recommendation in the settings' opaque `ui` object. */
async function dismissOffer(fingerprint: string): Promise<void> {
  notices.removeByKey(NOTICE_KEYS.offer);
  state.closedOffers.add(fingerprint);
  renderCurrent();
  const current = state.settings?.ui.dismissed_recommendations ?? [];
  try {
    const { settings, revision } = await api.settingsSet({ ui: { dismissed_recommendations: dismissedWith(current, fingerprint) } });
    adoptSettings(settings, revision);
  } catch (e) {
    reportError("error.saveDismissal", e);
  }
}

/**
 * Refreshes the model list and, if a chosen ASR model is not downloaded yet,
 * offers to download exactly those (never automatically: they are GB-sized).
 * Returns whether anything is missing.
 */
async function offerMissingModels(): Promise<boolean> {
  if (!state.settings || !engineReady()) return false;
  // Remote compute: the models are on the compute host, so none is missing here.
  if (!needsLocalModels(state.settings.compute)) return false;
  try {
    state.models = await api.modelsList();
  } catch (e) {
    reportError("error.readModels", e);
    return false;
  }
  renderModels();
  // The checklist's model row offers the download (lib/ready-checklist.ts), not a notice.
  renderTranscriptEmpty();
  return missingModels(state.settings.asr, state.models.asr).length > 0;
}

/**
 * `session.start` reported `model_not_downloaded`: download the chosen ASR
 * models that are missing and start again. Returns whether any were found.
 */
async function downloadMissingThenStart(): Promise<boolean> {
  if (!state.settings || !engineReady()) return false;
  try {
    state.models = await api.modelsList();
  } catch (e) {
    reportError("error.readModels", e);
    return false;
  }
  renderModels();
  const items = asrStartItems();
  if (items.length) startFlow.begin(items);
  return items.length > 0;
}

/** The checklist's 「下載」: the chosen speech models that are not downloaded (and not on their way). */
function downloadMissingModels(): void {
  if (!state.settings || !state.models) return;
  for (const m of missingModels(state.settings.asr, state.models.asr)) {
    if (state.downloads.get(m.id)?.state === "downloading") continue;
    void downloadModel(m.id);
  }
  renderTranscriptEmpty();
}

// ---------------------------------------------------------------- models page: GPU runtime

/**
 * Redraws `container` without dropping the keyboard focus: progress events
 * rebuild the rows every fraction of a second, and a focused 取消 or 下載 must
 * stay focused (the same control of the same row, by id or class).
 */
function keepFocusIn(container: HTMLElement, render: () => void): void {
  const active = document.activeElement;
  if (!(active instanceof HTMLElement) || !container.contains(active)) {
    render();
    return;
  }
  const row = active.closest<HTMLElement>("[data-model]")?.dataset.model ?? null;
  const id = active.id || null;
  const cls = Array.from(active.classList).find((c) => c !== "ghost" && c !== "primary" && c !== "link-button") ?? null;
  render();
  if (active.isConnected) return;
  const scope = row ? container.querySelector<HTMLElement>(`[data-model="${CSS.escape(row)}"]`) : container;
  const target =
    (id ? document.getElementById(id) : null) ??
    (cls ? scope?.querySelector<HTMLElement>(`.${CSS.escape(cls)}`) : null) ??
    scope?.querySelector<HTMLElement>("button, input") ??
    null;
  target?.focus({ preventScroll: true });
}

/** The engine's words of a failure, folded under 「詳細資料」 (M3); null when it sent none. */
function detailsOf(raw: string | null): HTMLElement | null {
  const text = downloadErrorDetails(raw);
  if (text === null) return null;
  return h("details", { class: "error-details" }, h("summary", {}, t("notice.details")), h("p", { class: "url" }, text));
}

/** A row's or block's failed download: one plain sentence with the next step, the original under 詳細資料. */
function downloadErrorLine(key: "gpu.failed" | "asr.downloadFailed", p: DownloadProgressEvent): HTMLElement {
  const reason = downloadErrorText(p.error, p.code);
  return h(
    "div",
    { class: "download-error" },
    h("p", { class: "field-error" }, key === "gpu.failed" ? t(key, { reason }) : t(key, { error: reason })),
    detailsOf(p.error),
  );
}

/** The 取消 of a download in progress (shared by every download on this page, M8). */
function cancelButton(model: string, kind: DownloadKind, label: string): HTMLButtonElement {
  const key = `${kind}:${model}`;
  const cancelling = state.cancelling.has(key);
  const button = h(
    "button",
    { type: "button", class: "ghost cancel-download", "aria-label": label, "aria-disabled": String(cancelling), "aria-busy": String(cancelling) },
    t("asr.cancel"),
  );
  button.addEventListener("click", () => {
    if (isAriaDisabled(button)) return;
    button.setAttribute("aria-disabled", "true");
    button.setAttribute("aria-busy", "true");
    void cancelDownload(model, kind);
  });
  return button;
}

/** `models.cancel_download`; the download's last event (code `cancelled`) updates the row and ends 取消中. */
async function cancelDownload(model: string, kind: DownloadKind): Promise<void> {
  const key = `${kind}:${model}`;
  state.cancelling.add(key);
  try {
    // false: it had just finished; its last event has arrived or is on its way.
    if (!(await api.modelsCancelDownload(model, kind))) state.cancelling.delete(key);
  } catch (e) {
    state.cancelling.delete(key);
    reportError("error.cancelDownload", e);
  }
}

/**
 * M4: the GPU acceleration component in plain words — what it does and its
 * size, the NVIDIA license to agree to, why 下載 waits, a failure that keeps
 * the agreement ticked, and while downloading what happens next and 取消. The
 * package, version and license name fold under 技術細節. The block only shows
 * where it applies (an NVIDIA card on Windows or Linux).
 */
function renderGpuRuntime(): void {
  keepFocusIn(el.gpuRuntime, drawGpuRuntime);
}

function drawGpuRuntime(): void {
  const rt = state.models?.gpu_runtime ?? null;
  const hw = state.hardware?.hardware ?? null;
  el.gpuBlock.hidden = state.models !== null && !showsGpuRuntime(hw, rt);
  if (!rt) {
    replace(el.gpuRuntime, h("p", { class: "gpu-state rail-hint" }, t("common.loading")));
    return;
  }
  if (!rt.supported) {
    replace(el.gpuRuntime, h("p", { class: "gpu-state" }, t("gpu.unsupported")));
    return;
  }
  const pkg = [rt.package ?? "nvidia-cublas-cu12", rt.version].filter(Boolean).join(" ");
  const size = rt.download_bytes ? t("gpu.sizeApprox", { size: formatBytes(rt.download_bytes) }) : t("gpu.sizeUnknown");
  const tech = (...extra: (HTMLElement | null)[]) =>
    h(
      "details",
      { class: "advanced gpu-tech" },
      h("summary", {}, t("gpu.tech")),
      h("p", { class: "field-help" }, t("gpu.consentNotice", { package: pkg, size, license: rt.license ?? "NVIDIA CUDA EULA" })),
      rt.license_url ? h("p", { class: "field-help url" }, rt.license_url) : null,
      ...extra,
    );
  const progress = state.downloads.get(rt.id);
  if (progress?.state === "downloading") {
    const finishing = progress.total_bytes > 0 && progress.downloaded_bytes >= progress.total_bytes;
    replace(
      el.gpuRuntime,
      h("p", { class: "gpu-state" }, t("gpu.downloadingNote")),
      h(
        "div",
        { class: "progress" },
        h("progress", {
          max: 100,
          value: percent(progress.downloaded_bytes, progress.total_bytes),
          "aria-label": t("gpu.progressLabel"),
        }),
        h("span", {}, finishing ? t("gpu.finishing") : progressText(progress.downloaded_bytes, progress.total_bytes)),
        finishing ? null : cancelButton(rt.id, "gpu_runtime", t("gpu.cancel")),
      ),
    );
    return;
  }
  if (rt.installed) {
    const what = [rt.package ?? "cuBLAS", rt.version].filter(Boolean).join(" ");
    replace(
      el.gpuRuntime,
      h("p", { class: "gpu-state" }, rt.cublas_available ? t("gpu.installedPlain") : t("gpu.noCublas")),
      tech(h("p", { class: "field-help url" }, rt.path ? t("gpu.installedAt", { what, path: rt.path }) : t("gpu.installed", { what }))),
    );
    return;
  }

  const read = h("button", { type: "button", class: "ghost" }, t("gpu.readLicense"));
  read.addEventListener("click", () => void openEula());
  const consent = h("input", { type: "checkbox", id: "gpu-eula-consent" });
  consent.checked = state.gpuLicenseAccepted;
  const failed = progress?.state === "error" && progress.code !== "cancelled";
  const download = h(
    "button",
    { type: "button", class: "primary", id: "gpu-download", "aria-describedby": "gpu-download-why" },
    failed ? t("common.redownload") : t("gpu.download"),
  );
  const why = h("p", { class: "field-help", id: "gpu-download-why" });
  const sync = () => {
    const blocked = gpuDownloadBlocked(state.gpuLicenseAccepted, engineReady());
    download.setAttribute("aria-disabled", String(blocked !== null));
    why.textContent = blocked === "consent" ? t("gpu.needConsent") : blocked === "engine" ? t("gpu.needEngine") : "";
    why.hidden = blocked === null;
  };
  consent.addEventListener("change", () => {
    state.gpuLicenseAccepted = consent.checked;
    sync();
  });
  download.addEventListener("click", () => {
    if (isAriaDisabled(download)) {
      // Pressed while it waits: say so where the eye is, and take the user to the checkbox.
      if (gpuDownloadBlocked(state.gpuLicenseAccepted, engineReady()) === "consent") consent.focus();
      return;
    }
    void downloadGpuRuntime();
  });
  sync();
  const note = state.rowNotes.get(rt.id);
  replace(
    el.gpuRuntime,
    h("p", { class: "gpu-state" }, t("gpu.intro", { size })),
    failed && progress ? downloadErrorLine("gpu.failed", progress) : null,
    note ? h("p", { class: `row-note`, "data-tone": note.tone, role: "status" }, resolveText(note.text)) : null,
    h("label", { class: "consent", for: "gpu-eula-consent" }, consent, h("span", {}, t("gpu.agree"))),
    h("div", { class: "gpu-actions" }, download, canOpenLicenseUrl(rt.license_url) ? read : null),
    why,
    tech(),
  );
}

async function openEula(): Promise<void> {
  try {
    await api.openNvidiaEula();
  } catch (e) {
    reportError("error.openEula", e);
  }
}

async function downloadGpuRuntime(): Promise<void> {
  // The engine refuses without the flag too; this keeps the button honest.
  if (!state.gpuLicenseAccepted) return;
  const id = state.models?.gpu_runtime.id ?? GPU_RUNTIME_ID;
  state.rowNotes.delete(id);
  state.downloads.set(id, { model: id, kind: "gpu_runtime", downloaded_bytes: 0, total_bytes: 0, state: "downloading", error: null, code: null });
  renderGpuRuntime();
  // Focus was on 下載, which the progress replaced: keep it in the block (on 取消).
  el.gpuRuntime.querySelector<HTMLButtonElement>(".cancel-download")?.focus();
  try {
    await api.modelsDownload(id, true);
  } catch (e) {
    const code = engineCode(e);
    if (code === "download_in_progress") {
      // Already running (e.g. started before a page reload); progress events follow.
      confirmNotice({ lazy: () => describeError(e) });
      return;
    }
    state.downloads.delete(id);
    reportError("error.downloadGpuRuntime", e);
    if (code === "gpu_runtime_unsupported") void loadModels();
    renderGpuRuntime();
  }
}

/**
 * A failed download's 「重新下載」 in the notice bar (N3). The GPU component needs the NVIDIA license accepted
 * on the models page; without it the button takes the user there instead.
 */
function redownloadFromNotice(what: NoticeText, model: string): void {
  notices.removeByKey(downloadFailedKey(what));
  if (model !== GPU_RUNTIME_ID) {
    void downloadModel(model);
  } else if (state.gpuLicenseAccepted) {
    void downloadGpuRuntime();
  } else {
    void openGpuRuntime();
  }
}

/** The ASR layer will not retry CUDA in this engine process: restart it when safe. */
function onGpuRuntimeInstalled(): void {
  // The agreement was for this download; another one asks again.
  state.gpuLicenseAccepted = false;
  const others = Array.from(state.downloads.values()).filter(
    (d) => d.state === "downloading" && d.model !== GPU_RUNTIME_ID,
  ).length;
  if (afterGpuRuntimeInstalled(sessionActive(), others) === "restart") {
    confirmNotice(msg("gpu.installedRestarting"));
    void restartEngine();
    return;
  }
  confirmNotice(msg("gpu.installedBusy"), {
    autoDismiss: false,
    actions: [{ id: "restart", label: msg("engine.restart"), run: () => void restartEngine() }],
  });
  void loadModels();
}

// ---------------------------------------------------------------- models page: lists

/** "Downloaded", the space it takes, and Delete with an in-page confirmation (F7). */
function downloadedCell(model: AsrModel): HTMLElement {
  const offer = deleteOffer(model, {
    fastModel: state.settings?.asr.fast_model ?? null,
    finalModel: state.settings?.asr.final_model ?? null,
    sessionActive: sessionActive(),
    downloading: state.downloads.get(model.id)?.state === "downloading",
    deleting: state.deleting.has(model.id),
    engineReady: engineReady(),
  });
  const wrap = h(
    "div",
    { class: "model-state" },
    h("span", { class: "ok" }, t("asr.downloaded")),
    model.disk_bytes === null ? null : h("span", { class: "model-disk" }, t("asr.diskUse", { size: formatBytes(model.disk_bytes) })),
  );
  if (!offer) return wrap;
  // A confirmation interrupted by a block (session start, engine restart) is dropped,
  // so it never reappears without a click.
  if (state.confirmDelete === model.id && offer.blocked !== null) state.confirmDelete = null;
  if (state.confirmDelete === model.id) {
    const yes = h("button", { type: "button", class: "danger" }, t("asr.deleteYes"));
    yes.addEventListener("click", () => void deleteModel(model));
    const no = h("button", { type: "button", class: "ghost" }, t("asr.deleteNo"));
    const cancel = () => {
      state.confirmDelete = null;
      renderModels();
      focusRow(model.id, ".delete-model");
    };
    no.addEventListener("click", cancel);
    const box = h(
      "div",
      { class: "delete-confirm", role: "group" },
      h("p", {}, deleteConfirmText(model, offer)),
      h("div", { class: "gpu-actions" }, yes, no),
    );
    // Esc answers 取消, like the other in-place confirmations (N7).
    box.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      cancel();
    });
    wrap.append(box);
    return wrap;
  }
  const del = h(
    "button",
    {
      type: "button",
      class: "ghost delete-model",
      title: offer.blocked ? deleteBlockedText(offer.blocked) : null,
      "aria-label": t("asr.deleteLabel", { model: model.id }),
    },
    offer.blocked === "deleting" ? t("asr.deleting") : t("asr.delete"),
  );
  // aria-disabled, not disabled: focus stays on it while 正在刪除 (X-01, M15).
  del.setAttribute("aria-disabled", String(offer.blocked !== null));
  del.addEventListener("click", () => {
    if (isAriaDisabled(del)) return;
    state.confirmDelete = model.id;
    state.rowNotes.delete(model.id);
    renderModels();
    // Keyboard users land on the safe choice (only when it opens, not on every redraw).
    el.asrModels.querySelector<HTMLButtonElement>(".delete-confirm .ghost")?.focus();
  });
  wrap.append(del);
  return wrap;
}

/** Puts focus back on a row's control after the row was redrawn (M15); the table's heading if the row is gone. */
function focusRow(id: string, selector: string): void {
  const row = el.asrModels.querySelector<HTMLElement>(`tr[data-model="${CSS.escape(id)}"]`);
  const target = row?.querySelector<HTMLElement>(selector) ?? row?.querySelector<HTMLElement>("button");
  if (target) target.focus();
  else el.pages.models.querySelector<HTMLElement>("h1")?.focus();
}

/** `models.delete` after the user confirmed; the list is reloaded either way and the row says how it went. */
async function deleteModel(model: AsrModel): Promise<void> {
  state.confirmDelete = null;
  state.deleting.add(model.id);
  renderModels();
  focusRow(model.id, ".delete-model");
  try {
    const result = await api.modelsDelete(model.id);
    const size = formatBytes(result.freed_bytes);
    // M2/M15: the row says it; elsewhere a confirmation does.
    state.rowNotes.set(model.id, { text: msg("asr.deletedNow", { size }), tone: "ok", details: null });
    confirmNotice(msg("asr.deleted", { model: result.model, size }), { hideOnPages: ["models"] });
  } catch (e) {
    // model_not_downloaded / model_in_use / unknown_model have their own sentences;
    // the reload below shows the list as the engine sees it now.
    state.rowNotes.set(model.id, { text: msg("asr.failedNow", { reason: { lazy: () => describeError(e) } }), tone: "bad", details: null });
    console.error("models.delete failed:", describeError(e), e);
  } finally {
    state.deleting.delete(model.id);
  }
  try {
    state.models = await api.modelsList();
  } catch (e) {
    reportError("error.readModels", e);
  }
  renderModels();
  renderTranscriptEmpty();
  // M15: the row was rebuilt; its 下載 (or 刪除 when it failed) takes the focus back.
  focusRow(model.id, ".download-model, .delete-model");
}

function downloadCell(model: AsrModel): HTMLElement {
  const progress = state.downloads.get(model.id);
  const note = state.rowNotes.get(model.id);
  const noteLine = note
    ? h("p", { class: "row-note", "data-tone": note.tone, role: "status" }, resolveText(note.text))
    : null;
  if (progress && progress.state === "downloading") {
    return h(
      "div",
      { class: "progress" },
      h("progress", {
        max: 100,
        value: percent(progress.downloaded_bytes, progress.total_bytes),
        "aria-label": t("asr.progressLabel", { model: model.id }),
      }),
      h("span", {}, progressText(progress.downloaded_bytes, progress.total_bytes)),
      cancelButton(model.id, "asr", t("asr.cancelLabel", { model: model.id })),
    );
  }
  if (model.downloaded) {
    const cell = downloadedCell(model);
    if (noteLine) cell.prepend(noteLine);
    return cell;
  }
  const wrap = h("div", { class: "model-state" });
  const failed = progress?.state === "error" && progress.code !== "cancelled";
  if (failed && progress) wrap.append(downloadErrorLine("asr.downloadFailed", progress));
  else if (noteLine) wrap.append(noteLine);
  const button = h(
    "button",
    {
      type: "button",
      class: "ghost download-model",
      "aria-label": t(failed ? "asr.redownloadLabel" : "asr.downloadLabel", { model: model.id }),
    },
    failed ? t("common.redownload") : t("asr.download"),
  );
  // Downloads wait while the download folder moves (the models page says so, renderModelsStorageNote).
  button.setAttribute("aria-disabled", String(!engineReady() || storageMoving()));
  button.addEventListener("click", () => {
    if (isAriaDisabled(button)) return;
    void downloadModel(model.id).then(() => focusRow(model.id, ".cancel-download, .download-model"));
  });
  wrap.append(button);
  return wrap;
}

function roleNames(roles: readonly string[]): string {
  return joinList(roles.map((r) => (r === "fast" ? t("role.fast") : t("role.final"))));
}

/**
 * The memory and speed labels of a model on this computer (hardware.md 效能告知), plus why a chosen one is
 * too slow. The measurement is the final pass's: a model chosen only for the real-time slot is 還沒測過.
 */
function fitCell(model: AsrModel, chosen: boolean, onlyFast: boolean): HTMLElement {
  const speed = onlyFast ? fastPathSpeed(model.speed) : model.speed;
  const tags = modelTags(model.fit, speed);
  return h(
    "div",
    { class: "perf-tags" },
    ...tags.map((tag) => h("span", { class: "perf-tag", "data-kind": tag.kind, "data-tone": tag.tone }, tag.text)),
    chosen && speed?.measured && speed.speed_fit === "over"
      ? h("p", { class: "field-help perf-over" }, t("perf.overReason", { model: model.id }))
      : null,
  );
}

function renderModels(): void {
  // The checklist's model row reads the same list and the saved combination.
  renderTranscriptEmpty();
  const m = state.models;
  const s = state.settings;
  renderModelsRemote();
  renderGpuRuntime();
  renderGpuReminder();
  renderFurigana();
  renderSpeakers();
  renderComboOpen();
  if (!m) {
    replace(el.asrModels, h("tr", {}, h("td", { colspan: 4 }, t("common.loading"))));
    renderTranslationPickers();
    return;
  }
  keepFocusIn(el.asrModels, () => replace(
    el.asrModels,
    ...m.asr.map((model) => {
      const uses: string[] = [];
      if (s?.asr.fast_model === model.id) uses.push(t("role.fast"));
      if (s?.asr.final_model === model.id) uses.push(t("role.final"));
      const about = [
        asrDescription(model.id, model.speed_tier),
        model.no_speech_reliable === false ? t("asr.noSpeech") : null,
        t("asr.licenseNote", { license: model.license }),
      ].filter((x): x is string => x !== null);
      return h(
        "tr",
        { "data-model": model.id },
        h(
          "td",
          {},
          h("span", { class: "model-id" }, model.id),
          uses.length ? h("span", { class: "tag" }, t("asr.inUse", { roles: joinList(uses) })) : null,
          model.recommended_for.length
            ? h("span", { class: "tag tag-quiet" }, t("common.recommendedFor", { roles: roleNames(model.recommended_for) }))
            : null,
          h(
            "p",
            { class: "model-about", title: model.no_speech_reliable === false ? t("asr.noSpeechHelp") : null },
            about.join(t("common.clauseSeparator")),
          ),
        ),
        h("td", { class: "num" }, formatBytes(model.size_bytes)),
        h("td", {}, fitCell(model, uses.length > 0, s?.asr.fast_model === model.id && s.asr.final_model !== model.id)),
        h("td", {}, downloadCell(model)),
      );
    }),
  ));
  renderTranslationModels();
  renderComboOptions();
  renderTranslationGuide();
  renderCurrent();
}

// ---------------------------------------------------------------- models page: translation models (M9)

/** The approximate download of a translation model: the engine's weights size (hardware.md, approx_vram_gb × 10⁹). */
function pullSize(model: { approx_vram_gb: number | null }): string | null {
  return model.approx_vram_gb === null ? null : formatBytes(model.approx_vram_gb * 1e9);
}

/**
 * Each translation model with what can be done about it: 「下載到 Ollama（約
 * 6.6 GB）」 with progress and 取消, 使用中, and its license page as a link (M9).
 */
function renderTranslationModels(): void {
  keepFocusIn(el.trPresets, drawTranslationModels);
}

function drawTranslationModels(): void {
  const m = state.models;
  if (!m) return;
  // `tr`, not `t`: `t` is the translation function.
  const tr = m.translation;
  const s = state.settings;
  const installed = tr.models.filter((x) => x.installed === true).length;
  el.trSource.textContent = !tr.server.reachable
    ? t("tr.offline")
    : tp(tr.server.is_local ? "tr.installedCountLocal" : "tr.installedCount", installed, { url: tr.server.base_url });
  const canPull = tr.server.reachable && engineReady();
  replace(
    el.trPresets,
    ...tr.models.map((p) => {
      const uses: string[] = [];
      if (s?.translation.enabled && s.translation.fast_model === p.name) uses.push(t("role.fast"));
      if (s?.translation.enabled && s.translation.final_model === p.name) uses.push(t("role.final"));
      const pull = state.translationPulls.get(p.name);
      const note = state.translationNotes.get(p.name);
      let action: HTMLElement | null = null;
      if (pull?.state === "downloading") {
        action = h(
          "span",
          { class: "progress" },
          h("progress", {
            max: 100,
            value: percent(pull.downloaded_bytes, pull.total_bytes),
            "aria-label": t("tr.pullingLabel", { model: p.name }),
          }),
          h("span", {}, pull.total_bytes > 0 ? progressText(pull.downloaded_bytes, pull.total_bytes) : t("tr.pulling", { percent: 0 })),
          cancelButton(p.name, "translation", t("tr.pullCancelLabel", { model: p.name })),
        );
      } else if (p.installed === false && canPull) {
        const size = pullSize(p);
        const button = h(
          "button",
          { type: "button", class: "ghost pull-model", "aria-label": t("tr.pullLabel", { model: p.name }) },
          size ? t("tr.pull", { size }) : t("tr.pullNoSize"),
        );
        button.addEventListener("click", () => void pullTranslation(p.name));
        action = button;
      }
      let license: HTMLElement | null = null;
      if (canOpenTranslationLicense(p.license_url)) {
        const url = p.license_url;
        license = h(
          "button",
          { type: "button", class: "link-button", "aria-label": t("tr.licenseLinkLabel", { model: p.label }) },
          t("tr.licenseLink"),
        );
        license.addEventListener("click", () => void openTranslationLicense(url));
      } else if (p.license_url) {
        license = h("span", { class: "preset-meta url" }, p.license_url);
      }
      return h(
        "li",
        { "data-model": p.name },
        h("span", { class: "preset-name" }, p.label),
        p.label !== p.name ? h("span", { class: "preset-meta" }, p.name) : null,
        uses.length ? h("span", { class: "tag" }, t("tr.inUse", { roles: joinList(uses) })) : null,
        p.recommended_for.length
          ? h("span", { class: "tag tag-quiet" }, t("common.recommendedFor", { roles: roleNames(p.recommended_for) }))
          : null,
        p.commercial_use === false ? h("span", { class: "tag tag-warn" }, t("tr.nonCommercial")) : null,
        p.excluded_regions.length
          ? h("span", { class: "tag tag-warn" }, t("tr.regionExcluded", { regions: regionNames(p.excluded_regions) }))
          : null,
        aboutLine(translationDescription(p.name)),
        h(
          "span",
          { class: "preset-meta" },
          p.known ? t("tr.license", { license: p.license ?? t("common.unknown") }) : t("tr.unlisted"),
        ),
        license,
        p.approx_vram_gb === null
          ? null
          : h("span", { class: "preset-meta" }, t("common.approxGb", { gb: p.approx_vram_gb.toFixed(1) })),
        h(
          "span",
          { class: "preset-meta" },
          p.installed === null ? t("tr.stateUnknown") : p.installed ? t("tr.stateInstalled") : t("tr.stateMissing"),
        ),
        action,
        note
          ? h(
              "div",
              { class: "row-note-block" },
              h("p", { class: "row-note", "data-tone": note.tone, role: "status" }, resolveText(note.text)),
              detailsOf(note.details),
            )
          : null,
      );
    }),
  );
}

/** A translation model's one-line description on its own line of a list row; nothing for an unknown model. */
function aboutLine(text: string | null): HTMLElement | null {
  return text === null ? null : h("p", { class: "model-about" }, text);
}

/** The line under a translation menu that says what the chosen model is good at (hidden when unknown). */
function showTranslationAbout(about: HTMLElement, model: string): void {
  const text = translationDescription(model);
  about.textContent = text ?? "";
  about.hidden = text === null;
}

async function openTranslationLicense(url: string): Promise<void> {
  try {
    await api.openTranslationLicense(url);
  } catch (e) {
    reportError("error.openLicense", e);
  }
}

/** `models.pull_translation`: Ollama downloads it; progress comes as `download_progress` (kind translation). */
async function pullTranslation(model: string): Promise<void> {
  if (!engineReady() || state.translationPulls.get(model)?.state === "downloading") return;
  state.translationNotes.delete(model);
  state.translationPulls.set(model, { model, kind: "translation", downloaded_bytes: 0, total_bytes: 0, state: "downloading", error: null, code: null });
  renderTranslationModels();
  renderComboAfter();
  try {
    await api.modelsPullTranslation(model);
  } catch (e) {
    const code = engineCode(e);
    if (code === "download_in_progress") return; // progress events follow
    state.translationPulls.delete(model);
    state.translationNotes.set(model, {
      text: code === "pull_unsupported" ? msg("tr.pullUnsupported") : msg("tr.pullFailed", { reason: { lazy: () => describeError(e) } }),
      tone: "bad",
      details: null,
    });
    renderTranslationModels();
    renderComboAfter();
  }
}

/** A translation pull's `download_progress`: the row follows it; when done, the list is read again. */
function onTranslationPull(p: DownloadProgressEvent): void {
  if (p.state === "done") {
    state.translationPulls.delete(p.model);
    state.translationNotes.set(p.model, { text: msg("tr.pullDone"), tone: "ok", details: null });
    void loadModels();
  } else if (p.state === "error") {
    state.translationPulls.delete(p.model);
    state.translationNotes.set(p.model, {
      text: msg("tr.pullFailed", { reason: { lazy: () => downloadErrorText(p.error, p.code) } }),
      tone: p.code === "cancelled" ? "ok" : "bad",
      details: p.code === "cancelled" ? null : p.error,
    });
  } else {
    state.translationPulls.set(p.model, p);
  }
  renderTranslationModels();
  renderComboAfter();
}

/**
 * After 套用 in the custom combination (M9): a chosen translation model that is
 * not on Ollama yet says so with its size and 「現在下載」, instead of surprising
 * the user with a 6.6 GB download at 開始.
 */
function renderComboAfter(): void {
  const s = state.settings;
  const models = state.models?.translation;
  if (!s || !models || !s.translation.enabled || !models.server.reachable || !state.comboShowMissing) {
    el.comboAfter.hidden = true;
    return;
  }
  const chosen = [...new Set([s.translation.fast_model, s.translation.final_model])].filter((name) => name !== "");
  const missing = models.models.filter(
    (p) => chosen.includes(p.name) && p.installed === false && state.translationPulls.get(p.name)?.state !== "downloading",
  );
  el.comboAfter.hidden = missing.length === 0;
  replace(
    el.comboAfter,
    ...missing.map((p) => {
      const size = pullSize(p);
      const button = h("button", { type: "button", class: "ghost", "aria-label": t("tr.pullLabel", { model: p.name }) }, t("tr.pullNow"));
      button.disabled = !engineReady();
      button.addEventListener("click", () => void pullTranslation(p.name));
      return h(
        "p",
        { class: "field-help" },
        size ? t("tr.missingAfterSave", { model: p.name, size }) : t("tr.missingAfterSaveNoSize", { model: p.name }),
        " ",
        button,
      );
    }),
  );
}

// ---------------------------------------------------------------- translation server guide

/** The guide that applies now (lib/translation-guide.ts), or null. */
function currentGuide(): GuideView | null {
  // Remote compute translates on the compute host; this computer's translation server does not matter.
  if (!needsLocalModels(state.settings?.compute)) return null;
  const server = state.models?.translation.server ?? state.hardware?.hardware.translation_server ?? null;
  return translationGuide(
    {
      translationEnabled: showsTranslation(),
      server,
      startBlockedUnreachable: startFlow.state.blocker === "server_unreachable",
    },
    state.settings?.translation.base_url ?? DEFAULT_SETTINGS.translation.base_url,
  );
}

/**
 * "Install Ollama" / "Use original only" when the translation server cannot be
 * reached: on the settings page, and once as a notice each time it appears, so
 * it is seen before starting.
 */
function renderTranslationGuide(): void {
  const guide = currentGuide();
  el.guide.hidden = guide === null;
  renderModelsTranslationGuide(guide);
  if (!guide) {
    state.guideShown = false;
    notices.removeByKey(NOTICE_KEYS.guide);
    return;
  }
  // The guide says the same in the interface language; the engine's raw text stays in diagnostics.
  notices.removeByKey(NOTICE_KEYS.engineTranslationLog);
  const text = t(guide.offerInstall ? "guide.local" : "guide.remote", { url: guide.url });
  el.guideText.textContent = text;
  el.guideInstall.hidden = !guide.offerInstall;
  el.guideRecheck.disabled = !engineReady();
  el.guideOriginal.disabled = !engineReady() || state.translationBusy;
  if (state.guideShown) return;
  state.guideShown = true;
  const actions: NoticeAction[] = [
    ...(guide.offerInstall ? [{ id: "install", label: msg("guide.install"), run: () => void openOllamaDownload() }] : []),
    { id: "original-only", label: msg("guide.originalOnly"), run: () => void changeShowTranslation(false) },
  ];
  // Translation cannot work until this is solved: an error, so it is neither pushed out nor closed by itself.
  notices.add({
    kind: "error",
    key: NOTICE_KEYS.guide,
    text: msg(guide.offerInstall ? "guide.local" : "guide.remote", { url: guide.url }),
    actions,
  });
}

/** The same guide inside the models page's 翻譯模型 block, where the missing list is (M9). */
function renderModelsTranslationGuide(guide: GuideView | null): void {
  el.trGuide.hidden = guide === null;
  if (!guide) {
    replace(el.trGuide);
    return;
  }
  const buttons: HTMLButtonElement[] = [];
  if (guide.offerInstall) {
    const install = h("button", { type: "button", class: "primary" }, t("guide.install"));
    install.addEventListener("click", () => void openOllamaDownload());
    buttons.push(install);
  }
  const recheck = h("button", { type: "button", class: "ghost" }, t("guide.recheck"));
  recheck.disabled = !engineReady();
  recheck.addEventListener("click", () => void recheckTranslationServer());
  const original = h("button", { type: "button", class: "ghost" }, t("guide.originalOnly"));
  original.disabled = !engineReady() || state.translationBusy;
  original.addEventListener("click", () => void changeShowTranslation(false));
  replace(
    el.trGuide,
    h("p", {}, t(guide.offerInstall ? "guide.local" : "guide.remote", { url: guide.url })),
    h("div", { class: "form-actions" }, ...buttons, recheck, original),
  );
}

async function openOllamaDownload(): Promise<void> {
  try {
    await api.openOllamaDownload();
  } catch (e) {
    reportError("error.openOllama", e);
  }
}

/** Probes the translation server again (models.list) after the user installed or started it. */
async function recheckTranslationServer(): Promise<void> {
  if (!engineReady()) return;
  el.guideRecheck.disabled = true;
  try {
    state.models = await api.modelsList();
    renderModels();
    renderTranscriptEmpty();
  } catch (e) {
    reportError("error.readModels", e);
  } finally {
    renderTranslationGuide();
  }
}

/** 重新偵測 shows 偵測中… while the hardware and the model list are read again (M14). */
const refreshBusy = busyButton(el.modelsRefresh);

async function loadModels(): Promise<void> {
  if (!engineReady()) return;
  refreshBusy.start(t("models.detecting"));
  // Both are answered by the engine's background worker in order; matching is
  // by id, so neither waits on the other's position in the reply stream.
  const [hardware, models] = await Promise.allSettled([api.hardwareDetect(), api.modelsList()]);
  if (hardware.status === "fulfilled") state.hardware = hardware.value;
  else reportError("error.detectHardware", hardware.reason);
  if (models.status === "fulfilled") state.models = models.value;
  else reportError("error.readModels", models.reason);
  refreshBusy.stop();
  renderHardware();
  renderModels();
  renderTranscriptEmpty();
  scheduleCheck(0);
}

async function downloadModel(id: string): Promise<void> {
  state.rowNotes.delete(id);
  state.downloads.set(id, { model: id, kind: "asr", downloaded_bytes: 0, total_bytes: 0, state: "downloading", error: null, code: null });
  renderModels();
  try {
    await api.modelsDownload(id);
  } catch (e) {
    if (engineCode(e) === "download_in_progress") {
      confirmNotice({ lazy: () => describeError(e) });
      return;
    }
    state.downloads.delete(id);
    renderModels();
    renderTranscriptEmpty();
    reportError("error.downloadModel", e, { model: id });
  }
}

// ---------------------------------------------------------------- models page: combination form

const COMBO_FIELDS: (keyof CombinationForm)[] = [
  "fast_model",
  "final_model",
  "device",
  "translation_fast",
  "translation_final",
  "fast_compute_type",
  "final_compute_type",
  "fast_cpu_threads",
  "final_cpu_threads",
  "cuda_library_dirs",
];

type FieldElement = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

function namedField(form: HTMLFormElement, name: string): FieldElement {
  const found = form.elements.namedItem(name);
  if (
    !(found instanceof HTMLInputElement || found instanceof HTMLSelectElement || found instanceof HTMLTextAreaElement)
  ) {
    throw new Error(`form #${form.id} has no field ${name}`);
  }
  return found;
}

function readCombo(): CombinationForm {
  const form = {} as CombinationForm;
  for (const name of COMBO_FIELDS) form[name] = namedField(el.comboForm, name).value;
  return form;
}

/** Select options; values not offered by the engine are kept so nothing is silently changed. */
function setOptions(select: HTMLSelectElement, options: { value: string; label: string }[], value: string): void {
  // An empty value only happens before settings are loaded; nothing to preserve then.
  const keep = value === "" || options.some((o) => o.value === value);
  const all = keep ? options : [{ value, label: t("combo.notInList", { value }) }, ...options];
  replace(select, ...all.map((o) => h("option", { value: o.value }, o.label)));
  select.value = value;
}

function renderComboOptions(): void {
  const current = readCombo();
  const asr = (state.models?.asr ?? []).map((x) => ({
    value: x.id,
    label: x.downloaded ? x.id : t("combo.notDownloaded", { id: x.id }),
  }));
  for (const key of ["fast_model", "final_model"] as const) {
    setOptions(namedField(el.comboForm, key) as HTMLSelectElement, asr, current[key]);
  }
  const precisions = [{ value: "", label: t("common.auto") }, ...COMPUTE_TYPES.map((c) => ({ value: c, label: c }))];
  for (const key of ["fast_compute_type", "final_compute_type"] as const) {
    setOptions(namedField(el.comboForm, key) as HTMLSelectElement, precisions, current[key]);
  }
  // WP6: Apple's GPU is offered only on Apple Silicon (and kept visible while it is the saved choice).
  const mps = el.comboForm.querySelector<HTMLOptionElement>('#c-device option[value="mps"]');
  if (mps) mps.hidden = !(state.hardware?.hardware.apple_silicon ?? false) && current.device !== "mps";
  renderTranslationPickers();
}

const TRANSLATION_FIELDS = ["translation_fast", "translation_final"] as const;
type TranslationField = (typeof TRANSLATION_FIELDS)[number];
/** Fields where the user picked "other": the text field stays open while they type. */
const translationCustomOpen: Record<TranslationField, boolean> = { translation_fast: false, translation_final: false };

function translationSelect(field: TranslationField): HTMLSelectElement {
  const select = el.comboForm.querySelector<HTMLSelectElement>(`select[data-pick-for="${field}"]`);
  if (!select) throw new Error(`combo form has no picker for ${field}`);
  return select;
}

/** Dropdowns from `models.list`; the hidden text field keeps the value that is validated and saved. */
function renderTranslationPickers(): void {
  const models = state.models?.translation.models ?? [];
  for (const field of TRANSLATION_FIELDS) {
    const textField = namedField(el.comboForm, field);
    const picker = translationPicker(models, textField.value, translationCustomOpen[field]);
    const select = translationSelect(field);
    replace(select, ...picker.options.map((o) => h("option", { value: o.value }, o.label)));
    select.value = picker.selected;
    textField.hidden = !picker.showTextField;
    // A typed name is not one kikitori describes; the line would only echo an older pick.
    showTranslationAbout(translationAbout(field), picker.showTextField ? "" : picker.selected);
  }
}

function translationAbout(field: TranslationField): HTMLElement {
  const about = el.comboForm.querySelector<HTMLElement>(`[data-about-for="${field}"]`);
  if (!about) throw new Error(`combo form has no description line for ${field}`);
  return about;
}

/**
 * Runs on the select's `input` event, before the form's listener re-validates, so the text
 * field already holds the picked name. Arrow keys on a closed select fire `input` on every
 * step, so "other" only reveals the text field; taking focus would trap keyboard users.
 */
function onTranslationPicked(field: TranslationField): void {
  const select = translationSelect(field);
  const textField = namedField(el.comboForm, field);
  if (select.value === CUSTOM_TRANSLATION_MODEL) {
    translationCustomOpen[field] = true;
    textField.hidden = false;
  } else {
    translationCustomOpen[field] = false;
    textField.value = select.value;
    textField.hidden = true;
  }
  showTranslationAbout(translationAbout(field), select.value === CUSTOM_TRANSLATION_MODEL ? "" : select.value);
}

/** Puts saved settings into the form unless the user has unsaved edits (or `force`). */
function fillCombo(settings: Settings, force = false): void {
  if (state.comboDirty && !force) return;
  const form = combinationFormFromSettings(settings);
  // Options first, so the select can hold the saved value.
  for (const key of ["fast_model", "final_model", "fast_compute_type", "final_compute_type"] as const) {
    const select = namedField(el.comboForm, key) as HTMLSelectElement;
    if (!Array.from(select.options).some((o) => o.value === form[key])) {
      select.append(h("option", { value: form[key] }, form[key] || t("common.auto")));
    }
  }
  for (const name of COMBO_FIELDS) namedField(el.comboForm, name).value = form[name];
  for (const field of TRANSLATION_FIELDS) translationCustomOpen[field] = false;
  state.comboDirty = false;
  renderComboOptions();
  showComboErrors({});
  el.comboStatus.textContent = "";
  renderComboOpen();
  syncCloseGuard();
}

function showFieldErrors<K extends string>(form: HTMLFormElement, fields: readonly K[], errors: Partial<Record<K, string>>): void {
  for (const name of fields) {
    const message = errors[name] ?? "";
    const slot = form.querySelector<HTMLElement>(`[data-error-for="${name}"]`);
    if (slot) slot.textContent = message;
    const input = namedField(form, name);
    input.closest(".field")?.classList.toggle("has-error", message !== "");
    input.setAttribute("aria-invalid", String(message !== ""));
  }
}

function showComboErrors(errors: CombinationErrors): void {
  showFieldErrors(el.comboForm, COMBO_FIELDS, errors);
  // The text field is hidden unless "other" is picked; the select is what the user sees.
  for (const field of TRANSLATION_FIELDS) translationSelect(field).setAttribute("aria-invalid", String(Boolean(errors[field])));
  // Advanced fields are hidden by default; open the section when one is wrong.
  const advanced = el.comboForm.querySelector("details");
  const advancedKeys: (keyof CombinationForm)[] = [
    "fast_compute_type",
    "final_compute_type",
    "fast_cpu_threads",
    "final_cpu_threads",
    "cuda_library_dirs",
  ];
  if (advanced && advancedKeys.some((k) => errors[k])) advanced.open = true;
}

/**
 * The check's messages under the fields they are about (M10, lib/combo-check.ts):
 * warnings only once the user changed something, the device's once, with the
 * GPU component's download where it would fix the problem.
 */
function renderFieldChecks(): void {
  const v = state.check;
  const runtime = state.models?.gpu_runtime ?? null;
  const placed =
    v.state === "checked"
      ? placeChecks(v.check, state.comboDirty, runtime !== null && runtime.supported && !runtime.installed)
      : { byField: {}, general: [] };
  for (const slot of el.comboForm.querySelectorAll<HTMLElement>("[data-check-for]")) {
    const field = slot.dataset.checkFor as ComboField;
    const messages = placed.byField[field] ?? [];
    replace(
      slot,
      ...messages.map((m) => {
        const line = h("p", { class: m.tone === "error" ? "field-check is-error" : "field-check" }, m.text);
        if (m.offerGpuRuntime) {
          const go = h("button", { type: "button", class: "link-button" }, t("combo.gotoGpu"));
          go.addEventListener("click", () => void openGpuRuntime());
          line.append(" ", go);
        }
        return line;
      }),
    );
  }
  return renderGeneralChecks(placed.general);
}

function renderGeneralChecks(general: readonly { text: string; tone: string }[]): void {
  const v = state.check;
  if (v.state !== "checked") return;
  const { ok } = v.check;
  const anyWarning = general.some((m) => m.tone === "warning");
  replace(
    el.comboCheck,
    h("p", ok ? {} : { class: "is-error" }, ok ? (anyWarning ? t("check.okWithWarnings") : t("check.ok")) : t("check.notOk")),
    general.length
      ? h("ul", {}, ...general.map((m) => h("li", m.tone === "error" ? { class: "is-error" } : {}, m.text)))
      : null,
  );
}

function renderCheck(): void {
  const v = state.check;
  renderComboOpen();
  // Edited and not applied yet: the leave question and the window's close guard know it (WP2).
  syncCloseGuard();
  switch (v.state) {
    case "local_errors":
      replace(el.comboCheck, h("p", { class: "is-error" }, t("check.fixFirst")));
      break;
    case "checking":
      replace(el.comboCheck, h("p", {}, t("check.checking")));
      break;
    case "checked":
      renderFieldChecks();
      return finishCheck();
    case "rejected":
      replace(el.comboCheck, h("p", { class: "is-error" }, t("check.rejected", { message: v.message })));
      break;
    case "unavailable":
      replace(el.comboCheck, h("p", {}, t("check.unavailable", { reason: v.message })));
      break;
  }
  renderFieldChecks();
  finishCheck();
}

/** A 套用 in flight (the button stays focusable meanwhile). */
let comboSaving = false;

/**
 * 套用 is aria-disabled rather than disabled while it cannot apply, so pressing it
 * (or Enter in the form) can say why instead of doing nothing (submitCombo).
 */
function finishCheck(): void {
  if (comboSaving) return;
  // 「還在檢查…」 answered a press during the check; the check's own result replaces it.
  if (state.check.state !== "checking" && el.comboStatus.textContent === t("combo.waitCheck")) {
    el.comboStatus.textContent = "";
  }
  setAttributeIfChanged(el.comboSave, "aria-disabled", String(!canSave(state.check) || !engineReady()));
}

/** Why 套用 waits, said when it is pressed anyway; null when it can apply. */
function comboBlockedReason(): StringKey | null {
  if (!engineReady()) return "check.engineNotReady";
  if (canSave(state.check)) return null;
  return state.check.state === "checking" ? "combo.waitCheck" : "combo.cannotApply";
}

const checks = new Latest();
let checkTimer: number | undefined;

/** Local checks now, then (debounced) `models.validate` with the form as a candidate. */
function scheduleCheck(delay = CHECK_DEBOUNCE_MS): void {
  window.clearTimeout(checkTimer);
  const form = readCombo();
  const errors = validateCombinationForm(form);
  showComboErrors(errors);
  if (Object.keys(errors).length > 0) {
    checks.invalidate();
    state.check = { state: "local_errors" };
  } else if (!engineReady()) {
    checks.invalidate();
    state.check = { state: "unavailable", message: t("check.engineNotReady") };
  } else {
    state.check = { state: "checking" };
    checkTimer = window.setTimeout(() => void runCheck(form), delay);
  }
  renderCheck();
}

async function runCheck(form: CombinationForm): Promise<void> {
  const token = checks.next();
  let next: CheckView;
  try {
    next = { state: "checked", check: await api.modelsValidate(combinationPatch(form)) };
  } catch (e) {
    const ce = asCommandError(e);
    if (ce?.kind === "engine" && ce.code === "invalid_settings") {
      const field = combinationFieldForEnginePath(ce.message);
      if (checks.isCurrent(token) && field) showComboErrors({ [field]: t("form.engineRejected", { message: ce.message }) });
      next = { state: "rejected", message: ce.message };
    } else {
      console.error("models.validate failed", describeError(e), e);
      next = { state: "unavailable", message: describeError(e) };
    }
  }
  // A slower answer for older input must not replace the answer for the current input.
  if (!checks.isCurrent(token)) return;
  state.check = next;
  renderCheck();
}

async function submitCombo(): Promise<void> {
  if (comboSaving) {
    el.comboStatus.textContent = t("common.saving");
    return;
  }
  const form = readCombo();
  const errors = validateCombinationForm(form);
  showComboErrors(errors);
  const blocked = Object.keys(errors).length > 0 ? "check.fixFirst" : comboBlockedReason();
  if (blocked !== null) {
    el.comboStatus.textContent = t(blocked);
    return;
  }
  comboSaving = true;
  el.comboSave.setAttribute("aria-disabled", "true");
  el.comboStatus.textContent = t("common.saving");
  try {
    const { settings: saved, revision } = await api.settingsSet(combinationPatch(form));
    const settings = adoptSettings(saved, revision);
    // A deliberate choice: never auto-applied over, and no offer right after saving
    // (it comes back on the next start or visit to this page if still different).
    state.userChoseModels = true;
    forgetPreview();
    fillCombo(settings, true);
    state.comboShowMissing = true;
    // 復原 would now overwrite what the user just chose.
    state.recUndo = null;
    state.recUndone = false;
    renderModels();
    el.comboStatus.textContent = t("combo.applied");
    // The new combination may need other models (and an old prompt may be stale).
    void offerMissingModels().then(renderComboAfter);
  } catch (e) {
    const ce = asCommandError(e);
    const field =
      ce?.kind === "engine" && ce.code === "invalid_settings" ? combinationFieldForEnginePath(ce.message) : null;
    if (field && ce?.kind === "engine") {
      showComboErrors({ [field]: t("form.engineRejected", { message: ce.message }) });
      el.comboStatus.textContent = t("form.fixFields");
    } else {
      el.comboStatus.textContent = describeError(e);
    }
  } finally {
    comboSaving = false;
    renderCheck();
  }
}

// ---------------------------------------------------------------- settings page (WP2: saved field by field)

/** What each field is called when the page's status region names it (「已儲存「譯文字級」」). */
const FIELD_LABELS: Readonly<Record<keyof SettingsForm, StringKey>> = {
  base_url: "settings.baseUrl",
  api_key_env: "settings.apiKeyEnv",
  multi_turn: "settings.multiTurn",
  partial_prefill: "settings.partialPrefill",
  allow_restricted: "settings.regionLegend",
  font_size: "settings.fontSize",
  background_opacity_percent: "settings.opacity",
  position: "settings.position",
  max_lines: "settings.lines",
  min_display_secs: "settings.minDisplay",
  idle_clear_secs: "settings.idleClear",
  original_scale_percent: "settings.originalScale",
  original_position: "settings.originalPosition",
  max_line_em: "settings.maxLineEm",
  pace_by_length: "settings.paceByLength",
  furigana_first_only: "settings.furiganaFirstOnly",
  auto_save_transcripts: "output.autoSave",
  obs_output: "output.obs",
  shortcuts_enabled: "settings.shortcuts",
};

/** One `settings.set` per field at a time; the newest value of a field wins (lib/autosave.ts). */
const settingsSaves = new FieldSaves((patch: Record<string, unknown>) => api.settingsSet(patch));
/** Fields whose value on screen is the user's, not the saved one (a refill leaves them alone). */
const settingsEdits = new FieldEdits();
/** 「已儲存」／「沒有存到［重試］」 next to each field and the page's one status region (lib/field-status.ts). */
const fieldStatus = new FieldStatus(
  fieldStatusDom((field) => el.pages.settings.querySelector<HTMLElement>(`[data-field-status="${field}"]`), el.settingsAnnounce),
);

function isSettingsField(name: string | undefined): name is keyof SettingsForm {
  return name !== undefined && (SETTINGS_FIELDS as readonly string[]).includes(name);
}

function settingsInput(name: keyof SettingsForm): FieldElement {
  return namedField(el.settingsForm, name);
}

function readForm(): SettingsForm {
  const value = (name: keyof SettingsForm) => settingsInput(name).value;
  const checked = (name: keyof SettingsForm) => (settingsInput(name) as HTMLInputElement).checked;
  return {
    base_url: value("base_url"),
    api_key_env: value("api_key_env"),
    allow_restricted: checked("allow_restricted"),
    font_size: value("font_size"),
    background_opacity_percent: value("background_opacity_percent"),
    position: value("position"),
    max_lines: value("max_lines"),
    min_display_secs: value("min_display_secs"),
    idle_clear_secs: value("idle_clear_secs"),
    pace_by_length: checked("pace_by_length"),
    max_line_em: value("max_line_em"),
    original_scale_percent: value("original_scale_percent"),
    original_position: value("original_position"),
    furigana_first_only: checked("furigana_first_only"),
    obs_output: value("obs_output"),
    auto_save_transcripts: checked("auto_save_transcripts"),
    multi_turn: checked("multi_turn"),
    partial_prefill: checked("partial_prefill"),
    shortcuts_enabled: checked("shortcuts_enabled"),
  };
}

/**
 * Puts saved settings into the page, except where the value on screen is the
 * user's: a field being typed in or focused, one showing a mistake, one whose
 * save failed (its 重試 needs it) or one being saved (lib/autosave.ts). `force`
 * (恢復預設外觀) overwrites the fields it names.
 */
function fillForm(settings: Settings, force: readonly (keyof SettingsForm)[] = []): void {
  const form = formFromSettings(settings);
  const active = document.activeElement;
  const focused = SETTINGS_FIELDS.find((f) => settingsInput(f) === active) ?? null;
  const refill = new Set([
    ...fieldsToRefill(SETTINGS_FIELDS, settingsEdits, (f) => settingsSaves.busy(f), focused),
    ...force,
  ]);
  for (const name of refill) {
    const input = settingsInput(name);
    const value = form[name];
    if (typeof value === "boolean") (input as HTMLInputElement).checked = value;
    else input.value = value;
    showSettingsError(name, null);
  }
  renderPreview();
  renderTranslationService();
}

function showSettingsError(field: keyof SettingsForm, message: string | null): void {
  showFieldErrors(el.settingsForm, [field], message ? { [field]: message } : {});
}

function renderPreview(): void {
  const form = readForm();
  const size = Number.parseInt(form.font_size, 10);
  const opacity = Number.parseInt(form.background_opacity_percent, 10);
  el.oFontSize.textContent = Number.isFinite(size) ? `${size} px` : "";
  el.oOpacity.textContent = Number.isFinite(opacity) ? `${opacity}%` : "";
  if (Number.isFinite(size)) el.preview.style.setProperty("--fs", `${size}px`);
  if (Number.isFinite(opacity)) el.preview.style.setProperty("--plate", String(opacity / 100));
  el.preview.dataset.position = form.position;
  // G7: original size and place, as the overlay will draw them.
  const scale = Number.parseInt(form.original_scale_percent, 10);
  el.oOrigScale.textContent = Number.isFinite(scale) ? `${scale}%` : "";
  if (Number.isFinite(scale)) el.preview.style.setProperty("--orig-scale", String(scale / 100));
  el.preview.dataset.original = form.original_position;
}

/** The settings file's place, under 關於 → 技術資訊 (S9). */
function renderSettingsPath(): void {
  el.settingsPath.textContent = state.settingsPath ? t("settings.path", { path: state.settingsPath }) : "";
}

/**
 * A field was committed (blur or Enter for text, let go for a slider, any change
 * for a box or menu): check it alone and save it alone. Another field's mistake
 * never holds this one back. `force` saves even an unchanged value (重試).
 */
function commitSettingsField(field: keyof SettingsForm, force = false): void {
  settingsEdits.committed(field);
  const form = readForm();
  const error = validateSettingsField(form, field);
  showSettingsError(field, error);
  settingsEdits.setInvalid(field, error !== null);
  syncCloseGuard();
  if (error !== null) {
    // The saved value is still the old one; nothing to retry until the mistake is fixed.
    fieldStatus.clear(field);
    settingsEdits.setFailed(field, false);
    return;
  }
  // Back to the saved value while another value is still on its way: send it too, so it is the last one.
  if (!force && !settingsSaves.busy(field) && state.settings && !settingsFieldDiffers(form, state.settings, field)) {
    // Changed back to the saved value: a failure shown for it no longer applies.
    if (fieldStatus.state(field) === "failed") fieldStatus.clear(field);
    settingsEdits.setFailed(field, false);
    return;
  }
  void saveSettingsField(field, settingsFieldPatch(form, field));
}

async function saveSettingsField(field: keyof SettingsForm, patch: Record<string, unknown>): Promise<void> {
  const label = msg(FIELD_LABELS[field]);
  if (!engineReady()) {
    settingsEdits.setFailed(field, true);
    fieldStatus.failed(field, label, msg("check.engineNotReady"), () => commitSettingsField(field, true));
    syncCloseGuard();
    return;
  }
  fieldStatus.saving(field);
  syncCloseGuard();
  const outcome = await settingsSaves.save(field, patch);
  if (outcome.kind === "superseded") return;
  if (outcome.kind === "failed") {
    const e = outcome.error;
    console.error(`settings.set ${field} failed:`, describeError(e), e);
    const ce = asCommandError(e);
    // The engine's own check (a value this window let through): shown at the field, like a local one.
    if (ce?.kind === "engine" && ce.code === "invalid_settings" && formFieldForEnginePath(ce.message) === field) {
      showSettingsError(field, t("form.engineRejected", { message: ce.message }));
    }
    // Not saved, and not reverted either: the value stays on screen with 重試 (PLAN「修訂・設定儲存」).
    settingsEdits.setFailed(field, true);
    fieldStatus.failed(field, label, { lazy: () => describeError(e) }, () => commitSettingsField(field, true));
    syncCloseGuard();
    return;
  }
  settingsEdits.setFailed(field, false);
  syncCloseGuard();
  const { settings, revision } = outcome.result;
  adoptSettings(settings, revision);
  await afterFieldSaved(field);
  const later = fieldEffect(field) === "next_start" && sessionActive();
  fieldStatus.saved(field, label, later ? msg("fieldStatus.savedNextStart") : undefined);
  // The licence region changes what 自訂組合 warns about: say so where it is read.
  if (field === "allow_restricted") el.settingsAnnounce.textContent = t("settings.savedRegion");
}

/** What 「儲存設定」 used to do after saving, now for the field that was saved. */
async function afterFieldSaved(field: keyof SettingsForm): Promise<void> {
  if (isStyleField(field)) await pushOverlayStyle();
  if (field === "obs_output") await pushObsOutput();
  if (field === "shortcuts_enabled") await applyShortcutsEnabled();
  renderModeNotes();
  renderModels();
}

/** Commits what was typed and not committed yet (leaving the page, closing the window). */
function flushSettingsEdits(): void {
  for (const field of settingsEdits.uncommitted()) if (isSettingsField(field)) commitSettingsField(field);
}

/** Sends the saved subtitle style to the overlay window. */
async function pushOverlayStyle(): Promise<void> {
  if (!state.settings) return;
  try {
    state.overlay = await api.overlaySetStyle(state.settings.subtitle);
    renderOverlay();
  } catch (e) {
    reportError("error.applyStyle", e);
  }
}

/** Applies the saved 「使用全域快速鍵」 (Rust registers or releases the keys; the subtitle page says 已關閉). */
async function applyShortcutsEnabled(): Promise<void> {
  if (!state.settings) return;
  try {
    state.overlay = await api.shortcutsSetEnabled(state.settings.shortcuts.enabled);
    renderOverlay();
  } catch (e) {
    reportError("error.shortcuts", e);
  }
}

/** 恢復預設外觀: the in-place question, then every style value back to its default. */
function renderAppearanceReset(): void {
  if (!state.appearanceConfirm) {
    // Redrawn on every engine state change: the button is kept (and keeps focus) when it is already there.
    const shown = el.appearanceReset.querySelector<HTMLButtonElement>("#appearance-reset-open");
    if (shown) {
      shown.disabled = !engineReady() || state.appearanceBusy;
      setIfChanged(shown, "textContent", t("settings.resetAppearance"));
      return;
    }
    const open = h("button", { type: "button", class: "ghost", id: "appearance-reset-open" }, t("settings.resetAppearance"));
    open.disabled = !engineReady() || state.appearanceBusy;
    open.addEventListener("click", () => {
      state.appearanceConfirm = true;
      renderAppearanceReset();
      el.appearanceReset.querySelector<HTMLButtonElement>(".delete-confirm .ghost")?.focus();
    });
    replace(el.appearanceReset, open);
    return;
  }
  if (el.appearanceReset.querySelector(".delete-confirm")) return;
  const yes = h("button", { type: "button", class: "danger" }, t("settings.resetAppearanceYes"));
  yes.addEventListener("click", () => void restoreDefaultAppearance());
  const no = h("button", { type: "button", class: "ghost" }, t("settings.resetAppearanceNo"));
  no.addEventListener("click", () => closeAppearanceConfirm());
  const box = h(
    "div",
    { class: "delete-confirm", role: "group" },
    h("p", {}, t("settings.resetAppearanceConfirm")),
    h("div", { class: "gpu-actions" }, yes, no),
  );
  // Esc answers 取消, like the dialog it stands in for.
  box.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    e.preventDefault();
    closeAppearanceConfirm();
  });
  replace(el.appearanceReset, box);
}

function closeAppearanceConfirm(): void {
  state.appearanceConfirm = false;
  renderAppearanceReset();
  byId<HTMLButtonElement>("appearance-reset-open").focus();
}

async function restoreDefaultAppearance(): Promise<void> {
  state.appearanceConfirm = false;
  state.appearanceBusy = true;
  renderAppearanceReset();
  try {
    await settingsSaves.settled();
    const { settings, revision } = await api.settingsSet(defaultAppearancePatch());
    const shown = adoptSettings(settings, revision);
    const style = SETTINGS_FIELDS.filter(isStyleField);
    for (const field of style) {
      settingsEdits.committed(field);
      settingsEdits.setInvalid(field, false);
      settingsEdits.setFailed(field, false);
      fieldStatus.clear(field);
    }
    fillForm(shown, style);
    await pushOverlayStyle();
    el.settingsAnnounce.textContent = t("settings.resetAppearanceDone");
  } catch (e) {
    reportError("error.applyStyle", e);
  } finally {
    state.appearanceBusy = false;
    renderAppearanceReset();
    byId<HTMLButtonElement>("appearance-reset-open").focus();
    syncCloseGuard();
  }
}

/** The settings form's events: preview while typing or dragging, save on commit. */
function wireSettingsForm(): void {
  el.settingsForm.addEventListener("input", (e) => {
    const name = (e.target as HTMLInputElement).name;
    if (!isSettingsField(name)) return;
    const input = settingsInput(name);
    // Boxes and menus commit on `change` right after; only typing and dragging stay uncommitted.
    if (input instanceof HTMLInputElement && (input.type === "checkbox" || input.type === "radio")) return;
    if (input instanceof HTMLSelectElement) return;
    settingsEdits.edited(name);
    syncCloseGuard();
    renderPreview();
  });
  el.settingsForm.addEventListener("change", (e) => {
    const name = (e.target as HTMLInputElement).name;
    if (isSettingsField(name)) commitSettingsField(name);
    renderPreview();
  });
  // Enter in a typed field commits it (the form has no submit button, so Enter submits nothing).
  el.settingsForm.addEventListener("keydown", (e) => {
    const input = e.target;
    if (e.key !== "Enter" || !(input instanceof HTMLInputElement) || !isSettingsField(input.name)) return;
    if (input.type === "checkbox") return;
    e.preventDefault();
    commitSettingsField(input.name);
  });
  el.settingsForm.addEventListener("submit", (e) => e.preventDefault());
}

// ---------------------------------------------------------------- settings page: translation service and API key

/**
 * 其他 was picked while the address still points at a known service: the menu
 * keeps saying 其他 while the address is edited, until another service is picked.
 */
let customServiceChosen = false;

/** The service menu, the cloud note and the key field follow the address on screen. */
function renderTranslationService(): void {
  const baseUrl = settingsInput("base_url").value;
  const service = customServiceChosen ? "custom" : serviceOf(baseUrl);
  if (el.translationService.value !== service) el.translationService.value = service;
  el.translationCloudNote.hidden = !sendsTextAway(baseUrl);
  const field = keyField(baseUrl);
  el.apiKeyField.hidden = field === "hidden";
  el.apiKeyHttps.hidden = field !== "needs_https";
}

function pickTranslationService(service: TranslationService): void {
  customServiceChosen = service === "custom";
  const input = settingsInput("base_url");
  if (service === "custom") {
    renderTranslationService();
    input.focus();
    return;
  }
  const next = baseUrlFor(service, input.value);
  if (input.value !== next) {
    input.value = next;
    // Saved like a typed address (lib/autosave.ts); its 已儲存 / 重試 shows next to the address.
    commitSettingsField("base_url");
  }
  renderTranslationService();
}

function keychainReason(code: string): string {
  return code === "keychain_unavailable" ? t("error.code.keychain_unavailable") : t("error.code.keychain_failed");
}

/** `force` rebuilds the delete button or question (the language changed). */
function renderTranslationKey(force = false): void {
  const k = state.translationKey;
  const s = k.status;
  let status = "";
  if (k.statusError !== null) status = t("settings.apiKeyStatusFailed", { reason: describeError(k.statusError) });
  else if (s?.error) status = t("settings.apiKeyStatusFailed", { reason: keychainReason(s.error) });
  else if (s?.stored) status = s.hint ? t("settings.apiKeyStored", { hint: s.hint }) : t("settings.apiKeyStoredNoHint");
  else if (s) status = t("settings.apiKeyNone");
  setIfChanged(el.apiKeyStatus, "textContent", status);
  let error = "";
  if (k.actionError === "empty") error = t("settings.apiKeyEmpty");
  else if (k.actionError === "invalid") error = t("settings.apiKeyInvalid");
  else if (k.actionError !== null) error = describeError(k.actionError);
  setIfChanged(el.apiKeyError, "textContent", error);
  el.apiKeyField.classList.toggle("has-error", error !== "");
  setAttributeIfChanged(el.apiKey, "aria-invalid", error !== "" ? "true" : "false");
  el.apiKeySave.disabled = k.busy;
  renderTranslationKeyClear(force);
}

/** 刪除金鑰 and its in-place question (the 恢復預設外觀 pattern). */
function renderTranslationKeyClear(force: boolean): void {
  const k = state.translationKey;
  if (!k.confirmClear) {
    if (!k.status?.stored) {
      replace(el.apiKeyClear);
      return;
    }
    const shown = el.apiKeyClear.querySelector<HTMLButtonElement>("#api-key-clear-open");
    if (shown && !force) {
      shown.disabled = k.busy;
      return;
    }
    const open = h("button", { type: "button", class: "ghost", id: "api-key-clear-open" }, t("settings.apiKeyClear"));
    open.disabled = k.busy;
    open.addEventListener("click", () => {
      k.confirmClear = true;
      renderTranslationKey();
      el.apiKeyClear.querySelector<HTMLButtonElement>(".delete-confirm .ghost")?.focus();
    });
    replace(el.apiKeyClear, open);
    return;
  }
  if (el.apiKeyClear.querySelector(".delete-confirm") && !force) return;
  const yes = h("button", { type: "button", class: "danger" }, t("settings.apiKeyClearYes"));
  yes.addEventListener("click", () => void clearTranslationKey());
  const no = h("button", { type: "button", class: "ghost" }, t("settings.apiKeyClearNo"));
  no.addEventListener("click", () => closeTranslationKeyConfirm());
  const box = h(
    "div",
    { class: "delete-confirm", role: "group" },
    h("p", {}, t("settings.apiKeyClearConfirm")),
    h("div", { class: "gpu-actions" }, yes, no),
  );
  box.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    e.preventDefault();
    closeTranslationKeyConfirm();
  });
  replace(el.apiKeyClear, box);
}

function closeTranslationKeyConfirm(): void {
  state.translationKey.confirmClear = false;
  renderTranslationKey();
  el.apiKeyClear.querySelector<HTMLButtonElement>("#api-key-clear-open")?.focus();
}

async function refreshTranslationKey(): Promise<void> {
  const k = state.translationKey;
  try {
    k.status = await api.translationKeyStatus();
    k.statusError = null;
  } catch (e) {
    console.error("translation_key_status failed:", describeError(e), e);
    k.status = null;
    k.statusError = e;
  }
  renderTranslationKey();
}

async function saveTranslationKey(): Promise<void> {
  const k = state.translationKey;
  if (k.busy) return;
  const { key, problem } = checkKeyInput(el.apiKey.value);
  if (problem !== null) {
    k.actionError = problem;
    renderTranslationKey();
    el.apiKey.focus();
    return;
  }
  k.busy = true;
  k.actionError = null;
  renderTranslationKey();
  try {
    k.status = await api.translationKeySet(key);
    k.statusError = null;
    el.apiKey.value = "";
    el.settingsAnnounce.textContent = t("settings.apiKeySaved");
  } catch (e) {
    // The error never carries the key (secrets.rs); the typed key stays in the field to retry.
    console.error("translation_key_set failed:", describeError(e), e);
    k.actionError = e;
  } finally {
    k.busy = false;
    renderTranslationKey();
  }
}

async function clearTranslationKey(): Promise<void> {
  const k = state.translationKey;
  k.confirmClear = false;
  k.busy = true;
  k.actionError = null;
  renderTranslationKey();
  try {
    k.status = await api.translationKeyClear();
    k.statusError = null;
    el.settingsAnnounce.textContent = t("settings.apiKeyCleared");
  } catch (e) {
    console.error("translation_key_clear failed:", describeError(e), e);
    k.actionError = e;
  } finally {
    k.busy = false;
    renderTranslationKey();
    el.apiKey.focus();
  }
}

function wireTranslationService(): void {
  el.translationService.addEventListener("change", () => {
    pickTranslationService(el.translationService.value as TranslationService);
  });
  settingsInput("base_url").addEventListener("input", () => renderTranslationService());
  el.apiKeySave.addEventListener("click", () => void saveTranslationKey());
  el.apiKey.addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    void saveTranslationKey();
  });
  el.apiKey.addEventListener("input", () => {
    if (state.translationKey.actionError === null) return;
    state.translationKey.actionError = null;
    renderTranslationKey();
  });
}

// ---------------------------------------------------------------- settings page: glossary

let nextGlossaryRowId = 1;
/** Rows added in this window and not edited yet: their "required" errors wait for a save attempt. */
const freshGlossaryRows = new Set<number>();
const GLOSSARY_FIELDS: readonly GlossaryField[] = ["source", "target", "target_language"];

function glossaryEntries(): GlossaryEntry[] {
  return state.glossary.rows.map((r) => r.entry);
}

function toGlossaryRows(entries: readonly GlossaryEntry[]): GlossaryRow[] {
  return entries.map((entry) => ({ id: nextGlossaryRowId++, entry: { ...entry } }));
}

/** Puts the saved glossary into the editor unless the user has unsaved edits (or `force`). */
function fillGlossary(settings: Settings, force = false): void {
  if (state.glossary.dirty && !force) return;
  const g = settings.translation.glossary;
  state.glossary = {
    builtin: g.builtin,
    rows: toGlossaryRows(g.entries),
    dirty: false,
    engineError: null,
    saving: false,
    revision: state.glossary.revision,
    corrections: correctionsToText(g.corrections),
  };
  el.correctionsInput.value = state.glossary.corrections;
  freshGlossaryRows.clear();
  el.glossaryStatus.textContent = "";
  state.glossaryResetConfirm = false;
  renderGlossary();
  renderUnapplied();
}

/** Local problems plus the engine's last rejection, placed on its row (or the list). */
function glossaryErrors(): { rows: Map<number, GlossaryRowErrors>; list: string | null } {
  const local = validateGlossary(glossaryEntries(), state.languages?.map((l) => l.code) ?? null);
  const rows = new Map(local.rows);
  let list = local.list;
  const rejected = state.glossary.engineError;
  if (rejected) {
    const message = t("form.engineRejected", { message: rejected.message });
    if (rejected.target.kind === "entry" && rejected.target.index < state.glossary.rows.length) {
      const field = rejected.target.field ?? "source";
      const current = rows.get(rejected.target.index) ?? {};
      if (!current[field]) rows.set(rejected.target.index, { ...current, [field]: message });
    } else {
      list = list ?? message;
    }
  }
  return { rows, list };
}

function glossaryLanguageSelect(value: string | null, label: string): HTMLSelectElement {
  const options = [h("option", { value: "" }, t("glossary.allLanguages"))];
  const list = state.languages ?? [];
  for (const o of languageOptions(list)) options.push(h("option", { value: o.value, dir: "auto" }, o.label));
  // A code the list does not have (older settings) stays visible instead of silently changing.
  if (value !== null && !list.some((l) => l.code === value)) options.push(h("option", { value }, value));
  const select = h("select", { "data-field": "target_language", "aria-label": label }, ...options);
  select.value = value ?? "";
  return select;
}

function glossaryRowElement(row: GlossaryRow, index: number): HTMLTableRowElement {
  const n = index + 1;
  const input = (field: "source" | "target", label: string) => {
    const i = h("input", { "data-field": field, "aria-label": label, autocomplete: "off", spellcheck: "false", dir: "auto" });
    i.value = row.entry[field];
    return i;
  };
  const cell = (control: HTMLElement, field: GlossaryField) =>
    h("td", { "data-cell": field }, control, h("p", { class: "field-error", "data-error-for": field }));
  const remove = h(
    "button",
    { type: "button", class: "ghost", "aria-label": t("glossary.removeLabel", { row: n }) },
    t("glossary.remove"),
  );
  remove.addEventListener("click", () => removeGlossaryRow(row.id));
  return h(
    "tr",
    { "data-row": row.id },
    cell(input("source", t("glossary.sourceLabel", { row: n })), "source"),
    cell(input("target", t("glossary.targetLabel", { row: n })), "target"),
    cell(glossaryLanguageSelect(row.entry.target_language, t("glossary.languageLabel", { row: n })), "target_language"),
    h("td", { class: "glossary-actions" }, remove),
  );
}

/** Rebuilds the table (rows added, removed, imported, reloaded or relabelled). */
function renderGlossary(): void {
  el.glossaryBuiltin.checked = state.glossary.builtin;
  replace(el.glossaryRows, ...state.glossary.rows.map((row, i) => glossaryRowElement(row, i)));
  el.glossaryEmpty.hidden = state.glossary.rows.length > 0;
  renderGlossaryErrors();
}

/** Updates only error texts and buttons, so typing never loses focus. */
function renderGlossaryErrors(): void {
  const errors = glossaryErrors();
  state.glossary.rows.forEach((row, i) => {
    const tr = el.glossaryRows.querySelector<HTMLElement>(`tr[data-row="${row.id}"]`);
    if (!tr) return;
    const rowErrors = freshGlossaryRows.has(row.id) ? {} : (errors.rows.get(i) ?? {});
    for (const field of GLOSSARY_FIELDS) {
      const message = rowErrors[field] ?? "";
      const slot = tr.querySelector<HTMLElement>(`[data-error-for="${field}"]`);
      if (slot) slot.textContent = message;
      tr.querySelector(`[data-field="${field}"]`)?.setAttribute("aria-invalid", String(message !== ""));
      tr.querySelector(`[data-cell="${field}"]`)?.classList.toggle("has-error", message !== "");
    }
  });
  el.glossaryListError.textContent = errors.list ?? "";
  // Correction rules: every problem with its line number, one per line.
  const fixes = parseCorrectionsText(state.glossary.corrections).errors;
  el.correctionsError.textContent = fixes
    .map((e) => (e.line > 0 ? t("glossary.correctionLine", { line: e.line, message: e.message }) : e.message))
    .join("\n");
  el.correctionsInput.setAttribute("aria-invalid", String(fixes.length > 0));
  el.glossarySave.disabled = !engineReady() || !state.settings || !state.glossary.dirty || state.glossary.saving;
  el.glossaryReset.disabled = !state.glossary.dirty;
  el.glossaryExport.disabled = state.glossary.rows.length === 0;
  renderGlossaryResetConfirm();
}

function markGlossaryEdited(): void {
  const first = !state.glossary.dirty;
  state.glossary.dirty = true;
  state.glossary.revision++;
  el.glossaryStatus.textContent = "";
  if (first) renderUnapplied();
}

/** 還原 throws away every row not applied yet: it asks in place first (S13), Esc = 取消. */
function renderGlossaryResetConfirm(): void {
  const shown = el.glossaryActions.querySelector(".delete-confirm");
  if (!state.glossaryResetConfirm || !state.glossary.dirty) {
    shown?.remove();
    el.glossaryReset.hidden = false;
    return;
  }
  el.glossaryReset.hidden = true;
  if (shown) return;
  const yes = h("button", { type: "button", class: "danger" }, t("glossary.resetYes"));
  yes.addEventListener("click", () => {
    state.glossaryResetConfirm = false;
    if (state.settings) fillGlossary(state.settings, true);
    sayInSection(el.glossaryStatus, "");
    el.glossaryAdd.focus();
  });
  const no = h("button", { type: "button", class: "ghost" }, t("glossary.resetNo"));
  no.addEventListener("click", () => closeGlossaryResetConfirm());
  const box = h(
    "div",
    { class: "delete-confirm", role: "group" },
    h("p", {}, t("glossary.resetConfirm")),
    h("div", { class: "gpu-actions" }, yes, no),
  );
  box.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    e.preventDefault();
    closeGlossaryResetConfirm();
  });
  el.glossaryStatus.before(box);
  no.focus();
}

function closeGlossaryResetConfirm(): void {
  state.glossaryResetConfirm = false;
  renderGlossaryResetConfirm();
  el.glossaryReset.focus();
}

function addGlossaryRow(): void {
  const [row] = toGlossaryRows([{ source: "", target: "", target_language: null }]);
  if (!row) return;
  state.glossary.rows.push(row);
  freshGlossaryRows.add(row.id);
  // Row positions changed: an engine error by index no longer points at the right row.
  state.glossary.engineError = null;
  markGlossaryEdited();
  renderGlossary();
  el.glossaryRows.querySelector<HTMLInputElement>(`tr[data-row="${row.id}"] [data-field="source"]`)?.focus();
}

/** Text selected inside one original of the transcript (G4), or null. */
let transcriptSelection: { text: string; targetLanguage: string } | null = null;

/** The selection lies within a single original (not across rows, not in a translation). */
function selectedOriginal(): { text: string; targetLanguage: string } | null {
  const selection = document.getSelection();
  if (!selection || selection.rangeCount === 0 || selection.isCollapsed) return null;
  const range = selection.getRangeAt(0);
  // Furigana: the selection may include <rt> readings; the glossary wants the original only.
  const copy = range.cloneContents();
  for (const rt of copy.querySelectorAll("rt")) rt.remove();
  const text = (copy.textContent ?? "").trim();
  if (text === "") return null;
  const start = range.startContainer.parentElement?.closest(".utt-orig");
  const end = range.endContainer.parentElement?.closest(".utt-orig");
  if (!start || start !== end || !el.transcript.contains(start)) return null;
  const id = Number(start.closest<HTMLElement>("li.utt")?.dataset.id);
  const line = state.subtitles.lines.find((l) => l.utteranceId === id);
  return { text, targetLanguage: line?.targetLanguage ?? state.settings?.target_language ?? "" };
}

function onTranscriptSelection(): void {
  // Clicking the button must not lose the selection it acts on: only a new selection replaces it.
  const current = selectedOriginal();
  if (current) transcriptSelection = current;
  else if (document.activeElement !== el.addToGlossary) transcriptSelection = null;
  // aria-disabled, not disabled: pressing it without a selection says what to do (T17).
  if (transcriptSelection) {
    el.addToGlossary.removeAttribute("aria-disabled");
    el.glossaryHint.hidden = true;
  } else el.addToGlossary.setAttribute("aria-disabled", "true");
}

let glossaryHintTimer: number | undefined;

/** Opens the glossary with a new row for the selected words (G4); the user fills in the translation. */
function addSelectionToGlossary(): void {
  const picked = transcriptSelection;
  if (!picked || isAriaDisabled(el.addToGlossary)) {
    // T17: why it waits, next to the button, for a few seconds.
    el.glossaryHint.hidden = false;
    window.clearTimeout(glossaryHintTimer);
    glossaryHintTimer = window.setTimeout(() => (el.glossaryHint.hidden = true), 6000);
    return;
  }
  const source = Array.from(picked.text).slice(0, GLOSSARY_MAX_SOURCE_CHARS).join("");
  const language = state.languages?.some((l) => l.code === picked.targetLanguage) ? picked.targetLanguage : null;
  const [row] = toGlossaryRows([{ source, target: "", target_language: language }]);
  if (!row) return;
  state.glossary.rows.push(row);
  // T11: its empty translation is not an error until the user has typed in it or saves.
  freshGlossaryRows.add(row.id);
  state.glossary.engineError = null;
  markGlossaryEdited();
  void showPage("settings");
  renderGlossary();
  const target = el.glossaryRows.querySelector<HTMLInputElement>(`tr[data-row="${row.id}"] [data-field="target"]`);
  target?.scrollIntoView({ block: "center" });
  target?.focus();
}

function removeGlossaryRow(id: number): void {
  const index = state.glossary.rows.findIndex((r) => r.id === id);
  if (index < 0) return;
  state.glossary.rows.splice(index, 1);
  freshGlossaryRows.delete(id);
  state.glossary.engineError = null;
  markGlossaryEdited();
  renderGlossary();
  // Keep the keyboard in the table: the next row's (or the previous row's) remove button.
  const next = state.glossary.rows[Math.min(index, state.glossary.rows.length - 1)];
  const focus = next
    ? el.glossaryRows.querySelector<HTMLButtonElement>(`tr[data-row="${next.id}"] .glossary-actions button`)
    : el.glossaryAdd;
  focus?.focus();
}

function onGlossaryInput(e: Event): void {
  const control = e.target;
  if (!(control instanceof HTMLInputElement || control instanceof HTMLSelectElement)) return;
  const id = Number(control.closest<HTMLElement>("tr[data-row]")?.dataset.row);
  const index = state.glossary.rows.findIndex((r) => r.id === id);
  const row = state.glossary.rows[index];
  const field = control.dataset.field;
  if (!row || (field !== "source" && field !== "target" && field !== "target_language")) return;
  row.entry =
    field === "target_language"
      ? { ...row.entry, target_language: control.value === "" ? null : control.value }
      : { ...row.entry, [field]: control.value };
  freshGlossaryRows.delete(row.id);
  const rejected = state.glossary.engineError?.target;
  if (rejected && (rejected.kind !== "entry" || rejected.index === index)) state.glossary.engineError = null;
  markGlossaryEdited();
  renderGlossaryErrors();
}

async function submitGlossary(): Promise<void> {
  freshGlossaryRows.clear();
  const entries = glossaryEntries();
  const local = validateGlossary(entries, state.languages?.map((l) => l.code) ?? null);
  renderGlossaryErrors();
  const corrections = parseCorrectionsText(state.glossary.corrections);
  if (hasGlossaryErrors(local) || corrections.errors.length > 0) {
    sayInSection(el.glossaryStatus, t("form.fixFields"));
    const invalidRow = el.glossaryRows.querySelector<HTMLElement>('[aria-invalid="true"]');
    (invalidRow ?? el.correctionsInput).focus();
    return;
  }
  const revision = state.glossary.revision;
  state.glossary.saving = true;
  renderGlossaryErrors();
  el.glossaryStatus.textContent = t("common.saving");
  try {
    const { settings: saved, revision: settingsRev } = await api.settingsSet(glossaryPatch({ builtin: state.glossary.builtin, entries, corrections: corrections.entries }));
    const settings = adoptSettings(saved, settingsRev);
    state.glossary.saving = false;
    // Rows edited (or imported) while saving stay as they are, still unsaved.
    if (state.glossary.revision === revision) fillGlossary(settings, true);
    sayInSection(el.glossaryStatus, sessionActive() ? t("glossary.appliedNextStart") : t("glossary.applied"));
  } catch (e) {
    state.glossary.saving = false;
    const ce = asCommandError(e);
    const target = ce?.kind === "engine" && ce.code === "invalid_settings" ? glossaryErrorForEnginePath(ce.message) : null;
    if (target && ce?.kind === "engine") {
      state.glossary.engineError = { target, message: ce.message };
      sayInSection(el.glossaryStatus, t("form.fixFields"));
    } else if (ce?.kind === "engine" && ce.message.startsWith("translation.glossary.corrections")) {
      // A correction rule the engine still rejects: show it under the box it came from.
      el.correctionsError.textContent = ce.message;
      sayInSection(el.glossaryStatus, t("form.fixFields"));
    } else {
      sayInSection(el.glossaryStatus, describeError(e));
    }
    renderGlossaryErrors();
  }
}

/** Writes the table as it is now (saved or not) to `<Documents>/kikitori/transcripts/`. */
async function exportGlossary(): Promise<void> {
  el.glossaryExport.disabled = true;
  try {
    const path = await api.transcriptSave(glossaryFileName(new Date()), glossaryToCsv(glossaryEntries()));
    notifySaved("glossary.exported", path);
  } catch (e) {
    reportError("error.exportGlossary", e);
  } finally {
    renderGlossaryErrors();
  }
}

/** Adds the rows of a CSV file to the table (saved with "儲存術語表" like typed rows). */
async function importGlossary(file: File): Promise<void> {
  if (file.size > GLOSSARY_MAX_CSV_BYTES) {
    el.glossaryStatus.textContent = t("glossary.importTooLarge", { size: formatBytes(GLOSSARY_MAX_CSV_BYTES) });
    return;
  }
  let text: string;
  try {
    text = await file.text();
  } catch (e) {
    reportError("error.importGlossary", e);
    return;
  }
  const parsed = parseGlossaryCsv(text);
  const merged = mergeGlossary(glossaryEntries(), parsed.entries);
  state.glossary.rows.push(...toGlossaryRows(merged.entries.slice(state.glossary.rows.length)));
  state.glossary.engineError = null;
  if (merged.added > 0) markGlossaryEdited();
  renderGlossary();
  const parts = [t("glossary.imported", { added: merged.added, skipped: merged.skipped })];
  if (parsed.badLines.length) {
    const shown = parsed.badLines.slice(0, 10).map(String);
    if (parsed.badLines.length > shown.length) shown.push("…");
    parts.push(t("glossary.importBadLines", { lines: joinList(shown) }));
  }
  el.glossaryStatus.textContent = parts.join(" ");
}

// ---------------------------------------------------------------- settings page: languages

const LANGUAGE_FIELDS: readonly LanguageField[] = ["source", "target", "partner"];
const LANGUAGE_PREVIEW_DEBOUNCE_MS = 250;
const languagePreviews = new Latest();
let languagePreviewTimer: number | undefined;

/** Fields of the current mode: media uses source + target, interpret target + partner. */
function languageFieldsFor(mode: Mode): readonly LanguageField[] {
  return mode === "media" ? ["source", "target"] : ["target", "partner"];
}

/** Puts the saved languages into the section unless the user has unsaved edits (or `force`). */
function fillLanguageForm(settings: Settings, force = false): void {
  if (state.langDirty && !force) return;
  state.langForm = languageFormFromSettings(settings, state.mode, el.applyRecommended.checked);
  state.langDirty = false;
  for (const f of LANGUAGE_FIELDS) {
    state.langFilters[f] = "";
    el.langFilters[f].value = "";
  }
  el.languagesStatus.textContent = "";
  showLanguageErrors({});
  renderLanguages();
  renderUnapplied();
}

/**
 * 「尚未套用」 next to the two sections that wait for 套用 (語言, 術語表), and
 * whether closing the window has to ask first (PLAN「修訂・設定儲存」).
 */
function renderUnapplied(): void {
  el.languagesUnapplied.hidden = !state.langDirty;
  el.glossaryUnapplied.hidden = !state.glossary.dirty;
  syncCloseGuard();
}

/** A section's own line (語言, 術語表, 運算主機位址); it also goes to the page's one status region. */
function sayInSection(target: HTMLElement, text: string): void {
  target.textContent = text;
  if (text !== "") el.settingsAnnounce.textContent = text;
}

function renderLanguageOptions(field: LanguageField): void {
  const form = state.langForm;
  const select = el.langSelects[field];
  const list = state.languages;
  if (!form || !list) {
    replace(select);
    return;
  }
  const value = form[field];
  const all = languageOptions(list, field === "source");
  const options = filterLanguageOptions(all, state.langFilters[field], value);
  replace(select, ...options.map((o) => h("option", { value: o.value, dir: "auto" }, o.label)));
  select.value = value;
  // S13: a filter that matches nothing says so instead of leaving only the current language in the menu.
  const none = el.languagesForm.querySelector<HTMLElement>(`[data-filter-none="${field}"]`);
  if (none) {
    const nothing = filterFindsNothing(all, state.langFilters[field]);
    none.hidden = !nothing;
    setIfChanged(none, "textContent", nothing ? t("settings.languageFilterNone", { query: state.langFilters[field].trim() }) : "");
  }
}

function renderLanguages(): void {
  const form = state.langForm;
  const mode = form?.mode ?? state.mode;
  const used = languageFieldsFor(mode);
  for (const f of LANGUAGE_FIELDS) {
    el.langFields[f].hidden = !used.includes(f);
    renderLanguageOptions(f);
    const usable = !!form && !!state.languages && engineReady();
    el.langSelects[f].disabled = !usable;
    el.langFilters[f].disabled = !usable;
  }
  el.languagesModeNote.textContent = mode === "media" ? t("settings.languageModeMedia") : t("settings.languageModeInterpret");
  el.labelTarget.textContent = mode === "media" ? t("settings.target") : t("settings.own");
  el.helpTarget.textContent = mode === "media" ? t("settings.targetHelp") : t("settings.ownHelp");
  const labels: Record<LanguageField, string> = {
    source: t("settings.source"),
    target: el.labelTarget.textContent,
    partner: t("settings.partner"),
  };
  for (const f of LANGUAGE_FIELDS) el.langFilters[f].setAttribute("aria-label", t("settings.languageFilterLabel", { field: labels[f] }));
  renderLanguagePreview();
}

function showLanguageErrors(errors: LanguageErrors): void {
  for (const f of LANGUAGE_FIELDS) {
    const message = errors[f] ?? "";
    const slot = el.languagesForm.querySelector<HTMLElement>(`[data-error-for="${f}"]`);
    if (slot) slot.textContent = message;
    el.langFields[f].classList.toggle("has-error", message !== "");
    el.langSelects[f].setAttribute("aria-invalid", String(message !== ""));
  }
}

function renderLanguagePreview(): void {
  const v = state.langPreview;
  switch (v.state) {
    case "unavailable":
      replace(el.languagePreview, h("p", {}, t("settings.languagesUnavailable")));
      break;
    case "local_errors":
      replace(el.languagePreview);
      break;
    case "checking":
      replace(el.languagePreview, h("p", {}, t("preview.checking")));
      break;
    case "error":
      replace(el.languagePreview, h("p", { class: "is-error" }, t("preview.unavailable", { reason: v.message })));
      break;
    case "ready": {
      const rows = previewRows(v.preview);
      const notes = previewNotes(v.preview);
      replace(
        el.languagePreview,
        h("h3", {}, t("preview.title")),
        h(
          "dl",
          { class: "facts" },
          ...rows.flatMap((r) => [
            h("dt", {}, r.label),
            h("dd", { "data-tone": r.tone }, r.model ? withNote(r.model, r.status) : r.status),
          ]),
        ),
        h("p", {}, previewSummary(v.preview)),
        notes.length ? h("ul", { class: "notes" }, ...notes.map((m) => h("li", {}, formatEngineMessage(m)))) : null,
      );
      break;
    }
  }
  const checking = v.state === "checking" && !!state.langForm?.applyRecommended;
  el.languagesSave.disabled =
    !engineReady() || !state.languages || !state.langForm || v.state === "local_errors" || checking;
}

/** Local checks now, then (debounced) `settings.preview_languages` for the current choice. */
function scheduleLanguagePreview(delay = LANGUAGE_PREVIEW_DEBOUNCE_MS): void {
  window.clearTimeout(languagePreviewTimer);
  const form = state.langForm;
  if (!form || !state.languages || !engineReady()) {
    languagePreviews.invalidate();
    state.langPreview = { state: "unavailable" };
    renderLanguagePreview();
    return;
  }
  const errors = validateLanguageForm(form, state.languages);
  showLanguageErrors(errors);
  if (Object.keys(errors).length > 0) {
    languagePreviews.invalidate();
    state.langPreview = { state: "local_errors" };
  } else {
    state.langPreview = { state: "checking" };
    languagePreviewTimer = window.setTimeout(() => void runLanguagePreview(form), delay);
  }
  renderLanguagePreview();
}

/** Maps the engine's `invalid_settings` path to the language field it is about. */
function languageFieldForEnginePath(message: string): LanguageField | null {
  const path = message.split(":", 1)[0]?.trim();
  if (path === "source_language") return "source";
  if (path === "target_language") return "target";
  if (path === "partner_language") return "partner";
  return null;
}

async function runLanguagePreview(form: LanguageForm): Promise<void> {
  const token = languagePreviews.next();
  let next: LanguagePreviewView;
  try {
    next = { state: "ready", preview: await api.previewLanguages(previewRequest(form)) };
  } catch (e) {
    const ce = asCommandError(e);
    const field = ce?.kind === "engine" && ce.code === "invalid_settings" ? languageFieldForEnginePath(ce.message) : null;
    if (field && ce?.kind === "engine" && languagePreviews.isCurrent(token)) {
      showLanguageErrors({ [field]: t("form.engineRejected", { message: ce.message }) });
      next = { state: "local_errors" };
    } else {
      console.error("settings.preview_languages failed", describeError(e), e);
      next = { state: "error", message: describeError(e) };
    }
  }
  // An answer for an earlier choice must not replace the one for the current choice.
  if (!languagePreviews.isCurrent(token)) return;
  state.langPreview = next;
  renderLanguagePreview();
}

function chooseLanguage(field: LanguageField, value: string): void {
  if (!state.langForm) return;
  state.langForm = { ...state.langForm, [field]: value };
  state.langDirty = true;
  el.languagesStatus.textContent = "";
  renderUnapplied();
  scheduleLanguagePreview();
}

async function loadLanguages(): Promise<void> {
  try {
    state.languages = await api.languagesList();
  } catch (e) {
    reportError("error.readLanguages", e);
  }
  renderLanguages();
  // The glossary's language menus list the engine's languages.
  renderGlossary();
  scheduleLanguagePreview(0);
}

async function submitLanguages(): Promise<void> {
  const form = state.langForm;
  const list = state.languages;
  if (!form || !list) return;
  const errors = validateLanguageForm(form, list);
  showLanguageErrors(errors);
  if (Object.keys(errors).length > 0) {
    sayInSection(el.languagesStatus, t("form.fixFields"));
    return;
  }
  const preview = state.langPreview.state === "ready" ? state.langPreview.preview : null;
  const save = languagesSave(form, list, preview);
  el.languagesSave.disabled = true;
  el.languagesStatus.textContent = t("common.saving");
  try {
    const { settings: saved, revision } = await api.settingsSet(save.patch);
    const settings = adoptSettings(saved, revision);
    state.langDirty = false;
    if (save.withModels) {
      // A deliberate model choice: never auto-applied over, and the combination
      // form and the "better combination" offer follow the new settings.
      state.userChoseModels = true;
      forgetPreview();
      fillCombo(settings, true);
      renderModels();
    }
    fillLanguageForm(settings, true);
    renderModeNotes();
    sayInSection(
      el.languagesStatus,
      sessionActive()
        ? t("settings.languagesAppliedNextStart")
        : save.withModels
          ? t("settings.languagesAppliedWithModels")
          : form.applyRecommended && !previewMatches(preview, form)
            ? t("settings.languagesAppliedNoPreview")
            : t("settings.languagesApplied"),
    );
    // `differs` and the download sizes changed with the saved settings.
    scheduleLanguagePreview(0);
  } catch (e) {
    const ce = asCommandError(e);
    const field = ce?.kind === "engine" && ce.code === "invalid_settings" ? languageFieldForEnginePath(ce.message) : null;
    if (field && ce?.kind === "engine") {
      showLanguageErrors({ [field]: t("form.engineRejected", { message: ce.message }) });
      sayInSection(el.languagesStatus, t("form.fixFields"));
    } else {
      sayInSection(el.languagesStatus, describeError(e));
    }
  } finally {
    renderLanguagePreview();
  }
}

// ---------------------------------------------------------------- remote compute (lib/remote.ts)

/** "與運算主機的連線中斷，重新連線中" while a remote session reconnects. */

/** Answers of `remote.status`; one that arrives after a newer answer is dropped. */
const remoteReads = new Latest();

function computeSettings(): ComputeSettings {
  return state.settings?.compute ?? DEFAULT_SETTINGS.compute;
}

/** The rail's 運算位置: the choice, the compute host and its round trip. */
function renderComputeRail(): void {
  const c = computeSettings();
  const role = computeRole(c);
  const locked =
    !engineReady() ||
    !state.settings ||
    sessionActive() ||
    state.busy ||
    state.computeBusy ||
    state.serveBusy ||
    startFlow.active;
  // While the "which network" question is open, the choice being set up is the one shown, and the
  // previous role's hint and buttons are hidden so they cannot be read as the new role's state.
  const choosing = state.addressChoice !== null;
  for (const button of el.computeChoices) {
    button.setAttribute("aria-checked", String(button.dataset.compute === (choosing ? "serve" : role)));
    setRadioDisabled(button, locked);
  }
  radioGroups.compute?.sync();
  const view = computeRailView(c, state.rttMs, state.remote);
  setIfChanged(el.computeHint, "textContent", view.hint);
  el.computeHint.hidden = choosing;
  el.computeHint.classList.toggle("compute-hint-error", view.error);
  el.computeRtt.hidden = choosing || view.rtt === null;
  setIfChanged(el.computeRtt, "textContent", view.rtt ?? "");
  el.computeSettings.hidden = choosing || view.action !== "settings";
  el.computePair.hidden = choosing || view.action !== "pair";
  el.computePair.disabled = !engineReady();
  // R8: opening this computer to others may make the OS ask about its firewall; say what to answer.
  const firewall = PLATFORM === "linux" ? null : t(PLATFORM === "mac" ? "compute.firewallMac" : "compute.firewallWindows");
  const opening = choosing || (role === "serve" && !state.remote?.server.peers.length);
  el.computeFirewall.hidden = firewall === null || !opening;
  setIfChanged(el.computeFirewall, "textContent", firewall ?? "");
  renderAddressChoice(locked);
  renderHostInfo();
  renderModeBar();
  renderRailSummary();
}

/**
 * While subtitles run, the settings they locked (mode, sound source, role)
 * fold into a few lines, so the rail stays short and 停止 in sight (WP1c).
 */
function renderRailSummary(): void {
  const active = sessionActive();
  el.railLocked.hidden = active;
  el.railSummary.hidden = !active;
  if (active) {
    const lines = railSummary({
      mode: state.mode,
      settings: state.settings ?? DEFAULT_SETTINGS,
      deviceName: deviceName(),
      compute: computeSettings(),
      rttMs: state.rttMs,
      reconnecting: state.reconnecting,
    });
    // Runs every second with the metrics: rebuilt only when a line changed.
    const text = lines.join("\n");
    if (el.railSummaryLines.dataset.text !== text) {
      el.railSummaryLines.dataset.text = text;
      replace(el.railSummaryLines, ...lines.map((line) => h("li", {}, line)));
    }
  }
  updateRailScrollHints();
}

/** The fades at the middle's edges say there is more to scroll to (lib/rail.ts). */
function updateRailScrollHints(): void {
  const hints = scrollHints(el.railScroll);
  setIfChanged(el.railScroll.dataset, "above", String(hints.above));
  setIfChanged(el.railScroll.dataset, "below", String(hints.below));
}

/** The rail's "which network" question (several addresses), or why serving cannot start (none). */
function renderAddressChoice(locked: boolean): void {
  const addresses = state.addressChoice;
  el.computeAddresses.hidden = addresses === null;
  if (addresses === null) {
    replace(el.computeAddresses);
    return;
  }
  const cancel = h("button", { type: "button", class: "link-button" }, t("compute.addressCancel"));
  cancel.addEventListener("click", () => {
    state.addressChoice = null;
    renderComputeRail();
  });
  if (!addresses.length) {
    replace(el.computeAddresses, h("p", { class: "rail-hint compute-hint-error" }, t("compute.noAddress")), cancel);
    return;
  }
  const options = addresses.map((address) => {
    const button = h("button", { type: "button", class: "compute-choice" }, addressLabel(address));
    // Plain buttons, not radios (they sit outside the radiogroup), so native disabled is fine here.
    button.disabled = locked;
    button.addEventListener("click", () => void setComputeRole("serve", address));
    return button;
  });
  // R8: the role is not on yet; this is the step that is left.
  replace(
    el.computeAddresses,
    h("p", { class: "rail-hint compute-step" }, t("compute.oneMoreStep")),
    h("p", { class: "rail-hint" }, t("compute.chooseAddress")),
    ...options,
    cancel,
  );
}

/** The models page manages the compute host's models while another computer computes (compute-capacity.md 七). */
function renderModelsRemote(): void {
  const remote = !needsLocalModels(computeSettings());
  el.modelsHost.hidden = !remote;
  if (remote) el.pages.models.dataset.compute = "remote";
  else delete el.pages.models.dataset.compute;
}

/**
 * Switches this computer's role (lib/remote.ts roleChange): `compute.mode` is
 * read by the next session; serving starts or stops at once. `listenHost` is
 * the address the user just picked from the rail's question.
 */
async function setComputeRole(role: ComputeRole, listenHost?: string): Promise<void> {
  if (!state.settings || sessionActive() || state.computeBusy || state.serveBusy) return;
  state.computeBusy = true;
  renderComputeRail();
  let wroteServing = false;
  try {
    // Serving needs this computer's addresses.
    if (role === "serve" && !listenHost && state.remote === null) await refreshRemote();
    const change = listenHost ? { kind: "serve" as const, listenHost } : roleChange(role, computeSettings(), state.remote);
    state.addressChoice = null;
    switch (change.kind) {
      case "none":
        return;
      case "choose_address":
        state.addressChoice = change.addresses;
        return;
      case "no_address":
        state.addressChoice = [];
        return;
      case "serve":
        wroteServing = true;
        adoptRemote(await api.remoteServerSet(true, change.listenHost, null));
        return;
      case "set_mode": {
        if (change.stopServing) {
          wroteServing = true;
          adoptRemote(await api.remoteServerSet(false, null, null));
        }
        const { settings, revision } = await api.settingsSet(computeModePatch(change.mode));
        adoptSettings(settings, revision);
        if (change.mode === "remote") void refreshHostInfo();
        return;
      }
    }
  } catch (e) {
    reportError(role === "serve" ? "error.serveSet" : "error.saveCompute", e);
  } finally {
    state.computeBusy = false;
    // The engine wrote `compute.server_enabled` (and `mode` when serving starts): keep state.settings in step,
    // and re-read the server state too, since a failed start (port in use) answers with an error, not a status.
    if (wroteServing) {
      await syncComputeSettings();
      await refreshRemote();
    }
    afterComputeChange();
    // R8: the step that is left sits low in the rail's scrolling middle; bring it into sight.
    if (state.addressChoice !== null) el.computeAddresses.scrollIntoView({ block: "nearest" });
  }
}

/** Re-reads the settings after the engine changed `compute` itself (`remote_server_set`). */
async function syncComputeSettings(): Promise<void> {
  try {
    const { settings, revision } = await api.settingsGet();
    adoptSettings(settings, revision);
  } catch (e) {
    reportError("error.readSettings", e);
  }
}

/** Everything that depends on where recognition runs. */
function afterComputeChange(): void {
  // R9: a compute-host error belongs to "用另一台電腦處理"; after switching away it no longer applies.
  if (computeRole(computeSettings()) !== "remote") notices.removeByKey(NOTICE_KEYS.remoteError);
  renderRemote();
  // This computer's translation server and its hardware offers only matter when computing here.
  renderTranslationGuide();
  renderTranscriptEmpty();
  renderOffer();
  renderSpeakers();
}

/** The "重新連線中" notice follows `status running {reconnecting}` (lib/remote.ts reconnectNotice). */
function onReconnectStatus(next: EngineState, reconnecting: boolean | null): void {
  const action = reconnectNotice(next, reconnecting);
  if (action !== "keep") state.reconnecting = action === "show";
  // The last round trip is history while the link is down (N5); the next metrics bring a new one.
  if (action === "show") state.rttMs = null;
  if (action === "clear") notices.removeByKey(NOTICE_KEYS.reconnect);
  else if (action === "show" && !notices.byKey(NOTICE_KEYS.reconnect)) {
    // A problem with the session, not a confirmation (N5): it stays until the link is back and is an alert.
    notices.add({ kind: "error", key: NOTICE_KEYS.reconnect, text: msg("remote.reconnecting") });
  }
  renderModeBar();
  // The status line, the rail's summary and the transcript say it too; 「沒有聽到聲音」 is not the reason.
  renderStatus();
  renderMetrics();
}

/** 「打開系統設定」 for a macOS permission error (docs/specs/capture.md 權限被拒); none elsewhere. */
function privacyActions(code: string | null): NoticeAction[] {
  const url = privacySettingsUrl(code);
  if (url === null || !onMac()) return [];
  return [{ id: "privacy", label: msg("permission.openSettings"), run: () => void openPrivacySettings(url) }];
}

async function openPrivacySettings(url: string): Promise<void> {
  try {
    await api.openPrivacySettings(url);
  } catch (e) {
    reportError("error.openPrivacySettings", e);
  }
}

/** A session error, with "改用這台電腦處理" / "設定運算主機" when the compute host is the problem. */
function notifyStatusError(code: string | null, detail: string | null): void {
  const actions: NoticeAction[] = [...privacyActions(code), ...remoteErrorActions(code).map((action) =>
    action === "use_local"
      ? {
          id: "use-local",
          label: msg("remote.useLocal"),
          // Switching roles clears the compute-host error (afterComputeChange, R9).
          run: () => void setComputeRole("local"),
        }
      : { id: "settings", label: msg("compute.openSettings"), run: () => void openRemoteSettings() },
  )];
  notices.add(sessionErrorNotice(code, { lazy: () => describeStatusError(code, detail) }, actions));
  // A compute host that says "not paired" may have been re-paired elsewhere: ask again (start-readiness).
  if (code === "remote_not_paired") void refreshHostInfo();
}

async function openRemoteSettings(): Promise<void> {
  await showPage("settings");
  revealInPage(el.remoteBlock);
  el.remoteHost.focus({ preventScroll: true });
}

async function openServeSettings(): Promise<void> {
  await showPage("settings");
  revealInPage(el.serveBlock);
}

/** Reads `remote.status` (identity, server, paired lists). */
async function refreshRemote(): Promise<void> {
  if (!engineReady()) return;
  const token = remoteReads.next();
  try {
    const status = await api.remoteStatus();
    if (remoteReads.isCurrent(token)) adoptRemote(status);
  } catch (e) {
    if (!remoteReads.isCurrent(token)) return;
    console.error("remote.status failed:", describeError(e), e);
    state.remoteLoadError = describeError(e);
    renderRemote();
  }
}

/** A `RemoteStatus` from any command; reads still in flight are older, so they are dropped. */
function adoptRemote(status: RemoteStatus): void {
  remoteReads.invalidate();
  state.remote = status;
  state.remoteLoadError = null;
  renderRemote();
}

function onRemoteEvent(ev: RemoteEvent): void {
  if (ev.kind === "pairing") {
    setPairDialog(applyPairingEvent(state.pairDialog, ev.pairing));
    // A finished pairing added an entry to one of the paired lists.
    if (ev.pairing.state === "done") void refreshRemote();
    // Newly paired with a compute host: what it can run can be asked now.
    if (ev.pairing.state === "done" && ev.pairing.role === "client") void refreshHostInfo();
    return;
  }
  if (ev.kind === "host_download") {
    onHostDownload(ev);
    return;
  }
  if (ev.kind === "host_changed") {
    void onHostChanged(ev);
    return;
  }
  if (ev.kind === "serving") {
    state.serving = applyServing(state.serving, ev);
    renderServe();
    return;
  }
  if (state.remote) {
    state.remote = withServerEvent(state.remote, ev);
    renderRemote();
  }
  void refreshRemote();
}

function renderRemote(): void {
  syncMultiOpen();
  renderComputeRail();
  renderModelsRemote();
  renderRemoteSection();
  renderServeSection();
  renderServe();
}

/** The paired compute hosts (A) or computers (B), each with 移除 and an in-place confirmation. */
function renderTrustedList(
  list: HTMLElement,
  entries: readonly TrustedEntry[] | null,
  role: UnpairRole,
  empty: StringKey,
): void {
  if (entries === null) {
    const text = state.remoteLoadError ? t("remote.loadFailed", { reason: state.remoteLoadError }) : t("common.loading");
    replace(list, h("li", { class: "remote-empty" }, text));
    return;
  }
  if (!entries.length) {
    replace(list, h("li", { class: "remote-empty" }, t(empty)));
    return;
  }
  // Two computers with the same name: the fingerprint's start tells them apart (item 9).
  const names = trustedNames(entries, t("pair.unknownPeer"));
  replace(list, ...entries.map((entry) => trustedRow(entry, role, names.get(entry.spki) ?? entry.name)));
}

function trustedRow(entry: TrustedEntry, role: UnpairRole, name: string): HTMLLIElement {
  const key = `${role}:${entry.spki}`;
  const info = h(
    "div",
    { class: "remote-entry" },
    h("span", { class: "remote-name" }, name),
    h("span", { class: "remote-meta remote-fingerprint" }, t("remote.fingerprint", { fingerprint: entry.fingerprint })),
    h("span", { class: "remote-meta" }, t("remote.pairedAt", { date: pairedDate(entry.paired_at, getLocale()) })),
  );
  if (state.confirmUnpair === key) {
    const yes = h("button", { type: "button", class: "danger" }, t("remote.removeYes"));
    yes.disabled = !engineReady();
    yes.addEventListener("click", () => void unpair(entry.spki, role));
    const no = h("button", { type: "button", class: "ghost" }, t("remote.removeNo"));
    no.addEventListener("click", () => {
      state.confirmUnpair = null;
      renderRemote();
    });
    return h(
      "li",
      {},
      info,
      h(
        "div",
        { class: "delete-confirm", role: "group" },
        h("p", {}, t("remote.removeConfirm", { name })),
        h("div", { class: "gpu-actions" }, yes, no),
      ),
    );
  }
  const remove = h("button", { type: "button", class: "ghost" }, t("remote.remove"));
  remove.disabled = !engineReady();
  remove.addEventListener("click", () => {
    state.confirmUnpair = key;
    renderRemote();
    document.querySelector<HTMLButtonElement>(".remote-list .delete-confirm .ghost")?.focus();
  });
  return h("li", {}, info, remove);
}

async function unpair(spki: string, role: UnpairRole): Promise<void> {
  state.confirmUnpair = null;
  try {
    adoptRemote(await api.remoteUnpair(spki, role));
  } catch (e) {
    reportError("error.unpair", e);
    renderRemote();
  }
}

// ----- A: the compute host form (address, name and port go with 配對 or 連線, never on their own)

function readRemoteForm(): RemoteForm {
  return { host: el.remoteHost.value, label: el.remoteHostLabel.value, port: el.remotePort.value };
}

function showRemoteErrors(errors: RemoteFormErrors): void {
  showFieldErrors(el.remoteForm, ["host", "label", "port"] as const, errors);
}

/** S2: the first field with a mistake gets focus (the port sits under 進階, which opens). */
function focusRemoteError(errors: RemoteFormErrors): void {
  const field = errors.host ? el.remoteHost : errors.label ? el.remoteHostLabel : errors.port ? el.remotePort : null;
  if (!field) return;
  revealInPage(field.closest<HTMLElement>(".field") ?? field);
  field.focus({ preventScroll: true });
}

/** Shows the saved compute host, unless the user is editing the form. */
function fillRemoteForm(settings: Settings, force = false): void {
  if (state.remoteDirty && !force) return;
  const form = remoteFormFromSettings(settings.compute);
  el.remoteHost.value = form.host;
  el.remoteHostLabel.value = form.label;
  el.remotePort.value = form.port;
  state.remoteDirty = false;
  syncCloseGuard();
  showRemoteErrors({});
}

/** Validates and saves the form when it changed; false when it is invalid or could not be saved. */
async function saveRemoteForm(form: RemoteForm, requireHost: boolean): Promise<boolean> {
  const errors = validateRemoteForm(form, requireHost);
  showRemoteErrors(errors);
  if (Object.keys(errors).length) {
    focusRemoteError(errors);
    return false;
  }
  if (!state.settings || !remoteFormDiffers(form, state.settings.compute)) {
    state.remoteDirty = false;
    syncCloseGuard();
    return true;
  }
  try {
    const { settings, revision } = await api.settingsSet(remoteFormPatch(form));
    adoptSettings(settings, revision);
    // Another compute host: the report of the previous one says nothing about it.
    hostReads.invalidate();
    state.hostInfo = { status: "idle", host: null, error: null, code: null, serving: null };
    state.hostConfirm = null;
    state.hostDownloads = new Map();
    void refreshHostInfo();
    // Typed more while saving: keep the newer text (it is still unsaved).
    if (
      el.remoteHost.value === form.host &&
      el.remoteHostLabel.value === form.label &&
      el.remotePort.value === form.port
    ) {
      state.remoteDirty = false;
    }
    syncCloseGuard();
    renderComputeRail();
    return true;
  } catch (e) {
    const ce = asCommandError(e);
    const field = ce?.kind === "engine" && ce.code === "invalid_settings" ? remoteFieldForEnginePath(ce.message) : null;
    if (field && ce?.kind === "engine") {
      showRemoteErrors({ [field]: ce.message });
      focusRemoteError({ [field]: ce.message });
    } else reportError("error.saveRemote", e);
    return false;
  }
}

/** 連線 (and Enter in the form): use this address for a compute host already paired. */
async function submitRemoteForm(): Promise<void> {
  if (state.remoteSaving) return;
  state.remoteSaving = true;
  el.remoteStatus.textContent = t("common.saving");
  renderRemoteSection();
  try {
    const saved = await saveRemoteForm(readRemoteForm(), false);
    sayInSection(el.remoteStatus, saved ? t("remote.connectSaved") : "");
  } finally {
    state.remoteSaving = false;
    renderRemoteSection();
  }
}

/** 配對: saves the address (later sessions connect there), then asks the engine to pair. */
async function startClientPairing(): Promise<void> {
  if (state.remoteSaving || (state.pairDialog && !isPairDialogFinished(state.pairDialog))) return;
  const attempt = ++pairAttempt;
  const form = readRemoteForm();
  state.remoteSaving = true;
  el.remoteStatus.textContent = "";
  renderRemoteSection();
  let saved = false;
  try {
    saved = await saveRemoteForm(form, true);
  } finally {
    state.remoteSaving = false;
    renderRemoteSection();
  }
  // Closed (or started again) while the address was being saved: this attempt is over.
  if (attempt !== pairAttempt) return;
  if (!saved) {
    // 重試 from a dialog whose address is no longer valid: the dialog goes, the mistake is shown in the form.
    if (state.pairDialog) setPairDialog(null);
    return;
  }
  const host = form.host.trim();
  const port = parseListenPort(form.port) ?? computeSettings().port;
  setPairDialog(openPairDialog("client", formatHostPort(host, port)));
  try {
    await api.remotePair(host, port);
    if (attempt === pairAttempt) setPairDialog(pairCommandDone(state.pairDialog));
  } catch (e) {
    console.error("remote_pair failed:", describeError(e), e);
    if (attempt === pairAttempt) setPairDialog(pairCommandFailed(state.pairDialog, describeError(e), engineCode(e)));
  }
}

function renderRemoteSection(): void {
  const ready = engineReady();
  el.remoteSave.disabled = !ready || state.remoteSaving;
  // aria-disabled, not disabled: the button keeps focus, so closing the dialog can give it back (S7).
  setAttributeIfChanged(el.remotePair, "aria-disabled", String(!ready || state.remoteSaving));
  renderTrustedList(el.remoteServers, state.remote?.servers ?? null, "server", "remote.serversEmpty");
}

// ----- A: the compute host's models (docs/specs/compute-capacity.md 五、七, lib/remote.ts, lib/host-models.ts)

/** Answers of `remote_host_info`; one that arrives after a newer request is dropped. */
const hostReads = new Latest();
/** What each host-info container last drew, so a re-render with the same inputs (every second) is skipped. */
const hostInfoDrawn = new WeakMap<HTMLElement, string>();


/**
 * Asks the compute host what it can run (one probe; it does not take its GPU).
 * Called when "用另一台電腦處理" is chosen, at start-up in that role, when the
 * settings or models page opens and from 重新整理. A failure is shown in plain
 * words and never blocks 開始.
 */
async function refreshHostInfo(): Promise<void> {
  if (!engineReady() || computeSettings().host === "") return;
  const token = hostReads.next();
  state.hostInfo = { ...state.hostInfo, status: "loading", error: null, code: null };
  renderHostInfo();
  let next: HostInfoState;
  const previous = state.hostInfo.host ?? state.lastHost;
  try {
    const probe = await api.remoteHostInfo();
    next = { status: "ready", host: probe.host, error: null, code: null, serving: probe.serving };
  } catch (e) {
    const code = engineCode(e);
    // Not paired yet, the compute host off: the page says so in plain words; only faults are errors (N8).
    if (isExpectedHostInfoFailure(code)) console.info("remote_host_info:", describeError(e));
    else console.error("remote_host_info failed:", describeError(e), e);
    // A report from before the failure may no longer be true (the compute host changed or went away):
    // it is kept only as 「上次的資訊」, locked (M12).
    next = { status: "error", host: null, error: hostInfoErrorText(code, describeError(e)), code, serving: null };
  }
  if (!hostReads.isCurrent(token)) return;
  state.hostInfo = next;
  if (next.host) state.lastHost = next.host;
  else if (next.status === "error") {
    state.lastHost = previous;
    // 「已套用…」 was about the compute host that is gone now (M12).
    state.hostModelStatus = null;
  }
  // Not only the host lines: 開始 waits while the compute host says this computer is not paired.
  renderStatus();
}

/** The rail's compute host line and model menu, the settings section's copy, the models page and the mode bar. */
function renderHostInfo(): void {
  const c = computeSettings();
  const inRail = computeRole(c) === "remote" && c.host !== "" && state.addressChoice === null;
  el.computeHostInfo.hidden = !inRail;
  if (inRail) drawHostInfo(el.computeHostInfo, "rail");
  drawHostInfo(el.remoteHostInfo, "settings");
  if (!needsLocalModels(c)) drawHostModels();
  renderModeBar();
}

/** The status line above the menus: the card ("GTX 1080 Ti・11 GB"), or why it is not known. */
function hostInfoLine(c: ComputeSettings): { text: string; error: boolean } {
  if (c.host === "") return { text: hostInfoErrorText("remote_not_configured", ""), error: false };
  const s = state.hostInfo;
  switch (s.status) {
    case "idle":
      return { text: t("host.notAsked"), error: false };
    case "loading":
      return { text: t("host.loading"), error: false };
    case "error":
      // R6: the failures with a button get a short line; the button below says what to do.
      return {
        text:
          hostInfoShortError(s.code, formatHostPort(c.host, c.port)) ??
          t("host.failed", { reason: s.error ?? t("common.unknownReason") }),
        error: true,
      };
    case "ready":
      return { text: s.host ? hostSummary(s.host) : t("host.noInfo"), error: false };
  }
}

/** Menus and buttons wait while a change is applied (and without an engine or a compute host). */
function hostLocked(): boolean {
  return (
    !engineReady() || !state.settings || state.computeBusy || state.hostModelSaving || computeSettings().host === ""
  );
}

/** True when `container` already shows these inputs (the rail re-renders every second while a session runs). */
function hostDrawnAlready(container: HTMLElement, extra: unknown): boolean {
  const c = computeSettings();
  const signature = JSON.stringify([
    getLocale(),
    c.host,
    c.port,
    state.hostInfo,
    state.hostConfirm,
    state.hostModelStatus,
    [...state.hostDownloads.values()],
    hostLocked(),
    engineReady(),
    extra,
  ]);
  if (hostInfoDrawn.get(container) === signature) return true;
  hostInfoDrawn.set(container, signature);
  return false;
}

function hostRefreshButton(): HTMLButtonElement {
  const c = computeSettings();
  const refresh = h("button", { type: "button", class: "link-button host-refresh" }, t("host.refresh"));
  refresh.disabled = !engineReady() || c.host === "" || state.hostInfo.status === "loading";
  refresh.addEventListener("click", () => void refreshHostInfo());
  return refresh;
}

function hostSummaryLine(rail: boolean): HTMLElement {
  const c = computeSettings();
  const s = state.hostInfo;
  if (!rail && (c.host === "" || (s.status === "error" && s.code === "remote_not_paired"))) {
    return h("p", { class: "field-help host-summary" }, t("host.pairFirst"));
  }
  const line = hostInfoLine(c);
  const hint = rail ? "rail-hint" : "field-help";
  return h(
    "p",
    { class: `${hint} host-summary${line.error ? (rail ? " compute-hint-error" : " host-error") : ""}` },
    line.text,
  );
}

/** The red (or quiet) line for as long as the current combination may not keep up. */
function hostWarning(host: HostInfo): HTMLElement | null {
  const warning = comboWarning(host);
  return warning
    ? h("p", { class: "host-warning", "data-tone": warning.tone, role: warning.tone === "bad" ? "alert" : null }, warning.text)
    : null;
}

/** Under the translation menus while the two use different models (more memory, or slow switches). */
function hostPairWarning(host: HostInfo): HTMLElement | null {
  const text = translationPairWarning(host);
  return text ? h("p", { class: "host-warning", "data-tone": "info" }, text) : null;
}

interface ModelFieldSpec {
  /** 「上次的資訊」: shown, never changed (M12). */
  locked?: boolean;
  kind: ModelKind;
  slot: ModelSlot;
  /** Element id prefix: the rail, the settings section and the models page each have their own copy. */
  where: string;
  label: string;
  help: string | null;
  options: HostModelOption[];
  value: string;
  rail: boolean;
  host: HostInfo;
  container: HTMLElement;
}

/** One menu with its label, the second "yes" for a 超出負荷 choice and the 可能吃緊 line under it. */
function hostModelField(spec: ModelFieldSpec): HTMLElement {
  const id = `host-${spec.where}-${spec.kind}-${spec.slot}`;
  const hint = spec.rail ? "rail-hint" : "field-help";
  const select = h("select", { id, class: spec.rail ? "rail-select" : null });
  for (const option of spec.options) {
    select.append(h("option", { value: option.value, "data-fit": option.fit }, option.label));
  }
  const pending = state.hostConfirm;
  const asking = pending?.kind === "set" && pending.model === spec.kind && pending.slot === spec.slot ? pending : null;
  select.value = asking?.id ?? spec.value;
  select.disabled = spec.locked === true || hostLocked() || hostModelsShared(state.hostInfo.serving);
  // Translation menus say what the chosen model is good at; not on the rail, where space is short.
  const about = spec.kind === "translation" && !spec.rail ? h("p", { class: hint }) : null;
  if (about) {
    showTranslationAbout(about, select.value);
    select.addEventListener("change", () => showTranslationAbout(about, select.value));
  }
  select.addEventListener("change", () => chooseHostModel(spec.kind, spec.slot, select.value, spec.container));

  let confirm: HTMLElement | null = null;
  if (asking) {
    const yes = h("button", { type: "button", class: "danger" }, t("host.overYes"));
    yes.disabled = hostLocked();
    yes.addEventListener("click", () => void applyHostModel(asking.model, asking.slot, asking.id));
    const no = h("button", { type: "button", class: "ghost" }, t("host.overNo"));
    no.addEventListener("click", () => {
      state.hostConfirm = null;
      renderHostInfo();
    });
    confirm = h(
      "div",
      { class: "delete-confirm host-confirm", role: "alertdialog", "aria-labelledby": `${id}-confirm` },
      h("p", { id: `${id}-confirm` }, overConfirmText(spec.host, asking.id)),
      h("div", { class: "gpu-actions" }, yes, no),
    );
  }
  const tight = spec.kind === "asr" ? tightHint(spec.host, spec.slot) : null;
  return h(
    "div",
    { class: spec.rail ? "host-field" : "field" },
    h("label", { for: id, class: spec.rail ? "rail-hint host-label" : "host-label" }, spec.label),
    spec.help ? h("p", { class: hint }, spec.help) : null,
    select,
    about,
    confirm,
    tight ? h("p", { class: `${hint} host-tight`, role: "status" }, tight) : null,
  );
}

/**
 * "這台運算主機目前還有 N 台電腦在用" and, since that locks the model menus,
 * why they cannot be changed now (remote-compute.md 一對多, 介面 A).
 */
function hostOthersLines(rail: boolean): HTMLElement[] {
  const others = othersUsingText(state.hostInfo.serving);
  if (others === null) return [];
  const hint = rail ? "rail-hint" : "field-help";
  return [h("p", { class: `${hint} host-others` }, others), h("p", { class: hint }, t("host.othersBlockChange"))];
}

function hostStatusLine(rail: boolean): HTMLElement | null {
  return state.hostModelStatus
    ? h("p", { class: rail ? "rail-hint" : "field-help", role: "status" }, state.hostModelStatus)
    : null;
}

/** The rail (and the settings section): the card, the combination warning and the full recognition model. */
function drawHostInfo(container: HTMLElement, where: "rail" | "settings"): void {
  if (hostDrawnAlready(container, where)) return;
  const rail = where === "rail";
  const hint = rail ? "rail-hint" : "field-help";
  const host = state.hostInfo.host;
  const manage = h("button", { type: "button", class: "link-button" }, t("hostModels.manage"));
  manage.addEventListener("click", () => void showPage("models"));
  replace(
    container,
    hostSummaryLine(rail),
    ...hostOthersLines(rail),
    ...hostFixButtons(rail),
    !rail && host?.translation_model ? h("p", { class: hint }, t("host.translation", { model: host.translation_model })) : null,
    host ? hostWarning(host) : null,
    host
      ? hostModelField({
          kind: "asr",
          slot: "final",
          where,
          label: t("host.model"),
          help: null,
          options: hostSlotOptions(host, "final"),
          value: host.current.final,
          rail,
          host,
          container,
        })
      : null,
    hostStatusLine(rail),
    host ? manage : null,
    hostRefreshButton(),
  );
}

/**
 * R6: what to do when the compute host could not be asked — pair, work on this
 * computer, or the settings (重新整理 is always there, hostRefreshButton). The
 * models page always offers both ways out (M12).
 */
function hostFixButtons(rail: boolean, page = false): HTMLButtonElement[] {
  if (state.hostInfo.status !== "error") return [];
  const actions = hostInfoActions(state.hostInfo.code);
  if (page) for (const extra of ["settings", "use_local"] as const) if (!actions.includes(extra)) actions.push(extra);
  return actions.flatMap((action) => {
    // In the settings section the form is right there: no 「去設定」 pointing at itself (S12).
    if (action === "refresh" || (action === "settings" && !rail && !page)) return [];
    const label = action === "pair" ? "start.action.pair" : action === "use_local" ? "remote.useLocal" : "compute.goSettings";
    const button = h("button", { type: "button", class: "link-button" }, t(label));
    button.disabled = !engineReady();
    button.addEventListener("click", () => {
      if (action === "pair") void startClientPairing();
      else if (action === "use_local") void setComputeRole("local");
      else void openRemoteSettings();
    });
    return [button];
  });
}

/** The models page while another computer computes: everything about the compute host's models. */
function drawHostModels(): void {
  const container = el.modelsHostBody;
  const c = computeSettings();
  if (hostDrawnAlready(container, "page")) return;
  if (c.host === "") {
    const go = h("button", { type: "button", class: "ghost" }, t("compute.openSettings"));
    go.addEventListener("click", () => void openRemoteSettings());
    replace(container, h("p", { class: "field-help" }, t("hostModels.noHost")), h("div", {}, go));
    return;
  }
  const failed = state.hostInfo.status === "error";
  // M12: while the compute host cannot be reached, its last report stays visible but locked.
  const host = state.hostInfo.host ?? (failed ? state.lastHost : null);
  const locked = state.hostInfo.host === null;
  const toolbar = h(
    "div",
    { class: "host-toolbar" },
    hostSummaryLine(false),
    h("span", { class: "field-help" }, formatHostPort(c.host, c.port)),
    hostRefreshButton(),
  );
  const fixes = failed ? h("div", { class: "form-actions host-fixes" }, ...hostFixButtons(false, true)) : null;
  if (!host) {
    replace(container, toolbar, fixes, hostStatusLine(false));
    return;
  }
  const field = (kind: ModelKind, slot: ModelSlot, label: StringKey, help: StringKey | null, options: HostModelOption[]) =>
    hostModelField({
      locked,
      kind,
      slot,
      where: "page",
      label: t(label),
      help: help ? t(help) : null,
      options,
      value: kind === "asr" ? host.current[slot] : currentTranslation(host, slot),
      rail: false,
      host,
      container,
    });
  const trFast = translationOptions(host, "fast");
  const trFinal = translationOptions(host, "final");
  replace(
    container,
    toolbar,
    fixes,
    locked ? h("p", { class: "field-help host-last" }, t("hostModels.lastInfo")) : null,
    ...(locked ? [] : hostOthersLines(false)),
    hostWarning(host),
    h("h3", { class: "host-subhead" }, t("hostModels.asrHeading")),
    field("asr", "fast", "hostModels.fast", "hostModels.fastHelp", hostSlotOptions(host, "fast")),
    field("asr", "final", "hostModels.final", "hostModels.finalHelp", hostSlotOptions(host, "final")),
    h("h3", { class: "host-subhead" }, t("hostModels.translationHeading")),
    trFast && trFinal
      ? h(
          "div",
          { class: "field-row" },
          field("translation", "fast", "hostModels.translationFast", null, trFast),
          field("translation", "final", "hostModels.translationFinal", null, trFinal),
        )
      : h("p", { class: "field-help" }, t("hostModels.translationNone")),
    hostPairWarning(host),
    ...hostInstalledTranslations(host),
    ...hostTranslationCatalog(host, locked),
    hostStatusLine(false),
    h("h3", { class: "host-subhead" }, t("hostModels.more")),
    hostDownloadList(host, locked),
  );
}

/** The models the compute host has not downloaded, each with 在運算主機下載 or its progress. */
function hostDownloadList(host: HostInfo, locked: boolean): HTMLElement {
  const rows = hostDownloadRows(host, state.hostDownloads);
  if (!rows.length) return h("p", { class: "field-help" }, t("hostModels.moreNone"));
  const list = h("ul", { class: "host-downloads" });
  for (const row of rows) {
    const action = hostDownloadAction(row.id, row.progress, locked, () => void downloadOnHost(row.id, false));
    const pending = state.hostConfirm;
    const confirm =
      pending?.kind === "download" && pending.id === row.id
        ? hostDownloadConfirm(row.id, () => void downloadOnHost(row.id, true))
        : null;
    list.append(
      h(
        "li",
        {},
        h("span", { class: "model-id" }, row.id),
        row.need ? h("span", { class: "field-help" }, row.need) : null,
        // Memory and speed as two labels (hardware.md 效能告知); a too-heavy one still marked ⚠.
        h(
          "span",
          { class: "perf-tags" },
          ...row.tags.map((tag) =>
            h("span", { class: "perf-tag", "data-kind": tag.kind, "data-tone": tag.tone }, (tag.tone === "over" ? "⚠ " : "") + tag.text),
          ),
        ),
        action,
        confirm,
      ),
    );
  }
  return list;
}

/**
 * A download's progress bar while it runs; otherwise 在運算主機下載 (重新下載
 * after a failure, under the reason). Shared by speech and translation models.
 */
function hostDownloadAction(
  model: string,
  p: HostDownloadProgress | null,
  locked: boolean,
  start: () => void,
): HTMLElement {
  if (p && p.state === "downloading") {
    return h(
      "div",
      { class: "progress" },
      h("progress", { max: 100, value: downloadPercent(p) ?? 0, "aria-label": t("asr.progressLabel", { model }) }),
      h("span", {}, downloadText(p)),
    );
  }
  const failed = p?.state === "error";
  // After a failure the sentence says 「重新下載」: the button is called that too (N3).
  const button = h(
    "button",
    { type: "button", class: "ghost", "aria-label": t(failed ? "asr.redownloadLabel" : "asr.downloadLabel", { model }) },
    failed ? t("common.redownload") : t("hostModels.download"),
  );
  button.disabled = locked || hostLocked();
  button.addEventListener("click", start);
  return h("div", {}, p?.state === "error" ? h("p", { class: "field-error" }, downloadText(p)) : null, button);
}

/** 「這個模型超出負荷，仍要下載？」 under a 超出負荷 model's row. */
function hostDownloadConfirm(model: string, yesClick: () => void): HTMLElement {
  const yes = h("button", { type: "button", class: "danger" }, t("hostModels.downloadYes"));
  yes.disabled = hostLocked();
  yes.addEventListener("click", yesClick);
  const no = h("button", { type: "button", class: "ghost" }, t("host.overNo"));
  no.addEventListener("click", () => {
    state.hostConfirm = null;
    renderHostInfo();
  });
  return h(
    "div",
    { class: "delete-confirm host-confirm", role: "alertdialog" },
    h("p", {}, t("hostModels.downloadHeavy", { model })),
    h("div", { class: "gpu-actions" }, yes, no),
  );
}

/**
 * The translation models installed on the compute host, each with what it is
 * good at, so the names in the two menus above mean something. Nothing when the
 * server did not answer: the menus already say so.
 */
function hostInstalledTranslations(host: HostInfo): HTMLElement[] {
  const rows = hostInstalledTranslationRows(host);
  if (rows === null) return [];
  const heading = h("h4", { class: "host-subhead" }, t("hostModels.installedHeading"));
  if (!rows.length) return [heading, h("p", { class: "field-help" }, t("hostModels.installedNone"))];
  const list = h("ul", { class: "host-downloads" });
  for (const row of rows) {
    list.append(
      h(
        "li",
        { "data-model": row.name },
        h("span", { class: "model-id" }, row.name),
        row.inUse ? h("span", { class: "perf-tags" }, h("span", { class: "tag" }, row.inUse)) : null,
        aboutLine(row.description),
      ),
    );
  }
  return [heading, list];
}

/**
 * The built-in translation models the compute host has not installed, each
 * with 在運算主機下載 or its progress (docs/specs/host-translation-download.md).
 * An older compute host sends no list: the page then says to install them there.
 */
function hostTranslationCatalog(host: HostInfo, locked: boolean): HTMLElement[] {
  const rows = hostTranslationRows(host, state.hostDownloads);
  // M13: an older compute host installs its translation models itself.
  if (rows === null) return [h("p", { class: "field-help" }, t("hostModels.translationOnHost"))];
  const blocked = catalogBlockedText(host);
  const out: HTMLElement[] = [h("h4", { class: "host-subhead" }, t("hostModels.catalogHeading"))];
  if (blocked) out.push(h("p", { class: "field-error" }, blocked));
  if (!rows.length) {
    out.push(h("p", { class: "field-help" }, t("hostModels.catalogNone")));
    return out;
  }
  const list = h("ul", { class: "host-downloads" });
  for (const row of rows) {
    const action = hostDownloadAction(row.name, row.progress, locked || blocked !== null, () => void pullOnHost(row.name, false));
    const pending = state.hostConfirm;
    const confirm =
      pending?.kind === "pull" && pending.id === row.name ? hostDownloadConfirm(row.label, () => void pullOnHost(row.name, true)) : null;
    list.append(
      h(
        "li",
        {},
        h("span", { class: "model-id" }, row.label),
        row.showName ? h("span", { class: "field-help" }, row.name) : null,
        row.size ? h("span", { class: "field-help" }, row.size) : null,
        h(
          "span",
          { class: "perf-tags" },
          ...row.tags.map((tag) =>
            h("span", { class: "perf-tag", "data-kind": tag.kind, "data-tone": tag.tone }, (tag.tone === "over" ? "⚠ " : "") + tag.text),
          ),
          row.recommended ? h("span", { class: "tag" }, row.recommended) : null,
          ...row.notes.map((note) => h("span", { class: "tag tag-warn" }, note)),
        ),
        aboutLine(row.description),
        h("span", { class: "field-help" }, row.license),
        action,
        confirm,
      ),
    );
  }
  out.push(list);
  return out;
}

/** 在運算主機下載 a translation model: a 超出負荷 one asks once (downloading it is still allowed). */
async function pullOnHost(name: string, confirmed: boolean): Promise<void> {
  const host = state.hostInfo.host;
  if (!host) return;
  if (!confirmed && host.translation_catalog?.models.find((m) => m.name === name)?.fit === "over") {
    state.hostConfirm = { kind: "pull", id: name };
    renderHostInfo();
    el.modelsHostBody.querySelector<HTMLButtonElement>(".host-confirm .ghost")?.focus();
    return;
  }
  state.hostConfirm = null;
  // Shown at once; the compute host's events take over from here.
  state.hostDownloads = applyHostDownload(state.hostDownloads, {
    model: name,
    model_kind: "translation",
    downloaded_bytes: 0,
    total_bytes: 0,
    state: "downloading",
    error: null,
    code: null,
  });
  renderHostInfo();
  try {
    await api.remoteHostPullTranslation(name);
  } catch (e) {
    console.error("remote_host_pull_translation failed:", describeError(e), e);
    const next = new Map(state.hostDownloads);
    next.delete(name);
    state.hostDownloads = next;
    notices.add(failureNotice("error.hostDownload", () => hostManageErrorText(engineCode(e), describeError(e))));
    renderHostInfo();
  }
}

/**
 * A model picked from a menu. A 超出負荷 recognition model asks once more
 * (the user may still choose it: the compute host never refuses for load);
 * anything else is applied to the compute host at once.
 */
function chooseHostModel(kind: ModelKind, slot: ModelSlot, id: string, container: HTMLElement): void {
  const host = state.hostInfo.host;
  if (!host) return;
  state.hostModelStatus = null;
  const current = kind === "asr" ? host.current[slot] : currentTranslation(host, slot);
  if (id === current) {
    state.hostConfirm = null;
    renderHostInfo();
    return;
  }
  if (kind === "asr" && needsOverConfirm(host, slot, id)) {
    state.hostConfirm = { kind: "set", model: kind, slot, id };
    renderHostInfo();
    // Every copy shows the question; the one the user is working in takes the focus.
    container.querySelector<HTMLButtonElement>(".host-confirm .ghost")?.focus();
    return;
  }
  state.hostConfirm = null;
  void applyHostModel(kind, slot, id);
}

/** `remote_host_set_models`: saved on the compute host, used from its next session. */
async function applyHostModel(kind: ModelKind, slot: ModelSlot, id: string): Promise<void> {
  if (state.hostModelSaving) return;
  state.hostConfirm = null;
  state.hostModelSaving = true;
  state.hostModelStatus = t("hostModels.applying");
  renderHostInfo();
  let reread = false;
  try {
    const host = await api.remoteHostSetModels(setModelArgs(kind, slot, id));
    // Its answer is newer than any report still on the way.
    hostReads.invalidate();
    if (host) state.hostInfo = { status: "ready", host, error: null, code: null, serving: state.hostInfo.serving };
    else reread = true;
    state.hostModelStatus = t("hostModels.applied");
  } catch (e) {
    console.error("remote_host_set_models failed:", describeError(e), e);
    notices.add(failureNotice("error.setHostModels", () => hostManageErrorText(engineCode(e), describeError(e))));
    state.hostModelStatus = null;
    // Refused perhaps because other computers started using the compute host since the last probe:
    // asking again updates 「還有 N 台電腦在用」 and locks the menus (remote-compute.md 一對多).
    reread = true;
  } finally {
    state.hostModelSaving = false;
    renderHostInfo();
  }
  if (reread) void refreshHostInfo();
}

/** 在運算主機下載: a 超出負荷 model asks once (downloading it is still allowed). */
async function downloadOnHost(id: string, confirmed: boolean): Promise<void> {
  const host = state.hostInfo.host;
  if (!host) return;
  if (!confirmed && host.models.find((m) => m.id === id)?.fit === "over") {
    state.hostConfirm = { kind: "download", id };
    renderHostInfo();
    el.modelsHostBody.querySelector<HTMLButtonElement>(".host-confirm .ghost")?.focus();
    return;
  }
  state.hostConfirm = null;
  // Shown at once; the compute host's events take over from here.
  state.hostDownloads = applyHostDownload(state.hostDownloads, {
    model: id,
    model_kind: "asr",
    downloaded_bytes: 0,
    total_bytes: 0,
    state: "downloading",
    error: null,
    code: null,
  });
  renderHostInfo();
  try {
    await api.remoteHostDownload(id);
  } catch (e) {
    console.error("remote_host_download failed:", describeError(e), e);
    const next = new Map(state.hostDownloads);
    next.delete(id);
    state.hostDownloads = next;
    notices.add(failureNotice("error.hostDownload", () => hostManageErrorText(engineCode(e), describeError(e))));
    renderHostInfo();
  }
}

/** `host_download`: progress of a download on the compute host; when done, its report lists the model. */
function onHostDownload(ev: HostDownloadProgress): void {
  state.hostDownloads = applyHostDownload(state.hostDownloads, ev);
  if (ev.state === "done") {
    confirmNotice(msg("hostModels.downloadDone", { model: ev.model }));
    void refreshHostInfo();
  }
  renderHostInfo();
}

// ----- B: what this computer does for other computers (docs/specs/compute-capacity.md 八, lib/serve.ts)

/** `host_changed`: another computer changed this one's models; say who and what, then show the new settings. */
async function onHostChanged(ev: HostChangedEvent): Promise<void> {
  const before = state.settings;
  confirmNotice({ lazy: () => hostChangedText(before, ev) }, { key: NOTICE_KEYS.hostChanged });
  await reloadSettings();
  renderServe();
}

/** The models this computer uses for other computers: its own settings. */
function serveModels(): ServeModels {
  const s = state.settings ?? DEFAULT_SETTINGS;
  return {
    asr: { fast: s.asr.fast_model, final: s.asr.final_model },
    translation: { fast: s.translation.fast_model, final: s.translation.final_model },
  };
}

function servePanel(): ServePanelView {
  return servePanelView({
    serving: state.serving,
    status: state.remote?.server ?? null,
    models: serveModels(),
    maxClients: computeSettings().max_clients,
    nowMs: Date.now(),
  });
}

/** The subtitle page's 運算主機 panel (serve role only), Start's state and the mode bar. */
function renderServe(): void {
  const serving = computeRole(computeSettings()) === "serve";
  // A later serving must not start from this one's last computers.
  if (!serving && state.serving.received) state.serving = emptyServing();
  el.servePanel.hidden = !serving;
  // T10: the page is about this computer's work for others: its heading says 運算主機, the panel comes first
  // and the subtitle tools (nothing to act on) are hidden. data-i18n follows, so a language switch keeps it.
  if (serving) el.transcriptPage.dataset.role = "serve";
  else delete el.transcriptPage.dataset.role;
  const heading = serving ? "serve.panelLabel" : "transcript.title";
  setIfChanged(el.transcriptHeading.dataset, "i18n", heading);
  setIfChanged(el.transcriptHeading, "textContent", t(heading));
  // The panel takes the empty hint's place.
  renderTranscriptEmpty();
  if (serving) {
    const view = servePanel();
    setIfChanged(el.servePanel.dataset, "tone", view.tone);
    setIfChanged(el.serveTitle, "textContent", view.title);
    el.serveDetail.hidden = view.detail === null;
    setIfChanged(el.serveDetail, "textContent", view.detail ?? "");
    renderServePeerRows(view.peers);
    el.serveLoad.hidden = view.load === null;
    if (view.load) {
      drawLoadView(view.load, {
        block: el.serveLoad,
        bar: el.serveLoadBar,
        fill: el.serveLoadFill,
        line: el.serveLoadLine,
        text: el.serveLoadText,
        detail: el.serveLoadDetail,
      });
    }
    setIfChanged(el.serveAsr, "textContent", view.asrModels);
    setIfChanged(el.serveTranslation, "textContent", view.translationModels);
    el.servePair.hidden = !view.canPair;
    el.servePair.disabled = !engineReady() || state.pairDialog !== null;
    el.serveStop.disabled = !engineReady() || !state.settings || sessionActive() || state.computeBusy || state.serveBusy;
  }
  renderStatus();
  // The mode bar repeats the panel's headline (how many computers), so every `serving` event must reach it too.
  renderModeBar();
}

/**
 * One row per computer using this one, each with its own 中斷連線. Rows are kept
 * by fingerprint and only their text changes: the panel re-renders every second
 * and a rebuilt button would lose the keyboard focus.
 */
function renderServePeerRows(rows: readonly ServePeerRow[]): void {
  const list = el.servePeerList;
  list.hidden = rows.length === 0;
  const wanted = new Set(rows.map((r) => r.fingerprint));
  for (const li of [...list.children] as HTMLElement[]) {
    if (!wanted.has(li.dataset.fingerprint ?? "")) li.remove();
  }
  rows.forEach((row, index) => {
    let li = list.querySelector<HTMLElement>(`li[data-fingerprint="${CSS.escape(row.fingerprint)}"]`);
    if (!li) {
      const button = h("button", { type: "button", class: "serve-button" }, t("serve.disconnect"));
      button.addEventListener("click", () => void disconnectPeer(row.fingerprint));
      li = h("li", { "data-fingerprint": row.fingerprint }, h("span", { class: "serve-peer-text" }), button);
    }
    if (list.children[index] !== li) list.insertBefore(li, list.children[index] ?? null);
    li.toggleAttribute("data-waiting", row.waiting);
    const text = li.querySelector<HTMLElement>(".serve-peer-text");
    if (text) setIfChanged(text, "textContent", row.text);
    const button = li.querySelector<HTMLButtonElement>("button");
    if (button) {
      setIfChanged(button, "textContent", t("serve.disconnect"));
      setAttributeIfChanged(button, "aria-label", `${t("serve.disconnect")}: ${row.name}`);
      button.disabled = !engineReady() || state.serveBusy;
    }
  });
}

/** The bar along the top: which role this computer is in (lib/mode-bar.ts). */
function renderModeBar(): void {
  const c = computeSettings();
  const view = modeBarView({
    compute: c,
    host: state.hostInfo.host,
    rttMs: state.rttMs,
    session: state.sessionState,
    reconnecting: state.reconnecting,
    serveHeadline: computeRole(c) === "serve" ? servePanel().headline : "",
  });
  setIfChanged(document.body.dataset, "mode", view.tone);
  for (const icon of el.modeIcons) icon.toggleAttribute("hidden", icon.dataset.icon !== view.icon);
  setIfChanged(el.modeText, "textContent", view.text);
  el.modeLink.hidden = view.link === null;
  if (view.link) setIfChanged(el.modeLink.dataset, "link", view.link);
  setIfChanged(el.modeLinkText, "textContent", view.linkText ?? "");
}

// ---------------------------------------------------------------- computing load (lib/load.ts)

/**
 * The rail's 運算負荷 while subtitles run: bar, two-minute chart, plain words
 * and small print. A remote session's numbers are the compute host's.
 */
function renderLoad(): void {
  const running = state.sessionState === "running";
  el.loadBlock.hidden = !running;
  if (!running) return;
  const remote = computeRole(computeSettings()) === "remote";
  setIfChanged(el.loadHeading, "textContent", t(remote ? "rail.loadRemote" : "rail.load"));
  drawLoadView(loadView(state.load), {
    block: el.loadBlock,
    bar: el.loadBar,
    fill: el.loadFill,
    line: el.loadLine,
    text: el.loadText,
    detail: el.loadDetail,
  });
}

/** The elements of one load view: the rail's, or the 運算主機 panel's (the same component). */
interface LoadParts {
  block: HTMLElement;
  bar: HTMLElement;
  fill: HTMLElement;
  line: SVGPathElement;
  text: HTMLElement;
  detail: HTMLElement;
}

function drawLoadView(view: LoadView, parts: LoadParts): void {
  setIfChanged(parts.block.dataset, "level", view.level);
  // Scaled, not resized (see .meter-fill): this runs once a second.
  setIfChanged(parts.fill.style, "transform", `scaleX(${(view.percent ?? 0) / 100})`);
  setAttributeIfChanged(parts.bar, "aria-valuenow", String(view.percent ?? 0));
  // The line already reads 「負荷 78%・接近上限」 (lib/load.ts loadLine).
  setAttributeIfChanged(parts.bar, "aria-valuetext", view.text);
  setAttributeIfChanged(parts.bar, "aria-label", t("load.chart"));
  setAttributeIfChanged(parts.line, "d", view.path);
  setIfChanged(parts.text, "textContent", view.text);
  parts.detail.hidden = view.detail === null;
  setIfChanged(parts.detail, "textContent", view.detail ?? "");
}

// ----- B: providing compute to other computers

/** The listen address the menu should show: the user's unsaved pick, else the engine's. */
function wantedListenHost(): string {
  if (el.serveHost.dataset.touched) return el.serveHost.value;
  return state.remote?.server.listen_host || computeSettings().listen_host;
}

function renderServeSection(): void {
  const r = state.remote;
  const ready = engineReady() && r !== null;
  const identity =
    r === null
      ? state.remoteLoadError
        ? t("remote.loadFailed", { reason: state.remoteLoadError })
        : t("common.loading")
      : r.identity
        ? t("serve.identity", { fingerprint: r.identity.fingerprint })
        : t("serve.identityError", { error: r.identity_error ?? t("common.unknown") });
  setIfChanged(el.serveIdentity, "textContent", identity);
  const identityBroken = r === null ? state.remoteLoadError !== null : r.identity === null;
  el.serveIdentity.classList.toggle("field-error", identityBroken);
  // A broken identity is the one technical detail that needs the user: it is not left folded away.
  if (identityBroken) el.serveTech.open = true;
  renderIdentityReset(r, ready);

  // S3: the menu says which network each address is on; with a single address it is chosen already.
  const addresses = listenHostOptions(r, computeSettings().listen_host);
  let wanted = wantedListenHost();
  if (wanted === "" && addresses.length === 1) wanted = addresses[0] ?? "";
  replace(
    el.serveHost,
    h("option", { value: "" }, t("serve.listenHostChoose")),
    ...addresses.map((address) => h("option", { value: address }, addressLabel(address))),
  );
  el.serveHost.value = wanted;
  el.serveHost.disabled = !ready || state.serveBusy;
  if (!el.servePort.dataset.touched) el.servePort.value = String(r?.server.port ?? computeSettings().listen_port);
  el.servePort.disabled = !ready || state.serveBusy;

  el.serveEnabled.checked = r?.server.enabled ?? computeSettings().server_enabled;
  // While switching: aria-disabled, not disabled, so keyboard focus stays on the switch (X-01);
  // its click handler ignores presses meanwhile.
  el.serveEnabled.disabled = !ready;
  setAttributeIfChanged(el.serveEnabled, "aria-disabled", String(state.serveBusy));
  setAttributeIfChanged(el.serveEnabled, "aria-busy", String(state.serveBusy));
  setIfChanged(el.serveState, "textContent", r ? serverStateText(r.server) : "");
  el.serveState.classList.toggle("field-error", Boolean(r?.server.error));
  // S4: pairing needs this computer to be accepting connections; until then the button says why.
  const canPair = ready && Boolean(r?.server.listening);
  setAttributeIfChanged(el.servePairOpen, "aria-disabled", String(!canPair));
  setIfChanged(el.servePairHelp, "textContent", t(canPair || !ready ? "serve.pairOpenHelp" : "serve.pairNeedsServing"));

  renderMaxClients(ready);
  const peers = r?.server.peers ?? [];
  if (peers.length === 0) {
    replace(el.serveCurrent, h("p", { class: "field-help" }, serverPeerText(null)));
  } else {
    replace(
      el.serveCurrent,
      ...peers.map((peer) => {
        const disconnect = h(
          "button",
          { type: "button", class: "ghost", "aria-label": `${t("serve.disconnect")}: ${peer.name}` },
          t("serve.disconnect"),
        );
        disconnect.disabled = !ready || state.serveBusy;
        disconnect.addEventListener("click", () => void disconnectPeer(peer.fingerprint));
        return h("div", { class: "remote-current" }, h("p", { class: "field-help" }, serverPeerText(peer)), disconnect);
      }),
    );
  }
  renderTrustedList(el.servePeers, r?.peers ?? null, "peer", "serve.peersEmpty");
}

/** S3: why the switch did not turn on, under the menu, with focus there. */
function showServeHostError(message: string): void {
  el.serveHostError.textContent = message;
  el.serveHost.setAttribute("aria-invalid", String(message !== ""));
  el.serveHost.closest(".field")?.classList.toggle("has-error", message !== "");
}

/**
 * `remote_server_set` with the chosen address and port (the engine saves them in
 * `compute`). Turning on without a network chosen is not sent at all (S3): the
 * switch stays off and the menu says what is missing.
 */
async function applyServe(enabled: boolean): Promise<void> {
  if (state.serveBusy) return;
  const listenHost = el.serveHost.value;
  if (enabled && listenHost === "") {
    el.serveEnabled.checked = false;
    showServeHostError(t("serve.chooseFirst"));
    el.serveHost.focus();
    return;
  }
  showServeHostError("");
  const port = parseListenPort(el.servePort.value);
  // Only turning on (or changing while on) needs the port; turning off must always work.
  if (port === null && enabled) {
    el.servePortError.textContent = portRangeError();
    el.servePort.setAttribute("aria-invalid", "true");
    renderServeSection();
    revealInPage(el.servePort.closest<HTMLElement>(".field") ?? el.servePort);
    el.servePort.focus({ preventScroll: true });
    return;
  }
  el.servePortError.textContent = "";
  el.servePort.removeAttribute("aria-invalid");
  state.serveBusy = true;
  renderServeSection();
  let applied = false;
  try {
    adoptRemote(await api.remoteServerSet(enabled, listenHost || null, port));
    delete el.serveHost.dataset.touched;
    delete el.servePort.dataset.touched;
    applied = true;
  } catch (e) {
    if (engineCode(e) === "remote_no_listen_host") showServeHostError(describeError(e));
    else reportError("error.serveSet", e);
  } finally {
    state.serveBusy = false;
    renderServeSection();
  }
  if (!applied) return;
  // The engine wrote `compute.server_enabled` / `listen_host` / `listen_port` (and `mode` when turned on).
  await syncComputeSettings();
  afterComputeChange();
}

/**
 * 重設配對 (S9: was 重建這台電腦的身分): always offered (a damaged identity is
 * the main reason, and then it is the only way out), with an in-place
 * confirmation that says every paired computer has to pair again; Esc = 取消.
 */
function renderIdentityReset(r: RemoteStatus | null, ready: boolean): void {
  const broken = r !== null && r.identity === null;
  const busy = state.identityReset === "busy";
  if (state.identityReset === "confirm") {
    if (el.serveIdentityActions.querySelector(".delete-confirm")) return;
    const yes = h("button", { type: "button", class: "danger" }, t("serve.identityResetYes"));
    yes.disabled = !ready;
    yes.addEventListener("click", () => void resetIdentity());
    const no = h("button", { type: "button", class: "ghost" }, t("serve.identityResetNo"));
    no.addEventListener("click", () => closeIdentityConfirm());
    const box = h(
      "div",
      { class: "delete-confirm", role: "group" },
      h("p", {}, t("serve.identityResetConfirm")),
      h("div", { class: "gpu-actions" }, yes, no),
    );
    box.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      closeIdentityConfirm();
    });
    replace(el.serveIdentityActions, box);
    return;
  }
  const button = h("button", { type: "button", class: broken ? "primary" : "ghost", id: "serve-identity-reset" }, t("serve.identityReset"));
  button.disabled = !ready || busy || state.pairDialog !== null || state.serveBusy;
  button.addEventListener("click", () => {
    state.identityReset = "confirm";
    renderServeSection();
    el.serveIdentityActions.querySelector<HTMLButtonElement>(".ghost")?.focus();
  });
  replace(
    el.serveIdentityActions,
    broken ? h("p", { class: "field-help" }, t("serve.identityErrorFix")) : null,
    button,
  );
}

function closeIdentityConfirm(): void {
  state.identityReset = "idle";
  renderServeSection();
  byId<HTMLButtonElement>("serve-identity-reset").focus();
}

async function resetIdentity(): Promise<void> {
  if (state.identityReset === "busy") return;
  state.identityReset = "busy";
  renderServeSection();
  try {
    adoptRemote(await api.remoteIdentityReset());
    confirmNotice(msg("serve.identityResetDone"));
  } catch (e) {
    if (engineCode(e) === "session_active") notices.add({ kind: "error", text: msg("serve.identityResetBusy") });
    else reportError("error.identityReset", e);
  } finally {
    state.identityReset = "idle";
    renderServeSection();
  }
}

/**
 * 最多同時幾台電腦 (1–8, `compute.max_clients`): saved on change (ADR 0006).
 * Lowering it below the computers connected now only turns new ones away.
 */
function renderMaxClients(ready: boolean): void {
  const select = el.serveMaxClients;
  const [low, high] = MAX_CLIENTS_RANGE;
  if (select.options.length !== high - low + 1 || select.dataset.locale !== getLocale()) {
    replace(
      select,
      ...Array.from({ length: high - low + 1 }, (_, i) =>
        h("option", { value: String(low + i) }, tp("serve.maxClientsOption", low + i)),
      ),
    );
    select.dataset.locale = getLocale();
  }
  if (!state.maxClientsSaving) select.value = String(computeSettings().max_clients);
  select.disabled = !ready || state.maxClientsSaving;
}

async function saveMaxClients(value: number): Promise<void> {
  if (state.maxClientsSaving || !Number.isInteger(value)) return;
  state.maxClientsSaving = true;
  renderServeSection();
  try {
    const { settings, revision } = await api.settingsSet({ compute: { max_clients: value } });
    adoptSettings(settings, revision);
  } catch (e) {
    reportError("error.saveMaxClients", e);
  } finally {
    state.maxClientsSaving = false;
    renderServeSection();
    renderServe();
  }
}

/** 中斷連線 of one computer (its fingerprint) using this compute host. */
async function disconnectPeer(fingerprint: string): Promise<void> {
  if (state.serveBusy) return;
  state.serveBusy = true;
  renderServeSection();
  try {
    await api.remoteDisconnect(fingerprint);
  } catch (e) {
    reportError("error.disconnect", e);
  } finally {
    state.serveBusy = false;
    void refreshRemote();
    renderServeSection();
  }
}

/** 允許新的電腦配對 while this computer does not accept connections yet: go to what is missing (S4). */
function showServePrerequisite(): void {
  revealInPage(el.serveBlock);
  if (el.serveHost.value === "") {
    showServeHostError(t("serve.chooseFirst"));
    el.serveHost.focus({ preventScroll: true });
  } else {
    el.serveEnabled.focus({ preventScroll: true });
  }
}

/** 允許新的電腦配對: opens the 5-minute window; the dialog follows the `pairing` events. */
async function openServerPairing(): Promise<void> {
  if (state.pairDialog && !isPairDialogFinished(state.pairDialog)) return;
  const attempt = ++pairAttempt;
  setPairDialog(openPairDialog("server"));
  try {
    adoptRemote(await api.remotePairOpen());
    if (attempt === pairAttempt) setPairDialog(pairCommandDone(state.pairDialog, Date.now()));
  } catch (e) {
    console.error("remote_pair_open failed:", describeError(e), e);
    if (attempt === pairAttempt) setPairDialog(pairCommandFailed(state.pairDialog, describeError(e), engineCode(e)));
  }
}

// ----- the pairing dialog (both roles)

const PAIR_ACTION_TEXT: Readonly<Record<PairAction, StringKey>> = {
  yes: "pair.yes",
  no: "pair.no",
  submit: "pair.submit",
  cancel: "pair.cancel",
  close: "pair.close",
  retry: "pair.retry",
  reopen: "pair.reopen",
  edit_address: "pair.editAddress",
  choose_address: "pair.chooseAddress",
  use_host: "pair.useHost",
};

/** The dialog's buttons, made once (wireRemote) and only shown, hidden or relabelled (X-05). */
const pairButtons = new Map<PairAction, HTMLButtonElement>();
/** Where focus goes back when the dialog closes: the button that opened it (S7). */
let pairFocus: FocusReturn | null = null;
/** Redraws the server's countdown once a second while it shows. */
let pairTick: number | undefined;
/** The step whose buttons focus was last placed on; a new step starts on its main button. */
let pairStepKey: string | null = null;
/**
 * Counts pairings started (配對, 允許新的電腦配對, 重試) and dialogs closed: a command's
 * answer applies only while its attempt is still the current one.
 */
let pairAttempt = 0;

function setPairDialog(next: PairDialog | null): void {
  if (next === null) pairAttempt++;
  const enteringDigits = next?.phase === "enter_digits" && state.pairDialog?.phase !== "enter_digits";
  state.pairDialog = next;
  if (enteringDigits) {
    el.pairDigitsInput.value = "";
    el.pairDigitsError.textContent = "";
  }
  renderPairDialog();
  if (enteringDigits) el.pairDigitsInput.focus();
  // S12: a failed pairing leaves the address saved; next to it, say it is not paired (not an error style).
  if (next?.role === "client" && next.phase === "failed") sayInSection(el.remoteStatus, t("remote.notPaired"));
  if (next?.role === "client" && next.phase === "done") {
    el.remoteStatus.textContent = "";
    if (el.settingsAnnounce.textContent === t("remote.notPaired")) el.settingsAnnounce.textContent = "";
  }
  renderRemoteSection();
  renderServeSection();
}

function pairDialogContext(): PairDialogContext {
  const r = state.remote;
  const c = computeSettings();
  return {
    listenHost: r?.server.listen_host || c.listen_host || null,
    listenPort: r?.server.port ?? c.listen_port,
    now: Date.now(),
    usingHost: computeRole(c) === "remote",
  };
}

function renderPairDialog(): void {
  const d = state.pairDialog;
  if (!d) {
    window.clearInterval(pairTick);
    pairTick = undefined;
    pairStepKey = null;
    if (el.pairDialog.open) el.pairDialog.close();
    return;
  }
  const view = pairDialogView(d, pairDialogContext());
  el.pairDialog.dataset.tone = view.tone;
  setIfChanged(el.pairTitle, "textContent", view.title);
  setIfChanged(el.pairText, "textContent", view.text);
  const steps = view.steps ?? [];
  el.pairSteps.hidden = steps.length === 0;
  if (el.pairSteps.dataset.text !== steps.join("\n")) {
    el.pairSteps.dataset.text = steps.join("\n");
    replace(el.pairSteps, ...steps.map((step) => h("li", {}, step)));
  }
  el.pairAddress.hidden = view.address === null;
  setIfChanged(el.pairHost, "textContent", view.address?.host ?? "");
  setIfChanged(el.pairPort, "textContent", view.address?.port ?? "");
  el.pairCountdown.hidden = view.countdown === null;
  setIfChanged(el.pairCountdown, "textContent", view.countdown ?? "");
  el.pairDigits.hidden = view.digits === null;
  setIfChanged(el.pairDigits, "textContent", view.digits ?? "");
  el.pairDigitsForm.hidden = !view.digitsInput;
  el.pairDigitsInput.disabled = view.busy;
  const primary = primaryPairAction(view.actions);
  for (const [action, button] of pairButtons) {
    button.hidden = !view.actions.includes(action);
    setIfChanged(button, "className", action === primary ? "primary" : "ghost");
    setIfChanged(button, "textContent", t(PAIR_ACTION_TEXT[action]));
    // Cancel stays available while a step is in flight: the user can always back out.
    button.disabled = view.busy && action !== "cancel";
  }
  if (view.countdown !== null && pairTick === undefined) pairTick = window.setInterval(renderPairDialog, 1000);
  if (view.countdown === null && pairTick !== undefined) {
    window.clearInterval(pairTick);
    pairTick = undefined;
  }
  if (!el.pairDialog.open) {
    pairFocus = rememberFocus(document, () => [el.pages[state.page].querySelector<HTMLElement>("h1")]);
    el.pairDialog.showModal();
  }
  // X-05: focus is always on something in the dialog; a new step (or a just opened dialog) starts on its main
  // button or the digit field, not on whatever the browser picked (the first 複製).
  const stepKey = `${d.role}:${d.phase}:${view.actions.join()}`;
  const newStep = stepKey !== pairStepKey;
  pairStepKey = stepKey;
  const active = document.activeElement;
  const lost =
    !(active instanceof HTMLElement) || active === el.pairDialog || !el.pairDialog.contains(active) || !canTakeFocus(active);
  if (newStep || lost) {
    firstFocusable([
      view.digitsInput ? el.pairDigitsInput : null,
      primary ? (pairButtons.get(primary) ?? null) : null,
      pairButtons.get("cancel") ?? null,
      pairButtons.get("close") ?? null,
    ])?.focus();
  }
}

async function onPairAction(action: PairAction): Promise<void> {
  const d = state.pairDialog;
  if (!d) return;
  switch (action) {
    case "close":
      setPairDialog(null);
      void refreshRemote();
      return;
    case "cancel":
      setPairDialog(null);
      try {
        await api.remotePairCancel();
      } catch (e) {
        reportError("error.pairCancel", e);
      }
      void refreshRemote();
      return;
    case "yes":
    case "no":
      setPairDialog(pairAnswering(d));
      try {
        await api.remotePairConfirmSame(action === "yes");
      } catch (e) {
        console.error("remote_pair_confirm failed:", describeError(e), e);
        setPairDialog(pairCommandFailed(state.pairDialog, describeError(e), engineCode(e)));
      }
      return;
    case "submit":
      await submitPairDigits();
      return;
    // The dialog stays open and starts over, so focus and the close handler are not disturbed.
    case "retry":
    case "reopen":
      if (d.role === "client") await startClientPairing();
      else await openServerPairing();
      return;
    case "edit_address":
      setPairDialog(null);
      revealInPage(el.remoteHost.closest<HTMLElement>(".field") ?? el.remoteBlock);
      el.remoteHost.focus({ preventScroll: true });
      return;
    case "choose_address":
      setPairDialog(null);
      showServePrerequisite();
      return;
    case "use_host":
      setPairDialog(null);
      void refreshRemote();
      await setComputeRole("remote");
      return;
  }
}

async function submitPairDigits(): Promise<void> {
  const d = state.pairDialog;
  if (!d || d.phase !== "enter_digits" || d.busy) return;
  const raw = el.pairDigitsInput.value;
  const error = digitsInputError(raw);
  el.pairDigitsError.textContent = error ?? "";
  el.pairDigitsInput.setAttribute("aria-invalid", String(error !== null));
  if (error) {
    el.pairDigitsInput.focus();
    return;
  }
  setPairDialog(pairAnswering(d));
  try {
    await api.remotePairConfirmDigits(normalizeDigits(raw));
  } catch (e) {
    console.error("remote_pair_confirm failed:", describeError(e), e);
    setPairDialog(pairCommandFailed(state.pairDialog, describeError(e), engineCode(e)));
  }
}

/** Tab and Shift+Tab stay inside a modal dialog, wrapping at both ends (X-05). */
function trapTab(dialog: HTMLDialogElement): void {
  dialog.addEventListener("keydown", (e) => {
    if (e.key !== "Tab") return;
    const items = Array.from(
      dialog.querySelectorAll<HTMLElement>("button, input, select, textarea, a[href], [tabindex]:not([tabindex='-1'])"),
    ).filter((item) => canTakeFocus(item));
    const active = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const target = wrapTabTarget(items, active, e.shiftKey);
    if (!target) return;
    e.preventDefault();
    target.focus();
  });
}

/** 複製 next to the address or port in the waiting step (S5). */
async function copyPairValue(button: HTMLButtonElement, value: string, what: StringKey): Promise<void> {
  try {
    await navigator.clipboard.writeText(value);
    button.textContent = t("pair.copied", { what: t(what) });
    window.setTimeout(() => (button.textContent = t("pair.copy")), 2000);
  } catch (e) {
    // The value stays on screen in large type; selecting it by hand still works.
    console.error("clipboard write failed:", describeError(e), e);
  }
}

/** Remote compute controls (rail, both settings sections, the dialog). */
function wireRemote(): void {
  radioGroups.compute = wireRadioGroup(el.computeChoices, {
    onSelect: (button) => {
      const role = button.dataset.compute;
      if (role === "local" || role === "remote" || role === "serve") void setComputeRole(role);
    },
    // Choosing a role starts or stops accepting other computers: arrows only move, Space/Enter choose.
    selectOnArrow: false,
  });
  el.computeSettings.addEventListener("click", () => void openRemoteSettings());
  el.computePair.addEventListener("click", () => void openServerPairing());
  el.remoteForm.addEventListener("input", () => {
    state.remoteDirty = true;
    // Saved only when submitted: quitting lists an address typed and not submitted.
    syncCloseGuard();
    el.remoteStatus.textContent = "";
  });
  el.remoteForm.addEventListener("submit", (e) => {
    e.preventDefault();
    void submitRemoteForm();
  });
  el.remotePair.addEventListener("click", () => {
    if (!isAriaDisabled(el.remotePair)) void startClientPairing();
  });
  el.serveEnabled.addEventListener("click", (e) => {
    // Busy switching (aria-disabled): the press must not flip the box.
    if (isAriaDisabled(el.serveEnabled)) e.preventDefault();
  });
  el.serveEnabled.addEventListener("change", () => void applyServe(el.serveEnabled.checked));
  el.serveMaxClients.addEventListener("change", () => void saveMaxClients(Number(el.serveMaxClients.value)));
  el.serveHost.addEventListener("change", () => {
    el.serveHost.dataset.touched = "1";
    showServeHostError("");
    // While serving, a new address or port takes effect at once; otherwise with the switch.
    if (state.remote?.server.enabled) void applyServe(true);
  });
  el.servePort.addEventListener("input", () => {
    el.servePort.dataset.touched = "1";
    el.servePortError.textContent = "";
    el.servePort.removeAttribute("aria-invalid");
  });
  el.servePort.addEventListener("change", () => {
    if (state.remote?.server.enabled) void applyServe(true);
  });
  el.servePairOpen.addEventListener("click", () => {
    if (isAriaDisabled(el.servePairOpen)) showServePrerequisite();
    else void openServerPairing();
  });
  el.servePair.addEventListener("click", () => void openServerPairing());
  el.serveStop.addEventListener("click", () => void setComputeRole("local"));
  for (const action of PAIR_ACTIONS) {
    const button = h("button", { type: "button", class: "ghost", "data-action": action }, t(PAIR_ACTION_TEXT[action]));
    button.hidden = true;
    button.addEventListener("click", () => void onPairAction(action));
    pairButtons.set(action, button);
    el.pairActions.append(button);
  }
  trapTab(el.pairDialog);
  el.pairCopyHost.addEventListener("click", () => void copyPairValue(el.pairCopyHost, el.pairHost.textContent ?? "", "pair.addressLabel"));
  el.pairCopyPort.addEventListener("click", () => void copyPairValue(el.pairCopyPort, el.pairPort.textContent ?? "", "pair.portLabel"));
  // Esc: a finished dialog just closes; an open pairing is cancelled, never left running unseen.
  el.pairDialog.addEventListener("cancel", (e) => {
    e.preventDefault();
    const d = state.pairDialog;
    void onPairAction(d && isPairDialogFinished(d) ? "close" : "cancel");
  });
  // The browser may close a modal dialog itself (a repeated Esc); the pairing must not keep running unseen.
  el.pairDialog.addEventListener("close", () => {
    // Dispatched later than close(): when a new pairing already reopened the dialog, it is not about that one.
    if (el.pairDialog.open) return;
    const d = state.pairDialog;
    if (d) void onPairAction(isPairDialogFinished(d) ? "close" : "cancel");
    // S7: back to the button that opened it (or the page heading when that button is gone).
    pairFocus?.restore(el.pairDialog);
    pairFocus = null;
  });
  el.pairDigitsForm.addEventListener("submit", (e) => {
    e.preventDefault();
    void submitPairDigits();
  });
  el.pairDigitsInput.addEventListener("input", () => {
    el.pairDigitsError.textContent = "";
    el.pairDigitsInput.removeAttribute("aria-invalid");
  });
}

// ---------------------------------------------------------------- about

/** The engine runs on macOS (its `engine.info`): the Mac-only Preview line and 「打開系統設定」 buttons. */
function onMac(): boolean {
  return state.bridge?.info?.platform === "macos";
}

function renderAbout(): void {
  // PLAN 修訂・macOS: not verified on a real Mac yet; 複製診斷資訊 is right under it. The app's own
  // platform (app_about) needs no engine: the label is there even when the engine does not start.
  el.aboutPreview.hidden = !(state.about?.platform === "macos" || onMac());
  const a = state.about;
  el.aboutLicense.textContent = a ? t("about.license", { license: a.license }) : "";
  const app = a?.app_licenses ?? null;
  const engine = a?.engine_licenses ?? null;
  if (app || engine) {
    // Each folder is listed on its own line so its path stays selectable.
    replace(
      el.aboutThirdParty,
      t("about.thirdPartyHead"),
      app && h("br"),
      app && t("about.thirdPartyApp"),
      app && h("span", { class: "url" }, app),
      engine && h("br"),
      engine && t("about.thirdPartyEngine"),
      engine && h("span", { class: "url" }, engine),
    );
  } else {
    el.aboutThirdParty.textContent = t("about.thirdPartyDev");
  }
  el.openAppLicenses.hidden = !app;
  el.openEngineLicenses.hidden = !engine;
}

/**
 * "複製診斷資訊": builds the redacted report (lib/diagnostics.ts) from what this
 * window already knows — no engine call, so the click's user activation is
 * still valid for the clipboard. If the clipboard is refused, the text is
 * shown for copying by hand.
 */
async function copyDiagnostics(status: HTMLElement = el.diagnosticsStatus): Promise<void> {
  const text = buildDiagnostics({
    appVersion: state.appVersion,
    uiLocale: getLocale(),
    userAgent: navigator.userAgent,
    bridgePhase: state.bridge?.phase ?? null,
    bridgeDetail: state.bridge?.detail ?? null,
    engine: state.bridge?.info ?? null,
    sessionState: state.sessionState,
    hardware: state.hardware?.hardware ?? null,
    settings: state.settings,
    settingsPath: state.settingsPath,
    recentLog: recentLog.entries(),
    now: new Date(),
  });
  try {
    await navigator.clipboard.writeText(text);
    el.diagnosticsText.hidden = true;
    status.textContent = t("about.diagnosticsCopied");
  } catch (e) {
    console.error("clipboard write failed:", describeError(e), e);
    // The text to copy by hand lives on the 關於 section; go there when asked from elsewhere (the first card).
    if (status !== el.diagnosticsStatus) {
      await showPage("settings");
      revealInPage(byId("settings-about"));
    }
    el.diagnosticsText.value = text;
    el.diagnosticsText.hidden = false;
    el.diagnosticsText.select();
    el.diagnosticsStatus.textContent = t("about.diagnosticsManual");
  }
}

async function openLicenses(folder: LicenseFolder): Promise<void> {
  try {
    await api.openThirdPartyLicenses(folder);
  } catch (e) {
    reportError("error.openLicenses", e);
  }
}

// ---------------------------------------------------------------- interface language

/** Per-viewer cache of `ui.locale`, so the first paint already uses the chosen language. */
const UI_LOCALE_CACHE_KEY = "kikitori.uiLocale";

function readCachedUiLocale(): UiLocalePreference {
  try {
    const v = window.localStorage.getItem(UI_LOCALE_CACHE_KEY);
    if (v === "system" || isUiLocale(v)) return v;
  } catch (e) {
    // localStorage 可能被停用；只是少了快取，設定檔讀到後仍會套用正確的語系。
    console.warn("cannot read the cached interface language:", e);
  }
  return "system";
}

function cacheUiLocale(pref: UiLocalePreference): void {
  try {
    window.localStorage.setItem(UI_LOCALE_CACHE_KEY, pref);
  } catch (e) {
    console.warn("cannot cache the interface language:", e);
  }
}

/** Switches to `pref` (re-rendering everything through `onLocaleChanged`). */
function applyUiLocale(pref: UiLocalePreference): void {
  state.uiLocale = pref;
  cacheUiLocale(pref);
  setLocale(localeForPreference(pref, systemLanguages()));
}

/**
 * The saved `ui.locale` arrived (engine start): it wins over the cache, unless
 * the user picked a language while the engine was not ready — then that choice
 * is saved now instead.
 */
async function syncUiLocale(saved: UiLocalePreference): Promise<void> {
  if (state.uiLocaleUnsaved) {
    await saveUiLocale(state.uiLocale);
    return;
  }
  if (saved !== state.uiLocale) applyUiLocale(saved);
}

async function saveUiLocale(pref: UiLocalePreference): Promise<void> {
  if (!engineReady()) {
    state.uiLocaleUnsaved = true;
    return;
  }
  try {
    const { settings, revision } = await api.settingsSet(uiLocalePatch(pref));
    adoptSettings(settings, revision);
    state.uiLocaleUnsaved = false;
  } catch (e) {
    state.uiLocaleUnsaved = true;
    reportError("error.saveUiLocale", e);
  }
}

/** The user picked a language in the settings page: apply at once, then save. */
async function chooseUiLocale(pref: UiLocalePreference): Promise<void> {
  applyUiLocale(pref);
  await saveUiLocale(pref);
}

function renderUiLocaleOptions(): void {
  replace(
    el.uiLocale,
    h("option", { value: "system" }, t("settings.uiLocaleSystem")),
    ...UI_LOCALES.map((l) => h("option", { value: l, lang: htmlLangForLocale(l) }, NATIVE_NAMES[l])),
  );
  el.uiLocale.value = state.uiLocale;
}

/** The overlay window follows the main window's language (through Rust, see overlay.rs). */
async function pushOverlayLocale(): Promise<void> {
  try {
    state.overlay = await api.overlaySetLocale(getLocale());
  } catch (e) {
    reportError("error.setOverlayLocale", e);
  }
}

/** Redraws every text from state in the new language, notices included (X-04). */
function onLocaleChanged(): void {
  applyStatic(document);
  noticeBar.redraw();
  renderUiLocaleOptions();
  if (state.check.state === "unavailable" && !engineReady()) {
    state.check = { state: "unavailable", message: t("check.engineNotReady") };
  }
  renderStatus();
  renderModeNotes();
  renderDevices();
  renderTranscript();
  renderOverlay();
  renderTranslationSwitches();
  renderFurigana();
  renderSpeakers();
  renderLanguages();
  renderStartDownloads();
  renderHardware();
  renderModels();
  renderCheck();
  renderSettingsPath();
  renderAbout();
  renderPerfCard();
  renderTranscriptEmpty();
  renderSessionInfoPreview();
  renderCleared();
  renderNewLines();
  renderOutputPaths();
  renderTranslationGuide();
  renderGlossary();
  renderMetrics();
  renderRemote();
  renderPairDialog();
  fieldStatus.redraw();
  renderAppearanceReset();
  renderTranslationKey(true);
  renderStorage(true);
  el.glossaryActions.querySelector(".delete-confirm")?.remove();
  renderGlossaryResetConfirm();
  if (el.leaveDialog.open) renderLeaveDialog();
  void pushOverlayLocale();
}

// ---------------------------------------------------------------- 下載位置 (model-storage-location.md)

/** True while kikitori's downloads are being moved (this window started it or the engine says so). */
function storageMoving(): boolean {
  return state.storage.moving || state.storage.info?.moving === true;
}

/** The chosen folder is missing (an unplugged drive): starting and downloading wait (start-readiness). */
function storageUnavailable(): boolean {
  return state.storage.info !== null && !state.storage.info.available;
}

/** Bumped by every `storage_done`, so a start whose move already ended does not mark it moving again. */
let storageDoneCount = 0;

function setStorageMoving(moving: boolean): void {
  const before = storageMoving();
  state.storage.moving = moving;
  if (!moving && state.storage.info) state.storage.info = { ...state.storage.info, moving: false };
  if (storageMoving() === before) return;
  // 開始 and the download buttons say why they wait; closing the window asks first (close guard).
  renderStatus();
  syncCloseGuard();
  if (state.page === "models") renderModels();
  renderModelsStorageNote();
}

function renderModelsStorageNote(): void {
  el.modelsStorageNote.hidden = !storageMoving();
}

/** Reads `storage.info`: where the downloads are, how much they take and the room left. */
async function refreshStorage(): Promise<void> {
  if (!engineReady()) return;
  try {
    const info = await api.storageInfo();
    const unavailableBefore = storageUnavailable();
    state.storage.info = info;
    state.storage.loadError = null;
    setStorageMoving(info.moving || (state.storage.moving && state.storage.progress !== null));
    if (storageUnavailable() !== unavailableBefore) renderStatus();
  } catch (e) {
    console.error("storage_info failed:", describeError(e), e);
    state.storage.loadError = msg("storage.loadFailed", { reason: { lazy: () => describeError(e) } });
  }
  renderStorage();
}

/** The 開始 note's and the checklist's 「開啟下載位置設定」. */
async function openStorageSettings(): Promise<void> {
  await showPage("settings");
  revealInPage(el.storageBlock);
  const target = [el.storageRetry, el.storageCancel, el.storageChange].find((b) => canTakeFocus(b) && !b.disabled);
  target?.focus({ preventScroll: true });
}

function storageStatus(text: NoticeText, tone: "ok" | "error"): void {
  state.storage.status = { text, tone };
}

/** Why a storage request failed: its own sentence for the storage codes, else the general text. */
function storageReason(e: unknown): NoticeText {
  const key = storageFailureReason(engineCode(e));
  return key ? msg(key) : { lazy: () => describeError(e) };
}

/** 變更位置…: the system folder picker, then the check of what was picked. */
async function pickStorageFolder(): Promise<void> {
  if (!currentStorageControls().change) return;
  let dir: string | null;
  try {
    dir = await api.storagePickFolder(t("storage.pickTitle"));
  } catch (e) {
    console.error("storage_pick_folder failed:", describeError(e), e);
    storageStatus({ lazy: () => describeError(e) }, "error");
    renderStorage();
    return;
  }
  if (dir === null) return;
  await checkStorageFolder(dir);
}

/** Checks a folder ("" = the default place, for 改回預設位置) and shows the plan for it. */
async function checkStorageFolder(dir: string): Promise<void> {
  const s = state.storage;
  if (s.busy || storageMoving()) return;
  s.busy = true;
  s.plan = null;
  s.deleteConfirm = false;
  storageStatus(msg("storage.checking", { path: dir === "" ? (s.info?.default_root ?? "") : dir }), "ok");
  renderStorage();
  try {
    const check = await api.storageCheck(dir);
    s.plan = { dir, check };
    s.status = null;
  } catch (e) {
    console.error("storage_check failed:", describeError(e), e);
    storageStatus(storageReason(e), "error");
  } finally {
    s.busy = false;
    renderStorage();
  }
  if (s.plan) {
    const first = [...el.storagePlanActions.querySelectorAll<HTMLButtonElement>("button")].find((b) => !b.disabled);
    first?.focus();
  } else {
    el.storageChange.focus();
  }
}

function closeStoragePlan(): void {
  state.storage.plan = null;
  renderStorage();
  el.storageChange.focus();
}

/** 搬過去 / 只改位置 / 改用…: starts the engine's move; `storage_progress` and `storage_done` follow. */
async function startStorageMove(dir: string, mode: StorageMode): Promise<void> {
  const s = state.storage;
  if (s.busy || storageMoving() || !engineReady()) return;
  s.busy = true;
  s.status = null;
  renderStorage();
  const doneBefore = storageDoneCount;
  try {
    if (dir === "") await api.storageReset(mode);
    else await api.storageMove(dir, mode);
    s.plan = null;
    // A quick move (same drive, or nothing to carry) may have finished before this answer was read.
    if (storageDoneCount === doneBefore) {
      s.progress = { phase: "other", done_bytes: 0, total_bytes: 0 };
      setStorageMoving(true);
    }
  } catch (e) {
    console.error("storage move failed to start:", describeError(e), e);
    storageStatus(msg("storage.failed", { reason: storageReason(e) }), "error");
  } finally {
    s.busy = false;
    renderStorage();
  }
  if (storageMoving()) el.storageCancel.focus();
}

async function cancelStorageMove(): Promise<void> {
  const s = state.storage;
  if (s.cancelling || !storageMoving()) return;
  s.cancelling = true;
  renderStorage();
  try {
    // The move ends with storage_done code "cancelled" (or done, if it was already finishing).
    await api.storageCancel();
  } catch (e) {
    console.error("storage_cancel failed:", describeError(e), e);
    s.cancelling = false;
    storageStatus({ lazy: () => describeError(e) }, "error");
    renderStorage();
  }
}

function onStorageProgress(progress: StorageProgress): void {
  state.storage.progress = progress;
  setStorageMoving(true);
  renderStorageProgress();
  if (el.storageProgress.hidden) renderStorage();
}

function onStorageDone(done: StorageDone): void {
  storageDoneCount += 1;
  const s = state.storage;
  s.progress = null;
  s.cancelling = false;
  const view = doneView(done);
  const text = view.reason ? msg(view.key, { reason: msg(view.reason) }) : msg(view.key, view.params);
  storageStatus(text, view.tone);
  const hadFocus = el.storageProgress.contains(document.activeElement);
  setStorageMoving(false);
  renderStorage();
  if (hadFocus) el.storageChange.focus();
  // Elsewhere in the app the result would go unseen: say it once in the notice bar.
  if (state.page !== "settings") {
    if (view.tone === "error") notices.add({ kind: "error", text });
    else confirmNotice(text);
  }
  void refreshStorage();
  // The models list says what is downloaded, and that may have changed (只改位置).
  if (done.ok) void loadModelsQuietly();
}

async function deleteOldStorage(): Promise<void> {
  const s = state.storage;
  if (s.busy || storageMoving()) return;
  s.busy = true;
  s.deleteConfirm = false;
  renderStorage();
  try {
    const left = await api.storageDeleteOld();
    if (s.info) s.info = { ...s.info, old_root_bytes: left };
    storageStatus(msg(left === 0 ? "storage.deletedOld" : "storage.oldFiles", { size: formatBytes(left) }), "ok");
  } catch (e) {
    console.error("storage_delete_old failed:", describeError(e), e);
    storageStatus(msg("storage.deleteOldFailed", { reason: storageReason(e) }), "error");
  } finally {
    s.busy = false;
    renderStorage();
  }
  el.storageChange.focus();
  void refreshStorage();
}

async function openStorageFolder(): Promise<void> {
  try {
    await api.storageOpenFolder();
  } catch (e) {
    console.error("storage_open_folder failed:", describeError(e), e);
    storageStatus({ lazy: () => describeError(e) }, "error");
    renderStorage();
  }
}

async function openOllamaStorageDocs(): Promise<void> {
  try {
    await api.openOllamaDocs(ollamaGuide(storagePlatform()).docsUrl);
  } catch (e) {
    console.error("opening Ollama's docs failed:", describeError(e), e);
    storageStatus({ lazy: () => describeError(e) }, "error");
    renderStorage();
  }
}

/** Which Ollama steps to show: the engine's platform, or this window's before the engine says. */
function storagePlatform(): AppPlatform {
  const engine = state.bridge?.info?.platform;
  if (engine === "windows" || engine === "macos" || engine === "linux") return engine;
  return PLATFORM === "mac" ? "macos" : PLATFORM;
}

function currentStorageControls(): StorageControls {
  const s = state.storage;
  return storageControls({ engineReady: engineReady(), info: s.info, moving: storageMoving(), busy: s.busy });
}

function lineText(line: Line): string {
  return t(line.key, line.params);
}

/** The plan drawn last, so a redraw for another reason keeps the focused button. */
let drawnPlan: StorageCheck | null = null;

/** Settings › 下載位置. `redraw` rebuilds the plan too (the language changed). */
function renderStorage(redraw = false): void {
  const s = state.storage;
  const info = s.info;
  const c = currentStorageControls();
  setIfChanged(el.storageRoot, "textContent", info ? info.root : t("storage.loading"));
  el.storageDefaultTag.hidden = !info || info.custom;
  setIfChanged(
    el.storageUsed,
    "textContent",
    info && info.available
      ? t("storage.usedDetail", {
          total: formatBytes(info.used_bytes),
          models: formatBytes(info.parts.models),
          speakers: formatBytes(info.parts.speakers),
          furigana: formatBytes(info.parts.furigana),
          gpu: formatBytes(info.parts.gpu_runtime),
        })
      : "–",
  );
  el.storageFree.hidden = info?.free_bytes == null;
  setIfChanged(el.storageFree, "textContent", info?.free_bytes == null ? "" : t("storage.free", { size: formatBytes(info.free_bytes) }));
  setIfChanged(el.storageLoadError, "textContent", s.loadError ? resolveText(s.loadError) : "");

  el.storageUnavailable.hidden = !c.unavailable;
  setIfChanged(el.storageUnavailableText, "textContent", c.unavailable && info ? t("storage.unavailable", { path: info.root }) : "");
  el.storageRetry.disabled = !engineReady() || s.busy;

  el.storageChange.disabled = !c.change;
  el.storageReset.hidden = c.reset === "hidden";
  el.storageReset.disabled = c.reset !== "enabled";
  el.storageOpen.disabled = !c.open;

  renderStorageOld(c);
  renderStoragePlan(redraw);

  el.storageProgress.hidden = !storageMoving();
  el.storageCancel.disabled = s.cancelling || !engineReady();
  renderStorageProgress();

  el.storageStatus.dataset.tone = s.status?.tone ?? "";
  setIfChanged(el.storageStatus, "textContent", s.status ? resolveText(s.status.text) : "");
  if (redraw) renderOllamaGuide();
}

function renderStorageProgress(): void {
  const progress = state.storage.progress;
  const view = progress ? progressView(progress) : { key: "storage.working" as const, fraction: 0 };
  // An empty value makes the bar indeterminate until the first progress event says how much there is.
  if (progress && (progress.total_bytes > 0 || progress.phase === "removing")) el.storageProgressBar.value = view.fraction;
  else el.storageProgressBar.removeAttribute("value");
  setIfChanged(el.storageProgressText, "textContent", lineText(view));
}

/** 「不再使用的位置還留著…」 and 刪除舊檔案 with its in-place confirmation (Esc = 保留). */
function renderStorageOld(c: StorageControls): void {
  const s = state.storage;
  const size = formatBytes(s.info?.old_root_bytes ?? 0);
  el.storageOld.hidden = c.oldFiles === "hidden";
  setIfChanged(el.storageOldText, "textContent", t("storage.oldFiles", { size }));
  if (c.oldFiles === "hidden") s.deleteConfirm = false;
  if (s.deleteConfirm) {
    if (el.storageOldActions.querySelector(".delete-confirm")) return;
    const yes = h("button", { type: "button", class: "danger" }, t("storage.deleteOldYes"));
    yes.addEventListener("click", () => void deleteOldStorage());
    const no = h("button", { type: "button", class: "ghost" }, t("storage.deleteOldNo"));
    no.addEventListener("click", () => closeDeleteOldConfirm());
    const box = h(
      "div",
      { class: "delete-confirm", role: "group" },
      h("p", {}, t("storage.deleteOldConfirm", { size })),
      h("div", { class: "gpu-actions" }, yes, no),
    );
    box.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      closeDeleteOldConfirm();
    });
    replace(el.storageOldActions, box);
    return;
  }
  let button = el.storageOldActions.querySelector<HTMLButtonElement>("#storage-delete-old");
  if (!button) {
    button = h("button", { type: "button", class: "ghost", id: "storage-delete-old" }, t("storage.deleteOld"));
    button.addEventListener("click", () => {
      state.storage.deleteConfirm = true;
      renderStorage();
      el.storageOldActions.querySelector<HTMLButtonElement>(".ghost")?.focus();
    });
    replace(el.storageOldActions, button);
  }
  setIfChanged(button, "textContent", t("storage.deleteOld"));
  button.disabled = c.oldFiles !== "enabled";
}

function closeDeleteOldConfirm(): void {
  state.storage.deleteConfirm = false;
  renderStorage();
  el.storageOldActions.querySelector<HTMLButtonElement>("#storage-delete-old")?.focus();
}

function renderStoragePlan(redraw: boolean): void {
  const s = state.storage;
  const plan = s.plan;
  el.storagePlan.hidden = plan === null;
  if (!plan) {
    drawnPlan = null;
    return;
  }
  const view = planView(plan.check);
  const locked = s.busy || storageMoving() || !engineReady();
  if (redraw || drawnPlan !== plan.check) {
    drawnPlan = plan.check;
    el.storagePlanTarget.textContent = t("storage.planTarget", { path: plan.check.root });
    el.storagePlanDetail.textContent = lineText(view.detail);
    replace(el.storagePlanProblems, ...view.problems.map((line) => h("li", {}, lineText(line))));
    el.storagePlanProblems.hidden = view.problems.length === 0;
    const buttons = view.actions.map((action) => {
      const button = h("button", { type: "button", class: action.primary ? "primary" : "ghost" }, t(action.label));
      button.dataset.mode = action.mode;
      button.addEventListener("click", () => void startStorageMove(plan.dir, action.mode));
      return button;
    });
    const cancel = h("button", { type: "button", class: "ghost", id: "storage-plan-cancel" }, t("storage.planCancel"));
    cancel.addEventListener("click", () => closeStoragePlan());
    replace(el.storagePlanActions, ...buttons, cancel);
    // The two ways only need explaining when both are offered.
    el.storagePlanHelp.hidden = view.actions.length < 2;
  }
  for (const button of el.storagePlanActions.querySelectorAll<HTMLButtonElement>("button[data-mode]")) {
    const action = view.actions.find((a) => a.mode === button.dataset.mode);
    button.disabled = locked || (action?.disabled ?? true);
  }
}

/** Ollama's own steps for keeping its translation models on another drive (kikitori only explains). */
function renderOllamaGuide(): void {
  const guide = ollamaGuide(storagePlatform());
  replace(el.storageOllamaSteps, ...guide.steps.map((key) => h("li", {}, t(key))));
  el.storageOllamaExtra.hidden = guide.extra === null;
  el.storageOllamaExtra.textContent = guide.extra ? t(guide.extra) : "";
}

function wireStorage(): void {
  el.storageChange.addEventListener("click", () => void pickStorageFolder());
  el.storageReset.addEventListener("click", () => void checkStorageFolder(""));
  el.storageOpen.addEventListener("click", () => void openStorageFolder());
  el.storageRetry.addEventListener("click", () => void refreshStorage());
  el.storageCancel.addEventListener("click", () => void cancelStorageMove());
  el.storageOllamaDocs.addEventListener("click", () => void openOllamaStorageDocs());
  el.storagePlan.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    e.preventDefault();
    closeStoragePlan();
  });
  renderOllamaGuide();
  renderStorage();
}

// ---------------------------------------------------------------- navigation

/**
 * Where each page was scrolled when the user left it (T11): the pages share one
 * scroller. The subtitle page remembers "at the newest line" rather than a
 * position, so it keeps following while another page is open.
 */
const pageScroll: Partial<Record<Page, number | "bottom">> = {};

/**
 * Switches pages; resolves when what the page loads on opening (the models list)
 * is drawn. Leaving the settings page first saves what was typed and asks about
 * 語言 / 術語表 not applied yet (WP2); staying keeps the page. `focusHeading`
 * moves focus to the new page's title (a page switched with the keyboard, X-14).
 */
function showPage(page: Page, focusHeading = false): Promise<void> {
  const go = (): Promise<void> => {
    const loaded = openPage(page);
    if (focusHeading) el.pages[page].querySelector<HTMLElement>("h1")?.focus();
    return loaded;
  };
  const from = state.page;
  if (from === "settings" && page !== "settings") flushSettingsEdits();
  // Only a question makes the switch wait; otherwise it happens now, as callers expect.
  if (page !== from && unappliedSections(from).length > 0) {
    return mayLeavePage(from, false).then((leave) => (leave ? go() : undefined));
  }
  return go();
}

function openPage(page: Page): Promise<void> {
  if (page !== state.page) {
    pageScroll[state.page] = state.page === "transcript" && nearBottom(el.content) ? "bottom" : el.content.scrollTop;
  }
  const previous = state.page;
  state.page = page;
  for (const [name, section] of Object.entries(el.pages)) section.hidden = name !== page;
  if (page !== previous) {
    const saved = pageScroll[page];
    el.content.scrollTop = saved === "bottom" ? el.content.scrollHeight : (saved ?? 0);
    if (page === "transcript") renderTranscript();
  }
  // Some notices are not shown on every page (a download's own row says it on the models page).
  noticeBar.render();
  for (const item of el.navItems) {
    if (item.dataset.page === page) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  }
  // The diagnostics report and the guide use the hardware summary; detect it once.
  if (page === "settings" && !state.hardware && engineReady()) void detectHardwareQuietly();
  // The remote sections show who is connected and paired; that changes behind our back.
  if (page === "settings" && engineReady()) void refreshRemote();
  // Sizes and free space change with every download.
  if (page === "settings" && engineReady()) void refreshStorage();
  // The keychain belongs to the app, not the engine: read it whatever the engine is doing.
  if (page === "settings") void refreshTranslationKey();
  // The 遠端運算 section shows what the compute host can run.
  if (page === "settings" && engineReady()) void refreshHostInfo();
  // The models page manages the compute host's models while another computer computes.
  if (page === "models" && engineReady() && !needsLocalModels(computeSettings())) void refreshHostInfo();
  return page === "models" ? loadModels().then(checkRecommendation) : Promise.resolve();
}

// ---------------------------------------------------------------- leaving the settings page (WP2)

interface UnappliedSection {
  name: StringKey;
  page: Page;
  block: HTMLElement;
  apply: HTMLButtonElement;
}

/**
 * The sections whose changes wait for 套用, as the question names them: 語言 and
 * 術語表 on the settings page, the custom combination on the models page (M10).
 * `page` limits them to one page (leaving it); without it, every page (closing).
 */
function unappliedSections(page?: Page): UnappliedSection[] {
  const out: UnappliedSection[] = [];
  if (state.langDirty) {
    out.push({ name: "settings.languageLegend", page: "settings", block: el.languagesForm, apply: el.languagesSave });
  }
  if (state.glossary.dirty) out.push({ name: "glossary.legend", page: "settings", block: el.glossaryForm, apply: el.glossarySave });
  if (state.comboDirty) out.push({ name: "combo.title", page: "models", block: el.comboForm, apply: el.comboSave });
  return page ? out.filter((section) => section.page === page) : out;
}

/** The guard last sent to Rust (null = not sent, or sending failed). */
let closeGuardSent: boolean | null = null;

/** The compute host form holds an address typed and not submitted (it is saved only by 「配對」/ submit). */
function remoteFormUnsubmitted(): boolean {
  return remoteUnsubmitted(state.remoteDirty, state.settings ? remoteFormDiffers(readRemoteForm(), state.settings.compute) : null);
}

/**
 * Closing the window or quitting (⌘Q, an update) asks this page first while
 * something here is not saved: a typed field not committed, a field being saved
 * or whose save failed, 語言 or 術語表 not applied, 本場資訊 within its 800 ms,
 * a compute host address not submitted, or a session-end auto-save still waiting
 * (Rust close_guard.rs, lib/close-guard.ts). Otherwise quitting is immediate, as before.
 */
function syncCloseGuard(): void {
  const guard = closeGuardNeeded({
    unappliedSections: unappliedSections().length,
    uncommittedFields: settingsEdits.uncommitted().length,
    failedFields: settingsEdits.failedFields().length,
    savesInFlight: settingsSaves.anyBusy(),
    sessionInfoUnsaved: sessionInfoDirty,
    remoteUnsubmitted: remoteFormUnsubmitted(),
    // The session-end auto-save waiting for the engine or for 復原's window (item 4, finishAutoSaveBeforeClosing).
    sessionEndWaiting: sessionEnd.waiting,
    // Quitting stops the move; the engine puts everything back at its next start (storage_move.recover).
    storageMoving: storageMoving(),
    clearUndoWaitingSave: clearUndo.waitingSave,
  });
  if (guard === closeGuardSent) return;
  closeGuardSent = guard;
  api.closeGuard(guard).catch((e: unknown) => {
    closeGuardSent = null;
    console.error("app_close_guard failed:", describeError(e), e);
  });
}

type LeaveChoice = "apply" | "discard" | "stay";

// The other two answers wait as long as 套用 looks busy (its spinner may outlast the work a little).
const leaveBusy = busyButton(el.leaveApply, {
  onIdle: () => {
    for (const button of [el.leaveDiscard, el.leaveStay]) button.removeAttribute("aria-disabled");
  },
});

/** The open question's answer, while the leave dialog is open. */
let leaveAnswer: ((choice: LeaveChoice) => void) | null = null;
let leaveFocus: FocusReturn | null = null;

/** Asks what to do with 語言 / 術語表 / the custom combination not applied (leaving the page or closing the window). */
function askLeave(closing: boolean, page: Page): Promise<LeaveChoice> {
  el.leaveDialog.dataset.closing = String(closing);
  el.leaveDialog.dataset.page = page;
  renderLeaveDialog();
  el.leaveError.textContent = "";
  leaveFocus = rememberFocus(document, () => [el.pages[state.page].querySelector<HTMLElement>("h1")]);
  if (!el.leaveDialog.open) el.leaveDialog.showModal();
  el.leaveApply.focus();
  return new Promise((resolve) => {
    leaveAnswer = resolve;
  });
}

function renderLeaveDialog(): void {
  const closing = el.leaveDialog.dataset.closing === "true";
  const names = unappliedSections(leavingPage()).map((section) => t(section.name));
  el.leaveText.textContent = t("leave.text", { sections: joinList(names) });
  el.leaveApply.textContent = t(closing ? "leave.applyClose" : "leave.apply");
  el.leaveDiscard.textContent = t(closing ? "leave.discardClose" : "leave.discard");
  el.leaveStay.textContent = t(closing ? "leave.keepOpen" : "leave.stay");
}

function answerLeave(choice: LeaveChoice): void {
  const answer = leaveAnswer;
  leaveAnswer = null;
  if (el.leaveDialog.open) el.leaveDialog.close();
  answer?.(choice);
}

/** The page the open leave question is about. */
function leavingPage(): Page {
  return el.leaveDialog.dataset.page === "models" ? "models" : "settings";
}

/**
 * 套用後離開: applies each section; a section that could not be applied keeps the dialog open.
 * Busy is aria-disabled (lib/busy-button.ts), so focus stays on the button instead of
 * falling to <body> inside a modal dialog; the other two answers wait meanwhile.
 */
async function applyBeforeLeaving(): Promise<void> {
  if (leaveBusy.busy) return;
  const page = leavingPage();
  leaveBusy.start();
  for (const button of [el.leaveDiscard, el.leaveStay]) button.setAttribute("aria-disabled", "true");
  try {
    if (page === "settings" && state.langDirty) await submitLanguages();
    if (page === "settings" && state.glossary.dirty) await submitGlossary();
    if (page === "models" && state.comboDirty) await submitCombo();
  } finally {
    leaveBusy.stop();
  }
  if (unappliedSections(page).length === 0) answerLeave("apply");
  else {
    el.leaveError.textContent = t("leave.applyFailed");
    el.leaveStay.focus();
  }
}

/** 不套用: the sections go back to what is saved. */
function discardUnapplied(): void {
  const page = leavingPage();
  if (state.settings) {
    if (page === "settings" && state.langDirty) fillLanguageForm(state.settings, true);
    if (page === "settings" && state.glossary.dirty) fillGlossary(state.settings, true);
    if (page === "models" && state.comboDirty) {
      fillCombo(state.settings, true);
      scheduleCheck(0);
    }
  }
  answerLeave("discard");
}

/**
 * Before a page goes away: what was typed is saved, and 語言 / 術語表 (settings)
 * or the custom combination (models) not applied are asked about. False = stay
 * (focus goes to the first section waiting for 套用).
 */
async function mayLeavePage(page: Page, closing: boolean): Promise<boolean> {
  if (page === "settings") flushSettingsEdits();
  if (unappliedSections(page).length === 0) return true;
  if (leaveAnswer) return false;
  const choice = await askLeave(closing, page);
  if (choice !== "stay") return true;
  const first = unappliedSections(page)[0];
  if (first) {
    revealInPage(first.block);
    first.apply.focus({ preventScroll: true });
  }
  return false;
}

/** A quit is being prepared (a second ✕ or ⌘Q while asking does nothing more). */
let closingApp = false;

/** How long quitting waits for the saves it just sent (never block quitting for long). */
const CLOSE_SETTLE_MS = 2000;

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

/** The page's part of quitting (lib/close-guard.ts `prepareToQuit`). */
const quitSteps: QuitSteps = {
  async saveNow() {
    flushSettingsEdits();
    // A save that failed gets one more try; a value with a mistake cannot be saved and is dropped.
    for (const field of settingsEdits.failedFields()) if (isSettingsField(field)) commitSettingsField(field, true);
    // 本場資訊 waits 800 ms after the last keystroke: save it now.
    await Promise.race([Promise.all([settingsSaves.settled(), saveSessionInfo()]), delay(CLOSE_SETTLE_MS)]);
  },
  async settleUnapplied() {
    for (const page of ["settings", "models"] as const) {
      if (unappliedSections(page).length === 0) continue;
      if (state.page !== page) await openPage(page);
      if (!(await mayLeavePage(page, true))) return false;
    }
    return true;
  },
  unsaved() {
    return unsavedAtQuit({
      failedFields: settingsEdits.failedFields().filter(isSettingsField),
      savingFields: SETTINGS_FIELDS.filter((field) => settingsSaves.busy(field)),
      sessionInfoUnsaved: sessionInfoDirty,
      remoteUnsubmitted: remoteFormUnsubmitted(),
      storageMoving: storageMoving(),
    });
  },
  confirmUnsaved: (items) => askQuit({ kind: "unsaved", items }).then((choice) => choice === "close"),
  finishAutoSave: finishAutoSaveBeforeClosing,
  confirmAfterError: () => askQuit({ kind: "error" }).then((choice) => choice === "close"),
  logError: (message, error) => console.error(message, describeError(error), error),
};

/**
 * Runs the quit preparation once at a time; true when the app may quit now
 * (closing the window, ⌘Q, installing an update or restarting after one).
 */
async function readyToQuit(): Promise<boolean> {
  if (closingApp) return false;
  closingApp = true;
  try {
    return (await prepareToQuit(quitSteps)) === "quit";
  } finally {
    closingApp = false;
  }
}

/** ✕, ⌘Q or another exit while the page guards unsaved work (Rust waits for the acknowledgement). */
async function onCloseRequested(request: number): Promise<void> {
  api.closeAck(request).catch((e: unknown) => console.error("app_close_ack failed:", describeError(e), e));
  if (!(await readyToQuit())) return;
  try {
    await api.exitApp();
  } catch (e) {
    // The window stays; ✕ again asks again (and Rust's 3 s timeout no longer applies: it was acknowledged).
    console.error("app_exit failed:", describeError(e), e);
  }
}

type QuitQuestion = { readonly kind: "unsaved"; readonly items: readonly UnsavedItem[] } | { readonly kind: "error" };
type QuitChoice = "close" | "stay";

/** The open quit question's answer, while the quit dialog is open. */
let quitAnswer: ((choice: QuitChoice) => void) | null = null;
let quitFocus: FocusReturn | null = null;
/** The open question's settings field to show when the user stays. */
let quitFirstItem: UnsavedItem | null = null;

/** What a not-saved item is called in the quit question. */
function unsavedItemName(item: UnsavedItem): string {
  if (item.kind === "session_info") return t("rail.sessionInfo");
  if (item.kind === "remote") return t("remote.host");
  if (item.kind === "storage_move") return t("storage.quitItem");
  return isSettingsField(item.field) ? t(FIELD_LABELS[item.field]) : item.field;
}

/** Asks whether to quit with settings not saved, or after quitting failed. */
function askQuit(question: QuitQuestion): Promise<QuitChoice> {
  const unsaved = question.kind === "unsaved";
  el.quitTitle.textContent = t(unsaved ? "quit.unsavedTitle" : "quit.errorTitle");
  el.quitText.textContent = t(unsaved ? "quit.unsavedText" : "quit.errorText");
  replace(el.quitItems, ...(unsaved ? question.items.map((item) => h("li", {}, unsavedItemName(item))) : []));
  el.quitItems.hidden = !unsaved;
  el.quitStay.textContent = t("quit.stay");
  el.quitClose.textContent = t(unsaved ? "quit.closeAnyway" : "quit.close");
  quitFirstItem = unsaved ? (question.items[0] ?? null) : null;
  quitFocus = rememberFocus(document, () => [el.pages[state.page].querySelector<HTMLElement>("h1")]);
  if (!el.quitDialog.open) el.quitDialog.showModal();
  el.quitStay.focus();
  return new Promise((resolve) => {
    quitAnswer = resolve;
  });
}

function answerQuit(choice: QuitChoice): void {
  const answer = quitAnswer;
  quitAnswer = null;
  if (el.quitDialog.open) el.quitDialog.close();
  answer?.(choice);
  if (choice === "stay") showUnsavedItem(quitFirstItem);
  quitFirstItem = null;
}

/** 留下 after the unsaved list: shows the first thing that was not saved. */
function showUnsavedItem(item: UnsavedItem | null): void {
  if (!item) return;
  if (item.kind === "storage_move") {
    void openStorageSettings();
    return;
  }
  const target =
    item.kind === "session_info" ? el.sessionInfo : item.kind === "remote" ? el.remoteHost : isSettingsField(item.field) ? settingsInput(item.field) : null;
  if (!target) return;
  if (item.kind === "session_info") {
    el.sessionInfoBlock.open = true;
    target.focus();
    return;
  }
  void showPage("settings").then(() => {
    revealInPage(target.closest<HTMLElement>(".field") ?? target);
    target.focus({ preventScroll: true });
  });
}

function wireQuitDialog(): void {
  trapTab(el.quitDialog);
  el.quitStay.addEventListener("click", () => answerQuit("stay"));
  el.quitClose.addEventListener("click", () => answerQuit("close"));
  el.quitDialog.addEventListener("cancel", (e) => {
    e.preventDefault();
    answerQuit("stay");
  });
  el.quitDialog.addEventListener("close", () => {
    // `close` fires after a task: a newer question may already be open (an answer led
    // straight to the next one), and this late event must not answer it.
    if (el.quitDialog.open) return;
    // Closed some other way: the safe answer is to stay.
    if (quitAnswer) answerQuit("stay");
    quitFocus?.restore(el.quitDialog);
    quitFocus = null;
  });
}

/** The leave dialog's buttons, Esc and the anchors row of the settings page. */
function wireSettingsPage(): void {
  trapTab(el.leaveDialog);
  el.leaveApply.addEventListener("click", () => void applyBeforeLeaving());
  el.leaveDiscard.addEventListener("click", () => {
    if (!leaveBusy.busy) discardUnapplied();
  });
  el.leaveStay.addEventListener("click", () => {
    if (!leaveBusy.busy) answerLeave("stay");
  });
  el.leaveDialog.addEventListener("cancel", (e) => {
    e.preventDefault();
    // Esc while 套用 runs: let it finish (its answer decides whether the page may go).
    if (!leaveBusy.busy) answerLeave("stay");
  });
  el.leaveDialog.addEventListener("close", () => {
    // Closed some other way (the browser): the safe answer is to stay.
    if (leaveAnswer) answerLeave("stay");
    leaveFocus?.restore(el.leaveDialog);
    leaveFocus = null;
  });
  // S8: the anchors open a folded section (多台電腦) and land below the sticky row (scroll-margin-top).
  el.settingsNav.addEventListener("click", (e) => {
    const link = (e.target as HTMLElement).closest<HTMLAnchorElement>("a[href^='#']");
    if (!link) return;
    e.preventDefault();
    const target = document.getElementById(link.hash.slice(1));
    if (!target) return;
    revealInPage(target);
    target.focus({ preventScroll: true });
  });
  el.openSettingsFolder.addEventListener("click", () => void openSettingsFolder());
  // The row wraps (German at 900 px): the scroll margin follows its height (S10).
  new ResizeObserver(() => {
    el.pages.settings.style.setProperty("--settings-nav-h", `${el.settingsNav.offsetHeight}px`);
  }).observe(el.settingsNav);
}

async function openSettingsFolder(): Promise<void> {
  try {
    await api.openSettingsFolder();
  } catch (e) {
    reportError("error.openSettingsFolder", e);
  }
}

/** 「多台電腦一起用」 opens by itself when this computer stops working alone (S8). */
function syncMultiOpen(): void {
  const role = computeRole(computeSettings());
  if (role === state.multiRole) return;
  state.multiRole = role;
  if (role !== "local") el.settingsMulti.open = true;
}

async function detectHardwareQuietly(): Promise<void> {
  try {
    state.hardware = await api.hardwareDetect();
    renderHardware();
    renderTranslationGuide();
  } catch (e) {
    console.error("hardware.detect failed:", describeError(e), e);
  }
}

/**
 * `models.list` at engine start, so an unreachable translation server is noticed
 * (and the guide shown) before the user presses Start. Failures are only logged:
 * the models page reports them when opened.
 */
async function loadModelsQuietly(): Promise<void> {
  if (state.models || state.page === "models") return;
  try {
    state.models = await api.modelsList();
    renderModels();
    renderTranscriptEmpty();
  } catch (e) {
    console.error("models.list failed:", describeError(e), e);
  }
}

// ---------------------------------------------------------------- engine data

async function loadEngineData(): Promise<void> {
  let isNew = false;
  try {
    // A (re)started engine counts its settings revisions from the beginning.
    settingsRevision.reset();
    const { settings, path, warnings, isNew: fresh, revision } = await api.settingsGet();
    isNew = fresh;
    if (warnings.length) {
      notices.add({
        kind: "error",
        text: { plural: "notice.settingsFieldsUnreadable", count: warnings.length, params: { fields: { lazy: () => joinList(warnings) } } },
      });
    }
    adoptSettings(settings, revision);
    await syncUiLocale(settings.ui.locale);
    state.settingsPath = path;
    state.mode = settings.mode;
    fillForm(settings);
    fillCombo(settings);
    fillLanguageForm(settings);
    fillGlossary(settings);
    fillSessionInfo(settings);
    fillRemoteForm(settings);
    renderSettingsPath();
    renderTranslationSwitches();
    renderFuriganaSwitch();
    renderSpeakerSelect();
    await pushOverlayStyle();
    await pushOverlayShowTranslation();
    await pushObsOutput();
    await applyShortcutsEnabled();
  } catch (e) {
    reportError("error.readSettings", e);
  }
  await loadLanguages();
  try {
    state.devices = await api.devicesList();
  } catch (e) {
    reportError("error.listDevices", e);
  }
  renderModeNotes();
  renderDevices();
  renderStatus();
  if (state.page === "models") void loadModels();
  void refreshRemote();
  // 開始 waits while the chosen download folder is missing, and a move may be running already.
  void refreshStorage();
  // The mode bar names the compute host's card, and the models page lists its models.
  if (computeRole(computeSettings()) === "remote") void refreshHostInfo();
  // Runs on every engine (re)start, e.g. after the GPU runtime install restarts it.
  if (firstRunGate.claim({ isNew, userChoseModels: state.userChoseModels })) void firstRunFlow();
  else void checkRecommendation();
  void loadModelsQuietly();
}

function onBridge(status: BridgeStatus): void {
  const wasReady = engineReady();
  const wasActive = sessionActive();
  state.bridge = status;
  if (status.phase !== "ready") {
    // A restarted engine has no session and no downloads in flight.
    setSessionState("idle", true);
    // …and numbers its sessions from 1 again: the old id would make its status events look late.
    state.sessionId = null;
    statusSeen.reset();
    for (const [id, d] of state.downloads) if (d.state === "downloading") state.downloads.delete(id);
    if (state.furiganaDownload?.state === "downloading") state.furiganaDownload = null;
    state.furiganaPendingEnable = false;
    if (state.speakerDownload?.state === "downloading") state.speakerDownload = null;
    state.speakersPending = null;
    // Ollama may still be pulling, but this engine will not report it any more.
    state.translationPulls.clear();
    state.cancelling.clear();
    // The engine's pairing ended with it; the server state is read again once it is back.
    state.pairDialog = null;
    state.serveBusy = false;
    // A move stops with the engine; the next engine puts the files back (storage_move.recover) and says where they are.
    state.storage.progress = null;
    state.storage.cancelling = false;
    setStorageMoving(false);
  }
  renderStatus();
  renderRemote();
  renderPairDialog();
  renderCheck();
  renderTranslationSwitches();
  renderFurigana();
  renderSpeakers();
  renderGlossaryErrors();
  renderAppearanceReset();
  // The Preview line follows the platform the engine reports; the models page's buttons follow readiness.
  renderAbout();
  renderPerfCard();
  renderStorage();
  if (state.page === "models") renderModels();
  if (status.phase !== "ready") {
    // A restarted engine has no downloads for the start in flight any more.
    startFlow.cancel();
    scheduleLanguagePreview(0);
  }
  if (status.phase === "ready" && !wasReady) void loadEngineData();
  if (status.phase === "ready") notices.removeByKey(NOTICE_KEYS.engineFailed);
  // T4: the subtitles of a running session stopped with the engine (lib/session-health.ts).
  if (interruptedByBridge(wasActive, status.phase)) markInterrupted(restartedMidSession(wasActive, status.phase));
  if (status.phase === "failed") {
    recentLog.push("bridge", `engine failed: ${status.detail ?? "unknown"}`);
    // The failed engine has its own notice (重新啟動引擎); 開始 would not work now.
    notices.removeByKey(NOTICE_KEYS.engineInterrupted);
    notices.add(engineFailedNotice(status.detail, () => void restartEngine()));
  }
}

/** A restart already asked for; a second press while it runs does nothing. */
let restarting = false;

async function restartEngine(): Promise<void> {
  if (restarting) return;
  restarting = true;
  try {
    onBridge(await api.restartEngine());
  } catch (e) {
    reportError("error.restartEngine", e);
  } finally {
    restarting = false;
  }
}

// ---------------------------------------------------------------- updates

/**
 * The update offer and its progress, all under one notice key (lib/notice-catalog.ts).
 * The release notes are kept as blocks, so a language switch redraws the notice around them.
 */
function updateUi(): UpdateUi {
  return {
    offer(version, notes, install) {
      notices.add(
        updateOfferNotice(version, updateNotesBlocks(notes, version), () => {
          notices.add(updateDownloadingNotice());
          void install();
        }),
      );
    },
    progress(pct) {
      notices.update(NOTICE_KEYS.update, { text: updateProgressText(pct) });
    },
    installed(version, restart) {
      notices.add(updateInstalledNotice(version, () => void restart()));
    },
    failed(message) {
      notices.add(updateFailedNotice(message));
      el.updateStatus.textContent = message;
    },
    // Installing (Windows) or restarting quits with no exit request Rust could stop: save and ask first.
    beforeQuit: readyToQuit,
  };
}

async function manualUpdateCheck(): Promise<void> {
  el.checkUpdate.disabled = true;
  const checking = t("update.checking");
  el.updateStatus.textContent = checking;
  try {
    const version = await checkForUpdate(updateUi(), true, PLATFORM);
    if (version) el.updateStatus.textContent = t("update.found", { version });
    // A failure already replaced the text (UpdateUi.failed); keep that message.
    else if (el.updateStatus.textContent === checking) el.updateStatus.textContent = t("update.latest");
  } finally {
    el.checkUpdate.disabled = false;
  }
}

// ---------------------------------------------------------------- wiring

function wire(): void {
  wireStorage();
  wireRemote();
  radioGroups.modes = wireRadioGroup(el.modes, { onSelect: (button) => void setMode(button.dataset.mode as Mode) });
  el.device.addEventListener("change", () => void setDevice(el.device.value === "" ? null : el.device.value));
  // aria-disabled keeps focus on the button (X-01), so the click itself has to be ignored while it says so.
  el.start.addEventListener("click", () => {
    if (!isAriaDisabled(el.start)) void toggleSession();
  });
  el.startNoteAction.addEventListener("click", runStartNoteAction);
  el.noAudioSource.addEventListener("click", () => void changeSoundSource());
  wireRailScroll();
  wireTranscriptTools();
  for (const item of el.navItems) {
    // detail 0: pressed with the keyboard (Enter/Space), so focus follows to the new page's title (X-14).
    item.addEventListener("click", (e) => void showPage(item.dataset.page as Page, e.detail === 0));
  }
  el.overlayVisible.addEventListener("change", () => void setOverlayVisible(el.overlayVisible.checked));
  el.resetOverlay.addEventListener("click", () => void resetOverlayPosition());
  el.overlayClick.addEventListener("change", async () => {
    try {
      state.overlay = await api.overlaySetClickThrough(el.overlayClick.checked);
    } catch (e) {
      reportError("error.toggleClickThrough", e);
    }
    renderOverlay();
  });
  for (const input of [el.showTranslation, el.settingsShowTranslation]) {
    input.addEventListener("change", () => void changeShowTranslation(input.checked));
  }
  el.furiganaSwitch.addEventListener("change", () => void changeFurigana(el.furiganaSwitch.checked));
  el.speakersSelect.addEventListener("change", () => {
    const choice = parseChoice(el.speakersSelect.value);
    if (choice) void changeSpeakers(choice);
  });
  // Rows are reused across redraws, so the chip clicks are handled on the list.
  el.transcript.addEventListener("click", (e) => {
    const chip = (e.target as HTMLElement).closest<HTMLButtonElement>("button.utt-voice");
    const voice = Number(chip?.dataset.voice);
    if (chip && Number.isInteger(voice) && voice >= 1) openVoiceRename(chip, voice);
  });
  el.voiceRename.addEventListener("submit", (e) => {
    e.preventDefault();
    commitVoiceRename();
  });
  el.voiceRenameInput.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeVoiceRename();
  });
  el.voiceRenameInput.addEventListener("blur", () => commitVoiceRename());
  el.startDownloadsRetry.addEventListener("click", () => startFlow.retry());
  el.startDownloadsCancel.addEventListener("click", () => startFlow.cancel());
  for (const f of LANGUAGE_FIELDS) {
    el.langSelects[f].addEventListener("change", () => chooseLanguage(f, el.langSelects[f].value));
    el.langFilters[f].addEventListener("input", () => {
      state.langFilters[f] = el.langFilters[f].value;
      renderLanguageOptions(f);
    });
    // Enter in the filter picks the first match instead of submitting the form.
    el.langFilters[f].addEventListener("keydown", (e) => {
      if (e.key !== "Enter") return;
      e.preventDefault();
      const current = state.langForm?.[f];
      const first = Array.from(el.langSelects[f].options).find((o) => o.value !== current) ?? null;
      if (first && state.langFilters[f].trim() !== "") {
        chooseLanguage(f, first.value);
        renderLanguageOptions(f);
      }
    });
  }
  el.applyRecommended.addEventListener("change", () => {
    if (state.langForm) state.langForm = { ...state.langForm, applyRecommended: el.applyRecommended.checked };
    renderLanguagePreview();
  });
  el.languagesForm.addEventListener("submit", (e) => {
    e.preventDefault();
    void submitLanguages();
  });
  el.clear.addEventListener("click", clearTranscript);
  // Its separating rule goes away when the tools wrap it to the start of a line (lib/line-start.ts).
  const tools = el.clear.parentElement;
  if (tools) watchLineStart(el.clear, tools);
  el.transcriptUndo.addEventListener("click", undoClear);
  el.openTranscripts.addEventListener("click", () => void openOutputFolder("transcripts"));
  el.openObs.addEventListener("click", () => void openOutputFolder("obs"));
  el.guideInstall.addEventListener("click", () => void openOllamaDownload());
  el.guideOriginal.addEventListener("click", () => void changeShowTranslation(false));
  el.guideRecheck.addEventListener("click", () => void recheckTranslationServer());
  el.copyDiagnostics.addEventListener("click", () => void copyDiagnostics(el.diagnosticsStatus));
  el.glossaryRows.addEventListener("input", onGlossaryInput);
  el.correctionsInput.addEventListener("input", () => {
    state.glossary.corrections = el.correctionsInput.value;
    markGlossaryEdited();
    renderGlossaryErrors();
  });
  el.addToGlossary.addEventListener("click", addSelectionToGlossary);
  // Pressing the button must not clear the selection it acts on (some WebViews do on mousedown).
  el.addToGlossary.addEventListener("mousedown", (e) => e.preventDefault());
  el.sessionInfo.addEventListener("input", onSessionInfoInput);
  el.sessionInfo.addEventListener("blur", () => void saveSessionInfo());
  document.addEventListener("selectionchange", onTranscriptSelection);
  el.glossaryBuiltin.addEventListener("change", () => {
    state.glossary.builtin = el.glossaryBuiltin.checked;
    if (state.glossary.engineError?.target.kind === "builtin") state.glossary.engineError = null;
    markGlossaryEdited();
    renderGlossaryErrors();
  });
  el.glossaryAdd.addEventListener("click", addGlossaryRow);
  el.glossaryImport.addEventListener("click", () => el.glossaryFile.click());
  el.glossaryFile.addEventListener("change", () => {
    const file = el.glossaryFile.files?.[0];
    // Cleared so picking the same file again (after fixing it) imports it again.
    el.glossaryFile.value = "";
    if (file) void importGlossary(file);
  });
  el.glossaryExport.addEventListener("click", () => void exportGlossary());
  el.glossaryReset.addEventListener("click", () => {
    state.glossaryResetConfirm = true;
    renderGlossaryResetConfirm();
  });
  el.glossaryForm.addEventListener("submit", (e) => {
    e.preventDefault();
    void submitGlossary();
  });
  el.modelsRefresh.addEventListener("click", () => {
    if (isAriaDisabled(el.modelsRefresh)) return;
    if (!needsLocalModels(computeSettings())) void refreshHostInfo();
    void loadModels().then(checkRecommendation);
  });
  el.applyRecommendation.addEventListener("click", () => {
    if (!isAriaDisabled(el.applyRecommendation)) void applyRecommendation();
  });
  el.chooseOwn.addEventListener("click", () => {
    if (el.comboBlock.hidden) openCustomCombination();
    else if (!state.comboDirty) {
      state.comboOpen = false;
      renderComboOpen();
    } else revealInPage(el.comboBlock);
  });
  el.perfCardApply.addEventListener("click", () => void applyFromPerfCard());
  el.perfCardPair.addEventListener("click", () => void openRemoteSettings());
  el.perfCardCopy.addEventListener("click", () => void copyDiagnostics(el.perfCardStatus));
  el.loadHelp.addEventListener("click", () => void showPage("models", true));
  el.perfConfirmStart.addEventListener("click", () => answerPerfConfirm("start"));
  el.perfConfirmRecommended.addEventListener("click", () => answerPerfConfirm("recommended"));
  el.perfConfirmCancel.addEventListener("click", () => answerPerfConfirm("cancel"));
  el.perfConfirm.addEventListener("cancel", (e) => {
    e.preventDefault();
    answerPerfConfirm("cancel");
  });
  for (const field of TRANSLATION_FIELDS) {
    translationSelect(field).addEventListener("input", () => onTranslationPicked(field));
  }
  el.comboForm.addEventListener("input", () => {
    state.comboDirty = true;
    state.comboShowMissing = false;
    el.comboStatus.textContent = "";
    renderComboAfter();
    scheduleCheck();
  });
  el.comboForm.addEventListener("submit", (e) => {
    e.preventDefault();
    void submitCombo();
  });
  el.comboReset.addEventListener("click", () => {
    if (!state.settings) return;
    fillCombo(state.settings, true);
    scheduleCheck(0);
  });
  wireSettingsForm();
  wireTranslationService();
  wireSettingsPage();
  wireQuitDialog();
  el.openAppLicenses.addEventListener("click", () => void openLicenses("app"));
  el.openEngineLicenses.addEventListener("click", () => void openLicenses("engine"));
  el.checkUpdate.addEventListener("click", () => void manualUpdateCheck());
  el.uiLocale.addEventListener("change", () => {
    const v = el.uiLocale.value;
    if (v === "system" || isUiLocale(v)) void chooseUiLocale(v);
  });
}

/** The rail's middle: fades at the edges that have more beyond them (lib/rail.ts scrollHints). */
function wireRailScroll(): void {
  el.railScroll.addEventListener("scroll", updateRailScrollHints, { passive: true });
  // The middle changes height with the window and its content with the role, a session or an open <details>.
  const observer = new ResizeObserver(updateRailScrollHints);
  observer.observe(el.railScroll);
  for (const child of Array.from(el.railScroll.children)) observer.observe(child);
}

/** The subtitle page's own controls: 新字幕 (T8) and the export panel (T13). */
function wireTranscriptTools(): void {
  el.newLines.addEventListener("click", jumpToNewest);
  // N12: a notice appearing above the page makes the log shorter without scrolling it; when it sat at the
  // newest row, it goes back there instead of leaving that row below the window until the next subtitle.
  // Scrolling sets `transcriptAtBottom`; a resize does not scroll, so it still holds the state from before.
  let transcriptAtBottom = true;
  el.content.addEventListener(
    "scroll",
    () => {
      transcriptAtBottom = nearBottom(el.content);
    },
    { passive: true },
  );
  new ResizeObserver(() => {
    if (state.page === "transcript" && transcriptAtBottom && !nearBottom(el.content)) {
      el.content.scrollTop = el.content.scrollHeight;
    }
  }).observe(el.content);
  el.content.addEventListener(
    "scroll",
    () => {
      if (state.page !== "transcript" || newLines.unseen === 0 || !nearBottom(el.content)) return;
      newLines.caughtUp();
      renderNewLines();
    },
    { passive: true },
  );
  // T13/X-11: the panel opens towards the side it fits, closes with Esc (focus back on 匯出) and on a click outside.
  el.exportMenu.addEventListener("toggle", () => {
    if (!el.exportMenu.open) return;
    const panel = el.exportMenu.querySelector<HTMLElement>(".export-panel");
    const summary = el.exportMenu.querySelector("summary");
    if (!panel || !summary) return;
    const anchor = summary.getBoundingClientRect();
    const bounds = el.content.getBoundingClientRect();
    el.exportMenu.dataset.align = panelAlign(anchor, panel.offsetWidth, bounds);
  });
  el.exportMenu.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !el.exportMenu.open) return;
    e.preventDefault();
    el.exportMenu.open = false;
    el.exportMenu.querySelector("summary")?.focus();
  });
  document.addEventListener("pointerdown", (e) => {
    if (el.exportMenu.open && e.target instanceof Node && !el.exportMenu.contains(e.target)) el.exportMenu.open = false;
  });
}

async function subscribe(): Promise<void> {
  await Promise.all([
    events.bridge(onBridge),
    events.status((s) => {
      if (s.session_id !== null && state.sessionId !== null && s.session_id < state.sessionId) return;
      statusSeen.note(s.session_id);
      if (s.session_id !== null) state.sessionId = s.session_id;
      const previous = state.sessionState;
      // T2: each finished loading step (the first loading has none); gone once it runs or ends.
      state.loadProgress = s.state === "loading" ? s.progress : null;
      setSessionState(s.state, true);
      if (interruptedByStatus(previous, s.state)) markInterrupted(false);
      if (s.state === "error") recentLog.push("status", `${s.code ?? "error"}: ${s.detail ?? ""}`);
      onReconnectStatus(s.state, s.reconnecting);
      if (s.state === "error" && s.code === "translation_model_missing" && s.missing_translation_models.length) {
        // Pull them on the user's Ollama, then start again (lib/start-downloads.ts).
        startFlow.begin(
          s.missing_translation_models.map((model) => ({ kind: "translation", model, sizeBytes: translationSize(model) })),
        );
      } else if (s.state === "error" && s.code === "model_not_downloaded") {
        // Download exactly the missing models and start again; fall back to the generic message.
        void downloadMissingThenStart().then((found) => {
          if (!found) notices.add(sessionErrorNotice(s.code, { lazy: () => describeStatusError(s.code, s.detail) }));
        });
      } else if (s.state === "error") {
        notifyStatusError(s.code, s.detail);
      }
      renderStatus();
    }),
    events.subtitle((ev) => {
      state.subtitles = applySubtitle(state.subtitles, ev, TRANSCRIPT_MAX_LINES);
      state.exportLog = applySubtitle(state.exportLog, ev, EXPORT_MAX_LINES);
      renderTranscript();
    }),
    events.download((p) => {
      if (p.state !== "downloading") state.cancelling.delete(`${p.kind ?? "asr"}:${p.model}`);
      // The furigana dictionary has its own switch and block; it is not an ASR model.
      if (isFuriganaDownload(p)) {
        onFuriganaDownload(p);
        return;
      }
      // So does the speaker model (speaker-labels.md).
      if (isSpeakerDownload(p)) {
        onSpeakerDownload(p);
        return;
      }
      startFlow.onProgress(p);
      // Translation pulls: the start flow above, and the models page's 翻譯模型 rows (M9).
      if (p.kind === "translation") {
        onTranslationPull(p);
        return;
      }
      // Downloads for a start are shown in their own panel, not as notices too.
      const quiet = startFlow.tracks("asr", p.model);
      state.downloads.set(p.model, p);
      if (p.state === "done") {
        state.downloads.delete(p.model);
        if (p.model === GPU_RUNTIME_ID) {
          onGpuRuntimeInstalled();
        } else {
          // Mark it now so the ready checklist does not flash back to
          // "still needed" while the list is being reloaded.
          const listed = state.models?.asr.find((m) => m.id === p.model);
          if (listed) listed.downloaded = true;
          // M2: the row says it on the models page; the confirmation is for the other pages.
          state.rowNotes.set(p.model, { text: msg("asr.doneNow"), tone: "ok", details: null });
          if (!quiet) notices.add(downloadDoneNotice(p.model));
          void loadModels();
        }
      } else if (p.state === "error" && p.code === "cancelled") {
        // The user's own 取消 (or the engine stopping): not a failure, only the row says it.
        state.downloads.delete(p.model);
        state.rowNotes.set(p.model, {
          text: msg(p.model === GPU_RUNTIME_ID ? "gpu.cancelled" : "asr.cancelled"),
          tone: "ok",
          details: null,
        });
      } else if (p.state === "error" && !quiet) {
        const what = p.model === GPU_RUNTIME_ID ? msg("gpu.name") : raw(p.model);
        const { error, code, model } = p;
        notices.add(downloadFailedNotice(what, error, () => downloadErrorText(error, code), () => redownloadFromNotice(what, model)));
      }
      if (state.page === "models") renderModels();
      renderTranscriptEmpty();
    }),
    events.log((l) => {
      if (l.level !== "debug") recentLog.push(l.level, l.message);
      if (l.level === "warning" || l.level === "error") console.warn(`engine ${l.level}: ${l.message}`);
      // Only unknown errors reach the bar: warnings and errors already reported by a status code or
      // download_progress stay in the diagnostics log (M2/T9, lib/notices.ts classifyEngineLog).
      const notice = engineLogNotice(l.level, l.message, {
        isTranslationServerLog: isTranslationServerLog(l.message),
        guideShown: currentGuide() !== null,
      });
      if (notice) notices.add(notice);
    }),
    events.metrics(onMetrics),
    events.overlay((o) => {
      state.overlay = o;
      renderOverlay();
    }),
    events.shortcut(onShortcut),
    events.remote(onRemoteEvent),
    events.storageProgress(onStorageProgress),
    events.storageDone(onStorageDone),
    events.closeRequested((request) => void onCloseRequested(request)),
  ]);
}

async function init(): Promise<void> {
  // Before anything is rendered: the last choice (cached) or the OS language,
  // so the window never shows the wrong language while the engine starts.
  onLocaleChange(onLocaleChanged);
  applyUiLocale(readCachedUiLocale());
  wire();
  renderStatus();
  renderTranscript();
  renderHardware();
  renderModels();
  renderCheck();
  try {
    state.appVersion = await getVersion();
    el.aboutVersion.textContent = `kikitori ${state.appVersion}`;
  } catch (e) {
    console.error("getVersion failed:", describeError(e), e);
  }
  try {
    state.output = await api.outputInfo();
  } catch (e) {
    console.error("output_info failed:", describeError(e), e);
  }
  renderOutputPaths();
  try {
    state.about = await api.about();
  } catch (e) {
    console.error("app_about failed:", describeError(e), e);
  }
  renderAbout();
  // Subscribe before asking for the current state so no transition is missed.
  await subscribe();
  try {
    state.overlay = await api.overlayState();
    renderOverlay();
  } catch (e) {
    reportError("error.readOverlayState", e);
  }
  try {
    onBridge(await api.bridgeStatus());
  } catch (e) {
    reportError("error.readBridge", e);
  }
  if (import.meta.env.PROD) {
    // Silent on failure: being offline at startup is normal.
    void checkForUpdate(updateUi(), false, PLATFORM);
  }
}

init().catch((e: unknown) => {
  console.error("main window failed to initialise", describeError(e), e);
  notices.add({ kind: "error", text: msg("notice.initFailed", { reason: { lazy: () => describeError(e) } }) });
});
