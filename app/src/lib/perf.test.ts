import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setLocale } from "./i18n";
import {
  OVER_LINK_AFTER_MS,
  OverStreak,
  comboKey,
  formatEstimateSeconds,
  estimateTag,
  firstCardVerdict,
  measuredRows,
  memoryTag,
  menuMark,
  modelTags,
  needsStartConfirm,
  parseModelSpeed,
  parseSpeedRecords,
  showsFirstCard,
  slowModels,
  fastPathSpeed,
  speedFit,
  speedTag,
  type ModelSpeed,
  type SpeedRecord,
} from "./perf";

beforeEach(() => setLocale("zh-TW"));
afterEach(() => vi.restoreAllMocks());

const UNMEASURED: ModelSpeed = {
  measured: false,
  device: "cpu",
  compute_type: "int8",
  speed_fit: null,
  rtf: null,
  final_busy: null,
  sessions: 0,
  measured_at: null,
  estimated_cpu_latency_ms: 1360,
};

function measured(fit: "ok" | "tight" | "over"): ModelSpeed {
  return {
    ...UNMEASURED,
    measured: true,
    speed_fit: fit,
    rtf: 0.4,
    final_busy: 0.5,
    sessions: 3,
    measured_at: "2026-12-02T08:00:00+00:00",
  };
}

function record(model: string, rtf: number, busy: number, extra: Partial<SpeedRecord> = {}): SpeedRecord {
  return {
    model,
    device: "cpu",
    compute_type: "int8",
    cpu_threads: 2,
    fast_model: "base",
    rtf,
    final_busy: busy,
    sessions: 2,
    measured_at: "2026-12-02T08:00:00+00:00",
    ...extra,
  };
}

describe("parseModelSpeed", () => {
  it("reads a measured and an unmeasured speed", () => {
    expect(parseModelSpeed(measured("ok"))).toEqual(measured("ok"));
    expect(parseModelSpeed(UNMEASURED)).toEqual(UNMEASURED);
    expect(parseModelSpeed({ ...UNMEASURED, estimated_cpu_latency_ms: null })?.estimated_cpu_latency_ms).toBeNull();
  });

  it("treats a missing speed as not reported", () => {
    expect(parseModelSpeed(undefined)).toBeNull();
    expect(parseModelSpeed(null)).toBeNull();
  });

  it("drops a malformed speed, and numbers that claim no measurement", () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    for (const bad of [
      "fast",
      { ...UNMEASURED, measured: "yes" },
      { ...UNMEASURED, device: "tpu" },
      { ...UNMEASURED, compute_type: "INT8!" },
      { ...UNMEASURED, sessions: -1 },
      { ...UNMEASURED, speed_fit: "ok" },
      { ...UNMEASURED, rtf: 0.3 },
      { ...UNMEASURED, estimated_cpu_latency_ms: 1e9 },
      { ...measured("ok"), speed_fit: "fine" },
      { ...measured("ok"), rtf: 5000 },
      { ...measured("ok"), final_busy: 1.5 },
      { ...measured("ok"), measured_at: "" },
      { ...measured("ok"), measured_at: "x\u0007" },
    ]) {
      expect(parseModelSpeed(bad), JSON.stringify(bad)).toBeNull();
    }
  });
});

describe("parseSpeedRecords", () => {
  it("keeps the well-formed records and skips the rest", () => {
    const good = record("small", 0.3, 0.4);
    expect(parseSpeedRecords([good, { ...good, device: "tpu" }, { ...good, rtf: -1 }, "x", { ...good, model: "../x" }])).toEqual([
      good,
    ]);
    expect(parseSpeedRecords(undefined)).toEqual([]);
    expect(parseSpeedRecords({})).toEqual([]);
  });

  it("drops odd optional fields instead of the record", () => {
    const parsed = parseSpeedRecords([{ ...record("small", 0.3, 0.4), cpu_threads: "two", fast_model: 3 }]);
    expect(parsed[0]?.cpu_threads).toBeNull();
    expect(parsed[0]?.fast_model).toBeNull();
  });
});

