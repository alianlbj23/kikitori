import { describe, expect, it } from "vitest";

import { t } from "./i18n";
import {
  OVERLAY_STATUSES,
  interruptedByBridge,
  interruptedByStatus,
  overlayStatus,
  overlayStatusKey,
  parseOverlayStatus,
  restartedMidSession,
} from "./session-health";

describe("interruptions", () => {
  it("counts an engine that leaves ready during a session, not one that restarts while idle", () => {
    expect(interruptedByBridge(true, "restarting")).toBe(true);
    expect(interruptedByBridge(true, "failed")).toBe(true);
    expect(interruptedByBridge(false, "restarting")).toBe(false);
    expect(interruptedByBridge(true, "ready")).toBe(false);
  });

  it("offers 開始 again only when the engine restarted itself (a failed engine needs 重新啟動)", () => {
    expect(restartedMidSession(true, "restarting")).toBe(true);
    expect(restartedMidSession(true, "failed")).toBe(false);
    expect(restartedMidSession(false, "restarting")).toBe(false);
  });

  it("counts an error of a running session, not one while loading or idle", () => {
    expect(interruptedByStatus("running", "error")).toBe(true);
    expect(interruptedByStatus("loading", "error")).toBe(false);
    expect(interruptedByStatus("running", "idle")).toBe(false);
  });
});

describe("overlayStatus", () => {
  const quiet = { interrupted: false, behind: false };

  it("is hidden when all is well", () => {
    expect(overlayStatus({ sessionState: "idle", ...quiet })).toBe("none");
    expect(overlayStatus({ sessionState: "running", ...quiet })).toBe("none");
  });

  it("says loading, then cannot keep up while running", () => {
    expect(overlayStatus({ sessionState: "loading", ...quiet })).toBe("loading");
    expect(overlayStatus({ sessionState: "running", interrupted: false, behind: true })).toBe("behind");
  });

  it("keeps saying subtitles stopped until the next start", () => {
    expect(overlayStatus({ sessionState: "idle", interrupted: true, behind: false })).toBe("interrupted");
    expect(overlayStatus({ sessionState: "error", interrupted: true, behind: false })).toBe("interrupted");
    // A new session clears the flag in main.ts; loading wins meanwhile anyway.
    expect(overlayStatus({ sessionState: "loading", interrupted: true, behind: false })).toBe("loading");
  });

  it("has a sentence for every visible state and none for hidden", () => {
    expect(overlayStatusKey("none")).toBeNull();
    for (const s of OVERLAY_STATUSES.filter((x) => x !== "none")) {
      const key = overlayStatusKey(s);
      expect(key && t(key).trim(), s).toBeTruthy();
    }
  });

  it("hides the line for values it does not know", () => {
    expect(parseOverlayStatus("behind")).toBe("behind");
    expect(parseOverlayStatus("exploded")).toBe("none");
    expect(parseOverlayStatus(undefined)).toBe("none");
  });
});
