/**
 * Managing the compute host's models from this computer (docs/specs/compute-capacity.md 七).
 *
 * Role: the pure logic behind the models page's 運算主機的模型 and the rail's
 * model menu while recognition runs on another computer — the menus built from
 * the compute host's `HostInfo` (only downloaded models, each labelled 建議 and
 * how well it fits), when a choice needs a second "yes", the warnings for a
 * combination that may not keep up, the not-yet-downloaded list with its
 * `host_download` progress, the translation models the compute host can
 * download for this computer (docs/specs/host-translation-download.md), the
 * `remote_host_set_models` arguments and the plain words for its errors.
 * `main.ts` only renders these and calls the commands.
 *
 * The compute host never refuses a model for being too heavy (the user's
 * choice wins), so everything about load here is a warning, not a gate.
 */

import { downloadErrorText } from "./download-error";
import { describeStatusError, regionNames } from "./format";
import { joinList, t, type StringKey } from "./i18n";
import { formatGb } from "./load";
import { translationDescription } from "./models-page";
import { memoryTag, menuMark, modelTags, type PerfTag } from "./perf";
import type { HostDownloadProgress, HostInfo, ModelFit, TranslationPullState } from "./remote";

export type ModelSlot = "fast" | "final";
/** The two kinds of models `remote_host_set_models` changes. */
export type ModelKind = "asr" | "translation";

/**
 * How well the compute host would run `id` in `slot`, next to its current
 * model in the other slot — always the compute host's own report (`fit` for
 * the final pass, `fit_as_fast` for the real-time pass), never estimated here:
 * only it knows its free memory and its translation models. null (無法判斷)
 * when it could not tell, does not list the model, or is too old to report it.
 */
export function slotFit(host: HostInfo, slot: ModelSlot, id: string): ModelFit | null {
  const model = host.models.find((m) => m.id === id);
  if (model === undefined) return null;
  return slot === "final" ? model.fit : model.fit_as_fast;
}

/** How well the compute host's current combination fits (its report for the current final model). */
export function comboFit(host: HostInfo): ModelFit | null {
  return host.models.find((m) => m.id === host.current.final)?.fit ?? null;
}

const FIT_TEXT: Readonly<Record<ModelFit, StringKey>> = {
  ok: "host.fit.ok",
  tight: "host.fit.tight",
  over: "host.fit.over",
};

export function fitText(fit: ModelFit | null): string {
  return t(fit ? FIT_TEXT[fit] : "host.fit.unknown");
}

export interface HostModelOption {
  value: string;
  label: string;
  fit: ModelFit | null;
}

/**
 * A recognition menu: the models the compute host has downloaded, in its
 * order. Only what matters is named (M13): 建議, and 「⚠ 可能吃緊」「⚠ 超出負荷」
 * from the compute host's memory report or its measured speed — a model that
 * simply fits says nothing (no 「跑得動」 on every line). 超出負荷 options stay
 * listed and selectable, only marked (an `<option>` cannot be styled reliably,
 * so the mark is text). The current model is always there, even when the
 * compute host no longer lists it as downloaded (marked so), so the menu never
 * silently shows another value.
 */
export function hostSlotOptions(host: HostInfo, slot: ModelSlot): HostModelOption[] {
  const recommended = host.recommended?.[slot] ?? null;
  const options = host.models
    .filter((m) => m.downloaded)
    .map((m): HostModelOption => {
      const fit = slotFit(host, slot, m.id);
      const notes = [
        recommended === m.id ? t("host.recommendedShort") : null,
        // The speed is the final pass's (hardware.md): it says nothing about the real-time slot.
        menuMark(fit, slot === "final" ? m.speed : null),
      ].filter((n): n is string => n !== null);
      const label = notes.length
        ? t("common.parenthetical", { text: m.id, note: notes.join(t("common.clauseSeparator")) })
        : m.id;
      return { value: m.id, label, fit };
    });
  const current = host.current[slot];
  if (!options.some((o) => o.value === current)) {
    options.unshift({ value: current, label: t("host.optionMissing", { model: current }), fit: null });
  }
  return options;
}

