/**
 * Automatic hardware recommendation: first-run auto-apply, the "better
 * combination" offer, and getting the chosen models downloaded.
 *
 * Role: the decisions and wording behind these flows, kept out of `main.ts` so
 * they can be tested. The engine owns every rule about *what* to recommend and
 * how it becomes settings (`settings.apply_recommendation`,
 * `settings.preview_recommendation`, whose `differs` already compares with the
 * saved settings); this module only decides *when* to apply or offer it, and
 * builds the messages (in the interface language) from the engine's answers.
 */

import { downloadErrorText } from "./download-error";
import { deviceLabel, formatBytes, percent } from "./format";
import { joinList, t, type StringKey } from "./i18n";
import type { NoticeText } from "./notices";
import { MAX_DISMISSED } from "./settings";
import type {
  AppliedRecommendation,
  AsrModel,
  DownloadProgressEvent,
  HardwareInfo,
  HardwareReport,
  Recommendation,
  RecommendationPreview,
  Settings,
} from "./types";

const GIB = 1024 ** 3;

// ---------------------------------------------------------------- wording

/** "NVIDIA GeForce RTX 5070，12 GB", "Apple Silicon，16 GB 記憶體", or the CPU. */
export function machineSummary(hw: HardwareInfo): string {
  // The recommendation is sized for the GPU with the most memory (hardware.md).
  const gpu = hw.gpus.reduce<HardwareInfo["gpus"][number] | null>(
    (best, g) => (best === null || g.memory_total_mb > best.memory_total_mb ? g : best),
    null,
  );
  if (gpu && !hw.apple_silicon) return t("machine.gpu", { name: gpu.name, gb: Math.round(gpu.memory_total_mb / 1024) });
  const ram = hw.memory.total_bytes === null ? null : t("machine.ram", { gb: Math.round(hw.memory.total_bytes / GIB) });
  const name = hw.apple_silicon ? "Apple Silicon" : hw.cpu.model;
  if (name && ram) return t("machine.named", { name, ram });
  return name ?? (ram ? t("machine.thisCpuRam", { ram }) : t("machine.thisCpu"));
}

function deviceShort(device: string): string {
  if (device === "cuda") return "GPU";
  if (device === "cpu") return "CPU";
  return t("common.auto");
}

/** "即時 small、完整 large-v3-turbo（GPU），翻譯 qwen3.5:9b". */
export function combinationSummary(rec: Recommendation): string {
  const { fast_asr: fast, final_asr: final } = rec;
  const asr =
    fast.device === final.device
      ? t("summary.asrSameDevice", { fast: fast.model, final: final.model, device: deviceShort(fast.device) })
      : t("summary.asrSplit", {
          fast: fast.model,
          fastDevice: deviceShort(fast.device),
          final: final.model,
          finalDevice: deviceShort(final.device),
        });
  const a = rec.translation_fast;
  const b = rec.translation_final;
  // The engine leaves translation untouched when it cannot recommend (remote server).
  const translation =
    a === null || b === null
      ? t("summary.translationKept")
      : a === b
        ? t("summary.translationSame", { model: a })
        : t("summary.translationSplit", { fast: a, final: b });
  return t("summary.full", { asr, translation });
}

/** Notice after the first-run auto-apply: what was chosen, and for which machine. */
export function autoAppliedNotice(hw: HardwareInfo, rec: Recommendation): string {
  const params = { machine: machineSummary(hw), summary: combinationSummary(rec) };
  return rec.gpu_runtime_missing ? t("firstRun.appliedGpuMissing", params) : t("firstRun.applied", params);
}

/** Ends `text` with a full stop (the locale's) unless it already ends a sentence. */
function sentence(text: string): string {
  return /[。！？.!?]$/.test(text) ? text : `${text}${t("common.sentenceEnd")}`;
}

