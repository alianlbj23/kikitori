//! Engine protocol (stdio NDJSON) as seen from the Tauri side.
//!
//! Role in the architecture: every line the Python engine writes to stdout passes
//! through [`parse_line`] before anything else touches it. The engine is a separate
//! process (and in development may be any command the developer points us at), so
//! its output is treated as untrusted input: shape, types and ranges are checked here
//! and malformed lines become a [`ParseError`] instead of a panic.
//!
//! Field names and value sets follow `docs/specs/app-architecture.md` and the
//! engine-side detail in `docs/specs/pipeline-engine.md`.

use std::fmt;

use serde::de::DeserializeOwned;
use serde::{Deserialize, Deserializer, Serialize};
use serde_json::{Map, Value};

/// Protocol version this app speaks (`engine.info.protocol_version`).
pub const PROTOCOL_VERSION: u64 = 1;

/// Upper bound for one NDJSON line, matching the engine's own limit.
pub const MAX_LINE_BYTES: usize = 1024 * 1024;

/// Upper bound for user-visible text fields; a subtitle line far beyond this is
/// a sign of a runaway model or a broken engine, not something worth rendering.
const MAX_TEXT_CHARS: usize = 10_000;
const MAX_EVENT_NAME_CHARS: usize = 64;
const MAX_CODE_CHARS: usize = 100;
const MAX_LANGUAGE_CHARS: usize = 16;
const MAX_MODEL_CHARS: usize = 200;

/// Error object of a failed response (`{"code", "message"}`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct EngineError {
    pub code: String,
    pub message: String,
}

/// One validated message from the engine.
#[derive(Debug, Clone, PartialEq)]
pub enum Incoming {
    /// Answer to the request with the same `id`.
    Response {
        id: u64,
        outcome: Result<Value, EngineError>,
    },
    /// Error answer with `"id": null`: the engine could not even read our request.
    /// It cannot be matched to a caller, so it is only logged.
    OrphanError(EngineError),
    /// Unsolicited event.
    Event(EngineEvent),
}

/// Events the UI understands; unknown names are kept so they can be logged.
#[derive(Debug, Clone, PartialEq)]
pub enum EngineEvent {
    Subtitle(SubtitlePayload),
    Status(StatusPayload),
    DownloadProgress(DownloadProgressPayload),
    Log(LogPayload),
    Metrics(MetricsPayload),
    Remote(RemotePayload),
    StorageProgress(StorageProgressPayload),
    StorageDone(StorageDonePayload),
    Unknown { name: String },
}

/// `storage_progress` event: moving the data folder
/// (docs/specs/model-storage-location.md). `phase` is a checked identifier
/// (`copying`, `removing`), forwarded as is.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct StorageProgressPayload {
    pub phase: String,
    pub done_bytes: u64,
    pub total_bytes: u64,
}

/// `storage_done` event: the move ended. `ok` carries `root` (the new data
/// folder) and `left_behind_bytes`; a failure carries `code` (`cancelled`,
/// `storage_busy`, `storage_invalid_dir`, `storage_no_space`,
/// `storage_failed`, or one added later) and maybe `message`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct StorageDonePayload {
    pub ok: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub root: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub left_behind_bytes: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub code: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub message: Option<String>,
}

fn validate_storage_done(p: &StorageDonePayload) -> Result<(), ParseError> {
    if p.ok {
        let root = p
            .root
            .as_deref()
            .ok_or_else(|| shape("storage_done: ok without root"))?;
        check_non_empty_len("storage_done.root", root, MAX_TEXT_CHARS)?;
        if p.left_behind_bytes.is_none() {
            return Err(shape("storage_done: ok without left_behind_bytes"));
        }
    } else {
        let code = p
            .code
            .as_deref()
            .ok_or_else(|| shape("storage_done: failure without code"))?;
        if !is_identifier(code) {
            return Err(shape(format!(
                "storage_done.code is not an identifier: {code:?}"
            )));
        }
    }
    if let Some(m) = &p.message {
        check_len("storage_done.message", m, MAX_TEXT_CHARS)?;
    }
    Ok(())
}

/// `subtitle` event: one `SubtitleUpdate` plus the session it belongs to.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct SubtitlePayload {
    pub utterance_id: u64,
    pub original: String,
    pub translation: String,
    pub source_language: String,
    pub target_language: String,
    pub is_final: bool,
    pub start_sample: u64,
    pub end_sample: u64,
    /// Added by pipeline-engine.md; optional so an engine following only the
    /// architecture spec is still accepted.
    #[serde(default)]
    pub session_id: Option<u64>,
    /// Partials only (competitive-features.md F2): how many characters (code
    /// points) at the start of `original` will not change any more. Absent from
    /// finals and from older engines, and then left out when forwarded.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub stable_chars: Option<u64>,
    /// Partials only (docs/specs/v0.3-features.md G1): how many code points at
    /// the start of `translation` match the previous complete partial
    /// translation of this utterance. Absent from finals and older engines.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub translation_stable_chars: Option<u64>,
    /// Interpret mode only (G3): `"self"` or `"partner"`. Any other value is a
    /// display hint gone wrong and dropped; absent in media mode.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub speaker: Option<String>,
    /// Media-mode finals with speaker labels on (docs/specs/speaker-labels.md):
    /// which speaker said the line, counting from 1 per session. Out of range
    /// or on a partial it is dropped (the line is kept); a value that is not a
    /// non-negative integer is a broken engine and rejects the event, like any
    /// field of the wrong type. Absent when unlabelled.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub voice: Option<u32>,
    /// Finals only (F4): end of speech → final subtitle sent, in milliseconds;
    /// `null` when the engine could not measure it.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub latency_ms: Option<u64>,
    /// Furigana for Japanese originals (docs/specs/furigana.md): `[start, end,
    /// reading]` with code-point offsets into `original` and a hiragana reading.
    /// Present only when the engine annotated the line; an invalid list is
    /// dropped (the subtitle itself is kept) and then left out when forwarded.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ruby: Option<Vec<RubySpan>>,
}

/// One furigana annotation: `original[start..end]` (code points) reads `reading`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct RubySpan(pub u64, pub u64, pub String);

/// More speakers than this is not a speaker label (the engine caps at 6).
pub const MAX_VOICE: u32 = 64;

/// A reading longer than this is not a reading of one word.
const MAX_RUBY_READING_CHARS: usize = 64;

/// `metrics` event (F4), about once a second while a session runs.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct MetricsPayload {
    #[serde(default)]
    pub session_id: Option<u64>,
    /// Input level (RMS) in dBFS, −120 (silence) to 0.
    pub level_dbfs: f64,
    /// Complete sentences waiting for the final pass.
    pub backlog: u64,
    /// Median of recent `latency_ms`; `null` before the first final.
    #[serde(default)]
    pub latency_ms_median: Option<u64>,
    /// v0.3 G8: level of the audio inside sentences over ~10 s; absent or
    /// `null` when there was none. Out-of-range values are dropped (a hint).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub speech_level_dbfs: Option<f64>,
    /// v0.3 G8: level of the audio between sentences (music, game sounds).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub background_level_dbfs: Option<f64>,
    /// T13 remote compute: round trip to the compute host in milliseconds;
    /// `null` or absent on a local session. Only shown next to the host name,
    /// so an out-of-range value is dropped (a hint), not the event.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub rtt_ms: Option<f64>,
    /// compute-capacity.md: share of the last 30 s the final pass spent
    /// computing (0–1). This and the next two only drive the rail's load
    /// chart, so a wrong type or range loses the hint, not the event.
    #[serde(
        default,
        deserialize_with = "lenient",
        skip_serializing_if = "Option::is_none"
    )]
    pub final_busy: Option<f64>,
    /// Median compute seconds per audio second of the last 10 finals.
    #[serde(
        default,
        deserialize_with = "lenient",
        skip_serializing_if = "Option::is_none"
    )]
    pub rtf: Option<f64>,
    /// The recognition GPU's memory and load; absent on CPU.
    #[serde(
        default,
        deserialize_with = "lenient",
        skip_serializing_if = "Option::is_none"
    )]
    pub gpu: Option<GpuUsage>,
}

/// `metrics.gpu`: one `nvidia-smi` sample of the recognition GPU.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct GpuUsage {
    pub name: String,
    pub vram_used_mb: f64,
    pub vram_total_mb: f64,
    #[serde(default)]
    pub util_pct: Option<f64>,
}

/// An optional hint field: anything that does not deserialize as `T` is
/// "unknown" (`None`) instead of failing the whole payload.
fn lenient<'de, D, T>(deserializer: D) -> Result<Option<T>, D::Error>
where
    D: Deserializer<'de>,
    T: DeserializeOwned,
{
    let v = Value::deserialize(deserializer)?;
    Ok(serde_json::from_value(v).ok())
}

/// Bounds of `metrics.level_dbfs` (the engine floors silence at −120 dBFS).
const LEVEL_DBFS_RANGE: std::ops::RangeInclusive<f64> = -120.0..=0.0;
/// A round trip longer than a minute is a broken clock, not a measurement
/// (the client already declares the link lost after 10 s of silence).
const RTT_MS_RANGE: std::ops::RangeInclusive<f64> = 0.0..=60_000.0;
/// Anything above this is a broken clock or counter, not a measurement.
const MAX_LATENCY_MS: u64 = 24 * 60 * 60 * 1000;
const MAX_BACKLOG: u64 = 1_000_000;
/// Load hint bounds, the same as the engine's `_check_metrics` on a remote
/// session (compute-capacity.md 一).
const FINAL_BUSY_RANGE: std::ops::RangeInclusive<f64> = 0.0..=1.0;
const RTF_RANGE: std::ops::RangeInclusive<f64> = 0.0..=1000.0;
/// 1 TiB in MiB: no GPU has more memory than this.
const VRAM_MB_RANGE: std::ops::RangeInclusive<f64> = 0.0..=1_048_576.0;
const UTIL_PCT_RANGE: std::ops::RangeInclusive<f64> = 0.0..=100.0;
const MAX_GPU_NAME_CHARS: usize = 64;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum EngineState {
    Idle,
    Loading,
    Running,
    Error,
}