/** A choice that needs a second "yes": the compute host would probably not keep up. */
export function needsOverConfirm(host: HostInfo, slot: ModelSlot, id: string): boolean {
  return id !== host.current[slot] && slotFit(host, slot, id) === "over";
}

/** The question before a 超出負荷 model is used, with what will happen in plain words. */
export function overConfirmText(host: HostInfo, model: string): string {
  return t(host.device === "cuda" ? "hostModels.overConfirm" : "hostModels.overConfirmCpu", { model });
}

/** The line under a menu whose current model may be tight (no question asked); null otherwise. */
export function tightHint(host: HostInfo, slot: ModelSlot): string | null {
  const model = host.current[slot];
  return slotFit(host, slot, model) === "tight" ? t("hostModels.tight", { model }) : null;
}

export interface ComboWarning {
  tone: "bad" | "info";
  text: string;
}

/** Shown on the model block for as long as the current combination is too heavy (or tight). */
export function comboWarning(host: HostInfo): ComboWarning | null {
  const fit = comboFit(host);
  if (fit === "over") return { tone: "bad", text: t("hostModels.comboOver") };
  if (fit === "tight") return { tone: "info", text: t("hostModels.comboTight") };
  return null;
}

/**
 * A translation menu: the models installed on the compute host's translation
 * server; null when it did not answer (nothing can be chosen then). The current
 * model stays listed when it is not installed, and "" when none is set.
 */
export function translationOptions(host: HostInfo, slot: ModelSlot): HostModelOption[] | null {
  const installed = host.translation_models;
  if (installed === null) return null;
  const options = installed.map((m): HostModelOption => ({ value: m, label: m, fit: null }));
  const current = host.current.translation?.[slot] ?? "";
  if (current === "") options.unshift({ value: "", label: t("hostModels.translationUnset"), fit: null });
  else if (!installed.includes(current)) {
    options.unshift({ value: current, label: t("hostModels.translationMissing", { model: current }), fit: null });
  }
  return options;
}

/** The current translation model of a slot ("" when none or an older compute host). */
export function currentTranslation(host: HostInfo, slot: ModelSlot): string {
  return host.current.translation?.[slot] ?? "";
}

/** Ollama's default tag made explicit, so "x" and "x:latest" are one model (the engine's `normalize_model_name`). */
function ollamaName(name: string): string {
  const trimmed = name.trim();
  return trimmed.slice(trimmed.lastIndexOf("/") + 1).includes(":") ? trimmed : `${trimmed}:latest`;
}

/**
 * The engine's `translation_models_differ` for the compute host: two
 * translation models cost more on its Ollama (both loaded, or a reload on every
 * switch). Only when the host says its server is an Ollama it can download to
 * (`pull` "ok"): a cloud service has no switching cost, and an unreachable or
 * older host cannot tell.
 */
export function translationPairWarning(host: HostInfo): string | null {
  if (host.translation_catalog?.pull !== "ok") return null;
  const fast = currentTranslation(host, "fast");
  const final = currentTranslation(host, "final");
  if (fast === "" || final === "" || ollamaName(fast) === ollamaName(final)) return null;
  return t("engine.translation_models_differ", { fast_model: fast, final_model: final });
}

export interface HostInstalledTranslationRow {
  /** The name the compute host's translation server lists (what the menus offer). */
  name: string;
  /** 「使用中：即時、完整」, or null when neither menu has it. */
  inUse: string | null;
  /** What it is good at; for a model kikitori does not know, that it was not evaluated. */
  description: string;
  known: boolean;
}

/**
 * The translation models installed on the compute host's translation server,
 * in its order, each with what it is good at, so the menus' names mean
 * something; null when the server did not answer (the menus say so already).
 */
