//! Append-only metadata for this local evaluation invocation, never material.
use serde_json::{json, Value};
use std::fs::{File, OpenOptions};
use std::io::{self, Write};
use std::path::Path;
#[cfg(windows)]
use std::path::Prefix;
use std::time::{Instant, SystemTime, UNIX_EPOCH};

pub struct Audit {
    file: File,
    request_id: String,
    case_id: String,
    purpose: &'static str,
    model: String,
    dispatched: bool,
    dispatch_started: Option<Instant>,
    pub elapsed_ms: Option<u64>,
    transport_type: Option<&'static str>,
    transport_phase: Option<&'static str>,
    transport_detail: Option<&'static str>,
    pub http_status: Option<u16>,
    pub usage: Value,
    reason_code: Option<String>,
    reservation: Option<(String, u64)>,
}

/// The only identifiers a caller can put in a record: short ASCII labels,
/// never prose.
pub fn is_metadata_id(id: &str) -> bool {
    !id.is_empty()
        && id.len() <= 100
        && id
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"_-+.".contains(&c))
}

fn local_fixed_volume(path: &Path) -> bool {
    #[cfg(windows)]
    {
        use std::os::windows::ffi::OsStrExt;
        #[link(name = "kernel32")]
        extern "system" {
            fn GetDriveTypeW(root: *const u16) -> u32;
        }
        let Some(std::path::Component::Prefix(prefix)) = path.components().next() else {
            return false;
        };
        let letter = match prefix.kind() {
            Prefix::Disk(letter) | Prefix::VerbatimDisk(letter) => letter,
            _ => return false,
        };
        let root: Vec<u16> = std::ffi::OsStr::new(&format!("{}:\\", letter as char))
            .encode_wide()
            .chain(Some(0))
            .collect();
        // The NUL-terminated buffer lives across this read-only Win32 query.
        unsafe { GetDriveTypeW(root.as_ptr()) == 3 }
    }
    #[cfg(not(windows))]
    {
        let _ = path;
        true
    }
}

impl Audit {
    pub fn open(
        path: &str,
        case_id: &Value,
        purpose: &'static str,
        model: &str,
    ) -> io::Result<Self> {
        let invalid = || io::Error::new(io::ErrorKind::InvalidInput, "audit_unavailable");
        let case_id = case_id
            .as_str()
            .filter(|id| is_metadata_id(id))
            .ok_or_else(invalid)?;
        if !matches!(model, "gpt-6.1-sol" | "gpt-6-sol") {
            return Err(invalid());
        }
        let requested = Path::new(path);
        if !requested.is_absolute() || requested.file_name().is_none() {
            return Err(invalid());
        }
        let parent = requested.parent().ok_or_else(invalid)?;
        for node in parent.ancestors() {
            let metadata = std::fs::symlink_metadata(node)?;
            if metadata.file_type().is_symlink() {
                return Err(invalid());
            }
            #[cfg(windows)]
            {
                use std::os::windows::fs::MetadataExt;
                if metadata.file_attributes() & 0x400 != 0 {
                    return Err(invalid());
                }
            }
        }
        let parent = parent.canonicalize()?;
        let repo = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../..")
            .canonicalize()?;
        if parent.starts_with(repo) || !local_fixed_volume(&parent) {
            return Err(invalid());
        }
        let target = parent.join(requested.file_name().ok_or_else(invalid)?);
        if let Ok(metadata) = std::fs::symlink_metadata(&target) {
            if !metadata.is_file() || metadata.file_type().is_symlink() {
                return Err(invalid());
            }
            #[cfg(windows)]
            {
                use std::os::windows::fs::MetadataExt;
                if metadata.file_attributes() & 0x400 != 0 {
                    return Err(invalid());
                }
            }
            #[cfg(unix)]
            {
                use std::os::unix::fs::MetadataExt;
                if metadata.nlink() != 1 {
                    return Err(invalid());
                }
            }
        }
        let file = OpenOptions::new().append(true).create(true).open(target)?;
        #[cfg(windows)]
        {
            use std::os::windows::io::AsRawHandle;
            #[repr(C)]
            struct FileInformation {
                attributes: u32,
                creation_time: [u32; 2],
                access_time: [u32; 2],
                write_time: [u32; 2],
                volume_serial: u32,
                size_high: u32,
                size_low: u32,
                links: u32,
                index_high: u32,
                index_low: u32,
            }
            #[link(name = "kernel32")]
            extern "system" {
                fn GetFileInformationByHandle(
                    handle: *mut std::ffi::c_void,
                    info: *mut FileInformation,
                ) -> i32;
            }
            let mut info = std::mem::MaybeUninit::<FileInformation>::uninit();
            // The owned File handle remains live; Windows initializes the full
            // documented structure on success. No data bytes are read here.
            let info = unsafe {
                if GetFileInformationByHandle(file.as_raw_handle(), info.as_mut_ptr()) == 0 {
                    return Err(invalid());
                }
                info.assume_init()
            };
            if info.links != 1 || info.attributes & 0x400 != 0 {
                return Err(invalid());
            }
        }
        Ok(Self {
            file,
            request_id: uuid::Uuid::now_v7().to_string(),
            case_id: case_id.to_owned(),
            purpose,
            model: model.to_owned(),
            dispatched: false,
            dispatch_started: None,
            elapsed_ms: None,
            transport_type: None,
            transport_phase: None,
            transport_detail: None,
            http_status: None,
            usage: Value::Null,
            reason_code: None,
            reservation: None,
        })
    }

