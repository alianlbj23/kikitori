/**
 * The main window's notices, as data (v0.5 WP1b).
 *
 * Role: every notice main.ts shows is built here from plain inputs and
 * callbacks, so which kind it is (error / confirm / suggestion), its key, where
 * it is hidden and what its text says can be tested without a window. main.ts
 * passes the result to the `NoticeStore` (lib/notices.ts) and the renderer
 * (main/notice-bar.ts) draws it. Rules (PLAN 修訂・提醒):
 * - errors stay until closed and are never pushed out;
 * - confirmations close by themselves unless they ask for a decision;
 * - suggestions (a better combination, the GPU component) never enter the bar:
 *   the 「模型」 navigation dot and the models page card show them;
 * - texts are keys (or lazy texts computed in the current language), so a
 *   language switch redraws them.
 */

import type { StringKey } from "./i18n";
import { classifyEngineLog, msg, raw, type NoticeAction, type NoticeInput, type NoticeText } from "./notices";
import type { NotesBlock } from "./update-notes";

/** Keys of notices that are replaced or removed by name. */
export const NOTICE_KEYS = {
  engineFailed: "engine-failed",
  engineInterrupted: "engine-interrupted",
  engineLog: "engine-log",
  /** An engine error about the translation server; the guide replaces it when it appears. */
  engineTranslationLog: "engine-translation-log",
  export: "export",
  firstRun: "first-run",
  gpuReminder: "gpu-reminder",
  guide: "translation-guide",
  /** Prefix of the hands-free reminders, one per device (`handsFreeNoticeKey`). */
  handsFree: "hands-free",
  hostChanged: "host-changed",
  offer: "recommendation-offer",
  reconnect: "remote-reconnecting",
  /** The previous role's compute-host error; cleared when the role changes (R9). */
  remoteError: "remote-error",
  sessionError: "session-error",
  update: "update",
} as const;

/**
 * The key of the reminder about one hands-free device. One key per device: a
 * shared key would let the output's reminder replace the microphone's, which
 * is never told again.
 */
export function handsFreeNoticeKey(deviceId: string): string {
  return `${NOTICE_KEYS.handsFree}:${deviceId}`;
}

/** The page whose navigation item carries the suggestion dot. */
export const SUGGESTION_PAGE = "models";

/** The last part of a path ("C:\…\2026-12-02 media.srt" → "2026-12-02 media.srt"), for T14. */
export function fileName(path: string): string {
  const parts = path.split(/[\\/]/).filter((p) => p !== "");
  return parts[parts.length - 1] ?? path;
}

/**
 * "<context>: <reason>" for a failed action. The reason is computed lazily (it
 * follows a language switch), so texts cannot be compared; instead the key
 * names the action, and a later failure of the same action (same context and
 * parameters) replaces the earlier one.
 */
export function failureNotice(
  context: StringKey,
  reason: () => string,
  params?: Readonly<Record<string, string>>,
  extra: Partial<NoticeInput> = {},
): NoticeInput {
  return {
    kind: "error",
    key: `failure:${context}:${JSON.stringify(params ?? {})}`,
    text: msg("common.withReason", { context: msg(context, params), reason: { lazy: reason } }),
    ...extra,
  };
}

/** The engine could not start (bridge `failed`). */
export function engineFailedNotice(detail: string | null, restart: () => void): NoticeInput {
  return {
    kind: "error",
    key: NOTICE_KEYS.engineFailed,
    text: msg("engine.failedNotice", { reason: detail ? raw(detail) : msg("common.unknownCause") }),
    actions: [{ id: "restart", label: msg("engine.restart"), run: restart }],
  };
}

/** T4: the engine restarted itself in the middle of a session; 開始 picks up again. */
export function engineInterruptedNotice(start: () => void): NoticeInput {
  return {
    kind: "error",
    key: NOTICE_KEYS.engineInterrupted,
    text: msg("engine.interrupted"),
    actions: [{ id: "start", label: msg("start.start"), run: start }],
  };
}

/**
 * An engine `log` line, or null when it only goes to the diagnostics log
 * (warnings, and errors already reported another way: lib/notices.ts
 * `classifyEngineLog`). An unknown error is one localized sentence with the
 * engine's own words under 詳細資料 (M2/T9).
 */
export function engineLogNotice(
  level: string,
  message: string,
  ctx: { readonly isTranslationServerLog: boolean; readonly guideShown: boolean },
): NoticeInput | null {
  if (classifyEngineLog(level, message, ctx).action !== "notify") return null;
  return {
    kind: "error",
    key: ctx.isTranslationServerLog ? NOTICE_KEYS.engineTranslationLog : NOTICE_KEYS.engineLog,
    text: msg("notice.engineError"),
    details: raw(message),
  };
}

