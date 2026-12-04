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

/** The menu text of a device: a hands-free endpoint says what it does to the headset (「（會讓藍牙耳機變成通話音質）」). */
function deviceLabel(d: DeviceInfo): string {
  return d.hands_free ? t("common.parenthetical", { text: d.name, note: t("device.handsFree.tag") }) : d.name;
}

/** The device the session would open: the chosen one, or the default when none is chosen or it is gone. */
function effectiveDevice(list: readonly DeviceInfo[], selected: string | null | undefined): DeviceInfo | undefined {
  return (selected ? list.find((d) => d.id === selected) : undefined) ?? list.find((d) => d.is_default);
}

/**
 * The sound source menu's default entry and the hint under it. The 「預設：」
 * prefix moved out of the option into the hint: with it the 171 px menu cut
 * off the device name itself. A hands-free endpoint in use replaces what the
 * source is for with what to choose instead: the stereo endpoint of the same
 * headset for video, another microphone for interpreting (a Bluetooth
 * microphone only works in call quality).
 */
export function deviceMenuView(
  mode: Mode,
  devices: readonly DeviceInfo[],
  selected: string | null | undefined,
): DeviceMenuView {
  const kind = mode === "media" ? "loopback" : "microphone";
  const list = devices.filter((d) => d.kind === kind);
  const fallback = list.find((d) => d.is_default);
  const known = !!selected && list.some((d) => d.id === selected);
  const inUse = effectiveDevice(list, selected);
  const advice = mode === "media" ? "device.handsFree.loopbackHint" : "device.handsFree.micHint";
  const purpose = inUse?.hands_free
    ? t(advice)
    : t(mode === "media" ? "device.hint.media" : "device.hint.interpret");
  let hint = purpose;
  if (selected && !known) hint = t("device.hint.missing");
  else if (!selected) hint = t("device.hint.usingDefault", { purpose });
  return {
    defaultLabel: fallback ? deviceLabel(fallback) : t("device.systemDefault"),
    options: list.map((d) => ({ id: d.id, label: deviceLabel(d) })),
    hint,
  };
}

/**
 * The Bluetooth microphone live interpreting would use, when it has not been
 * pointed out yet (`reminded`): the main window tells once that it turns the
 * headset into call quality. Null in video translation, for other
 * microphones, for one already reminded of, and while the settings are not
 * loaded (`selected` undefined): the default microphone may not be the one
 * chosen, and a wrong reminder would use up the one for that microphone.
 */
export function handsFreeMicReminder(
  mode: Mode,
  devices: readonly DeviceInfo[],
  selected: string | null | undefined,
  reminded: ReadonlySet<string>,
): string | null {
  if (mode !== "interpret" || selected === undefined) return null;
  const mic = effectiveDevice(
    devices.filter((d) => d.kind === "microphone"),
    selected,
  );
  return mic?.hands_free && !reminded.has(mic.id) ? mic.id : null;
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
