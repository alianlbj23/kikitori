import { describe, expect, it } from "vitest";

import { NewLinesTracker, nearBottom, panelAlign, showsLanguageTags } from "./transcript-view";

describe("nearBottom", () => {
  it("counts the last 80 px as the bottom", () => {
    expect(nearBottom({ scrollTop: 930, scrollHeight: 1500, clientHeight: 500 })).toBe(true);
    expect(nearBottom({ scrollTop: 900, scrollHeight: 1500, clientHeight: 500 })).toBe(false);
  });
});

describe("NewLinesTracker (T8)", () => {
  it("counts nothing while the log follows the newest line", () => {
    const tracker = new NewLinesTracker();
    tracker.update([1, 2], true);
    tracker.update([1, 2, 3], true);
    expect(tracker.unseen).toBe(0);
  });

  it("counts each new utterance once while the user reads further up", () => {
    const tracker = new NewLinesTracker();
    tracker.update([1, 2], true);
    tracker.update([1, 2, 3], false);
    // The same utterance updated again (partial → final) is not a new line.
    tracker.update([1, 2, 3], false);
    tracker.update([1, 2, 3, 4], false);
    expect(tracker.unseen).toBe(2);
  });

  it("forgets the count when the user is back at the bottom", () => {
    const tracker = new NewLinesTracker();
    tracker.update([1], true);
    tracker.update([1, 2], false);
    tracker.caughtUp();
    expect(tracker.unseen).toBe(0);
    tracker.update([1, 2, 3], false);
    expect(tracker.unseen).toBe(1);
  });

  it("drops lines that left the log (trimmed or cleared)", () => {
    const tracker = new NewLinesTracker();
    tracker.update([1], true);
    tracker.update([1, 2, 3], false);
    tracker.update([], false);
    expect(tracker.unseen).toBe(0);
  });
});

describe("showsLanguageTags (T20)", () => {
  it("hides the per-row tag when every line has the same source language", () => {
    expect(showsLanguageTags([])).toBe(false);
    expect(showsLanguageTags([{ sourceLanguage: "ja" }, { sourceLanguage: "ja" }])).toBe(false);
  });

  it("shows it when the log mixes languages (interpret mode, auto-detect)", () => {
    expect(showsLanguageTags([{ sourceLanguage: "ja" }, { sourceLanguage: "zh-TW" }])).toBe(true);
  });
});

describe("panelAlign (T13)", () => {
  const bounds = { left: 268, right: 1120 };

  it("hangs right-aligned from the button when it fits", () => {
    expect(panelAlign({ left: 900, right: 980 }, 320, bounds)).toBe("end");
  });

  it("opens to the right when right-aligned would cross the content's left edge", () => {
    expect(panelAlign({ left: 300, right: 380 }, 320, bounds)).toBe("start");
  });

  it("stays right-aligned when neither side fits (CSS caps the width)", () => {
    expect(panelAlign({ left: 300, right: 380 }, 900, bounds)).toBe("end");
  });
});