/// `status` event.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct StatusPayload {
    pub state: EngineState,
    #[serde(default)]
    pub detail: Option<String>,
    #[serde(default)]
    pub session_id: Option<u64>,
    #[serde(default)]
    pub code: Option<String>,
    /// Extra facts for some codes (Milestone 13: `translation_model_missing`
    /// carries `{"models": [...]}`); absent otherwise, and left out when
    /// forwarded so other payloads keep their exact shape.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub data: Option<Map<String, Value>>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum DownloadState {
    Downloading,
    Done,
    Error,
}

fn default_download_state() -> DownloadState {
    DownloadState::Downloading
}

/// `download_progress` event.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct DownloadProgressPayload {
    pub model: String,
    pub downloaded_bytes: u64,
    pub total_bytes: u64,
    #[serde(default = "default_download_state")]
    pub state: DownloadState,
    #[serde(default)]
    pub error: Option<String>,
    /// What is being downloaded (Milestone 13): `asr`, `gpu_runtime`,
    /// `translation` or `furigana` (the furigana dictionary, docs/specs/furigana.md);
    /// ASR and translation models may share a name. Kept as a
    /// checked string so a kind added by a newer engine is still forwarded.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub kind: Option<String>,
    /// Why a download failed (v0.5 WP3, `engine/download_errors.py`): `network`,
    /// `integrity`, `disk_full`, `cancelled`, `tls` or `other`; null otherwise. A checked
    /// identifier, forwarded as is so a code added later still reaches the UI.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub code: Option<String>,
}

const MAX_IDENTIFIER_CHARS: usize = 32;

/// A short lowercase identifier (`kind`, `code`): nothing else is forwarded to the webview.
fn is_identifier(s: &str) -> bool {
    !s.is_empty()
        && s.len() <= MAX_IDENTIFIER_CHARS
        && s.bytes().all(|b| b.is_ascii_lowercase() || b == b'_')
}

/// `remote` event (T13 contract in docs/specs/remote-compute.md): pairing
/// progress or the compute-host server's state; compute-capacity.md 七、八 add
/// a download on the compute host, a model change made from another computer,
/// and what this compute host is doing. Only the main window gets it.
/// The names, digits and fingerprints partly come from another computer on the
/// network (through the engine), so every field is checked by [`validate_remote`].
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum RemotePayload {
    Pairing(RemotePairing),
    Server(RemoteServer),
    HostDownload(RemoteHostDownload),
    HostChanged(RemoteHostChanged),
    Serving(ServingPayload),
}

/// The `remote` kinds added by compute-capacity.md 七、八. A malformed one only
/// loses a progress bar or a status line, so it is dropped with a warning
/// ([`ParseError::Dropped`]) rather than reported as a broken engine.
const REMOTE_STATUS_KINDS: [&str; 3] = ["host_download", "host_changed", "serving"];

/// `kind: "host_download"` (A): progress of a model download this computer
/// asked the compute host for.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct RemoteHostDownload {
    pub model: String,
    pub downloaded_bytes: u64,
    pub total_bytes: u64,
    pub state: DownloadState,
    #[serde(default)]
    pub error: Option<String>,
    /// The kind of failure (`engine.download_errors`); the UI says what to do next.
    #[serde(default)]
    pub code: Option<String>,
    /// A recognition or translation model; absent from older engines (recognition).
    #[serde(default)]
    pub model_kind: Option<HostModelKind>,
}

/// `host_download.model_kind`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum HostModelKind {
    Asr,
    Translation,
}

/// A real-time / final model pair as `host_changed` reports it.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct RemoteModelPair {
    pub fast: String,
    pub r#final: String,
}

/// `kind: "host_changed"` (B): a paired computer changed this compute host's models.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct RemoteHostChanged {
    /// The other computer's name.
    pub by: String,
    pub asr: RemoteModelPair,
    pub translation: RemoteModelPair,
}

/// `serving.session`: the other computer's subtitles running here. Only the
/// sentence count is reported, never the text (compute-capacity.md 八).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ServingSession {
    /// Unix time in milliseconds.
    pub started_at_ms: u64,
    pub sentences: u64,
    pub mode: String,
}

/// `serving.metrics`: this compute host's load, the same hints as `metrics`.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ServingMetrics {
    #[serde(default)]
    pub final_busy: Option<f64>,
    #[serde(default)]
    pub rtf: Option<f64>,
    pub backlog: u64,
    #[serde(default)]
    pub gpu: Option<GpuUsage>,
}

/// One computer in `serving.peers`: who it is and its own session here.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ServingPeer {
    pub name: String,
    pub fingerprint: String,
    pub state: RemotePeerState,
    #[serde(default)]
    pub session: Option<ServingSession>,
}

/// `kind: "serving"` (B): once a second while serving, every 5 s while nobody
/// is connected. A compute host serves several computers at once
/// (remote-compute.md "一對多"): one entry per computer, and the load of the
/// whole host.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ServingPayload {
    #[serde(default)]
    pub peers: Vec<ServingPeer>,
    /// `compute.max_clients`: how many computers this host lets in at once.
    pub max_clients: u8,
    #[serde(default)]
    pub metrics: Option<ServingMetrics>,
}

/// Which side of a pairing this computer is.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum PairingRole {
    /// The compute host (B): the user types the digits shown on the other computer.
    Server,
    /// The computer asking for compute (A): it shows the digits.
    Client,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum PairingStep {
    Waiting,
    EnterDigits,
    ShowDigits,
    Confirm,
    Done,
    Failed,
}

/// `PairingState` of the contract.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct RemotePairing {
    pub role: PairingRole,
    pub state: PairingStep,
    /// The 6-digit comparison code (`show_digits` on the client).
    #[serde(default)]
    pub digits: Option<String>,
    /// The other computer's name, once known.
    #[serde(default)]
    pub peer_name: Option<String>,
    /// Why it failed (`mismatch`, `timeout`, …); only on `failed`.
    #[serde(default)]
    pub code: Option<String>,
}

/// `server.peers[*].state`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum RemotePeerState {
    Connected,
    /// The link dropped; the session is kept for a resume.
    WaitingResume,
}

/// A computer currently using this compute host.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct RemotePeer {
    pub name: String,
    pub fingerprint: String,
    pub state: RemotePeerState,
}

/// Compute-host server state (`kind: "server"`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct RemoteServer {
    pub listening: bool,
    /// Every computer using this compute host (connected or waiting to resume).
    #[serde(default)]
    pub peers: Vec<RemotePeer>,
    #[serde(default)]
    pub error: Option<String>,
}

/// Computer names (the contract's `TrustedEntry.name` limit).
const MAX_PEER_NAME_CHARS: usize = 64;
/// `compute.max_clients` is 1–8, so no compute host serves more computers.
const MAX_SERVING_PEERS: usize = 8;
const MAX_CLIENTS_RANGE: std::ops::RangeInclusive<u8> = 1..=8;
/// Year 2286 in Unix milliseconds: later is a broken clock (and it stays far
/// below 2^53, so JavaScript reads it exactly).
const MAX_EPOCH_MS: u64 = 10_000_000_000_000;
/// More finished sentences than one session can produce.
const MAX_SENTENCES: u64 = 100_000_000;
const MAX_SESSION_MODE_CHARS: usize = 32;
/// 16 bytes as 8 groups of 4 hex digits is 39 characters; leave room, no more.
const MAX_FINGERPRINT_CHARS: usize = 64;
const PAIRING_DIGITS: usize = 6;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum LogLevel {
    Debug,
    Info,
    Warning,
    Error,
}

/// `log` event.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct LogPayload {
    pub level: LogLevel,
    pub message: String,
}

/// Why a line from the engine was rejected.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ParseError {
    NotUtf8,
    InvalidJson(String),
    NotObject,
    /// Valid JSON object that does not match the protocol.
    Shape(String),
    /// A status-only event that failed its checks: dropped and logged as a
    /// warning, since losing it costs a progress bar or a status line, not a session.
    Dropped(String),
}

impl fmt::Display for ParseError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            ParseError::NotUtf8 => write!(f, "line is not valid UTF-8"),
            ParseError::InvalidJson(e) => write!(f, "line is not valid JSON: {e}"),
            ParseError::NotObject => write!(f, "line is not a JSON object"),
            ParseError::Shape(e) => write!(f, "message does not match the protocol: {e}"),
            ParseError::Dropped(e) => write!(f, "dropped an invalid status event: {e}"),
        }
    }
}

impl std::error::Error for ParseError {}

fn shape(msg: impl Into<String>) -> ParseError {
    ParseError::Shape(msg.into())
}

/// Parses and validates one stdout line.
///
/// Returns `Ok(None)` for blank lines (the engine may emit them and they carry
/// nothing), `Ok(Some(_))` for a valid message and `Err` for anything else.
pub fn parse_line(bytes: &[u8]) -> Result<Option<Incoming>, ParseError> {
    let text = std::str::from_utf8(bytes).map_err(|_| ParseError::NotUtf8)?;
    let text = text.trim();
    if text.is_empty() {
        return Ok(None);
    }
    let value: Value =
        serde_json::from_str(text).map_err(|e| ParseError::InvalidJson(e.to_string()))?;
    let Value::Object(obj) = value else {
        return Err(ParseError::NotObject);
    };
    if obj.contains_key("event") {
        if obj.contains_key("id") {
            return Err(shape("message has both \"event\" and \"id\""));
        }
        return parse_event(obj).map(|e| Some(Incoming::Event(e)));
    }
    if obj.contains_key("id") {
        return parse_response(obj).map(Some);
    }
    Err(shape("message has neither \"id\" nor \"event\""))
}

