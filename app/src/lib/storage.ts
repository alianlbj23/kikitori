/**
 * Where kikitori keeps its downloads (docs/specs/model-storage-location.md):
 * the types and validators for the `storage_*` commands and events.
 *
 * Role: the engine owns the data folder and moves it; this module checks what
 * comes back before Settings › Storage location shows it. Problem codes and
 * phases a newer engine adds are kept apart (`unknownProblems`, phase
 * `"other"`) instead of failing the whole page.
 */

import { formatBytes } from "./format";
import type { StringKey } from "./i18n";
import type { AppPlatform } from "./types";
import { ValidationError } from "./validate";

export type StorageMode = "move" | "switch";

export const STORAGE_PARTS = ["models", "speakers", "furigana", "gpu_runtime"] as const;
export type StoragePart = (typeof STORAGE_PARTS)[number];

/** `storage.check` problems this UI can explain. */
export const STORAGE_PROBLEMS = [
  "same_as_current",
  "nested",
  "inside_app",
  "not_a_folder",
  "not_writable",
  "no_space",
] as const;
export type StorageProblem = (typeof STORAGE_PROBLEMS)[number];

export interface StorageInfo {
  /** The data folder in use (`…\kikitori`). */
  root: string;
  default_root: string;
  /** The `storage.data_dir` setting; `""` is the default place. */
  data_dir: string;
  custom: boolean;
  /** False when the chosen folder is missing (an unplugged drive). */
  available: boolean;
  free_bytes: number | null;
  used_bytes: number;
  parts: Record<StoragePart, number>;
  /** kikitori files still in places no longer used. */
  old_root_bytes: number;
  moving: boolean;
}

export interface StorageCheck {
  root: string;
  problems: StorageProblem[];
  /** The engine reported a problem this UI does not know (treat as blocking). */
  unknownProblems: boolean;
  free_bytes: number | null;
  needed_bytes: number;
  same_volume: boolean;
  existing: boolean;
}

export interface StorageProgress {
  phase: "copying" | "removing" | "other";
  done_bytes: number;
  total_bytes: number;
}

export type StorageDone =
  | { ok: true; root: string; left_behind_bytes: number }
  | { ok: false; code: string; message: string | null };

type Obj = Record<string, unknown>;

const MAX_PATH = 4096;
const MAX_TEXT = 10_000;
const IDENTIFIER = /^[a-z0-9_]{1,32}$/;

function obj(v: unknown, path: string): Obj {
  if (typeof v !== "object" || v === null || Array.isArray(v)) {
    throw new ValidationError(path, "expected an object");
  }
  return v as Obj;
}

function str(o: Obj, key: string, path: string, max: number): string {
  const v = o[key];
  if (typeof v !== "string") throw new ValidationError(`${path}.${key}`, "expected a string");
  if (v.length > max) throw new ValidationError(`${path}.${key}`, `longer than ${max}`);
  return v;
}

function uint(o: Obj, key: string, path: string): number {
  const v = o[key];
  if (typeof v !== "number" || !Number.isSafeInteger(v) || v < 0) {
    throw new ValidationError(`${path}.${key}`, "expected a non-negative integer");
  }
  return v;
}

function optUint(o: Obj, key: string, path: string): number | null {
  return o[key] === null || o[key] === undefined ? null : uint(o, key, path);
}

function bool(o: Obj, key: string, path: string): boolean {
  const v = o[key];
  if (typeof v !== "boolean") throw new ValidationError(`${path}.${key}`, "expected a boolean");
  return v;
}

/** `storage_info` result. */
export function parseStorageInfo(v: unknown): StorageInfo {
  const p = "storage.info";
  const o = obj(v, p);
  const rawParts = obj(o.parts, `${p}.parts`);
  const parts = Object.fromEntries(STORAGE_PARTS.map((part) => [part, uint(rawParts, part, `${p}.parts`)])) as Record<
    StoragePart,
    number
  >;
  return {
    root: str(o, "root", p, MAX_PATH),
    default_root: str(o, "default_root", p, MAX_PATH),
    data_dir: str(o, "data_dir", p, MAX_PATH),
    custom: bool(o, "custom", p),
    available: bool(o, "available", p),
    free_bytes: optUint(o, "free_bytes", p),
    used_bytes: uint(o, "used_bytes", p),
    parts,
    old_root_bytes: uint(o, "old_root_bytes", p),
    moving: bool(o, "moving", p),
  };
}

