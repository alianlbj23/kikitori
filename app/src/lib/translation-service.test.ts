import { describe, expect, it } from "vitest";

import {
  DEEPSEEK_BASE_URL,
  OLLAMA_BASE_URL,
  baseUrlFor,
  checkKeyInput,
  keyField,
  parseKeyStatus,
  sendsTextAway,
  serviceOf,
} from "./translation-service";

describe("serviceOf", () => {
  it("recognises the local Ollama", () => {
    for (const url of [
      "http://localhost:11434/v1",
      "http://localhost:11434/v1/",
      " http://127.0.0.1:11434/v1 ",
      "http://[::1]:11434/v1",
    ]) {
      expect(serviceOf(url), url).toBe("ollama");
    }
  });

  it("recognises DeepSeek over https only", () => {
    for (const url of ["https://api.deepseek.com", "https://api.deepseek.com/", "https://API.DeepSeek.com"]) {
      expect(serviceOf(url), url).toBe("deepseek");
    }
    expect(serviceOf("http://api.deepseek.com")).toBe("custom");
  });

  it("treats everything else as another OpenAI-compatible service", () => {
    for (const url of ["http://localhost:8080/v1", "http://gx10:11434/v1", "https://llm.example/v1", "", "not a url"]) {
      expect(serviceOf(url), url).toBe("custom");
    }
  });
});

describe("baseUrlFor", () => {
  it("fills in the built-in services and keeps a custom address", () => {
    expect(baseUrlFor("ollama", "https://x.test/v1")).toBe(OLLAMA_BASE_URL);
    expect(baseUrlFor("deepseek", OLLAMA_BASE_URL)).toBe(DEEPSEEK_BASE_URL);
    expect(baseUrlFor("custom", "http://gx10:11434/v1")).toBe("http://gx10:11434/v1");
    // Switching to 其他 from a built-in one keeps its address as a starting point.
    expect(baseUrlFor("custom", DEEPSEEK_BASE_URL)).toBe(DEEPSEEK_BASE_URL);
    expect(serviceOf(DEEPSEEK_BASE_URL)).toBe("deepseek");
    expect(serviceOf(OLLAMA_BASE_URL)).toBe("ollama");
  });
});

describe("keyField", () => {
  it("shows the key for https services, a warning for plain http, nothing for the local Ollama", () => {
    expect(keyField(OLLAMA_BASE_URL)).toBe("hidden");
    expect(keyField(DEEPSEEK_BASE_URL)).toBe("applies");
    expect(keyField("https://llm.example/v1")).toBe("applies");
    expect(keyField("HTTPS://llm.example/v1")).toBe("applies");
    expect(keyField("http://192.168.1.5:8000/v1")).toBe("needs_https");
    expect(keyField("http://localhost:8080/v1")).toBe("needs_https");
  });
});

describe("sendsTextAway", () => {
  it("is true for servers on another computer", () => {
    expect(sendsTextAway(DEEPSEEK_BASE_URL)).toBe(true);
    expect(sendsTextAway("http://gx10:11434/v1")).toBe(true);
    expect(sendsTextAway(OLLAMA_BASE_URL)).toBe(false);
    expect(sendsTextAway("http://localhost:8080/v1")).toBe(false);
  });
});

describe("parseKeyStatus", () => {
  it("accepts what translation_key_status returns", () => {
    expect(parseKeyStatus({ stored: true, hint: "abcd", error: null })).toEqual({ stored: true, hint: "abcd", error: null });
    expect(parseKeyStatus({ stored: false, hint: null, error: "keychain_unavailable" })).toEqual({
      stored: false,
      hint: null,
      error: "keychain_unavailable",
    });
  });

  it("rejects anything else", () => {
    for (const bad of [null, "x", {}, { stored: "yes", hint: null, error: null }, { stored: true, hint: 4, error: null }]) {
      expect(() => parseKeyStatus(bad), JSON.stringify(bad)).toThrow();
    }
  });

  it("never keeps more than a short hint", () => {
    expect(() => parseKeyStatus({ stored: true, hint: "a-whole-key-value", error: null })).toThrow();
  });
});

describe("checkKeyInput", () => {
  it("trims what was pasted around the key", () => {
    expect(checkKeyInput("  sk-abc123\n")).toEqual({ key: "sk-abc123", problem: null });
  });

  it("asks for a key when the field is empty", () => {
    expect(checkKeyInput("").problem).toBe("empty");
    expect(checkKeyInput("   ").problem).toBe("empty");
  });

  it("rejects what cannot be a key, as the app's own check does (secrets.rs check_key)", () => {
    for (const bad of ["sk abc", "金鑰", "sk-\u00e9", "x".repeat(513)]) {
      expect(checkKeyInput(bad).problem, bad.slice(0, 20)).toBe("invalid");
    }
    expect(checkKeyInput("x".repeat(512)).problem).toBeNull();
  });
});
