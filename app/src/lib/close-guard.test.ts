import { describe, expect, it } from "vitest";

import {
  closeGuardNeeded,
  prepareToQuit,
  remoteUnsubmitted,
  unsavedAtQuit,
  type CloseGuardInput,
  type QuitSteps,
  type UnsavedItem,
} from "./close-guard";

const CLEAN: CloseGuardInput = {
  unappliedSections: 0,
  uncommittedFields: 0,
  failedFields: 0,
  savesInFlight: false,
  sessionInfoUnsaved: false,
  remoteUnsubmitted: false,
  sessionEndWaiting: false,
  clearUndoWaitingSave: false,
  storageMoving: false,
};

describe("closeGuardNeeded", () => {
  it("lets the window close at once when nothing is waiting", () => {
    expect(closeGuardNeeded(CLEAN)).toBe(false);
  });

  it("guards every kind of work that quitting would drop", () => {
    const cases: Partial<CloseGuardInput>[] = [
      { unappliedSections: 1 },
      { uncommittedFields: 2 },
      { failedFields: 1 },
      { savesInFlight: true },
      // 本場資訊 is saved 800 ms after the last keystroke: closing within that time must wait.
      { sessionInfoUnsaved: true },
      // The compute host address is saved only when submitted.
      { remoteUnsubmitted: true },
      { sessionEndWaiting: true },
      { clearUndoWaitingSave: true },
      // Closing stops a move of the downloads (nothing is lost, but it starts over).
      { storageMoving: true },
    ];
    for (const patch of cases) expect(closeGuardNeeded({ ...CLEAN, ...patch }), JSON.stringify(patch)).toBe(true);
  });
});

describe("remoteUnsubmitted", () => {
  it("is the address form typed into and different from what is saved", () => {
    expect(remoteUnsubmitted(false, true)).toBe(false);
    expect(remoteUnsubmitted(true, true)).toBe(true);
    // Typed back to the saved value: nothing would be lost.
    expect(remoteUnsubmitted(true, false)).toBe(false);
    // No saved settings to compare with: what was typed is all there is.
    expect(remoteUnsubmitted(true, null)).toBe(true);
  });
});

describe("unsavedAtQuit", () => {
  it("is empty when everything was saved", () => {
    expect(
      unsavedAtQuit({ failedFields: [], savingFields: [], sessionInfoUnsaved: false, remoteUnsubmitted: false, storageMoving: false }),
    ).toEqual([]);
  });

  it("lists failed and still-saving fields once each, then 本場資訊, then the compute host", () => {
    const items = unsavedAtQuit({
      failedFields: ["font_size", "base_url"],
      savingFields: ["base_url", "max_lines"],
      sessionInfoUnsaved: true,
      remoteUnsubmitted: true,
      storageMoving: true,
    });
    expect(items).toEqual<UnsavedItem[]>([
      { kind: "field", field: "font_size" },
      { kind: "field", field: "base_url" },
      { kind: "field", field: "max_lines" },
      { kind: "session_info" },
      { kind: "remote" },
      { kind: "storage_move" },
    ]);
  });
});

/** Steps that record what ran; each can be overridden. */
function steps(over: Partial<QuitSteps> = {}): { steps: QuitSteps; log: string[] } {
  const log: string[] = [];
  const base: QuitSteps = {
    saveNow: async () => void log.push("save"),
    settleUnapplied: async () => (log.push("unapplied"), true),
    unsaved: () => (log.push("unsaved"), []),
    confirmUnsaved: async (items) => (log.push(`confirm:${items.length}`), true),
    finishAutoSave: async () => void log.push("autosave"),
    confirmAfterError: async () => (log.push("error-asked"), true),
    logError: (message) => void log.push(`log:${message}`),
  };
  return { steps: { ...base, ...over }, log };
}

describe("prepareToQuit", () => {
  it("saves, settles the sections, finishes the auto-save and quits when nothing is left", async () => {
    const { steps: s, log } = steps();
    expect(await prepareToQuit(s)).toBe("quit");
    expect(log).toEqual(["save", "unapplied", "unsaved", "autosave"]);
  });

  it("stays when the user keeps the window for the sections waiting for 套用", async () => {
    const { steps: s, log } = steps({ settleUnapplied: async () => false });
    expect(await prepareToQuit(s)).toBe("stay");
    expect(log).toEqual(["save"]);
  });

  it("lists what could not be saved and quits only when the user says so", async () => {
    const items: UnsavedItem[] = [{ kind: "field", field: "font_size" }, { kind: "remote" }];
    const asked: UnsavedItem[][] = [];
    const stay = steps({ unsaved: () => items, confirmUnsaved: async (i) => (asked.push([...i]), false) });
    expect(await prepareToQuit(stay.steps)).toBe("stay");
    expect(asked).toEqual([items]);
    expect(stay.log).not.toContain("autosave");
    const close = steps({ unsaved: () => items });
    expect(await prepareToQuit(close.steps)).toBe("quit");
    expect(close.log).toEqual(["save", "unapplied", "confirm:2", "autosave"]);
  });

  it("asks instead of quitting when a step fails, and logs the failure", async () => {
    const failure = new Error("settings.set exploded");
    const seen: unknown[] = [];
    const stay = steps({
      saveNow: async () => {
        throw failure;
      },
      confirmAfterError: async (e) => (seen.push(e), false),
    });
    expect(await prepareToQuit(stay.steps)).toBe("stay");
    expect(seen).toEqual([failure]);
    expect(stay.log.some((l) => l.startsWith("log:"))).toBe(true);
    const close = steps({
      finishAutoSave: async () => {
        throw failure;
      },
    });
    expect(await prepareToQuit(close.steps)).toBe("quit");
    expect(close.log).toContain("error-asked");
  });

  it("quits when it cannot even ask after a failure (a window that cannot close is worse)", async () => {
    const { steps: s, log } = steps({
      unsaved: () => {
        throw new Error("broken");
      },
      confirmAfterError: async () => {
        throw new Error("no dialog");
      },
    });
    expect(await prepareToQuit(s)).toBe("quit");
    expect(log.filter((l) => l.startsWith("log:"))).toHaveLength(2);
  });
});
