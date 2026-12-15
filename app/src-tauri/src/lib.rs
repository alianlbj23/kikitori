//! kikitori desktop app entry point.
//!
//! Role: assembles the Tauri app — plugins (log, window state, updater, process,
//! opener, global shortcut), managed state (the engine bridge, overlay state, the
//! OBS text output and the pending update), command handlers, the global
//! shortcuts (registered once the main window has read the setting, see
//! [`set_shortcuts_enabled`]) and the app lifecycle (start the engine on launch,
//! shut it down on exit — and before a Windows update exits the app, see
//! `updater.rs` — and quit when the main window closes or the user quits, asking
//! the page first while it holds unsaved work, see `close_guard.rs`).

mod close_guard;
mod commands;
mod connection;
mod engine;
mod line_reader;
mod obs;
mod output;
mod overlay;
mod protocol;
mod secrets;
mod storage;
mod updater;

use std::sync::Arc;
use std::time::{Duration, Instant};

use serde::Serialize;
use tauri::menu::{
    AboutMetadata, HELP_SUBMENU_ID, Menu, MenuItem, PredefinedMenuItem, Submenu, WINDOW_SUBMENU_ID,
};
use tauri::{AppHandle, Emitter, Manager, RunEvent, WindowEvent, Wry};
use tauri_plugin_global_shortcut::{GlobalShortcutExt, ShortcutState};
use tauri_plugin_window_state::StateFlags;

use crate::connection::EventSink;
use crate::engine::{BridgePhase, BridgeSink, BridgeStatus, EngineBridge, ResolveInput};
use crate::obs::ObsOutput;
use crate::overlay::{MAIN_LABEL, OVERLAY_LABEL, OverlayState, ShortcutAction};
use crate::protocol::{EngineEvent, EngineState};

const EVENT_SUBTITLE: &str = "engine://subtitle";
const EVENT_STATUS: &str = "engine://status";
const EVENT_DOWNLOAD: &str = "engine://download-progress";
const EVENT_LOG: &str = "engine://log";
/// Input level, backlog and latency once a second (main window status bar).
const EVENT_METRICS: &str = "engine://metrics";
/// Pairing steps and the compute-host server state (T13, docs/specs/remote-compute.md).
const EVENT_REMOTE: &str = "engine://remote";
/// Moving the data folder (docs/specs/model-storage-location.md); main window only.
const EVENT_STORAGE_PROGRESS: &str = "engine://storage-progress";
const EVENT_STORAGE_DONE: &str = "engine://storage-done";
const EVENT_BRIDGE: &str = "bridge://state";
/// Sent to the main window by the "toggle translation" shortcut: switching
/// needs an engine call and the settings, which live there.
const EVENT_SHORTCUT: &str = "shortcut://action";
/// Sent to every window by the "clear subtitles" shortcut (the overlay listens).
const EVENT_OVERLAY_CLEAR: &str = "overlay://clear";
/// Sent to the overlay by the "pause" and "recent lines" shortcuts (G6): both
/// only change what the overlay shows.
const EVENT_OVERLAY_ACTION: &str = "overlay://action";

/// Forwards engine events to every window as Tauri events.
struct TauriSink {
    app: AppHandle,
}

impl TauriSink {
    fn emit<S: Serialize + Clone>(&self, name: &str, payload: S) {
        if let Err(e) = self.app.emit(name, payload) {
            log::error!("cannot emit {name}: {e}");
        }
    }

    fn obs(&self) -> Option<tauri::State<'_, ObsOutput>> {
        self.app.try_state::<ObsOutput>()
    }
}

