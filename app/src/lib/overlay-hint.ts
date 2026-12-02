/**
 * The subtitle window's placement hint (T18).
 *
 * Role: pure rule for the overlay (overlay.ts) — whether the empty window shows
 * its hint, and which one. The hint helps place an empty window; with
 * subtitles it would only cover them. With click-through on it used to be
 * hidden too, so a window opened while click-through was on showed nothing at
 * all: the user could not tell it was open. Now, for the first
 * `OPENED_HINT_MS` after the window appears, it says where it is and that
 * click-through is on, then gets out of the way of the video.
 */

/** How long the hint stays when the window is opened with click-through on. */
export const OPENED_HINT_MS = 3000;

/** `place`: drag/resize hint; `click_through`: where the window is and how to move it; `none`: hidden. */
export type OverlayHint = "none" | "place" | "click_through";

export interface OverlayHintInput {
  /** Lines on screen or waiting (any subtitle hides the hint). */
  readonly hasLines: boolean;
  readonly clickThrough: boolean;
  /** When the window last became visible (ms); null when not known to be visible. */
  readonly shownAt: number | null;
  readonly now: number;
}

/** Which hint the empty overlay shows. */
export function overlayHint(input: OverlayHintInput): OverlayHint {
  if (input.hasLines) return "none";
  if (!input.clickThrough) return "place";
  const opened = input.shownAt !== null && input.now - input.shownAt < OPENED_HINT_MS;
  return opened ? "click_through" : "none";
}

/** When `overlayHint` may change by itself (the opening hint ends); null when it will not. */
export function overlayHintEndsAt(input: OverlayHintInput): number | null {
  return overlayHint(input) === "click_through" && input.shownAt !== null ? input.shownAt + OPENED_HINT_MS : null;
}
