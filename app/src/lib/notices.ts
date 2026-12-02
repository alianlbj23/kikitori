/**
 * The notice list as plain data (v0.5 WP0; docs: PLAN「修訂・提醒」).
 *
 * Role: everything about notices that is a decision rather than DOM work lives
 * here, so it can be tested and so the main window's renderer (main.ts) only
 * draws what this store says:
 *
 * - three kinds: `error` (stays until closed, role=alert, never pushed out),
 *   `confirm` (closes itself after a few seconds, shown while subtitles run too),
 *   `suggestion` (never in the notice bar: the 「模型」 navigation dot and the
 *   models page card show them);
 * - a notice with a `key` replaces the earlier one with the same key; one without
 *   a key replaces an identical one (same text), like the old `data-text` check;
 * - texts are stored as dictionary keys + parameters (`NoticeText`), not strings,
 *   so switching the interface language redraws them;
 * - auto-dismiss pauses while the pointer is over the notice or focus is inside;
 * - `onClose` runs only when the user closes the notice (not when it expires,
 *   is replaced, pushed out or removed by code);
 * - pure helpers decide what is visible (page / running filters), where focus
 *   goes after a notice is removed, and which engine log lines are already told
 *   to the user some other way (whitelist).
 */

import { t, tp, type MessageParams, type PluralKey, type StringKey } from "./i18n";
import type { Timers } from "./session-end";
import type { NotesBlock } from "./update-notes";

// ---------------------------------------------------------------- texts

/** A parameter: a literal value or another message (translated when drawn). */
export type NoticeParam = string | number | NoticeText;

/**
 * A text that can be drawn again in another language.
 * - `key`: a dictionary message; nested `NoticeText` parameters are translated too.
 * - `plural`: a plural dictionary message.
 * - `raw`: text that is not ours to translate (an engine message, a file path).
 * - `lazy`: computed when drawn, for texts built by other code that reads the
 *   current language itself (e.g. `describeError(e)`).
 */
export type NoticeText =
  | { readonly key: StringKey; readonly params?: Readonly<Record<string, NoticeParam>> }
  | { readonly plural: PluralKey; readonly count: number; readonly params?: Readonly<Record<string, NoticeParam>> }
  | { readonly raw: string }
  | { readonly lazy: () => string };

/** The translation functions a text is drawn with (the real ones by default; tests pass fakes). */
export interface Translator {
  t(key: StringKey, params?: MessageParams): string;
  tp(key: PluralKey, count: number, params?: MessageParams): string;
}

const DEFAULT_TRANSLATOR: Translator = { t, tp };

/** Shorthand for `{ key, params }`. */
export function msg(key: StringKey, params?: Readonly<Record<string, NoticeParam>>): NoticeText {
  return params ? { key, params } : { key };
}

/** Shorthand for text that is shown as it is. */
export function raw(text: string): NoticeText {
  return { raw: text };
}

function resolveParams(
  params: Readonly<Record<string, NoticeParam>> | undefined,
  tr: Translator,
): MessageParams | undefined {
  if (!params) return undefined;
  const out: Record<string, string | number> = {};
  for (const [name, value] of Object.entries(params)) {
    out[name] = typeof value === "string" || typeof value === "number" ? value : resolveText(value, tr);
  }
  return out;
}

/** The text in the current language. */
export function resolveText(text: NoticeText, tr: Translator = DEFAULT_TRANSLATOR): string {
  if ("raw" in text) return text.raw;
  if ("lazy" in text) return text.lazy();
  if ("plural" in text) return tr.tp(text.plural, text.count, resolveParams(text.params, tr));
  return tr.t(text.key, resolveParams(text.params, tr));
}

/**
 * Two texts say the same thing (used for "same text replaces"). `lazy` texts are
 * compared by function identity, so two separately built ones never match.
 */
