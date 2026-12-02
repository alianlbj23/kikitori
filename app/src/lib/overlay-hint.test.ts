import { describe, expect, it } from "vitest";

import { OPENED_HINT_MS, overlayHint, overlayHintEndsAt } from "./overlay-hint";

const base = { hasLines: false, clickThrough: false, shownAt: 1000, now: 1500 };

describe("overlayHint", () => {
  it("shows the placement hint in an empty window that can be moved", () => {
    expect(overlayHint(base)).toBe("place");
    expect(overlayHint({ ...base, shownAt: null, now: 99_999 })).toBe("place");
    expect(overlayHintEndsAt(base)).toBeNull();
  });

  it("never covers subtitles", () => {
    expect(overlayHint({ ...base, hasLines: true })).toBe("none");
    expect(overlayHint({ ...base, hasLines: true, clickThrough: true })).toBe("none");
  });

  it("with click-through on, says so for the first seconds after the window opens (T18)", () => {
    const opened = { ...base, clickThrough: true };
    expect(overlayHint(opened)).toBe("click_through");
    expect(overlayHintEndsAt(opened)).toBe(1000 + OPENED_HINT_MS);
    expect(overlayHint({ ...opened, now: 1000 + OPENED_HINT_MS - 1 })).toBe("click_through");
    expect(overlayHint({ ...opened, now: 1000 + OPENED_HINT_MS })).toBe("none");
    expect(overlayHintEndsAt({ ...opened, now: 1000 + OPENED_HINT_MS })).toBeNull();
  });

  it("stays hidden with click-through on when the opening is not known", () => {
    expect(overlayHint({ ...base, clickThrough: true, shownAt: null })).toBe("none");
    expect(overlayHintEndsAt({ ...base, clickThrough: true, shownAt: null })).toBeNull();
  });
});