export function hostInstalledTranslationRows(host: HostInfo): HostInstalledTranslationRow[] | null {
  const installed = host.translation_models;
  if (installed === null) return null;
  return installed.map((name) => {
    const roles = (["fast", "final"] as const).filter((slot) => {
      const current = currentTranslation(host, slot);
      return current !== "" && ollamaName(current) === ollamaName(name);
    });
    const description = translationDescription(name);
    return {
      name,
      inUse: roles.length ? t("tr.inUse", { roles: roleNames(roles) }) : null,
      description: description ?? t("hostModels.installedUnknown"),
      known: description !== null,
    };
  });
}

/** `remote_host_set_models` arguments that change one model. */
export function setModelArgs(kind: ModelKind, slot: ModelSlot, model: string): Record<string, unknown> {
  return { [kind]: { [slot === "fast" ? "fast_model" : "final_model"]: model } };
}

// ---------------------------------------------------------------- downloads on the compute host

export interface HostDownloadRow {
  id: string;
  /** "需要 2.1 GB", or null when the compute host gave no size. */
  need: string | null;
  fit: ModelFit | null;
  fitText: string;
  /** Memory and speed, two labels (lib/perf.ts): 「記憶體夠」「還沒測過」. */
  tags: PerfTag[];
  /** Downloading it is allowed, but asks once more (it would be 超出負荷 as the final model). */
  heavy: boolean;
  progress: HostDownloadProgress | null;
}

/** The models the compute host has not downloaded yet, with any download in flight. */
export function hostDownloadRows(
  host: HostInfo,
  downloads: ReadonlyMap<string, HostDownloadProgress>,
): HostDownloadRow[] {
  return host.models
    .filter((m) => !m.downloaded)
    .map((m) => ({
      id: m.id,
      need: m.need_mb > 0 ? t("hostModels.need", { memory: formatGb(m.need_mb) }) : null,
      fit: m.fit,
      fitText: fitText(m.fit),
      tags: modelTags(m.fit, m.speed),
      heavy: m.fit === "over",
      progress: downloads.get(m.id) ?? null,
    }));
}

/** Applies a `host_download` event; a finished one is dropped (the next report lists the model). */
export function applyHostDownload(
  downloads: ReadonlyMap<string, HostDownloadProgress>,
  ev: HostDownloadProgress,
): Map<string, HostDownloadProgress> {
  const next = new Map(downloads);
  if (ev.state === "done") next.delete(ev.model);
  else next.set(ev.model, ev);
  return next;
}

/** 0–100, or null while the size is not known yet. */
export function downloadPercent(p: HostDownloadProgress): number | null {
  if (!(p.total_bytes > 0)) return null;
  return Math.min(100, Math.floor((p.downloaded_bytes / p.total_bytes) * 100));
}

/** The text next to a download's progress bar. */
export function downloadText(p: HostDownloadProgress): string {
  if (p.state === "error") {
    // Item 10: with the compute host's code, the same plain sentence as this computer's own downloads;
    // an older compute host sends none, and its own words are all there is.
    const reason = p.code !== null ? downloadErrorText(p.error, p.code) : (p.error ?? t("common.unknownReason"));
    return t("hostModels.downloadFailed", { model: p.model, reason });
  }
  const percent = downloadPercent(p);
  return percent === null ? t("hostModels.downloadingUnknown") : t("hostModels.downloading", { percent });
}

// ---------------------------------------------------------------- translation models on the compute host

export interface HostTranslationRow {
  /** The Ollama name `remote_host_pull_translation` takes. */
  name: string;
  label: string;
  /** The Ollama name is shown too when it differs from the label. */
  showName: boolean;
  /** "約 6.6 GB", or null when the compute host gave no size. */
  size: string | null;
  fit: ModelFit | null;
  /** The memory label only (lib/perf.ts): a translation model's speed is not measured. */
  tags: PerfTag[];
  /** 「建議：完整」 from the compute host's hardware recommendation; null when not recommended. */
  recommended: string | null;
  /** License warnings: 不可商用, regions it does not cover. */
  notes: string[];
  /** What the model is good at (`translationDescription`); null for a name kikitori does not know. */
  description: string | null;
  /** 「授權 Apache-2.0」. */
  license: string;
  /** Downloading it is allowed, but asks once more (it would be 超出負荷 next to the recognition models). */
  heavy: boolean;
  progress: HostDownloadProgress | null;
}

