/**
 * Saving settings field by field (v0.5 WP2; PLAN「修訂・設定儲存」).
 *
 * Role: the settings page saves each field when it changes instead of with one
 * 「儲存設定」 button. Two things make that safe, and both are plain logic here
 * so they can be tested without a window:
 * - `FieldSaves`: at most one `settings.set` per field is in flight. A newer
 *   value for the same field waits and replaces any older value still waiting,
 *   so the engine always ends with the last value the user chose, whatever the
 *   order the answers come back in (the older caller hears "superseded" and
 *   shows nothing). Different fields save independently: a rejected value in
 *   one never stops another.
 * - `FieldEdits`: which fields the screen must not overwrite when the engine's
 *   settings arrive again (an engine restart refills the form): one being typed
 *   in, one showing a mistake, one whose save failed (its 「重試」 still needs the
 *   value) — and the caller adds the ones with a save in flight.
 * How a value becomes a patch is lib/settings.ts (`settingsFieldPatch`); what the
 * screen shows next to the field is lib/field-status.ts.
 */

export type Patch = Record<string, unknown>;

/** How one `save` ended. */
export type SaveOutcome<R> =
  | { readonly kind: "saved"; readonly result: R }
  | { readonly kind: "failed"; readonly error: unknown }
  /** A newer value of the same field was saved after it; its result says nothing about the field now. */
  | { readonly kind: "superseded" };

interface Waiting<R> {
  readonly patch: Patch;
  readonly key: string;
  readonly resolve: (outcome: SaveOutcome<R>) => void;
}

interface Slot<R> {
  /** The patch being sent now (as JSON), so the same value committed twice is sent once. */
  runningKey: string | null;
  running: Promise<SaveOutcome<R>> | null;
  waiting: Waiting<R> | null;
}

export class FieldSaves<R> {
  private readonly slots = new Map<string, Slot<R>>();

  /** `send` is `settings.set` (it rejects with the engine's error). */
  constructor(private readonly send: (patch: Patch) => Promise<R>) {}

  /** A save of `field` is in flight or waiting. */
  busy(field: string): boolean {
    const slot = this.slots.get(field);
    return slot !== undefined && (slot.running !== null || slot.waiting !== null);
  }

  /** Any field has a save in flight or waiting. */
  anyBusy(): boolean {
    return this.slots.size > 0;
  }

  /**
   * Resolves once every save, including the ones still waiting behind another,
   * has answered (before the window closes, before 恢復預設外觀 writes over them).
   */
  async settled(): Promise<void> {
    // A waiting save starts when the one before it answers, so look again until nothing is left.
    while (this.slots.size > 0) {
      const running = [...this.slots.values()].flatMap((slot) => (slot.running ? [slot.running] : []));
      if (running.length === 0) return;
      await Promise.allSettled(running);
    }
  }

  /**
   * Saves `patch` for `field`. Resolves with the outcome, or "superseded" when a
   * newer save of the field replaced this one (then only the newest reports).
   */
  save(field: string, patch: Patch): Promise<SaveOutcome<R>> {
    const key = JSON.stringify(patch);
    let slot = this.slots.get(field);
    if (!slot) {
      slot = { runningKey: null, running: null, waiting: null };
      this.slots.set(field, slot);
    }
    if (slot.running === null) return this.run(field, slot, patch, key);
    // The same value again while it is being sent (Enter, then blur): one request answers both.
    if (slot.waiting === null && slot.runningKey === key) return slot.running;
    if (slot.waiting?.key === key) {
      const shared = slot.waiting;
      return new Promise((resolve) => {
        slot.waiting = { ...shared, resolve: (o) => (shared.resolve(o), resolve(o)) };
      });
    }
    slot.waiting?.resolve({ kind: "superseded" });
    return new Promise((resolve) => {
      slot.waiting = { patch, key, resolve };
    });
  }

  private run(field: string, slot: Slot<R>, patch: Patch, key: string): Promise<SaveOutcome<R>> {
    const running = this.sendOnce(patch).then((outcome) => {
      slot.running = null;
      slot.runningKey = null;
      const next = slot.waiting;
      if (!next) {
        this.slots.delete(field);
        return outcome;
      }
      slot.waiting = null;
      void this.run(field, slot, next.patch, next.key).then(next.resolve);
      return { kind: "superseded" } as const;
    });
    slot.running = running;
    slot.runningKey = key;
    return running;
  }

  private async sendOnce(patch: Patch): Promise<SaveOutcome<R>> {
    try {
      return { kind: "saved", result: await this.send(patch) };
    } catch (error) {
      return { kind: "failed", error };
    }
  }
}

/** Fields whose value on screen is the user's, not (yet) the saved one. */
export class FieldEdits {
  private readonly typing = new Set<string>();
  private readonly invalid = new Set<string>();
  private readonly failed = new Set<string>();

  /** Typed into (or a slider dragged) and not committed yet. */
  edited(field: string): void {
    this.typing.add(field);
  }

  /** Committed (blur, Enter, a slider let go, a menu or box changed): it is saved or checked now. */
  committed(field: string): void {
    this.typing.delete(field);
  }

  setInvalid(field: string, invalid: boolean): void {
    if (invalid) this.invalid.add(field);
    else this.invalid.delete(field);
  }

  setFailed(field: string, failed: boolean): void {
    if (failed) this.failed.add(field);
    else this.failed.delete(field);
  }

  /** Typed into and not committed: what leaving the page or closing the window commits. */
  uncommitted(): string[] {
    return [...this.typing];
  }

  /** The screen keeps this field as it is when the settings are filled in again. */
  keeps(field: string): boolean {
    return this.typing.has(field) || this.invalid.has(field) || this.failed.has(field);
  }

  /** Fields whose last save failed (their value is only on screen, with 重試). */
  failedFields(): string[] {
    return [...this.failed];
  }

  /** The engine's settings replaced the page (forced refill): nothing is the user's any more. */
  reset(): void {
    this.typing.clear();
    this.invalid.clear();
    this.failed.clear();
  }
}

/**
 * The fields a refill may overwrite: not the ones `edits` keeps, not one with a
 * save in flight (its answer is about to arrive), not the one being typed in.
 */
export function fieldsToRefill<F extends string>(
  fields: readonly F[],
  edits: FieldEdits,
  saving: (field: F) => boolean,
  focused: F | null,
): F[] {
  return fields.filter((f) => f !== focused && !edits.keeps(f) && !saving(f));
}
