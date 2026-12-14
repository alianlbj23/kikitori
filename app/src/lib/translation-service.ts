/**
 * 「翻譯服務」 on the Settings page (docs/specs/translation-api-key.md 三).
 *
 * Role: pure rules for the service picker and the API key field. The service is
 * not stored anywhere: it is read from `translation.base_url`, and picking one
 * writes that address back. The key itself lives in the system keychain (Rust,
 * `translation_key_*`); this module only sees whether one is stored and its last
 * four characters.
 */

import { isLocalUrl } from "./translation-guide";

export type TranslationService = "ollama" | "deepseek" | "custom";

export const TRANSLATION_SERVICES: readonly TranslationService[] = ["ollama", "deepseek", "custom"];
/** The engine's default (`translation.base_url`); Ollama on this computer. */
export const OLLAMA_BASE_URL = "http://localhost:11434/v1";
/** DeepSeek's OpenAI-compatible API (api-docs.deepseek.com, checked 2026-12-15). */
export const DEEPSEEK_BASE_URL = "https://api.deepseek.com";
const OLLAMA_PORT = "11434";
const DEEPSEEK_HOST = "api.deepseek.com";

function parse(url: string): URL | null {
  try {
    return new URL(url.trim());
  } catch (e) {
    // Half-typed addresses are normal while editing; they simply match no service.
    console.debug("not a URL yet:", url, e);
    return null;
  }
}

/** Which service the address points to. */
export function serviceOf(baseUrl: string): TranslationService {
  const url = parse(baseUrl);
  if (url === null) return "custom";
  if (url.protocol === "https:" && url.hostname.toLowerCase() === DEEPSEEK_HOST) return "deepseek";
  if (url.protocol === "http:" && url.port === OLLAMA_PORT && isLocalUrl(url.href)) return "ollama";
  return "custom";
}

/** The address to save when the user picks `service` (其他 keeps the current one to edit). */
export function baseUrlFor(service: TranslationService, current: string): string {
  if (service === "ollama") return OLLAMA_BASE_URL;
  if (service === "deepseek") return DEEPSEEK_BASE_URL;
  return current.trim();
}

/**
 * The API key field: hidden for the local Ollama; for other services the stored
 * key is only sent over https (the engine's rule), so plain http gets a warning.
 */
export function keyField(baseUrl: string): "hidden" | "applies" | "needs_https" {
  if (serviceOf(baseUrl) === "ollama") return "hidden";
  return parse(baseUrl)?.protocol === "https:" ? "applies" : "needs_https";
}

/** Subtitle text leaves this computer (the privacy and cost note). */
export function sendsTextAway(baseUrl: string): boolean {
  return parse(baseUrl) !== null && !isLocalUrl(baseUrl.trim());
}

/** The app's limit (secrets.rs `MAX_KEY_CHARS`, config/secrets.py `MAX_KEY_CHARS`). */
const MAX_KEY_CHARS = 512;
/** Visible ASCII only, as the app and the engine require. */
const KEY_CHARS = /^[!-~]+$/;

/**
 * What was typed in the key field, checked before it goes to the keychain so the
 * mistake is told in the user's language (the app checks it again).
 */
export function checkKeyInput(raw: string): { key: string; problem: "empty" | "invalid" | null } {
  const key = raw.trim();
  if (key === "") return { key, problem: "empty" };
  if (key.length > MAX_KEY_CHARS || !KEY_CHARS.test(key)) return { key, problem: "invalid" };
  return { key, problem: null };
}

export interface KeyStatus {
  readonly stored: boolean;
  /** Last four characters, or null for short keys. */
  readonly hint: string | null;
  /** `keychain_unavailable` / `keychain_failed` when the keychain could not be read. */
  readonly error: string | null;
}

/** `translation_key_status` / `_set` / `_clear` result; throws on anything else. */
export function parseKeyStatus(raw: unknown): KeyStatus {
  if (typeof raw !== "object" || raw === null) throw new Error("key status: not an object");
  const { stored, hint, error } = raw as Record<string, unknown>;
  if (typeof stored !== "boolean") throw new Error("key status: stored must be a boolean");
  if (hint !== null && (typeof hint !== "string" || hint.length !== 4)) {
    throw new Error("key status: hint must be four characters or null");
  }
  if (error !== null && typeof error !== "string") throw new Error("key status: error must be a string or null");
  return { stored, hint, error };
}
