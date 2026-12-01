import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FIELD_SAVED_MS, FIELD_SAVING_DELAY_MS, FieldStatus, type FieldStatusEntry, type FieldStatusRenderer } from "./field-status";
import { raw, resolveText, type NoticeText, type Translator } from "./notices";

const FAKE: Translator = {
  t: (key, params) => `${key}${params ? JSON.stringify(params) : ""}`,
  tp: (key, count) => `${key}#${count}`,
};

/** Records what would be drawn: the current entry per field and every announcement. */
function recorder(): FieldStatusRenderer & { shown: Map<string, FieldStatusEntry>; said: string[]; draws: number } {
  const r = {
    shown: new Map<string, FieldStatusEntry>(),
    said: [] as string[],
    draws: 0,
    show(field: string, entry: FieldStatusEntry | null) {
      r.draws += 1;
      if (entry) r.shown.set(field, entry);
      else r.shown.delete(field);
    },
    announce(text: NoticeText) {
      r.said.push(resolveText(text, FAKE));
    },
  };
  return r;
}

describe("FieldStatus", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("goes straight to 已儲存 for a quick save, then clears it", () => {
    const r = recorder();
    const status = new FieldStatus(r);
    status.saving("font");
    vi.advanceTimersByTime(FIELD_SAVING_DELAY_MS - 1);
    expect(r.shown.has("font")).toBe(false);
    status.saved("font", raw("Font size"));
    expect(status.state("font")).toBe("saved");
    expect(resolveText(r.shown.get("font")!.text, FAKE)).toBe("fieldStatus.saved");
    expect(r.said).toEqual(['fieldStatus.announceSaved{"field":"Font size"}']);
    vi.advanceTimersByTime(FIELD_SAVED_MS);
    expect(status.state("font")).toBeNull();
    expect(r.shown.has("font")).toBe(false);
  });

  it("can say more than 已儲存 next to the field (下一次開始時生效)", () => {
    const r = recorder();
    const status = new FieldStatus(r);
    status.saved("url", raw("URL"), raw("Saved, used from the next start"));
    expect(resolveText(r.shown.get("url")!.text, FAKE)).toBe("Saved, used from the next start");
    expect(r.said).toEqual(['fieldStatus.announceSaved{"field":"URL"}']);
  });

  it("shows 儲存中… only for a slow save", () => {
    const r = recorder();
    const status = new FieldStatus(r);
    status.saving("url");
    vi.advanceTimersByTime(FIELD_SAVING_DELAY_MS);
    expect(status.state("url")).toBe("saving");
    status.saved("url", raw("URL"));
    expect(status.state("url")).toBe("saved");
  });

  it("keeps a failure with 重試 until the field is saved", () => {
    const r = recorder();
    const status = new FieldStatus(r);
    const retry = vi.fn();
    status.saving("url");
    status.failed("url", raw("URL"), raw("disk full"), retry);
    expect(r.said).toEqual(['fieldStatus.announceFailed{"field":"URL","reason":"disk full"}']);
    vi.advanceTimersByTime(60_000);
    expect(status.state("url")).toBe("failed");
    r.shown.get("url")!.retry!();
    expect(retry).toHaveBeenCalledTimes(1);
    // Retrying: the failure stays visible but 重試 goes away (no double save)...
    status.saving("url");
    expect(status.state("url")).toBe("failed");
    expect(r.shown.get("url")!.retry).toBeNull();
    // ...and a slow retry says it is saving.
    vi.advanceTimersByTime(FIELD_SAVING_DELAY_MS);
    expect(status.state("url")).toBe("saving");
    status.saved("url", raw("URL"));
    expect(status.state("url")).toBe("saved");
    expect(r.shown.get("url")!.retry).toBeNull();
  });

  it("does not let an old 已儲存 timer clear a newer status", () => {
    const r = recorder();
    const status = new FieldStatus(r);
    status.saved("a", raw("A"));
    vi.advanceTimersByTime(FIELD_SAVED_MS - 10);
    status.failed("a", raw("A"), raw("x"), () => {});
    vi.advanceTimersByTime(FIELD_SAVED_MS);
    expect(status.state("a")).toBe("failed");
  });

  it("keeps fields apart and clears one on request", () => {
    const r = recorder();
    const status = new FieldStatus(r);
    status.failed("a", raw("A"), raw("x"), () => {});
    status.saved("b", raw("B"));
    status.clear("a");
    expect(status.state("a")).toBeNull();
    expect(status.state("b")).toBe("saved");
  });

  it("draws every shown status again on redraw (language switch)", () => {
    const r = recorder();
    const status = new FieldStatus(r);
    status.failed("a", raw("A"), raw("x"), () => {});
    status.saved("b", raw("B"));
    const before = r.draws;
    status.redraw();
    expect(r.draws - before).toBe(2);
  });
});
