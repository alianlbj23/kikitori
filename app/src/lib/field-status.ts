/**
 * "Saved" / "Not saved [Retry]" next to a field (v0.5 WP0; PLAN「修訂・設定儲存」).
 *
 * Role: settings are saved as soon as a field changes (WP2), so each field needs
 * its own small answer, and screen readers need to hear it once. This module is
 * the state machine behind that:
 * - `saving` shows 「儲存中…」 only if the save takes longer than
 *   `FIELD_SAVING_DELAY_MS` (a quick save goes straight to 「已儲存」);
 * - `saved` shows 「已儲存」 for `FIELD_SAVED_MS`, then clears;
 * - `failed` shows 「沒有存到」 with 「重試」 until the field is saved or cleared
 *   (a failed save is never silently reverted); while a retry runs the button
 *   is gone and a slow retry shows 「儲存中…」;
 * - every saved/failed is also announced in ONE page-level status region
 *   (role=status), naming the field, so the inline texts need no live region.
 * Texts are kept as `NoticeText` and drawn by the renderer, so `redraw()` after
 * a language switch shows them in the new language.
 */

import { h, replace } from "./dom";
import { msg, resolveText, type NoticeText } from "./notices";
import type { Timers } from "./session-end";

/** A save quicker than this never shows 「儲存中…」. */
export const FIELD_SAVING_DELAY_MS = 200;
/** How long 「已儲存」 stays next to the field. */
export const FIELD_SAVED_MS = 1500;

export type FieldSaveState = "saving" | "saved" | "failed";

/** What to draw next to one field (null = nothing). */
export interface FieldStatusEntry {
  readonly state: FieldSaveState;
  readonly text: NoticeText;
  /** Present only for "failed". */
  readonly retry: (() => void) | null;
}

export interface FieldStatusRenderer {
  /** Draws (or clears, with null) the status next to `field`. */
  show(field: string, entry: FieldStatusEntry | null): void;
  /** Puts one sentence in the page's status region. */
  announce(text: NoticeText): void;
}

const DEFAULT_TIMERS: Timers = {
  set: (run, ms) => setTimeout(run, ms) as unknown as number,
  clear: (handle) => clearTimeout(handle),
};

export class FieldStatus {
  private readonly entries = new Map<string, FieldStatusEntry>();
  private readonly savingTimers = new Map<string, number>();
  private readonly savedTimers = new Map<string, number>();

  constructor(
    private readonly renderer: FieldStatusRenderer,
    private readonly timers: Timers = DEFAULT_TIMERS,
  ) {}

  /** The status shown now for `field`, if any. */
  state(field: string): FieldSaveState | null {
    return this.entries.get(field)?.state ?? null;
  }

  /** A save of `field` started. */
  saving(field: string): void {
    this.stopTimers(field);
    // Retrying: the failure is still true until this save answers, so its text stays; only the
    // 重試 button goes away, so it cannot send the same save twice. A slow retry then shows 儲存中….
    const shown = this.entries.get(field);
    if (shown?.state === "failed" && shown.retry) this.set(field, { ...shown, retry: null });
    this.savingTimers.set(
      field,
      this.timers.set(() => {
        this.savingTimers.delete(field);
        this.set(field, { state: "saving", text: msg("fieldStatus.saving"), retry: null });
      }, FIELD_SAVING_DELAY_MS),
    );
  }

  /**
   * The save of `field` (shown to people as `label`) succeeded. `text` replaces
   * 「已儲存」 next to the field, e.g. 「已儲存・下一次開始時生效」.
   */
  saved(field: string, label: NoticeText, text: NoticeText = msg("fieldStatus.saved")): void {
    this.stopTimers(field);
    this.set(field, { state: "saved", text, retry: null });
    this.renderer.announce(msg("fieldStatus.announceSaved", { field: label }));
    this.savedTimers.set(
      field,
      this.timers.set(() => {
        this.savedTimers.delete(field);
        this.set(field, null);
      }, FIELD_SAVED_MS),
    );
  }

  /** The save failed: say so next to the field and offer `retry` (which should call `saving` again). */
  failed(field: string, label: NoticeText, reason: NoticeText, retry: () => void): void {
    this.stopTimers(field);
    this.set(field, { state: "failed", text: msg("fieldStatus.failed"), retry });
    this.renderer.announce(msg("fieldStatus.announceFailed", { field: label, reason }));
  }

  /** Removes whatever is shown for `field` (e.g. the value was changed back). */
  clear(field: string): void {
    this.stopTimers(field);
    this.set(field, null);
  }

  /** Draws every shown status again (after a language switch). */
  redraw(): void {
    for (const [field, entry] of this.entries) this.renderer.show(field, entry);
  }

  private set(field: string, entry: FieldStatusEntry | null): void {
    if (entry) this.entries.set(field, entry);
    else this.entries.delete(field);
    this.renderer.show(field, entry);
  }

  private stopTimers(field: string): void {
    for (const timers of [this.savingTimers, this.savedTimers]) {
      const handle = timers.get(field);
      if (handle !== undefined) this.timers.clear(handle);
      timers.delete(field);
    }
  }
}

/**
 * The DOM side: `slotFor(field)` is the small element next to the field
 * (e.g. `<span class="field-status" data-field-status="font-size">`), and
 * `pageStatus` the page's single `role="status"` element.
 */
export function fieldStatusDom(slotFor: (field: string) => HTMLElement | null, pageStatus: HTMLElement): FieldStatusRenderer {
  return {
    show(field, entry) {
      const slot = slotFor(field);
      if (!slot) {
        console.error(`field status: no slot for ${field}`);
        return;
      }
      if (!entry) {
        delete slot.dataset.state;
        replace(slot);
        return;
      }
      slot.dataset.state = entry.state;
      const text = h("span", {}, resolveText(entry.text));
      if (!entry.retry) {
        replace(slot, text);
        return;
      }
      const retry = h("button", { type: "button", class: "link-button" }, resolveText(msg("fieldStatus.retry")));
      const run = entry.retry;
      retry.addEventListener("click", () => run());
      replace(slot, text, retry);
    },
    announce(text) {
      pageStatus.textContent = resolveText(text);
    },
  };
}
