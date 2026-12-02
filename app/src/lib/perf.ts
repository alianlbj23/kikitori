/**
 * Telling the user how fast this computer runs a model (docs/specs/hardware.md 「效能告知與速度校正」).
 *
 * Role: the pure logic behind every speed and memory label — the models page's
 * table and 「實測速度」 list, the menus of the compute host's models, the first
 * card on a new Mac, the question before 開始 and the one line under the load
 * block while subtitles run. `main.ts` only renders these.
 *
 * The rule of the spec: speed counts only when measured on this computer (the
 * engine calibrates passively from real sessions). An unmeasured model never
 * reads 「順暢」; it says 「還沒測過」 and, on a CPU, may add the registry's
 * estimate, always labelled 估計. Memory (fits / tight / does not fit) is a
 * separate label, never merged with speed into one 「跑得動」. The engine measures
 * the final pass only, so a model in the real-time slot is always 「還沒測過」
 * (`fastPathSpeed`): its record says how it does as the final model, not live.
 */

import { getLocale, t, type StringKey } from "./i18n";

export type SpeedFit = "ok" | "tight" | "over";
const SPEED_FITS: readonly SpeedFit[] = ["ok", "tight", "over"];

/** `models.list.asr[*].speed` and `HostInfo.models[*].speed`: this computer's (or the compute host's) measurement. */
export interface ModelSpeed {
  measured: boolean;
  /** The device the speed is for (the one the computer would use). */
  device: string;
  compute_type: string;
  /** Null exactly when not measured. */
  speed_fit: SpeedFit | null;
  rtf: number | null;
  final_busy: number | null;
  sessions: number;
  measured_at: string | null;
  /** The registry's CPU estimate in ms per call; null on CUDA or for unknown models. Shown only as 估計. */
  estimated_cpu_latency_ms: number | null;
}

/** One entry of `hardware.detect.speed` (`speed.json`). */
export interface SpeedRecord {
  model: string;
  device: string;
  compute_type: string;
  cpu_threads: number | null;
  fast_model: string | null;
  rtf: number;
  final_busy: number;
  sessions: number;
  measured_at: string;
}

const DEVICES = ["cpu", "cuda", "mps"];
/** ASR model ids (registry keys such as `large-v3-turbo`). */
const NAME = /^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/;
const COMPUTE_TYPE = /^[a-z0-9_]{1,32}$/;
const MAX_RTF = 1000;
const MAX_SESSIONS = 1_000_000;
const MAX_LATENCY_MS = 600_000;
const MAX_TIMESTAMP_CHARS = 64;

type Obj = Record<string, unknown>;

