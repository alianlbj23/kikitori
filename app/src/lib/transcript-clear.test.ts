import { describe, expect, it, vi } from "vitest";

import { applySubtitle, emptySubtitles, type SubtitleState } from "./subtitles";
import { CLEAR_UNDO_MS, ClearUndo, clearedCount, mergeLogs } from "./transcript-clear";
import type { SubtitleEvent } from "./types";

function ev(id: number, session = 1, final = true, text = `line ${id}`): SubtitleEvent {
  return {
    session_id: session,
    utterance_id: id,
    original: text,
    translation: `tr ${id}`,
    source_language: "ja",
    target_language: "zh-TW",
    is_final: final,
    start_sample: id * 16000,
    end_sample: id * 16000 + 8000,
    stable_chars: null,
    translation_stable_chars: null,
    speaker: null,
    voice: null,
    ruby: null,
  } as SubtitleEvent;
}

function log(ids: number[], session = 1): SubtitleState {
  return ids.reduce((s, id) => applySubtitle(s, ev(id, session), 1000), emptySubtitles(session));
}

class FakeTimers {
  private next = 1;
  readonly pending = new Map<number, () => void>();
  set = (run: () => void): number => {
    const id = this.next++;
    this.pending.set(id, run);
    return id;
  };
  clear = (id: number): void => {
    this.pending.delete(id);
  };
  fireAll(): void {
    for (const [id, run] of [...this.pending]) {
      this.pending.delete(id);
      run();
    }
  }
}

describe("mergeLogs", () => {
  it("puts the cleared lines back before the ones that came since, once each", () => {
    const merged = mergeLogs(log([1, 2, 3]), log([4, 5]), 300);
    expect(merged.lines.map((l) => l.utteranceId)).toEqual([1, 2, 3, 4, 5]);
    expect(merged.lastFinalId).toBe(5);
    expect(merged.sessionId).toBe(1);
  });

  it("keeps the newer copy of an utterance that is in both (a partial finished after the clear)", () => {
    const before = applySubtitle(log([1]), ev(2, 1, false, "partial"), 300);
    const after = applySubtitle(emptySubtitles(1), ev(2, 1, true, "final"), 300);
    const merged = mergeLogs(before, after, 300);
    expect(merged.lines.map((l) => [l.utteranceId, l.original, l.isFinal])).toEqual([
      [1, "line 1", true],
      [2, "final", true],
    ]);
  });

  it("keeps only the newest lines the log holds", () => {
    expect(mergeLogs(log([1, 2, 3]), log([4]), 2).lines.map((l) => l.utteranceId)).toEqual([3, 4]);
  });

  it("does not mix in a new session", () => {
    const next = log([1], 2);
    expect(mergeLogs(log([1, 2]), next, 300)).toBe(next);
  });
});

describe("clearedCount", () => {
  it("counts the whole session (the export log), not only the lines on screen", () => {
    expect(clearedCount({ subtitles: log([299, 300]), exportLog: log(Array.from({ length: 300 }, (_, i) => i + 1)) })).toBe(300);
  });
});

describe("ClearUndo", () => {
  function make() {
    const timers = new FakeTimers();
    const onChange = vi.fn();
    const undo = new ClearUndo(timers, onChange);
    return { timers, onChange, undo };
  }
  const logs = { subtitles: log([1, 2]), exportLog: log([1, 2]) };

  it("offers the undo for a while, then forgets it (T3)", () => {
    const { timers, onChange, undo } = make();
    undo.start(logs);
    expect(undo.pending).toBe(true);
    expect(undo.clearedLines).toBe(2);
    expect(onChange).toHaveBeenCalledTimes(1);
    timers.fireAll();
    expect(undo.pending).toBe(false);
    expect(undo.clearedLines).toBe(0);
    expect(undo.undo()).toBeNull();
  });

  it("hands the cleared logs back once", () => {
    const { timers, undo } = make();
    undo.start(logs);
    expect(undo.undo()).toBe(logs);
    expect(undo.undo()).toBeNull();
    expect(timers.pending.size).toBe(0);
  });

  it("brings back both clears when the log is cleared twice in the window", () => {
    const { undo } = make();
    undo.start(logs);
    undo.start({ subtitles: log([3]), exportLog: log([3]) });
    expect(undo.clearedLines).toBe(3);
    expect(undo.undo()?.exportLog.lines.map((l) => l.utteranceId)).toEqual([1, 2, 3]);
  });

  it("holds the end-of-session auto-save until the user decides, then saves the restored log", () => {
    const { undo } = make();
    const save = vi.fn();
    undo.start(logs);
    expect(undo.deferSave(save)).toBe(true);
    expect(save).not.toHaveBeenCalled();
    undo.undo();
    // The caller puts the logs back first, then lets the save run.
    expect(save).not.toHaveBeenCalled();
    undo.runDeferredSave();
    expect(save).toHaveBeenCalledTimes(1);
  });

  it("saves what is left once the window runs out", () => {
    const { timers, undo } = make();
    const save = vi.fn();
    undo.start(logs);
    undo.deferSave(save);
    timers.fireAll();
    expect(save).toHaveBeenCalledTimes(1);
  });

  it("does not hold a save when nothing can be undone", () => {
    const { undo } = make();
    expect(undo.deferSave(vi.fn())).toBe(false);
  });

  it("keeps the clear and runs a waiting save when a new session starts", () => {
    const { timers, undo } = make();
    const save = vi.fn();
    undo.start(logs);
    undo.deferSave(save);
    undo.keepClear();
    expect(undo.pending).toBe(false);
    expect(save).toHaveBeenCalledTimes(1);
    expect(timers.pending.size).toBe(0);
  });

  it("says when a save is waiting, so closing the window can let it run first (item 4)", () => {
    const { undo } = make();
    const seen: boolean[] = [];
    undo.start(logs);
    expect(undo.waitingSave).toBe(false);
    undo.deferSave(() => seen.push(undo.waitingSave));
    expect(undo.waitingSave).toBe(true);
    undo.keepClear();
    // Inside the save it no longer counts as waiting.
    expect(seen).toEqual([false]);
    expect(undo.waitingSave).toBe(false);
  });

  it("waits ten seconds by default", () => {
    expect(CLEAR_UNDO_MS).toBe(10_000);
  });
});
