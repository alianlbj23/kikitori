import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { BUSY_SPINNER_DELAY_MS, BUSY_SPINNER_MIN_MS, busyButton, isAriaDisabled, type BusyTarget } from "./busy-button";

/** A button with attributes, text, inline min-width and a measured width. */
function fakeButton(text = "開始", width = 120.4): BusyTarget & { attrs: Map<string, string> } {
  const attrs = new Map<string, string>();
  return {
    attrs,
    textContent: text,
    style: { minWidth: "" },
    getAttribute: (name) => attrs.get(name) ?? null,
    setAttribute: (name, value) => void attrs.set(name, value),
    removeAttribute: (name) => void attrs.delete(name),
    getBoundingClientRect: () => ({ width }),
  };
}

describe("busyButton", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("keeps focus-friendly attributes instead of disabling, and keeps the width", () => {
    const b = fakeButton();
    const busy = busyButton(b);
    busy.start();
    expect(b.getAttribute("aria-disabled")).toBe("true");
    expect(b.getAttribute("aria-busy")).toBe("true");
    expect(isAriaDisabled(b)).toBe(true);
    expect(b.style.minWidth).toBe("121px");
    expect(b.textContent).toBe("開始");
    expect(busy.busy).toBe(true);
  });

  it("shows no spinner for a fast answer", () => {
    const b = fakeButton();
    const busy = busyButton(b);
    busy.start();
    vi.advanceTimersByTime(BUSY_SPINNER_DELAY_MS - 1);
    busy.stop();
    vi.advanceTimersByTime(1000);
    expect(b.attrs.has("data-spinner")).toBe(false);
    expect(b.attrs.size).toBe(0);
    expect(b.style.minWidth).toBe("");
    expect(busy.busy).toBe(false);
  });

  it("shows the spinner after the delay and keeps it for the minimum time", () => {
    const b = fakeButton();
    const busy = busyButton(b);
    busy.start();
    vi.advanceTimersByTime(BUSY_SPINNER_DELAY_MS);
    expect(b.attrs.has("data-spinner")).toBe(true);
    vi.advanceTimersByTime(100);
    busy.stop();
    // Still showing (and still busy) until the spinner has been up for the minimum time.
    expect(b.attrs.has("data-spinner")).toBe(true);
    expect(busy.busy).toBe(true);
    vi.advanceTimersByTime(BUSY_SPINNER_MIN_MS - 100 - 1);
    expect(b.attrs.has("data-spinner")).toBe(true);
    vi.advanceTimersByTime(1);
    expect(b.attrs.has("data-spinner")).toBe(false);
    expect(b.getAttribute("aria-busy")).toBeNull();
    expect(busy.busy).toBe(false);
  });

  it("ends at once when the spinner has already been up long enough", () => {
    const b = fakeButton();
    const busy = busyButton(b);
    busy.start();
    vi.advanceTimersByTime(BUSY_SPINNER_DELAY_MS + BUSY_SPINNER_MIN_MS + 50);
    busy.stop();
    expect(b.attrs.size).toBe(0);
  });

  it("shows a busy label and puts the text back", () => {
    const b = fakeButton("開始");
    const busy = busyButton(b);
    busy.start("啟動中…");
    expect(b.textContent).toBe("啟動中…");
    busy.stop();
    expect(b.textContent).toBe("開始");
  });

  it("does not overwrite text that a render changed meanwhile", () => {
    const b = fakeButton("開始");
    const busy = busyButton(b);
    busy.start("啟動中…");
    b.textContent = "停止";
    busy.stop();
    expect(b.textContent).toBe("停止");
  });

  it("restores an aria-disabled the button had before (unavailable for another reason)", () => {
    const b = fakeButton();
    b.setAttribute("aria-disabled", "false");
    const busy = busyButton(b);
    busy.start();
    busy.stop();
    expect(b.getAttribute("aria-disabled")).toBe("false");
  });

  it("keeps an aria-disabled value a render wrote while busy, and tells the owner when idle", () => {
    const b = fakeButton();
    const onIdle = vi.fn();
    const busy = busyButton(b, { onIdle });
    busy.start();
    b.setAttribute("aria-disabled", "false");
    vi.advanceTimersByTime(BUSY_SPINNER_DELAY_MS);
    busy.stop();
    expect(onIdle).not.toHaveBeenCalled();
    vi.advanceTimersByTime(BUSY_SPINNER_MIN_MS);
    expect(b.getAttribute("aria-disabled")).toBe("false");
    expect(onIdle).toHaveBeenCalledTimes(1);
  });

  it("stays busy when started again while finishing", () => {
    const b = fakeButton();
    const busy = busyButton(b);
    busy.start();
    vi.advanceTimersByTime(BUSY_SPINNER_DELAY_MS);
    busy.stop();
    busy.start();
    vi.advanceTimersByTime(BUSY_SPINNER_MIN_MS * 2);
    expect(busy.busy).toBe(true);
    expect(b.attrs.has("data-spinner")).toBe(true);
    busy.stop();
    expect(busy.busy).toBe(false);
  });

  it("ignores stop without start and a second start", () => {
    const b = fakeButton();
    const busy = busyButton(b);
    busy.stop();
    expect(b.attrs.size).toBe(0);
    busy.start();
    busy.start();
    busy.stop();
    expect(b.attrs.size).toBe(0);
  });

  it("does not fix the width of a hidden button (it measures 0)", () => {
    const b = fakeButton("x", 0);
    busyButton(b).start();
    expect(b.style.minWidth).toBe("");
  });
});
