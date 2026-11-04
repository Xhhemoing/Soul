use super::*;
use soul_testkit::mock_llm::MockLlm;
use std::net::TcpListener;
use std::path::PathBuf;
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

fn input(operation: &str) -> Input {
    serde_json::from_value(json!({
        "id":"replay-00001", "audit_path":audit_path(),
        "operation":operation, "material":{"text":"合成甲 13800138000 ORG\\alice"},
        "authorized_d124":true,"completion_limit":2048,
        "names":["合成甲"],"accounts":["ORG\\alice"]
    }))
    .unwrap()
}

fn audit_path() -> PathBuf {
    std::env::temp_dir().join(format!("soul-replay-test-{}.jsonl", uuid::Uuid::now_v7()))
}

fn open_audit(input: &Input) -> audit::Audit {
    audit::Audit::open(&input.audit_path, &json!(input.id), "evaluation", JUDGE).unwrap()
}

fn reply_raw(text: &str) -> String {
    json!({"choices":[{"message":{"content":text}}],"usage":{
        "prompt_tokens":10,"completion_tokens":2,"prompt_tokens_details":{"cached_tokens":1},
        "private_extension":"synthetic-provider-private",
        "completion_tokens_details":{"private_extension":"synthetic-provider-private"}
    }})
    .to_string()
}

fn finish_fixture(operation: &str, raw: &str, credential: Option<&str>) -> Value {
    let input = input(operation);
    let (plan, drafter, request) = prepare(&input, "http://127.0.0.1:9000").unwrap();
    finish_response(
        operation,
        &drafter,
        &request,
        BodyFacts::of(plan.body()),
        raw,
        credential,
    )
}

#[test]
fn structured_judge_output_cannot_restore_escaped_identifiers_or_credentials() {
    let content =
        r#"{"claims":[{"claim_id":"q1","kind":"person","text":"\u5408\u6210\u7532 ORG\\alice"}]}"#;
    let response = finish_fixture("extract", &reply_raw(content), None);
    let parsed: Value = serde_json::from_str(response["text"].as_str().unwrap()).unwrap();
    assert!(!parsed.to_string().contains("合成甲"));
    assert!(!parsed.to_string().contains("ORG"));

    let mut input = input("extract");
    input.names = vec!["合成\"甲".to_owned()];
    let (plan, drafter, request) = prepare(&input, "http://127.0.0.1:9000").unwrap();
    let content = json!({"合成\"甲":{"text":"合成\"甲"}}).to_string();
    let response = finish_response(
        "extract",
        &drafter,
        &request,
        BodyFacts::of(plan.body()),
        &reply_raw(&content),
        None,
    );
    let parsed: Value = serde_json::from_str(response["text"].as_str().unwrap()).unwrap();
    assert!(!parsed.to_string().contains("合成\\\"甲"));

    let content = r#"{"claims":[{"text":"synthetic\u002fcredential"}]}"#;
    let response = finish_fixture("extract", &reply_raw(content), Some("synthetic/credential"));
    assert_eq!(response["code"], "CREDENTIAL_ECHO_REFUSED");
    assert_eq!(response["usage"]["prompt_tokens"], 10);
    assert!(response.get("text").is_none());
}

#[test]
fn prepare_requires_no_audit_and_preserves_the_offline_reservation() {
    let endpoint = MockLlm::start().unwrap();
    let mut input = input("draft");
    input.audit_path.clear();
    let (plan, _, _) = prepare(&input, &endpoint.base_url()).unwrap();
    let response = process(&input, &endpoint.base_url(), false, true);
    assert_eq!(response["ok"], true);
    assert_eq!(response["dispatched"], false);
    assert_eq!(response["scoreable"], false);
    assert_eq!(
        response["reservation_tokens"],
        plan.encoded_body().len() + input.completion_limit as usize + GATEWAY_TOKEN_MARGIN
    );
    assert_eq!(endpoint.request_count(), 0);
}

#[test]
fn approval_refusal_is_audited_and_bad_audit_paths_never_reach_loopback() {
    let endpoint = MockLlm::start().unwrap();
    let mut input = input("blind");
    input.authorized_d124 = false;
    let response = process(&input, &endpoint.base_url(), true, true);
    assert_eq!(response["code"], "APPROVAL_REFUSED");
    assert_eq!(response["dispatched"], false);
    assert_eq!(endpoint.request_count(), 0);
    let rows = std::fs::read_to_string(&input.audit_path).unwrap();
    let record: Value = serde_json::from_str(rows.trim()).unwrap();
    assert_eq!(record["event"], "refused");
    assert_eq!(record["dispatched"], false);
    std::fs::remove_file(&input.audit_path).unwrap();
    input.authorized_d124 = true;
    input.audit_path.clear();
    let response = process(&input, &endpoint.base_url(), true, true);
    assert_eq!(response["code"], "AUDIT_UNAVAILABLE");
    assert_eq!(response["dispatched"], false);
    assert!(response["usage"].is_null());
    assert_eq!(endpoint.request_count(), 0);
}

