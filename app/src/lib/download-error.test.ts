import { beforeEach, describe, expect, it } from "vitest";

import { downloadErrorCode, downloadErrorDetails, downloadErrorText, isDownloadErrorCode } from "./download-error";
import { setLocale } from "./i18n";

describe("downloadErrorText", () => {
  beforeEach(() => setLocale("zh-TW"));

  it("tells the user to update Ollama when the model needs a newer one", () => {
    // The message a Linux machine with an old Ollama got when pulling qwen3.5.
    const raw =
      "PullError: Ollama: pull model manifest: 412: The model you are attempting to pull requires a newer version of Ollama. Please download the latest version at: https://ollama.com/download";
    const text = downloadErrorText(raw, "other");
    expect(text).toContain("Ollama");
    expect(text).toContain("https://ollama.com/download");
    expect(text).not.toContain("PullError");
  });

  it("says what happened and what to do, by the engine's code", () => {
    expect(downloadErrorText("ModelDownloadError: cannot connect", "network")).toContain("網路");
    expect(downloadErrorText("x", "network")).toContain("重新下載");
    expect(downloadErrorText("x", "integrity")).toContain("已自動刪除");
    expect(downloadErrorText("x", "disk_full")).toContain("空間不足");
    expect(downloadErrorText("x", "cancelled")).toContain("取消");
    expect(downloadErrorText("x", "other")).toContain("診斷資訊");
  });

  it("never shows the raw message as the sentence", () => {
    const raw = "RuntimeError: simulated network failure";
    expect(downloadErrorText(raw, "other")).not.toContain("RuntimeError");
    expect(downloadErrorText("HTTP 500 from /api/pull")).not.toContain("HTTP 500");
  });

  it("names a missing reason", () => {
    expect(downloadErrorText(null)).toBe("未知原因");
    expect(downloadErrorText("  ")).toBe("未知原因");
    // A code alone is enough to say something useful.
    expect(downloadErrorText(null, "network")).toContain("網路");
  });

  it("speaks the interface language", () => {
    setLocale("en");
    expect(downloadErrorText("x", "disk_full")).toMatch(/space/i);
  });
});

describe("downloadErrorCode", () => {
  it("prefers the engine's code", () => {
    expect(downloadErrorCode("SHA-256 mismatch", "network")).toBe("network");
  });

  it("guesses from older engines' messages", () => {
    expect(downloadErrorCode("ModelIntegrityError: model.bin has SHA-256 ab, expected cd; partial file removed")).toBe("integrity");
    expect(downloadErrorCode("ModelDownloadError: cannot connect to https://huggingface.co: [Errno 11001]")).toBe("network");
    expect(downloadErrorCode("ModelDownloadError: not enough disk space in C:\\x: need 3 bytes, have 1")).toBe("disk_full");
    expect(downloadErrorCode("PullError: Ollama: write /blobs/x: no space left on device")).toBe("disk_full");
    expect(downloadErrorCode("DownloadCancelledError: download of model.bin cancelled")).toBe("cancelled");
    expect(downloadErrorCode("OllamaUnreachableError: no response from 127.0.0.1:11434")).toBe("network");
    expect(downloadErrorCode("RuntimeError: boom")).toBe("other");
    expect(downloadErrorCode(null)).toBe("other");
  });

  it("knows the five codes", () => {
    expect(isDownloadErrorCode("disk_full")).toBe(true);
    expect(isDownloadErrorCode("disk")).toBe(false);
    expect(isDownloadErrorCode(null)).toBe(false);
  });
});

describe("downloadErrorDetails", () => {
  it("keeps the engine's words for 詳細資料", () => {
    expect(downloadErrorDetails("RuntimeError: x")).toBe("RuntimeError: x");
    expect(downloadErrorDetails(" ")).toBeNull();
    expect(downloadErrorDetails(null)).toBeNull();
  });
});