fn parse_response(mut obj: Map<String, Value>) -> Result<Incoming, ParseError> {
    let id = match obj.remove("id") {
        Some(Value::Null) => None,
        // `as_u64` is None for negatives and floats; serde_json never turns
        // booleans into numbers, so `true` cannot sneak in as 1.
        Some(Value::Number(n)) => Some(
            n.as_u64()
                .ok_or_else(|| shape("\"id\" must be a non-negative integer"))?,
        ),
        _ => return Err(shape("\"id\" must be a non-negative integer or null")),
    };
    let result = obj.remove("result");
    let error = obj.remove("error");
    match (id, result, error) {
        (_, Some(_), Some(_)) => Err(shape("response has both \"result\" and \"error\"")),
        (None, Some(_), None) => Err(shape("successful response must have an integer \"id\"")),
        (Some(id), Some(result), None) => {
            if !result.is_object() {
                return Err(shape("\"result\" must be an object"));
            }
            Ok(Incoming::Response {
                id,
                outcome: Ok(result),
            })
        }
        (id, None, Some(error)) => {
            let error = parse_error_object(error)?;
            Ok(match id {
                Some(id) => Incoming::Response {
                    id,
                    outcome: Err(error),
                },
                None => Incoming::OrphanError(error),
            })
        }
        (_, None, None) => Err(shape("response has neither \"result\" nor \"error\"")),
    }
}

fn parse_error_object(value: Value) -> Result<EngineError, ParseError> {
    let error: EngineError = serde_json::from_value(value)
        .map_err(|e| shape(format!("\"error\" must be {{code, message}} strings: {e}")))?;
    check_non_empty_len("error.code", &error.code, MAX_CODE_CHARS)?;
    check_len("error.message", &error.message, MAX_TEXT_CHARS)?;
    Ok(error)
}

fn parse_event(mut obj: Map<String, Value>) -> Result<EngineEvent, ParseError> {
    let name = match obj.remove("event") {
        Some(Value::String(s)) => s,
        _ => return Err(shape("\"event\" must be a string")),
    };
    check_non_empty_len("event", &name, MAX_EVENT_NAME_CHARS)?;
    let data = match obj.remove("data") {
        Some(v @ Value::Object(_)) => v,
        _ => return Err(shape(format!("event {name:?}: \"data\" must be an object"))),
    };
    let ctx = |e: serde_json::Error| shape(format!("event {name:?}: {e}"));
    let event = match name.as_str() {
        "subtitle" => {
            let mut p: SubtitlePayload = serde_json::from_value(data).map_err(ctx)?;
            validate_subtitle(&mut p)?;
            EngineEvent::Subtitle(p)
        }
        "metrics" => {
            let mut p: MetricsPayload = serde_json::from_value(data).map_err(ctx)?;
            validate_metrics(&mut p)?;
            EngineEvent::Metrics(p)
        }
        "status" => {
            let p: StatusPayload = serde_json::from_value(data).map_err(ctx)?;
            if let Some(d) = &p.detail {
                check_len("status.detail", d, MAX_TEXT_CHARS)?;
            }
            if let Some(c) = &p.code {
                check_non_empty_len("status.code", c, MAX_CODE_CHARS)?;
            }
            if let Some(d) = &p.data {
                // The whole line is already bounded (MAX_LINE_BYTES); this keeps
                // one status from carrying a large blob into every window.
                let size = serde_json::to_vec(d).map_or(usize::MAX, |v| v.len());
                if size > MAX_TEXT_CHARS {
                    return Err(shape(format!(
                        "status.data is {size} bytes, limit {MAX_TEXT_CHARS}"
                    )));
                }
            }
            EngineEvent::Status(p)
        }
        "download_progress" => {
            let p: DownloadProgressPayload = serde_json::from_value(data).map_err(ctx)?;
            check_non_empty_len("download_progress.model", &p.model, MAX_MODEL_CHARS)?;
            if let Some(e) = &p.error {
                check_len("download_progress.error", e, MAX_TEXT_CHARS)?;
            }
            if let Some(k) = &p.kind
                && !is_identifier(k)
            {
                return Err(shape(format!(
                    "download_progress.kind is not an identifier: {k:?}"
                )));
            }
            if let Some(c) = &p.code
                && !is_identifier(c)
            {
                return Err(shape(format!(
                    "download_progress.code is not an identifier: {c:?}"
                )));
            }
            EngineEvent::DownloadProgress(p)
        }
        "storage_progress" => {
            let p: StorageProgressPayload = serde_json::from_value(data).map_err(ctx)?;
            if !is_identifier(&p.phase) {
                return Err(shape(format!(
                    "storage_progress.phase is not an identifier: {:?}",
                    p.phase
                )));
            }
            EngineEvent::StorageProgress(p)
        }
        "storage_done" => {
            let p: StorageDonePayload = serde_json::from_value(data).map_err(ctx)?;
            validate_storage_done(&p)?;
            EngineEvent::StorageDone(p)
        }
        "log" => {
            let p: LogPayload = serde_json::from_value(data).map_err(ctx)?;
            check_len("log.message", &p.message, MAX_TEXT_CHARS)?;
            EngineEvent::Log(p)
        }
        "remote" => {
            let status_kind = data
                .get("kind")
                .and_then(Value::as_str)
                .is_some_and(|k| REMOTE_STATUS_KINDS.contains(&k));
            // An unknown or missing `kind`, role or state fails here.
            let checked = serde_json::from_value::<RemotePayload>(data)
                .map_err(ctx)
                .and_then(|p| validate_remote(&p).map(|()| p));
            match checked {
                Ok(p) => EngineEvent::Remote(p),
                Err(ParseError::Shape(e)) if status_kind => return Err(ParseError::Dropped(e)),
                Err(e) => return Err(e),
            }
        }
        _ => EngineEvent::Unknown { name },
    };
    Ok(event)
}