function isObj(v: unknown): v is Obj {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function inRange(v: unknown, high: number): v is number {
  return typeof v === "number" && Number.isFinite(v) && v >= 0 && v <= high;
}

function isCount(v: unknown, high: number): v is number {
  return inRange(v, high) && Number.isInteger(v);
}

function isTimestamp(v: unknown): v is string {
  return typeof v === "string" && v.length > 0 && v.length <= MAX_TIMESTAMP_CHARS && !/\p{Cc}/u.test(v);
}

/**
 * A model's `speed`, checked field by field like the engine's `_host_speed`;
 * null when missing (an older engine or compute host: shown as not measured)
 * or malformed (only this field is dropped, the model is still listed). A
 * "not measured" entry that carries a verdict or numbers is not believed.
 */
export function parseModelSpeed(v: unknown): ModelSpeed | null {
  if (v === undefined || v === null) return null;
  const why = speedProblem(v);
  if (why !== null) {
    console.warn("ignoring a model's speed:", why);
    return null;
  }
  const o = v as Obj;
  return {
    measured: o.measured as boolean,
    device: o.device as string,
    compute_type: o.compute_type as string,
    speed_fit: (o.speed_fit ?? null) as SpeedFit | null,
    rtf: (o.rtf ?? null) as number | null,
    final_busy: (o.final_busy ?? null) as number | null,
    sessions: o.sessions as number,
    measured_at: (o.measured_at ?? null) as string | null,
    estimated_cpu_latency_ms: (o.estimated_cpu_latency_ms ?? null) as number | null,
  };
}

function speedProblem(v: unknown): string | null {
  if (!isObj(v)) return "not an object";
  if (typeof v.measured !== "boolean") return "measured must be true or false";
  if (typeof v.device !== "string" || !DEVICES.includes(v.device)) return "unknown device";
  if (typeof v.compute_type !== "string" || !COMPUTE_TYPE.test(v.compute_type)) return "bad compute_type";
  if (!isCount(v.sessions, MAX_SESSIONS)) return "bad sessions";
  const estimate = v.estimated_cpu_latency_ms;
  if (estimate !== undefined && estimate !== null && !isCount(estimate, MAX_LATENCY_MS)) return "bad estimate";
  const values = [v.speed_fit, v.rtf, v.final_busy, v.measured_at];
  if (!v.measured) {
    return values.some((x) => x !== undefined && x !== null) ? "values without a measurement" : null;
  }
  if (!(SPEED_FITS as readonly unknown[]).includes(v.speed_fit)) return "bad speed_fit";
  if (!inRange(v.rtf, MAX_RTF) || !inRange(v.final_busy, 1)) return "rtf or final_busy out of range";
  if (!isTimestamp(v.measured_at)) return "bad measured_at";
  return null;
}

/** `hardware.detect.speed`; malformed entries are skipped (missing = nothing measured). */
export function parseSpeedRecords(v: unknown): SpeedRecord[] {
  if (!Array.isArray(v)) return [];
  return v.slice(0, 64).flatMap((r): SpeedRecord[] => {
    if (!isObj(r)) return [];
    const { model, device, compute_type, cpu_threads, fast_model, rtf, final_busy, sessions, measured_at } = r;
    if (typeof model !== "string" || !NAME.test(model)) return [];
    if (typeof device !== "string" || !DEVICES.includes(device)) return [];
    if (typeof compute_type !== "string" || !COMPUTE_TYPE.test(compute_type)) return [];
    if (!inRange(rtf, MAX_RTF) || !inRange(final_busy, 1) || !isCount(sessions, MAX_SESSIONS)) return [];
    if (!isTimestamp(measured_at)) return [];
    return [
      {
        model,
        device,
        compute_type,
        cpu_threads: isCount(cpu_threads, 1024) ? cpu_threads : null,
        fast_model: typeof fast_model === "string" && NAME.test(fast_model) ? fast_model : null,
        rtf,
        final_busy,
        sessions,
        measured_at,
      },
    ];
  });
}

/** Same thresholds as the engine's `speed_fit` and lib/load.ts: the worse of the two. */
export function speedFit(rtf: number, finalBusy: number): SpeedFit {
  if (rtf >= 1.0 || finalBusy >= 0.9) return "over";
  if (rtf >= 0.7 || finalBusy >= 0.7) return "tight";
  return "ok";
}

// ---------------------------------------------------------------- labels

export type TagTone = "ok" | "tight" | "over" | "quiet";

export interface PerfTag {
  kind: "memory" | "speed" | "estimate";
  text: string;
  tone: TagTone;
}

const MEMORY_TEXT: Readonly<Record<SpeedFit, StringKey>> = {
  ok: "perf.label.memoryOk",
  tight: "perf.label.memoryTight",
  over: "perf.label.memoryOver",
};

const SPEED_TEXT: Readonly<Record<SpeedFit, StringKey>> = {
  ok: "perf.label.smooth",
  tight: "perf.label.tight",
  over: "perf.label.over",
};

/** 「記憶體夠／吃緊／不夠」; null when the memory could not be judged. */
export function memoryTag(fit: SpeedFit | null): PerfTag | null {
  return fit === null ? null : { kind: "memory", text: t(MEMORY_TEXT[fit]), tone: fit };
}

/** Seconds per sentence from the registry's milliseconds: one decimal, at least 0.1. */
export function formatEstimateSeconds(ms: number): string {
  return String(Math.max(0.1, Math.round(ms / 100) / 10));
}

/**
 * The speed: 「順暢（實測）」「可能跟不上（實測）」「太慢（實測）」 when measured,
 * otherwise 「還沒測過」 (never a positive word for an unmeasured model).
 */
export function speedTag(speed: ModelSpeed | null): PerfTag {
  if (speed?.measured && speed.speed_fit) {
    return { kind: "speed", text: t(SPEED_TEXT[speed.speed_fit]), tone: speed.speed_fit };
  }
  return { kind: "speed", text: t("perf.label.unmeasured"), tone: "quiet" };
}

/** 「估計每句約 1.4 秒」: only on a CPU, only while not measured. */
export function estimateTag(speed: ModelSpeed | null): PerfTag | null {
  if (!speed || speed.measured || speed.device !== "cpu" || speed.estimated_cpu_latency_ms === null) return null;
  return {
    kind: "estimate",
    text: t("perf.label.estimate", { sec: formatEstimateSeconds(speed.estimated_cpu_latency_ms) }),
    tone: "quiet",
  };
}

/**
 * `speed` as seen from the real-time slot: never measured (speed.json is the final
 * pass's), but the registry's CPU estimate still applies (labelled 估計).
 */
export function fastPathSpeed(speed: ModelSpeed | null): ModelSpeed | null {
  if (!speed) return null;
  return { ...speed, measured: false, speed_fit: null, rtf: null, final_busy: null, sessions: 0, measured_at: null };
}

/** Every label of one model, in reading order: memory, speed, estimate. */
export function modelTags(fit: SpeedFit | null, speed: ModelSpeed | null): PerfTag[] {
  return [memoryTag(fit), speedTag(speed), estimateTag(speed)].filter((tag): tag is PerfTag => tag !== null);
}

/** The words of a menu option's load: only problems are named (M13); null when nothing to say. */
export function menuMark(fit: SpeedFit | null, speed: ModelSpeed | null): string | null {
  const measured = speed?.measured ? speed.speed_fit : null;
  if (fit === "over" || measured === "over") return t("perf.menu.over");
  if (fit === "tight" || measured === "tight") return t("perf.menu.tight");
  return null;
}

// ---------------------------------------------------------------- the first card on a Mac

export type PerfVerdict = "smooth" | "slower" | "pairWithAnother" | "unmeasured";

const VERDICT_TEXT: Readonly<Record<PerfVerdict, StringKey>> = {
  smooth: "perf.verdict.smooth",
  slower: "perf.verdict.slower",
  pairWithAnother: "perf.verdict.pairWithAnother",
  unmeasured: "perf.verdict.unmeasured",
};

export function verdictText(verdict: PerfVerdict): string {
  return t(VERDICT_TEXT[verdict]);
}

interface RecommendedFinal {
  model: string;
  device: string;
  compute_type: string | null;
}

/** The record of `choice` among this computer's measurements (any precision when the choice has none). */
export function recordFor(records: readonly SpeedRecord[], choice: RecommendedFinal): SpeedRecord | null {
  return (
    records.find(
      (r) =>
        r.model === choice.model &&
        r.device === choice.device &&
        (choice.compute_type === null || r.compute_type === choice.compute_type),
    ) ?? null
  );
}

/**
 * The one-sentence conclusion of the first card, the first rule that holds:
 * low memory or a measured 太慢 → 建議搭配另一台電腦; measured smooth → 可以順暢使用;
 * measured tight → 可以用但會慢一點; otherwise (a first start) the speed is
 * confirmed after the first session — never 順暢 without a measurement.
 */
export function firstCardVerdict(
  reasons: readonly { code?: string | null }[],
  final: RecommendedFinal,
  records: readonly SpeedRecord[],
): PerfVerdict {
  const record = recordFor(records, final);
  const fit = record ? speedFit(record.rtf, record.final_busy) : null;
  if (reasons.some((r) => r.code === "apple_low_memory") || fit === "over") return "pairWithAnother";
  if (fit === "ok") return "smooth";
  if (fit === "tight") return "slower";
  return "unmeasured";
}

/**
 * Shown once on a new Mac, before the recommendation is applied: only for a
 * new settings file on Apple Silicon that has not seen it (`ui.performance_notice_seen`).
 */
export function showsFirstCard(s: { isNew: boolean; appleSilicon: boolean; seen: string | null }): boolean {
  return s.isNew && s.appleSilicon && s.seen === null;
}

// ---------------------------------------------------------------- 實測速度 on the models page

export interface MeasuredRow {
  text: string;
  tone: SpeedFit;
}

/** Product names, the same in every language (like deviceLabel in lib/format.ts). */
function deviceName(device: string): string {
  if (device === "cuda") return "NVIDIA GPU";
  if (device === "mps") return "Apple GPU";
  return "CPU";
}

function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  try {
    return new Intl.DateTimeFormat(getLocale(), { dateStyle: "medium" }).format(date);
  } catch (e) {
    console.error("date formatting failed:", e);
    return iso.slice(0, 10);
  }
}

