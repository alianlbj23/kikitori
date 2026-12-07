/**
 * Turns a failed download (`download_progress` with `state: "error"`) into what the user should do (M3).
 *
 * Role: the engine sends an error code (`network`, `tls`, `integrity`, `disk_full`,
 * `cancelled`, `other`; engine/download_errors.py) and the upstream message
 * for diagnostics. The interface says one plain sentence with the next step;
 * the raw message goes under 「詳細資料」. Engines older than the code are
 * classified from the message as a fallback. One message has its own remedy:
 * Ollama refusing a model that needs a newer Ollama (HTTP 412, seen on a Linux
 * machine with an old Ollama pulling qwen3.5).
 */

import { t, type StringKey } from "./i18n";

export type DownloadErrorCode = "network" | "tls" | "integrity" | "disk_full" | "cancelled" | "other";
export const DOWNLOAD_ERROR_CODES: readonly DownloadErrorCode[] = ["network", "tls", "integrity", "disk_full", "cancelled", "other"];

export function isDownloadErrorCode(v: unknown): v is DownloadErrorCode {
  return (DOWNLOAD_ERROR_CODES as readonly unknown[]).includes(v);
}

/** Ollama's wording for a model newer than the server (its `/api/pull` 412 error). */
const OLLAMA_TOO_OLD = /requires a newer version of ollama/i;

/** Fallback for engines that send no code: the exception names and messages they are known to use. */
const FALLBACK: readonly [RegExp, DownloadErrorCode][] = [
  [/cancel/i, "cancelled"],
  [/InsufficientDiskSpaceError|not enough disk space|no space left on device|not enough space on the disk|ENOSPC/i, "disk_full"],
  [/ModelIntegrityError|SHA-256|checksum/i, "integrity"],
  // Match TLS diagnostics inside older wrappers, not a hostname such as "tls:443".
  [/\bSSL(?:CertVerification|ZeroReturn|WantRead|WantWrite|Syscall|EOF)?Error\b|CERTIFICATE_VERIFY_FAILED|certificate verify failed|\[SSL:|\b(?:SSL|TLS) handshake\b/i, "tls"],
  [
    /ModelDownloadError|OllamaUnreachableError|URLError|ConnectionError|Connection(Reset|Aborted|Refused)|TimeoutError|timed out|IncompleteRead|HTTP \d{3}|cannot connect|network/i,
    "network",
  ],
];

/** The kind of failure: the engine's code, else guessed from its message (older engines). */
export function downloadErrorCode(error: string | null, code: DownloadErrorCode | null = null): DownloadErrorCode {
  if (code !== null) return code;
  if (error === null) return "other";
  return FALLBACK.find(([pattern]) => pattern.test(error))?.[1] ?? "other";
}

const PLAIN: Readonly<Record<DownloadErrorCode, StringKey>> = {
  network: "download.error.network",
  tls: "download.error.tls",
  integrity: "download.error.integrity",
  disk_full: "download.error.diskFull",
  cancelled: "download.error.cancelled",
  other: "download.error.other",
};

/**
 * The reason and the next step in plain words, to follow 「X 下載失敗：」. The
 * raw `error` is not part of it (show it under 「詳細資料」). With neither a
 * message nor a code there is nothing to say but 「未知原因」.
 */
export function downloadErrorText(error: string | null, code: DownloadErrorCode | null = null): string {
  const blank = error === null || error.trim() === "";
  if (blank && code === null) return t("common.unknownReason");
  if (!blank && OLLAMA_TOO_OLD.test(error)) return t("download.ollamaOutdated");
  return t(PLAIN[downloadErrorCode(blank ? null : error, code)]);
}

/** The engine's own words for 「詳細資料」; null when it sent none. */
export function downloadErrorDetails(error: string | null): string | null {
  return error === null || error.trim() === "" ? null : error;
}
