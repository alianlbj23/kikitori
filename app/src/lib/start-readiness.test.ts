import { afterEach, describe, expect, it } from "vitest";

import { setLocale, t } from "./i18n";
import type { ComputeSettings } from "./remote";
import { DEFAULT_SETTINGS } from "./settings";
import { startNoteView, startReadiness, type StartReadinessInput } from "./start-readiness";

const local: ComputeSettings = DEFAULT_SETTINGS.compute;
const remote = (host: string): ComputeSettings => ({ ...local, mode: "remote", host, port: 7860 });
const serving: ComputeSettings = { ...local, server_enabled: true };

function input(extra: Partial<StartReadinessInput> = {}): StartReadinessInput {
  return {
    bridgePhase: "ready",
    sessionActive: false,
    startFlowActive: false,
    compute: local,
    servingOther: false,
    hostInfoCode: null,
    storageMoving: false,
    storageUnavailable: false,
    ...extra,
  };
}

describe("startReadiness", () => {
  it("waits for a move of the downloads, which ends by itself", () => {
    expect(startReadiness(input({ storageMoving: true }))).toEqual({ canPress: false, reason: "storage_moving", action: null });
    // Stopping is never blocked.
    expect(startReadiness(input({ storageMoving: true, sessionActive: true })).canPress).toBe(true);
  });

  it("points to the storage settings when the chosen folder is missing", () => {
    expect(startReadiness(input({ storageUnavailable: true }))).toEqual({
      canPress: false,
      reason: "storage_unavailable",
      action: "open_storage_settings",
    });
    // Another computer does the work: this computer's folder does not matter.
    expect(startReadiness(input({ storageUnavailable: true, compute: remote("gpu.local") })).reason).not.toBe("storage_unavailable");
  });

  it("can start when the engine is ready and nothing is in the way", () => {
    expect(startReadiness(input())).toEqual({ canPress: true, reason: null, action: null });
  });

  it("says the engine is still starting, without an action (it finishes by itself)", () => {
    for (const phase of [null, "starting", "restarting"] as const) {
      expect(startReadiness(input({ bridgePhase: phase })), String(phase)).toEqual({
        canPress: false,
        reason: "engine_starting",
        action: null,
      });
    }
  });

  it("offers a restart when the engine failed or was stopped", () => {
    for (const phase of ["failed", "stopped"] as const) {
      expect(startReadiness(input({ bridgePhase: phase }))).toEqual({
        canPress: false,
        reason: "engine_failed",
        action: "restart_engine",
      });
    }
  });

  it("never blocks stopping a session that runs", () => {
    expect(startReadiness(input({ sessionActive: true, bridgePhase: "restarting", servingOther: true })).canPress).toBe(true);
  });

  it("waits while models download for the start (it starts by itself afterwards)", () => {
    expect(startReadiness(input({ startFlowActive: true })).reason).toBe("downloading");
  });

  it("blocks while another computer uses this one, only in the serve role", () => {
    expect(startReadiness(input({ compute: serving, servingOther: true })).reason).toBe("serving_other");
    expect(startReadiness(input({ compute: serving, servingOther: false })).canPress).toBe(true);
  });

  it("needs a compute host address before starting with another computer (R5)", () => {
    expect(startReadiness(input({ compute: remote("") }))).toEqual({
      canPress: false,
      reason: "remote_not_configured",
      action: "open_remote_settings",
    });
  });

  it("offers pairing when the compute host says this computer is not paired", () => {
    expect(startReadiness(input({ compute: remote("192.168.8.236"), hostInfoCode: "remote_not_paired" }))).toEqual({
      canPress: false,
      reason: "remote_not_paired",
      action: "pair",
    });
    // An unreachable host may be back by the time 開始 is pressed: the start itself reports it.
    expect(startReadiness(input({ compute: remote("192.168.8.236"), hostInfoCode: "remote_unreachable" })).canPress).toBe(true);
  });

  it("puts engine problems before the role's", () => {
    expect(startReadiness(input({ bridgePhase: "failed", compute: remote("") })).reason).toBe("engine_failed");
  });
});

describe("startNoteView", () => {
  afterEach(() => setLocale("zh-TW"));

  it("has nothing to say when 開始 can be pressed", () => {
    expect(startNoteView(startReadiness(input()), local)).toBeNull();
  });

  it("names the compute host and the fix", () => {
    setLocale("zh-TW");
    const compute = remote("192.168.8.236");
    const view = startNoteView(startReadiness(input({ compute, hostInfoCode: "remote_not_paired" })), compute);
    expect(view?.text).toContain("192.168.8.236");
    expect(view?.actionLabel).toBe(t("start.action.pair"));
    const named = { ...compute, host_label: "實驗室 GX10" };
    const namedView = startNoteView(startReadiness(input({ compute: named, hostInfoCode: "remote_not_paired" })), named);
    expect(namedView?.text).toContain("實驗室 GX10（192.168.8.236:7860）");
  });

  it("gives every reason a sentence in every tested language", () => {
    for (const locale of ["zh-TW", "en"] as const) {
      setLocale(locale);
      for (const extra of [
        { bridgePhase: "starting" as const },
        { bridgePhase: "failed" as const },
        { startFlowActive: true },
        { compute: serving, servingOther: true },
        { compute: remote("") },
        { compute: remote("h"), hostInfoCode: "remote_not_paired" },
      ]) {
        const i = input(extra);
        const view = startNoteView(startReadiness(i), i.compute);
        expect(view?.text.trim(), JSON.stringify(extra)).toBeTruthy();
      }
    }
  });
});
