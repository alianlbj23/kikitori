//! kikitori desktop app entry point.
//!
//! Role: assembles the Tauri app — plugins (log, window state, updater, process,
//! opener, global shortcut), managed state (the engine bridge, overlay state, the
//! OBS text output and the pending update), command handlers, the global
//! shortcuts and the app lifecycle (start the engine on launch, shut it down on
//! exit — and before a Windows update exits the app, see `updater.rs` — and quit
//! when the main window closes).

mod close_guard;
mod commands;
mod connection;
mod engine;
mod line_reader;
mod obs;
mod output;
mod overlay;
mod protocol;
mod updater;

use std::sync::Arc;

use serde::Serialize;
use tauri::{AppHandle, Emitter, Manager, RunEvent, WindowEvent};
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
    EngineBridge::new(command, Arc::new(TauriSink { app: app.clone() }))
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
/// switch). Off unregisters every shortcut this app holds, so another app may use
/// the combinations; on registers them again. Registering is skipped when nothing
/// changed: the plugin refuses a second registration of the same keys.
/// Calls are serialized (`SHORTCUTS_APPLY`) so two quick toggles cannot
/// interleave into "enabled" with nothing registered.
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
    let app = tauri::Builder::default()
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
        .manage(OverlayState::default())
        .manage(updater::PendingUpdate::default())
        .setup(|app| {
            let handle = app.handle().clone();
            let obs_file = commands::documents_dir(&handle).map(|d| output::obs_file_path(&d));
            app.manage(ObsOutput::spawn(obs_file));
            register_shortcuts(&handle);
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
                match close_guard::on_close_requested() {
                    close_guard::CloseAction::Quit => window.app_handle().exit(0),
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
            commands::remote_status,
            commands::remote_host_info,
            commands::remote_host_set_models,
            commands::remote_host_download,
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
            updater::update_install,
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

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            if let Some(obs) = handle.try_state::<ObsOutput>() {
                obs.finish();
            }
            if let Some(bridge) = handle.try_state::<EngineBridge>() {
                let bridge = bridge.inner().clone();
                // Bounded by the shutdown/kill timeouts inside `shutdown`.
                tauri::async_runtime::block_on(bridge.shutdown());
            }
        }
    });
}