/** One line per measured (model, device, precision): 「small・CPU・順暢（實測）・3 場・2026年12月2日」, newest first. */
export function measuredRows(records: readonly SpeedRecord[]): MeasuredRow[] {
  return [...records]
    .sort((a, b) => b.measured_at.localeCompare(a.measured_at))
    .map((r) => {
      const fit = speedFit(r.rtf, r.final_busy);
      return {
        tone: fit,
        text: t("perf.models.row", {
          model: r.model,
          device: deviceName(r.device),
          verdict: t(SPEED_TEXT[fit]),
          sessions: r.sessions,
          date: formatDate(r.measured_at),
        }),
      };
    });
}

// ---------------------------------------------------------------- before 開始

export interface ComboKeyInput {
  fast_model: string;
  final_model: string;
  device: string;
  fast_compute_type: string | null;
  final_compute_type: string | null;
}

/** Identifies a combination for 「這個組合不要再問」 (`ui.performance_confirmed_combo`): changing any part asks again. */
export function comboKey(asr: ComboKeyInput): string {
  return [asr.fast_model, asr.final_model, asr.device, asr.fast_compute_type ?? "", asr.final_compute_type ?? ""].join("|");
}

export interface SlowModel {
  path: "fast" | "final";
  model: string;
}

/**
 * The models of the combination this computer measured as 太慢 (each once);
 * empty when 開始 needs no question. Only measured speeds count, and the user
 * may still start: this asks, it never blocks. Only the final model is judged:
 * the real-time model has no measurement of its own (`fastPathSpeed`).
 */
