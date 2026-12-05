import { afterEach, describe, expect, it } from "vitest";

import { setLocale, t } from "./i18n";
import type { RemoteServerStatus, ServingEvent, ServingPeer } from "./remote";
import {
  applyServing,
  emptyServing,
  formatElapsed,
  hostChangedText,
  servePanelView,
  servingPeers,
  startBlocked,
  type ModelSettings,
  type ServeModels,
} from "./serve";

afterEach(() => setLocale("zh-TW"));

const STARTED = 1_795_000_000_000;
const session = { started_at_ms: STARTED, sentences: 12, mode: "media" };
const peer: ServingPeer = { name: "A-PC", fingerprint: "aaaa bbbb", state: "connected", session };
const other: ServingPeer = {
  name: "C-PC",
  fingerprint: "cccc dddd",
  state: "connected",
  session: { started_at_ms: STARTED + 60_000, sentences: 1, mode: "interpret" },
};
const metrics = { final_busy: 0.5, rtf: 0.3, backlog: 0, gpu: null };

function serving(over: Partial<ServingEvent> = {}): ServingEvent {
  return { peers: [peer], max_clients: 4, metrics, ...over };
}

function status(over: Partial<RemoteServerStatus> = {}): RemoteServerStatus {
  return { enabled: true, listening: true, listen_host: "192.168.1.20", port: 47100, error: null, peers: [], ...over };
}

const models: ServeModels = {
  asr: { fast: "large-v3-turbo", final: "large-v3" },
  translation: { fast: "qwen3.5:4b", final: "" },
};

function view(s: ReturnType<typeof emptyServing>, nowMs = STARTED, st = status()): ReturnType<typeof servePanelView> {
  return servePanelView({ serving: s, status: st, models, maxClients: 4, nowMs });
}

describe("serving state", () => {
  it("draws the whole host's load while any session runs, and starts afresh after none ran", () => {
    let s = applyServing(emptyServing(), serving());
    s = applyServing(s, serving({ metrics: { ...metrics, final_busy: 0.95 } }));
    expect(s.load.history).toEqual([0.5, 0.95]);
    expect(s.load.last?.final_busy).toBe(0.95);
    // A second computer starting does not restart the chart: it is the whole host's.
    s = applyServing(s, serving({ peers: [peer, other], metrics: { ...metrics, final_busy: 1 } }));
    expect(s.load.history).toEqual([0.5, 0.95, 1]);
    // No session: nothing is drawn, and the next session starts empty.
    s = applyServing(s, serving({ peers: [{ ...peer, session: null }] }));
    expect(s.load.history).toEqual([]);
    s = applyServing(s, serving());
    expect(s.load.history).toEqual([0.5]);
  });

  it("takes the computers from the events once they come, from remote.status before that", () => {
    const st = status({ peers: [{ name: "From-Status", fingerprint: "eeee ffff", state: "connected" }] });
    expect(servingPeers(emptyServing(), st)).toEqual([
      { name: "From-Status", fingerprint: "eeee ffff", state: "connected", session: null },
    ]);
    expect(startBlocked(emptyServing(), st)).toBe(true);
    const none = applyServing(emptyServing(), serving({ peers: [], metrics: null }));
    expect(servingPeers(none, st)).toEqual([]);
    expect(startBlocked(none, st)).toBe(false);
    expect(startBlocked(emptyServing(), null)).toBe(false);
    // A dropped link still holds the GPU for the resume.
    const waiting = applyServing(emptyServing(), serving({ peers: [{ ...peer, state: "waiting_resume" }] }));
    expect(startBlocked(waiting, null)).toBe(true);
  });

  it("formats the elapsed time", () => {
    expect(formatElapsed(0)).toBe("00:00");
    expect(formatElapsed(754_000)).toBe("12:34");
    expect(formatElapsed(3_723_000)).toBe("1:02:03");
    expect(formatElapsed(-5)).toBe("00:00");
  });
});

