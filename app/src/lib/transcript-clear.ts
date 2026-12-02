/**
 * 「清除整份紀錄」 with 「復原」 (T3).
 *
 * Role: pure, timer-injected rules behind clearing the transcript. Clearing
 * empties both the visible log and the export log (what is cleared is not
 * exported later), so it can be undone for `CLEAR_UNDO_MS`: the transcript
 * area says 「已清除 N 句［復原］」. Undoing while subtitles keep coming merges
 * the cleared lines with the ones that arrived since. The end-of-session
 * auto-save (lib/session-end.ts) must not lock in the emptied log while the
 * clear can still be undone, so a save asked for in that window waits for the
 * user's decision (undo saves the restored log, the window running out saves
 * what is left).
 */

import type { Timers } from "./session-end";
import type { SubtitleState } from "./subtitles";

/** How long 「復原」 stays offered after a clear. */
export const CLEAR_UNDO_MS = 10_000;

/** The logs as they were just before 「清除整份紀錄」. */
export interface ClearedLogs {
  readonly subtitles: SubtitleState;
  readonly exportLog: SubtitleState;
}

/**
 * `before` (cleared) and `after` (arrived since) as one log of the same
 * session: every utterance once, the newer copy winning, in utterance order,
 * the newest `maxLines` kept. When `after` already has lines of another
 * session (a new one started), it is returned as it is; an empty `after`
 * simply gives `before` back.
 */
export function mergeLogs(before: SubtitleState, after: SubtitleState, maxLines: number): SubtitleState {
  if (after.lines.length > 0 && before.sessionId !== after.sessionId) return after;
  const byId = new Map(before.lines.map((l) => [l.utteranceId, l] as const));
  for (const line of after.lines) byId.set(line.utteranceId, line);
  const lines = [...byId.values()].sort((a, b) => a.utteranceId - b.utteranceId);
  return {
    sessionId: before.sessionId ?? after.sessionId,
    lines: lines.length > maxLines ? lines.slice(lines.length - maxLines) : lines,
    lastFinalId: Math.max(before.lastFinalId, after.lastFinalId),
  };
}

/** Lines the clear removed, for 「已清除 N 句」: the whole session's, not only the ones on screen. */
export function clearedCount(logs: ClearedLogs): number {
  return Math.max(logs.exportLog.lines.length, logs.subtitles.lines.length);
}

/**
 * The one pending undo. `start` begins the window (replacing an earlier one),
 * `undo` takes the cleared logs back, `keepClear` ends the window early and
 * keeps the clear (a new session starts). A save deferred with `deferSave` runs
 * when the window ends either way — after `undo`, once the caller has put the
 * restored logs back (`runDeferredSave`).
 */
export class ClearUndo {
  private cleared: ClearedLogs | null = null;
  private count = 0;
  private timer: number | null = null;
  private deferred: (() => void) | null = null;

  constructor(
    private readonly timers: Timers,
    private readonly onChange: () => void,
    private readonly ms: number = CLEAR_UNDO_MS,
  ) {}

  /** 「復原」 is offered. */
  get pending(): boolean {
    return this.cleared !== null;
  }

  /** An end-of-session save waits for the decision (closing the window must let it run first). */
  get waitingSave(): boolean {
    return this.deferred !== null;
  }

  /** How many lines 「已清除 N 句」 names (0 when nothing is pending). */
  get clearedLines(): number {
    return this.cleared ? this.count : 0;
  }

  /** The logs were just cleared: offer to undo for the next `ms`. */
  start(logs: ClearedLogs): void {
    // A second clear in the window: undo brings back what the first one removed as well.
    const previous = this.cleared;
    const earlier = previous
      ? {
          subtitles: mergeLogs(previous.subtitles, logs.subtitles, Number.MAX_SAFE_INTEGER),
          exportLog: mergeLogs(previous.exportLog, logs.exportLog, Number.MAX_SAFE_INTEGER),
        }
      : logs;
    this.stopTimer();
    this.cleared = earlier;
    this.count = clearedCount(earlier);
    this.timer = this.timers.set(() => {
      this.timer = null;
      this.finish();
    }, this.ms);
    this.onChange();
  }

  /** 「復原」: the cleared logs (to merge with what came since), or null when the window is over. */
  undo(): ClearedLogs | null {
    const logs = this.cleared;
    if (!logs) return null;
    this.stopTimer();
    this.cleared = null;
    this.count = 0;
    this.onChange();
    return logs;
  }

  /** Ends the window now and keeps the clear (a new session is starting); a waiting save runs. */
  keepClear(): void {
    if (!this.cleared) return;
    this.stopTimer();
    this.finish();
  }

  /**
   * The end-of-session auto-save asks to run. While the clear can be undone it
   * waits (returns true); otherwise the caller saves now (false).
   */
  deferSave(save: () => void): boolean {
    if (!this.cleared) return false;
    this.deferred = save;
    return true;
  }

  /** Runs a save that waited for the decision (after `undo` has put the logs back). */
  runDeferredSave(): void {
    const save = this.deferred;
    this.deferred = null;
    save?.();
  }

  private finish(): void {
    this.cleared = null;
    this.count = 0;
    this.onChange();
    this.runDeferredSave();
  }

  private stopTimer(): void {
    if (this.timer !== null) {
      this.timers.clear(this.timer);
      this.timer = null;
    }
  }
}
