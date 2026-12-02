/**
 * The subtitle page's "ready to start" checklist (v0.5 WP1d, PLAN 修訂・新增).
 *
 * Role: what the empty transcript shows before the first subtitle — one row
 * each for the languages, the models, the translation service and 開始, each
 * either done (✓) or saying what is still missing with the button that fixes
 * it. It replaces the notices that used to pile up on first launch (the
 * missing-models prompt and its progress) and repeats, in the page's own
 * words, why 開始 waits (lib/start-readiness.ts, the same decision as the
 * rail). Pure: `main.ts` passes what it knows and renders the rows.
 */

import { downloadErrorText } from "./download-error";
import { formatBytes, percent } from "./format";
import { joinList, t } from "./i18n";
import { modeNoteText, type LanguageSettings } from "./rail";
import { missingModels } from "./recommend";
import { DEFAULT_COMPUTE, computeRole, formatHostPort, type ComputeSettings } from "./remote";
import { startNoteView, type StartNoteAction, type StartReadiness } from "./start-readiness";
import type { AsrModel, DownloadProgressEvent, Mode, Settings, TranslationModel } from "./types";

/** ✓ done, → still to do (and how), … in progress, ✗ failed, – switched off. */
export type ChecklistState = "done" | "todo" | "busy" | "error" | "off";

export type ChecklistAction =
  | StartNoteAction
  | "change_languages"
  | "download_models"
  | "use_local"
  | "refresh_host"
  | "install_ollama"
  | "original_only"
  | "start";

export interface ChecklistRow {
  readonly id: "languages" | "models" | "translation" | "start";
  readonly state: ChecklistState;
  readonly text: string;
  /** A second, quieter line (what 開始 will do by itself, a download's progress). */
  readonly detail: string | null;
  readonly actions: readonly ChecklistAction[];
}

/** The translation server as `models.list` (or `hardware.detect`) last saw it. */
export interface TranslationServerView {
  readonly base_url: string;
  readonly is_local: boolean;
  readonly reachable: boolean;
}

export interface ChecklistInput {
  readonly mode: Mode;
  /** null until the engine answered. */
  readonly settings: (LanguageSettings & Pick<Settings, "asr" | "translation" | "compute">) | null;
  /** `models.list.asr`; null before the first answer. */
  readonly asrModels: readonly AsrModel[] | null;
  /** `models.list.translation.models`; null before the first answer. */
  readonly translationModels: readonly TranslationModel[] | null;
  readonly downloads: ReadonlyMap<string, DownloadProgressEvent>;
  /** null before the first probe. */
  readonly server: TranslationServerView | null;
  /** The translation guide is shown (lib/translation-guide.ts): the server cannot be reached. */
  readonly serverUnreachable: boolean;
  /** Error code of the last compute host probe (remote role). */
  readonly hostInfoCode: string | null;
  readonly readiness: StartReadiness;
}

function row(
  id: ChecklistRow["id"],
  state: ChecklistState,
  text: string,
  actions: readonly ChecklistAction[] = [],
  detail: string | null = null,
): ChecklistRow {
  return { id, state, text, detail, actions };
}

function languagesRow(input: ChecklistInput): ChecklistRow {
  if (!input.settings) return row("languages", "busy", t("ready.settingsLoading"));
  return row(
    "languages",
    "done",
    t("ready.languages", { languages: modeNoteText(input.mode, input.settings) }),
    ["change_languages"],
  );
}

function hostLabel(c: ComputeSettings): string {
  return formatHostPort(c.host, c.port);
}