/// Checks a `remote` event. Unlike subtitle hints nothing is repaired: these
/// values drive the pairing dialog (the user compares the digits and trusts
/// the named computer), so a wrong one must not be shown at all.
fn validate_remote(p: &RemotePayload) -> Result<(), ParseError> {
    match p {
        RemotePayload::Pairing(pairing) => {
            if let Some(digits) = &pairing.digits
                && (digits.len() != PAIRING_DIGITS || !digits.bytes().all(|b| b.is_ascii_digit()))
            {
                return Err(shape("remote.digits must be exactly 6 ASCII digits"));
            }
            if let Some(name) = &pairing.peer_name {
                check_len("remote.peer_name", name, MAX_PEER_NAME_CHARS)?;
            }
            if let Some(code) = &pairing.code
                && (code.is_empty()
                    || code.len() > MAX_CODE_CHARS
                    || !code
                        .bytes()
                        .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_'))
            {
                return Err(shape(format!("remote.code is not an identifier: {code:?}")));
            }
        }
        RemotePayload::Server(server) => {
            if server.peers.len() > MAX_SERVING_PEERS {
                return Err(shape("remote.peers lists too many computers"));
            }
            for peer in &server.peers {
                check_peer(&peer.name, &peer.fingerprint)?;
            }
            if let Some(error) = &server.error {
                check_len("remote.error", error, MAX_TEXT_CHARS)?;
            }
        }
        RemotePayload::HostDownload(download) => {
            if download.model_kind == Some(HostModelKind::Translation) {
                if download.model.is_empty() {
                    return Err(shape("remote.model is empty"));
                }
                check_translation_model("remote.model", &download.model)?;
            } else {
                check_model_id("remote.model", &download.model)?;
            }
            if let Some(error) = &download.error {
                check_len("remote.error", error, MAX_TEXT_CHARS)?;
            }
            if let Some(code) = &download.code {
                check_identifier("remote.code", code, MAX_IDENTIFIER_CHARS)?;
            }
        }
        RemotePayload::HostChanged(changed) => {
            check_len("remote.by", &changed.by, MAX_PEER_NAME_CHARS)?;
            check_model_id("remote.asr.fast", &changed.asr.fast)?;
            check_model_id("remote.asr.final", &changed.asr.r#final)?;
            check_translation_model("remote.translation.fast", &changed.translation.fast)?;
            check_translation_model("remote.translation.final", &changed.translation.r#final)?;
        }
        RemotePayload::Serving(serving) => {
            if serving.peers.len() > MAX_SERVING_PEERS {
                return Err(shape("remote.peers lists too many computers"));
            }
            if !MAX_CLIENTS_RANGE.contains(&serving.max_clients) {
                return Err(shape("remote.max_clients is out of range"));
            }
            for peer in &serving.peers {
                check_peer(&peer.name, &peer.fingerprint)?;
                if let Some(session) = &peer.session {
                    if session.started_at_ms > MAX_EPOCH_MS {
                        return Err(shape("remote.session.started_at_ms is out of range"));
                    }
                    if session.sentences > MAX_SENTENCES {
                        return Err(shape("remote.session.sentences is out of range"));
                    }
                    check_identifier("remote.session.mode", &session.mode, MAX_SESSION_MODE_CHARS)?;
                }
            }
            if let Some(m) = &serving.metrics
                && (m.final_busy.is_some_and(|b| !FINAL_BUSY_RANGE.contains(&b))
                    || m.rtf.is_some_and(|r| !RTF_RANGE.contains(&r))
                    || m.backlog > MAX_BACKLOG
                    || m.gpu.as_ref().is_some_and(|g| !valid_gpu_usage(g)))
            {
                // Unlike `metrics`, nothing is repaired: the panel shows these numbers together.
                return Err(shape("remote.metrics is out of range"));
            }
        }
    }
    Ok(())
}

fn check_peer(name: &str, fingerprint: &str) -> Result<(), ParseError> {
    check_len("remote.peer.name", name, MAX_PEER_NAME_CHARS)?;
    check_non_empty_len(
        "remote.peer.fingerprint",
        fingerprint,
        MAX_FINGERPRINT_CHARS,
    )?;
    if !fingerprint
        .bytes()
        .all(|b| b.is_ascii_hexdigit() || b == b' ')
    {
        return Err(shape(
            "remote.peer.fingerprint may only contain hex digits and spaces",
        ));
    }
    Ok(())
}

/// An ASR model id, by the same rule as the commands' arguments.
fn check_model_id(field: &str, id: &str) -> Result<(), ParseError> {
    crate::commands::validate_model_id(id).map_err(|e| shape(format!("{field}: {e}")))
}

/// A translation model name, or "" when the compute host has none set.
fn check_translation_model(field: &str, name: &str) -> Result<(), ParseError> {
    if name.is_empty() {
        return Ok(());
    }
    crate::commands::validate_translation_model(name).map_err(|e| shape(format!("{field}: {e}")))
}

fn check_identifier(field: &str, s: &str, max: usize) -> Result<(), ParseError> {
    if s.is_empty() || s.len() > max || !s.bytes().all(|b| b.is_ascii_lowercase() || b == b'_') {
        return Err(shape(format!("{field} is not an identifier: {s:?}")));
    }
    Ok(())
}

/// Checks a subtitle. Out-of-range F2/F4 hints are repaired instead of
/// rejected (dropping the whole line over a display hint would lose the text);
/// a hint of the wrong type is a broken engine and rejected like any field.
fn validate_subtitle(p: &mut SubtitlePayload) -> Result<(), ParseError> {
    check_len("subtitle.original", &p.original, MAX_TEXT_CHARS)?;
    check_len("subtitle.translation", &p.translation, MAX_TEXT_CHARS)?;
    check_language("subtitle.source_language", &p.source_language)?;
    check_language("subtitle.target_language", &p.target_language)?;
    if p.end_sample < p.start_sample {
        return Err(shape("subtitle.end_sample is before start_sample"));
    }
    if let Some(n) = p.stable_chars {
        // A prefix longer than the text means "all of it" (the UI clamps too).
        p.stable_chars = Some(n.min(p.original.chars().count() as u64));
    }
    if p.is_final {
        // Partials only: a final's translation is settled as a whole.
        p.translation_stable_chars = None;
    } else if let Some(n) = p.translation_stable_chars {
        p.translation_stable_chars = Some(n.min(p.translation.chars().count() as u64));
    }
    if let Some(who) = &p.speaker
        && who != "self"
        && who != "partner"
    {
        log::warn!("dropping unknown subtitle.speaker {who:?}");
        p.speaker = None;
    }
    if let Some(n) = p.voice
        && (n == 0 || n > MAX_VOICE || !p.is_final)
    {
        log::warn!("dropping subtitle.voice {n} (final: {})", p.is_final);
        p.voice = None;
    }
    if p.latency_ms.is_some_and(|ms| ms > MAX_LATENCY_MS) {
        p.latency_ms = None;
    }
    if let Some(spans) = &p.ruby
        && let Err(reason) = check_ruby(spans, p.original.chars().count() as u64)
    {
        // Furigana is a display hint: losing it is better than losing the line.
        log::warn!("dropping invalid subtitle.ruby: {reason}");
        p.ruby = None;
    }
    Ok(())
}

/// Furigana spans must be in order, inside `original`, non-overlapping and
/// carry a short hiragana reading (the engine guarantees this; anything else is
/// a broken engine and must not reach the webview as markup input).
fn check_ruby(spans: &[RubySpan], text_chars: u64) -> Result<(), String> {
    if spans.len() as u64 > text_chars {
        return Err(format!("{} spans for {text_chars} characters", spans.len()));
    }
    let mut previous_end = 0;
    for RubySpan(start, end, reading) in spans {
        if *start < previous_end || start >= end || *end > text_chars {
            return Err(format!("span {start}..{end} is out of order or range"));
        }
        let count = reading.chars().count();
        if count == 0 || count > MAX_RUBY_READING_CHARS {
            return Err(format!("reading of {count} characters"));
        }
        if !reading
            .chars()
            .all(|c| ('\u{3041}'..='\u{3096}').contains(&c) || c == '\u{30fc}')
        {
            return Err(format!("reading {reading:?} is not hiragana"));
        }
        previous_end = *end;
    }
    Ok(())
}

/// A malformed `metrics` event is dropped: the next one follows within a second.
fn validate_metrics(p: &mut MetricsPayload) -> Result<(), ParseError> {
    // The G8 split levels only drive a hint: a bad value loses the hint, not the event.
    for level in [&mut p.speech_level_dbfs, &mut p.background_level_dbfs] {
        if level.is_some_and(|db| !LEVEL_DBFS_RANGE.contains(&db)) {
            *level = None;
        }
    }
    // NaN and infinities cannot arrive through JSON, but the range check
    // rejects them anyway.
    if p.rtt_ms.is_some_and(|ms| !RTT_MS_RANGE.contains(&ms)) {
        p.rtt_ms = None;
    }
    if p.final_busy.is_some_and(|b| !FINAL_BUSY_RANGE.contains(&b)) {
        p.final_busy = None;
    }
    if p.rtf.is_some_and(|r| !RTF_RANGE.contains(&r)) {
        p.rtf = None;
    }
    // The sample is shown as a whole ("6.1 / 11 GB"), so one bad field drops all of it.
    if p.gpu.as_ref().is_some_and(|g| !valid_gpu_usage(g)) {
        p.gpu = None;
    }
    if !LEVEL_DBFS_RANGE.contains(&p.level_dbfs) {
        return Err(shape(format!(
            "metrics.level_dbfs {} is outside -120..0",
            p.level_dbfs
        )));
    }
    if p.backlog > MAX_BACKLOG {
        return Err(shape(format!("metrics.backlog {} is too large", p.backlog)));
    }
    if p.latency_ms_median.is_some_and(|ms| ms > MAX_LATENCY_MS) {
        return Err(shape("metrics.latency_ms_median is too large"));
    }
    Ok(())
}

fn valid_gpu_usage(g: &GpuUsage) -> bool {
    g.name.chars().count() <= MAX_GPU_NAME_CHARS
        && VRAM_MB_RANGE.contains(&g.vram_used_mb)
        && VRAM_MB_RANGE.contains(&g.vram_total_mb)
        && g.util_pct.is_none_or(|u| UTIL_PCT_RANGE.contains(&u))
}

fn check_len(field: &str, s: &str, max_chars: usize) -> Result<(), ParseError> {
    if s.chars().count() > max_chars {
        return Err(shape(format!(
            "{field} is longer than {max_chars} characters"
        )));
    }
    Ok(())
}

fn check_non_empty_len(field: &str, s: &str, max_chars: usize) -> Result<(), ParseError> {
    if s.is_empty() {
        return Err(shape(format!("{field} must not be empty")));
    }
    check_len(field, s, max_chars)
}

/// Language tags are used as HTML `lang` attributes in the UI, so only allow the
/// BCP 47 character set (letters, digits, hyphen). Empty is allowed: a filtered
/// final result may not carry a detected language.
fn check_language(field: &str, s: &str) -> Result<(), ParseError> {
    if s.len() > MAX_LANGUAGE_CHARS || !s.chars().all(|c| c.is_ascii_alphanumeric() || c == '-') {
        return Err(shape(format!("{field} is not a language tag: {s:?}")));
    }
    Ok(())
}

/// Serializes one request line (without the trailing newline).
pub fn encode_request(id: u64, method: &str, params: &Value) -> Result<String, serde_json::Error> {
    serde_json::to_string(&serde_json::json!({
        "id": id,
        "method": method,
        "params": params,
    }))
}

/// Shortens a rejected line for logging so a 1 MiB garbage line does not flood the log.
pub fn preview(bytes: &[u8]) -> String {
    const MAX: usize = 160;
    let text = String::from_utf8_lossy(bytes);
    let mut out: String = text.chars().take(MAX).collect();
    if text.chars().count() > MAX {
        out.push('…');
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn parse(s: &str) -> Result<Option<Incoming>, ParseError> {
        parse_line(s.as_bytes())
    }

    fn subtitle_json() -> Value {
        json!({
            "event": "subtitle",
            "data": {
                "utterance_id": 3, "original": "こんにちは", "translation": "你好",
                "source_language": "ja", "target_language": "zh-TW", "is_final": false,
                "start_sample": 16000, "end_sample": 32000, "session_id": 1
            }
        })
    }

    #[test]
    fn blank_lines_are_ignored() {
        assert_eq!(parse(""), Ok(None));
        assert_eq!(parse("  \r"), Ok(None));
    }

    #[test]
    fn success_response() {
        let got = parse(r#"{"id":7,"result":{"session_id":2}}"#)
            .unwrap()
            .unwrap();
        assert_eq!(
            got,
            Incoming::Response {
                id: 7,
                outcome: Ok(json!({"session_id": 2}))
            }
        );
    }

    #[test]
    fn error_response() {
        let got = parse(r#"{"id":1,"error":{"code":"session_active","message":"busy"}}"#)
            .unwrap()
            .unwrap();
        assert_eq!(
            got,
            Incoming::Response {
                id: 1,
                outcome: Err(EngineError {
                    code: "session_active".into(),
                    message: "busy".into()
                })
            }
        );
    }

    #[test]
    fn null_id_error_is_orphan() {
        let got = parse(r#"{"id":null,"error":{"code":"parse_error","message":"bad"}}"#)
            .unwrap()
            .unwrap();
        assert!(matches!(got, Incoming::OrphanError(e) if e.code == "parse_error"));
    }

    #[test]
    fn rejects_non_utf8_and_non_json() {
        assert_eq!(parse_line(&[0xff, 0xfe, b'{']), Err(ParseError::NotUtf8));
        assert!(matches!(
            parse("{not json"),
            Err(ParseError::InvalidJson(_))
        ));
        assert_eq!(parse("[1,2]"), Err(ParseError::NotObject));
        assert_eq!(parse("42"), Err(ParseError::NotObject));
    }

    #[test]
    fn rejects_bad_ids() {
        for line in [
            r#"{"id":-1,"result":{}}"#,
            r#"{"id":1.5,"result":{}}"#,
            r#"{"id":"1","result":{}}"#,
            r#"{"id":true,"result":{}}"#,
            r#"{"id":null,"result":{}}"#,
        ] {
            assert!(matches!(parse(line), Err(ParseError::Shape(_))), "{line}");
        }
    }

    #[test]
    fn rejects_ambiguous_responses() {
        for line in [
            r#"{"id":1,"result":{},"error":{"code":"x","message":"y"}}"#,
            r#"{"id":1}"#,
            r#"{"id":1,"result":[1]}"#,
            r#"{"id":1,"error":"boom"}"#,
            r#"{"id":1,"error":{"code":"","message":"y"}}"#,
            r#"{"id":1,"event":"log","data":{}}"#,
            r#"{"hello":1}"#,
        ] {
            assert!(matches!(parse(line), Err(ParseError::Shape(_))), "{line}");
        }
    }

    #[test]
    fn subtitle_event() {
        let got = parse(&subtitle_json().to_string()).unwrap().unwrap();
        let Incoming::Event(EngineEvent::Subtitle(s)) = got else {
            panic!("expected subtitle, got {got:?}");
        };
        assert_eq!(s.utterance_id, 3);
        assert!(!s.is_final);
        assert_eq!(s.session_id, Some(1));
    }

    #[test]
    fn subtitle_without_session_id_is_accepted() {
        let mut v = subtitle_json();
        v["data"].as_object_mut().unwrap().remove("session_id");
        let got = parse(&v.to_string()).unwrap().unwrap();
        assert!(matches!(got, Incoming::Event(EngineEvent::Subtitle(s)) if s.session_id.is_none()));
    }

    #[test]
    fn subtitle_validation() {
        let cases: Vec<(&str, Value)> = vec![
            ("utterance_id", json!(-1)),
            ("utterance_id", json!("3")),
            ("is_final", json!(1)),
            ("original", json!(null)),
            ("source_language", json!("<script>")),
            ("end_sample", json!(10)),
            ("original", json!("あ".repeat(MAX_TEXT_CHARS + 1))),
        ];
        for (field, value) in cases {
            let mut v = subtitle_json();
            v["data"][field] = value.clone();
            assert!(
                matches!(parse(&v.to_string()), Err(ParseError::Shape(_))),
                "{field} = {value}"
            );
        }
    }

    fn parse_subtitle(v: &Value) -> SubtitlePayload {
        match parse(&v.to_string()) {
            Ok(Some(Incoming::Event(EngineEvent::Subtitle(s)))) => s,
            other => panic!("expected subtitle, got {other:?}"),
        }
    }

    #[test]
    fn subtitle_stable_chars_and_latency() {
        let mut v = subtitle_json();
        v["data"]["stable_chars"] = json!(2);
        let s = parse_subtitle(&v);
        assert_eq!(s.stable_chars, Some(2));
        assert_eq!(serde_json::to_value(&s).unwrap()["stable_chars"], json!(2));
        // Longer than the text (5 characters, 15 UTF-8 bytes): clamped, not rejected.
        v["data"]["stable_chars"] = json!(99);
        assert_eq!(parse_subtitle(&v).stable_chars, Some(5));

        let mut f = subtitle_json();
        f["data"]["is_final"] = json!(true);
        f["data"]["latency_ms"] = json!(850);
        let s = parse_subtitle(&f);
        assert_eq!(s.latency_ms, Some(850));
        assert!(s.stable_chars.is_none());
        let forwarded = serde_json::to_value(&s).unwrap();
        assert_eq!(forwarded["latency_ms"], json!(850));
        // Absent fields stay absent when forwarded, so older payloads keep their shape.
        assert!(forwarded.get("stable_chars").is_none());
        for no_latency in [json!(null), json!(MAX_LATENCY_MS + 1)] {
            f["data"]["latency_ms"] = no_latency;
            assert!(parse_subtitle(&f).latency_ms.is_none());
        }
        for bad in [json!(-1), json!("3"), json!(1.5)] {
            let mut b = subtitle_json();
            b["data"]["stable_chars"] = bad.clone();
            assert!(
                matches!(parse(&b.to_string()), Err(ParseError::Shape(_))),
                "{bad}"
            );
        }
    }

    #[test]
    fn subtitle_translation_stable_chars() {
        let mut v = subtitle_json();
        let translation_chars = v["data"]["translation"].as_str().unwrap().chars().count() as u64;
        v["data"]["translation_stable_chars"] = json!(1);
        let s = parse_subtitle(&v);
        assert_eq!(s.translation_stable_chars, Some(1));
        assert_eq!(
            serde_json::to_value(&s).unwrap()["translation_stable_chars"],
            json!(1)
        );
        // Longer than the translation: clamped to it, not rejected.
        v["data"]["translation_stable_chars"] = json!(999);
        assert_eq!(
            parse_subtitle(&v).translation_stable_chars,
            Some(translation_chars)
        );
        // A final never carries it, even if an engine sent one.
        let mut f = subtitle_json();
        f["data"]["is_final"] = json!(true);
        f["data"]["translation_stable_chars"] = json!(1);
        assert!(parse_subtitle(&f).translation_stable_chars.is_none());
        // Absent (finals, older engines): stays absent when forwarded.
        let s = parse_subtitle(&subtitle_json());
        assert!(s.translation_stable_chars.is_none());
        assert!(
            serde_json::to_value(&s)
                .unwrap()
                .get("translation_stable_chars")
                .is_none()
        );
        for bad in [json!(-1), json!("3"), json!(1.5)] {
            let mut b = subtitle_json();
            b["data"]["translation_stable_chars"] = bad.clone();
            assert!(
                matches!(parse(&b.to_string()), Err(ParseError::Shape(_))),
                "{bad}"
            );
        }
    }

    #[test]
    fn subtitle_speaker() {
        for who in ["self", "partner"] {
            let mut v = subtitle_json();
            v["data"]["speaker"] = json!(who);
            let s = parse_subtitle(&v);
            assert_eq!(s.speaker.as_deref(), Some(who));
            assert_eq!(serde_json::to_value(&s).unwrap()["speaker"], json!(who));
        }
        // Unknown values are dropped (the line is kept); absent stays absent.
        let mut v = subtitle_json();
        v["data"]["speaker"] = json!("narrator");
        assert!(parse_subtitle(&v).speaker.is_none());
        let s = parse_subtitle(&subtitle_json());
        assert!(serde_json::to_value(&s).unwrap().get("speaker").is_none());
        // A non-string is a broken engine: rejected like any field of the wrong type.
        let mut b = subtitle_json();
        b["data"]["speaker"] = json!(1);
        assert!(matches!(parse(&b.to_string()), Err(ParseError::Shape(_))));
    }

    #[test]
    fn subtitle_voice() {
        let mut v = subtitle_json();
        v["data"]["is_final"] = json!(true);
        v["data"]["voice"] = json!(3);
        let s = parse_subtitle(&v);
        assert_eq!(s.voice, Some(3));
        assert_eq!(serde_json::to_value(&s).unwrap()["voice"], json!(3));
        // Out of range, or on a partial: dropped, the line is kept.
        for (bad, is_final) in [(json!(0), true), (json!(65), true), (json!(2), false)] {
            let mut v = subtitle_json();
            v["data"]["is_final"] = json!(is_final);
            v["data"]["voice"] = bad.clone();
            assert!(parse_subtitle(&v).voice.is_none(), "{bad} final={is_final}");
        }
        let s = parse_subtitle(&subtitle_json());
        assert!(serde_json::to_value(&s).unwrap().get("voice").is_none());
        // Wrong type: a broken engine, rejected like any field.
        for bad in [json!("2"), json!(-1), json!(1.5)] {
            let mut b = subtitle_json();
            b["data"]["voice"] = bad.clone();
            assert!(
                matches!(parse(&b.to_string()), Err(ParseError::Shape(_))),
                "{bad}"
            );
        }
    }

    #[test]
    fn subtitle_ruby() {
        // "今日は" is 3 code points (9 UTF-8 bytes).
        let mut v = subtitle_json();
        v["data"]["original"] = json!("今日は");
        v["data"]["ruby"] = json!([[0, 2, "きょう"]]);
        let s = parse_subtitle(&v);
        assert_eq!(s.ruby, Some(vec![RubySpan(0, 2, "きょう".to_owned())]));
        assert_eq!(
            serde_json::to_value(&s).unwrap()["ruby"],
            json!([[0, 2, "きょう"]])
        );
        v["data"]["ruby"] = json!([]);
        assert_eq!(parse_subtitle(&v).ruby, Some(vec![]));
        // Absent stays absent when forwarded.
        let plain = parse_subtitle(&subtitle_json());
        assert!(plain.ruby.is_none());
        assert!(serde_json::to_value(&plain).unwrap().get("ruby").is_none());
        // Invalid spans drop the annotation, not the subtitle.
        for bad in [
            json!([[0, 4, "きょうは"]]),
            json!([[2, 2, "き"]]),
            json!([[1, 2, "う"], [0, 1, "き"]]),
            json!([[0, 2, "キョウ"]]),
            json!([[0, 2, ""]]),
            json!([[0, 2, "<b>"]]),
            json!([[0, 2, "あ".repeat(MAX_RUBY_READING_CHARS + 1)]]),
            json!([[0, 1, "き"], [1, 2, "ょ"], [2, 3, "う"], [2, 3, "う"]]),
        ] {
            v["data"]["ruby"] = bad.clone();
            let s = parse_subtitle(&v);
            assert!(s.ruby.is_none(), "{bad}");
            assert_eq!(s.original, "今日は");
        }
        // A wrong type is a broken engine: the line is rejected like any field.
        for bad in [json!("x"), json!([[0, 2]]), json!([[-1, 2, "き"]])] {
            v["data"]["ruby"] = bad.clone();
            assert!(
                matches!(parse(&v.to_string()), Err(ParseError::Shape(_))),
                "{bad}"
            );
        }
    }

    #[test]
    fn subtitle_with_unknown_fields_is_accepted() {
        let mut v = subtitle_json();
        v["data"]["future_field"] = json!({"x": 1});
        assert_eq!(parse_subtitle(&v).utterance_id, 3);
    }

    #[test]
    fn metrics_event() {
        let line = r#"{"event":"metrics","data":{"session_id":4,"level_dbfs":-23.5,"backlog":2,"latency_ms_median":900,"later":true}}"#;
        let Some(Incoming::Event(EngineEvent::Metrics(m))) = parse(line).unwrap() else {
            panic!("expected metrics");
        };
        assert_eq!(m.session_id, Some(4));
        assert_eq!(m.level_dbfs, -23.5);
        assert_eq!(m.backlog, 2);
        assert_eq!(m.latency_ms_median, Some(900));
        assert_eq!(
            serde_json::to_value(&m).unwrap(),
            json!({"session_id": 4, "level_dbfs": -23.5, "backlog": 2, "latency_ms_median": 900})
        );
        // G8 split levels: forwarded when valid, dropped when out of range.
        let split = r#"{"event":"metrics","data":{"level_dbfs":-20,"backlog":0,"speech_level_dbfs":-18.5,"background_level_dbfs":5}}"#;
        let Some(Incoming::Event(EngineEvent::Metrics(m))) = parse(split).unwrap() else {
            panic!("expected metrics");
        };
        assert_eq!(m.speech_level_dbfs, Some(-18.5));
        assert!(m.background_level_dbfs.is_none());
        let forwarded = serde_json::to_value(&m).unwrap();
        assert_eq!(forwarded["speech_level_dbfs"], json!(-18.5));
        assert!(forwarded.get("background_level_dbfs").is_none());
        let quiet = r#"{"event":"metrics","data":{"level_dbfs":-120,"backlog":0,"latency_ms_median":null}}"#;
        let Some(Incoming::Event(EngineEvent::Metrics(m))) = parse(quiet).unwrap() else {
            panic!("expected metrics");
        };
        assert!(m.session_id.is_none() && m.latency_ms_median.is_none());
        for bad in [
            json!({"level_dbfs": 3.0, "backlog": 0}),
            json!({"level_dbfs": -121.0, "backlog": 0}),
            json!({"level_dbfs": "-3", "backlog": 0}),
            json!({"level_dbfs": -3.0, "backlog": -1}),
            json!({"level_dbfs": -3.0, "backlog": MAX_BACKLOG + 1}),
            json!({"level_dbfs": -3.0, "backlog": 0, "latency_ms_median": MAX_LATENCY_MS + 1}),
            json!({"backlog": 0}),
        ] {
            let line = json!({"event": "metrics", "data": bad});
            assert!(
                matches!(parse(&line.to_string()), Err(ParseError::Shape(_))),
                "{line}"
            );
        }
    }

    #[test]
    fn status_event() {
        let got = parse(r#"{"event":"status","data":{"state":"error","detail":"no mic","session_id":2,"code":"device_lost"}}"#)
            .unwrap()
            .unwrap();
        let Incoming::Event(EngineEvent::Status(s)) = got else {
            panic!("expected status");
        };
        assert_eq!(s.state, EngineState::Error);
        assert_eq!(s.code.as_deref(), Some("device_lost"));
        assert!(matches!(
            parse(r#"{"event":"status","data":{"state":"sleeping"}}"#),
            Err(ParseError::Shape(_))
        ));
    }

    #[test]
    fn status_event_keeps_data_for_translation_model_missing() {
        let line = r#"{"event":"status","data":{"state":"error","detail":"missing","session_id":3,"code":"translation_model_missing","data":{"models":["qwen3.5:9b"]}}}"#;
        let Some(Incoming::Event(EngineEvent::Status(s))) = parse(line).unwrap() else {
            panic!("expected status");
        };
        assert_eq!(s.data.as_ref().unwrap()["models"], json!(["qwen3.5:9b"]));
        // Forwarded to the webview unchanged.
        assert_eq!(
            serde_json::to_value(&s).unwrap()["data"],
            json!({"models": ["qwen3.5:9b"]})
        );
        // Without data the forwarded payload has no `data` key at all.
        let Some(Incoming::Event(EngineEvent::Status(plain))) =
            parse(r#"{"event":"status","data":{"state":"idle"}}"#).unwrap()
        else {
            panic!("expected status");
        };
        assert!(serde_json::to_value(&plain).unwrap().get("data").is_none());
        for bad in [
            r#"{"event":"status","data":{"state":"error","data":[1]}}"#,
            r#"{"event":"status","data":{"state":"error","data":"x"}}"#,
        ] {
            assert!(matches!(parse(bad), Err(ParseError::Shape(_))), "{bad}");
        }
        let huge = json!({"event": "status", "data": {"state": "error", "data": {"models": ["m".repeat(MAX_TEXT_CHARS)]}}});
        assert!(matches!(
            parse(&huge.to_string()),
            Err(ParseError::Shape(_))
        ));
    }

    #[test]
    fn status_event_forwards_remote_reconnecting() {
        // T13: a remote session reports the link state in `data`.
        for reconnecting in [true, false] {
            let line = json!({"event": "status", "data": {
                "state": "running", "session_id": 5, "data": {"reconnecting": reconnecting}
            }});
            let Some(Incoming::Event(EngineEvent::Status(s))) = parse(&line.to_string()).unwrap()
            else {
                panic!("expected status");
            };
            assert_eq!(s.state, EngineState::Running);
            assert_eq!(
                serde_json::to_value(&s).unwrap(),
                json!({"state": "running", "detail": null, "session_id": 5, "code": null,
                       "data": {"reconnecting": reconnecting}})
            );
        }
        let lost =
            r#"{"event":"status","data":{"state":"error","code":"remote_lost","detail":"x"}}"#;
        let Some(Incoming::Event(EngineEvent::Status(s))) = parse(lost).unwrap() else {
            panic!("expected status");
        };
        assert_eq!(s.code.as_deref(), Some("remote_lost"));
    }

    fn parse_metrics(v: &Value) -> MetricsPayload {
        match parse(&json!({"event": "metrics", "data": v}).to_string()) {
            Ok(Some(Incoming::Event(EngineEvent::Metrics(m)))) => m,
            other => panic!("expected metrics, got {other:?}"),
        }
    }

    #[test]
    fn metrics_rtt_ms() {
        for rtt in [json!(1.9), json!(0), json!(60000)] {
            let m = parse_metrics(&json!({"level_dbfs": -20, "backlog": 0, "rtt_ms": rtt}));
            assert_eq!(m.rtt_ms, rtt.as_f64());
            assert_eq!(
                serde_json::to_value(&m).unwrap()["rtt_ms"],
                json!(rtt.as_f64())
            );
        }
        // Null, absent or out of range: no RTT shown, the event is kept.
        for no_rtt in [json!(null), json!(-1), json!(60000.5), json!(1e300)] {
            let m = parse_metrics(&json!({"level_dbfs": -20, "backlog": 0, "rtt_ms": no_rtt}));
            assert!(m.rtt_ms.is_none(), "{no_rtt}");
            assert!(serde_json::to_value(&m).unwrap().get("rtt_ms").is_none());
        }
        let local = parse_metrics(&json!({"level_dbfs": -20, "backlog": 0}));
        assert!(local.rtt_ms.is_none());
        // A wrong type is a broken engine: rejected like any field.
        let bad =
            json!({"event": "metrics", "data": {"level_dbfs": -20, "backlog": 0, "rtt_ms": "2"}});
        assert!(matches!(parse(&bad.to_string()), Err(ParseError::Shape(_))));
    }

    #[test]
    fn metrics_load_hints() {
        let gpu = json!({"name": "NVIDIA GeForce GTX 1080 Ti", "vram_used_mb": 6200, "vram_total_mb": 11264, "util_pct": 71});
        let m = parse_metrics(
            &json!({"level_dbfs": -20, "backlog": 0, "final_busy": 0.42, "rtf": 0.35, "gpu": gpu}),
        );
        assert_eq!(m.final_busy, Some(0.42));
        assert_eq!(m.rtf, Some(0.35));
        let g = m.gpu.as_ref().expect("gpu kept");
        assert_eq!(
            (g.vram_used_mb, g.vram_total_mb, g.util_pct),
            (6200.0, 11264.0, Some(71.0))
        );
        let out = serde_json::to_value(&m).unwrap();
        assert_eq!(out["final_busy"], json!(0.42));
        assert_eq!(out["gpu"]["name"], json!("NVIDIA GeForce GTX 1080 Ti"));
        // The boundaries are inside.
        let edge =
            parse_metrics(&json!({"level_dbfs": -20, "backlog": 0, "final_busy": 1, "rtf": 1000}));
        assert_eq!((edge.final_busy, edge.rtf), (Some(1.0), Some(1000.0)));
        // Absent (an older engine) or null (no final yet, CPU): nothing forwarded.
        for data in [
            json!({"level_dbfs": -20, "backlog": 0}),
            json!({"level_dbfs": -20, "backlog": 0, "final_busy": null, "rtf": null, "gpu": null}),
        ] {
            let m = parse_metrics(&data);
            assert!(m.final_busy.is_none() && m.rtf.is_none() && m.gpu.is_none());
            let out = serde_json::to_value(&m).unwrap();
            assert!(out.get("final_busy").is_none() && out.get("gpu").is_none());
        }
    }

    #[test]
    fn metrics_bad_load_hints_are_dropped_not_the_event() {
        let gpu = json!({"name": "GPU", "vram_used_mb": 100, "vram_total_mb": 8192, "util_pct": 3});
        let with = |key: &str, value: Value| {
            let mut data = json!({"level_dbfs": -20, "backlog": 1});
            data[key] = value;
            parse_metrics(&data)
        };
        for busy in [
            json!(-0.1),
            json!(1.01),
            json!("0.5"),
            json!(1e300),
            json!([0.5]),
        ] {
            let m = with("final_busy", busy.clone());
            assert!(m.final_busy.is_none(), "{busy}");
            assert_eq!(m.backlog, 1);
        }
        for rtf in [json!(-1), json!(1000.5), json!("0.3"), json!({})] {
            assert!(with("rtf", rtf.clone()).rtf.is_none(), "{rtf}");
        }
        let mut long = gpu.clone();
        long["name"] = json!("x".repeat(65));
        let mut used = gpu.clone();
        used["vram_used_mb"] = json!(-1);
        let mut total = gpu.clone();
        total["vram_total_mb"] = json!(1_048_577);
        let mut util = gpu.clone();
        util["util_pct"] = json!(101);
        let mut util_type = gpu.clone();
        util_type["util_pct"] = json!("3");
        let mut missing = gpu.clone();
        missing.as_object_mut().unwrap().remove("vram_total_mb");
        for bad in [
            long,
            used,
            total,
            util,
            util_type,
            missing,
            json!("gpu"),
            json!(7),
        ] {
            assert!(with("gpu", bad.clone()).gpu.is_none(), "{bad}");
        }
        let mut no_util = gpu.clone();
        no_util["util_pct"] = Value::Null;
        assert_eq!(with("gpu", no_util).gpu.unwrap().util_pct, None);
    }

    fn remote_line(data: Value) -> String {
        json!({"event": "remote", "data": data}).to_string()
    }

    fn parse_remote(data: Value) -> RemotePayload {
        match parse(&remote_line(data)) {
            Ok(Some(Incoming::Event(EngineEvent::Remote(r)))) => r,
            other => panic!("expected remote, got {other:?}"),
        }
    }

    fn pairing_json() -> Value {
        json!({"kind": "pairing", "role": "client", "state": "show_digits",
               "digits": "166425", "peer_name": "alian_server", "code": null})
    }

    fn server_json() -> Value {
        json!({"kind": "server", "listening": true, "error": null, "peers": [{
            "name": "DESKTOP-A", "fingerprint": "05aa 3f39 4a53 9a23 62d9 a1e4 cd57 cba2",
            "state": "connected"
        }]})
    }

    #[test]
    fn remote_pairing_event() {
        let p = parse_remote(pairing_json());
        let RemotePayload::Pairing(pairing) = &p else {
            panic!("expected pairing, got {p:?}");
        };
        assert_eq!(pairing.role, PairingRole::Client);
        assert_eq!(pairing.state, PairingStep::ShowDigits);
        assert_eq!(pairing.digits.as_deref(), Some("166425"));
        // Forwarded in the engine's shape, `kind` included.
        assert_eq!(serde_json::to_value(&p).unwrap(), pairing_json());

        for state in [
            "waiting",
            "enter_digits",
            "show_digits",
            "confirm",
            "done",
            "failed",
        ] {
            for role in ["server", "client"] {
                let mut v = pairing_json();
                v["state"] = json!(state);
                v["role"] = json!(role);
                assert_eq!(serde_json::to_value(parse_remote(v.clone())).unwrap(), v);
            }
        }
        // Missing optional fields are forwarded as null.
        let minimal =
            parse_remote(json!({"kind": "pairing", "role": "server", "state": "waiting"}));
        assert_eq!(
            serde_json::to_value(&minimal).unwrap(),
            json!({"kind": "pairing", "role": "server", "state": "waiting",
                   "digits": null, "peer_name": null, "code": null})
        );
        let mut failed = pairing_json();
        failed["state"] = json!("failed");
        failed["digits"] = json!(null);
        for code in ["mismatch", "bad_commitment", "trust_store_error", "e2"] {
            failed["code"] = json!(code);
            parse_remote(failed.clone());
        }
        let mut long_name = pairing_json();
        long_name["peer_name"] = json!("名".repeat(MAX_PEER_NAME_CHARS));
        parse_remote(long_name);
    }

    #[test]
    fn remote_server_event() {
        let p = parse_remote(server_json());
        let RemotePayload::Server(server) = &p else {
            panic!("expected server, got {p:?}");
        };
        assert!(server.listening);
        assert_eq!(server.peers[0].state, RemotePeerState::Connected);
        assert_eq!(serde_json::to_value(&p).unwrap(), server_json());

        // Several computers at once (remote-compute.md "一對多").
        let mut waiting = server_json();
        let second =
            json!({"name": "LAPTOP", "fingerprint": "0123 4567", "state": "waiting_resume"});
        waiting["peers"].as_array_mut().unwrap().push(second);
        assert_eq!(
            serde_json::to_value(parse_remote(waiting.clone())).unwrap(),
            waiting
        );
        let off = json!({"kind": "server", "listening": false, "peers": [],
                         "error": "port 47100 is in use"});
        assert_eq!(
            serde_json::to_value(parse_remote(off.clone())).unwrap(),
            off
        );
        // Unknown fields are not forwarded.
        let mut extra = server_json();
        extra["secret"] = json!("x");
        assert_eq!(
            serde_json::to_value(parse_remote(extra)).unwrap(),
            server_json()
        );
    }

    #[test]
    fn remote_event_rejections() {
        let mut cases: Vec<Value> = vec![
            json!({"role": "client", "state": "waiting"}),
            json!({"kind": "telemetry"}),
            json!({"kind": "Pairing", "role": "client", "state": "waiting"}),
            json!({"kind": 1}),
        ];
        let pairing_bad: Vec<(&str, Value)> = vec![
            ("role", json!("admin")),
            ("role", json!(null)),
            ("state", json!("paired")),
            ("state", json!("SHOW_DIGITS")),
            ("digits", json!("12345")),
            ("digits", json!("1234567")),
            ("digits", json!("123 456")),
            ("digits", json!("12345a")),
            ("digits", json!("１２３４５６")),
            ("digits", json!(166425)),
            ("peer_name", json!("x".repeat(MAX_PEER_NAME_CHARS + 1))),
            ("peer_name", json!(7)),
            ("code", json!("")),
            ("code", json!("Mismatch")),
            ("code", json!("bad code")),
            ("code", json!("<b>")),
            ("code", json!("x".repeat(MAX_CODE_CHARS + 1))),
        ];
        for (field, value) in pairing_bad {
            let mut v = pairing_json();
            v[field] = value;
            cases.push(v);
        }
        let mut no_state = pairing_json();
        no_state.as_object_mut().unwrap().remove("state");
        cases.push(no_state);

        let server_bad: Vec<(&str, Value)> = vec![
            ("listening", json!("yes")),
            ("listening", json!(null)),
            ("error", json!("e".repeat(MAX_TEXT_CHARS + 1))),
            ("error", json!(1)),
            ("peers", json!("DESKTOP-A")),
            ("peers", json!(null)),
        ];
        for (field, value) in server_bad {
            let mut v = server_json();
            v[field] = value;
            cases.push(v);
        }
        let peer_bad: Vec<(&str, Value)> = vec![
            ("name", json!("x".repeat(MAX_PEER_NAME_CHARS + 1))),
            ("name", json!(null)),
            ("fingerprint", json!("")),
            ("fingerprint", json!("05aa-3f39")),
            ("fingerprint", json!("zzzz")),
            ("fingerprint", json!("<img src=x>")),
            ("fingerprint", json!("a".repeat(MAX_FINGERPRINT_CHARS + 1))),
            ("state", json!("idle")),
            ("state", json!(null)),
        ];
        for (field, value) in peer_bad {
            let mut v = server_json();
            v["peers"][0][field] = value;
            cases.push(v);
        }
        let mut crowded = server_json();
        let one = crowded["peers"][0].clone();
        crowded["peers"] = json!(vec![one; MAX_SERVING_PEERS + 1]);
        cases.push(crowded);
        let mut no_listening = server_json();
        no_listening.as_object_mut().unwrap().remove("listening");
        cases.push(no_listening);

        for data in cases {
            assert!(
                matches!(parse(&remote_line(data.clone())), Err(ParseError::Shape(_))),
                "{data}"
            );
        }
    }

    fn host_download_json() -> Value {
        json!({"kind": "host_download", "model": "large-v3", "downloaded_bytes": 1024,
               "total_bytes": 3_000_000_000_u64, "state": "downloading", "error": null,
               "code": null, "model_kind": "asr"})
    }

    #[test]
    fn host_download_carries_its_code_and_translation_models() {
        // The failure code reaches the UI (it says what to do next).
        let mut failed = host_download_json();
        failed["state"] = json!("error");
        failed["error"] = json!("the download on the compute host failed; see its log");
        failed["code"] = json!("disk_full");
        assert_eq!(
            serde_json::to_value(parse_remote(failed.clone())).unwrap(),
            failed
        );
        // A translation model downloaded by the compute host's Ollama.
        let mut pull = host_download_json();
        pull["model"] = json!("hf.co/SakuraLLM/Sakura-GalTransl-7B-v3:IQ4_XS");
        pull["model_kind"] = json!("translation");
        assert_eq!(
            serde_json::to_value(parse_remote(pull.clone())).unwrap(),
            pull
        );
        // An older engine sends neither: both null.
        let mut old = host_download_json();
        old.as_object_mut().unwrap().remove("code");
        old.as_object_mut().unwrap().remove("model_kind");
        let RemotePayload::HostDownload(d) = parse_remote(old) else {
            panic!("expected host_download");
        };
        assert_eq!((d.code, d.model_kind), (None, None));
    }

    fn host_changed_json() -> Value {
        json!({"kind": "host_changed", "by": "DESKTOP-A",
               "asr": {"fast": "large-v3-turbo", "final": "large-v3"},
               "translation": {"fast": "qwen3.5:4b", "final": "qwen3.5:9b"}})
    }

    fn serving_json() -> Value {
        json!({"kind": "serving",
               "peers": [{"name": "DESKTOP-A", "fingerprint": "05aa 3f39", "state": "connected",
                          "session": {"started_at_ms": 1_795_000_000_000_u64, "sentences": 42,
                                      "mode": "media"}},
                         {"name": "LAPTOP", "fingerprint": "0123 4567", "state": "waiting_resume",
                          "session": null}],
               "max_clients": 4,
               "metrics": {"final_busy": 0.4, "rtf": 0.3, "backlog": 0,
                           "gpu": {"name": "GTX 1080 Ti", "vram_used_mb": 6000.0,
                                   "vram_total_mb": 11264.0, "util_pct": 40.0}}})
    }

    #[test]
    fn remote_status_events_are_forwarded_in_shape() {
        for v in [host_download_json(), host_changed_json(), serving_json()] {
            assert_eq!(serde_json::to_value(parse_remote(v.clone())).unwrap(), v);
        }
        let mut done = host_download_json();
        done["state"] = json!("error");
        done["error"] = json!("disk full");
        assert_eq!(
            serde_json::to_value(parse_remote(done.clone())).unwrap(),
            done
        );
        // Nobody connected: everything but the kind is null.
        let idle = json!({"kind": "serving", "peers": [], "max_clients": 4, "metrics": null});
        assert_eq!(
            serde_json::to_value(parse_remote(idle.clone())).unwrap(),
            idle
        );
        // A compute host without a translation model set reports "".
        let mut unset = host_changed_json();
        unset["translation"] = json!({"fast": "", "final": ""});
        parse_remote(unset);
        // Unknown load fields are null, not missing.
        let mut sparse = serving_json();
        sparse["metrics"] = json!({"backlog": 1});
        let RemotePayload::Serving(s) = parse_remote(sparse) else {
            panic!("expected serving");
        };
        let m = s.metrics.unwrap();
        assert_eq!((m.final_busy, m.rtf, m.gpu), (None, None, None));
    }

    #[test]
    fn remote_status_events_that_fail_are_dropped_not_fatal() {
        let mut cases: Vec<Value> = Vec::new();
        type Edit = (fn() -> Value, &'static str, Value);
        let edits: Vec<Edit> = vec![
            (host_download_json, "/model", json!("../x")),
            (host_download_json, "/model", json!("")),
            // An ASR id cannot hold ':' and a translation name cannot be empty.
            (host_download_json, "/model", json!("qwen3.5:9b")),
            (host_download_json, "/code", json!("Disk Full!")),
            (host_download_json, "/model_kind", json!("speaker")),
            (host_download_json, "/state", json!("paused")),
            (host_download_json, "/downloaded_bytes", json!(-1)),
            (
                host_download_json,
                "/error",
                json!("e".repeat(MAX_TEXT_CHARS + 1)),
            ),
            (
                host_changed_json,
                "/by",
                json!("x".repeat(MAX_PEER_NAME_CHARS + 1)),
            ),
            (host_changed_json, "/asr/final", json!("a b")),
            (host_changed_json, "/asr/fast", json!(null)),
            (host_changed_json, "/translation/final", json!("../x")),
            (serving_json, "/peers/0/fingerprint", json!("<img>")),
            (serving_json, "/peers/1/state", json!("idle")),
            (serving_json, "/peers", json!(null)),
            (serving_json, "/max_clients", json!(0)),
            (serving_json, "/max_clients", json!(9)),
            (serving_json, "/max_clients", json!(null)),
            (
                serving_json,
                "/peers/0/session/started_at_ms",
                json!(MAX_EPOCH_MS + 1),
            ),
            (
                serving_json,
                "/peers/0/session/sentences",
                json!(MAX_SENTENCES + 1),
            ),
            (serving_json, "/peers/0/session/sentences", json!(-1)),
            (serving_json, "/peers/0/session/mode", json!("Media")),
            (serving_json, "/peers/0/session/mode", json!("")),
            (serving_json, "/metrics/final_busy", json!(1.5)),
            (serving_json, "/metrics/rtf", json!(5000.0)),
            (serving_json, "/metrics/backlog", json!(MAX_BACKLOG + 1)),
            (serving_json, "/metrics/gpu/util_pct", json!(120.0)),
            (
                serving_json,
                "/metrics/gpu/name",
                json!("x".repeat(MAX_GPU_NAME_CHARS + 1)),
            ),
        ];
        for (base, pointer, bad) in edits {
            let mut v = base();
            *v.pointer_mut(pointer).unwrap() = bad;
            cases.push(v);
        }
        let mut no_asr = host_changed_json();
        no_asr.as_object_mut().unwrap().remove("asr");
        cases.push(no_asr);
        for data in cases {
            assert!(
                matches!(
                    parse(&remote_line(data.clone())),
                    Err(ParseError::Dropped(_))
                ),
                "{data}"
            );
        }
        // The older kinds stay protocol errors.
        assert!(matches!(
            parse(&remote_line(json!({"kind": "server", "listening": "yes"}))),
            Err(ParseError::Shape(_))
        ));
    }

    #[test]
    fn download_progress_code() {
        let got = parse(r#"{"event":"download_progress","data":{"model":"small","kind":"asr","downloaded_bytes":0,"total_bytes":10,"state":"error","error":"ModelDownloadError: x","code":"network"}}"#)
            .unwrap()
            .unwrap();
        let Incoming::Event(EngineEvent::DownloadProgress(p)) = got else {
            panic!("expected download_progress");
        };
        assert_eq!(p.code.as_deref(), Some("network"));
        assert_eq!(serde_json::to_value(&p).unwrap()["code"], json!("network"));
        // null (progress, done) and older engines without the field: not forwarded at all.
        let got = parse(r#"{"event":"download_progress","data":{"model":"small","downloaded_bytes":0,"total_bytes":10,"state":"downloading","error":null,"code":null}}"#)
            .unwrap()
            .unwrap();
        let Incoming::Event(EngineEvent::DownloadProgress(p)) = got else {
            panic!("expected download_progress");
        };
        assert_eq!(p.code, None);
        for bad in [json!(""), json!("Network"), json!("<b>"), json!(1)] {
            let line = json!({"event": "download_progress", "data": {"model": "small", "downloaded_bytes": 0, "total_bytes": 0, "state": "error", "error": null, "code": bad}});
            assert!(parse(&line.to_string()).is_err(), "{bad}");
        }
    }

    #[test]
    fn download_progress_kind() {
        let got = parse(r#"{"event":"download_progress","data":{"model":"qwen3.5:9b","kind":"translation","downloaded_bytes":0,"total_bytes":0,"state":"downloading","error":null}}"#)
            .unwrap()
            .unwrap();
        let Incoming::Event(EngineEvent::DownloadProgress(p)) = got else {
            panic!("expected download_progress");
        };
        assert_eq!(p.kind.as_deref(), Some("translation"));
        assert_eq!(
            serde_json::to_value(&p).unwrap()["kind"],
            json!("translation")
        );
        // The furigana dictionary (docs/specs/furigana.md) is forwarded the same way.
        let got = parse(r#"{"event":"download_progress","data":{"model":"furigana-dictionary","kind":"furigana","downloaded_bytes":0,"total_bytes":72238136,"state":"downloading","error":null}}"#)
            .unwrap()
            .unwrap();
        let Incoming::Event(EngineEvent::DownloadProgress(p)) = got else {
            panic!("expected download_progress");
        };
        assert_eq!(p.kind.as_deref(), Some("furigana"));
        for bad in [json!(""), json!("Translation"), json!("<b>"), json!(1)] {
            let line = json!({"event": "download_progress", "data": {
                "model": "m", "kind": bad, "downloaded_bytes": 0, "total_bytes": 0
            }});
            assert!(
                matches!(parse(&line.to_string()), Err(ParseError::Shape(_))),
                "{line}"
            );
        }
    }

    #[test]
    fn download_progress_defaults_state() {
        let got = parse(r#"{"event":"download_progress","data":{"model":"base","downloaded_bytes":5,"total_bytes":10}}"#)
            .unwrap()
            .unwrap();
        assert!(matches!(
            got,
            Incoming::Event(EngineEvent::DownloadProgress(p)) if p.state == DownloadState::Downloading
        ));
    }

    #[test]
    fn log_event_and_unknown_event() {
        assert!(matches!(
            parse(r#"{"event":"log","data":{"level":"warning","message":"slow"}}"#),
            Ok(Some(Incoming::Event(EngineEvent::Log(_))))
        ));
        assert!(matches!(
            parse(r#"{"event":"log","data":{"level":"loud","message":"x"}}"#),
            Err(ParseError::Shape(_))
        ));
        assert_eq!(
            parse(r#"{"event":"future_thing","data":{}}"#),
            Ok(Some(Incoming::Event(EngineEvent::Unknown {
                name: "future_thing".into()
            })))
        );
    }

    #[test]
    fn event_requires_object_data() {
        assert!(matches!(
            parse(r#"{"event":"log","data":[1]}"#),
            Err(ParseError::Shape(_))
        ));
        assert!(matches!(
            parse(r#"{"event":"log"}"#),
            Err(ParseError::Shape(_))
        ));
        assert!(matches!(
            parse(r#"{"event":5,"data":{}}"#),
            Err(ParseError::Shape(_))
        ));
    }

    #[test]
    fn encode_request_round_trips() {
        let line = encode_request(9, "session.start", &json!({"mode": "media"})).unwrap();
        assert!(!line.contains('\n'));
        let v: Value = serde_json::from_str(&line).unwrap();
        assert_eq!(
            v,
            json!({"id": 9, "method": "session.start", "params": {"mode": "media"}})
        );
    }

    #[test]
    fn preview_truncates() {
        let long = "x".repeat(500);
        let p = preview(long.as_bytes());
        assert!(p.chars().count() <= 161);
        assert!(p.ends_with('…'));
    }

    #[test]
    fn storage_progress() {
        let got = parse(r#"{"event":"storage_progress","data":{"phase":"copying","done_bytes":10,"total_bytes":30}}"#)
            .unwrap()
            .unwrap();
        let Incoming::Event(EngineEvent::StorageProgress(p)) = got else {
            panic!("expected storage_progress");
        };
        assert_eq!(p.phase, "copying");
        assert_eq!((p.done_bytes, p.total_bytes), (10, 30));
        for bad in [
            json!({"phase": "Copying!", "done_bytes": 0, "total_bytes": 0}),
            json!({"phase": "copying", "done_bytes": -1, "total_bytes": 0}),
            json!({"phase": "copying", "done_bytes": 0}),
        ] {
            let line = json!({"event": "storage_progress", "data": bad});
            assert!(parse(&line.to_string()).is_err(), "{line}");
        }
    }

    #[test]
    fn storage_done() {
        let got = parse(r#"{"event":"storage_done","data":{"ok":true,"root":"D:\\Models\\kikitori","left_behind_bytes":0}}"#)
            .unwrap()
            .unwrap();
        let Incoming::Event(EngineEvent::StorageDone(p)) = got else {
            panic!("expected storage_done");
        };
        assert!(p.ok);
        assert_eq!(p.root.as_deref(), Some(r"D:\Models\kikitori"));
        assert_eq!(p.left_behind_bytes, Some(0));
        // Fields that do not apply are not forwarded.
        let sent = serde_json::to_value(&p).unwrap();
        assert!(
            sent.get("code").is_none() && sent.get("message").is_none(),
            "{sent}"
        );

        let got = parse(r#"{"event":"storage_done","data":{"ok":false,"code":"storage_no_space","message":"too small"}}"#)
            .unwrap()
            .unwrap();
        let Incoming::Event(EngineEvent::StorageDone(p)) = got else {
            panic!("expected storage_done");
        };
        assert_eq!(p.code.as_deref(), Some("storage_no_space"));
        assert_eq!(p.message.as_deref(), Some("too small"));

        for bad in [
            json!({"ok": true}),
            json!({"ok": false}),
            json!({"ok": false, "code": "No Space"}),
            json!({"ok": true, "root": "", "left_behind_bytes": 0}),
            json!({"ok": false, "code": "storage_failed", "message": "x".repeat(MAX_TEXT_CHARS + 1)}),
        ] {
            let line = json!({"event": "storage_done", "data": bad});
            assert!(parse(&line.to_string()).is_err(), "{line}");
        }
    }
}