impl EventSink for TauriSink {
    fn engine_event(&self, event: EngineEvent) {
        match event {
            EngineEvent::Subtitle(p) => {
                if let Some(obs) = self.obs() {
                    obs.on_subtitle(&p);
                }
                self.emit(EVENT_SUBTITLE, p)
            }
            EngineEvent::Status(p) => {
                // The session ended (or failed): OBS must not keep the last line.
                if matches!(p.state, EngineState::Idle | EngineState::Error)
                    && let Some(obs) = self.obs()
                {
                    obs.clear();
                }
                self.emit(EVENT_STATUS, p)
            }
            EngineEvent::DownloadProgress(p) => self.emit(EVENT_DOWNLOAD, p),
            EngineEvent::Log(p) => self.emit(EVENT_LOG, p),
            // Only the main window shows it; the overlay never listens.
            EngineEvent::Metrics(p) => {
                if let Err(e) = self.app.emit_to(MAIN_LABEL, EVENT_METRICS, p) {
                    log::error!("cannot emit {EVENT_METRICS}: {e}");
                }
            }
            // Main window only: the pairing digits and peer names are for the
            // settings page, and the overlay may be captured by OBS on stream.
            EngineEvent::Remote(p) => {
                if let Err(e) = self.app.emit_to(MAIN_LABEL, EVENT_REMOTE, p) {
                    log::error!("cannot emit {EVENT_REMOTE}: {e}");
                }
            }
            // Main window only: folder paths are not for a window that may be on stream.
            EngineEvent::StorageProgress(p) => {
                if let Err(e) = self.app.emit_to(MAIN_LABEL, EVENT_STORAGE_PROGRESS, p) {
                    log::error!("cannot emit {EVENT_STORAGE_PROGRESS}: {e}");
                }
            }
            EngineEvent::StorageDone(p) => {
                if let Err(e) = self.app.emit_to(MAIN_LABEL, EVENT_STORAGE_DONE, p) {
                    log::error!("cannot emit {EVENT_STORAGE_DONE}: {e}");
                }
            }
            // Filtered out by the connection already; nothing to forward.
            EngineEvent::Unknown { name } => log::debug!("unknown event {name} reached the sink"),
        }
    }
}

impl BridgeSink for TauriSink {
    fn bridge_state(&self, status: &BridgeStatus) {
        // A restarting or stopped engine has no session.
        if status.phase != BridgePhase::Ready
            && let Some(obs) = self.obs()
        {
            obs.clear();
        }
        self.emit(EVENT_BRIDGE, status.clone());
    }
}

fn build_bridge(app: &AppHandle) -> EngineBridge {
    let env_cmd = std::env::var(engine::ENGINE_CMD_ENV).ok();
    let env_cwd = std::env::var(engine::ENGINE_CWD_ENV).ok();
    let resource_dir = app
        .path()
        .resource_dir()
        .map_err(|e| log::error!("cannot resolve the resource directory: {e}"))
        .ok();
    let repo_root = engine::compile_time_repo_root();
    let command = engine::resolve_engine_command(&ResolveInput {
        env_cmd: env_cmd.as_deref(),
        env_cwd: env_cwd.as_deref(),
        debug_build: cfg!(debug_assertions),
        resource_dir: resource_dir.as_deref(),
        repo_root: &repo_root,
    });
    if let Err(e) = &command {
        log::error!("engine command: {e}");
    }
    // The translation API key goes from the keychain into every engine it starts.
    let key_store = app.state::<secrets::KeyStoreState>().0.clone();
    EngineBridge::with_spawn_env(
        command,
        Arc::new(TauriSink { app: app.clone() }),
        Arc::new(move || secrets::spawn_env(key_store.as_ref())),
    )
}

fn run_shortcut(app: &AppHandle, action: ShortcutAction) {
    match action {
        ShortcutAction::ClickThrough => {
            let overlay = app.state::<OverlayState>();
            let enabled = !overlay.snapshot().click_through;
            if let Err(e) = commands::apply_click_through(app, &overlay, enabled) {
                log::error!("shortcut could not toggle click-through: {e}");
            }
        }
        ShortcutAction::ToggleTranslation | ShortcutAction::SayAgain => {
            if let Err(e) = app.emit_to(MAIN_LABEL, EVENT_SHORTCUT, action) {
                log::error!("cannot emit {EVENT_SHORTCUT}: {e}");
            }
        }
        ShortcutAction::PauseSubtitles | ShortcutAction::ShowHistory => {
            if let Err(e) = app.emit_to(OVERLAY_LABEL, EVENT_OVERLAY_ACTION, action) {
                log::error!("cannot emit {EVENT_OVERLAY_ACTION}: {e}");
            }
        }
        ShortcutAction::ClearSubtitles => {
            app.state::<ObsOutput>().clear();
            if let Err(e) = app.emit(EVENT_OVERLAY_CLEAR, ()) {
                log::error!("cannot emit {EVENT_OVERLAY_CLEAR}: {e}");
            }
        }
    }
}

