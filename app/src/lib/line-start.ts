/**
 * Whether an item of a wrapping flex row starts a line.
 *
 * Role: the subtitle page's tools wrap at narrow widths and in long languages
 * (German at 900 px). 「清除整份紀錄」 has a thin rule before it, set apart from
 * 匯出 (T3); when it wraps to the start of a line the rule would hang at the
 * line's edge with nothing to separate. CSS cannot tell a wrapped item, so the
 * main window measures with this rule and marks the button (`.is-line-start`).
 * Left-to-right only: none of the 13 interface languages is right-to-left.
 */

/** Half a pixel and rounding of scaled layouts are not a different position. */
const TOLERANCE_PX = 2;

/**
 * True when the item's left edge is at the container's content start, i.e.
 * nothing precedes it on its line. `containerStart` is the container's left
 * edge plus its left padding and border.
 */
export function startsLine(itemLeft: number, containerStart: number): boolean {
  return itemLeft - containerStart <= TOLERANCE_PX;
}

/**
 * Keeps `item.classList` `is-line-start` in step with the layout: re-measured
 * whenever the container or any of its children changes size (a resize, a
 * language switch, a page shown again). Returns the observer so callers may
 * disconnect it.
 */
export function watchLineStart(item: HTMLElement, container: HTMLElement): ResizeObserver {
  const update = (): void => {
    // Hidden (another page): nothing to measure; the observer runs again when it shows.
    if (container.offsetParent === null) return;
    const style = getComputedStyle(container);
    const start =
      container.getBoundingClientRect().left +
      Number.parseFloat(style.paddingLeft || "0") +
      Number.parseFloat(style.borderLeftWidth || "0");
    item.classList.toggle("is-line-start", startsLine(item.getBoundingClientRect().left, start));
  };
  const observer = new ResizeObserver(update);
  observer.observe(container);
  for (const child of Array.from(container.children)) observer.observe(child);
  update();
  return observer;
}
