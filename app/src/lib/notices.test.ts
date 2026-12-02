import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setLocale, t } from "./i18n";
import {
  MAX_BAR_NOTICES,
  NOTICE_AUTO_DISMISS_MS,
  NoticeStore,
  barNotices,
  classifyEngineLog,
  focusAfterRemoval,
  msg,
  noticeView,
  raw,
  resolveText,
  sameText,
  suggestionsFor,
  type NoticeChange,
  type NoticeInput,
  type Translator,
} from "./notices";

/** A translator that shows what was asked for, so tests do not depend on dictionary wording. */
const FAKE: Translator = {
  t: (key, params) => `${key}${params ? JSON.stringify(params) : ""}`,
  tp: (key, count, params) => `${key}#${count}${params ? JSON.stringify(params) : ""}`,
};

const error = (text: string, extra: Partial<NoticeInput> = {}): NoticeInput => ({ kind: "error", text: raw(text), ...extra });
const confirm = (text: string, extra: Partial<NoticeInput> = {}): NoticeInput => ({ kind: "confirm", text: raw(text), ...extra });
const suggestion = (text: string, extra: Partial<NoticeInput> = {}): NoticeInput => ({
  kind: "suggestion",
  text: raw(text),
  targetPage: "models",
  ...extra,
});

function texts(store: NoticeStore): string[] {
  return store.list().map((n) => resolveText(n.text, FAKE));
}

describe("resolveText", () => {
  afterEach(() => setLocale("zh-TW"));

  it("translates keys with nested message parameters", () => {
    const text = msg("common.withReason", { context: msg("error.start"), reason: raw("boom") });
    expect(resolveText(text, FAKE)).toBe('common.withReason{"context":"error.start","reason":"boom"}');
  });

  it("passes plural counts and keeps numbers as numbers", () => {
    expect(resolveText({ plural: "notice.settingsFieldsUnreadable", count: 2, params: { fields: "a, b" } }, FAKE)).toBe(
      'notice.settingsFieldsUnreadable#2{"fields":"a, b"}',
    );
    expect(resolveText(msg("update.progress", { percent: 78 }), FAKE)).toBe('update.progress{"percent":78}');
  });

  it("is drawn again in the new language after a switch (the reason it stores keys)", () => {
    const text = msg("notice.close");
    setLocale("zh-TW");
    const zh = resolveText(text);
    expect(zh).toBe(t("notice.close"));
    setLocale("en");
    const en = resolveText(text);
    expect(en).toBe(t("notice.close"));
    expect(en).not.toBe(zh);
  });

  it("evaluates lazy texts at draw time and shows raw texts as they are", () => {
    let n = 0;
    const lazy = { lazy: () => `call ${++n}` };
    expect(resolveText(lazy, FAKE)).toBe("call 1");
    expect(resolveText(lazy, FAKE)).toBe("call 2");
    expect(resolveText(raw("<b>engine</b>"), FAKE)).toBe("<b>engine</b>");
  });
});

describe("sameText", () => {
  it("compares keys, parameters and nested messages", () => {
    expect(sameText(msg("download.done", { model: "base" }), msg("download.done", { model: "base" }))).toBe(true);
    expect(sameText(msg("download.done", { model: "base" }), msg("download.done", { model: "small" }))).toBe(false);
    expect(sameText(msg("download.done", { model: "base" }), msg("download.done"))).toBe(false);
    expect(sameText(msg("common.withReason", { context: msg("error.start") }), msg("common.withReason", { context: msg("error.export") }))).toBe(
      false,
    );
    expect(sameText(raw("x"), raw("x"))).toBe(true);
    expect(sameText(raw("x"), msg("notice.close"))).toBe(false);
  });

  it("never matches two separately built lazy texts", () => {
    const f = (): string => "same";
    expect(sameText({ lazy: f }, { lazy: f })).toBe(true);
    expect(sameText({ lazy: () => "same" }, { lazy: () => "same" })).toBe(false);
  });
});

