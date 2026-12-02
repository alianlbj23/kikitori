import { describe, expect, it } from "vitest";

import { canTakeFocus, firstFocusable, focusIsLost, rememberFocus, wrapTabTarget, type FocusTarget } from "./focus-return";

interface Fake extends FocusTarget {
  name: string;
  isConnected: boolean;
  disabled: boolean;
  hiddenAbove: boolean;
  focused: number;
}

function fake(name: string, extra: Partial<Fake> = {}): Fake {
  const el: Fake = {
    name,
    isConnected: true,
    disabled: false,
    hiddenAbove: false,
    focused: 0,
    focus() {
      el.focused += 1;
      doc.activeElement = el;
    },
    matches: (selector) => selector === ":disabled" && el.disabled,
    closest: (selector) => (selector.includes("[hidden]") && el.hiddenAbove ? {} : null),
    ...extra,
  };
  return el;
}

const body = { name: "body" };
const doc: { activeElement: unknown; body: unknown } = { activeElement: body, body };

describe("canTakeFocus / firstFocusable", () => {
  it("refuses removed, disabled, hidden and box-less elements", () => {
    expect(canTakeFocus(fake("ok"))).toBe(true);
    expect(canTakeFocus(fake("gone", { isConnected: false }))).toBe(false);
    expect(canTakeFocus(fake("disabled", { disabled: true }))).toBe(false);
    expect(canTakeFocus(fake("hidden", { hiddenAbove: true }))).toBe(false);
    expect(canTakeFocus(fake("display none", { getClientRects: () => ({ length: 0 }) }))).toBe(false);
    expect(canTakeFocus(null)).toBe(false);
  });

  it("picks the first usable candidate", () => {
    const h1 = fake("h1");
    expect(firstFocusable([null, fake("x", { disabled: true }), h1])).toBe(h1);
    expect(firstFocusable([])).toBeNull();
  });
});

describe("focusIsLost", () => {
  it("is lost on body, nothing, a removed element or inside what closed", () => {
    const dialog = { contains: (x: unknown) => x === inside };
    const inside = fake("inside");
    expect(focusIsLost(null, body)).toBe(true);
    expect(focusIsLost(body as never, body)).toBe(true);
    expect(focusIsLost(fake("gone", { isConnected: false }), body)).toBe(true);
    expect(focusIsLost(inside, body, dialog)).toBe(true);
    expect(focusIsLost(fake("elsewhere"), body, dialog)).toBe(false);
  });
});

describe("rememberFocus", () => {
  it("gives focus back to the trigger", () => {
    const trigger = fake("pair button");
    doc.activeElement = trigger;
    const memory = rememberFocus(doc);
    doc.activeElement = body; // the dialog closed and WebView2 put focus on <body>
    expect(memory.restore()).toBe(trigger);
    expect(trigger.focused).toBe(1);
  });

  it("falls back when the trigger was re-rendered away or disabled", () => {
    const trigger = fake("row delete");
    doc.activeElement = trigger;
    const h1 = fake("h1");
    const memory = rememberFocus(doc, () => [null, h1]);
    trigger.isConnected = false;
    doc.activeElement = body;
    expect(memory.restore()).toBe(h1);
  });

  it("leaves focus alone when the user already moved somewhere else", () => {
    const trigger = fake("t");
    doc.activeElement = trigger;
    const memory = rememberFocus(doc);
    const other = fake("other");
    doc.activeElement = other;
    expect(memory.restore()).toBeNull();
    expect(trigger.focused).toBe(0);
  });

  it("restores when focus is still inside the thing that closed", () => {
    const trigger = fake("t");
    doc.activeElement = trigger;
    const memory = rememberFocus(doc);
    const closeButton = fake("close");
    doc.activeElement = closeButton;
    expect(memory.restore({ contains: (x) => x === closeButton })).toBe(trigger);
  });

  it("has no trigger when nothing had focus", () => {
    doc.activeElement = body;
    const h1 = fake("h1");
    const memory = rememberFocus(doc, () => [h1]);
    expect(memory.trigger).toBeNull();
    expect(memory.restore()).toBe(h1);
  });
});

describe("wrapTabTarget", () => {
  const items = ["copy", "cancel", "close"];

  it("wraps Tab from the last to the first and Shift+Tab from the first to the last", () => {
    expect(wrapTabTarget(items, "close", false)).toBe("copy");
    expect(wrapTabTarget(items, "copy", true)).toBe("close");
  });

  it("leaves moves inside the dialog to the browser", () => {
    expect(wrapTabTarget(items, "copy", false)).toBeNull();
    expect(wrapTabTarget(items, "close", true)).toBeNull();
  });

  it("brings focus back in when it is somewhere else, and does nothing without targets", () => {
    expect(wrapTabTarget(items, "body", false)).toBe("copy");
    expect(wrapTabTarget(items, null, true)).toBe("close");
    expect(wrapTabTarget([], "x", false)).toBeNull();
  });
});
