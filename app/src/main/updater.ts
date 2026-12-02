/**
 * In-app updates (tauri-plugin-updater, driven from Rust).
 *
 * Role: checks GitHub Releases' `latest.json` (endpoint and public key are in
 * tauri.conf.json), then lets the user download, install and restart. Check,
 * download and install go through the app's `update_check`／`update_download`／
 * `update_install` commands (`src-tauri/src/updater.rs`), which shut the engine
 * down before the Windows installer replaces its files. Updating quits the app
 * without the exit request the close guard can stop — installing on Windows, the
 * restart elsewhere — so `UpdateUi.beforeQuit` (the page's quit preparation,
 * lib/close-guard.ts) runs right before that step, after the download: edits made
 * while it downloaded are saved too. Copy comes from the i18n dictionary; the
 * caller decides where messages appear.
 */

import { relaunch } from "@tauri-apps/plugin-process";

import { api, describeError } from "../lib/api";
import { t } from "../lib/i18n";
import type { Platform } from "../lib/shortcuts";
import type { UpdateInfo } from "../lib/types";

const CHECK_TIMEOUT_MS = 15_000;
const DOWNLOAD_TIMEOUT_MS = 10 * 60_000;

export interface UpdateUi {
  /** Offer an available update; `install` downloads (once) and installs it. */
  offer(version: string, notes: string | null, install: () => Promise<void>): void;
  progress(percent: number | null): void;
  /** Installed; `restart` relaunches the app. */
  installed(version: string, restart: () => Promise<void>): void;
  failed(message: string): void;
  /** Saves what the page holds and asks about unsaved work before the app quits; false = the user stays. */
  beforeQuit(): Promise<boolean>;
}

function describe(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

/**
 * Checks for an update. Returns the available version or null; throws only for
 * unexpected programming errors — network failures are reported via `ui.failed`
 * when `reportFailures` is set (manual checks) and logged otherwise. `platform`
 * decides which step quits: installing on Windows, the restart elsewhere.
 */
export async function checkForUpdate(ui: UpdateUi, reportFailures: boolean, platform: Platform): Promise<string | null> {
  let update: UpdateInfo | null;
  try {
    update = await api.updateCheck(CHECK_TIMEOUT_MS);
  } catch (e) {
    console.error("update check failed:", describeError(e), e);
    if (reportFailures) ui.failed(t("update.checkFailed", { reason: describe(e) }));
    return null;
  }
  if (!update) return null;
  const found = update;
  const installQuits = platform === "windows";
  // Rust keeps the downloaded package: offering it again after 「留下」 does not download twice.
  let downloaded = false;
  const install = async (): Promise<void> => {
    if (!downloaded) {
      let total: number | null = null;
      let received = 0;
      try {
        await api.updateDownload((event) => {
          if (event.event === "Started") {
            total = event.contentLength;
            ui.progress(total ? 0 : null);
          } else if (event.event === "Progress") {
            received += event.chunkLength;
            ui.progress(total ? Math.min(100, Math.floor((received / total) * 100)) : null);
          }
        }, DOWNLOAD_TIMEOUT_MS);
      } catch (e) {
        console.error("update download failed:", describeError(e), e);
        ui.failed(t("update.failed", { reason: describe(e) }));
        return;
      }
      downloaded = true;
    }
    if (installQuits && !(await ui.beforeQuit())) {
      ui.offer(found.version, found.notes, install);
      return;
    }
    try {
      await api.updateInstall();
    } catch (e) {
      console.error("update install failed:", describeError(e), e);
      ui.failed(t("update.failed", { reason: describe(e) }));
      return;
    }
    // On Windows the app has exited before this point (engine stopped first,
    // then the installer runs); macOS and Linux get here and offer a restart.
    ui.installed(found.version, async () => {
      if (!(await ui.beforeQuit())) return;
      try {
        await relaunch();
      } catch (e) {
        console.error("relaunch failed:", describeError(e), e);
        ui.failed(t("update.relaunchFailed", { reason: describe(e) }));
      }
    });
  };
  ui.offer(found.version, found.notes, install);
  return found.version;
}
