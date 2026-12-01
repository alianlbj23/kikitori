/**
 * Small decisions of the subtitle page's log (v0.5 WP1d).
 *
 * Role: pure rules `main.ts` renders: whether the log follows new lines or
 * counts them for 「↓ 有 N 句新字幕」 while the user reads further up (T8),
 * whether each row needs its language tag (T20), and which side the export
 * panel opens to so it stays inside the content area (T13).
 */

import type { SubtitleLine } from "./subtitles";

/** Within this many pixels of the bottom the log counts as "at the newest line" and follows. */
export const FOLLOW_SLACK_PX = 80;

export function nearBottom(m: { scrollTop: number; scrollHeight: number; clientHeight: number }): boolean {
  return m.scrollHeight - m.scrollTop - m.clientHeight < FOLLOW_SLACK_PX;
}

/**
 * New rows while the user reads older ones. At the bottom the log follows
 * and nothing is counted; scrolled up, each new utterance adds one until the
 * user returns to the bottom (scrolling or 「↓ 有 N 句新字幕」).
 */
export class NewLinesTracker {
  private seen = new Set<number>();
  private unseenIds = new Set<number>();

  /** Rows not seen yet because the user was reading further up. */
  get unseen(): number {
    return this.unseenIds.size;
  }

  /**
   * The log was drawn with these utterances. `following`: the user was at the
   * bottom before the draw, so the new rows are seen as they arrive.
   */
  update(ids: readonly number[], following: boolean): void {
    const current = new Set(ids);
    for (const id of ids) {
      if (!this.seen.has(id) && !following) this.unseenIds.add(id);
    }
    // Rows that left the log (trimmed, cleared) cannot be waiting any more.
    for (const id of this.unseenIds) if (!current.has(id)) this.unseenIds.delete(id);
    this.seen = current;
    if (following) this.unseenIds.clear();
  }

  /** The user is at the bottom again. */
  caughtUp(): void {
    this.unseenIds.clear();
  }
}

/**
 * Each row's 「日」 tag only tells rows apart when the log has more than one
 * source language (interpret mode, auto-detect); with one it is noise (T20).
 */
export function showsLanguageTags(lines: readonly Pick<SubtitleLine, "sourceLanguage">[]): boolean {
  const first = lines[0]?.sourceLanguage;
  return lines.some((l) => l.sourceLanguage !== first);
}

/**
 * The export panel hangs from its button: right-aligned (growing left) unless
 * that would cross the content area's left edge, as the button moves left
 * when the tools wrap in a narrow window (T13/X-11).
 */
export function panelAlign(
  anchor: { left: number; right: number },
  panelWidth: number,
  bounds: { left: number; right: number },
): "end" | "start" {
  if (anchor.right - panelWidth >= bounds.left) return "end";
  return anchor.left + panelWidth <= bounds.right ? "start" : "end";
}