describe("the 運算主機 panel", () => {
  it("waits for another computer, offering to pair a new one", () => {
    const v = view(emptyServing());
    expect(v.tone).toBe("waiting");
    expect(v.title).toBe("等別台電腦連進來");
    expect(v.headline).toBe(v.title);
    expect(v.canPair).toBe(true);
    expect(v.peers).toEqual([]);
    expect(v.load).toBeNull();
    expect(v.asrModels).toBe("辨識：即時 large-v3-turbo・完整 large-v3");
    expect(v.translationModels).toBe("翻譯：即時 qwen3.5:4b・完整 還沒設定");
  });

  it("counts the computers against the limit, one row each with its mode, sentences and time, but no text", () => {
    const s = applyServing(emptyServing(), serving({ peers: [peer, other] }));
    const v = view(s, STARTED + 754_000);
    expect(v.tone).toBe("busy");
    expect(v.headline).toBe("正在替 2 台電腦處理（最多 4 台）");
    expect(v.title).toBe(v.headline);
    expect(v.detail).toBe(t("serve.detailPrivate"));
    expect(v.load?.percent).toBe(50);
    expect(v.peers).toEqual([
      { fingerprint: "aaaa bbbb", name: "A-PC", text: "A-PC・影片翻譯・已處理 12 句・12:34", waiting: false },
      { fingerprint: "cccc dddd", name: "C-PC", text: "C-PC・即時口譯・已處理 1 句・11:34", waiting: false },
    ]);
    // Another computer can still be paired below the limit, not at it.
    expect(v.canPair).toBe(true);
    const full = applyServing(emptyServing(), serving({ peers: [peer, other], max_clients: 2 }));
    expect(view(full).canPair).toBe(false);
    setLocale("en");
    const one = applyServing(emptyServing(), serving({ peers: [{ ...peer, session: { ...session, sentences: 1 } }] }));
    const en = view(one);
    expect(en.headline).toBe("Serving 1 computer (up to 4)");
    expect(en.peers[0]?.text).toBe("A-PC · Video translation · 1 sentence done · 00:00");
  });

  it("uses the limit from the settings until a serving event says it", () => {
    const st = status({ peers: [{ name: "A-PC", fingerprint: "aaaa bbbb", state: "connected" }] });
    const v = servePanelView({ serving: emptyServing(), status: st, models, maxClients: 3, nowMs: 0 });
    expect(v.headline).toBe("正在替 1 台電腦處理（最多 3 台）");
    expect(v.peers[0]?.text).toBe(t("serve.headConnected", { name: "A-PC" }));
    expect(v.load).toBeNull();
  });

  it("names a mode it does not know by leaving it out", () => {
    const odd = { ...peer, session: { ...session, mode: "future_mode" } };
    const v = view(applyServing(emptyServing(), serving({ peers: [odd] })), STARTED + 754_000);
    expect(v.peers[0]?.text).toBe("正在替 A-PC 處理・已處理 12 句・12:34");
  });

  it("says when a computer is connected without subtitles, or its link dropped", () => {
    const idle = applyServing(emptyServing(), serving({ peers: [{ ...peer, session: null }], metrics: null }));
    expect(view(idle, 0).peers[0]?.text).toBe(t("serve.headConnected", { name: "A-PC" }));
    const dropped = applyServing(emptyServing(), serving({ peers: [{ ...peer, state: "waiting_resume", session: null }] }));
    const v = view(dropped, 0);
    expect(v.tone).toBe("reconnect");
    expect(v.detail).toBe(t("serve.detailReconnect"));
    expect(v.peers[0]).toMatchObject({ text: "A-PC 的連線中斷，等它重新連上", waiting: true });
    // One computer still working keeps the panel busy.
    const mixed = applyServing(emptyServing(), serving({ peers: [{ ...peer, state: "waiting_resume" }, other] }));
    expect(view(mixed).tone).toBe("busy");
  });

  it("explains a listening problem, and shows the preparation before listening", () => {
    const error = view(emptyServing(), 0, status({ listening: false, error: "port in use" }));
    expect([error.tone, error.headline, error.detail]).toEqual(["error", t("serve.headError"), "port in use"]);
    const off = view(emptyServing(), 0, status({ listening: false }));
    expect([off.tone, off.canPair]).toEqual(["off", false]);
  });
});

describe("host_changed notice", () => {
  const before: ModelSettings = {
    asr: { fast_model: "large-v3-turbo", final_model: "large-v3" },
    translation: { fast_model: "qwen3.5:4b", final_model: "qwen3.5:9b" },
  };
  const ev = {
    by: "A-PC",
    asr: { fast: "large-v3-turbo", final: "large-v3" },
    translation: { fast: "qwen3.5:4b", final: "qwen3.5:9b" },
  };

  it("names who changed which model", () => {
    expect(hostChangedText(before, { ...ev, asr: { ...ev.asr, final: "kotoba" } })).toBe(
      "A-PC 把完整辨識模型改成 kotoba",
    );
    expect(
      hostChangedText(before, { ...ev, asr: { fast: "small", final: "kotoba" }, translation: { ...ev.translation, final: "x:1b" } }),
    ).toBe("A-PC 改了這台的模型：完整辨識模型 → kotoba、即時辨識模型 → small、完整翻譯模型 → x:1b");
  });

  it("still says who changed something when nothing differs (settings already re-read)", () => {
    expect(hostChangedText(before, ev)).toBe("A-PC 改了這台的模型設定（完整辨識：large-v3）");
    expect(hostChangedText(null, ev)).toBe("A-PC 改了這台的模型設定（完整辨識：large-v3）");
    expect(hostChangedText(before, { ...ev, by: " ", asr: { ...ev.asr, final: "k" } })).toBe(
      `${t("pair.unknownPeer")} 把完整辨識模型改成 k`,
    );
  });
});