/** A transcript or glossary written to disk (T14: closes by itself and names only the file). */
export function savedFileNotice(
  what: "export.saved" | "export.savedAuto" | "glossary.exported",
  path: string,
  openFolder: () => void,
): NoticeInput {
  return {
    kind: "confirm",
    key: NOTICE_KEYS.export,
    text: msg(what, { path: fileName(path) }),
    actions: [{ id: "open-folder", label: msg("export.openFolder"), run: openFolder }],
  };
}

/** A session error from the engine's status; compute-host errors share one key so a role change clears them (R9). */
export function sessionErrorNotice(
  code: string | null,
  text: NoticeText,
  actions: readonly NoticeAction[] = [],
): NoticeInput {
  const remote = code !== null && code.startsWith("remote_");
  return {
    kind: "error",
    key: remote ? NOTICE_KEYS.remoteError : NOTICE_KEYS.sessionError,
    text,
    actions,
  };
}

/** "Download the GPU acceleration component": a suggestion for the models page. */
export function gpuReminderNotice(open: () => void, dismiss: () => void, onClose: () => void): NoticeInput {
  return {
    kind: "suggestion",
    key: NOTICE_KEYS.gpuReminder,
    targetPage: SUGGESTION_PAGE,
    text: msg("gpuReminder.text"),
    actions: [
      { id: "open", label: msg("gpuReminder.open"), run: open },
      { id: "dismiss", label: msg("offer.dismiss"), run: dismiss },
    ],
    onClose,
  };
}

/** "A better combination for this computer": a suggestion; `tag` is the recommendation's fingerprint. */
export function offerNotice(
  fingerprint: string,
  text: () => string,
  apply: () => void,
  dismiss: () => void,
  onClose: () => void,
): NoticeInput {
  return {
    kind: "suggestion",
    key: NOTICE_KEYS.offer,
    targetPage: SUGGESTION_PAGE,
    tag: fingerprint,
    text: { lazy: text },
    actions: [
      { id: "apply", label: msg("offer.apply"), run: apply },
      { id: "dismiss", label: msg("offer.dismiss"), run: dismiss },
    ],
    onClose,
  };
}

/**
 * An update is ready to install. Not while subtitles run (it can wait), and it
 * stays until answered; the release notes follow under it.
 */
export function updateOfferNotice(version: string, notes: readonly NotesBlock[], install: () => void): NoticeInput {
  return {
    kind: "confirm",
    key: NOTICE_KEYS.update,
    autoDismiss: false,
    hideWhileRunning: true,
    text: msg("update.available", { version }),
    notes,
    actions: [{ id: "install", label: msg("update.install"), run: install }],
  };
}

/** The update is downloading (progress goes through `NoticeStore.update`). */
export function updateProgressText(percent: number | null): NoticeText {
  return percent === null ? msg("update.downloading") : msg("update.progress", { percent });
}

/** 「安裝」 was pressed: the offer becomes the download's progress (same key; it stays until it is done). */
export function updateDownloadingNotice(): NoticeInput {
  return { kind: "confirm", key: NOTICE_KEYS.update, autoDismiss: false, text: updateProgressText(null) };
}

/** Installed: restart to use it. Like the offer, it waits while subtitles run. */
export function updateInstalledNotice(version: string, restart: () => void): NoticeInput {
  return {
    kind: "confirm",
    key: NOTICE_KEYS.update,
    autoDismiss: false,
    hideWhileRunning: true,
    text: msg("update.installed", { version }),
    actions: [{ id: "restart", label: msg("update.restartNow"), run: restart }],
  };
}

/** The updater's own sentence (already in the interface language when it failed). */
export function updateFailedNotice(message: string): NoticeInput {
  return { kind: "error", key: NOTICE_KEYS.update, text: raw(message) };
}

/** A model download that finished: confirmed in its own row on the models page, so the bar skips it there. */
export function downloadDoneNotice(model: string): NoticeInput {
  return { kind: "confirm", text: msg("download.done", { model }), hideOnPages: [SUGGESTION_PAGE] };
}

/**
 * A model download that failed: one plain sentence, the engine's words under 詳細資料 (M3); its row shows it on
 * the models page. 「重新下載」 right in the notice (N3): the sentence tells the user to press it.
 */
export function downloadFailedNotice(what: NoticeText, error: string | null, plain: () => string, redownload: () => void): NoticeInput {
  return {
    kind: "error",
    key: downloadFailedKey(what),
    text: msg("download.failed", { what, error: { lazy: plain } }),
    details: error ? raw(error) : undefined,
    actions: [{ id: "redownload", label: msg("common.redownload"), run: redownload }],
    hideOnPages: [SUGGESTION_PAGE],
  };
}

/** The key of `downloadFailedNotice` for `what`, to take it away once the download starts again. */
export function downloadFailedKey(what: NoticeText): string {
  return `download-failed:${resolveKeyPart(what)}`;
}

function resolveKeyPart(text: NoticeText): string {
  return "raw" in text ? text.raw : "key" in text ? text.key : "";
}
