// Shared helpers for the v0.5 acceptance run (verify-*.mjs). Screenshots go to results/verify-<tag>/.
import { readFileSync, appendFileSync } from "node:fs";
import { join } from "node:path";
import { launch, sleep, waitFor, HERE } from "./lib.mjs";

export const base = JSON.parse(readFileSync(join(HERE, "results", "transcript-1", "config", "settings.json"), "utf8"));
export const preset = (patch = {}) => {
  const s = structuredClone(base);
  for (const [k, v] of Object.entries(patch)) s[k] = typeof v === "object" && !Array.isArray(v) ? { ...s[k], ...v } : v;
  return s;
};
export const log = (...a) => console.log(...a);
export const ENGINE_READY = `document.getElementById('status-dot').dataset.tone !== 'busy' && !!document.getElementById('device').options.length`;
export const READY = `(() => { const b = document.getElementById('start'); return b.dataset.state === 'idle' && b.getAttribute('aria-disabled') !== 'true'; })()`;
export const ACTIVE = `(() => { const a = document.activeElement; if (!a || a === document.body) return 'BODY';
  return (a.id || a.dataset.action || a.className || a.tagName) + ' [' + (a.getAttribute('aria-label') || a.innerText || a.value || '').trim().replace(/\\s+/g,' ').slice(0, 30) + ']'; })()`;
export const TXT = (sel) => `(document.querySelector(${JSON.stringify(sel)})?.innerText ?? '').replace(/[\\n\\t ]+/g, ' ').trim()`;
export const NOTICES = `[...document.querySelectorAll('#notices .notice')].map(n => (n.dataset.kind||'') + '/' + (n.dataset.key||'') + ': ' + n.innerText.replace(/\\s+/g, ' ').slice(0, 160))`;
export const OVERFLOWX = `(() => { const d = document.documentElement, c = document.querySelector('.content'), m = document.querySelector('.main-area');
  return { doc: d.scrollWidth - d.clientWidth, content: c.scrollWidth - c.clientWidth, main: m ? m.scrollWidth - m.clientWidth : null }; })()`;

export async function enter(page) {
  await page.send("Input.dispatchKeyEvent", { type: "keyDown", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, nativeVirtualKeyCode: 13, text: "\r", unmodifiedText: "\r" });
  await page.send("Input.dispatchKeyEvent", { type: "keyUp", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, nativeVirtualKeyCode: 13 });
}
export async function tab(page, shift = false) {
  const modifiers = shift ? 8 : 0;
  await page.send("Input.dispatchKeyEvent", { type: "keyDown", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9, modifiers });
  await page.send("Input.dispatchKeyEvent", { type: "keyUp", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9, modifiers });
}
export async function arrow(page, dir) {
  const codes = { ArrowDown: 40, ArrowUp: 38, ArrowRight: 39, ArrowLeft: 37 };
  await page.key(dir, dir, codes[dir]);
}

const CONSOLE_FILE = join(HERE, "results", "verify-console.txt");
/** Records console errors/warnings of a scenario to results/verify-console.txt. */
export function recordConsole(name, page, who = "") {
  const bad = page.console.filter((c) => c.startsWith("error") || c.startsWith("exception"));
  const warn = page.console.filter((c) => c.startsWith("warning"));
  appendFileSync(CONSOLE_FILE, `== ${name}${who ? " " + who : ""}: ${bad.length} error(s), ${warn.length} warning(s)\n${bad.map((b) => "  " + b).join("\n")}${bad.length ? "\n" : ""}${warn.slice(0, 8).map((b) => "  " + b.slice(0, 200)).join("\n")}${warn.length ? "\n" : ""}`);
  return bad;
}

export function makeScenario(prefix, port, which) {
  return async function scenario(name, opts, body) {
    if (which !== "all" && which !== name) return;
    log(`\n===== ${prefix}-${name}`);
    const app = await launch({ tag: `verify-${prefix}-${name}`, port, ...opts });
    try {
      await waitFor("engine ready", () => app.page.eval(opts.waitStart ? READY : ENGINE_READY), 120_000);
      if (!opts.keepDialogs) await app.page.eval(`document.querySelectorAll('dialog[open]').forEach((d) => d.close())`);
      if (opts.size) await app.page.size(opts.size[0], opts.size[1]);
      await sleep(1500);
      await body(app, app.page);
    } catch (e) {
      log("ERROR", e.stack ?? e.message);
      await app.shot("error").catch(() => {});
    } finally {
      const errors = recordConsole(`${prefix}-${name}`, app.page);
      log("console errors:", errors.length ? errors : "none");
      await app.close();
    }
  };
}

const ORDER = ["bridge://state", "engine://status", "engine://subtitle", "engine://download-progress", "engine://log", "engine://metrics", "overlay://state", "shortcut://action", "engine://remote", "close"];
/** Maps subscribe()'s listeners (10 now: …remote, closeRequested) and checks the mapping with one subtitle. */
export async function hook(app) {
  const n = await app.page.eval(`(() => { const ids = [...window.__TAURI_INTERNALS__.callbacks.keys()]; return ids.length; })()`);
  for (const off of [n - ORDER.length, n - ORDER.length - 1, n - ORDER.length - 2, n - ORDER.length + 1]) {
    await app.page.eval(`(() => { const ids = [...window.__TAURI_INTERNALS__.callbacks.keys()]; window.__audit = { handlers: {} };
      const order = ${JSON.stringify(ORDER)}; order.forEach((e, i) => window.__audit.handlers[e] = [ids[${off} + i]]); })()`);
    // Probe with the metrics handler shape check: its source should not mention subtitles; use a cheap
    // identity test instead: the subtitle handler adds a row.
    const before = await app.page.eval(`document.querySelectorAll('#transcript > li').length`);
    const src = await app.page.eval(`String(window.__TAURI_INTERNALS__.callbacks.get(window.__audit.handlers['engine://subtitle'][0])).slice(0,200)`);
    if (src.includes("undefined")) continue;
    await emit(app, "engine://subtitle", line(990000, { final: true }));
    await sleep(300);
    const after = await app.page.eval(`document.querySelectorAll('#transcript > li').length`);
    if (after > before) return off;
  }
  throw new Error("could not map listeners");
}
export function emit(app, event, payload) {
  return app.page.eval(`(() => { const ids = window.__audit.handlers[${JSON.stringify(event)}] || [];
    for (const id of ids) window.__TAURI_INTERNALS__.runCallback(id, { event: ${JSON.stringify(event)}, id: 0, payload: ${JSON.stringify(payload)} });
    return ids.length; })()`);
}
const JA = ["みなさんこんばんは、今日も配信を見に来てくれてありがとう", "えっと、今日はね、新しいゲームをやっていこうと思います", "ちょっと待って、これどうやって操作するの？", "あ、コメントありがとう！初見さんいらっしゃい"];
const ZH = ["大家晚安，謝謝今天也來看直播", "嗯，今天想來玩一款新遊戲", "等一下，這個要怎麼操作？", "啊，謝謝留言！第一次來的觀眾歡迎"];
export function line(i, { final = true, speaker = null, stable = null, trStable = null, lang = "ja" } = {}) {
  return {
    utterance_id: i, original: JA[i % JA.length], translation: ZH[i % ZH.length], source_language: lang, target_language: "zh-TW",
    is_final: final, start_sample: i * 64000, end_sample: i * 64000 + 48000, session_id: null,
    stable_chars: final ? null : stable, translation_stable_chars: final ? null : trStable, speaker, voice: null,
  };
}
export { sleep, waitFor };