export function sameText(a: NoticeText, b: NoticeText): boolean {
  if ("raw" in a || "raw" in b) return "raw" in a && "raw" in b && a.raw === b.raw;
  if ("lazy" in a || "lazy" in b) return "lazy" in a && "lazy" in b && a.lazy === b.lazy;
  if ("plural" in a || "plural" in b) {
    return "plural" in a && "plural" in b && a.plural === b.plural && a.count === b.count && sameParams(a.params, b.params);
  }
  return a.key === b.key && sameParams(a.params, b.params);
}

function sameParams(
  a: Readonly<Record<string, NoticeParam>> | undefined,
  b: Readonly<Record<string, NoticeParam>> | undefined,
): boolean {
  const ak = Object.keys(a ?? {});
  const bk = Object.keys(b ?? {});
  if (ak.length !== bk.length) return false;
  return ak.every((k) => {
    const x = a?.[k];
    const y = b?.[k];
    if (x === undefined || y === undefined) return false;
    if (typeof x !== "object" || typeof y !== "object") return x === y;
    return sameText(x, y);
  });
}

// ---------------------------------------------------------------- the store

export type NoticeKind = "error" | "confirm" | "suggestion";

/** Why a notice left the list; `onClose` runs only for "user". */
export type RemoveReason = "user" | "expired" | "replaced" | "evicted" | "program";

export interface NoticeAction {
  /** Stable name for tests and for finding the button again (e.g. "retry"). */
  readonly id: string;
  readonly label: NoticeText;
  readonly run: () => void;
}

export interface NoticeInput {
  readonly kind: NoticeKind;
  readonly text: NoticeText;
  /** A keyed notice replaces the earlier one with the same key. */
  readonly key?: string;
  readonly actions?: readonly NoticeAction[];
  /** Collapsed "詳細資料" under the text (e.g. the engine's own words, which are not translated). */
  readonly details?: NoticeText;
  /**
   * Release notes under an update offer (collapsed 「看看更新了什麼」). The blocks come
   * from the network and are drawn with text nodes only (lib/update-notes.ts); the
   * summary is ours and follows the interface language.
   */
  readonly notes?: readonly NotesBlock[];
  /** Default: true for `confirm`, false otherwise. Errors never close by themselves. */
  readonly autoDismiss?: boolean;
  /** Pages where this notice is not shown (e.g. the GPU reminder on the models page). */
  readonly hideOnPages?: readonly string[];
  /** Hidden while subtitles run (e.g. a first-run summary); errors ignore this. */
  readonly hideWhileRunning?: boolean;
  /** For suggestions: the page whose navigation item carries the dot. */
  readonly targetPage?: string;
  /** Free-form state the caller compares later (e.g. the recommendation offer's fingerprint). */
  readonly tag?: string;
  /** Runs when the user closes the notice (close button or an action that dismisses it). */
  readonly onClose?: () => void;
}

export interface Notice extends NoticeInput {
  readonly id: string;
  /** Resolved `autoDismiss`. */
  readonly autoDismiss: boolean;
  /** Increases on every `add`; larger = newer. */
  readonly seq: number;
}

export type NoticeChange =
  | { readonly type: "added"; readonly notice: Notice }
  | { readonly type: "updated"; readonly notice: Notice }
  | { readonly type: "removed"; readonly notice: Notice; readonly reason: RemoveReason };

/** How many notices the bar holds before the oldest confirmation is dropped. */
export const MAX_BAR_NOTICES = 3;
/** Long enough to read two lines twice (the delay the old lib/auto-dismiss.ts used). */
export const NOTICE_AUTO_DISMISS_MS = 8000;

const DEFAULT_TIMERS: Timers = {
  set: (run, ms) => setTimeout(run, ms) as unknown as number,
  clear: (handle) => clearTimeout(handle),
};

export interface NoticeStoreOptions {
  readonly timers?: Timers;
  readonly maxBarNotices?: number;
  readonly autoDismissMs?: number;
}

/**
 * The notices currently shown, newest first. Changes are announced to
 * subscribers so a renderer can patch only what changed.
 */
