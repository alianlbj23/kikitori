import { describe, expect, it } from "vitest";

import { startsLine } from "./line-start";

describe("startsLine", () => {
  it("is true for an item at the container's start (wrapped onto a new line)", () => {
    expect(startsLine(268, 268)).toBe(true);
    // Scaled layouts round to fractions of a pixel.
    expect(startsLine(269.5, 268)).toBe(true);
  });

  it("is false for an item after others on its line", () => {
    expect(startsLine(700, 268)).toBe(false);
    // The smallest real offset: the 16 px gap after a preceding item.
    expect(startsLine(284, 268)).toBe(false);
  });
});
