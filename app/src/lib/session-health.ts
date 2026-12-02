/**
 * Subtitles that stopped without the user pressing 停止, and the one-line
 * status the subtitle window shows.
 *
 * Role: pure rules shared by the main window (the T4 notice and the
 * 「— 字幕中斷 —」 row in the transcript) and the subtitle window's status
 * line (PLAN 修訂・字幕視窗狀態列). Someone watching only the subtitle window
 * must learn that subtitles are loading, stopped, or cannot keep up; when all
 * is well the line stays hidden. main.ts decides with these and pushes the
 * result through Rust (`overlay_set_status`); the overlay only draws it.
 */

import type { StringKey } from "./i18n";
import type { BridgePhase, EngineState } from "./types";

/** What the subtitle window's status line says; "none" hides it. Same names as Rust `OverlayStatus`. */
export type OverlayStatus = "none" | "loading" | "interrupted" | "behind";
export const OVERLAY_STATUSES: readonly OverlayStatus[] = ["none", "loading", "interrupted", "behind"];

/** The engine left `ready` while a session was loading or running: the session is gone. */
export function interruptedByBridge(sessionWasActive: boolean, phase: BridgePhase): boolean {
  return sessionWasActive && phase !== "ready";
}

/**
 * T4: the engine restarted itself in the middle of a session. Its subtitles
 * stopped silently before; now an error notice says so and offers 開始.
 * (A failed engine has its own notice with 重新啟動引擎.)
 */
export function restartedMidSession(sessionWasActive: boolean, phase: BridgePhase): boolean {
  return sessionWasActive && phase === "restarting";
}

/** A running session reported an error (device lost, pipeline failed): its subtitles stopped. */
export function interruptedByStatus(previous: EngineState, next: EngineState): boolean {
  return previous === "running" && next === "error";
}

export interface OverlayStatusInput {
  readonly sessionState: EngineState;
  /** The last session stopped without the user (cleared when a new one starts). */
  readonly interrupted: boolean;
  /** Recognition cannot keep up (lib/metrics.ts backlogHigh) while running. */
  readonly behind: boolean;
}

/** The subtitle window's status line now. */
export function overlayStatus(input: OverlayStatusInput): OverlayStatus {
  switch (input.sessionState) {
    case "loading":
      return "loading";
    case "running":
      return input.behind ? "behind" : "none";
    case "idle":
    case "error":
      return input.interrupted ? "interrupted" : "none";
  }
}

const STATUS_TEXT: Readonly<Record<Exclude<OverlayStatus, "none">, StringKey>> = {
  loading: "overlay.status.loading",
  interrupted: "overlay.status.interrupted",
  behind: "overlay.status.behind",
};

/** The dictionary key of the line's text, or null when the line is hidden. */
export function overlayStatusKey(status: OverlayStatus): StringKey | null {
  return status === "none" ? null : STATUS_TEXT[status];
}

/** A value from Rust or an older build: anything unknown hides the line. */
export function parseOverlayStatus(v: unknown): OverlayStatus {
  return typeof v === "string" && (OVERLAY_STATUSES as readonly string[]).includes(v) ? (v as OverlayStatus) : "none";
}