export class NoticeStore {
  private items: Notice[] = [];
  private nextSeq = 1;
  private readonly timers: Timers;
  private readonly maxBar: number;
  private readonly dismissMs: number;
  private readonly expiryTimers = new Map<string, number>();
  private readonly held = new Set<string>();
  private readonly listeners = new Set<(change: NoticeChange) => void>();
  private disposed = false;

  constructor(options: NoticeStoreOptions = {}) {
    this.timers = options.timers ?? DEFAULT_TIMERS;
    this.maxBar = options.maxBarNotices ?? MAX_BAR_NOTICES;
    this.dismissMs = options.autoDismissMs ?? NOTICE_AUTO_DISMISS_MS;
    if (!Number.isInteger(this.maxBar) || this.maxBar < 1) throw new RangeError(`maxBarNotices must be ≥ 1, got ${this.maxBar}`);
    if (!Number.isFinite(this.dismissMs) || this.dismissMs <= 0) throw new RangeError(`autoDismissMs must be > 0, got ${this.dismissMs}`);
  }

  /** Every notice, newest first (suggestions included). */
  list(): readonly Notice[] {
    return this.items;
  }

  get(id: string): Notice | null {
    return this.items.find((n) => n.id === id) ?? null;
  }

  byKey(key: string): Notice | null {
    return this.items.find((n) => n.key === key) ?? null;
  }

