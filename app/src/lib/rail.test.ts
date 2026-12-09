import { afterEach, describe, expect, it } from "vitest";

import { setLocale } from "./i18n";
import {
  deviceMenuView,
  handsFreeAdvice,
  pendingHandsFreeReminder,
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
    // The name the user gave the compute host goes in front of its address.
    const named: ComputeSettings = { ...remote, host_label: "實驗室 GX10" };
    expect(railSummary({ mode: "interpret", settings: ja, deviceName: "Mic", compute: named, rttMs: 12.4 })[2]).toBe(
      "運算：由 實驗室 GX10（192.168.1.5） 處理・延遲 12 ms",
    );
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
    { id: "spk", name: "喇叭 (Realtek High Definition Audio)", kind: "loopback", is_default: true, hands_free: false, stereo_device_id: null },
    { id: "hdmi", name: "HDMI", kind: "loopback", is_default: false, hands_free: false, stereo_device_id: null },
    { id: "mic", name: "Mic", kind: "microphone", is_default: true, hands_free: false, stereo_device_id: null },
  ];

  it("labels the default entry with the device's own name and says it is the default below (X-13)", () => {
    const view = deviceMenuView("media", devices, null, "windows");
    expect(view.defaultLabel).toBe("喇叭 (Realtek High Definition Audio)");
    expect(view.hint).toBe("使用系統預設的裝置。影片翻譯會擷取電腦正在播放的聲音。");
    expect(view.defaultLabel).not.toMatch(/預設/);
  });

  it("explains the source only when a device is chosen, and warns when it is gone", () => {
    expect(deviceMenuView("media", devices, "hdmi", "windows").hint).toBe("影片翻譯會擷取電腦正在播放的聲音。");
    expect(deviceMenuView("media", devices, "gone", "windows").hint).toBe("先前選擇的裝置目前找不到，會改用系統預設。");
  });

  it("falls back to 「系統預設」 when the system names no default", () => {
    expect(deviceMenuView("interpret", [], null, "windows").defaultLabel).toBe("系統預設");
  });

  it("lists the devices of the mode as the menu's options", () => {
    expect(deviceMenuView("media", devices, null, "windows").options).toEqual([
      { id: "spk", label: "喇叭 (Realtek High Definition Audio)" },
      { id: "hdmi", label: "HDMI" },
    ]);
  });

  it("names the Mac system-audio source in the interface language, not the engine's English", () => {
    const mac: DeviceInfo = {
      id: "screencapturekit:loopback:system",
      name: "System audio (ScreenCaptureKit)",
      kind: "loopback",
      is_default: true,
      hands_free: false,
      stereo_device_id: null,
    };
    const view = deviceMenuView("media", [mac], null, "mac");
    expect(view.defaultLabel).toBe("系統聲音");
    expect(view.options).toEqual([{ id: mac.id, label: "系統聲音" }]);
    expect(sourceLabel(mac)).toBe("系統聲音");
    expect(sourceLabel(devices[1]!)).toBe("HDMI");
  });
});

