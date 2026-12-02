/**
 * The global keyboard shortcuts as the subtitle page describes them (T6).
 *
 * Role: pure wording behind the one-line shortcut note and its「全部快速鍵」
 * list. The keys come from Rust (`OverlaySnapshot.shortcuts`), written in the
 * plugin's accelerator syntax ("CommandOrControl+Alt+K" on Windows and Linux,
 * "Control+Alt+K" on macOS, where ⌃⌥ replaced ⌘⌥ — WP5); this module shows them
 * the way each platform writes them (Ctrl+Alt+K, ⌃⌥K) and folds the problems
 * (taken by another program, or all turned off) into a single line. Until Rust
 * has applied the setting (`shortcuts_pending`, the first seconds after launch)
 * nothing is registered, and that is not reported as a problem.
 */

import { joinList, t, type StringKey } from "./i18n";
import type { OverlaySnapshot, ShortcutAction } from "./types";

export type Platform = "mac" | "windows" | "linux";

/** The platform from the WebView's user agent (WebView2 on Windows, WKWebView on macOS, WebKitGTK on Linux). */
export function platformOf(userAgent: string): Platform {
  if (/Mac OS X|Macintosh/.test(userAgent)) return "mac";
  if (/Windows/.test(userAgent)) return "windows";
  return "linux";
}

/** macOS writes modifiers as symbols, in this order, with no separator (⌃⌥⇧⌘K). */
const MAC_SYMBOLS: Readonly<Record<string, string>> = {
  Control: "⌃",
  Ctrl: "⌃",
  Alt: "⌥",
  Option: "⌥",
  Shift: "⇧",
  Command: "⌘",
  Cmd: "⌘",
  Super: "⌘",
  CommandOrControl: "⌘",
  CmdOrCtrl: "⌘",
};
const MAC_ORDER = ["⌃", "⌥", "⇧", "⌘"];

const PC_NAMES: Readonly<Record<string, string>> = {
  Control: "Ctrl",
  Ctrl: "Ctrl",
  CommandOrControl: "Ctrl",
  CmdOrCtrl: "Ctrl",
  Alt: "Alt",
  Option: "Alt",
  Shift: "Shift",
  Super: "Win",
};

/** "CommandOrControl+Alt+K" → "Ctrl+Alt+K" (Windows, Linux); "Control+Alt+K" → "⌃⌥K" (macOS). */
export function formatKeys(keys: string, platform: Platform): string {
  const parts = keys.split("+").filter((p) => p !== "");
  const key = parts.pop() ?? "";
  if (platform === "mac") {
    const symbols = parts.map((p) => MAC_SYMBOLS[p] ?? p);
    symbols.sort((a, b) => rank(a) - rank(b));
    return `${symbols.join("")}${key}`;
  }
  return [...parts.map((p) => PC_NAMES[p] ?? p), key].join("+");
}

function rank(symbol: string): number {
  const i = MAC_ORDER.indexOf(symbol);
  return i < 0 ? MAC_ORDER.length : i;
}

/** Each shortcut's sentence in the full list, and its short action name in the "taken" line. */
const SHORTCUT_TEXT: Readonly<Record<ShortcutAction, { sentence: StringKey; actionName: StringKey }>> = {
  click_through: { sentence: "transcript.shortcutOn", actionName: "transcript.clickThrough" },
  toggle_translation: { sentence: "transcript.shortcutTranslation", actionName: "shortcut.toggleTranslation" },
  clear_subtitles: { sentence: "transcript.shortcutClearWindow", actionName: "shortcut.clearWindow" },
  say_again: { sentence: "transcript.shortcutSayAgain", actionName: "shortcut.sayAgain" },
  pause_subtitles: { sentence: "transcript.shortcutPause", actionName: "shortcut.pauseSubtitles" },
  show_history: { sentence: "transcript.shortcutHistory", actionName: "shortcut.showHistory" },
};

export interface ShortcutNoteView {
  /** The one line always shown: the click-through keys and how many more there are. */
  readonly summary: string;
  /** Every shortcut, one sentence each (inside the collapsed list). */
  readonly items: readonly string[];
  /** Everything that does not work, in one line; null when all do. */
  readonly problem: string | null;
}

type ShortcutSource = Pick<OverlaySnapshot, "shortcut" | "shortcut_registered" | "shortcuts"> & {
  /** WP5's switch for all global shortcuts; older Rust builds have none (on). */
  readonly shortcuts_enabled?: boolean;
  /** Rust has not applied the setting yet, so nothing is registered; older builds have none. */
  readonly shortcuts_pending?: boolean;
};

/** The note under the subtitle page's heading (T6), or null before the subtitle window answered. */
export function shortcutNoteView(o: ShortcutSource | null, platform: Platform): ShortcutNoteView | null {
  if (!o) return null;
  // Older Rust builds list only the click-through shortcut, outside `shortcuts`.
  const list = o.shortcuts.some((s) => s.action === "click_through")
    ? o.shortcuts
    : [{ action: "click_through" as const, keys: o.shortcut, registered: o.shortcut_registered }, ...o.shortcuts];
  const enabled = o.shortcuts_enabled !== false;
  const clickThrough = list.find((s) => s.action === "click_through") ?? list[0];
  if (!clickThrough) return null;
  const items = list.map((s) => t(SHORTCUT_TEXT[s.action].sentence, { keys: formatKeys(s.keys, platform) }));
  const summary = t("transcript.shortcutSummary", {
    keys: formatKeys(clickThrough.keys, platform),
    count: list.length - 1,
  });
  let problem: string | null = null;
  if (!enabled) problem = t("transcript.shortcutsOff");
  // The first seconds after launch: not registered yet is not "taken by another program".
  else if (o.shortcuts_pending !== true) {
    const taken = list.filter((s) => !s.registered);
    if (taken.length) {
      const names = taken.map((s) =>
        t("transcript.shortcutTakenItem", {
          keys: formatKeys(s.keys, platform),
          action: t(SHORTCUT_TEXT[s.action].actionName),
        }),
      );
      problem = t("transcript.shortcutsTaken", { list: joinList(names) });
    }
  }
  return { summary, items, problem };
}