#[test]
fn a_failed_dispatch_audit_write_drops_the_approval_without_a_socket() {
    let endpoint = MockLlm::start().unwrap();
    let input = input("blind");
    let mut audit = open_audit(&input);
    audit
        .use_read_only_handle(std::path::Path::new(&input.audit_path))
        .unwrap();
    let mut dispatched = false;
    let response = dispatch_inner(
        &input,
        &endpoint.base_url(),
        true,
        &mut audit,
        &mut dispatched,
    );
    let response = finish_audit(&mut audit, response, dispatched);
    assert_eq!(response["code"], "AUDIT_WRITE_FAILED");
    assert_eq!(response["dispatched"], false);
    assert_eq!(response["scoreable"], false);
    assert!(response["usage"].is_null());
    assert_eq!(endpoint.request_count(), 0);
    drop(audit);
    std::fs::remove_file(input.audit_path).unwrap();
}

// Bounded real loopback fixture for a response with known endpoint usage.
fn serve_once(raw: String) -> (String, JoinHandle<String>) {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    listener.set_nonblocking(true).unwrap();
    let endpoint = format!("http://{}", listener.local_addr().unwrap());
    let worker = thread::spawn(move || {
        let deadline = Instant::now() + Duration::from_secs(5);
        let mut socket = loop {
            match listener.accept() {
                Ok((socket, _)) => break socket,
                Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {
                    assert!(Instant::now() < deadline, "loopback request must arrive");
                    thread::sleep(Duration::from_millis(5));
                }
                Err(error) => panic!("loopback accept failed: {error}"),
            }
        };
        socket
            .set_read_timeout(Some(Duration::from_secs(5)))
            .unwrap();
        socket
            .set_write_timeout(Some(Duration::from_secs(5)))
            .unwrap();
        let mut bytes = Vec::new();
        let mut chunk = [0; 4096];
        let body_start = loop {
            let count = socket.read(&mut chunk).unwrap();
            assert!(count > 0);
            bytes.extend_from_slice(&chunk[..count]);
            assert!(bytes.len() <= MAX_INPUT_BYTES as usize);
            if let Some(offset) = bytes.windows(4).position(|part| part == b"\r\n\r\n") {
                break offset + 4;
            }
        };
        let headers = String::from_utf8_lossy(&bytes[..body_start]).to_lowercase();
        let length = headers
            .lines()
            .find_map(|line| line.strip_prefix("content-length:"))
            .unwrap()
            .trim()
            .parse::<usize>()
            .unwrap();
        while bytes.len() - body_start < length {
            let count = socket.read(&mut chunk).unwrap();
            assert!(count > 0);
            bytes.extend_from_slice(&chunk[..count]);
        }
        write!(
            socket,
            "HTTP/1.1 200 OK\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
            raw.len(),
            raw
        )
        .unwrap();
        String::from_utf8(bytes[body_start..].to_vec()).unwrap()
    });
    (endpoint, worker)
}

#[test]
fn final_audit_write_failure_retains_received_usage_status_and_dispatch() {
    let (endpoint, worker) = serve_once(reply_raw("合成甲收到"));
    let input = input("blind");
    let mut audit = open_audit(&input);
    let mut dispatched = false;
    let response = dispatch_inner(&input, &endpoint, true, &mut audit, &mut dispatched);
    assert_eq!(response["ok"], true);
    let request: Value = serde_json::from_str(&worker.join().unwrap()).unwrap();
    assert_eq!(request["max_completion_tokens"], 2048);
    assert_eq!(request["model"], JUDGE);
    audit
        .use_read_only_handle(std::path::Path::new(&input.audit_path))
        .unwrap();
    let response = finish_audit(&mut audit, response, dispatched);
    assert_eq!(response["code"], "AUDIT_WRITE_FAILED");
    assert_eq!(response["dispatched"], true);
    assert_eq!(response["http_status"], 200);
    assert!(response["elapsed_ms"].is_u64());
    assert_eq!(response["usage"]["prompt_tokens"], 10);
    assert_eq!(response["usage"]["completion_tokens"], 2);
    assert_eq!(response["scoreable"], false);
    assert!(response.get("text").is_none());
    drop(audit);
    std::fs::remove_file(input.audit_path).unwrap();
}

#[test]
fn final_draft_and_judge_text_and_usage_extensions_do_not_leak_identifiers() {
    for operation in ["draft", "blind"] {
        let response = finish_fixture(operation, &reply_raw("合成甲 13800138000 ORG\\alice"), None);
        assert_eq!(response["ok"], true);
        assert_eq!(response["scoreable"], true);
        assert_eq!(response["usage"]["cached_tokens"], 1);
        let output = response.to_string();
        for private in ["合成甲", "13800138000", "ORG", "synthetic-provider-private"] {
            assert!(
                !output.contains(private),
                "response must not contain {private}"
            );
        }
    }
}