describe("deviceMenuView with a Bluetooth headset", () => {
  const stereo: DeviceInfo = {
    id: "stereo",
    name: "耳機 (WH-1000XM5) [Loopback]",
    kind: "loopback",
    is_default: false,
    hands_free: false,
    stereo_device_id: null,
  };
  const handsFree: DeviceInfo = {
    id: "hf",
    name: "耳機 (WH-1000XM5 Hands-Free) [Loopback]",
    kind: "loopback",
    is_default: false,
    hands_free: true,
    stereo_device_id: "stereo",
  };
  const btMic: DeviceInfo = {
    id: "btmic",
    name: "耳機 (WH-1000XM5)",
    kind: "microphone",
    is_default: true,
    hands_free: true,
    stereo_device_id: null,
  };
  const devices = [stereo, handsFree, btMic];
  const lonely = [{ ...handsFree, is_default: true, stereo_device_id: null }];

  it("warns next to hands-free endpoints, naming the stereo endpoint to choose instead", () => {
    expect(deviceMenuView("media", devices, null, "windows").options).toEqual([
      { id: "stereo", label: "耳機 (WH-1000XM5) [Loopback]" },
      { id: "hf", label: "耳機 (WH-1000XM5 Hands-Free) [Loopback]（會讓藍牙耳機變成通話音質，改選「耳機 (WH-1000XM5)」）" },
    ]);
    expect(deviceMenuView("media", lonely, null, "windows").options).toEqual([
      { id: "hf", label: "耳機 (WH-1000XM5 Hands-Free) [Loopback]（會讓藍牙耳機變成通話音質）" },
    ]);
    expect(deviceMenuView("interpret", devices, null, "windows").options).toEqual([
      { id: "btmic", label: "耳機 (WH-1000XM5)（會讓藍牙耳機變成通話音質）" },
    ]);
  });

  it("tells how to change the Windows output to the stereo endpoint by its name", () => {
    const defaultHf = [stereo, { ...handsFree, is_default: true }];
    expect(deviceMenuView("media", defaultHf, null, "windows").hint).toBe(
      "使用系統預設的裝置。Windows 的預設播放裝置（或你選的來源）是藍牙耳機的通話端點，所以耳機變成通話音質。請到「設定 › 系統 › 音效 › 輸出」改成「耳機 (WH-1000XM5)」，再回來選它。",
    );
    expect(deviceMenuView("media", devices, "stereo", "windows").hint).toBe("影片翻譯會擷取電腦正在播放的聲音。");
  });

  it("only asks to choose the stereo endpoint in the menu when the hands-free one was chosen there", () => {
    expect(deviceMenuView("media", devices, "hf", "windows").hint).toBe(
      "你選的來源是藍牙耳機的通話端點，會讓耳機變成通話音質。請在上面的選單改選「耳機 (WH-1000XM5)」。",
    );
  });

  it("still sends a chosen hands-free endpoint to the Windows setting when it is also the default", () => {
    // The video plays on the default: choosing the stereo endpoint alone would record nothing.
    const defaultHf = [stereo, { ...handsFree, is_default: true }];
    expect(deviceMenuView("media", defaultHf, "hf", "windows").hint).toMatch(/^Windows 的預設播放裝置/);
  });

  it("describes the stereo endpoint without a name when the headset has none", () => {
    expect(deviceMenuView("media", lonely, null, "windows").hint).toBe(
      "使用系統預設的裝置。Windows 的預設播放裝置（或你選的來源）是藍牙耳機的通話端點，所以耳機變成通話音質。請到「設定 › 系統 › 音效 › 輸出」改成同一副耳機不含 Hands-Free 的那個裝置，再回來選它。",
    );
  });

  it("asks for the A2DP profile on Linux", () => {
    expect(deviceMenuView("media", [stereo, { ...handsFree, is_default: true }], "hf", "linux").hint).toBe(
      "系統的預設播放裝置（或你選的來源）是藍牙耳機的通話端點，所以耳機變成通話音質。請在系統的音效設定把這副耳機切換成 A2DP 設定檔（高音質播放），再回來選它。",
    );
  });

  it("warns on the default entry when the default itself is hands-free", () => {
    const view = deviceMenuView("media", [stereo, { ...handsFree, is_default: true }], null, "windows");
    expect(view.defaultLabel).toBe(
      "耳機 (WH-1000XM5 Hands-Free) [Loopback]（會讓藍牙耳機變成通話音質，改選「耳機 (WH-1000XM5)」）",
    );
    expect(view.hint).toMatch(/^使用系統預設的裝置。Windows 的預設播放裝置/);
  });

  it("advises another microphone for a Bluetooth one", () => {
    expect(deviceMenuView("interpret", devices, "btmic", "windows").hint).toBe(
      "用藍牙耳機的麥克風會讓耳機變成通話音質，建議改用內建或有線麥克風。",
    );
  });

  it("keeps saying a missing device is missing", () => {
    expect(deviceMenuView("media", lonely, "gone", "windows").hint).toBe("先前選擇的裝置目前找不到，會改用系統預設。");
  });

  it("speaks the interface language", () => {
    setLocale("en");
    expect(deviceMenuView("media", devices, "hf", "windows").options[1]?.label).toBe(
      "耳機 (WH-1000XM5 Hands-Free) [Loopback] (turns Bluetooth headphones into call quality; choose “耳機 (WH-1000XM5)”)",
    );
  });
});

