/**
 * This computer as a compute host (docs/specs/compute-capacity.md 八,
 * remote-compute.md 一對多): pure logic.
 *
 * Role: turns the `serving` events (and the last `remote.status` as a fallback)
 * into what the 運算主機 panel on the subtitle page shows — a status dot, a
 * headline in plain words ("正在替 2 台電腦處理（最多 4 台）"), one row per
 * computer using this one (its state, mode, elapsed time and sentence count,
 * never its text), the whole host's load (lib/load.ts, the same view as the
 * rail's), the models in use — and decides when 開始 is blocked; it also words
 * the `host_changed` notice. `main.ts` only renders.
 */

import { joinList, t, tp, type StringKey } from "./i18n";
import { emptyLoad, loadView, pushReading, type LoadState, type LoadView } from "./load";
import type { HostChangedEvent, RemoteServerStatus, ServingEvent, ServingPeer } from "./remote";

export interface ServingState {
  /** A `serving` event arrived since serving started; before that `remote.status` speaks. */
  readonly received: boolean;
  readonly peers: readonly ServingPeer[];
  /** `compute.max_clients` as the last `serving` event said; null before one arrives. */
  readonly maxClients: number | null;
  /** The whole host's load while any computer's session runs (history included). */
  readonly load: LoadState;
}

export function emptyServing(): ServingState {
  return { received: false, peers: [], maxClients: null, load: emptyLoad() };
}

function running(peers: readonly ServingPeer[]): boolean {
  return peers.some((p) => p.session !== null);
}

/**
 * Applies one `serving` event. The chart is the whole host's: it starts afresh
 * when a session starts after none was running, and keeps going while any runs;
 * a reading without a session is not drawn.
 */
export function applyServing(state: ServingState, ev: ServingEvent): ServingState {
  const busy = running(ev.peers);
  let load = busy && running(state.peers) ? state.load : emptyLoad();
  if (busy && ev.metrics !== null) load = pushReading(load, ev.metrics);
  return { received: true, peers: ev.peers, maxClients: ev.max_clients, load };
}

/** The computers using this one: the `serving` events once they arrive, else `remote.status` (no sessions). */
export function servingPeers(state: ServingState, status: RemoteServerStatus | null): readonly ServingPeer[] {
  if (state.received) return state.peers;
  return (status?.peers ?? []).map((p) => ({ ...p, session: null }));
}

/** Other computers hold this one's GPU (or will come back to it): 開始 here must wait. */
export function startBlocked(state: ServingState, status: RemoteServerStatus | null): boolean {
  return servingPeers(state, status).length > 0;
}

/** "12:34", or "1:02:03" from an hour on. */
export function formatElapsed(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  const s = total % 60;
  const m = Math.floor(total / 60) % 60;
  const h = Math.floor(total / 3600);
  const pad = (n: number): string => String(n).padStart(2, "0");
  return h > 0 ? `${h}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`;
}

/** The status dot: waiting (calm), working for someone (live), a dropped link, or a problem. */
export type ServeTone = "waiting" | "busy" | "reconnect" | "error" | "off";

export interface ServeModels {
  asr: { fast: string; final: string };
  translation: { fast: string; final: string };
}

/** One computer using this compute host, as its row in the panel. */
export interface ServePeerRow {
  /** Names the computer for 中斷連線 (`remote_disconnect`). */
  fingerprint: string;
  name: string;
  /** "A・影片翻譯・已處理 3 句・12:34", or that it has not started / lost the connection. */
  text: string;
  /** Lost the connection; its session waits for it. */
  waiting: boolean;
}

export interface ServePanelView {
  tone: ServeTone;
  /** The big line without the rows: also the mode bar's text. */
  headline: string;
  /** The panel's title (the headline). */
  title: string;
  /** The smaller line under it, or null. */
  detail: string | null;
  /** One row per computer using this one; empty when none. */
  peers: ServePeerRow[];
  /** The whole host's load while any session runs; null otherwise. */
  load: LoadView | null;
  /** "辨識：即時 X・完整 Y" and "翻譯：…". */
  asrModels: string;
  translationModels: string;
  /** 配對新電腦 is offered (listening, and fewer computers using this one than the limit). */
  canPair: boolean;
}

export interface ServePanelInput {
  serving: ServingState;
  status: RemoteServerStatus | null;
  models: ServeModels;
  /** `compute.max_clients` from the settings: used until a `serving` event says it. */
  maxClients: number;
  nowMs: number;
}

function modelName(name: string): string {
  return name === "" ? t("serve.modelUnset") : name;
}

