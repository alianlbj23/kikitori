/**
 * Regression tests for the main window's notices (v0.5 WP1b): the notices
 * main.ts builds (lib/notice-catalog.ts) going through the store and the
 * bar's filters (lib/notices.ts) the way main/notice-bar.ts draws them.
 */

import { afterEach, describe, expect, it } from "vitest";

import { setLocale, t } from "./i18n";
import {
  NOTICE_KEYS,
  SUGGESTION_PAGE,
  downloadDoneNotice,
  downloadFailedNotice,
  engineFailedNotice,
  engineInterruptedNotice,
  engineLogNotice,
  failureNotice,
  fileName,
  gpuReminderNotice,
  handsFreeNoticeKey,
  offerNotice,
  savedFileNotice,
  sessionErrorNotice,
  updateDownloadingNotice,
  updateOfferNotice,
  updateProgressText,
} from "./notice-catalog";
import {
  NOTICE_AUTO_DISMISS_MS,
  NoticeStore,
  barNotices,
  focusAfterRemoval,
  noticeView,
  raw,
  resolveText,
  suggestionsFor,
  type Notice,
} from "./notices";
import type { Timers } from "./session-end";
import engineLogs from "./testdata/engine-logs.json";

function fakeTimers(): Timers & { advance(ms: number): void } {
  let now = 0;
  let next = 1;
  const pending = new Map<number, { at: number; run: () => void }>();
  return {
    set(run, ms) {
      const id = next++;
      pending.set(id, { at: now + ms, run });
      return id;
    },
    clear(id) {
      pending.delete(id);
    },
    advance(ms) {
      now += ms;
      for (const [id, p] of [...pending].sort((a, b) => a[1].at - b[1].at)) {
        if (p.at > now) continue;
        pending.delete(id);
        p.run();
      }
    },
  };
}

const noop = (): void => undefined;
const idle = { page: "transcript", running: false };
const ids = (list: readonly Notice[]): string[] => list.map((n) => n.id);

afterEach(() => setLocale("zh-TW"));

describe("handsFreeNoticeKey", () => {
  it("gives each device its own notice, so one reminder never replaces another", () => {
    expect(handsFreeNoticeKey("wasapi:microphone:a")).not.toBe(handsFreeNoticeKey("wasapi:loopback:a"));
    expect(handsFreeNoticeKey("x")).toBe(handsFreeNoticeKey("x"));
    expect(handsFreeNoticeKey("x").startsWith(NOTICE_KEYS.handsFree)).toBe(true);
  });
});

