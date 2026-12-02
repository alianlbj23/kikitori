// UI 審查用的共用工具：開一個 kikitori 正式版（引擎用假模式：合成聲音、假辨識與翻譯、假 8 GB NVIDIA），
// 以 WebView2 DevTools 協定操作與截圖。每個呼叫端用自己的 port 與 tag，彼此不衝突。
//
//   import { launch, CLICK, SET, sleep, waitFor } from "./lib.mjs";
//   const app = await launch({ tag: "rail", port: 9401, preset: {...settings.json...}, theme: "dark" });
//   await app.page.eval(CLICK("#start")); await app.shot("01-start"); await app.close();

import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import process from "node:process";
import { setTimeout as sleep } from "node:timers/promises";
import { fileURLToPath } from "node:url";

export { sleep };
export const HERE = dirname(fileURLToPath(import.meta.url));
export const REPO = resolve(HERE, "..", "..").replaceAll("\\", "/");
export const APP = join(REPO, "app", "src-tauri", "target", "release", process.platform === "win32" ? "kikitori-app.exe" : "kikitori-app");

class Cdp {
  static async connect(url) {
    const ws = new WebSocket(url);
    await new Promise((ok, fail) => {
      const t = setTimeout(() => fail(new Error(`connect ${url} timed out`)), 10_000);
      ws.addEventListener("open", () => (clearTimeout(t), ok()), { once: true });
      ws.addEventListener("error", () => (clearTimeout(t), fail(new Error(`cannot connect ${url}`))), { once: true });
    });
    return new Cdp(ws);
  }
  constructor(ws) {
    this.ws = ws;
    this.nextId = 1;
    this.pending = new Map();
    this.console = [];
    ws.addEventListener("message", (ev) => {
      const msg = JSON.parse(String(ev.data));
      if (msg.method === "Runtime.consoleAPICalled") {
        this.console.push(`${msg.params.type}: ${msg.params.args.map((a) => a.value ?? a.description).join(" ")}`);
        return;
      }
      if (msg.method === "Runtime.exceptionThrown") {
        this.console.push(`exception: ${msg.params.exceptionDetails?.exception?.description ?? msg.params.exceptionDetails?.text}`);
        return;
      }
      const p = msg.id === undefined ? undefined : this.pending.get(msg.id);
      if (!p) return;
      this.pending.delete(msg.id);
      clearTimeout(p.timer);
      if (msg.error) p.fail(new Error(`${p.method}: ${msg.error.message}`));
      else p.ok(msg.result);
    });
  }
  send(method, params = {}) {
    const id = this.nextId++;
    return new Promise((ok, fail) => {
      const timer = setTimeout(() => (this.pending.delete(id), fail(new Error(`${method} timed out`))), 60_000);
      this.pending.set(id, { ok, fail, timer, method });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
  /** Evaluates JS in the page (awaits promises) and returns the value. */
  async eval(expression) {
    const r = await this.send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) throw new Error(`evaluate: ${r.exceptionDetails.exception?.description ?? r.exceptionDetails.text}`);
    return r.result.value;
  }
  async screenshot(file) {
    const r = await this.send("Page.captureScreenshot", { format: "png" });
    writeFileSync(file, Buffer.from(r.data, "base64"));
  }
  /** Viewport size (narrow-window checks). */
  async size(width, height) {
    await this.send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false });
  }
  /** "dark" | "light": emulates prefers-color-scheme. */
  async theme(scheme) {
    await this.send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: scheme }] });
  }
  /** Simulated keyboard press inside the page (Tab, Enter, Escape, ArrowDown…). */
  async key(key, code = key, keyCode = 0) {
    for (const type of ["keyDown", "keyUp"]) {
      await this.send("Input.dispatchKeyEvent", { type, key, code, windowsVirtualKeyCode: keyCode, nativeVirtualKeyCode: keyCode });
    }
  }
  close() {
    this.ws.close();
  }
}

