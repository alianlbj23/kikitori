import { describe, expect, it } from "vitest";

import {
  parseDeleteOldResult,
  parseStorageCancel,
  parseStorageCheck,
  parseStorageDone,
  parseStorageInfo,
  parseStorageProgress,
  parseStorageStarted,
} from "./storage";
import { ValidationError } from "./validate";

const info = {
  root: "D:\\Models\\kikitori",
  default_root: "C:\\Users\\a\\AppData\\Local\\kikitori",
  data_dir: "D:\\Models",
  custom: true,
  available: true,
  free_bytes: 5_000_000_000,
  used_bytes: 3200,
  parts: { models: 3000, speakers: 200, furigana: 0, gpu_runtime: 0 },
  old_root_bytes: 0,
  moving: false,
};

describe("parseStorageInfo", () => {
  it("reads every field", () => {
    expect(parseStorageInfo(info)).toEqual(info);
  });

  it("accepts an unknown free space (the folder is missing)", () => {
    expect(parseStorageInfo({ ...info, available: false, free_bytes: null }).free_bytes).toBeNull();
  });

  it("refuses broken payloads", () => {
    for (const bad of [
      null,
      { ...info, root: 3 },
      { ...info, used_bytes: -1 },
      { ...info, parts: { ...info.parts, models: "big" } },
      { ...info, parts: { models: 1 } },
      { ...info, moving: "no" },
    ]) {
      expect(() => parseStorageInfo(bad), JSON.stringify(bad)).toThrow(ValidationError);
    }
  });
});

describe("parseStorageCheck", () => {
  const check = {
    root: "E:\\kikitori",
    problems: [],
    free_bytes: 10,
    needed_bytes: 3200,
    same_volume: false,
    existing: false,
  };

  it("reads a clean check", () => {
    expect(parseStorageCheck(check)).toEqual({ ...check, unknownProblems: false });
  });

  it("keeps known problems and drops unknown ones from a newer engine", () => {
    const result = parseStorageCheck({ ...check, problems: ["nested", "no_space", "quantum_flux"] });
    expect(result.problems).toEqual(["nested", "no_space"]);
    expect(result.unknownProblems).toBe(true);
  });

  it("refuses broken payloads", () => {
    for (const bad of [{ ...check, problems: "nested" }, { ...check, needed_bytes: 1.5 }, { ...check, same_volume: 1 }]) {
      expect(() => parseStorageCheck(bad), JSON.stringify(bad)).toThrow(ValidationError);
    }
  });
});

describe("storage events", () => {
  it("reads progress", () => {
    expect(parseStorageProgress({ phase: "copying", done_bytes: 10, total_bytes: 30 })).toEqual({
      phase: "copying",
      done_bytes: 10,
      total_bytes: 30,
    });
    // A phase added later still moves the bar.
    expect(parseStorageProgress({ phase: "verifying", done_bytes: 0, total_bytes: 0 }).phase).toBe("other");
    expect(() => parseStorageProgress({ phase: "copying", done_bytes: -1, total_bytes: 0 })).toThrow(ValidationError);
  });

  it("reads success and failure", () => {
    expect(parseStorageDone({ ok: true, root: "E:\\kikitori", left_behind_bytes: 0 })).toEqual({
      ok: true,
      root: "E:\\kikitori",
      left_behind_bytes: 0,
    });
    expect(parseStorageDone({ ok: false, code: "storage_no_space", message: "too small" })).toEqual({
      ok: false,
      code: "storage_no_space",
      message: "too small",
    });
    expect(parseStorageDone({ ok: false, code: "cancelled" })).toEqual({ ok: false, code: "cancelled", message: null });
    for (const bad of [{ ok: true }, { ok: false }, { ok: "yes" }, { ok: false, code: 3 }]) {
      expect(() => parseStorageDone(bad), JSON.stringify(bad)).toThrow(ValidationError);
    }
  });
});

describe("small results", () => {
  it("reads them", () => {
    expect(parseStorageStarted({ started: true })).toBe(true);
    expect(parseStorageCancel({ cancelling: false })).toBe(false);
    expect(parseDeleteOldResult({ old_root_bytes: 0 })).toBe(0);
  });

  it("refuses broken ones", () => {
    expect(() => parseStorageStarted({ started: "yes" })).toThrow(ValidationError);
    expect(() => parseStorageCancel({})).toThrow(ValidationError);
    expect(() => parseDeleteOldResult({ old_root_bytes: -3 })).toThrow(ValidationError);
  });
});