describe("the notice bar keeps what matters", () => {
  it("never pushes out an error, however many confirmations follow", () => {
    const store = new NoticeStore({ timers: fakeTimers() });
    const failed = store.add(engineFailedNotice("exit code 3", noop));
    for (const model of ["base", "small", "medium", "large-v3", "large-v3-turbo"]) store.add(downloadDoneNotice(model));
    const bar = barNotices(store.list(), idle);
    expect(ids(bar)).toContain(failed);
    expect(bar).toHaveLength(3);
  });

  it("replaces a notice with the same key (one compute-host error, one export confirmation)", () => {
    const store = new NoticeStore({ timers: fakeTimers() });
    store.add(sessionErrorNotice("remote_unreachable", raw("unreachable")));
    store.add(sessionErrorNotice("remote_not_paired", raw("not paired")));
    store.add(savedFileNotice("export.saved", "C:\\a\\one.srt", noop));
    store.add(savedFileNotice("export.savedAuto", "C:\\a\\two.srt", noop));
    expect(store.list().filter((n) => n.key === NOTICE_KEYS.remoteError)).toHaveLength(1);
    expect(store.list().filter((n) => n.key === NOTICE_KEYS.export)).toHaveLength(1);
    expect(resolveText(store.byKey(NOTICE_KEYS.remoteError)!.text)).toBe("not paired");
  });

  it("shows a failing action once (the latest failure), and its reason in the current language", () => {
    const store = new NoticeStore({ timers: fakeTimers() });
    let reason = "first";
    store.add(failureNotice("error.export", () => reason));
    store.add(failureNotice("error.export", () => reason));
    store.add(failureNotice("error.downloadModel", () => reason, { model: "base" }));
    store.add(failureNotice("error.downloadModel", () => reason, { model: "small" }));
    expect(store.list()).toHaveLength(3);
    reason = "second";
    expect(resolveText(store.list()[0]!.text)).toContain("second");
  });

  it("hides what can wait while subtitles run and shows it again after they stop; errors stay", () => {
    const store = new NoticeStore({ timers: fakeTimers() });
    const update = store.add(updateOfferNotice("0.5.0", [], noop));
    const interrupted = store.add(engineInterruptedNotice(noop));
    expect(ids(barNotices(store.list(), { page: "transcript", running: true }))).toEqual([interrupted]);
    // Still there, not removed: it comes back once subtitles stop.
    expect(store.get(update)).not.toBeNull();
    expect(ids(barNotices(store.list(), idle))).toEqual([interrupted, update]);
  });

  it("leaves download results to the models page's own rows, and suggestions to its card and the nav dot", () => {
    const store = new NoticeStore({ timers: fakeTimers() });
    const failed = store.add(downloadFailedNotice(raw("large-v3"), "RuntimeError: simulated network failure", () => "network", noop));
    const done = store.add(downloadDoneNotice("base"));
    const gpu = store.add(gpuReminderNotice(noop, noop, noop));
    const offer = store.add(offerNotice("abc123", () => "better", noop, noop, noop));
    const models = { page: SUGGESTION_PAGE, running: false };
    expect(ids(barNotices(store.list(), models))).toEqual([]);
    expect(ids(barNotices(store.list(), idle))).toEqual([done, failed]);
    expect(ids(suggestionsFor(store.list(), SUGGESTION_PAGE))).toEqual([offer, gpu]);
    expect(suggestionsFor(store.list(), "transcript")).toEqual([]);
  });

  it("a failed download offers to download it again (N3)", () => {
    const store = new NoticeStore({ timers: fakeTimers() });
    let again = 0;
    const id = store.add(downloadFailedNotice(raw("large-v3"), "x", () => "network", () => (again += 1)));
    const notice = store.get(id)!;
    expect(notice.actions?.map((a) => [a.id, resolveText(a.label)])).toEqual([["redownload", "重新下載"]]);
    notice.actions![0]!.run();
    expect(again).toBe(1);
    // N9: a space between the model id and the Chinese text.
    expect(resolveText(notice.text)).toBe("large-v3 下載失敗：network");
  });

  it("errors are alerts; the rest is read by the bar's polite live region", () => {
    const store = new NoticeStore({ timers: fakeTimers() });
    const error = store.add(engineInterruptedNotice(noop));
    const confirm = store.add(downloadDoneNotice("base"));
    expect(noticeView(store.get(error)!).role).toBe("alert");
    expect(noticeView(store.get(confirm)!).role).toBeNull();
  });
});

describe("language switch", () => {
  it("draws every part again in the new language, the update notes' label included", () => {
    const store = new NoticeStore({ timers: fakeTimers() });
    const blocks = [
      { kind: "heading", text: "kikitori 0.5.0" },
      { kind: "list", items: ["Faster start"] },
    ] as const;
    const id = store.add(updateOfferNotice("0.5.0", blocks, noop));
    setLocale("zh-TW");
    const zh = noticeView(store.get(id)!);
    expect(zh.text).toBe(t("update.available", { version: "0.5.0" }));
    setLocale("en");
    const en = noticeView(store.get(id)!);
    expect(en.text).toBe(t("update.available", { version: "0.5.0" }));
    expect(en.text).not.toBe(zh.text);
    expect(en.notes?.summary).toBe(t("update.showNotes"));
    expect(en.notes?.summary).not.toBe(zh.notes?.summary);
    // The notes themselves came from the network: drawn as they are, in any language.
    expect(en.notes?.blocks).toBe(zh.notes?.blocks);
    expect(en.actions.map((a) => a.label)).toEqual([t("update.install")]);
  });

  it("keeps the downloading progress keyed to the same notice", () => {
    const store = new NoticeStore({ timers: fakeTimers() });
    store.add(updateOfferNotice("0.5.0", [], noop));
    store.add(updateDownloadingNotice());
    expect(store.update(NOTICE_KEYS.update, { text: updateProgressText(42) })).toBe(true);
    expect(store.list()).toHaveLength(1);
    setLocale("en");
    expect(resolveText(store.list()[0]!.text)).toBe(t("update.progress", { percent: 42 }));
  });
});