describe("speedFit", () => {
  it("takes the worse of the real-time factor and the busy share", () => {
    expect(speedFit(0.3, 0.5)).toBe("ok");
    expect(speedFit(0.7, 0.1)).toBe("tight");
    expect(speedFit(0.1, 0.7)).toBe("tight");
    expect(speedFit(1.0, 0.1)).toBe("over");
    expect(speedFit(0.1, 0.9)).toBe("over");
  });
});

describe("labels", () => {
  it("never calls an unmeasured model smooth", () => {
    expect(speedTag(UNMEASURED).text).toBe("還沒測過");
    expect(speedTag(null).text).toBe("還沒測過");
    expect(speedTag(measured("ok")).text).toBe("順暢（實測）");
    expect(speedTag(measured("tight")).text).toBe("可能跟不上（實測）");
    expect(speedTag(measured("over")).text).toBe("太慢（實測）");
  });

  it("marks the estimate as an estimate, only on a CPU and only before measuring", () => {
    expect(estimateTag(UNMEASURED)?.text).toBe("估計每句約 1.4\u00A0秒");
    expect(estimateTag({ ...UNMEASURED, device: "cuda", estimated_cpu_latency_ms: null })).toBeNull();
    expect(estimateTag(measured("ok"))).toBeNull();
    expect(formatEstimateSeconds(40)).toBe("0.1");
    expect(formatEstimateSeconds(6310)).toBe("6.3");
  });

  it("keeps memory and speed as two labels", () => {
    expect(memoryTag("ok")?.text).toBe("記憶體夠");
    expect(memoryTag("over")?.text).toBe("記憶體不夠");
    expect(memoryTag(null)).toBeNull();
    expect(modelTags("tight", UNMEASURED).map((x) => x.kind)).toEqual(["memory", "speed", "estimate"]);
    expect(modelTags(null, measured("ok")).map((x) => x.text)).toEqual(["順暢（實測）"]);
  });

  it("names only problems in a menu", () => {
    expect(menuMark("ok", UNMEASURED)).toBeNull();
    expect(menuMark("ok", measured("ok"))).toBeNull();
    expect(menuMark("tight", null)).toBe("⚠ 可能吃緊");
    expect(menuMark("ok", measured("tight"))).toBe("⚠ 可能吃緊");
    expect(menuMark("over", null)).toBe("⚠ 超出負荷");
    expect(menuMark(null, measured("over"))).toBe("⚠ 超出負荷");
  });
});

describe("first card on a Mac", () => {
  const final = { model: "small", device: "cpu", compute_type: "int8" };

  it("suggests another computer for low memory or a measured 太慢", () => {
    expect(firstCardVerdict([{ code: "apple_low_memory" }], final, [])).toBe("pairWithAnother");
    expect(firstCardVerdict([], final, [record("small", 1.2, 0.5)])).toBe("pairWithAnother");
  });

  it("says smooth only after a measurement", () => {
    expect(firstCardVerdict([], final, [record("small", 0.3, 0.4)])).toBe("smooth");
    expect(firstCardVerdict([], final, [record("small", 0.8, 0.4)])).toBe("slower");
    expect(firstCardVerdict([{ code: "asr_apple_silicon" }], final, [])).toBe("unmeasured");
    // Another model, device or precision is not this one's measurement.
    expect(firstCardVerdict([], final, [record("base", 0.3, 0.4)])).toBe("unmeasured");
    expect(firstCardVerdict([], final, [record("small", 0.3, 0.4, { compute_type: "float16" })])).toBe("unmeasured");
    expect(firstCardVerdict([], { ...final, compute_type: null }, [record("small", 0.3, 0.4, { compute_type: "float16" })])).toBe(
      "smooth",
    );
  });

  it("shows once, on a new Mac", () => {
    expect(showsFirstCard({ isNew: true, appleSilicon: true, seen: null })).toBe(true);
    expect(showsFirstCard({ isNew: true, appleSilicon: true, seen: "0.5.0" })).toBe(false);
    expect(showsFirstCard({ isNew: false, appleSilicon: true, seen: null })).toBe(false);
    expect(showsFirstCard({ isNew: true, appleSilicon: false, seen: null })).toBe(false);
  });
});

