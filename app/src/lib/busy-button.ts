/**
 * "Working on it" state for a button (v0.5 WP0; GUIDELINES 一：送出中的按鈕).
 *
 * Role: one behaviour for every button that starts something slow (start/stop,
 * re-detect, apply a recommendation, pair...):
 * - `aria-disabled="true"` + `aria-busy="true"` instead of `disabled`, so the
 *   button keeps keyboard focus (a disabled button drops focus to <body>, X-01);
 *   click handlers check `isAriaDisabled` and ignore the press;
 * - the button keeps its width (min-width fixed at the width it had), so an
 *   optional busy label such as 「啟動中…」 does not make the layout jump;
 * - the spinner appears only after `BUSY_SPINNER_DELAY_MS` (fast answers never
 *   flash one) and, once shown, stays at least `BUSY_SPINNER_MIN_MS`.
 * The spinner itself is CSS: `[data-spinner]::after` in main.css.
 */

import type { Timers } from "./session-end";

/** Answers faster than this never show a spinner (Vercel guidelines: 150–300 ms). */
export const BUSY_SPINNER_DELAY_MS = 200;
/** A spinner that appeared stays at least this long, so it does not flash (300–500 ms). */
export const BUSY_SPINNER_MIN_MS = 400;

/** The parts of a button this uses (an HTMLButtonElement; tests pass a fake). */
export interface BusyTarget {
  getAttribute(name: string): string | null;
  setAttribute(name: string, value: string): void;
  removeAttribute(name: string): void;
  textContent: string | null;
  readonly style: { minWidth: string };
  getBoundingClientRect(): { readonly width: number };
}

export interface BusyButton {
  /** Marks the button busy; `label` replaces its text until `stop` (keep the text when omitted). */
  start(label?: string): void;
  /** Ends the busy state (after the spinner's minimum time, when it is showing). */
  stop(): void;
  /** True from `start` until the button is back to normal (including the spinner's minimum time). */
  readonly busy: boolean;
}

/** The button says it cannot be used now (busy or explicitly unavailable). */
export function isAriaDisabled(target: Pick<BusyTarget, "getAttribute">): boolean {
  return target.getAttribute("aria-disabled") === "true";
}

const DEFAULT_TIMERS: Timers = {
  set: (run, ms) => setTimeout(run, ms) as unknown as number,
  clear: (handle) => clearTimeout(handle),
};

export interface BusyButtonOptions {
  readonly timers?: Timers;
  readonly now?: () => number;
  /**
   * Runs when the button is back to normal (after the spinner's minimum time). A
   * render that decides `aria-disabled` itself (e.g. 開始 while the engine is not
   * ready) re-runs here: the "true" busy wrote cannot be told apart from its own.
   */
  readonly onIdle?: () => void;
}

/**
 * Controls the busy state of one button. Create it once per button and keep it;
 * `start`/`stop` may be called any number of times.
 */
export function busyButton(button: BusyTarget, options: BusyButtonOptions = {}): BusyButton {
  const timers = options.timers ?? DEFAULT_TIMERS;
  const now = options.now ?? Date.now;
  let busy = false;
  let spinnerTimer: number | null = null;
  let finishTimer: number | null = null;
  let shownAt: number | null = null;
  // What start() changed, so stop() puts back exactly that.
  let savedText: string | null = null;
  let busyLabel: string | null = null;
  let savedMinWidth = "";
  let savedAriaDisabled: string | null = null;

  const clearTimer = (handle: number | null): null => {
    if (handle !== null) timers.clear(handle);
    return null;
  };

  const finish = (): void => {
    finishTimer = null;
    spinnerTimer = clearTimer(spinnerTimer);
    shownAt = null;
    busy = false;
    button.removeAttribute("data-spinner");
    button.removeAttribute("aria-busy");
    // Undo only the "true" busy wrote; a render that wrote another value meanwhile wins (and one that
    // wrote "true" too re-renders in onIdle).
    if (button.getAttribute("aria-disabled") === "true") {
      if (savedAriaDisabled === null) button.removeAttribute("aria-disabled");
      else button.setAttribute("aria-disabled", savedAriaDisabled);
    }
    // Someone else may have rewritten the text meanwhile (a render); theirs wins.
    if (busyLabel !== null && button.textContent === busyLabel && savedText !== null) button.textContent = savedText;
    savedText = null;
    busyLabel = null;
    button.style.minWidth = savedMinWidth;
    options.onIdle?.();
  };

  return {
    get busy() {
      return busy;
    },
    start(label?: string): void {
      if (busy) {
        // Started again while finishing: stay busy, keep the spinner that is showing.
        finishTimer = clearTimer(finishTimer);
        if (label !== undefined && label !== busyLabel) {
          if (savedText === null) savedText = button.textContent;
          busyLabel = label;
          button.textContent = label;
        }
        return;
      }
      busy = true;
      savedAriaDisabled = button.getAttribute("aria-disabled");
      savedMinWidth = button.style.minWidth;
      const width = button.getBoundingClientRect().width;
      // Hidden buttons measure 0: fixing that would make them collapse when shown.
      if (width > 0) button.style.minWidth = `${Math.ceil(width)}px`;
      button.setAttribute("aria-disabled", "true");
      button.setAttribute("aria-busy", "true");
      if (label !== undefined) {
        savedText = button.textContent;
        busyLabel = label;
        button.textContent = label;
      }
      spinnerTimer = timers.set(() => {
        spinnerTimer = null;
        shownAt = now();
        button.setAttribute("data-spinner", "");
      }, BUSY_SPINNER_DELAY_MS);
    },
    stop(): void {
      if (!busy || finishTimer !== null) return;
      if (shownAt === null) {
        finish();
        return;
      }
      const left = BUSY_SPINNER_MIN_MS - (now() - shownAt);
      if (left <= 0) finish();
      else finishTimer = timers.set(finish, left);
    },
  };
}