/** `storage_check` result. */
export function parseStorageCheck(v: unknown): StorageCheck {
  const p = "storage.check";
  const o = obj(v, p);
  if (!Array.isArray(o.problems)) throw new ValidationError(`${p}.problems`, "expected an array");
  const known: StorageProblem[] = [];
  let unknownProblems = false;
  for (const problem of o.problems) {
    if ((STORAGE_PROBLEMS as readonly unknown[]).includes(problem)) known.push(problem as StorageProblem);
    else unknownProblems = true;
  }
  return {
    root: str(o, "root", p, MAX_PATH),
    problems: known,
    unknownProblems,
    free_bytes: optUint(o, "free_bytes", p),
    needed_bytes: uint(o, "needed_bytes", p),
    same_volume: bool(o, "same_volume", p),
    existing: bool(o, "existing", p),
  };
}

/** `engine://storage-progress` payload. */
export function parseStorageProgress(v: unknown): StorageProgress {
  const p = "storage_progress";
  const o = obj(v, p);
  const phase = o.phase === "copying" || o.phase === "removing" ? o.phase : "other";
  return { phase, done_bytes: uint(o, "done_bytes", p), total_bytes: uint(o, "total_bytes", p) };
}

/** `engine://storage-done` payload. */
export function parseStorageDone(v: unknown): StorageDone {
  const p = "storage_done";
  const o = obj(v, p);
  if (bool(o, "ok", p)) {
    return { ok: true, root: str(o, "root", p, MAX_PATH), left_behind_bytes: uint(o, "left_behind_bytes", p) };
  }
  const code = str(o, "code", p, 32);
  if (!IDENTIFIER.test(code)) throw new ValidationError(`${p}.code`, "expected an identifier");
  const message = o.message === null || o.message === undefined ? null : str(o, "message", p, MAX_TEXT);
  return { ok: false, code, message };
}

/** `storage_move` / `storage_reset` result: `{started: true}`. */
export function parseStorageStarted(v: unknown): boolean {
  return bool(obj(v, "storage.move"), "started", "storage.move");
}

/** `storage_cancel` result: whether a move was running. */
export function parseStorageCancel(v: unknown): boolean {
  return bool(obj(v, "storage.cancel"), "cancelling", "storage.cancel");
}

/** `storage_delete_old` result: what is still left in old places. */
export function parseDeleteOldResult(v: unknown): number {
  return uint(obj(v, "storage.delete_old"), "old_root_bytes", "storage.delete_old");
}

// --- What Settings › Storage location shows (pure; main.ts renders it) ---------

/** Room the engine keeps free on another drive on top of what it moves (`storage.MOVE_MARGIN_BYTES`). */
export const STORAGE_MARGIN_BYTES = 1024 ** 3;

/** A sentence to show: a dictionary key and its parameters. */
export interface Line {
  key: StringKey;
  params?: Record<string, string>;
}

export interface PlanAction {
  mode: StorageMode;
  label: StringKey;
  primary: boolean;
  disabled: boolean;
}

export interface PlanView {
  /** What choosing this folder will do. */
  detail: Line;
  /** Why it cannot (or can only partly) be used. */
  problems: Line[];
  actions: PlanAction[];
}

/** The check of a folder the user picked, as a short plan with its buttons. */
export function planView(check: StorageCheck): PlanView {
  const problems: Line[] = check.problems.map((problem) =>
    problem === "no_space"
      ? {
          key: "storage.problem.no_space",
          params: {
            needed: formatBytes(check.needed_bytes + STORAGE_MARGIN_BYTES),
            free: formatBytes(check.free_bytes),
          },
        }
      : { key: `storage.problem.${problem}` },
  );
  if (check.unknownProblems) problems.push({ key: "storage.problem.unknown" });
  const blocking = check.unknownProblems || check.problems.some((p) => p !== "no_space");
  const noSpace = check.problems.includes("no_space");

  // Nothing to carry over: one button, the engine just changes the place.
  if (check.existing || check.needed_bytes === 0) {
    return {
      detail: { key: check.existing ? "storage.planExisting" : "storage.planNothing" },
      problems,
      actions: [
        {
          mode: "move",
          label: check.existing ? "storage.useExisting" : "storage.changeOnly",
          primary: true,
          disabled: blocking,
        },
      ],
    };
  }
  const size = formatBytes(check.needed_bytes);
  return {
    detail: check.same_volume
      ? { key: "storage.planSameDrive", params: { size } }
      : { key: "storage.planMove", params: { size, free: formatBytes(check.free_bytes) } },
    problems,
    actions: [
      { mode: "move", label: "storage.moveButton", primary: true, disabled: blocking || noSpace },
      { mode: "switch", label: "storage.switchButton", primary: false, disabled: blocking },
    ],
  };
}

export interface ProgressView extends Line {
  /** 0..1 for the bar. */
  fraction: number;
}

export function progressView(progress: StorageProgress): ProgressView {
  const { done_bytes: done, total_bytes: total } = progress;
  const fraction = total > 0 ? Math.min(1, done / total) : 0;
  if (progress.phase === "removing") return { fraction: 1, key: "storage.removing" };
  if (progress.phase === "other") return { fraction, key: "storage.working" };
  return { fraction, key: "storage.copying", params: { done: formatBytes(done), total: formatBytes(total) } };
}

