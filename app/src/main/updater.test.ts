import { beforeEach, describe, expect, it, vi } from "vitest";

const calls: string[] = [];

vi.mock("@tauri-apps/plugin-process", () => ({
  relaunch: vi.fn(async () => void calls.push("relaunch")),
}));

vi.mock("../lib/api", () => ({
  api: {
    updateCheck: vi.fn(async () => ({ version: "0.6.0", currentVersion: "0.5.0", notes: null })),
    updateDownload: vi.fn(async () => void calls.push("download")),
    updateInstall: vi.fn(async () => void calls.push("install")),
  },
  describeError: (e: unknown) => String(e),
}));

import { api } from "../lib/api";
import { checkForUpdate, type UpdateUi } from "./updater";

interface Recorded {
  ui: UpdateUi;
  offers: (() => Promise<void>)[];
  restarts: (() => Promise<void>)[];
  failures: string[];
  answers: boolean[];
}

/** An UpdateUi that records what it is told; `answers` are beforeQuit's replies in order. */
function recordingUi(answers: boolean[] = []): Recorded {
  const r: Recorded = { offers: [], restarts: [], failures: [], answers, ui: undefined as unknown as UpdateUi };
  r.ui = {
    offer: (_version, _notes, install) => void r.offers.push(install),
    progress: () => {},
    installed: (_version, restart) => void r.restarts.push(restart),
    failed: (message) => void r.failures.push(message),
    beforeQuit: async () => {
      calls.push("beforeQuit");
      return r.answers.shift() ?? true;
    },
  };
  return r;
}

beforeEach(() => {
  calls.length = 0;
  vi.mocked(api.updateDownload).mockImplementation(async () => void calls.push("download"));
});

describe("checkForUpdate on Windows (installing quits at once)", () => {
  it("saves and asks after the download and before installing", async () => {
    const r = recordingUi([true]);
    expect(await checkForUpdate(r.ui, true, "windows")).toBe("0.6.0");
    await r.offers[0]?.();
    expect(calls).toEqual(["download", "beforeQuit", "install"]);
  });

  it("does not install when the user stays, and offers it again without downloading twice", async () => {
    const r = recordingUi([false, true]);
    await checkForUpdate(r.ui, true, "windows");
    await r.offers[0]?.();
    expect(calls).toEqual(["download", "beforeQuit"]);
    expect(r.offers).toHaveLength(2);
    await r.offers[1]?.();
    expect(calls).toEqual(["download", "beforeQuit", "beforeQuit", "install"]);
  });
});

describe("checkForUpdate on macOS and Linux (the restart quits)", () => {
  it("installs without asking, then saves and asks before relaunching", async () => {
    const r = recordingUi([false, true]);
    await checkForUpdate(r.ui, true, "mac");
    await r.offers[0]?.();
    expect(calls).toEqual(["download", "install"]);
    await r.restarts[0]?.();
    // The user stayed: no relaunch.
    expect(calls).toEqual(["download", "install", "beforeQuit"]);
    await r.restarts[0]?.();
    expect(calls).toEqual(["download", "install", "beforeQuit", "beforeQuit", "relaunch"]);
  });
});

describe("checkForUpdate failures", () => {
  it("reports a failed download and installs nothing", async () => {
    vi.mocked(api.updateDownload).mockRejectedValueOnce(new Error("offline"));
    const r = recordingUi();
    await checkForUpdate(r.ui, true, "windows");
    await r.offers[0]?.();
    expect(r.failures).toHaveLength(1);
    expect(calls).not.toContain("install");
    expect(calls).not.toContain("beforeQuit");
  });
});