function roleNames(roles: readonly ("fast" | "final")[]): string {
  return joinList(roles.map((r) => t(r === "fast" ? "role.fast" : "role.final")));
}

/**
 * The built-in translation models the compute host has not installed, in its
 * order, with any pull in flight; null when the compute host is too old to
 * download them for this computer (the page then says to install them there).
 */
export function hostTranslationRows(
  host: HostInfo,
  downloads: ReadonlyMap<string, HostDownloadProgress>,
): HostTranslationRow[] | null {
  const catalog = host.translation_catalog;
  if (catalog === null) return null;
  return catalog.models.map((m) => ({
    name: m.name,
    label: m.label,
    showName: m.label !== m.name,
    size: m.approx_gb === null ? null : t("common.approxGb", { gb: m.approx_gb.toFixed(1) }),
    fit: m.fit,
    tags: [memoryTag(m.fit)].filter((tag): tag is PerfTag => tag !== null),
    recommended: m.recommended_for.length ? t("common.recommendedFor", { roles: roleNames(m.recommended_for) }) : null,
    notes: [
      ...(m.commercial_use ? [] : [t("tr.nonCommercial")]),
      ...(m.excluded_regions.length ? [t("tr.regionExcluded", { regions: regionNames(m.excluded_regions) })] : []),
    ],
    description: translationDescription(m.name),
    license: t("tr.license", { license: m.license }),
    heavy: m.fit === "over",
    progress: downloads.get(m.name) ?? null,
  }));
}

const PULL_BLOCKED: Readonly<Record<Exclude<TranslationPullState, "ok">, StringKey>> = {
  unreachable: "hostModels.pull.unreachable",
  auth_failed: "hostModels.pull.authFailed",
  not_ollama: "hostModels.pull.notOllama",
};

/**
 * Why the compute host cannot download translation models now (the buttons
 * are off); null when it can, or when it is too old to say.
 */
export function catalogBlockedText(host: HostInfo): string | null {
  const pull = host.translation_catalog?.pull ?? "ok";
  return pull === "ok" ? null : t(PULL_BLOCKED[pull]);
}

// ---------------------------------------------------------------- errors

const MANAGE_CODES: Readonly<Record<string, StringKey>> = {
  remote_unknown_model: "hostModels.error.unknownModel",
  remote_model_not_downloaded: "hostModels.error.notDownloaded",
  remote_translation_model_missing: "hostModels.error.translationMissing",
  remote_download_in_progress: "hostModels.error.downloadInProgress",
  remote_error: "hostModels.error.other",
  // host-translation-download: the same words as the disabled buttons (catalogBlockedText).
  remote_translation_server_unreachable: "hostModels.pull.unreachable",
  remote_translation_server_auth_failed: "hostModels.pull.authFailed",
  remote_pull_unsupported: "hostModels.pull.notOllama",
};

/** Connection problems that already have plain words (the session's). */
const CONNECTION_CODES = [
  "remote_not_configured",
  "remote_unreachable",
  "remote_not_paired",
  "remote_incompatible",
  "remote_identity_error",
];

/**
 * Why a change or download on the compute host failed, in plain words;
 * `fallback` (lib/api describeError) for anything else.
 */
export function hostManageErrorText(code: string | null, fallback: string): string {
  if (code === null) return fallback;
  if (Object.hasOwn(MANAGE_CODES, code)) return t(MANAGE_CODES[code]!);
  if (CONNECTION_CODES.includes(code)) return describeStatusError(code, null);
  return fallback;
}