describe("closing", () => {
  it("closes confirmations by themselves, but not while the pointer or focus is on them", () => {
    const timers = fakeTimers();
    const store = new NoticeStore({ timers });
    const id = store.add(savedFileNotice("export.saved", "/home/me/2026-12-02 media.srt", noop));
    store.hold(id);
    timers.advance(NOTICE_AUTO_DISMISS_MS * 3);
    expect(store.get(id)).not.toBeNull();
    store.release(id);
    timers.advance(NOTICE_AUTO_DISMISS_MS - 1);
    expect(store.get(id)).not.toBeNull();
    timers.advance(1);
    expect(store.get(id)).toBeNull();
  });

  it("never closes an error by itself", () => {
    const timers = fakeTimers();
    const store = new NoticeStore({ timers });
    const id = store.add(engineInterruptedNotice(noop));
    timers.advance(NOTICE_AUTO_DISMISS_MS * 10);
    expect(store.get(id)).not.toBeNull();
  });

  it("runs onClose only when the user closes it, not when code replaces or removes it", () => {
    const store = new NoticeStore({ timers: fakeTimers() });
    let closed = 0;
    const gpu = () => gpuReminderNotice(noop, noop, () => (closed += 1));
    store.add(gpu());
    store.add(gpu()); // replaced
    store.removeByKey(NOTICE_KEYS.gpuReminder); // the reminder no longer applies
    expect(closed).toBe(0);
    store.close(store.add(gpu()));
    expect(closed).toBe(1);
  });

  it("moves focus from a closed notice to the next one shown, else to the page heading (X-12)", () => {
    const store = new NoticeStore({ timers: fakeTimers() });
    const a = store.add(engineFailedNotice(null, noop));
    const b = store.add(engineInterruptedNotice(noop));
    const shown = ids(barNotices(store.list(), idle)); // [b, a]
    expect(focusAfterRemoval(shown, b)).toEqual({ kind: "notice", id: a });
    expect(focusAfterRemoval([a], a)).toEqual({ kind: "heading" });
  });
});

describe("engine log lines (real engine messages)", () => {
  const plain = { isTranslationServerLog: false, guideShown: false };

  it.each(engineLogs.lines)("$level $message → $expect", (line) => {
    const translation = /^(translation failed|keep-warm request to the translation server failed):/.test(line.message);
    const notice = engineLogNotice(line.level, line.message, { ...plain, isTranslationServerLog: translation });
    expect(notice === null ? "diagnostics" : "notify").toBe(line.expect);
  });

  it("shows an unknown error as one localized sentence with the engine's words under 詳細資料", () => {
    const message = "cannot save settings: [Errno 28] No space left on device";
    const notice = engineLogNotice("error", message, plain)!;
    expect(notice.kind).toBe("error");
    expect(resolveText(notice.text)).toBe(t("notice.engineError"));
    expect(notice.details && resolveText(notice.details)).toBe(message);
  });

  it("lets the translation guide speak for translation-server errors once it is shown", () => {
    const message = "translation failed: TranslationError: cannot reach the translation server";
    expect(engineLogNotice("error", message, { isTranslationServerLog: true, guideShown: true })).toBeNull();
    expect(engineLogNotice("error", message, { isTranslationServerLog: true, guideShown: false })?.key).toBe(
      NOTICE_KEYS.engineTranslationLog,
    );
  });
});

describe("what each notice says", () => {
  it("names only the saved file (T14), with a button for the folder", () => {
    expect(fileName("C:\\Users\\me\\Documents\\kikitori\\transcripts\\2026-12-02 2130 media.srt")).toBe(
      "2026-12-02 2130 media.srt",
    );
    expect(fileName("/home/me/kikitori/glossary.csv")).toBe("glossary.csv");
    expect(fileName("plain.txt")).toBe("plain.txt");
    const notice = savedFileNotice("export.saved", "C:\\Users\\me\\Documents\\x.srt", noop);
    expect(notice.kind).toBe("confirm");
    expect(resolveText(notice.text)).toBe(t("export.saved", { path: "x.srt" }));
    expect(notice.actions?.map((a) => a.id)).toEqual(["open-folder"]);
  });

  it("offers 開始 after the engine restarted mid-session (T4)", () => {
    let started = 0;
    const notice = engineInterruptedNotice(() => (started += 1));
    expect(notice.kind).toBe("error");
    expect(resolveText(notice.text)).toBe(t("engine.interrupted"));
    notice.actions?.find((a) => a.id === "start")?.run();
    expect(started).toBe(1);
  });

  it("files compute-host errors under one key that a role change clears (R9), other session errors apart", () => {
    expect(sessionErrorNotice("remote_unreachable", raw("x")).key).toBe(NOTICE_KEYS.remoteError);
    expect(sessionErrorNotice("device_lost", raw("x")).key).toBe(NOTICE_KEYS.sessionError);
    expect(sessionErrorNotice(null, raw("x")).key).toBe(NOTICE_KEYS.sessionError);
  });

  it("puts the engine's download error under 詳細資料 and the plain sentence in the text (M3)", () => {
    const notice = downloadFailedNotice(raw("large-v3"), "RuntimeError: simulated network failure", () => "the network dropped", noop);
    expect(resolveText(notice.text)).toContain("the network dropped");
    expect(resolveText(notice.text)).not.toContain("RuntimeError");
    expect(notice.details && resolveText(notice.details)).toBe("RuntimeError: simulated network failure");
  });
});