describe("handsFreeAdvice", () => {
  const handsFree: DeviceInfo = {
    id: "hf",
    name: "Headset (WH-1000XM4 Hands-Free AG Audio) [Loopback]",
    kind: "loopback",
    is_default: true,
    hands_free: true,
    stereo_device_id: "st",
  };
  const stereo: DeviceInfo = {
    id: "st",
    name: "Headphones (WH-1000XM4 Stereo) [loopback]",
    kind: "loopback",
    is_default: false,
    hands_free: false,
    stereo_device_id: null,
  };

  it("drops the [Loopback] suffix from the name it suggests", () => {
    expect(handsFreeAdvice([handsFree, stereo], handsFree, "windows")).toContain("「Headphones (WH-1000XM4 Stereo)」");
  });

  it("falls back to the unnamed advice when the stereo endpoint is not listed", () => {
    expect(handsFreeAdvice([handsFree], handsFree, "windows")).toContain("不含 Hands-Free 的那個裝置");
  });

  it("names the stereo endpoint to choose in the menu for a chosen, non-default hands-free endpoint", () => {
    const chosen = { ...handsFree, is_default: false };
    expect(handsFreeAdvice([chosen, stereo], chosen, "windows", true)).toBe(
      "你選的來源是藍牙耳機的通話端點，會讓耳機變成通話音質。請在上面的選單改選「Headphones (WH-1000XM4 Stereo)」。",
    );
    expect(handsFreeAdvice([chosen], chosen, "windows", true)).toContain("不含 Hands-Free 的那個裝置");
    expect(handsFreeAdvice([handsFree, stereo], handsFree, "windows", true)).toMatch(/^Windows 的預設播放裝置/);
  });

  it("uses the A2DP wording off Windows, macOS included", () => {
    expect(handsFreeAdvice([handsFree, stereo], handsFree, "mac")).toContain("A2DP");
    expect(handsFreeAdvice([handsFree, stereo], handsFree, "linux")).toContain("A2DP");
  });
});

describe("pendingHandsFreeReminder", () => {
  const btMic: DeviceInfo = {
    id: "btmic",
    name: "Headset (AirPods)",
    kind: "microphone",
    is_default: false,
    hands_free: true,
    stereo_device_id: null,
  };
  const builtin: DeviceInfo = {
    id: "builtin",
    name: "Microphone",
    kind: "microphone",
    is_default: true,
    hands_free: false,
    stereo_device_id: null,
  };
  const output: DeviceInfo = {
    id: "hf",
    name: "Headset (AirPods Hands-Free) [Loopback]",
    kind: "loopback",
    is_default: true,
    hands_free: true,
    stereo_device_id: null,
  };
  const devices = [btMic, builtin, output];

  it("names the hands-free device the mode would use, once", () => {
    expect(pendingHandsFreeReminder("interpret", devices, "btmic", new Set())).toBe("btmic");
    expect(pendingHandsFreeReminder("interpret", devices, "btmic", new Set(["btmic"]))).toBeNull();
    expect(pendingHandsFreeReminder("media", devices, null, new Set())).toBe("hf");
    expect(pendingHandsFreeReminder("media", devices, null, new Set(["hf"]))).toBeNull();
  });

  it("checks the default device when none is chosen or the chosen one is gone", () => {
    const defaultBt = [{ ...btMic, is_default: true }, { ...builtin, is_default: false }];
    expect(pendingHandsFreeReminder("interpret", defaultBt, null, new Set())).toBe("btmic");
    expect(pendingHandsFreeReminder("interpret", defaultBt, "gone", new Set())).toBe("btmic");
    expect(pendingHandsFreeReminder("interpret", devices, null, new Set())).toBeNull();
  });

  it("stays quiet for other devices", () => {
    expect(pendingHandsFreeReminder("interpret", devices, "builtin", new Set())).toBeNull();
    expect(pendingHandsFreeReminder("interpret", [], null, new Set())).toBeNull();
    expect(pendingHandsFreeReminder("media", [{ ...output, hands_free: false }], null, new Set())).toBeNull();
  });

  it("waits for the settings: the chosen device is not known yet", () => {
    const defaultBt = [{ ...btMic, is_default: true }, { ...builtin, is_default: false }];
    expect(pendingHandsFreeReminder("interpret", defaultBt, undefined, new Set())).toBeNull();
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