/** Engine codes whose sentence explains a failed move. */
const FAILURE_REASONS: Readonly<Record<string, StringKey>> = {
  storage_busy: "error.code.storage_busy",
  storage_invalid_dir: "error.code.storage_invalid_dir",
  storage_no_space: "error.code.storage_no_space",
  storage_failed: "error.code.storage_failed",
  storage_unavailable: "error.code.storage_unavailable",
};

/** The sentence for a storage engine code; null for codes the general error text explains. */
export function storageFailureReason(code: string | null): StringKey | null {
  return code === null ? null : (FAILURE_REASONS[code] ?? null);
}

export interface DoneView extends Line {
  /** For a failure: the sentence (key) that says why. */
  reason: StringKey | null;
  tone: "ok" | "error";
}

export function doneView(done: StorageDone): DoneView {
  if (done.ok) {
    return done.left_behind_bytes > 0
      ? {
          key: "storage.doneLeftBehind",
          params: { path: done.root, size: formatBytes(done.left_behind_bytes) },
          reason: null,
          tone: "ok",
        }
      : { key: "storage.done", params: { path: done.root }, reason: null, tone: "ok" };
  }
  if (done.code === "cancelled") return { key: "storage.cancelled", reason: null, tone: "ok" };
  return { key: "storage.failed", reason: storageFailureReason(done.code) ?? "error.code.storage_failed", tone: "error" };
}

export interface StorageControlsInput {
  engineReady: boolean;
  /** The last `storage_info`, or null before it was read. */
  info: StorageInfo | null;
  /** A move this window started or was told about (`storage_progress`). */
  moving: boolean;
  /** A check, start, reset or delete request is waiting for the engine. */
  busy: boolean;
}

export type Offer = "hidden" | "disabled" | "enabled";

export interface StorageControls {
  /** 變更位置… */
  change: boolean;
  /** 改回預設位置: only while a chosen folder is used. */
  reset: Offer;
  /** 開啟資料夾 */
  open: boolean;
  /** The chosen folder is missing (an unplugged drive). */
  unavailable: boolean;
  /** The line about kikitori files still in an old place, with 刪除舊檔案. */
  oldFiles: Offer;
}

/**
 * Which of Settings › Storage location's buttons work now. One move or request
 * at a time: the engine would refuse a second one (`storage_busy`) anyway.
 */
export function storageControls(input: StorageControlsInput): StorageControls {
  const { info } = input;
  const moving = input.moving || info?.moving === true;
  const free = input.engineReady && info !== null && !moving && !input.busy;
  const ready = input.engineReady && info !== null;
  return {
    change: free,
    reset: info?.custom ? (free ? "enabled" : "disabled") : "hidden",
    open: ready && info.available,
    unavailable: info !== null && !info.available,
    oldFiles: info !== null && info.old_root_bytes > 0 && !moving ? (free ? "enabled" : "disabled") : "hidden",
  };
}

/** Ollama's own instructions (checked 2026-12-15). */
export const OLLAMA_WINDOWS_DOCS_URL = "https://docs.ollama.com/windows";
export const OLLAMA_FAQ_URL = "https://docs.ollama.com/faq";

export interface OllamaGuide {
  steps: StringKey[];
  /** One more line after the steps (Windows: installing Ollama itself elsewhere). */
  extra: StringKey | null;
  docsUrl: string;
}

/**
 * How to keep Ollama's translation models elsewhere: Ollama's official steps
 * for this platform. kikitori only explains them; it never sets
 * `OLLAMA_MODELS` itself (it affects every program using Ollama, and Ollama
 * must be restarted by the user).
 */
export function ollamaGuide(platform: AppPlatform | null): OllamaGuide {
  switch (platform) {
    case "macos":
      return {
        steps: ["storage.ollama.mac1", "storage.ollama.mac2", "storage.ollama.mac3", "storage.ollama.mac4"],
        extra: null,
        docsUrl: OLLAMA_FAQ_URL,
      };
    case "linux":
      return {
        steps: ["storage.ollama.linux1", "storage.ollama.linux2", "storage.ollama.linux3"],
        extra: null,
        docsUrl: OLLAMA_FAQ_URL,
      };
    case "windows":
    case null:
      return {
        steps: ["storage.ollama.win1", "storage.ollama.win2", "storage.ollama.win3", "storage.ollama.win4"],
        extra: "storage.ollama.winInstall",
        docsUrl: platform === "windows" ? OLLAMA_WINDOWS_DOCS_URL : OLLAMA_FAQ_URL,
      };
  }
}
