import { describe, expect, it } from "vitest";

import { formatBytes } from "./format";
import {
  doneView,
  OLLAMA_FAQ_URL,
  OLLAMA_WINDOWS_DOCS_URL,
  ollamaGuide,
  planView,
  progressView,
  storageControls,
  storageFailureReason,
  type StorageCheck,
  type StorageInfo,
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

describe("planView", () => {
  const base: StorageCheck = {
    root: "E:\\kikitori",
    problems: [],
    unknownProblems: false,
    free_bytes: 50_000_000_000,
    needed_bytes: 3_000_000_000,
    same_volume: false,
    existing: false,
  };

  it("offers both ways when nothing is in the way", () => {
    const view = planView(base);
    expect(view.problems).toEqual([]);
    expect(view.detail.key).toBe("storage.planMove");
    expect(view.actions.map((a) => [a.mode, a.label, a.primary, a.disabled])).toEqual([
      ["move", "storage.moveButton", true, false],
      ["switch", "storage.switchButton", false, false],
    ]);
  });

  it("says a move on the same drive is instant", () => {
    expect(planView({ ...base, same_volume: true }).detail.key).toBe("storage.planSameDrive");
  });

  it("only changes the place when nothing was downloaded or the folder already has models", () => {
    const nothing = planView({ ...base, needed_bytes: 0 });
    expect(nothing.detail.key).toBe("storage.planNothing");
    expect(nothing.actions.map((a) => [a.mode, a.label])).toEqual([["move", "storage.changeOnly"]]);
    const existing = planView({ ...base, existing: true });
    expect(existing.detail.key).toBe("storage.planExisting");
    expect(existing.actions.map((a) => [a.mode, a.label])).toEqual([["move", "storage.useExisting"]]);
  });

  it("allows only changing the place when the drive is too small", () => {
    const view = planView({ ...base, problems: ["no_space"], free_bytes: 10 });
    expect(view.problems).toEqual([
      { key: "storage.problem.no_space", params: { needed: formatBytes(3_000_000_000 + 1024 ** 3), free: formatBytes(10) } },
    ]);
    expect(view.actions.map((a) => [a.mode, a.disabled])).toEqual([
      ["move", true],
      ["switch", false],
    ]);
  });

  it("blocks both ways for any other problem", () => {
    for (const problem of ["same_as_current", "nested", "inside_app", "not_a_folder", "not_writable"] as const) {
      const view = planView({ ...base, problems: [problem] });
      expect(view.problems.map((p) => p.key)).toEqual([`storage.problem.${problem}`]);
      expect(view.actions.every((a) => a.disabled), problem).toBe(true);
    }
    const unknown = planView({ ...base, unknownProblems: true });
    expect(unknown.problems.map((p) => p.key)).toEqual(["storage.problem.unknown"]);
    expect(unknown.actions.every((a) => a.disabled)).toBe(true);
  });
});

describe("progressView", () => {
  it("fills while copying and stays full while removing", () => {
    expect(progressView({ phase: "copying", done_bytes: 25, total_bytes: 100 })).toEqual({
      fraction: 0.25,
      key: "storage.copying",
      params: { done: formatBytes(25), total: formatBytes(100) },
    });
    expect(progressView({ phase: "removing", done_bytes: 0, total_bytes: 100 }).fraction).toBe(1);
    expect(progressView({ phase: "removing", done_bytes: 0, total_bytes: 100 }).key).toBe("storage.removing");
    // Nothing to copy, or more reported than the total: never outside 0..1.
    expect(progressView({ phase: "copying", done_bytes: 0, total_bytes: 0 }).fraction).toBe(0);
    expect(progressView({ phase: "copying", done_bytes: 9, total_bytes: 3 }).fraction).toBe(1);
    expect(progressView({ phase: "other", done_bytes: 1, total_bytes: 2 }).key).toBe("storage.working");
  });
});

describe("doneView", () => {
  it("names the new place and what was left behind", () => {
    expect(doneView({ ok: true, root: "E:\\kikitori", left_behind_bytes: 0 })).toEqual({
      key: "storage.done",
      params: { path: "E:\\kikitori" },
      reason: null,
      tone: "ok",
    });
    expect(doneView({ ok: true, root: "E:\\kikitori", left_behind_bytes: 3000 })).toEqual({
      key: "storage.doneLeftBehind",
      params: { path: "E:\\kikitori", size: formatBytes(3000) },
      reason: null,
      tone: "ok",
    });
  });

  it("explains a stop or a failure", () => {
    expect(doneView({ ok: false, code: "cancelled", message: null }).key).toBe("storage.cancelled");
    const failed = doneView({ ok: false, code: "storage_no_space", message: "too small" });
    expect([failed.key, failed.reason, failed.tone]).toEqual(["storage.failed", "error.code.storage_no_space", "error"]);
    // A code added later still says that nothing moved.
    expect(doneView({ ok: false, code: "quantum_flux", message: null }).reason).toBe("error.code.storage_failed");
  });
});

describe("ollamaGuide", () => {
  it("gives each platform the official steps and page", () => {
    const windows = ollamaGuide("windows");
    expect(windows.steps[0]).toBe("storage.ollama.win1");
    expect(windows.extra).toBe("storage.ollama.winInstall");
    expect(windows.docsUrl).toBe(OLLAMA_WINDOWS_DOCS_URL);
    expect(ollamaGuide("macos").steps[0]).toBe("storage.ollama.mac1");
    expect(ollamaGuide("linux").steps[0]).toBe("storage.ollama.linux1");
    expect(ollamaGuide("linux").docsUrl).toBe(OLLAMA_FAQ_URL);
    // Not known yet: the general page, the Windows steps (most users).
    expect(ollamaGuide(null).docsUrl).toBe(OLLAMA_FAQ_URL);
  });
});

describe("storageControls", () => {
  const parsed: StorageInfo = parseStorageInfo(info);
  const base = { engineReady: true, info: parsed, moving: false, busy: false };

  it("offers every action on a ready engine with a chosen folder", () => {
    expect(storageControls(base)).toEqual({
      change: true,
      reset: "enabled",
      open: true,
      unavailable: false,
      oldFiles: "hidden",
    });
  });

  it("has no 改回預設位置 while the default place is used", () => {
    expect(storageControls({ ...base, info: { ...parsed, custom: false } }).reset).toBe("hidden");
  });

  it("locks everything while the files move or a request runs, but still lets the folder be opened", () => {
    for (const lock of [{ moving: true }, { busy: true }]) {
      const c = storageControls({ ...base, ...lock, info: { ...parsed, old_root_bytes: 10 } });
      expect(c.change).toBe(false);
      expect(c.reset).toBe("disabled");
      expect(c.open).toBe(true);
    }
    // While moving the old files are still being handled: the line waits until it is done.
    expect(storageControls({ ...base, moving: true, info: { ...parsed, old_root_bytes: 10 } }).oldFiles).toBe("hidden");
    expect(storageControls({ ...base, busy: true, info: { ...parsed, old_root_bytes: 10 } }).oldFiles).toBe("disabled");
  });

  it("counts a move the engine reports (another window, or after a reload) as moving", () => {
    expect(storageControls({ ...base, info: { ...parsed, moving: true } }).change).toBe(false);
  });

  it("offers nothing but the info it has before the engine is ready or the info is read", () => {
    expect(storageControls({ ...base, engineReady: false })).toEqual({
      change: false,
      reset: "disabled",
      open: false,
      unavailable: false,
      oldFiles: "hidden",
    });
    expect(storageControls({ ...base, info: null })).toEqual({
      change: false,
      reset: "hidden",
      open: false,
      unavailable: false,
      oldFiles: "hidden",
    });
  });

  it("explains a missing chosen folder and offers retry and reset, not open", () => {
    const c = storageControls({ ...base, info: { ...parsed, available: false } });
    expect(c.unavailable).toBe(true);
    expect(c.open).toBe(false);
    expect(c.reset).toBe("enabled");
    expect(c.change).toBe(true);
  });

  it("offers to delete files left in an old place", () => {
    expect(storageControls({ ...base, info: { ...parsed, old_root_bytes: 10 } }).oldFiles).toBe("enabled");
    expect(storageControls({ ...base, engineReady: false, info: { ...parsed, old_root_bytes: 10 } }).oldFiles).toBe(
      "disabled",
    );
  });
});

describe("storageFailureReason", () => {
  it("explains the storage codes and a refused start (kikitori busy) the same way as a failed move", () => {
    expect(storageFailureReason("storage_busy")).toBe("error.code.storage_busy");
    expect(storageFailureReason("storage_no_space")).toBe("error.code.storage_no_space");
    expect(storageFailureReason("storage_unavailable")).toBe("error.code.storage_unavailable");
  });

  it("leaves other errors to the general description", () => {
    expect(storageFailureReason("internal_error")).toBeNull();
    expect(storageFailureReason(null)).toBeNull();
  });
});