/** Notice when the first run could not detect or apply: the safe defaults stay. */
export function defaultsKeptNotice(
  stage: "detect" | "apply",
  reason: string,
  asr: Pick<Settings["asr"], "fast_model" | "final_model">,
): string {
  if (stage === "apply") {
    // The request may have timed out after the engine wrote the file, so the
    // current combination is not stated; the models page shows what is saved.
    return t("firstRun.applyFailed", { reason: sentence(reason) });
  }
  return t("firstRun.detectFailed", { reason: sentence(reason), fast: asr.fast_model, final: asr.final_model });
}

/** Text of the "better combination" offer: what would change when the saved settings are known. */
export function offerText(preview: RecommendationPreview, settings: Settings | null = null): string {
  const changes = settings ? recommendationChanges(preview.patch, settings) : [];
  return t("offer.text", { summary: changes.length ? changesText(changes) : combinationSummary(preview.recommendation) });
}

// ---------------------------------------------------------------- what applying would change (M5)

/** The settings a recommendation changes that are worth a word; precision and threads are not (M5). */
export type ChangeField = "fast_model" | "final_model" | "device" | "translation_fast" | "translation_final";

export interface RecommendationChange {
  field: ChangeField;
  from: string;
  to: string;
}

const CHANGE_LABEL: Readonly<Record<ChangeField, StringKey>> = {
  fast_model: "models.current.fast",
  final_model: "models.current.final",
  device: "models.current.device",
  translation_fast: "hostModels.translationFast",
  translation_final: "hostModels.translationFinal",
};

function patchPart(patch: Record<string, unknown>, key: string): Record<string, unknown> {
  const part = patch[key];
  return typeof part === "object" && part !== null && !Array.isArray(part) ? (part as Record<string, unknown>) : {};
}

function translationName(name: string): string {
  return name === "" ? t("rec.translationNone") : name;
}

/**
 * The models, device and translation models applying `patch` (the engine's
 * `settings.preview_recommendation`) would change, in the order they are
 * shown. Empty when only the precision or the thread counts differ: then the
 * offer is not worth showing.
 */
export function recommendationChanges(patch: Record<string, unknown>, settings: Settings): RecommendationChange[] {
  const asr = patchPart(patch, "asr");
  const translation = patchPart(patch, "translation");
  const pairs: [ChangeField, unknown, string, (v: string) => string][] = [
    ["fast_model", asr.fast_model, settings.asr.fast_model, (v) => v],
    ["final_model", asr.final_model, settings.asr.final_model, (v) => v],
    ["device", asr.device, settings.asr.device, deviceLabel],
    ["translation_fast", translation.fast_model, settings.translation.fast_model, translationName],
    ["translation_final", translation.final_model, settings.translation.final_model, translationName],
  ];
  return pairs.flatMap(([field, next, current, show]) =>
    typeof next === "string" && next !== current ? [{ field, from: show(current), to: show(next) }] : [],
  );
}

/** 「運算：自動 → CPU；其餘不變」. */
export function changesText(changes: readonly RecommendationChange[]): string {
  const lines = changes.map((c) => t("rec.change", { what: t(CHANGE_LABEL[c.field]), from: c.from, to: c.to }));
  return [...lines, t("rec.changeRest")].join(t("common.strongSeparator"));
}

/**
 * The patch that puts back what applying `applied` (the partial settings the
 * engine wrote) replaced, from the settings saved before; null when nothing
 * known was applied. Only `asr` and `translation` are written by a recommendation.
 */
export function undoPatch(applied: Record<string, unknown> | null, before: Settings): Record<string, unknown> | null {
  if (!applied) return null;
  const undo: Record<string, Record<string, unknown>> = {};
  for (const section of ["asr", "translation"] as const) {
    const keys = Object.keys(patchPart(applied, section));
    const previous = before[section] as unknown as Record<string, unknown>;
    const values = keys.filter((k) => Object.hasOwn(previous, k)).map((k) => [k, previous[k]] as const);
    if (values.length) undo[section] = Object.fromEntries(values);
  }
  return Object.keys(undo).length ? undo : null;
}

// ---------------------------------------------------------------- first run

