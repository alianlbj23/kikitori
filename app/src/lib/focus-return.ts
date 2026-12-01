/**
 * Giving keyboard focus back after something closes (v0.5 WP0; X-05, X-12, S7).
 *
 * Role: a dialog, panel or notice that closes takes focus with it; WebView2 then
 * puts focus on <body> and a keyboard user has to Tab from the top again. The
 * rule here: remember what had focus when the thing opened (the trigger); when
 * it closes, give focus back to the trigger if it can still take it, otherwise
 * to the first usable fallback (typically the page's h1, `tabindex="-1"`).
 * Only when focus was actually lost (on <body>, inside the closed thing, or on a
 * removed element): a user who already moved on keeps their place.
 */

/** The parts of an element this needs (an HTMLElement; tests pass a fake). */
export interface FocusTarget {
  readonly isConnected: boolean;
  focus(options?: FocusOptions): void;
  matches(selector: string): boolean;
  closest(selector: string): unknown;
  /** Absent in fakes; an element with no boxes (display: none somewhere above) cannot take focus. */
  getClientRects?(): { readonly length: number };
}

/** Whether `el` can take focus now (in the page, enabled, not hidden or inert). */
export function canTakeFocus(el: FocusTarget | null | undefined): el is FocusTarget {
  if (!el || !el.isConnected) return false;
  if (el.matches(":disabled")) return false;
  if (el.closest("[hidden], [inert]") !== null) return false;
  return el.getClientRects ? el.getClientRects().length > 0 : true;
}

/** The first candidate that can take focus. */
export function firstFocusable(candidates: readonly (FocusTarget | null | undefined)[]): FocusTarget | null {
  return candidates.find(canTakeFocus) ?? null;
}

/**
 * Focus has nowhere useful to be: nothing, <body>, an element no longer in the
 * page, or something inside `closed` (the dialog or notice that just went away).
 */
export function focusIsLost(
  active: { readonly isConnected: boolean } | null,
  body: unknown,
  closed?: { contains(other: unknown): boolean } | null,
): boolean {
  if (active === null || active === body || !active.isConnected) return true;
  return closed ? closed.contains(active) : false;
}

export interface FocusReturn {
  /** The trigger remembered when the thing opened. */
  readonly trigger: FocusTarget | null;
  /**
   * Gives focus back (trigger first, then `fallbacks()` in order) if focus was
   * lost; returns the element that got it, or null when nothing was done.
   */
  restore(closed?: { contains(other: unknown): boolean } | null): FocusTarget | null;
}

/**
 * Call when something opens. `fallbacks` is read at restore time, so it can
 * name elements that only exist later (a re-rendered row, the new page's h1).
 */
export function rememberFocus(
  doc: { readonly activeElement: unknown; readonly body: unknown },
  fallbacks: () => readonly (FocusTarget | null | undefined)[] = () => [],
): FocusReturn {
  const active = doc.activeElement;
  const trigger = active && active !== doc.body ? (active as FocusTarget) : null;
  return {
    trigger,
    restore(closed) {
      const now = doc.activeElement as { readonly isConnected: boolean } | null;
      if (!focusIsLost(now, doc.body, closed)) return null;
      const target = firstFocusable([trigger, ...fallbacks()]);
      target?.focus();
      return target;
    },
  };
}

/**
 * Keeping Tab inside a modal dialog (GUIDELINES「對話框鎖焦點」, X-05): where
 * Tab (or Shift+Tab) should go from `active` among the dialog's focusable
 * `items`, wrapping at both ends; null when the browser's own move stays inside.
 */
export function wrapTabTarget<T>(items: readonly T[], active: T | null, backwards: boolean): T | null {
  if (items.length === 0) return null;
  const first = items[0] ?? null;
  const last = items[items.length - 1] ?? null;
  const i = active === null ? -1 : items.indexOf(active);
  if (i === -1) return backwards ? last : first;
  if (!backwards && i === items.length - 1) return first;
  if (backwards && i === 0) return last;
  return null;
}