#[test]
fn escaped_credential_echo_is_refused_without_discarding_known_usage() {
    let credential = "synthetic/credential";
    let raw = reply_raw(credential).replace('/', "\\u002f");
    assert!(!raw.contains(credential));
    let response = finish_fixture("blind", &raw, Some(credential));
    assert_eq!(response["code"], "CREDENTIAL_ECHO_REFUSED");
    assert_eq!(response["scoreable"], false);
    assert_eq!(response["usage"]["prompt_tokens"], 10);
    assert!(response.get("text").is_none());
    assert!(!response.to_string().contains(credential));
}

#[test]
fn degraded_drafts_and_invalid_judges_keep_known_usage_and_are_unscoreable() {
    let raw = reply_raw("");
    let draft = finish_fixture("draft", &raw, None);
    assert_eq!(draft["ok"], true);
    assert_eq!(draft["source"], "tone_template");
    assert!(!draft["degraded"].is_null());
    assert_eq!(draft["scoreable"], false);
    assert_eq!(draft["usage"]["completion_tokens"], 2);
    let judge = finish_fixture("blind", &raw, None);
    assert_eq!(judge["code"], "REPLY_INVALID");
    assert_eq!(judge["scoreable"], false);
    assert_eq!(judge["usage"]["completion_tokens"], 2);
    let unknown = finish_fixture("blind", "{}", None);
    assert!(unknown["usage"].is_null());
    let invalid = finish_fixture("draft", "synthetic-not-json", None);
    assert_eq!(invalid["scoreable"], false);
    assert!(invalid["usage"].is_null());
    let invalid_counters = finish_fixture(
        "blind",
        &json!({
            "choices":[{"message":{"content":"收到"}}],
            "usage":{"prompt_tokens":"synthetic-private-counter","completion_tokens":-1,
                "prompt_tokens_details":{"cached_tokens":9_007_199_254_740_992_u64}}
        })
        .to_string(),
        None,
    );
    assert!(invalid_counters["usage"].is_null());
}

#[test]
fn transport_metadata_uses_fixed_categories_and_preserves_legacy_http_codes() {
    use soul_egress::EgressError;
    for (description, category) in [
        ("timed out", "timeout"),
        ("could not connect", "connect"),
        ("connection reset", "reset"),
        ("failed", "other"),
    ] {
        let failure = EgressError::Transport(format!(
            "synthetic-private {description}; phase=response; detail=unexpected_eof"
        ));
        let response = transport_error(&failure);
        assert_eq!(response["code"], "TRANSPORT_FAILED");
        assert_eq!(response["error"]["transport_type"], category);
        assert_eq!(response["error"]["transport_phase"], "response");
        assert_eq!(response["error"]["transport_detail"], "unexpected_eof");
        assert!(!response.to_string().contains("synthetic-private"));
    }
    for status in [401, 503] {
        let response = transport_error(&EgressError::HttpStatus {
            status,
            body_len: 42,
        });
        assert_eq!(
            response["code"],
            if status == 401 {
                "HTTP_401"
            } else {
                "HTTP_ERROR"
            }
        );
        assert_eq!(response["http_status"], status);
    }
    for failure in [
        EgressError::CrossOriginRedirect {
            permitted: "synthetic-private".into(),
        },
        EgressError::ResponseTooLarge { limit: 42 },
    ] {
        let response = transport_error(&failure);
        assert_eq!(response["code"], "GENERATION_REFUSED");
        assert!(response["error"]["reason_code"].is_string());
        assert!(!response.to_string().contains("synthetic-private"));
    }
    for failure in [
        EgressError::ConfigurationChanged,
        EgressError::ClientSetup("synthetic-private".into()),
    ] {
        let response = transport_error(&failure);
        assert_eq!(response["code"], "NOT_CONFIGURED");
        assert!(!response.to_string().contains("synthetic-private"));
    }
    assert_eq!(
        transport_error(&EgressError::AuthenticationHeader)["error"]["code"],
        "invalid_key"
    );
}

#[test]
fn owned_approval_keeps_the_completion_cap_and_cannot_raise_it() {
    let endpoint = MockLlm::start().unwrap();
    let input = input("draft");
    let approved = || {
        let (plan, _, _) = prepare(&input, &endpoint.base_url()).unwrap();
        prepare_approved(
            &endpoint.base_url(),
            GENERATOR,
            None,
            identifiers(&input),
            E1Purpose::Draft,
            plan.body().clone(),
            true,
        )
        .unwrap()
    };
    for invalid in [0, 8193] {
        assert!(approved().with_completion_limit(invalid).is_err());
    }
    assert!(approved()
        .with_completion_limit(2048)
        .unwrap()
        .with_completion_limit(8192)
        .is_err());
    assert_eq!(endpoint.request_count(), 0);
    approved()
        .with_completion_limit(2048)
        .unwrap()
        .with_completion_limit(1024)
        .unwrap()
        .execute()
        .unwrap();
    assert_eq!(endpoint.request_count(), 1);
    let body: Value = serde_json::from_str(&endpoint.requests()[0].body).unwrap();
    assert_eq!(body["max_completion_tokens"], 1024);
    assert_eq!(
        body["messages"][0]["content"],
        soul_policy::e1::DRAFTING_INSTRUCTION_V2
    );
}
