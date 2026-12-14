/**
 * Where kikitori keeps its downloads (docs/specs/model-storage-location.md):
 * the types and validators for the `storage_*` commands and events.
 *
 * Role: the engine owns the data folder and moves it; this module checks what
 * comes back before Settings › Storage location shows it. Problem codes and
 * phases a newer engine adds are kept apart (`unknownProblems`, phase
 * `"other"`) instead of failing the whole page.
 */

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
