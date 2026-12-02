import { describe, expect, it } from "vitest";

import {
  MACOS_PRIVACY_SETTINGS_URLS,
  describeStatus,
  loadingText,
  describeStatusError,
  formatBytes,
  formatMiB,
  formatTimecode,
  htmlLang,
  percent,
  privacySettingsUrl,
  regionNames,
  threadsLabel,
  tierLabel,
} from "./format";
import type { BridgeStatus } from "./types";

const bridge = (phase: BridgeStatus["phase"]): BridgeStatus => ({
  phase,
  detail: null,
  restarts: 0,
  command: null,
  source: null,
  info: null,
});

describe("format", () => {
  it("formats timecodes from 16 kHz sample counts", () => {
    expect(formatTimecode(0)).toBe("0:00");
    expect(formatTimecode(16000 * 75)).toBe("1:15");
    expect(formatTimecode(16000 * 3725)).toBe("1:02:05");
  });

  it("formats sizes and percentages", () => {
    // M7: the number and its unit never break apart (no-break space).
    expect(formatBytes(145_000_000)).toBe("145\u00A0MB");
    expect(formatBytes(1_620_000_000)).toBe("1.6\u00A0GB");
    expect(formatBytes(null)).toBe("未知");
    expect(percent(5, 10)).toBe(50);
    expect(percent(5, 0)).toBe(0);
    expect(percent(20, 10)).toBe(100);
  });

  it("maps languages to safe lang attributes", () => {
    expect(htmlLang("ja")).toBe("ja");
    expect(htmlLang("zh")).toBe("zh-Hant-TW");
    expect(htmlLang("x\" onload")).toBe("");
  });

  it("combines bridge and session state", () => {
    expect(describeStatus(null, "idle").tone).toBe("busy");
    expect(describeStatus(bridge("failed"), "running").tone).toBe("bad");
    expect(describeStatus(bridge("ready"), "running")).toEqual({ label: "正在聆聽", tone: "live" });
    // T2: the loading steps
    expect(loadingText(null)).toBe("正在載入模型…");
    expect(loadingText({ step: "asr_fast", done: 1, total: 2 })).toBe("正在載入模型（1/2：即時字幕模型）…");
    expect(loadingText({ step: "translation", done: 3, total: 3 })).toBe("正在載入模型（3/3：翻譯模型）…");
    expect(loadingText({ step: "something_new", done: 1, total: 2 })).toBe("正在載入模型（1/2）…");
    // N5: a remote session whose compute host is gone is not listening.
    expect(describeStatus(bridge("ready"), "running", true)).toEqual({ label: "重新連線中", tone: "busy" });
    expect(describeStatus(bridge("ready"), "idle", true)).toEqual({ label: "待命中", tone: "quiet" });
    expect(describeStatus(bridge("ready"), "idle").tone).toBe("quiet");
  });
});

describe("hardware wording", () => {
  it("formats MiB from nvidia-smi and the model table", () => {
    expect(formatMiB(8188)).toBe("8.0\u00A0GB");
    expect(formatMiB(600)).toBe("600\u00A0MB");
    expect(formatMiB(null)).toBe("未知");
  });

  it("names tiers and regions, keeping unknown ids visible", () => {
    expect(tierLabel("nvidia_8gb")).toContain("8 GB");
    expect(tierLabel("future_tier")).toBe("future_tier");
    expect(regionNames(["EU", "UK", "KR"])).toBe("歐盟、英國、南韓");
    expect(regionNames(["XX"])).toBe("XX");
  });

  it("treats 0 threads as automatic", () => {
    expect(threadsLabel(0)).toBe("執行緒自動");
    expect(threadsLabel(4)).toBe("4 個執行緒");
  });
});

describe("macOS permission errors (docs/specs/capture.md 權限被拒)", () => {
  it("explains each permission in its own words", () => {
    expect(describeStatusError("screen_recording_permission_denied", "x")).toContain("螢幕與系統錄音");
    expect(describeStatusError("microphone_permission_denied", "x")).toContain("麥克風");
  });

  it("opens the matching System Settings pane, only for those codes", () => {
    expect(privacySettingsUrl("screen_recording_permission_denied")).toBe(
      "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture",
    );
    expect(privacySettingsUrl("microphone_permission_denied")).toBe(
      "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone",
    );
    // Cannot tell which permission: no button.
    expect(privacySettingsUrl("permission_denied")).toBeNull();
    expect(privacySettingsUrl(null)).toBeNull();
  });

  it("only names panes the opener permission allows", async () => {
    const capability = (await import("../../src-tauri/capabilities/main.json")).default as {
      permissions: Array<string | { identifier: string; allow?: Array<{ url?: string }> }>;
    };
    const allowed = capability.permissions
      .flatMap((p) => (typeof p === "string" ? [] : (p.allow ?? [])))
      .map((a) => (a.url ?? "").replace("[?]", "?"));
    for (const url of Object.values(MACOS_PRIVACY_SETTINGS_URLS)) expect(allowed).toContain(url);
  });
});