/**
 * Lets the first-run auto-apply start at most once per window. Settings are
 * reloaded on every engine (re)start; without this a failed first run (which
 * leaves the file missing, so `is_new` stays true) would retry in a loop. A
 * failed first run is retried on the next launch, unless anything was saved
 * meanwhile (changing the mode or "不要再提醒" also writes the file).
 */
export class FirstRunGate {
  private claimed = false;

  /** True exactly once, and only for a new settings file the user has not chosen models in. */
  claim(s: { isNew: boolean; userChoseModels: boolean }): boolean {
    if (this.claimed || !s.isNew || s.userChoseModels) return false;
    this.claimed = true;
    return true;
  }
}

export interface FirstRunDeps {
  detect(): Promise<HardwareReport>;
  /**
   * `settings.apply_recommendation` with `only_if_new`: the engine checks and
   * writes under one lock, so a combination saved meanwhile is never replaced.
   */
  apply(): Promise<AppliedRecommendation>;
  /**
   * Re-checked after detection, which can take seconds: if the user saved a
   * combination meanwhile, their choice wins.
   */
  userChoseModels(): boolean;
  /** Turns a failure into a sentence for the notice. */
  describe?(e: unknown): string;
  /**
   * After detection: true stops before applying, because the caller shows
   * something first (the first card on a new Mac, whose button applies).
   */
  defer?(report: HardwareReport): boolean;
}

/**
 * `notice` is rebuilt in the current interface language each time it is shown
 * (a `lazy` NoticeText), so switching the language redraws it too.
 */
export type FirstRunOutcome =
  | { kind: "applied"; report: HardwareReport; applied: AppliedRecommendation; notice: NoticeText }
  /** Nothing written: the user chose (or saved) settings first. */
  | { kind: "kept_defaults"; report: HardwareReport | null; notice: NoticeText }
  /** Detected, not applied: `defer` asked to wait for the user (lib/perf.ts first card). */
  | { kind: "deferred"; report: HardwareReport }
  | { kind: "skipped" };

