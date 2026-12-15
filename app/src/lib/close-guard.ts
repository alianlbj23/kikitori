/**
 * Quitting while the page holds work that is not saved yet (v0.5 WP2, completed
 * after the final review).
 *
 * Role: the plain logic behind the main window's quit flow, so it can be tested
 * without a window. Rust (`close_guard.rs`) hands every quit — the window's
 * close button, ⌘Q, any other exit request — to the page while the page raises
 * the guard (`closeGuardNeeded`); updates run the same preparation before they
 * quit (`main/updater.ts`). `prepareToQuit` is the order of the steps: save what
 * can be saved, ask about sections waiting for 套用, then list what still is not
 * saved and let the user choose (`unsavedAtQuit`), and finish the session-end
 * auto-save. A step that throws never quits silently: the user is asked whether
 * to close anyway; only when even that fails does it quit, because a window that
 * cannot be closed is worse than a lost edit.
 */

/** What the page holds that quitting would drop. */
export interface CloseGuardInput {
  /** 語言／術語表／自訂組合 waiting for 套用. */
  readonly unappliedSections: number;
  /** Typed into and not committed (saved on blur). */
  readonly uncommittedFields: number;
  /** Fields whose last save failed (their value is only on screen). */
  readonly failedFields: number;
  readonly savesInFlight: boolean;
  /** 本場資訊 typed and not saved yet (it saves 800 ms after the last keystroke). */
  readonly sessionInfoUnsaved: boolean;
  /** The compute host address typed and not submitted (`remoteUnsubmitted`). */
  readonly remoteUnsubmitted: boolean;
  /** The session-end auto-save waiting for the engine. */
  readonly sessionEndWaiting: boolean;
  /** The session-end auto-save waiting out 「清除整份紀錄」's undo window. */
  readonly clearUndoWaitingSave: boolean;
  /**
   * kikitori's downloads are being moved (model-storage-location.md). Closing
   * stops the engine, which cancels the move and leaves everything where it
   * was: nothing is lost, but the user should know the move did not finish.
   */
  readonly storageMoving: boolean;
}

/** Whether quitting has to go through the page (Rust `app_close_guard`). */
export function closeGuardNeeded(s: CloseGuardInput): boolean {
  return (
    s.unappliedSections > 0 ||
    s.uncommittedFields > 0 ||
    s.failedFields > 0 ||
    s.savesInFlight ||
    s.sessionInfoUnsaved ||
    s.remoteUnsubmitted ||
    s.sessionEndWaiting ||
    s.clearUndoWaitingSave ||
    s.storageMoving
  );
}

/**
 * The compute host form holds an address that is not saved: typed into (`dirty`)
 * and different from the saved one (`differsFromSaved`; null = no saved settings
 * to compare with, so what was typed is all there is).
 */
export function remoteUnsubmitted(dirty: boolean, differsFromSaved: boolean | null): boolean {
  return dirty && differsFromSaved !== false;
}

/** One thing the quit question lists as not saved. */
export type UnsavedItem =
  | { readonly kind: "field"; readonly field: string }
  | { readonly kind: "session_info" }
  | { readonly kind: "remote" }
  | { readonly kind: "storage_move" };

export interface UnsavedInput {
  /** Fields whose save failed again when quitting retried it. */
  readonly failedFields: readonly string[];
  /** Fields still being saved when quitting stopped waiting. */
  readonly savingFields: readonly string[];
  readonly sessionInfoUnsaved: boolean;
  readonly remoteUnsubmitted: boolean;
  /** Closing now would stop moving the downloads. */
  readonly storageMoving: boolean;
}

/** What would be lost by quitting now, in the order the question lists it. */
export function unsavedAtQuit(s: UnsavedInput): UnsavedItem[] {
  const fields = [...new Set([...s.failedFields, ...s.savingFields])];
  const items: UnsavedItem[] = fields.map((field) => ({ kind: "field", field }));
  if (s.sessionInfoUnsaved) items.push({ kind: "session_info" });
  if (s.remoteUnsubmitted) items.push({ kind: "remote" });
  if (s.storageMoving) items.push({ kind: "storage_move" });
  return items;
}

/** The page's part of each step (main.ts). */
export interface QuitSteps {
  /** Saves what can be saved now: typed fields, failed fields once more, 本場資訊. Bounded in time. */
  saveNow(): Promise<void>;
  /** Asks about sections waiting for 套用 (apply / discard / stay); false = the user stays. */
  settleUnapplied(): Promise<boolean>;
  /** What still is not saved after that. */
  unsaved(): readonly UnsavedItem[];
  /** Lists `items` as not saved; true = close anyway, false = stay. */
  confirmUnsaved(items: readonly UnsavedItem[]): Promise<boolean>;
  /** Runs the session-end auto-save now (bounded in time). */
  finishAutoSave(): Promise<void>;
  /** A step failed; true = close anyway, false = stay. */
  confirmAfterError(error: unknown): Promise<boolean>;
  logError(message: string, error: unknown): void;
}

export type QuitDecision = "quit" | "stay";

/** Runs the steps before quitting; the caller quits only on "quit". */
export async function prepareToQuit(steps: QuitSteps): Promise<QuitDecision> {
  try {
    await steps.saveNow();
    if (!(await steps.settleUnapplied())) return "stay";
    const items = steps.unsaved();
    if (items.length > 0 && !(await steps.confirmUnsaved(items))) return "stay";
    await steps.finishAutoSave();
    return "quit";
  } catch (error) {
    steps.logError("preparing to quit failed:", error);
    try {
      return (await steps.confirmAfterError(error)) ? "quit" : "stay";
    } catch (askError) {
      steps.logError("cannot ask whether to close after the failure; quitting:", askError);
      return "quit";
    }
  }
}