describe("measuredRows", () => {
  it("lists every measurement, newest first", () => {
    const rows = measuredRows([
      record("base", 0.2, 0.3, { measured_at: "2026-11-01T00:00:00Z", sessions: 5 }),
      record("small", 1.1, 0.5, { device: "cuda", compute_type: "float16" }),
    ]);
    expect(rows.map((r) => r.tone)).toEqual(["over", "ok"]);
    expect(rows[0]?.text).toContain("small");
    expect(rows[0]?.text).toContain("NVIDIA GPU");
    expect(rows[0]?.text).toContain("太慢（實測）");
    expect(rows[1]?.text).toContain("5 場");
    expect(measuredRows([])).toEqual([]);
  });
});

describe("before 開始", () => {
  const asr = { fast_model: "base", final_model: "large-v3", device: "cpu", fast_compute_type: null, final_compute_type: "int8" };

  it("asks only for models measured 太慢", () => {
    const models = [
      { id: "base", speed: measured("ok") },
      { id: "large-v3", speed: measured("over") },
    ];
    expect(slowModels(asr, models)).toEqual([{ path: "final", model: "large-v3" }]);
    expect(slowModels(asr, [{ id: "large-v3", speed: { ...UNMEASURED, estimated_cpu_latency_ms: 6310 } }])).toEqual([]);
    expect(slowModels({ ...asr, fast_model: "large-v3" }, models)).toEqual([{ path: "final", model: "large-v3" }]);
    // The measurement is of the final pass: it says nothing about base as the real-time model.
    expect(slowModels(asr, [{ id: "base", speed: measured("over") }])).toEqual([]);
  });

  it("treats the real-time model as not measured", () => {
    // speed.json measures the final pass only (hardware.md): a real-time model has no record of its own.
    const fast = fastPathSpeed(measured("over"));
    expect(fast).toEqual({ ...UNMEASURED });
    expect(speedTag(fast).text).toBe("還沒測過");
    // The registry's CPU estimate is still shown, labelled 估計.
    expect(modelTags("ok", fast).map((tag) => tag.kind)).toEqual(["memory", "speed", "estimate"]);
    expect(fastPathSpeed(null)).toBeNull();
  });

  it("asks once per combination", () => {
    const key = comboKey(asr);
    expect(key).toBe("base|large-v3|cpu||int8");
    const slow = [{ path: "final" as const, model: "large-v3" }];
    expect(needsStartConfirm(slow, key, null)).toBe(true);
    expect(needsStartConfirm(slow, key, key)).toBe(false);
    expect(needsStartConfirm(slow, key, comboKey({ ...asr, device: "cuda" }))).toBe(true);
    expect(needsStartConfirm([], key, null)).toBe(false);
  });
});

describe("OverStreak", () => {
  it("shows the link after a full minute of 跟不上 and keeps it for the session", () => {
    const streak = new OverStreak();
    expect(streak.observe("over", 0)).toBe(false);
    expect(streak.observe("over", OVER_LINK_AFTER_MS - 1)).toBe(false);
    expect(streak.observe("over", OVER_LINK_AFTER_MS)).toBe(true);
    expect(streak.observe("ok", OVER_LINK_AFTER_MS + 1000)).toBe(true);
    expect(streak.shown).toBe(true);
    streak.reset();
    expect(streak.shown).toBe(false);
    expect(streak.observe("ok", 0)).toBe(false);
  });

  it("starts counting again when the load drops before the minute", () => {
    const streak = new OverStreak();
    streak.observe("over", 0);
    streak.observe("tight", 30_000);
    expect(streak.observe("over", 40_000)).toBe(false);
    expect(streak.observe("over", 90_000)).toBe(false);
    expect(streak.observe("over", 100_000)).toBe(true);
  });
});