function modelsRow(input: ChecklistInput): ChecklistRow {
  const s = input.settings;
  if (!s) return row("models", "busy", t("ready.modelsChecking"));
  const c = s.compute;
  if (computeRole(c) === "remote") {
    if (c.host === "") return row("models", "todo", t("ready.remoteNotConfigured"), ["open_remote_settings"]);
    if (input.hostInfoCode === "remote_not_paired") {
      return row("models", "todo", t("ready.remoteNotPaired", { host: hostLabel(c) }), ["pair"]);
    }
    if (input.hostInfoCode === "remote_unreachable") {
      return row("models", "error", t("ready.remoteUnreachable", { host: hostLabel(c) }), ["refresh_host", "use_local"]);
    }
    return row("models", "done", t("ready.remoteModels", { host: hostLabel(c) }));
  }
  if (!input.asrModels) return row("models", "busy", t("ready.modelsChecking"));
  const missing = missingModels(s.asr, input.asrModels);
  if (!missing.length) return row("models", "done", t("ready.modelsReady"));
  const downloading = missing.flatMap((m) => {
    const d = input.downloads.get(m.id);
    return d?.state === "downloading" ? [`${m.id} ${percent(d.downloaded_bytes, d.total_bytes)}%`] : [];
  });
  if (downloading.length) return row("models", "busy", t("ready.modelsDownloading", { models: joinList(downloading) }));
  const failed = missing.flatMap((m) => {
    const d = input.downloads.get(m.id);
    return d?.state === "error" ? [t("missing.itemFailed", { model: m.id, error: downloadErrorText(d.error, d.code) })] : [];
  });
  if (failed.length) {
    return row("models", "error", t("ready.modelsFailed"), ["download_models"], failed.join(t("common.strongSeparator")));
  }
  const size = formatBytes(missing.reduce((sum, m) => sum + m.size_bytes, 0));
  return row(
    "models",
    "todo",
    t("ready.modelsMissing", { size }),
    ["download_models"],
    t("ready.modelsMissingDetail", { models: joinList(missing.map((m) => m.id)) }),
  );
}

function translationRow(input: ChecklistInput): ChecklistRow {
  const s = input.settings;
  if (!s) return row("translation", "busy", t("ready.translationChecking"));
  if (!s.translation.enabled) return row("translation", "off", t("ready.translationOff"));
  if (computeRole(s.compute) === "remote") return row("translation", "done", t("ready.translationRemote"));
  if (input.serverUnreachable) {
    const url = input.server?.base_url ?? s.translation.base_url;
    const local = input.server?.is_local ?? true;
    return row(
      "translation",
      "error",
      t("ready.translationUnreachable", { url }),
      local ? ["install_ollama", "original_only"] : ["original_only"],
    );
  }
  if (!input.server) return row("translation", "busy", t("ready.translationChecking"));
  const chosen = [...new Set([s.translation.fast_model, s.translation.final_model])];
  const notPulled = (input.translationModels ?? []).filter((m) => chosen.includes(m.name) && m.installed === false);
  if (notPulled.length) {
    const models = joinList(notPulled.map((m) => m.name));
    // The weights' size is the engine's own approximation of a pull (hardware.md: approx_vram_gb × 10⁹);
    // without it for every model, no size is claimed.
    const sizes = notPulled.map((m) => m.approx_vram_gb);
    const detail = sizes.every((gb): gb is number => gb !== null)
      ? t("ready.translationPullSize", { models, size: formatBytes(sizes.reduce((a, b) => a + b, 0) * 1e9) })
      : t("ready.translationPull", { models });
    return row("translation", "done", t("ready.translationReady"), [], detail);
  }
  return row("translation", "done", t("ready.translationReady"));
}

function startRow(input: ChecklistInput): ChecklistRow {
  const r = input.readiness;
  // The compute host's setup is the models row's to fix; saying it twice with a second button would only confuse.
  if (r.reason === "remote_not_configured" || r.reason === "remote_not_paired") {
    return row("start", "todo", t("ready.startAfterSteps"));
  }
  if (!r.canPress) {
    const note = startNoteView(r, input.settings?.compute ?? DEFAULT_COMPUTE);
    const state: ChecklistState = r.reason === "engine_starting" || r.reason === "downloading" ? "busy" : "todo";
    // 重新啟動引擎 stays the rail's one button (and the engine notice's); the row only says why.
    const actions = r.action && r.action !== "restart_engine" ? [r.action] : [];
    return row("start", state, note?.text ?? t("ready.startWaiting"), actions);
  }
  return row("start", "todo", t("ready.start"), ["start"]);
}

/** The four rows, most basic first; 開始 last, saying whether it can be pressed. */
export function readyChecklist(input: ChecklistInput): ChecklistRow[] {
  const rows = [languagesRow(input), modelsRow(input), translationRow(input)];
  return [...rows, startRow(input)];
}