export function slowModels(
  asr: ComboKeyInput,
  models: readonly { id: string; speed: ModelSpeed | null }[],
): SlowModel[] {
  const slow = (id: string) => {
    const speed = models.find((m) => m.id === id)?.speed ?? null;
    return speed?.measured === true && speed.speed_fit === "over";
  };
  return slow(asr.final_model) ? [{ path: "final", model: asr.final_model }] : [];
}

/** Ask before 開始: something is measured 太慢 and this combination was not confirmed before. */
export function needsStartConfirm(slow: readonly SlowModel[], key: string, confirmed: string | null): boolean {
  return slow.length > 0 && key !== confirmed;
}

// ---------------------------------------------------------------- while subtitles run

/** How long the load must stay 跟不上 before the block offers 「跟不上？看看怎麼改善」. */
export const OVER_LINK_AFTER_MS = 60_000;

/**
 * Watches the load level of one session. Once it has been `over` for a full
 * minute the link appears and stays until the session ends (at most once per
 * session); a level that drops before the minute is up starts the count again.
 */
export class OverStreak {
  private since: number | null = null;
  private latched = false;

  /** Feeds one reading; returns whether the link shows. */
  observe(level: string, now: number): boolean {
    if (this.latched) return true;
    if (level !== "over") {
      this.since = null;
      return false;
    }
    this.since ??= now;
    if (now - this.since >= OVER_LINK_AFTER_MS) this.latched = true;
    return this.latched;
  }

  get shown(): boolean {
    return this.latched;
  }

  /** A session ended or a new one started. */
  reset(): void {
    this.since = null;
    this.latched = false;
  }
}
