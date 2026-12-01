/**
 * Keyboard behaviour of a `role="radiogroup"` made of buttons (v0.5 WP0; X-06).
 *
 * Role: the rail's 模式 and 運算位置 choices are buttons with `role="radio"`,
 * which screen readers announce as radio buttons, so they must also behave like
 * them (WAI-ARIA APG radio group):
 * - one Tab stop for the group: the checked radio has tabindex 0, the others -1
 *   (roving tabindex; `sync()` after every render that changes aria-checked);
 * - Arrow keys move to the next/previous radio (wrapping), Home/End to the
 *   first/last; with `selectOnArrow` the radio reached is also chosen;
 * - Space/Enter (the button's own click) and clicks choose;
 * - an unavailable radio is `aria-disabled="true"` (`setRadioDisabled`), not
 *   `disabled`, so the focused radio does not lose focus when the group locks
 *   (a session starts); choosing it does nothing.
 */

/** The parts of a radio button this uses (an HTMLButtonElement; tests pass a fake). */
export interface RadioTarget {
  getAttribute(name: string): string | null;
  setAttribute(name: string, value: string): void;
  tabIndex: number;
  /** Native `disabled` (still respected: such a radio is skipped). */
  readonly disabled?: boolean;
  focus(): void;
  addEventListener(type: "click", listener: () => void): void;
  addEventListener(type: "keydown", listener: (event: RadioKeyEvent) => void): void;
}

export interface RadioKeyEvent {
  readonly key: string;
  readonly altKey?: boolean;
  readonly ctrlKey?: boolean;
  readonly metaKey?: boolean;
  preventDefault(): void;
}

export interface RadioGroupOptions<R extends RadioTarget> {
  /** Choose this radio (the caller saves the choice and re-renders aria-checked). */
  onSelect(radio: R): void;
  /**
   * Arrow keys also choose (APG default). Turn off when choosing has a heavy side
   * effect, e.g. 運算位置 starts or stops accepting other computers: arrows then
   * only move focus, and Space/Enter choose.
   */
  readonly selectOnArrow?: boolean;
}

export interface RadioGroup {
  /** Re-applies the roving tabindex from aria-checked. */
  sync(): void;
}

/** The radio cannot be chosen now. */
export function isRadioUnavailable(radio: Pick<RadioTarget, "getAttribute" | "disabled">): boolean {
  return radio.disabled === true || radio.getAttribute("aria-disabled") === "true";
}

/** Locks or unlocks a radio without taking focus away from it. */
export function setRadioDisabled(radio: Pick<RadioTarget, "setAttribute">, disabled: boolean): void {
  radio.setAttribute("aria-disabled", String(disabled));
}

/**
 * The index the key moves to, or null when the key is not a group key.
 * `canFocus(i)` is false for radios that cannot take focus (native disabled);
 * when none other can, the current index is returned.
 */
export function radioKeyTarget(key: string, current: number, count: number, canFocus: (index: number) => boolean): number | null {
  if (count <= 0) return null;
  const step = key === "ArrowDown" || key === "ArrowRight" ? 1 : key === "ArrowUp" || key === "ArrowLeft" ? -1 : 0;
  if (step !== 0) {
    for (let n = 1; n <= count; n++) {
      const i = (((current + step * n) % count) + count) % count;
      if (canFocus(i)) return i;
    }
    return current;
  }
  if (key === "Home" || key === "End") {
    const order = [...Array(count).keys()];
    if (key === "End") order.reverse();
    return order.find(canFocus) ?? current;
  }
  return null;
}

/**
 * Which radio holds the group's single Tab stop: the checked one, else the first
 * that can take focus; -1 when none can (every radio natively disabled).
 */
export function tabStopIndex(radios: readonly Pick<RadioTarget, "getAttribute" | "disabled">[]): number {
  const checked = radios.findIndex((r) => r.getAttribute("aria-checked") === "true" && r.disabled !== true);
  if (checked >= 0) return checked;
  return radios.findIndex((r) => r.disabled !== true);
}

/** Wires click and keyboard handling on `radios` (in visual order) and returns `sync`. */
export function wireRadioGroup<R extends RadioTarget>(radios: readonly R[], options: RadioGroupOptions<R>): RadioGroup {
  const selectOnArrow = options.selectOnArrow ?? true;
  const setTabStop = (index: number): void => {
    radios.forEach((r, i) => {
      r.tabIndex = i === index ? 0 : -1;
    });
  };
  const choose = (radio: R): void => {
    if (!isRadioUnavailable(radio)) options.onSelect(radio);
  };
  radios.forEach((radio, index) => {
    radio.addEventListener("click", () => choose(radio));
    radio.addEventListener("keydown", (event: RadioKeyEvent) => {
      if (event.altKey || event.ctrlKey || event.metaKey) return;
      const target = radioKeyTarget(event.key, index, radios.length, (i) => radios[i]?.disabled !== true);
      if (target === null) return;
      event.preventDefault();
      const next = radios[target];
      if (!next) return;
      setTabStop(target);
      next.focus();
      if (selectOnArrow && target !== index) choose(next);
    });
  });
  const group: RadioGroup = { sync: () => setTabStop(tabStopIndex(radios)) };
  group.sync();
  return group;
}