/// Applies settings `shortcuts.enabled` (the main window calls
/// `shortcuts_set_enabled` after reading the settings and when the user flips the
/// switch). Nothing is registered at launch: a user who turned the shortcuts off
/// must not have ⌃⌥／Ctrl+Alt combinations taken from other apps while the app
/// starts, so the first call decides (and [`apply_default_shortcuts_later`]
/// covers a page that never calls). Off unregisters every shortcut this app
/// holds, so another app may use the combinations; on registers them. Registering
/// is skipped when nothing changed: the plugin refuses a second registration of
/// the same keys. Calls are serialized (`SHORTCUTS_APPLY`) so two quick toggles —
/// or a toggle and the fallback — cannot interleave into "enabled" with nothing
/// registered.
pub(crate) fn set_shortcuts_enabled(app: &AppHandle, enabled: bool) {
    let _apply = SHORTCUTS_APPLY.lock().unwrap_or_else(|p| p.into_inner());
    let overlay = app.state::<OverlayState>();
    if !overlay.set_shortcuts_enabled(enabled) {
        return;
    }
    if enabled {
        register_shortcuts(app);
    } else if let Err(e) = app.global_shortcut().unregister_all() {
        log::error!("cannot unregister the global shortcuts: {e}");
    }
}

/// Held while the global shortcuts are being turned on or off.
static SHORTCUTS_APPLY: std::sync::Mutex<()> = std::sync::Mutex::new(());

/// The earliest launch registers the default shortcuts (on) without the main
/// window's first `shortcuts_set_enabled`. The page sends it right after reading
/// the settings, a second or two after launch; it never does when the engine
/// cannot start, and the shortcuts (click-through above all) must work then too.
const SHORTCUTS_FALLBACK: Duration = Duration::from_secs(10);
/// While the engine is still starting the page cannot read the setting yet;
/// registering "on" then would take the keys from a user who turned them off,
/// so the fallback waits — up to this long in all.
const SHORTCUTS_FALLBACK_MAX: Duration = Duration::from_secs(60);
/// The page reads the setting as soon as the engine is ready; this long after
/// that, it is not coming (the settings could not be read).
const SHORTCUTS_READY_GRACE: Duration = Duration::from_secs(5);
/// How often the fallback looks at the engine.
const SHORTCUTS_POLL: Duration = Duration::from_millis(500);

/// Whether the fallback registers the defaults now: `elapsed` since launch, the
/// engine's `phase`, and how long it has been ready (`ready_for`, None when not ready).
fn default_shortcuts_due(
    elapsed: Duration,
    phase: Option<BridgePhase>,
    ready_for: Option<Duration>,
) -> bool {
    if elapsed >= SHORTCUTS_FALLBACK_MAX {
        return true;
    }
    if elapsed < SHORTCUTS_FALLBACK {
        return false;
    }
    match phase {
        // No bridge yet, or the engine on its way: the setting can still come.
        None | Some(BridgePhase::Starting | BridgePhase::Restarting) => false,
        Some(BridgePhase::Ready) => ready_for.is_some_and(|d| d >= SHORTCUTS_READY_GRACE),
        // The engine will not answer: the setting cannot be read.
        Some(BridgePhase::Stopped | BridgePhase::Failed) => true,
    }
}

