/**
 * The left rail's words and its scrolling middle (v0.5 WP1c).
 *
 * Role: pure decisions behind the rail's three parts (fixed top with the
 * navigation, a scrolling middle with the settings, a fixed foot with 開始):
 * the language line under each mode, the one-glance summary that replaces the
 * settings locked while subtitles run, the 「本場資訊」 summary, the sound
 * source menu's label and hint, and whether the middle has more above or below
 * (the fades that say it can scroll). `main.ts` only renders these.
 */

import { languageName, t } from "./i18n";
import { AUTO_LANGUAGE } from "./languages";
import { computeRole, formatHostPort, type ComputeSettings } from "./remote";
import type { Platform } from "./shortcuts";
import type { DeviceInfo, Mode, Settings } from "./types";

/** The part of the settings the language line reads. */
export type LanguageSettings = Pick<Settings, "source_language" | "target_language" | "partner_language"> & {
  readonly translation: Pick<Settings["translation"], "enabled">;
};

/** "日文譯成中文（繁體）", "自動偵測語言，譯成…", "日文（只顯示原文）", "中文與日文互譯". */
export function modeNoteText(mode: Mode, s: LanguageSettings): string {
  const original = !s.translation.enabled;
  const target = languageName(s.target_language);
  if (mode === "media") {
    const auto = s.source_language === AUTO_LANGUAGE;
    const source = auto ? t("language.auto") : languageName(s.source_language);
    if (original) return t("mode.media.noteOriginal", { source });
    return auto ? t("mode.media.noteAuto", { target }) : t("mode.media.note", { source, target });
  }
  const params = { own: target, partner: languageName(s.partner_language) };
  return original ? t("mode.interpret.noteOriginal", params) : t("mode.interpret.note", params);
}

export interface RailSummaryInput {
  readonly mode: Mode;
  readonly settings: LanguageSettings;
  /** The sound source shown in the menu (its option text). */
  readonly deviceName: string;
  readonly compute: ComputeSettings;
  /** Round trip to the compute host while a remote session runs; null otherwise. */
  readonly rttMs: number | null;
  /** The remote session lost its compute host and is reconnecting: the last round trip is history (N5). */
  readonly reconnecting?: boolean;
}

/**
 * While subtitles run, the mode, the sound source and the compute role are
 * locked: the rail folds them into these lines (「影片翻譯：日文譯成中文」,
 * 「聲音：喇叭」, 「運算：只用這台電腦」) so the settings that can still change
 * (說話者標籤, 本場資訊) move up and 停止 stays in sight.
 */
export function railSummary(input: RailSummaryInput): string[] {
  const mode = t(input.mode === "media" ? "mode.media.name" : "mode.interpret.name");
  const lines = [
    t("rail.summaryMode", { mode, languages: modeNoteText(input.mode, input.settings) }),
    t("rail.summaryDevice", { name: input.deviceName }),
  ];
  const c = input.compute;
  const role = computeRole(c);
  if (role === "remote" && c.host !== "") {
    const where = t("compute.hintRemote", { host: formatHostPort(c.host, c.port) });
    lines.push(
      input.reconnecting
        ? t("rail.summaryComputeRtt", { compute: where, rtt: t("modeBar.linkReconnecting") })
        : input.rttMs === null
          ? t("rail.summaryCompute", { compute: where })
          : t("rail.summaryComputeRtt", { compute: where, rtt: t("compute.rtt", { ms: Math.round(input.rttMs) }) }),
    );
  } else {
    lines.push(t("rail.summaryCompute", { compute: t(role === "remote" ? "compute.remote" : "compute.local") }));
  }
  return lines;
}

/** Characters of the stream info shown in the collapsed 「本場資訊」 heading. */
export const SESSION_INFO_PREVIEW_CHARS = 12;

/** The collapsed 「本場資訊」 heading's second half: 「未填」 or the first characters of what was typed. */
export function sessionInfoPreview(text: string, max = SESSION_INFO_PREVIEW_CHARS): string {
  const oneLine = text.replace(/\s+/g, " ").trim();
  if (oneLine === "") return t("rail.sessionInfoEmpty");
  const chars = Array.from(oneLine);
  return chars.length > max ? `${chars.slice(0, max).join("").trimEnd()}…` : oneLine;
}

/** The engine's id for macOS system audio (ScreenCaptureKit); the engine names it in English only. */
export const MAC_SYSTEM_AUDIO_ID = "screencapturekit:loopback:system";

/**
 * A sound source's name for the menu. Device names come from the OS (already in
 * the user's language) except the Mac system-audio source, which the engine
 * names itself, so it is translated here.
 */
export function sourceLabel(device: DeviceInfo): string {
  return device.id === MAC_SYSTEM_AUDIO_ID ? t("device.macSystemAudio") : device.name;
}

export interface DeviceMenuOption {
  readonly id: string;
  readonly label: string;
}

export interface DeviceMenuView {
  /** The default entry's text: the default device's own name, so the narrow menu shows the name (X-13). */
  readonly defaultLabel: string;
  /** The devices of the mode after the default entry, hands-free endpoints carrying their warning. */
  readonly options: readonly DeviceMenuOption[];
  /** The line under the menu: 「使用系統預設的裝置」 when the default is chosen, then what the source is for. */
  readonly hint: string;
}

/** PyAudioWPatch's suffix on loopback names: not part of the name the system's sound settings show. */
const LOOPBACK_SUFFIX = /\s*\[loopback\]\s*$/i;

