//! Where kikitori keeps its downloads (docs/specs/model-storage-location.md):
//! the commands behind Settings › Storage location.
//!
//! Role: the engine owns the data folder and moves it (`storage.*` methods);
//! these commands check what the webview sends, forward it, and add the two
//! things only the app can do: the system's folder picker and opening the
//! folder in the file manager. The picker runs here (not as a webview dialog
//! permission), so the webview can ask for one folder and nothing else.

use std::path::{Path, PathBuf};
use std::time::Duration;

use serde::Deserialize;
use serde_json::{Value, json};
use tauri::{AppHandle, Manager, State};
use tauri_plugin_dialog::DialogExt;
use tauri_plugin_opener::OpenerExt;

use crate::commands::display_path;
use crate::connection::RequestError;
use crate::engine::EngineBridge;
use crate::overlay::MAIN_LABEL;

type CmdResult<T> = Result<T, RequestError>;

/// Same limit as the engine's `storage.data_dir` (config `MAX_PATH_CHARS`).
pub const MAX_DIR_CHARS: usize = 1024;
/// The picker's title comes from the UI's dictionary.
const MAX_TITLE_CHARS: usize = 200;
/// `storage.info`, `storage.check` and `storage.delete_old` walk the folder;
/// the engine gives up on the disk after 60 s and answers `storage_failed`,
/// and may first finish another background request (up to 45 s).
const STORAGE_DISK: Duration = Duration::from_secs(110);
/// `storage.move` answers at once and moves in the background, but its answer
/// waits in the same queue as the requests above.
const STORAGE_START: Duration = STORAGE_DISK;
const QUICK: Duration = Duration::from_secs(10);

fn invalid(message: impl Into<String>) -> RequestError {
    RequestError::InvalidInput {
        message: message.into(),
    }
}

/// "Move the files" or "only change the place" (`storage.move` `mode`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum StorageMode {
    Move,
    Switch,
}

impl StorageMode {
    fn as_str(self) -> &'static str {
        match self {
            Self::Move => "move",
            Self::Switch => "switch",
        }
    }
}

/// A folder the webview sends: trimmed, absolute, at most [`MAX_DIR_CHARS`],
/// no control characters. `""` (the default place) only where `allow_blank`.
pub fn dir_param(dir: &str, allow_blank: bool) -> CmdResult<String> {
    let text = dir.trim();
    if text.is_empty() {
        return if allow_blank {
            Ok(String::new())
        } else {
            Err(invalid("choose a folder"))
        };
    }
    if text.chars().count() > MAX_DIR_CHARS {
        return Err(invalid(format!(
            "the folder path is longer than {MAX_DIR_CHARS} characters"
        )));
    }
    if text.chars().any(char::is_control) {
        return Err(invalid("the folder path has control characters"));
    }
    if !Path::new(text).is_absolute() {
        return Err(invalid("the folder path must be absolute"));
    }
    Ok(text.to_owned())
}

/// Size, place and free space of the data folder (`storage.info`).
#[tauri::command]
pub async fn storage_info(bridge: State<'_, EngineBridge>) -> CmdResult<Value> {
    bridge
        .request("storage.info", json!({}), STORAGE_DISK)
        .await
}

/// What moving to `dir` would take, and what is in the way (`storage.check`).
/// `""` checks the default place.
#[tauri::command]
pub async fn storage_check(bridge: State<'_, EngineBridge>, dir: String) -> CmdResult<Value> {
    let dir = dir_param(&dir, true)?;
    bridge
        .request("storage.check", json!({ "dir": dir }), STORAGE_DISK)
        .await
}

/// Starts moving to `dir`; progress and the result arrive as
/// `engine://storage-progress` and `engine://storage-done`.
#[tauri::command]
pub async fn storage_move(
    bridge: State<'_, EngineBridge>,
    dir: String,
    mode: StorageMode,
) -> CmdResult<Value> {
    let dir = dir_param(&dir, false)?;
    bridge
        .request(
            "storage.move",
            json!({ "dir": dir, "mode": mode.as_str() }),
            STORAGE_START,
        )
        .await
}

/// Goes back to the default place, moving the files or not.
#[tauri::command]
pub async fn storage_reset(bridge: State<'_, EngineBridge>, mode: StorageMode) -> CmdResult<Value> {
    bridge
        .request(
            "storage.reset",
            json!({ "mode": mode.as_str() }),
            STORAGE_START,
        )
        .await
}

#[tauri::command]
pub async fn storage_cancel(bridge: State<'_, EngineBridge>) -> CmdResult<Value> {
    bridge.request("storage.cancel", json!({}), QUICK).await
}

/// Removes kikitori's files from places no longer in use.
#[tauri::command]
pub async fn storage_delete_old(bridge: State<'_, EngineBridge>) -> CmdResult<Value> {
    bridge
        .request("storage.delete_old", json!({}), STORAGE_DISK)
        .await
}