/// Registers the default shortcuts when [`default_shortcuts_due`] says the
/// setting is not coming, unless it arrived first, and tells the windows
/// (`shortcuts_pending` ends).
fn apply_default_shortcuts_later(app: &AppHandle) {
    let app = app.clone();
    std::thread::spawn(move || {
        let started = Instant::now();
        let mut ready_since: Option<Instant> = None;
        loop {
            std::thread::sleep(SHORTCUTS_POLL);
            if !app.state::<OverlayState>().snapshot().shortcuts_pending {
                return;
            }
            let phase = app.try_state::<EngineBridge>().map(|b| b.status().phase);
            ready_since = match phase {
                Some(BridgePhase::Ready) => ready_since.or_else(|| Some(Instant::now())),
                _ => None,
            };
            if default_shortcuts_due(started.elapsed(), phase, ready_since.map(|t| t.elapsed())) {
                break;
            }
        }
        let _apply = SHORTCUTS_APPLY.lock().unwrap_or_else(|p| p.into_inner());
        let overlay = app.state::<OverlayState>();
        if !overlay.settle_default_shortcuts() {
            return;
        }
        log::warn!(
            "the main window did not send shortcuts.enabled after {:?}; registering the default shortcuts",
            started.elapsed()
        );
        register_shortcuts(&app);
        commands::broadcast_overlay(&app, &overlay);
    });
}

/// The macOS app menu's Quit item, replaced (see [`macos_menu`]).
const QUIT_MENU_ID: &str = "kikitori-quit";

/// Tauri's default macOS menu with one change: Quit (⌘Q) is an ordinary item
/// that asks for an exit (`AppHandle::exit` → `RunEvent::ExitRequested`, where
/// the close guard can ask the page), instead of the predefined item, which sends
/// `terminate:` and quits without any event the app could stop. Built on every
/// platform so it is compiled and linted everywhere, installed on macOS only.
fn macos_menu(app: &AppHandle) -> tauri::Result<Menu<Wry>> {
    let pkg = app.package_info();
    let config = app.config();
    let about = AboutMetadata {
        name: Some(pkg.name.clone()),
        version: Some(pkg.version.to_string()),
        copyright: config.bundle.copyright.clone(),
        authors: config.bundle.publisher.clone().map(|p| vec![p]),
        ..Default::default()
    };
    let quit = MenuItem::with_id(
        app,
        QUIT_MENU_ID,
        format!("Quit {}", pkg.name),
        true,
        Some("CmdOrCtrl+Q"),
    )?;
    let app_menu = Submenu::with_items(
        app,
        pkg.name.clone(),
        true,
        &[
            &PredefinedMenuItem::about(app, None, Some(about))?,
            &PredefinedMenuItem::separator(app)?,
            &PredefinedMenuItem::services(app, None)?,
            &PredefinedMenuItem::separator(app)?,
            &PredefinedMenuItem::hide(app, None)?,
            &PredefinedMenuItem::hide_others(app, None)?,
            &PredefinedMenuItem::separator(app)?,
            &quit,
        ],
    )?;
    // ⌘W closes the focused window; on the main window that is the close guard's other door.
    let file_menu = Submenu::with_items(
        app,
        "File",
        true,
        &[&PredefinedMenuItem::close_window(app, None)?],
    )?;
    let edit_menu = Submenu::with_items(
        app,
        "Edit",
        true,
        &[
            &PredefinedMenuItem::undo(app, None)?,
            &PredefinedMenuItem::redo(app, None)?,
            &PredefinedMenuItem::separator(app)?,
            &PredefinedMenuItem::cut(app, None)?,
            &PredefinedMenuItem::copy(app, None)?,
            &PredefinedMenuItem::paste(app, None)?,
            &PredefinedMenuItem::select_all(app, None)?,
        ],
    )?;
    let view_menu = Submenu::with_items(
        app,
        "View",
        true,
        &[&PredefinedMenuItem::fullscreen(app, None)?],
    )?;
    let window_menu = Submenu::with_id_and_items(
        app,
        WINDOW_SUBMENU_ID,
        "Window",
        true,
        &[
            &PredefinedMenuItem::minimize(app, None)?,
            &PredefinedMenuItem::maximize(app, None)?,
            &PredefinedMenuItem::separator(app)?,
            &PredefinedMenuItem::close_window(app, None)?,
        ],
    )?;
    let help_menu = Submenu::with_id_and_items(app, HELP_SUBMENU_ID, "Help", true, &[])?;
    Menu::with_items(
        app,
        &[
            &app_menu,
            &file_menu,
            &edit_menu,
            &view_menu,
            &window_menu,
            &help_menu,
        ],
    )
}