describe("NoticeStore", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("lists newest first and tells subscribers what changed", () => {
    const store = new NoticeStore();
    const changes: NoticeChange["type"][] = [];
    store.subscribe((c) => changes.push(c.type));
    store.add(error("a"));
    const b = store.add(error("b"));
    store.update(b, { text: raw("b2") });
    store.remove(b);
    expect(texts(store)).toEqual(["a"]);
    expect(changes).toEqual(["added", "added", "updated", "removed"]);
  });

  it("replaces a notice with the same key, in the newest position", () => {
    const store = new NoticeStore();
    const reasons: string[] = [];
    store.subscribe((c) => {
      if (c.type === "removed") reasons.push(c.reason);
    });
    const onClose = vi.fn();
    store.add(error("old", { key: "remote-error", onClose }));
    store.add(error("other"));
    store.add(error("new", { key: "remote-error" }));
    expect(texts(store)).toEqual(["new", "other"]);
    expect(reasons).toEqual(["replaced"]);
    // Replacing is not the user closing it.
    expect(onClose).not.toHaveBeenCalled();
  });

  it("shows an identical unkeyed message once", () => {
    const store = new NoticeStore();
    store.add(confirm("saved"));
    store.add(error("x"));
    store.add(confirm("saved"));
    expect(texts(store)).toEqual(["saved", "x"]);
  });

  it("never pushes out an error; drops the oldest confirmation instead", () => {
    const store = new NoticeStore({ maxBarNotices: 3 });
    store.add(error("e1"));
    store.add(confirm("c1"));
    store.add(error("e2"));
    store.add(confirm("c2"));
    expect(texts(store)).toEqual(["c2", "e2", "e1"]);
    store.add(error("e3"));
    // The last confirmation makes room for the new error...
    expect(texts(store)).toEqual(["e3", "e2", "e1"]);
    store.add(error("e4"));
    // ...and with only errors left the bar grows rather than lose one.
    expect(texts(store)).toEqual(["e4", "e3", "e2", "e1"]);
  });

  it("never pushes out a confirmation that waits for a decision", () => {
    const store = new NoticeStore({ maxBarNotices: 2 });
    const update = store.add(confirm("update ready", { autoDismiss: false }));
    const behind = store.add(confirm("cannot keep up", { autoDismiss: false }));
    const saved = store.add(confirm("saved"));
    expect(store.get(update)).not.toBeNull();
    expect(store.get(behind)).not.toBeNull();
    expect(store.get(saved)).not.toBeNull();
    // The next self-closing one pushes out the older self-closing one only.
    store.add(confirm("saved again"));
    expect(store.get(saved)).toBeNull();
    expect(store.get(update)).not.toBeNull();
  });

  it("keeps the confirmation just added even when only errors could make room", () => {
    const store = new NoticeStore({ maxBarNotices: 2 });
    store.add(error("e1"));
    store.add(error("e2"));
    store.add(confirm("c1"));
    expect(texts(store)).toEqual(["c1", "e2", "e1"]);
  });

  it("does not count suggestions against the bar's limit", () => {
    const store = new NoticeStore({ maxBarNotices: 1 });
    store.add(suggestion("s1"));
    store.add(suggestion("s2"));
    store.add(confirm("c1"));
    expect(texts(store)).toEqual(["c1", "s2", "s1"]);
    expect(MAX_BAR_NOTICES).toBe(3);
  });

  it("closes confirmations by themselves, never errors", () => {
    const store = new NoticeStore();
    store.add(confirm("c"));
    store.add(error("e", { autoDismiss: true }));
    store.add(suggestion("s"));
    vi.advanceTimersByTime(NOTICE_AUTO_DISMISS_MS - 1);
    expect(texts(store)).toEqual(["s", "e", "c"]);
    vi.advanceTimersByTime(1);
    expect(texts(store)).toEqual(["s", "e"]);
  });

  it("lets a confirmation opt out of closing itself (it asks for a decision)", () => {
    const store = new NoticeStore();
    store.add(confirm("keep", { autoDismiss: false }));
    vi.advanceTimersByTime(NOTICE_AUTO_DISMISS_MS * 3);
    expect(texts(store)).toEqual(["keep"]);
  });

  it("waits while the notice is hovered or focused, then gives a full delay again", () => {
    const store = new NoticeStore({ autoDismissMs: 1000 });
    const id = store.add(confirm("c"));
    vi.advanceTimersByTime(900);
    store.hold(id);
    vi.advanceTimersByTime(5000);
    expect(store.get(id)).not.toBeNull();
    store.release(id);
    vi.advanceTimersByTime(999);
    expect(store.get(id)).not.toBeNull();
    vi.advanceTimersByTime(1);
    expect(store.get(id)).toBeNull();
  });

  it("ignores a release without a hold (focus moving between two buttons of the same notice)", () => {
    const store = new NoticeStore({ autoDismissMs: 1000 });
    const id = store.add(confirm("c"));
    vi.advanceTimersByTime(600);
    store.release(id);
    vi.advanceTimersByTime(400);
    expect(store.get(id)).toBeNull();
  });

  it("runs onClose only when the user closes it", () => {
    const store = new NoticeStore({ autoDismissMs: 1000, maxBarNotices: 1 });
    const closed: string[] = [];
    const watch = (name: string): Partial<NoticeInput> => ({ onClose: () => closed.push(name) });
    store.add(confirm("expires", watch("expires")));
    vi.advanceTimersByTime(1000);
    store.add(confirm("evicted", watch("evicted")));
    store.add(confirm("newer"));
    const removed = store.add(error("removed by code", watch("program")));
    store.remove(removed);
    const user = store.add(error("user", watch("user")));
    store.close(user);
    expect(closed).toEqual(["user"]);
  });

  it("updates text in place (progress) and reports a notice that is gone", () => {
    const store = new NoticeStore();
    store.add(error("first"));
    store.add(confirm("progress 1%", { key: "missing", tag: "downloading", autoDismiss: false }));
    store.add(error("last"));
    expect(store.update("missing", { text: raw("progress 50%") })).toBe(true);
    expect(texts(store)).toEqual(["last", "progress 50%", "first"]);
    expect(store.byKey("missing")?.tag).toBe("downloading");
    store.removeByKey("missing");
    expect(store.update("missing", { text: raw("x") })).toBe(false);
  });

  it("removes every notice that matches (the previous role's errors)", () => {
    const store = new NoticeStore();
    store.add(error("r1", { key: "remote-error" }));
    store.add(error("other"));
    expect(store.removeWhere((n) => n.key === "remote-error")).toBe(1);
    expect(texts(store)).toEqual(["other"]);
  });

  it("stops the timer of a removed notice", () => {
    const store = new NoticeStore({ autoDismissMs: 1000 });
    const changes: NoticeChange[] = [];
    store.subscribe((c) => changes.push(c));
    const id = store.add(confirm("c"));
    store.remove(id);
    vi.advanceTimersByTime(5000);
    expect(changes.filter((c) => c.type === "removed")).toHaveLength(1);
  });

  it("starts no timer and keeps nothing after dispose", () => {
    const set = vi.fn(() => 1);
    const store = new NoticeStore({ timers: { set, clear: () => {} } });
    store.add(confirm("before"));
    expect(set).toHaveBeenCalledTimes(1);
    store.dispose();
    expect(store.list()).toEqual([]);
    store.add(confirm("after"));
    expect(set).toHaveBeenCalledTimes(1);
  });

  it("rejects limits that make no sense", () => {
    expect(() => new NoticeStore({ maxBarNotices: 0 })).toThrow(RangeError);
    expect(() => new NoticeStore({ autoDismissMs: 0 })).toThrow(RangeError);
  });
});

