import { describe, expect, it } from "vitest";

import { SessionEndSave, type Timers } from "./session-end";
import { SessionStatusSeen, runSessionStart } from "./session-start";
import type { EngineState } from "./types";

/** Timers that never fire by themselves (the tests only count saves). */
const idleTimers: Timers = { set: () => 1, clear: () => undefined };

/**
 * The parts of the main window the race touches, with main.ts's rules: the
 * session state, the auto-save at the end of a session, and the engine's
 * status events (which may arrive before `session.start` answers).
 */
function mainWindow() {
  const saves: number[] = [];
  const seen = new SessionStatusSeen();
  const ui = {
    state: "idle" as EngineState,
    sessionId: null as number | null,
    saves,
    seen,
  };
  const end = new SessionEndSave(() => saves.push(ui.sessionId ?? -1), idleTimers);
  const active = (s: EngineState) => s === "running" || s === "loading";
  const setState = (next: EngineState, fromEngine: boolean) => {
    const was = active(ui.state);
    ui.state = next;
    if (was && !active(next)) end.ended(fromEngine);
    else if (fromEngine && !active(next)) end.engineIdle();
  };
  return {
    ui,
    end,
    /** `engine://status` (main.ts subscribe()). */
    status(sessionId: number, next: EngineState) {
      if (ui.sessionId !== null && sessionId < ui.sessionId) return;
      seen.note(sessionId);
      ui.sessionId = sessionId;
      setState(next, true);
    },
    start(request: () => Promise<number | null>) {
      return runSessionStart({
        request,
        seen,
        adopt: (sessionId, loading) => {
          ui.sessionId = sessionId;
          if (loading) setState("loading", false);
        },
      });
    },
  };
}

describe("runSessionStart: the reply and the first status event race", () => {
  it("shows loading when the reply comes first, then follows the engine", async () => {
    const w = mainWindow();
    await w.start(async () => 1);
    expect(w.ui.state).toBe("loading");
    w.status(1, "running");
    expect(w.ui.state).toBe("running");
  });

  it("keeps running when the engine said so before the reply arrived (R1/T7)", async () => {
    const w = mainWindow();
    await w.start(async () => {
      w.status(1, "loading");
      w.status(1, "running");
      return 1;
    });
    expect(w.ui.state).toBe("running");
  });

  it("keeps an error the engine reported before the reply (not stuck on loading)", async () => {
    const w = mainWindow();
    await w.start(async () => {
      w.status(2, "error");
      return 2;
    });
    expect(w.ui.state).toBe("error");
  });

  it("shows loading when the engine sends no session id (nothing to match)", async () => {
    const w = mainWindow();
    await w.start(async () => null);
    expect(w.ui.state).toBe("loading");
  });

  it("does not count a late status of the previous session as the new one's", async () => {
    const w = mainWindow();
    w.status(1, "running");
    w.status(1, "idle");
    await w.start(async () => {
      w.status(1, "idle"); // late, from session 1
      return 2;
    });
    expect(w.ui.state).toBe("loading");
    expect(w.ui.sessionId).toBe(2);
  });

  it("changes nothing when session.start fails, so the last session is not auto-saved again", async () => {
    const w = mainWindow();
    w.status(1, "running");
    w.status(1, "idle");
    expect(w.ui.saves).toEqual([1]);
    await expect(w.start(async () => Promise.reject(new Error("busy")))).rejects.toThrow("busy");
    expect(w.ui.state).toBe("idle");
    expect(w.ui.saves).toEqual([1]);
  });
});

describe("an engine restart (session ids start at 1 again)", () => {
  it("still keeps running when the new engine's first session reports before the reply", async () => {
    const w = mainWindow();
    w.status(3, "running");
    // The engine restarted: main.ts onBridge forgets the old session (id and what was seen).
    w.ui.state = "idle";
    w.ui.sessionId = null;
    w.ui.seen.reset();
    await w.start(async () => {
      w.status(1, "running");
      return 1;
    });
    expect(w.ui.state).toBe("running");
  });

  it("would show loading over running without the reset (the regression it guards)", async () => {
    const seen = new SessionStatusSeen();
    seen.note(3);
    expect(seen.has(1)).toBe(true);
    seen.reset();
    expect(seen.has(1)).toBe(false);
  });
});

describe("SessionStatusSeen", () => {
  it("remembers the newest session that reported a state", () => {
    const seen = new SessionStatusSeen();
    expect(seen.has(1)).toBe(false);
    seen.note(null);
    expect(seen.has(1)).toBe(false);
    seen.note(3);
    expect(seen.has(3)).toBe(true);
    expect(seen.has(4)).toBe(false);
    seen.note(2);
    expect(seen.has(3)).toBe(true);
  });
});
