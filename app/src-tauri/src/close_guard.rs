//! Closing the main window while the settings page holds unsaved work (v0.5 WP2).
//!
//! Role: closing the main window quits the app (`lib.rs`). Most settings are
//! saved as soon as they change, but a text field is saved on blur, and the
//! language and glossary sections wait for 套用; the window's close button
//! would drop both. So the main window raises a *guard* while it has such
//! work; a close request then goes to the page (`app://close-requested`)
//! instead of quitting, and the page saves, asks, and quits with `app_exit`.
//!
//! A page that does not answer must never trap the user: it acknowledges each
//! request with `app_close_ack`; one not acknowledged within
//! `ACK_TIMEOUT` quits as before.

use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::time::Duration;

use tauri::{AppHandle, Emitter};

use crate::overlay::MAIN_LABEL;

/// The event the main window receives instead of closing; the payload is the request's number.
pub const EVENT_CLOSE_REQUESTED: &str = "app://close-requested";
/// How long the page has to say it got the request.
pub const ACK_TIMEOUT: Duration = Duration::from_secs(3);

static GUARD: AtomicBool = AtomicBool::new(false);
static LAST_REQUEST: AtomicU64 = AtomicU64::new(0);
static LAST_ACK: AtomicU64 = AtomicU64::new(0);

/// What a close request of the main window does.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CloseAction {
    /// Nothing unsaved: quit at once (the behaviour before WP2).
    Quit,
    /// Hand it to the page (request number `n`).
    AskPage(u64),
}

/// Decides a close request and numbers it when the page is asked.
pub fn on_close_requested() -> CloseAction {
    if !GUARD.load(Ordering::SeqCst) {
        return CloseAction::Quit;
    }
    CloseAction::AskPage(LAST_REQUEST.fetch_add(1, Ordering::SeqCst) + 1)
}

/// The page acknowledged request `n` (it saves or asks the user now).
pub fn acknowledge(n: u64) {
    LAST_ACK.fetch_max(n, Ordering::SeqCst);
}

/// Whether request `n` was acknowledged.
pub fn acknowledged(n: u64) -> bool {
    LAST_ACK.load(Ordering::SeqCst) >= n
}

pub fn set_guard(enabled: bool) {
    GUARD.store(enabled, Ordering::SeqCst);
}

/// Sends request `n` to the page; quits if it cannot be sent or is not acknowledged in time.
pub fn ask_page(app: &AppHandle, n: u64) {
    if let Err(e) = app.emit_to(MAIN_LABEL, EVENT_CLOSE_REQUESTED, n) {
        log::error!("cannot ask the main window about closing: {e}");
        app.exit(0);
        return;
    }
    let app = app.clone();
    std::thread::spawn(move || {
        std::thread::sleep(ACK_TIMEOUT);
        if !acknowledged(n) {
            log::warn!("the main window did not answer close request {n}; quitting");
            app.exit(0);
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    // One test: the state is process-wide, and tests run in parallel.
    #[test]
    fn guard_numbers_requests_and_tracks_acknowledgements() {
        set_guard(false);
        assert_eq!(on_close_requested(), CloseAction::Quit);
        set_guard(true);
        let CloseAction::AskPage(first) = on_close_requested() else {
            panic!("guarded close must ask the page");
        };
        let CloseAction::AskPage(second) = on_close_requested() else {
            panic!("guarded close must ask the page");
        };
        assert!(second > first);
        assert!(!acknowledged(second));
        acknowledge(second);
        assert!(acknowledged(first) && acknowledged(second));
        // An old acknowledgement never counts for a newer request.
        acknowledge(first);
        let CloseAction::AskPage(third) = on_close_requested() else {
            panic!("guarded close must ask the page");
        };
        assert!(!acknowledged(third));
        set_guard(false);
        assert_eq!(on_close_requested(), CloseAction::Quit);
    }
}