describe("barNotices / suggestionsFor", () => {
  it("keeps suggestions out of the bar and gives them to their page", () => {
    const store = new NoticeStore();
    store.add(suggestion("better models"));
    store.add(error("e"));
    expect(barNotices(store.list(), { page: "transcript", running: false }).map((n) => n.kind)).toEqual(["error"]);
    expect(suggestionsFor(store.list(), "models")).toHaveLength(1);
    expect(suggestionsFor(store.list(), "settings")).toHaveLength(0);
  });

  it("hides a notice on the pages it names, errors included", () => {
    const store = new NoticeStore();
    store.add(confirm("gpu reminder", { hideOnPages: ["models"], autoDismiss: false }));
    store.add(error("download failed", { hideOnPages: ["models"] }));
    expect(barNotices(store.list(), { page: "models", running: false })).toEqual([]);
    expect(barNotices(store.list(), { page: "transcript", running: false })).toHaveLength(2);
  });

  it("hides idle-only notices while subtitles run, but never an error", () => {
    const store = new NoticeStore();
    store.add(confirm("first run summary", { hideWhileRunning: true, autoDismiss: false }));
    store.add(error("engine stopped", { hideWhileRunning: true }));
    store.add(confirm("exported"));
    const running = barNotices(store.list(), { page: "transcript", running: true }).map((n) => resolveText(n.text, FAKE));
    expect(running).toEqual(["exported", "engine stopped"]);
  });
});