fn register_shortcuts(app: &AppHandle) {
    for action in ShortcutAction::ALL {
        let keys = action.keys();
        let result = app
            .global_shortcut()
            .on_shortcut(keys, move |app, _shortcut, event| {
                if event.state == ShortcutState::Pressed {
                    run_shortcut(app, action);
                }
            });
        let ok = match result {
            Ok(()) => true,
            Err(e) => {
                // Another app may own the combination; the in-app switches
                // still work and the UI says the key is taken.
                log::error!("cannot register global shortcut {keys}: {e}");
                false
            }
        };
        app.state::<OverlayState>()
            .set_shortcut_registered(action, ok);
    }
}

/// Builds and runs the app; blocks until it exits.
pub fn run() {
    let mut builder = tauri::Builder::default();
    if cfg!(target_os = "macos") {
        builder = builder.menu(macos_menu).on_menu_event(|app, event| {
            if event.id().as_ref() == QUIT_MENU_ID {
                // Through RunEvent::ExitRequested below, like any other exit.
                app.exit(0);
            }
        });
    }
    let app = builder
        .plugin(
            tauri_plugin_log::Builder::new()
                .level(log::LevelFilter::Info)
                .build(),
        )
        .plugin(
            // Visibility is deliberately not restored: the overlay is shown when
            // a session starts or the user asks for it.
            tauri_plugin_window_state::Builder::default()
                .with_state_flags(StateFlags::POSITION | StateFlags::SIZE | StateFlags::MAXIMIZED)
                .build(),
        )
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_process::init())
        // Only opens the URLs listed in capabilities/main.json (NVIDIA CUDA EULA,
        // Ollama download, three macOS privacy panes); nothing else.
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        // The folder picker of Settings › Storage location, opened from Rust
        // (`storage::storage_pick_folder`); no window has a dialog permission.
        .plugin(tauri_plugin_dialog::init())
        .manage(OverlayState::default())
        .manage(updater::PendingUpdate::default())
        // The translation API key lives in the OS credential store only.
        .manage(secrets::KeyStoreState(Arc::new(secrets::KeychainStore)))
        .setup(|app| {
            let handle = app.handle().clone();
            let obs_file = commands::documents_dir(&handle).map(|d| output::obs_file_path(&d));
            app.manage(ObsOutput::spawn(obs_file));
            // Not registered yet: the main window applies `shortcuts.enabled` once it has read it.
            apply_default_shortcuts_later(&handle);
            let bridge = build_bridge(&handle);
            app.manage(bridge.clone());
            tauri::async_runtime::spawn(async move {
                if let Err(e) = bridge.start().await {
                    log::error!("engine did not start: {e}");
                }
            });
            Ok(())
        })
        .on_window_event(|window, event| {
            // The overlay has no title bar; closing the main window is how the
            // user quits, so take the overlay (and the engine) down with it.
            // While the settings page holds unsaved work (close_guard.rs), it saves or asks first.
            if window.label() == MAIN_LABEL
                && let WindowEvent::CloseRequested { api, .. } = event
            {
                match close_guard::state().on_close_requested() {
                    close_guard::CloseAction::Quit => close_guard::quit(window.app_handle()),
                    close_guard::CloseAction::AskPage(n) => {
                        api.prevent_close();
                        close_guard::ask_page(window.app_handle(), n);
                    }
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            commands::engine_info,
            commands::hardware_detect,
            commands::models_list,
            commands::models_download,
            commands::models_validate,
            commands::models_pull_translation,
            commands::models_delete,
            commands::models_cancel_download,
            commands::languages_list,
            commands::devices_list,
            commands::settings_get,
            commands::settings_set,
            commands::settings_apply_recommendation,
            commands::settings_preview_recommendation,
            commands::settings_preview_languages,
            commands::session_start,
            commands::session_stop,
            commands::session_set_translation,
            commands::session_set_furigana,
            commands::translation_key_status,
            commands::translation_key_set,
            commands::translation_key_clear,
            commands::remote_status,
            commands::remote_host_info,
            commands::remote_host_set_models,
            commands::remote_host_download,
            commands::remote_host_pull_translation,
            commands::remote_server_set,
            commands::remote_identity_reset,
            commands::remote_disconnect,
            commands::remote_pair_open,
            commands::remote_pair,
            commands::remote_pair_confirm,
            commands::remote_pair_cancel,
            commands::remote_unpair,
            commands::engine_shutdown,
            commands::engine_restart,
            commands::bridge_status,
            commands::app_about,
            commands::open_third_party_licenses,
            commands::output_info,
            commands::transcript_save,
            commands::open_output_folder,
            commands::obs_set_output,
            commands::overlay_get_state,
            commands::overlay_set_style,
            commands::overlay_set_click_through,
            commands::overlay_set_visible,
            commands::overlay_set_locale,
            commands::overlay_set_speaker_names,
            commands::overlay_set_show_translation,
            commands::overlay_set_status,
            commands::overlay_notice,
            commands::overlay_reset_position,
            commands::shortcuts_set_enabled,
            commands::app_close_guard,
            commands::app_close_ack,
            commands::app_exit,
            commands::open_settings_folder,
            updater::update_check,
            updater::update_download,
            updater::update_install,
            storage::storage_info,
            storage::storage_check,
            storage::storage_move,
            storage::storage_reset,
            storage::storage_cancel,
            storage::storage_delete_old,
            storage::storage_pick_folder,
            storage::storage_open_folder,
        ])
        .build(tauri::generate_context!());

    let app = match app {
        Ok(app) => app,
        Err(e) => {
            log::error!("failed to build the Tauri app: {e}");
            eprintln!("kikitori: failed to start: {e}");
            std::process::exit(1);
        }
    };

    app.run(|handle, event| match event {
        // ⌘Q (macos_menu) and every other `exit(code)`: while the page holds
        // unsaved work it saves or asks first, as for the close button.
        RunEvent::ExitRequested { code, api, .. } => {
            if let close_guard::CloseAction::AskPage(n) =
                close_guard::state().on_exit_requested(code, tauri::RESTART_EXIT_CODE)
            {
                api.prevent_exit();
                close_guard::ask_page(handle, n);
            }
        }
        RunEvent::Exit => {
            if let Some(obs) = handle.try_state::<ObsOutput>() {
                obs.finish();
            }
            if let Some(bridge) = handle.try_state::<EngineBridge>() {
                let bridge = bridge.inner().clone();
                // Bounded by the shutdown/kill timeouts inside `shutdown`.
                tauri::async_runtime::block_on(bridge.shutdown());
            }
        }
        _ => {}
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    const S: fn(u64) -> Duration = Duration::from_secs;

    #[test]
    fn the_shortcut_fallback_waits_for_a_starting_engine() {
        // Before 10 s: never.
        assert!(!default_shortcuts_due(
            S(9),
            Some(BridgePhase::Failed),
            None
        ));
        // The engine is still coming up: the page will read the setting, keep waiting.
        assert!(!default_shortcuts_due(
            S(20),
            Some(BridgePhase::Starting),
            None
        ));
        assert!(!default_shortcuts_due(
            S(20),
            Some(BridgePhase::Restarting),
            None
        ));
        assert!(!default_shortcuts_due(S(20), None, None));
        // …but not for ever.
        assert!(default_shortcuts_due(
            S(60),
            Some(BridgePhase::Starting),
            None
        ));
    }

    #[test]
    fn the_shortcut_fallback_applies_when_the_setting_cannot_come() {
        assert!(default_shortcuts_due(
            S(10),
            Some(BridgePhase::Failed),
            None
        ));
        assert!(default_shortcuts_due(
            S(10),
            Some(BridgePhase::Stopped),
            None
        ));
        // Ready a moment ago: the page is reading the settings now.
        assert!(!default_shortcuts_due(
            S(12),
            Some(BridgePhase::Ready),
            Some(S(1))
        ));
        // Ready for a while and still nothing: the settings could not be read.
        assert!(default_shortcuts_due(
            S(12),
            Some(BridgePhase::Ready),
            Some(S(5))
        ));
    }
}