function plainError(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

/**
 * First run: wait for `hardware.detect`, then `settings.apply_recommendation`
 * (which reuses that detection), and say what was chosen. Any failure keeps the
 * engine's safe defaults (base/small) and says so; nothing is retried here.
 */
export async function runFirstRun(deps: FirstRunDeps, settings: Settings): Promise<FirstRunOutcome> {
  const describe = deps.describe ?? plainError;
  let report: HardwareReport;
  try {
    report = await deps.detect();
  } catch (e) {
    const reason = describe(e);
    return { kind: "kept_defaults", report: null, notice: { lazy: () => defaultsKeptNotice("detect", reason, settings.asr) } };
  }
  if (deps.userChoseModels()) return { kind: "skipped" };
  if (deps.defer?.(report)) return { kind: "deferred", report };
  try {
    const applied = await deps.apply();
    if (applied.applied === null) return { kind: "skipped" };
    return {
      kind: "applied",
      report,
      applied,
      notice: { lazy: () => autoAppliedNotice(report.hardware, applied.recommendation) },
    };
  } catch (e) {
    const reason = describe(e);
    return { kind: "kept_defaults", report, notice: { lazy: () => defaultsKeptNotice("apply", reason, settings.asr) } };
  }
}

// ---------------------------------------------------------------- the offer

/**
 * Show the offer when applying would change something and this one was not
 * dismissed. Only while recognising on this computer: with another computer
 * doing the work (`remote` true), this computer's hardware does not matter.
 */
export function shouldOfferRecommendation(
  preview: RecommendationPreview | null,
  dismissed: readonly string[],
  remote = false,
  settings: Settings | null = null,
): boolean {
  if (remote || preview === null || !preview.differs || dismissed.includes(preview.fingerprint)) return false;
  // M5: a difference only in precision or threads is not worth interrupting for.
  return settings === null || recommendationChanges(preview.patch, settings).length > 0;
}

/**
 * The dismissal list after "don't remind me": newest last, no duplicates, at
 * most `max` entries. A few are kept (not just the last) so a recommendation
 * that flips back and forth (e.g. Ollama sometimes not running) stays quiet.
 */
export function dismissedWith(dismissed: readonly string[], fingerprint: string, max = MAX_DISMISSED): string[] {
  return [...dismissed.filter((f) => f !== fingerprint), fingerprint].slice(-max);
}

// ---------------------------------------------------------------- missing models

export interface MissingModel {
  id: string;
  size_bytes: number;
}

type AsrChoiceIds = Pick<Settings["asr"], "fast_model" | "final_model">;

/**
 * The chosen ASR models that are known but not downloaded, once each. Unknown
 * ids are left out: they cannot be downloaded (`session.start` reports
 * `unknown_model` for them).
 */
export function missingModels(asr: AsrChoiceIds, models: readonly AsrModel[]): MissingModel[] {
  const ids = [...new Set([asr.fast_model, asr.final_model])];
  return ids.flatMap((id) => {
    const m = models.find((x) => x.id === id);
    return m && !m.downloaded ? [{ id, size_bytes: m.size_bytes }] : [];
  });
}

export type MissingModelsState = "offer" | "downloading" | "failed" | "done";

/** What the missing-models notice says, from the latest model list and download events. */
export function missingModelsView(
  required: readonly MissingModel[],
  models: readonly AsrModel[] | null,
  downloads: ReadonlyMap<string, DownloadProgressEvent>,
): { state: MissingModelsState; text: string } {
  const downloading: string[] = [];
  const failed: string[] = [];
  const pending: MissingModel[] = [];
  for (const m of required) {
    if (models?.find((x) => x.id === m.id)?.downloaded) continue;
    const d = downloads.get(m.id);
    if (d?.state === "downloading") downloading.push(`${m.id} ${percent(d.downloaded_bytes, d.total_bytes)}%`);
    else if (d?.state === "error") {
      failed.push(t("missing.itemFailed", { model: m.id, error: downloadErrorText(d.error, d.code) }));
    } else pending.push(m);
  }
  if (downloading.length) {
    return { state: "downloading", text: t("missing.downloading", { models: joinList(downloading) }) };
  }
  if (failed.length) return { state: "failed", text: t("missing.failed", { items: failed.join(t("common.strongSeparator")) }) };
  if (pending.length) {
    const total = pending.reduce((sum, m) => sum + m.size_bytes, 0);
    return {
      state: "offer",
      text: t("missing.offer", { models: joinList(pending.map((m) => m.id)), size: formatBytes(total) }),
    };
  }
  return { state: "done", text: t("missing.done") };
}

/**
 * A start ("開始") is downloading some of the missing models: its panel shows
 * their progress, so the missing-models notice steps aside instead of showing
 * the same progress a second time.
 */
export function missingShownByStartPanel(required: readonly MissingModel[], tracks: (id: string) => boolean): boolean {
  return required.some((m) => tracks(m.id));
}

/**
 * What the missing-models notice does, given whether the start panel shows the
 * downloads now (`inStartPanel`) and did when last rendered (`wasInStartPanel`):
 * - `panel`: hidden, the panel shows the same progress;
 * - `forget`: a start downloaded them; the session starts by itself, so no
 *   "models are ready, press 開始" notice;
 * - `notice`: shown as usual — including after the start was cancelled, when
 *   the engine may still be downloading and only this notice reports it.
 */
export function missingNoticeMode(
  viewState: MissingModelsState,
  inStartPanel: boolean,
  wasInStartPanel: boolean,
): "panel" | "forget" | "notice" {
  if (inStartPanel) return "panel";
  if (wasInStartPanel && viewState === "done") return "forget";
  return "notice";
}

/** Chosen models still downloading: starting now would fail with `model_not_downloaded`. */
export function blockingDownloads(asr: AsrChoiceIds, downloads: ReadonlyMap<string, DownloadProgressEvent>): string[] {
  return [...new Set([asr.fast_model, asr.final_model])].filter((id) => downloads.get(id)?.state === "downloading");
}