/** A hands-free endpoint's stereo counterpart, by the name the system's sound settings show; null when there is none. */
function stereoName(devices: readonly DeviceInfo[], d: DeviceInfo): string | null {
  const stereo = d.stereo_device_id === null ? undefined : devices.find((x) => x.id === d.stereo_device_id);
  return stereo ? stereo.name.replace(LOOPBACK_SUFFIX, "") : null;
}

/**
 * The menu text of a device: a hands-free endpoint says what it does to the
 * headset (「（會讓藍牙耳機變成通話音質）」) and, when the headset has one, which
 * endpoint to choose instead, by its real name (Windows 11 has no 「Stereo」 in it).
 */
function deviceLabel(devices: readonly DeviceInfo[], d: DeviceInfo): string {
  if (!d.hands_free) return sourceLabel(d);
  const stereo = stereoName(devices, d);
  const note = stereo === null ? t("device.handsFree.tag") : t("device.handsFree.tagWithStereo", { stereoName: stereo });
  return t("common.parenthetical", { text: sourceLabel(d), note });
}

/** The device the session would open: the chosen one, or the default when none is chosen or it is gone. */
function effectiveDevice(list: readonly DeviceInfo[], selected: string | null | undefined): DeviceInfo | undefined {
  return (selected ? list.find((d) => d.id === selected) : undefined) ?? list.find((d) => d.is_default);
}

/**
 * What to do about a hands-free device in use. A microphone: use another one
 * (a Bluetooth microphone only works in call quality). An output: the engine
 * records the default as it is (when the default output is the hands-free
 * endpoint the video plays there too, so recording the stereo one would hear
 * nothing), so the fix is the system's own output setting: Windows names the
 * stereo endpoint when the headset has one; Linux switches the headset to
 * A2DP (there the hands-free and stereo sinks rarely exist side by side).
 * macOS records system audio through ScreenCaptureKit, which no hands-free
 * endpoint is ever part of; it shares the Linux wording just in case.
 * `chosen`: the endpoint was picked in the menu. When it is not also the
 * default (the video plays on the default, not on it) choosing the stereo
 * endpoint in the same menu is the whole fix, so that is all it asks.
 */
export function handsFreeAdvice(
  devices: readonly DeviceInfo[],
  device: DeviceInfo,
  platform: Platform,
  chosen = false,
): string {
  if (device.kind === "microphone") return t("device.handsFree.micHint");
  const stereo = stereoName(devices, device);
  if (chosen && !device.is_default && stereo !== null) {
    return t("device.handsFree.outputChosen", { stereoName: stereo });
  }
  if (platform !== "windows") return t("device.handsFree.outputOther");
  return stereo === null
    ? t("device.handsFree.outputWindowsUnnamed")
    : t("device.handsFree.outputWindows", { stereoName: stereo });
}

/**
 * The sound source menu's default entry and the hint under it. The 「預設：」
 * prefix moved out of the option into the hint: with it the 171 px menu cut
 * off the device name itself. A hands-free device in use replaces what the
 * source is for with what to do about it (`handsFreeAdvice`).
 */
export function deviceMenuView(
  mode: Mode,
  devices: readonly DeviceInfo[],
  selected: string | null | undefined,
  platform: Platform,
): DeviceMenuView {
  const kind = mode === "media" ? "loopback" : "microphone";
  const list = devices.filter((d) => d.kind === kind);
  const fallback = list.find((d) => d.is_default);
  const known = !!selected && list.some((d) => d.id === selected);
  const inUse = effectiveDevice(list, selected);
  const purpose = inUse?.hands_free
    ? handsFreeAdvice(devices, inUse, platform, known && inUse.id === selected)
    : t(mode === "media" ? "device.hint.media" : "device.hint.interpret");
  let hint = purpose;
  if (selected && !known) hint = t("device.hint.missing");
  else if (!selected) hint = t("device.hint.usingDefault", { purpose });
  return {
    defaultLabel: fallback ? deviceLabel(devices, fallback) : t("device.systemDefault"),
    options: list.map((d) => ({ id: d.id, label: deviceLabel(devices, d) })),
    hint,
  };
}

/**
 * The hands-free device the mode would use (the output in video translation,
 * the microphone in live interpreting), when it has not been pointed out yet
 * (`reminded`): the main window tells once what to do about it. Null for
 * other devices, for one already reminded of, and while the settings are not
 * loaded (`selected` undefined): the default may not be the one chosen, and a
 * wrong reminder would use up the one for that device.
 */
export function pendingHandsFreeReminder(
  mode: Mode,
  devices: readonly DeviceInfo[],
  selected: string | null | undefined,
  reminded: ReadonlySet<string>,
): string | null {
  if (selected === undefined) return null;
  const kind = mode === "media" ? "loopback" : "microphone";
  const device = effectiveDevice(
    devices.filter((d) => d.kind === kind),
    selected,
  );
  return device?.hands_free && !reminded.has(device.id) ? device.id : null;
}

/** What the rail's scrolling middle hides: something above the top edge, below the bottom edge, or both. */
export interface ScrollHints {
  readonly above: boolean;
  readonly below: boolean;
}

/** Fractional pixels at high DPI make "at the end" a little fuzzy. */
const SCROLL_SLACK_PX = 2;

/** Whether the scrolling middle has content past its top or bottom edge (the fades that say it scrolls). */
export function scrollHints(m: { scrollTop: number; scrollHeight: number; clientHeight: number }): ScrollHints {
  return {
    above: m.scrollTop > SCROLL_SLACK_PX,
    below: m.scrollHeight - m.clientHeight - m.scrollTop > SCROLL_SLACK_PX,
  };
}