describe("noticeView", () => {
  it("gives errors role=alert and translates text, details and action labels", () => {
    const store = new NoticeStore();
    const id = store.add({
      kind: "error",
      text: msg("notice.engineError"),
      details: raw("Traceback: boom"),
      actions: [{ id: "restart", label: msg("engine.restart"), run: () => {} }],
    });
    const view = noticeView(store.get(id)!, FAKE);
    expect(view).toEqual({
      id,
      kind: "error",
      role: "alert",
      text: "notice.engineError",
      details: "Traceback: boom",
      notes: null,
      actions: [{ id: "restart", label: "engine.restart" }],
    });
  });

  it("keeps release notes as blocks under a label in the current language", () => {
    const store = new NoticeStore();
    const blocks = [{ kind: "paragraph", text: "Faster start" }] as const;
    const id = store.add({ kind: "confirm", text: msg("update.available", { version: "0.5.0" }), notes: blocks });
    expect(noticeView(store.get(id)!, FAKE).notes).toEqual({ summary: "update.showNotes", blocks });
  });

  it("leaves other kinds to the bar's polite live region", () => {
    const store = new NoticeStore();
    const id = store.add(confirm("saved"));
    expect(noticeView(store.get(id)!, FAKE)).toMatchObject({ role: null, details: null, actions: [] });
  });
});

describe("focusAfterRemoval", () => {
  it("moves to the notice that took the removed one's place, else the one above", () => {
    expect(focusAfterRemoval(["a", "b", "c"], "a")).toEqual({ kind: "notice", id: "b" });
    expect(focusAfterRemoval(["a", "b", "c"], "b")).toEqual({ kind: "notice", id: "c" });
    expect(focusAfterRemoval(["a", "b", "c"], "c")).toEqual({ kind: "notice", id: "b" });
  });

  it("falls back to the page heading when no notice is left", () => {
    expect(focusAfterRemoval(["a"], "a")).toEqual({ kind: "heading" });
    expect(focusAfterRemoval([], "a")).toEqual({ kind: "heading" });
  });

  it("uses the first notice when the removed one was not in the bar (hidden on this page)", () => {
    expect(focusAfterRemoval(["a", "b"], "x")).toEqual({ kind: "notice", id: "a" });
  });
});

describe("classifyEngineLog", () => {
  const plain = { isTranslationServerLog: false, guideShown: false };

  it("keeps errors the user already hears about out of the bar", () => {
    for (const message of [
      "download of large-v3 failed",
      "download of base: protocol output closed",
      "cannot use the compute host: connection refused",
      "loading session 3 failed",
      "starting session 4 failed",
      "starting remote session 5 failed",
      "cannot start audio capture: device busy",
      "audio capture failed (CaptureError): unplugged",
      "pipeline failed",
      "session 2: protocol output closed",
      "models.download: protocol output closed",
      "metrics: protocol output closed",
    ]) {
      expect(classifyEngineLog("error", message, plain), message).toEqual({ action: "diagnostics", reason: "reported" });
    }
  });

  it("puts warnings and info in the diagnostics log only", () => {
    expect(classifyEngineLog("warning", "cannot use the compute host: refused", plain).action).toBe("diagnostics");
    expect(classifyEngineLog("warning", "something new", plain)).toEqual({ action: "diagnostics", reason: "warning" });
    expect(classifyEngineLog("info", "x", plain)).toEqual({ action: "diagnostics", reason: "info" });
  });

  it("leaves translation-server errors to the guide when it is shown", () => {
    const message = "translation failed: TranslationError: connection refused";
    expect(classifyEngineLog("error", message, { isTranslationServerLog: true, guideShown: true }).reason).toBe("covered_by_guide");
    expect(classifyEngineLog("error", message, { isTranslationServerLog: true, guideShown: false }).action).toBe("notify");
  });

  it("shows unknown errors, including ones that only contain a known phrase", () => {
    expect(classifyEngineLog("error", "cannot save settings: disk full", plain)).toEqual({ action: "notify", reason: "unknown_error" });
    expect(classifyEngineLog("error", "retrying: download of base failed", plain).action).toBe("notify");
    expect(classifyEngineLog("error", "download of base failed twice", plain).action).toBe("notify");
  });
});
