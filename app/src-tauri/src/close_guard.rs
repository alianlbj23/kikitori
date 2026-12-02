//! Quitting while the settings page holds unsaved work (v0.5 WP2; ⌘Q and other
//! exit requests after the final review).
//!
//! Role: closing the main window quits the app (`lib.rs`). Most settings are
//! saved as soon as they change, but a text field is saved on blur, 本場資訊
//! 800 ms after the last keystroke, the compute host address when it is
//! submitted, and the language and glossary sections wait for 套用; quitting
//! would drop all of them. So the main window raises a *guard* while it has
//! such work; a quit then goes to the page (`app://close-requested`) instead,
//! and the page saves, asks, and quits with `app_exit`.
//!
//! Two doors lead here: the window's close button (`WindowEvent::CloseRequested`)
//! and every exit request (`RunEvent::ExitRequested` with a code: `AppHandle::exit`,
//! the macOS app menu's Quit / ⌘Q, which `lib.rs` turns into one). Exits that
//! cannot be stopped are let through: a restart (`RESTART_EXIT_CODE`, Tauri ignores
//! `prevent_exit` for it — the page saves before it asks for one) and an exit
//! without a code (every window is already gone, nothing is left to ask).
//! Not covered: on macOS the Dock's Quit and logging out send `terminate:`
//! straight to the app (tao has no `applicationShouldTerminate:`), with no event
//! to stop; updates quit without an exit request too, so the page runs its quit
//! preparation itself before them (`main/updater.ts`).
//!
//! A page that does not answer must never trap the user: it acknowledges each
//! request with `app_close_ack`; one not acknowledged within [`ACK_TIMEOUT`]
//! quits as before. Quitting on purpose ([`quit`]: `app_exit`, the timeout, a
//! request that cannot be sent) first marks the exit allowed, so the exit request
//! it causes passes instead of asking the page again (no loop).

use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::time::Duration;

use tauri::{AppHandle, Emitter};

use crate::overlay::MAIN_LABEL;

/// The event the main window receives instead of quitting; the payload is the request's number.
pub const EVENT_CLOSE_REQUESTED: &str = "app://close-requested";
/// How long the page has to say it got the request.
pub const ACK_TIMEOUT: Duration = Duration::from_secs(3);

/// What a close or exit request does.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CloseAction {
    /// Nothing unsaved, or the exit was already decided: quit (the behaviour before WP2).
    Quit,
    /// Hand it to the page (request number `n`).
    AskPage(u64),
}

/// The guard's state. One process-wide instance ([`state`]); tests make their own.
#[derive(Debug)]
pub struct CloseGuard {
    guard: AtomicBool,
    /// Set once the app is quitting on purpose; never cleared (the process ends).
    exit_allowed: AtomicBool,
    last_request: AtomicU64,
    last_ack: AtomicU64,
}

impl Default for CloseGuard {
    fn default() -> Self {
        Self::new()
    }
}

impl CloseGuard {
    pub const fn new() -> Self {
        Self {
            guard: AtomicBool::new(false),
            exit_allowed: AtomicBool::new(false),
            last_request: AtomicU64::new(0),
            last_ack: AtomicU64::new(0),
        }
    }

    /// The page holds unsaved work (`app_close_guard`).
    pub fn set_guard(&self, enabled: bool) {
        self.guard.store(enabled, Ordering::SeqCst);
    }

    /// The main window's close button.
    pub fn on_close_requested(&self) -> CloseAction {
        if self.exit_allowed.load(Ordering::SeqCst) || !self.guard.load(Ordering::SeqCst) {
            return CloseAction::Quit;
        }
        self.next_request()
    }

    /// `RunEvent::ExitRequested` with its `code`. `restart_code` is
    /// `tauri::RESTART_EXIT_CODE` (a parameter so the decision stays plain logic).
    pub fn on_exit_requested(&self, code: Option<i32>, restart_code: i32) -> CloseAction {
        match code {
            // No code: the last window is gone; preventing would leave a process with no window.
            None => CloseAction::Quit,
            // Tauri does not let a restart be prevented; the page saved before it asked for it.
            Some(c) if c == restart_code => CloseAction::Quit,
            Some(_) => self.on_close_requested(),
        }
    }

