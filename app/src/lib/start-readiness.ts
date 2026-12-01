/**
 * Whether 「開始」 can be pressed now, and if not, why and what fixes it.
 *
 * Role: one decision behind the start button, the line under it (R4/R5/T12)
 * and, later, the transcript page's "ready to start" checklist (WP1d). A
 * button that is greyed out must say why and what to do (GUIDELINES 一), so
 * every reason comes with the sentence to show and, where the user can fix it
 * here, the action that does. Pure: main.ts passes the state it has and
 * renders the answer.
 */

import { t, type StringKey } from "./i18n";
import { computeRole, formatHostPort, type ComputeSettings } from "./remote";
import type { BridgePhase } from "./types";

/** Why 開始 cannot be pressed (most urgent first, see `startReadiness`). */
export type StartBlockReason =
  /** The engine is starting or restarting by itself. */
  | "engine_starting"
  /** The engine failed or was stopped: only a restart helps. */
  | "engine_failed"
  /** Models for this start are downloading; the start follows by itself. */
  | "downloading"
  /** Another computer is using this one as its compute host (compute-capacity.md 八). */
  | "serving_other"
  /** "用另一台電腦處理" without a compute host address. */
  | "remote_not_configured"
  /** The compute host answered that this computer is not paired with it. */
  | "remote_not_paired";

/** What the note's button does. */
export type StartNoteAction = "restart_engine" | "open_remote_settings" | "pair";

export interface StartReadinessInput {
  /** The engine bridge's phase; null before the first report. */
  readonly bridgePhase: BridgePhase | null;
  /** A session is loading or running: the button stops it, which is always allowed. */
  readonly sessionActive: boolean;
  /** Models are being downloaded for a start (lib/start-downloads.ts). */
  readonly startFlowActive: boolean;
  readonly compute: ComputeSettings;
  /** Another computer is using this one right now (lib/serve.ts startBlocked); only matters in the serve role. */
  readonly servingOther: boolean;
  /** Error code of the last `remote_host_info` (e.g. `remote_not_paired`); null when fine or not asked. */
  readonly hostInfoCode: string | null;
}

export interface StartReadiness {
  /** The button does something when pressed (start, or stop a running session). */
  readonly canPress: boolean;
  readonly reason: StartBlockReason | null;
  readonly action: StartNoteAction | null;
}

const READY: StartReadiness = { canPress: true, reason: null, action: null };

function blocked(reason: StartBlockReason, action: StartNoteAction | null = null): StartReadiness {
  return { canPress: false, reason, action };
}

/**
 * The start button's state. Stopping is never blocked; for starting, engine
 * problems come first (nothing else matters without it), then a start already
 * on its way, then this computer's role.
 */
export function startReadiness(input: StartReadinessInput): StartReadiness {
  if (input.sessionActive) return READY;
  switch (input.bridgePhase) {
    case null:
    case "starting":
    case "restarting":
      return blocked("engine_starting");
    case "failed":
    case "stopped":
      return blocked("engine_failed", "restart_engine");
    case "ready":
      break;
  }
  if (input.startFlowActive) return blocked("downloading");
  const role = computeRole(input.compute);
  if (role === "serve" && input.servingOther) return blocked("serving_other");
  if (role === "remote") {
    if (input.compute.host === "") return blocked("remote_not_configured", "open_remote_settings");
    if (input.hostInfoCode === "remote_not_paired") return blocked("remote_not_paired", "pair");
  }
  return READY;
}

const REASON_TEXT: Readonly<Record<StartBlockReason, StringKey>> = {
  engine_starting: "start.note.engineStarting",
  engine_failed: "start.note.engineFailed",
  downloading: "start.note.downloading",
  serving_other: "serve.startBlocked",
  remote_not_configured: "start.note.remoteNotConfigured",
  remote_not_paired: "start.note.remoteNotPaired",
};

const ACTION_TEXT: Readonly<Record<StartNoteAction, StringKey>> = {
  restart_engine: "engine.restart",
  open_remote_settings: "compute.goSettings",
  pair: "start.action.pair",
};

/** The line under the button: why it waits (null = nothing to say) and the fix's label. */
export function startNoteView(
  readiness: StartReadiness,
  compute: ComputeSettings,
): { text: string; actionLabel: string | null } | null {
  if (!readiness.reason) return null;
  return {
    text: t(REASON_TEXT[readiness.reason], { host: formatHostPort(compute.host, compute.port) }),
    actionLabel: readiness.action ? t(ACTION_TEXT[readiness.action]) : null,
  };
}