  subscribe(listener: (change: NoticeChange) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  /** Shows a notice (newest first) and returns its id. */
  add(input: NoticeInput): string {
    if (input.key !== undefined) {
      const old = this.byKey(input.key);
      if (old) this.remove(old.id, "replaced");
    } else {
      // Unkeyed: an identical message is shown once, at the top (the old data-text rule).
      const same = this.items.find((n) => n.key === undefined && n.kind === input.kind && sameText(n.text, input.text));
      if (same) this.remove(same.id, "replaced");
    }
    const seq = this.nextSeq++;
    const notice: Notice = {
      ...input,
      id: `n${seq}`,
      seq,
      // Errors stay until the user has read them and closed them.
      autoDismiss: input.kind === "error" ? false : (input.autoDismiss ?? input.kind === "confirm"),
    };
    this.items = [notice, ...this.items];
    this.emit({ type: "added", notice });
    if (notice.autoDismiss) this.arm(notice.id);
    this.evict(notice.id);
    return notice.id;
  }

  /**
   * Changes the text (or tag) of a shown notice in place: position, buttons and
   * focus stay (progress updates). Returns false when it is gone.
   */
  update(
    idOrKey: string,
    patch: { readonly text?: NoticeText; readonly details?: NoticeText; readonly tag?: string },
  ): boolean {
    const current = this.get(idOrKey) ?? this.byKey(idOrKey);
    if (!current) return false;
    const next: Notice = { ...current, ...patch };
    this.items = this.items.map((n) => (n.id === current.id ? next : n));
    this.emit({ type: "updated", notice: next });
    return true;
  }

  /** Removes a notice; `onClose` runs only when `reason` is "user". Returns the removed notice. */
  remove(id: string, reason: RemoveReason = "program"): Notice | null {
    const notice = this.get(id);
    if (!notice) return null;
    this.disarm(id);
    this.held.delete(id);
    this.items = this.items.filter((n) => n.id !== id);
    this.emit({ type: "removed", notice, reason });
    if (reason === "user") notice.onClose?.();
    return notice;
  }

  /** `remove` by key; a no-op when nothing with that key is shown. */
  removeByKey(key: string, reason: RemoveReason = "program"): Notice | null {
    const notice = this.byKey(key);
    return notice ? this.remove(notice.id, reason) : null;
  }

  /** The user closed it (close button, "不要再提醒"). */
  close(id: string): Notice | null {
    return this.remove(id, "user");
  }

  /** Removes every notice for which `match` is true (e.g. the old role's errors after switching roles). */
  removeWhere(match: (notice: Notice) => boolean, reason: RemoveReason = "program"): number {
    const doomed = this.items.filter(match);
    for (const n of doomed) this.remove(n.id, reason);
    return doomed.length;
  }

  /**
   * The pointer entered the notice or focus moved into it: it is being read,
   * so it does not close by itself until `release`.
   */
  hold(id: string): void {
    if (!this.get(id)) return;
    this.held.add(id);
    this.disarm(id);
  }

  /** The reader let go: a full delay starts again from now. */
  release(id: string): void {
    const notice = this.get(id);
    if (!notice || !this.held.delete(id)) return;
    if (notice.autoDismiss) this.arm(id);
  }

  /** Stops every timer and forgets every notice (window closing, tests); later calls start no timer. */
  dispose(): void {
    this.disposed = true;
    for (const id of [...this.expiryTimers.keys()]) this.disarm(id);
    this.listeners.clear();
    this.held.clear();
    this.items = [];
  }

  private arm(id: string): void {
    this.disarm(id);
    if (this.disposed || this.held.has(id)) return;
    this.expiryTimers.set(
      id,
      this.timers.set(() => {
        this.expiryTimers.delete(id);
        this.remove(id, "expired");
      }, this.dismissMs),
    );
  }

  private disarm(id: string): void {
    const handle = this.expiryTimers.get(id);
    if (handle !== undefined) this.timers.clear(handle);
    this.expiryTimers.delete(id);
  }

  /**
   * Over the limit: drop the oldest confirmations that would close by themselves
   * anyway. Never errors, never the one just added, and never a confirmation
   * that waits for a decision (autoDismiss false: an update offer, "cannot keep
   * up", "reconnecting"): its owner would not show it again. The bar scrolls
   * when only those are left.
   */
  private evict(justAdded: string): void {
    for (;;) {
      const bar = this.items.filter((n) => n.kind !== "suggestion");
      if (bar.length <= this.maxBar) return;
      const oldest = [...bar].reverse().find((n) => n.kind === "confirm" && n.autoDismiss && n.id !== justAdded);
      if (!oldest) return;
      this.remove(oldest.id, "evicted");
    }
  }

  private emit(change: NoticeChange): void {
    for (const listener of [...this.listeners]) listener(change);
  }
}

// ---------------------------------------------------------------- what is shown

export interface NoticeContext {
  /** The page on screen ("transcript", "models", "settings"). */
  readonly page: string;
  /** A session is loading or running. */
  readonly running: boolean;
}

/**
 * The notices for the notice bar, newest first. Suggestions never appear here
 * (see `suggestionsFor`). `hideOnPages` applies to every kind (a download error
 * is shown in its own row on the models page, so the bar leaves it out there);
 * `hideWhileRunning` never hides an error: it may be why the subtitles stopped.
 */
export function barNotices(notices: readonly Notice[], ctx: NoticeContext): Notice[] {
  return notices.filter((n) => {
    if (n.kind === "suggestion") return false;
    if (n.hideOnPages?.includes(ctx.page)) return false;
    if (n.kind === "error") return true;
    return !(ctx.running && n.hideWhileRunning);
  });
}

/** Suggestions for one page's navigation dot and page card, newest first. */
export function suggestionsFor(notices: readonly Notice[], page: string): Notice[] {
  return notices.filter((n) => n.kind === "suggestion" && n.targetPage === page);
}

// ---------------------------------------------------------------- drawing

export interface NoticeView {
  readonly id: string;
  readonly kind: NoticeKind;
  /** role=alert for errors only; the bar itself is the polite live region. */
  readonly role: "alert" | null;
  readonly text: string;
  readonly details: string | null;
  /** Release notes: the collapsed section's label in the current language, and the blocks. */
  readonly notes: { readonly summary: string; readonly blocks: readonly NotesBlock[] } | null;
  readonly actions: readonly { readonly id: string; readonly label: string }[];
}

/** Everything the renderer needs, in the current language (call again after a language switch). */
export function noticeView(notice: Notice, tr: Translator = DEFAULT_TRANSLATOR): NoticeView {
  return {
    id: notice.id,
    kind: notice.kind,
    role: notice.kind === "error" ? "alert" : null,
    text: resolveText(notice.text, tr),
    details: notice.details ? resolveText(notice.details, tr) : null,
    notes: notice.notes?.length ? { summary: tr.t("update.showNotes"), blocks: notice.notes } : null,
    actions: (notice.actions ?? []).map((a) => ({ id: a.id, label: resolveText(a.label, tr) })),
  };
}

// ---------------------------------------------------------------- focus after removal

export type FocusAfterRemoval = { readonly kind: "notice"; readonly id: string } | { readonly kind: "heading" };

/**
 * Where keyboard focus goes when a notice that held it disappears: the notice
 * that took its place in the list (the next one down, else the one above), or
 * the page heading (h1 with tabindex=-1) when none is left. `shownBefore` is the
 * bar's order (ids) just before the removal. Callers use it only when focus was
 * inside the removed notice; otherwise focus stays where it is.
 */
export function focusAfterRemoval(shownBefore: readonly string[], removedId: string): FocusAfterRemoval {
  const at = shownBefore.indexOf(removedId);
  const rest = shownBefore.filter((id) => id !== removedId);
  if (!rest.length) return { kind: "heading" };
  if (at < 0) return { kind: "notice", id: rest[0]! };
  return { kind: "notice", id: rest[Math.min(at, rest.length - 1)]! };
}

// ---------------------------------------------------------------- engine log lines

/**
 * Engine log lines the user already hears about another way (a status code, a
 * download_progress error, or the engine shutting down). Anchored so a message
 * that merely contains one of these phrases is not swallowed.
 */
export const REPORTED_ENGINE_LOGS: readonly RegExp[] = [
  // download_progress carries the failure (and the models page / start panel show it).
  /^download of \S+ failed$/,
  /^download of \S+: protocol output closed$/,
  /^cannot report the (?:completion|failure) of \S+: protocol output closed$/,
  // The session's status event carries a remote_* code. Logged at warning level today (warnings never
  // reach the bar anyway); listed so raising it to error would not start a duplicate notice.
  /^cannot use the compute host: /,
  // The session's status event carries load_error / capture codes.
  /^loading session \d+ failed$/,
  /^starting (?:remote )?session \d+ failed$/,
  /^cannot start audio capture: /,
  /^audio capture failed \(/,
  /^pipeline failed$/,
  // The engine is exiting; the bridge status says so.
  /^session \d+: protocol output closed$/,
  // "<method>: protocol output closed" (engine/deferred.py), "metrics: protocol output closed".
  /^[\w.]+: protocol output closed$/,
  /^protocol output closed; shutting down$/,
];

export type EngineLogAction = "notify" | "diagnostics";

export interface EngineLogDecision {
  /** "notify": one localized sentence (`notice.engineError`) with the line under 詳細資料; "diagnostics": the recent log only. */
  readonly action: EngineLogAction;
  readonly reason: "reported" | "covered_by_guide" | "warning" | "info" | "unknown_error";
}

/**
 * What to do with an engine `log` event. Only unknown errors reach the notice
 * bar; warnings, known (already reported) errors and translation-server lines
 * the guide explains go to the diagnostics log only.
 */
export function classifyEngineLog(
  level: string,
  message: string,
  ctx: { readonly isTranslationServerLog: boolean; readonly guideShown: boolean },
): EngineLogDecision {
  if (level !== "error") return { action: "diagnostics", reason: level === "warning" ? "warning" : "info" };
  if (REPORTED_ENGINE_LOGS.some((re) => re.test(message))) return { action: "diagnostics", reason: "reported" };
  if (ctx.isTranslationServerLog && ctx.guideShown) return { action: "diagnostics", reason: "covered_by_guide" };
  return { action: "notify", reason: "unknown_error" };
}
