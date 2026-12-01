/**
 * Starting a session when its first status event can beat the reply.
 *
 * Role: the engine answers `session.start` with the new session's id, but its
 * `status` events for that session travel on the same pipe and are delivered
 * by Tauri independently, so `loading` and even `running` (or `error`) may
 * reach the main window before the reply does (findings R1/T7: the window
 * went back to 「正在載入模型」 after already listening, and stayed there).
 * The main window therefore sets `loading` after the reply only when the
 * engine has said nothing about that session yet. Setting it before the
 * request instead would end a "session" that never started when the request
 * fails, and the auto-save at the end of a session would save the previous
 * transcript a second time (PLAN 修訂・開始競態).
 */

/** The newest session the engine has reported a state for (ids only grow). */
export class SessionStatusSeen {
  private latest: number | null = null;

  /** A `status` event arrived (null = not about a session). */
  note(sessionId: number | null): void {
    if (sessionId === null) return;
    if (this.latest === null || sessionId > this.latest) this.latest = sessionId;
  }

  /**
   * A restarted engine numbers its sessions from 1 again (engine/server.py
   * `_next_session_id`): what the previous engine reported says nothing about them.
   */
  reset(): void {
    this.latest = null;
  }

  /** The engine already reported a state for `sessionId`. */
  has(sessionId: number): boolean {
    return this.latest !== null && this.latest >= sessionId;
  }
}

export interface StartSessionDeps {
  /** `session.start`; resolves to the new session's id (null from an engine that sends none). */
  readonly request: () => Promise<number | null>;
  readonly seen: SessionStatusSeen;
  /**
   * The reply arrived. `loading`: no status has come for this session yet, so
   * the window should show it loading; otherwise the engine's state stands.
   */
  readonly adopt: (sessionId: number | null, loading: boolean) => void;
}

/**
 * Requests a session and adopts it; a failed request changes nothing (the
 * error propagates). Without an id nothing can be matched, so it shows loading.
 */
export async function runSessionStart(deps: StartSessionDeps): Promise<number | null> {
  const sessionId = await deps.request();
  deps.adopt(sessionId, sessionId === null || !deps.seen.has(sessionId));
  return sessionId;
}
