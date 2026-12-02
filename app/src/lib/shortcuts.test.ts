import { afterEach, describe, expect, it } from "vitest";

import { setLocale } from "./i18n";
import { formatKeys, platformOf, shortcutNoteView } from "./shortcuts";
import type { ShortcutInfo } from "./types";

afterEach(() => setLocale("zh-TW"));

const WIN = "CommandOrControl+Alt+";
const MAC = "Control+Alt+";

function list(prefix: string, taken: string[] = []): ShortcutInfo[] {
  const actions = [
    ["click_through", "K"],
    ["toggle_translation", "J"],
    ["clear_subtitles", "L"],
    ["say_again", "R"],
    ["pause_subtitles", "P"],
    ["show_history", "H"],
  ] as const;
  return actions.map(([action, key]) => ({ action, keys: `${prefix}${key}`, registered: !taken.includes(action) }));
}

describe("platformOf", () => {
  it("tells the three platforms apart from the WebView's user agent", () => {
    expect(platformOf("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Edg/131.0")).toBe("windows");
    expect(platformOf("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15")).toBe("mac");
    expect(platformOf("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/605.1.15")).toBe("linux");
  });
});

describe("formatKeys", () => {
  it("writes Ctrl+Alt on Windows and Linux, never ⌘", () => {
    expect(formatKeys(`${WIN}K`, "windows")).toBe("Ctrl+Alt+K");
    expect(formatKeys(`${WIN}K`, "linux")).toBe("Ctrl+Alt+K");
    expect(formatKeys("Control+Shift+X", "windows")).toBe("Ctrl+Shift+X");
  });

  it("writes macOS symbols in the platform's order (⌃⌥⇧⌘)", () => {
    expect(formatKeys(`${MAC}K`, "mac")).toBe("⌃⌥K");
    expect(formatKeys("Alt+Control+K", "mac")).toBe("⌃⌥K");
    expect(formatKeys("Command+Shift+K", "mac")).toBe("⇧⌘K");
  });
});

describe("shortcutNoteView", () => {
  const snapshot = (shortcuts: ShortcutInfo[], extra: { shortcuts_enabled?: boolean; shortcuts_pending?: boolean } = {}) => ({
    shortcut: `${WIN}K`,
    shortcut_registered: true,
    shortcuts,
    ...extra,
  });

  it("is one line plus the full list (T6)", () => {
    const view = shortcutNoteView(snapshot(list(WIN)), "windows");
    expect(view?.summary).toBe("鍵盤快速鍵：Ctrl+Alt+K 切換滑鼠穿透，另有 5 個。");
    expect(view?.items).toHaveLength(6);
    expect(view?.items[0]).toBe("開啟滑鼠穿透後，點擊會穿過字幕視窗。按 Ctrl+Alt+K 可隨時切換。");
    expect(view?.items.join("\n")).not.toMatch(/⌘|macOS/);
    expect(view?.problem).toBeNull();
  });

  it("shows the Mac keys on a Mac", () => {
    const view = shortcutNoteView({ ...snapshot(list(MAC)), shortcut: `${MAC}K` }, "mac");
    expect(view?.summary).toBe("鍵盤快速鍵：⌃⌥K 切換滑鼠穿透，另有 5 個。");
    expect(view?.items.join("\n")).not.toMatch(/Ctrl/);
  });

  it("names the 「清除字幕」 shortcut for what it does: it empties the subtitle window only", () => {
    const view = shortcutNoteView(snapshot(list(WIN)), "windows");
    expect(view?.items[2]).toBe("按 Ctrl+Alt+L 清空字幕視窗與 OBS 文字檔上的字幕；字幕紀錄不受影響。");
  });

  it("folds every shortcut another program holds into one line", () => {
    const view = shortcutNoteView(snapshot(list(WIN, ["click_through", "pause_subtitles"])), "windows");
    expect(view?.problem).toBe("Ctrl+Alt+K（滑鼠穿透）、Ctrl+Alt+P（暫停字幕）已被其他程式占用，無法使用。");
  });

  it("says they are off instead of taken when the user turned them off (WP5)", () => {
    const view = shortcutNoteView(snapshot(list(WIN, ["click_through"]), { shortcuts_enabled: false }), "windows");
    expect(view?.problem).toBe("全域快速鍵已關閉。");
  });

  it("says nothing is wrong while Rust still waits for the setting before registering", () => {
    // At launch nothing is registered yet; that is not another program holding the keys.
    const view = shortcutNoteView(snapshot(list(WIN, ["click_through", "toggle_translation"]), { shortcuts_pending: true }), "windows");
    expect(view?.problem).toBeNull();
    expect(view?.summary).toBe("鍵盤快速鍵：Ctrl+Alt+K 切換滑鼠穿透，另有 5 個。");
    // Once applied, a key that could not be registered is reported again.
    const after = shortcutNoteView(snapshot(list(WIN, ["click_through"]), { shortcuts_pending: false }), "windows");
    expect(after?.problem).toBe("Ctrl+Alt+K（滑鼠穿透）已被其他程式占用，無法使用。");
  });

  it("still says they are off when the setting is off, pending or not", () => {
    const view = shortcutNoteView(snapshot(list(WIN, ["click_through"]), { shortcuts_enabled: false, shortcuts_pending: true }), "windows");
    expect(view?.problem).toBe("全域快速鍵已關閉。");
  });

  it("copes with older Rust builds that list only the click-through shortcut outside the list", () => {
    const view = shortcutNoteView(snapshot([]), "windows");
    expect(view?.summary).toBe("鍵盤快速鍵：Ctrl+Alt+K 切換滑鼠穿透，另有 0 個。");
    expect(view?.items).toHaveLength(1);
  });

  it("is nothing before the subtitle window answered", () => {
    expect(shortcutNoteView(null, "windows")).toBeNull();
  });
});