/// The system's folder picker, over the main window. `None` when the user
/// closes it without choosing.
#[tauri::command]
pub async fn storage_pick_folder(app: AppHandle, title: String) -> CmdResult<Option<String>> {
    let title = title.trim().to_owned();
    if title.chars().count() > MAX_TITLE_CHARS || title.chars().any(char::is_control) {
        return Err(invalid(
            "the dialog title is too long or has control characters",
        ));
    }
    let window = app
        .get_webview_window(MAIN_LABEL)
        .ok_or_else(|| invalid("the main window does not exist"))?;
    let dialog = app.dialog().file().set_title(title).set_parent(&window);
    // Blocks until the user answers: off the async runtime's workers.
    let picked = tauri::async_runtime::spawn_blocking(move || dialog.blocking_pick_folder())
        .await
        .map_err(|e| {
            log::error!("the folder picker failed: {e}");
            invalid(format!("the folder picker failed: {e}"))
        })?;
    let Some(picked) = picked else {
        return Ok(None);
    };
    let path = picked.into_path().map_err(|e| {
        log::error!("the folder picker returned something that is not a folder: {e}");
        invalid(format!("not a folder: {e}"))
    })?;
    Ok(Some(display_path(&path)))
}

/// The folder to show for `root`: itself, or the nearest existing parent
/// (nothing has been downloaded yet, so `…\kikitori` does not exist).
pub fn folder_to_show(root: &Path) -> Option<PathBuf> {
    root.ancestors()
        .find(|dir| dir.is_dir())
        .map(Path::to_path_buf)
}

/// Opens the data folder in the file manager.
#[tauri::command]
pub async fn storage_open_folder(app: AppHandle, bridge: State<'_, EngineBridge>) -> CmdResult<()> {
    let info = bridge
        .request("storage.info", json!({}), STORAGE_DISK)
        .await?;
    let root = info
        .get("root")
        .and_then(Value::as_str)
        .filter(|root| !root.is_empty() && Path::new(root).is_absolute())
        .ok_or_else(|| invalid("the engine did not report the data folder"))?;
    let shown = folder_to_show(Path::new(root))
        .map(|dir| display_path(&dir))
        .ok_or_else(|| invalid(format!("{root} is not available")))?;
    app.opener()
        .open_path(shown.clone(), None::<String>)
        .map_err(|e| {
            log::error!("cannot open {shown}: {e}");
            invalid(format!("cannot open the folder: {e}"))
        })
}

/// Commands this module adds (declared in `build.rs`, granted in `main.json`).
#[cfg(test)]
const COMMANDS: [&str; 8] = [
    "storage_info",
    "storage_check",
    "storage_move",
    "storage_reset",
    "storage_cancel",
    "storage_delete_old",
    "storage_pick_folder",
    "storage_open_folder",
];

#[cfg(test)]
mod tests {
    use super::*;

    fn absolute() -> &'static str {
        if cfg!(windows) {
            r"D:\Models"
        } else {
            "/data/models"
        }
    }

    #[test]
    fn folders_must_be_absolute_and_plain() {
        assert_eq!(
            dir_param(&format!("  {}  ", absolute()), false).unwrap(),
            absolute()
        );
        assert!(dir_param("models", false).is_err());
        assert!(dir_param(&format!("{}\n", absolute()).replace('\n', "\u{7}"), false).is_err());
        let long = format!("{}{}", absolute(), "a".repeat(MAX_DIR_CHARS));
        assert!(dir_param(&long, false).is_err());
    }

    #[test]
    fn blank_means_the_default_place_only_where_allowed() {
        assert_eq!(dir_param("  ", true).unwrap(), "");
        assert!(dir_param("", false).is_err());
    }

    #[test]
    fn modes_are_the_two_the_engine_knows() {
        let mode: StorageMode = serde_json::from_value(json!("move")).unwrap();
        assert_eq!(mode.as_str(), "move");
        let mode: StorageMode = serde_json::from_value(json!("switch")).unwrap();
        assert_eq!(mode.as_str(), "switch");
        assert!(serde_json::from_value::<StorageMode>(json!("copy")).is_err());
    }

    #[test]
    fn a_folder_not_made_yet_shows_its_parent() {
        let dir = std::env::temp_dir();
        assert_eq!(folder_to_show(&dir), Some(dir.clone()));
        let missing = dir.join("kikitori-storage-test-missing").join("kikitori");
        assert_eq!(folder_to_show(&missing), Some(dir));
    }

    fn granted(capability: &str) -> Vec<String> {
        let v: Value = serde_json::from_str(capability).unwrap();
        v["permissions"]
            .as_array()
            .unwrap()
            .iter()
            .filter_map(|p| p.as_str().or_else(|| p["identifier"].as_str()))
            .map(str::to_owned)
            .collect()
    }

    #[test]
    fn storage_commands_are_granted_to_the_main_window_only() {
        let main = granted(include_str!("../capabilities/main.json"));
        let overlay = granted(include_str!("../capabilities/overlay.json"));
        let build = include_str!("../build.rs");
        for command in COMMANDS {
            let permission = format!("allow-{}", command.replace('_', "-"));
            assert!(main.contains(&permission), "main.json lacks {permission}");
            assert!(
                !overlay.contains(&permission),
                "overlay.json grants {permission}"
            );
            assert!(
                build.contains(&format!("\"{command}\"")),
                "build.rs does not declare {command}"
            );
        }
        // The picker runs in Rust: the webviews get no dialog permission.
        for permissions in [&main, &overlay] {
            let dialog: Vec<_> = permissions
                .iter()
                .filter(|p| p.starts_with("dialog:"))
                .collect();
            assert!(
                dialog.is_empty(),
                "a window may open dialogs itself: {dialog:?}"
            );
        }
    }
}
