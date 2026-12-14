//! Translation API key in the system keychain (docs/specs/translation-api-key.md).
//!
//! Role: the app's only copy of the key the user pasted in Settings > Translation.
//! It lives in the OS credential store (Windows Credential Manager, macOS Keychain,
//! Linux Secret Service), never in settings.json, logs or the repo. The engine gets
//! it in the `KIKITORI_APP_TRANSLATE_KEY` environment variable when it starts (and
//! takes it out of its environment right away), and through
//! `secrets.set_translation_key` when the user changes it while the engine runs.

use std::sync::Arc;
#[cfg(test)]
use std::sync::Mutex;

use serde::Serialize;

/// Keychain service and account names of the key.
pub const SERVICE: &str = "kikitori";
pub const ACCOUNT: &str = "translation-api-key";
/// Environment variable the engine reads (and removes) at start.
pub const APP_KEY_ENV: &str = "KIKITORI_APP_TRANSLATE_KEY";
/// Same limits as the engine's `config.secrets.check_key`.
pub const MAX_KEY_CHARS: usize = 512;
/// Keys shorter than this show no hint: four characters would be most of them.
const HINT_MIN_CHARS: usize = 12;

/// Why the keychain could not be used. Messages come from the platform and never
/// contain the key.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum StoreError {
    /// No credential store on this system, or access to it was refused
    /// (e.g. Linux without a Secret Service, a locked keychain).
    Unavailable(String),
    /// The store is there but the operation failed.
    Failed(String),
}

impl StoreError {
    /// Error code for the UI (`error.code.<code>` in the locales).
    pub fn code(&self) -> &'static str {
        match self {
            StoreError::Unavailable(_) => "keychain_unavailable",
            StoreError::Failed(_) => "keychain_failed",
        }
    }

    pub fn detail(&self) -> &str {
        match self {
            StoreError::Unavailable(d) | StoreError::Failed(d) => d,
        }
    }
}

/// Where the key is kept; the keychain in the app, memory in tests.
pub trait KeyStore: Send + Sync {
    fn get(&self) -> Result<Option<String>, StoreError>;
    fn set(&self, key: &str) -> Result<(), StoreError>;
    /// Removing a key that is not there succeeds.
    fn delete(&self) -> Result<(), StoreError>;
}

/// The OS credential store through the `keyring` crate.
pub struct KeychainStore;

impl KeychainStore {
    fn entry() -> Result<keyring::Entry, StoreError> {
        keyring::Entry::new(SERVICE, ACCOUNT).map_err(store_error)
    }
}

fn store_error(e: keyring::Error) -> StoreError {
    match e {
        keyring::Error::NoDefaultStore | keyring::Error::NoStorageAccess(_) => {
            StoreError::Unavailable(e.to_string())
        }
        // Bad bytes in the store would echo them: describe the kind only.
        keyring::Error::BadEncoding(_) | keyring::Error::BadDataFormat(..) => {
            StoreError::Failed("the stored key is not valid text".into())
        }
        other => StoreError::Failed(other.to_string()),
    }
}

impl KeyStore for KeychainStore {
    fn get(&self) -> Result<Option<String>, StoreError> {
        match Self::entry()?.get_password() {
            Ok(key) => Ok(Some(key)),
            Err(keyring::Error::NoEntry) => Ok(None),
            Err(e) => Err(store_error(e)),
        }
    }

    fn set(&self, key: &str) -> Result<(), StoreError> {
        Self::entry()?.set_password(key).map_err(store_error)
    }

    fn delete(&self) -> Result<(), StoreError> {
        match Self::entry()?.delete_credential() {
            Ok(()) | Err(keyring::Error::NoEntry) => Ok(()),
            Err(e) => Err(store_error(e)),
        }
    }
}

/// In-memory store for tests.
#[cfg(test)]
#[derive(Default)]
pub struct MemoryStore {
    key: Mutex<Option<String>>,
    fail: Mutex<Option<StoreError>>,
}

#[cfg(test)]
impl MemoryStore {
    /// Makes every later operation fail with `error`.
    pub fn fail_with(&self, error: StoreError) {
        *self.fail.lock().unwrap_or_else(|p| p.into_inner()) = Some(error);
    }

    fn check(&self) -> Result<(), StoreError> {
        match &*self.fail.lock().unwrap_or_else(|p| p.into_inner()) {
            Some(e) => Err(e.clone()),
            None => Ok(()),
        }
    }

    fn slot(&self) -> std::sync::MutexGuard<'_, Option<String>> {
        self.key.lock().unwrap_or_else(|p| p.into_inner())
    }
}

#[cfg(test)]
impl KeyStore for MemoryStore {
    fn get(&self) -> Result<Option<String>, StoreError> {
        self.check()?;
        Ok(self.slot().clone())
    }

    fn set(&self, key: &str) -> Result<(), StoreError> {
        self.check()?;
        *self.slot() = Some(key.to_string());
        Ok(())
    }

    fn delete(&self) -> Result<(), StoreError> {
        self.check()?;
        *self.slot() = None;
        Ok(())
    }
}

/// The key store managed as Tauri state.
#[derive(Clone)]
pub struct KeyStoreState(pub Arc<dyn KeyStore>);

