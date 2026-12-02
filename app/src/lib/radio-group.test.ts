import { describe, expect, it, vi } from "vitest";

import {
  isRadioUnavailable,
  radioKeyTarget,
  setRadioDisabled,
  tabStopIndex,
  wireRadioGroup,
  type RadioKeyEvent,
  type RadioTarget,
} from "./radio-group";

interface FakeRadio extends RadioTarget {
  name: string;
  disabled: boolean;
  click(): void;
  press(key: string, mods?: Partial<RadioKeyEvent>): boolean;
}

let focused: FakeRadio | null = null;

function radio(name: string, checked = false): FakeRadio {
  const attrs = new Map<string, string>([["aria-checked", String(checked)]]);
  const clicks: (() => void)[] = [];
  const keys: ((e: RadioKeyEvent) => void)[] = [];
  const r: FakeRadio = {
    name,
    disabled: false,
    tabIndex: 0,
    getAttribute: (n) => attrs.get(n) ?? null,
    setAttribute: (n, v) => void attrs.set(n, v),
    focus: () => {
      focused = r;
    },
    addEventListener(type: string, listener: never) {
      if (type === "click") clicks.push(listener);
      else keys.push(listener);
    },
    click: () => clicks.forEach((f) => f()),
    press(key, mods = {}) {
      let prevented = false;
      keys.forEach((f) => f({ key, ...mods, preventDefault: () => (prevented = true) }));
      return prevented;
    },
  };
  return r;
}

/** Three radios whose onSelect checks the chosen one, like a render would. */
function group(selectOnArrow?: boolean) {
  const radios = [radio("local", true), radio("remote"), radio("serve")];
  const chosen: string[] = [];
  const g = wireRadioGroup(radios, {
    selectOnArrow,
    onSelect: (r) => {
      chosen.push(r.name);
      for (const x of radios) x.setAttribute("aria-checked", String(x === r));
      g.sync();
    },
  });
  return { radios, chosen, g };
}

const tabIndexes = (radios: FakeRadio[]): number[] => radios.map((r) => r.tabIndex);

describe("radioKeyTarget", () => {
  const all = (): boolean => true;

  it("moves with the arrow keys and wraps around", () => {
    expect(radioKeyTarget("ArrowDown", 0, 3, all)).toBe(1);
    expect(radioKeyTarget("ArrowRight", 2, 3, all)).toBe(0);
    expect(radioKeyTarget("ArrowUp", 0, 3, all)).toBe(2);
    expect(radioKeyTarget("ArrowLeft", 1, 3, all)).toBe(0);
  });

  it("jumps with Home and End", () => {
    expect(radioKeyTarget("Home", 2, 3, all)).toBe(0);
    expect(radioKeyTarget("End", 0, 3, all)).toBe(2);
  });

  it("skips radios that cannot take focus", () => {
    expect(radioKeyTarget("ArrowDown", 0, 3, (i) => i !== 1)).toBe(2);
    expect(radioKeyTarget("Home", 2, 3, (i) => i !== 0)).toBe(1);
    expect(radioKeyTarget("ArrowDown", 0, 3, (i) => i === 0)).toBe(0);
  });

  it("ignores other keys and empty groups", () => {
    expect(radioKeyTarget("Tab", 0, 3, all)).toBeNull();
    expect(radioKeyTarget(" ", 0, 3, all)).toBeNull();
    expect(radioKeyTarget("ArrowDown", 0, 0, all)).toBeNull();
  });
});

describe("tabStopIndex", () => {
  it("is the checked radio, else the first that can take focus", () => {
    expect(tabStopIndex([radio("a"), radio("b", true)])).toBe(1);
    const off = radio("a");
    off.disabled = true;
    expect(tabStopIndex([off, radio("b")])).toBe(1);
    const off2 = radio("c", true);
    off2.disabled = true;
    expect(tabStopIndex([off, off2])).toBe(-1);
  });
});

describe("wireRadioGroup", () => {
  it("gives the group one Tab stop, on the checked radio", () => {
    const { radios } = group();
    expect(tabIndexes(radios)).toEqual([0, -1, -1]);
  });

  it("chooses with the arrow keys and moves focus and the Tab stop along", () => {
    const { radios, chosen } = group();
    expect(radios[0]!.press("ArrowDown")).toBe(true);
    expect(focused?.name).toBe("remote");
    expect(chosen).toEqual(["remote"]);
    expect(tabIndexes(radios)).toEqual([-1, 0, -1]);
    radios[1]!.press("ArrowUp");
    radios[0]!.press("ArrowUp");
    expect(chosen).toEqual(["remote", "local", "serve"]);
  });

  it("only moves focus when choosing is heavy (selectOnArrow: false); Space/Enter choose", () => {
    const { radios, chosen, g } = group(false);
    radios[0]!.press("ArrowDown");
    expect(focused?.name).toBe("remote");
    expect(chosen).toEqual([]);
    expect(tabIndexes(radios)).toEqual([-1, 0, -1]);
    // The button's own click (Space/Enter) chooses.
    radios[1]!.click();
    expect(chosen).toEqual(["remote"]);
    // A render re-applies the Tab stop to the checked radio.
    g.sync();
    expect(tabIndexes(radios)).toEqual([-1, 0, -1]);
  });

  it("keeps focus on a locked group but chooses nothing", () => {
    const { radios, chosen } = group();
    for (const r of radios) setRadioDisabled(r, true);
    expect(isRadioUnavailable(radios[0]!)).toBe(true);
    radios[0]!.press("ArrowDown");
    radios[2]!.click();
    expect(focused?.name).toBe("remote");
    expect(chosen).toEqual([]);
    for (const r of radios) setRadioDisabled(r, false);
    expect(isRadioUnavailable(radios[0]!)).toBe(false);
  });

  it("skips natively disabled radios", () => {
    const { radios } = group();
    radios[1]!.disabled = true;
    radios[0]!.press("ArrowDown");
    expect(focused?.name).toBe("serve");
  });

  it("leaves modified keys to the browser (Alt+Arrow is history navigation)", () => {
    const { radios, chosen } = group();
    expect(radios[0]!.press("ArrowDown", { altKey: true })).toBe(false);
    expect(chosen).toEqual([]);
  });

  it("chooses on click", () => {
    const { radios, chosen } = group();
    radios[2]!.click();
    expect(chosen).toEqual(["serve"]);
    expect(tabIndexes(radios)).toEqual([-1, -1, 0]);
  });

  it("does not choose again when an arrow key finds nowhere else to go", () => {
    const radios = [radio("only", true)];
    const onSelect = vi.fn();
    wireRadioGroup(radios, { onSelect });
    radios[0]!.press("ArrowDown");
    expect(onSelect).not.toHaveBeenCalled();
  });
});