const MODE_NAMES: Readonly<Record<string, StringKey>> = {
  media: "mode.media.name",
  interpret: "mode.interpret.name",
};

function peerRow(peer: ServingPeer, nowMs: number): ServePeerRow {
  const base = { fingerprint: peer.fingerprint, name: peer.name };
  if (peer.state === "waiting_resume") {
    return { ...base, text: t("serve.headReconnect", { name: peer.name }), waiting: true };
  }
  const session = peer.session;
  if (!session) return { ...base, text: t("serve.headConnected", { name: peer.name }), waiting: false };
  const modeKey = MODE_NAMES[session.mode];
  // A mode from a newer engine has no name here: the row leaves it out rather than show an identifier.
  const text = modeKey
    ? tp("serve.rowBusy", session.sentences, {
        name: peer.name,
        mode: t(modeKey),
        time: formatElapsed(nowMs - session.started_at_ms),
      })
    : t("serve.withTime", {
        text: tp("serve.headBusy", session.sentences, { name: peer.name }),
        time: formatElapsed(nowMs - session.started_at_ms),
      });
  return { ...base, text, waiting: false };
}

export function servePanelView(input: ServePanelInput): ServePanelView {
  const { serving, status, models, nowMs } = input;
  const peers = servingPeers(serving, status);
  const base = {
    peers: [],
    load: null,
    asrModels: t("serve.asrModels", { fast: modelName(models.asr.fast), final: modelName(models.asr.final) }),
    translationModels: t("serve.translationModels", {
      fast: modelName(models.translation.fast),
      final: modelName(models.translation.final),
    }),
  };
  if (peers.length > 0) {
    const max = serving.maxClients ?? input.maxClients;
    const headline = tp("serve.headMany", peers.length, { max });
    const allWaiting = peers.every((p) => p.state === "waiting_resume");
    return {
      ...base,
      tone: allWaiting ? "reconnect" : "busy",
      headline,
      title: headline,
      detail: allWaiting ? t("serve.detailReconnect") : t("serve.detailPrivate"),
      peers: peers.map((p) => peerRow(p, nowMs)),
      load: running(peers) ? loadView(serving.load) : null,
      // Another computer can still be paired while this one serves, until the limit is reached.
      canPair: status?.listening === true && peers.length < max,
    };
  }
  if (status?.error) {
    const headline = t("serve.headError");
    return { ...base, tone: "error", headline, title: headline, detail: status.error, canPair: false };
  }
  if (status && !status.listening) {
    const headline = t("compute.hintServeOff");
    return { ...base, tone: "off", headline, title: headline, detail: null, canPair: false };
  }
  const headline = t("compute.hintServeWaiting");
  return { ...base, tone: "waiting", headline, title: headline, detail: t("serve.detailWaiting"), canPair: true };
}

// ---------------------------------------------------------------- host_changed

export interface ModelSettings {
  asr: { fast_model: string; final_model: string };
  translation: { fast_model: string; final_model: string };
}

const WHAT: readonly { key: StringKey; before: (s: ModelSettings) => string; after: (e: HostChangedEvent) => string }[] = [
  { key: "serve.what.asrFinal", before: (s) => s.asr.final_model, after: (e) => e.asr.final },
  { key: "serve.what.asrFast", before: (s) => s.asr.fast_model, after: (e) => e.asr.fast },
  { key: "serve.what.translationFinal", before: (s) => s.translation.final_model, after: (e) => e.translation.final },
  { key: "serve.what.translationFast", before: (s) => s.translation.fast_model, after: (e) => e.translation.fast },
];

/**
 * The notice for a `host_changed` event: "A 把完整辨識模型改成 large-v3",
 * comparing with the settings shown before; every change is named when there
 * are several, and a general line when nothing differs (already re-read).
 */
export function hostChangedText(before: ModelSettings | null, ev: HostChangedEvent): string {
  const name = ev.by.trim() === "" ? t("pair.unknownPeer") : ev.by;
  const changes = before
    ? WHAT.filter((w) => w.after(ev) !== "" && w.after(ev) !== w.before(before)).map((w) => ({
        what: t(w.key),
        model: w.after(ev),
      }))
    : [];
  if (changes.length === 1) return t("serve.changedOne", { name, what: changes[0]!.what, model: changes[0]!.model });
  if (changes.length > 1) {
    const list = joinList(changes.map((c) => t("serve.changeItem", { what: c.what, model: c.model })));
    return t("serve.changedMany", { name, changes: list });
  }
  return t("serve.changedOther", { name, asr: ev.asr.final });
}