/// Trims and validates a key: 1–512 visible ASCII characters (it goes into an
/// HTTP header). The error never contains the key.
pub fn check_key(raw: &str) -> Result<String, &'static str> {
    let key = raw.trim();
    if key.is_empty() {
        return Err("the API key is empty");
    }
    if key.chars().count() > MAX_KEY_CHARS {
        return Err("the API key is longer than 512 characters");
    }
    if !key.bytes().all(|b| b.is_ascii_graphic()) {
        return Err("the API key may only contain visible ASCII characters");
    }
    Ok(key.to_string())
}

/// Last four characters for the UI; `None` for short keys.
pub fn hint(key: &str) -> Option<String> {
    (key.len() >= HINT_MIN_CHARS).then(|| key[key.len() - 4..].to_string())
}

/// What the Settings page shows about the stored key.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct KeyStatus {
    pub stored: bool,
    pub hint: Option<String>,
    /// `keychain_unavailable` / `keychain_failed` when the store could not be read.
    pub error: Option<String>,
}

impl KeyStatus {
    pub fn of(key: Option<&str>) -> Self {
        Self {
            stored: key.is_some(),
            hint: key.and_then(hint),
            error: None,
        }
    }

    pub fn failed(error: &StoreError) -> Self {
        Self {
            stored: false,
            hint: None,
            error: Some(error.code().to_string()),
        }
    }
}

/// Reads the store for the UI.
pub fn status(store: &dyn KeyStore) -> KeyStatus {
    match store.get() {
        Ok(key) => KeyStatus::of(key.as_deref()),
        Err(e) => {
            log::warn!("cannot read the translation API key: {}", e.detail());
            KeyStatus::failed(&e)
        }
    }
}

/// Environment for a new engine process: the stored key, if there is a valid one.
/// Failures are logged (without the key) and the engine starts without it.
pub fn spawn_env(store: &dyn KeyStore) -> Vec<(String, String)> {
    match store.get() {
        Ok(Some(key)) => match check_key(&key) {
            Ok(key) => vec![(APP_KEY_ENV.to_string(), key)],
            Err(why) => {
                log::warn!("ignoring the stored translation API key: {why}");
                Vec::new()
            }
        },
        Ok(None) => Vec::new(),
        Err(e) => {
            log::warn!(
                "cannot read the translation API key for the engine: {}",
                e.detail()
            );
            Vec::new()
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Fake keys are assembled at run time so the source has nothing that looks
    /// like a real key (gitleaks would block the commit).
    fn fake(parts: &[&str]) -> String {
        parts.join("-")
    }

    #[test]
    fn check_key_trims_and_rejects_bad_values() {
        let key = fake(&["sk", "rust", "test", "key", "0001", "abcd"]);
        assert_eq!(check_key(&format!("  {key}\n")), Ok(key.clone()));
        for bad in [
            String::new(),
            "   ".into(),
            "a".repeat(MAX_KEY_CHARS + 1),
            format!("{key}é"),
            format!("{} {}", &key[..5], &key[5..]),
            format!("{key}\u{0}"),
        ] {
            let err = check_key(&bad).expect_err("must be rejected");
            assert!(!err.contains(&key), "error must not echo the key");
        }
        assert!(check_key(&"a".repeat(MAX_KEY_CHARS)).is_ok());
    }

    #[test]
    fn hint_shows_the_last_four_of_long_keys_only() {
        let key = fake(&["sk", "rust", "test", "key", "0001", "abcd"]);
        assert_eq!(hint(&key).as_deref(), Some("abcd"));
        assert_eq!(hint("short-key"), None);
    }

    #[test]
    fn status_and_spawn_env_follow_the_store() {
        let store = MemoryStore::default();
        assert_eq!(status(&store), KeyStatus::of(None));
        assert!(spawn_env(&store).is_empty());

        let key = fake(&["sk", "rust", "test", "key", "0002", "wxyz"]);
        store.set(&key).unwrap();
        assert_eq!(
            status(&store),
            KeyStatus {
                stored: true,
                hint: Some("wxyz".into()),
                error: None
            }
        );
        assert_eq!(spawn_env(&store), vec![(APP_KEY_ENV.to_string(), key)]);

        store.delete().unwrap();
        store.delete().unwrap();
        assert!(spawn_env(&store).is_empty());
    }

    #[test]
    fn invalid_stored_key_is_not_passed_on() {
        let store = MemoryStore::default();
        store.set("has a space").unwrap();
        assert!(spawn_env(&store).is_empty());
    }

    #[test]
    fn store_failures_become_codes_and_an_empty_environment() {
        let store = MemoryStore::default();
        store.fail_with(StoreError::Unavailable("no secret service".into()));
        assert_eq!(
            status(&store).error.as_deref(),
            Some("keychain_unavailable")
        );
        assert!(spawn_env(&store).is_empty());
        assert_eq!(StoreError::Failed("x".into()).code(), "keychain_failed");
    }

    /// Writes, reads and deletes a throwaway entry in the real OS credential store.
    /// Ignored by default (CI runners have no keychain): `cargo test -- --ignored keychain`.
    #[test]
    #[ignore]
    fn real_keychain_round_trip() {
        let account = format!("round-trip-{}", std::process::id());
        let entry = keyring::Entry::new("kikitori-test", &account).expect("keychain");
        let secret = fake(&["sk", "keychain", "test", "0001", "abcd"]);
        entry.set_password(&secret).expect("set");
        assert_eq!(entry.get_password().expect("get"), secret);
        entry.delete_credential().expect("delete");
        assert!(matches!(entry.get_password(), Err(keyring::Error::NoEntry)));
    }
}