    /// What the runner set aside for this request. The dispatch line then says
    /// how much of the run's limit stays held until the usage is known; a
    /// refusal before that line holds nothing. The replay bridge shares this
    /// file and keeps its reservations in the runner's own ledger, so it never
    /// calls this.
    #[allow(dead_code)]
    pub fn reserve(&mut self, id: &str, tokens: u64) -> io::Result<()> {
        if tokens == 0 || !is_metadata_id(id) {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "invalid_reservation",
            ));
        }
        self.reservation = Some((id.to_owned(), tokens));
        Ok(())
    }

    fn append(&mut self, event: &str, code: Option<&str>) -> io::Result<()> {
        let timestamp_ms = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_err(|_| io::Error::other("clock_unavailable"))?
            .as_millis();
        let mut record = json!({"request_id":self.request_id,"case_id":self.case_id,
            "purpose":self.purpose,"model":self.model,"timestamp_ms":timestamp_ms,
            "event":event,"dispatch_intent":event == "dispatch","dispatched":self.dispatched,"http_status":self.http_status,
            "usage":self.usage,"code":code,"reason_code":self.reason_code,
            "elapsed_ms":self.elapsed_ms,"transport_type":self.transport_type,
            "transport_phase":self.transport_phase,"transport_detail":self.transport_detail});
        // Only the dispatch line of a reserved request carries these two keys;
        // every other record keeps the shape it had before reservations existed.
        if let (true, Some((id, tokens))) = (event == "dispatch", &self.reservation) {
            record["reservation_id"] = json!(id);
            record["reserved_tokens"] = json!(tokens);
        }
        let mut line = serde_json::to_vec(&record)?;
        line.push(b'\n');
        self.file.write_all(&line)?;
        self.file.flush()?;
        self.file.sync_data()
    }

    pub fn dispatch(&mut self) -> io::Result<()> {
        self.append("dispatch", None)?;
        self.dispatched = true;
        self.dispatch_started = Some(Instant::now());
        Ok(())
    }

    /// Exercise real write failures with an actual read-only handle in tests.
    #[cfg(test)]
    pub fn use_read_only_handle(&mut self, path: &Path) -> io::Result<()> {
        self.file = File::open(path)?;
        Ok(())
    }

    pub fn transport_finished(&mut self) {
        if let Some(started) = self.dispatch_started.take() {
            self.elapsed_ms =
                Some(u64::try_from(started.elapsed().as_millis()).unwrap_or(u64::MAX));
        }
    }

    pub fn finish(&mut self, response: &Value) -> io::Result<()> {
        self.reason_code = response
            .pointer("/error/reason_code")
            .and_then(Value::as_str)
            .map(str::to_owned);
        if self.http_status.is_none() {
            self.http_status = response
                .pointer("/error/http_status")
                .and_then(Value::as_u64)
                .and_then(|status| u16::try_from(status).ok());
        }
        let code = response.pointer("/error/code").and_then(Value::as_str);
        if code == Some("transport_failed") {
            self.transport_detail = Some(
                match response
                    .pointer("/error/transport_detail")
                    .and_then(Value::as_str)
                {
                    Some("incomplete_message") => "incomplete_message",
                    Some("http_parse_status") => "http_parse_status",
                    Some("http_parse") => "http_parse",
                    Some("channel_closed") => "channel_closed",
                    Some("canceled") => "canceled",
                    Some("body_write_aborted") => "body_write_aborted",
                    Some("shutdown") => "shutdown",
                    Some("unexpected_eof") => "unexpected_eof",
                    Some("invalid_data") => "invalid_data",
                    _ => "unknown",
                },
            );
            self.transport_phase = Some(
                match response
                    .pointer("/error/transport_phase")
                    .and_then(Value::as_str)
                {
                    Some("connect") => "connect",
                    Some("response") => "response",
                    _ => "unknown",
                },
            );
            self.transport_type = Some(
                match response
                    .pointer("/error/transport_type")
                    .and_then(Value::as_str)
                {
                    Some("timeout") => "timeout",
                    Some("connect") => "connect",
                    Some("reset") => "reset",
                    Some("tls") => "tls",
                    _ => "other",
                },
            );
        }
        self.append(if self.dispatched { "result" } else { "refused" }, code)
    }

    pub fn record_usage(&mut self, raw: &Value) {
        let Some(usage) = raw.get("usage").and_then(Value::as_object) else {
            return;
        };
        let mut safe = serde_json::Map::new();
        for name in ["prompt_tokens", "completion_tokens", "total_tokens"] {
            if let Some(value) = usage.get(name).and_then(Value::as_u64) {
                safe.insert(name.to_owned(), json!(value));
            }
        }
        for name in ["prompt_tokens_details", "completion_tokens_details"] {
            let mut details = serde_json::Map::new();
            for key in [
                "cached_tokens",
                "reasoning_tokens",
                "accepted_prediction_tokens",
                "rejected_prediction_tokens",
            ] {
                if let Some(value) = usage
                    .get(name)
                    .and_then(|item| item.get(key))
                    .and_then(Value::as_u64)
                {
                    details.insert(key.to_owned(), json!(value));
                }
            }
            if !details.is_empty() {
                safe.insert(name.to_owned(), Value::Object(details));
            }
        }
        self.usage = Value::Object(safe);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn replay_judge_model_can_open_the_same_strict_audit_boundary() {
        let path = std::env::temp_dir().join(format!(
            "soul-replay-judge-audit-{}.jsonl",
            uuid::Uuid::now_v7()
        ));
        let opened = Audit::open(
            path.to_str().unwrap(),
            &json!("replay-00001"),
            "evaluation",
            "gpt-6-sol",
        );
        assert!(
            opened.is_ok(),
            "the replay judge must support durable auditing"
        );
        drop(opened);
        std::fs::remove_file(path).unwrap();
    }

    #[test]
    fn banned_judge_model_is_refused_before_the_audit_file_exists() {
        let path = std::env::temp_dir().join(format!(
            "soul-banned-model-audit-{}.jsonl",
            uuid::Uuid::now_v7()
        ));
        let opened = Audit::open(
            path.to_str().unwrap(),
            &json!("synthetic-banned-model"),
            "evaluation",
            "gpt-5.6-sol",
        );
        assert!(opened.is_err());
        assert!(!path.exists());
    }

    #[test]
    fn failed_pre_dispatch_write_cannot_be_finished_as_a_dispatched_request() {
        let path =
            std::env::temp_dir().join(format!("soul-audit-failure-{}.jsonl", uuid::Uuid::now_v7()));
        let mut audit = Audit::open(
            path.to_str().unwrap(),
            &json!("synthetic-write-failure"),
            "evaluation",
            "gpt-6-sol",
        )
        .unwrap();
        // An actual read-only file handle rejects write_all, without a fake
        // transport or a production-only failure switch.
        audit.use_read_only_handle(&path).unwrap();
        assert!(audit.dispatch().is_err());
        assert!(!audit.dispatched);
        audit.file = OpenOptions::new().append(true).open(&path).unwrap();
        audit
            .finish(&json!({"error":{"code":"audit_write_failed"}}))
            .unwrap();
        let record: Value =
            serde_json::from_str(std::fs::read_to_string(&path).unwrap().trim()).unwrap();
        assert_eq!(record["event"], "refused");
        assert_eq!(record["dispatched"], false);
        drop(audit);
        std::fs::remove_file(path).unwrap();
    }

    #[test]
    fn a_reservation_is_on_the_dispatch_line_and_on_no_other_record() {
        let records = |reserve: Option<(&str, u64)>| {
            let path = std::env::temp_dir().join(format!(
                "soul-audit-reservation-{}.jsonl",
                uuid::Uuid::now_v7()
            ));
            let mut audit = Audit::open(
                path.to_str().unwrap(),
                &json!("synthetic-reservation"),
                "evaluation",
                "gpt-6-sol",
            )
            .unwrap();
            if let Some((id, tokens)) = reserve {
                audit.reserve(id, tokens).unwrap();
            }
            audit.dispatch().unwrap();
            audit.finish(&json!({"ok":true})).unwrap();
            let text = std::fs::read_to_string(&path).unwrap();
            drop(audit);
            std::fs::remove_file(path).unwrap();
            text.lines()
                .map(|line| serde_json::from_str::<Value>(line).unwrap())
                .collect::<Vec<_>>()
        };
        // Every allowed kind of character, at the longest allowed length.
        let id = format!("r-1.a_b+c{}", "x".repeat(91));
        assert_eq!(id.len(), 100);
        let reserved = records(Some((&id, 70_000)));
        assert_eq!(
            reserved
                .iter()
                .map(|r| r["event"].as_str().unwrap())
                .collect::<Vec<_>>(),
            ["dispatch", "result"]
        );
        assert_eq!(reserved[0]["reservation_id"], id);
        assert_eq!(reserved[0]["reserved_tokens"], 70_000);
        let unreserved = records(None);
        assert_eq!(unreserved.len(), 2);
        for record in unreserved.iter().chain(&reserved[1..]) {
            assert!(record.get("reservation_id").is_none(), "{record}");
            assert!(record.get("reserved_tokens").is_none(), "{record}");
        }
    }

    #[test]
    fn a_reserved_request_refused_before_its_dispatch_line_holds_nothing() {
        let path = std::env::temp_dir().join(format!(
            "soul-audit-reservation-refused-{}.jsonl",
            uuid::Uuid::now_v7()
        ));
        let mut audit = Audit::open(
            path.to_str().unwrap(),
            &json!("synthetic-refused"),
            "evaluation",
            "gpt-6-sol",
        )
        .unwrap();
        audit.reserve("r-1", 70_000).unwrap();
        audit
            .finish(&json!({"error":{"code":"audit_write_failed"}}))
            .unwrap();
        let record: Value =
            serde_json::from_str(std::fs::read_to_string(&path).unwrap().trim()).unwrap();
        assert_eq!(record["event"], "refused");
        assert!(record.get("reservation_id").is_none(), "{record}");
        assert!(record.get("reserved_tokens").is_none(), "{record}");
        drop(audit);
        std::fs::remove_file(path).unwrap();
    }

    #[test]
    fn a_reservation_needs_a_label_shaped_id_and_a_positive_amount() {
        let path = std::env::temp_dir().join(format!(
            "soul-audit-reservation-shape-{}.jsonl",
            uuid::Uuid::now_v7()
        ));
        let mut audit = Audit::open(
            path.to_str().unwrap(),
            &json!("synthetic-reservation-shape"),
            "evaluation",
            "gpt-6-sol",
        )
        .unwrap();
        let long = "r".repeat(101);
        for id in ["", "合成材料", "two words", "a/b", "a\"b", long.as_str()] {
            assert!(audit.reserve(id, 1).is_err(), "{id}");
        }
        assert!(audit.reserve("r-1", 0).is_err());
        // A refused reservation leaves nothing behind for the next record.
        audit.dispatch().unwrap();
        let record: Value =
            serde_json::from_str(std::fs::read_to_string(&path).unwrap().trim()).unwrap();
        assert_eq!(record["event"], "dispatch");
        assert!(record.get("reservation_id").is_none(), "{record}");
        assert!(record.get("reserved_tokens").is_none(), "{record}");
        drop(audit);
        std::fs::remove_file(path).unwrap();
    }

    #[test]
    fn transport_metadata_rejects_untrusted_types_and_stops_elapsed_at_completion() {
        let path = std::env::temp_dir().join(format!(
            "soul-audit-metadata-{}.jsonl",
            uuid::Uuid::now_v7()
        ));
        let mut audit = Audit::open(
            path.to_str().unwrap(),
            &json!("synthetic-metadata"),
            "evaluation",
            "gpt-6-sol",
        )
        .unwrap();
        audit.dispatch().unwrap();
        audit.transport_finished();
        let elapsed = audit.elapsed_ms;
        audit
            .finish(&json!({"error":{"code":"transport_failed",
                "transport_type":"synthetic-private-body timeout tls",
                "transport_phase":"synthetic-private-phase",
                "transport_detail":"synthetic-private-detail"}}))
            .unwrap();
        let text = std::fs::read_to_string(&path).unwrap();
        let records: Vec<Value> = text
            .lines()
            .map(|line| serde_json::from_str(line).unwrap())
            .collect();
        assert!(records[0]["elapsed_ms"].is_null());
        assert_eq!(records[1]["elapsed_ms"].as_u64(), elapsed);
        assert!(elapsed.is_some());
        assert_eq!(records[1]["transport_type"], "other");
        assert_eq!(records[1]["transport_phase"], "unknown");
        assert_eq!(records[1]["transport_detail"], "unknown");
        assert!(!text.contains("synthetic-private-body"));
        assert!(!text.contains("synthetic-private-phase"));
        assert!(!text.contains("synthetic-private-detail"));
        drop(audit);
        std::fs::remove_file(path).unwrap();
    }
}
