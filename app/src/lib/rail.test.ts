import { afterEach, describe, expect, it } from "vitest";

import { setLocale } from "./i18n";
import {
  deviceMenuView,
  modeNoteText,
  railSummary,
  scrollHints,
  sessionInfoPreview,
  sourceLabel,
  type LanguageSettings,
} from "./rail";
import type { ComputeSettings } from "./remote";
import { DEFAULT_SETTINGS } from "./settings";
import type { DeviceInfo } from "./types";

afterEach(() => setLocale("zh-TW"));

const ja: LanguageSettings = {
  source_language: "ja",
  target_language: "zh-TW",
  partner_language: "ja",
  translation: { enabled: true },
};
const local: ComputeSettings = DEFAULT_SETTINGS.compute;

describe("modeNoteText", () => {
  it("says which language becomes which, for both modes", () => {
    expect(modeNoteText("media", ja)).toBe("日文譯成繁體中文");
    expect(modeNoteText("media", { ...ja, source_language: "auto" })).toBe("自動偵測語言，譯成繁體中文");
    expect(modeNoteText("media", { ...ja, translation: { enabled: false } })).toBe("日文（只顯示原文）");
    expect(modeNoteText("interpret", ja)).toBe("繁體中文與日文互譯");
  });
});

describe("railSummary", () => {
  it("folds the locked settings into three short lines while subtitles run", () => {
    expect(railSummary({ mode: "media", settings: ja, deviceName: "喇叭 (Realtek)", compute: local, rttMs: null })).toEqual([
      "影片翻譯：日文譯成繁體中文",
      "聲音：喇叭 (Realtek)",
      "運算：只用這台電腦",
    ]);
  });

  it("names the compute host and the round trip on a remote session", () => {
    const remote: ComputeSettings = { ...local, mode: "remote", host: "192.168.1.5", port: 47100 };
    const lines = railSummary({ mode: "interpret", settings: ja, deviceName: "Mic", compute: remote, rttMs: 12.4 });
    expect(lines[0]).toBe("即時口譯：繁體中文與日文互譯");
    expect(lines[2]).toBe("運算：由 192.168.1.5 處理・延遲 12 ms");
    expect(railSummary({ mode: "interpret", settings: ja, deviceName: "Mic", compute: remote, rttMs: null })[2]).toBe(
      "運算：由 192.168.1.5 處理",
    );
    // N5: while the link is down the last latency is history.
    expect(
      railSummary({ mode: "interpret", settings: ja, deviceName: "Mic", compute: remote, rttMs: 1, reconnecting: true })[2],
    ).toBe("運算：由 192.168.1.5 處理・重新連線中");
  });

  it("follows the interface language", () => {
    setLocale("en");
    expect(railSummary({ mode: "media", settings: ja, deviceName: "Speakers", compute: local, rttMs: null })[1]).toBe(
      "Sound: Speakers",
    );
  });
});

describe("sessionInfoPreview", () => {
  it("says the box is empty, or shows the first characters on one line", () => {
    expect(sessionInfoPreview("")).toBe("未填");
    expect(sessionInfoPreview("  \n ")).toBe("未填");
    expect(sessionInfoPreview("主播 兎田ぺこら")).toBe("主播 兎田ぺこら");
    expect(sessionInfoPreview("主播 兎田ぺこら、遊戲 Minecraft")).toBe("主播 兎田ぺこら、遊戲…");
    expect(sessionInfoPreview("a\nb")).toBe("a b");
  });
});

describe("deviceMenuView", () => {
  const devices: DeviceInfo[] = [
    { id: "spk", name: "喇叭 (Realtek High Definition Audio)", kind: "loopback", is_default: true },
    { id: "hdmi", name: "HDMI", kind: "loopback", is_default: false },
    { id: "mic", name: "Mic", kind: "microphone", is_default: true },
  ];

  it("labels the default entry with the device's own name and says it is the default below (X-13)", () => {
    const view = deviceMenuView("media", devices, null);
    expect(view.defaultLabel).toBe("喇叭 (Realtek High Definition Audio)");
    expect(view.hint).toBe("使用系統預設的裝置。影片翻譯會擷取電腦正在播放的聲音。");
    expect(view.defaultLabel).not.toMatch(/預設/);
  });

  it("explains the source only when a device is chosen, and warns when it is gone", () => {
    expect(deviceMenuView("media", devices, "hdmi").hint).toBe("影片翻譯會擷取電腦正在播放的聲音。");
    expect(deviceMenuView("media", devices, "gone").hint).toBe("先前選擇的裝置目前找不到，會改用系統預設。");
  });

  it("falls back to 「系統預設」 when the system names no default", () => {
    expect(deviceMenuView("interpret", [], null).defaultLabel).toBe("系統預設");
  });

  it("names the Mac system-audio source in the interface language, not the engine's English", () => {
    const mac: DeviceInfo = {
      id: "screencapturekit:loopback:system",
      name: "System audio (ScreenCaptureKit)",
      kind: "loopback",
      is_default: true,
    };
    expect(deviceMenuView("media", [mac], null).defaultLabel).toBe("系統聲音");
    expect(sourceLabel(mac)).toBe("系統聲音");
    expect(sourceLabel(devices[1]!)).toBe("HDMI");
  });
});

describe("scrollHints", () => {
  it("says which edges hide content", () => {
    expect(scrollHints({ scrollTop: 0, scrollHeight: 300, clientHeight: 300 })).toEqual({ above: false, below: false });
    expect(scrollHints({ scrollTop: 0, scrollHeight: 600, clientHeight: 300 })).toEqual({ above: false, below: true });
    expect(scrollHints({ scrollTop: 150, scrollHeight: 600, clientHeight: 300 })).toEqual({ above: true, below: true });
    expect(scrollHints({ scrollTop: 300, scrollHeight: 600, clientHeight: 300 })).toEqual({ above: true, below: false });
  });

  it("ignores fractional pixels at the ends", () => {
    expect(scrollHints({ scrollTop: 1, scrollHeight: 600.5, clientHeight: 300 })).toEqual({ above: false, below: true });
    expect(scrollHints({ scrollTop: 299.5, scrollHeight: 600, clientHeight: 300 })).toEqual({ above: true, below: false });
  });
});