    /// Lets the next exit request through (the app is quitting on purpose).
    pub fn allow_exit(&self) {
        self.exit_allowed.store(true, Ordering::SeqCst);
    }

    /// The page acknowledged request `n` (it saves or asks the user now).
    pub fn acknowledge(&self, n: u64) {
        self.last_ack.fetch_max(n, Ordering::SeqCst);
    }

    /// Whether request `n` was acknowledged.
    pub fn acknowledged(&self, n: u64) -> bool {
        self.last_ack.load(Ordering::SeqCst) >= n
    }

    fn next_request(&self) -> CloseAction {
        CloseAction::AskPage(self.last_request.fetch_add(1, Ordering::SeqCst) + 1)
    }
}

static STATE: CloseGuard = CloseGuard::new();

/// The app's guard.
pub fn state() -> &'static CloseGuard {
    &STATE
}

/// Quits on purpose: the exit request this causes is let through.
pub fn quit(app: &AppHandle) {
    STATE.allow_exit();
    app.exit(0);
}

/// Sends request `n` to the page; quits if it cannot be sent or is not acknowledged in time.
pub fn ask_page(app: &AppHandle, n: u64) {
    if let Err(e) = app.emit_to(MAIN_LABEL, EVENT_CLOSE_REQUESTED, n) {
        log::error!("cannot ask the main window about closing: {e}");
        quit(app);
        return;
    }
    let app = app.clone();
    std::thread::spawn(move || {
        std::thread::sleep(ACK_TIMEOUT);
        if !STATE.acknowledged(n) {
            log::warn!("the main window did not answer close request {n}; quitting");
            quit(&app);
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    const RESTART: i32 = i32::MAX;

    fn ask(action: CloseAction) -> u64 {
        match action {
            CloseAction::AskPage(n) => n,
            CloseAction::Quit => panic!("a guarded request must ask the page"),
        }
    }

    #[test]
    fn guard_numbers_requests_and_tracks_acknowledgements() {
        let g = CloseGuard::new();
        assert_eq!(g.on_close_requested(), CloseAction::Quit);
        g.set_guard(true);
        let first = ask(g.on_close_requested());
        let second = ask(g.on_close_requested());
        assert!(second > first);
        assert!(!g.acknowledged(second));
        g.acknowledge(second);
        assert!(g.acknowledged(first) && g.acknowledged(second));
        // An old acknowledgement never counts for a newer request.
        g.acknowledge(first);
        let third = ask(g.on_close_requested());
        assert!(!g.acknowledged(third));
        g.set_guard(false);
        assert_eq!(g.on_close_requested(), CloseAction::Quit);
    }

    #[test]
    fn exit_requests_ask_the_page_while_guarded() {
        // ⌘Q (the menu item calls `exit(0)`) and any other `exit(code)`.
        let g = CloseGuard::new();
        assert_eq!(g.on_exit_requested(Some(0), RESTART), CloseAction::Quit);
        g.set_guard(true);
        let n = ask(g.on_exit_requested(Some(0), RESTART));
        // Close button and exit requests share one numbering: one acknowledgement covers both.
        let m = ask(g.on_close_requested());
        assert!(m > n);
        assert!(matches!(
            g.on_exit_requested(Some(1), RESTART),
            CloseAction::AskPage(_)
        ));
    }

    #[test]
    fn exits_that_cannot_be_prevented_pass() {
        let g = CloseGuard::new();
        g.set_guard(true);
        assert_eq!(
            g.on_exit_requested(Some(RESTART), RESTART),
            CloseAction::Quit
        );
        assert_eq!(g.on_exit_requested(None, RESTART), CloseAction::Quit);
    }

    #[test]
    fn quitting_on_purpose_is_not_asked_again() {
        // app_exit / the 3 s timeout: allow, then exit(0) → the exit request must pass (no loop).
        let g = CloseGuard::new();
        g.set_guard(true);
        let n = ask(g.on_exit_requested(Some(0), RESTART));
        g.acknowledge(n);
        g.allow_exit();
        assert_eq!(g.on_exit_requested(Some(0), RESTART), CloseAction::Quit);
        assert_eq!(g.on_close_requested(), CloseAction::Quit);
        // The page clearing or raising the guard afterwards changes nothing.
        g.set_guard(true);
        assert_eq!(g.on_exit_requested(Some(0), RESTART), CloseAction::Quit);
    }
}