async function findTargets(port, deadlineMs) {
  const end = Date.now() + deadlineMs;
  while (Date.now() < end) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${port}/json/list`, { signal: AbortSignal.timeout(3000) })).json();
      const pages = list.filter((t) => t.type === "page");
      const overlay = pages.find((t) => t.url.includes("overlay.html"));
      const main = pages.find((t) => t !== overlay && /\/(index\.html)?$/.test(t.url.split("?")[0]));
      if (main && overlay) return { main, overlay };
    } catch {
      // still starting
    }
    await sleep(500);
  }
  throw new Error(`no main/overlay targets on port ${port}`);
}

export async function waitFor(what, fn, timeoutMs = 60_000) {
  const end = Date.now() + timeoutMs;
  for (;;) {
    const v = await fn();
    if (v) return v;
    if (Date.now() > end) throw new Error(`timed out waiting for ${what}`);
    await sleep(300);
  }
}

export const CLICK = (selector) =>
  `(() => { const e = document.querySelector(${JSON.stringify(selector)}); if (!e) return false; e.click(); return true; })()`;
export const SET = (selector, value) =>
  `(() => { const e = document.querySelector(${JSON.stringify(selector)}); if (!e) return false;
     if (e.type === 'checkbox') e.checked = ${JSON.stringify(value)}; else e.value = ${JSON.stringify(value)};
     e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); return true; })()`;
export const TEXT = (selector) =>
  `(() => { const e = document.querySelector(${JSON.stringify(selector)}); return e ? e.innerText : null; })()`;
export const START_STATE = `document.getElementById('start')?.dataset.state ?? null`;

/**
 * Starts the app with a fresh config folder (results/<tag>/config) and the engine in fake mode.
 * `preset` is written as settings.json first (omit for a first run). `locale` defaults to zh-TW.
 * Returns { page, overlay, dir, shot(name), close() }.
 */
export async function launch({ tag, port, preset = null, theme = "dark", locale = "zh-TW", fake = true, extraEnv = {} }) {
  const dir = join(HERE, "results", tag);
  mkdirSync(join(dir, "config"), { recursive: true });
  if (preset) writeFileSync(join(dir, "config", "settings.json"), JSON.stringify(preset));
  const env = {
    ...process.env,
    KIKITORI_CONFIG_DIR: join(dir, "config"),
    WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: `--remote-debugging-port=${port}`,
    WEBVIEW2_USER_DATA_FOLDER: join(dir, "webview2"),
    KIKITORI_ENGINE_CMD: JSON.stringify(["uv", "run", "--project", REPO, "kikitori", "engine"]),
    KIKITORI_ENGINE_CWD: REPO,
    ...(fake ? { KIKITORI_ENGINE_FAKE: "1" } : {}),
    ...extraEnv,
  };
  const child = spawn(APP, [], { cwd: dir, stdio: ["ignore", "ignore", "ignore"], env });
  const exited = new Promise((ok) => child.on("exit", ok));
  const targets = await findTargets(port, 60_000);
  const page = await Cdp.connect(targets.main.webSocketDebuggerUrl);
  const overlay = await Cdp.connect(targets.overlay.webSocketDebuggerUrl);
  await page.send("Runtime.enable");
  await page.theme(theme);
  await waitFor("main window", async () => page.eval(`!!document.getElementById('f-ui-locale')`).catch(() => false), 30_000);
  // locale null: leave the language alone (a first run must not save the settings file before it applies).
  if (locale !== null) await page.eval(SET("#f-ui-locale", locale));
  let n = 0;
  return {
    page,
    overlay,
    dir,
    pid: child.pid,
    async ready(timeoutMs = 90_000) {
      // 「開始」在聲音來源清單載入前是停用的：等它可以按
      await waitFor(
        "engine ready",
        async () => (await page.eval(START_STATE)) === "idle" && !(await page.eval(`document.getElementById('start').disabled`)),
        timeoutMs,
      );
    },
    async shot(name, target = page) {
      n += 1;
      const file = join(dir, `${String(n).padStart(2, "0")}-${name}.png`);
      await target.screenshot(file);
      return file;
    },
    async close() {
      page.close();
      overlay.close();
      child.kill();
      await Promise.race([exited, sleep(5000)]);
    },
  };
}
