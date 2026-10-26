#![cfg(feature = "local-validation")]
//! Real loopback transport, real Session, fake response; synthetic data only.
use serde_json::{json, Value};
use soul_api::{ApiServer, DraftLabMode};
use soul_runtime::Runtime;
use soulcore::commands::session::{EndpointConfiguration, EndpointKeyUpdate, Session};
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::sync::mpsc;
use std::thread;
use std::time::{Duration, Instant};

fn call(server: &ApiServer, method: &str, path: &str, value: Value) -> (u16, Value) {
    let address = server.address();
    let body = if method == "GET" {
        String::new()
    } else {
        value.to_string()
    };
    let mut stream = TcpStream::connect(address).unwrap();
    stream
        .set_read_timeout(Some(Duration::from_secs(8)))
        .unwrap();
    write!(stream,"{method} {path} HTTP/1.1\r\nHost: {address}\r\nAuthorization: {}\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n{body}",server.authorization().as_str(),body.len()).unwrap();
    let mut response = String::new();
    stream.read_to_string(&mut response).unwrap();
    let (head, body) = response.split_once("\r\n\r\n").unwrap();
    (
        head.split_whitespace().nth(1).unwrap().parse().unwrap(),
        serde_json::from_str(body).unwrap(),
    )
}
fn config(origin: String) -> EndpointConfiguration {
    EndpointConfiguration {
        url: origin,
        model: "synthetic-test".into(),
        timeout_secs: 10,
        key_update: EndpointKeyUpdate::Clear,
    }
}
struct Gate {
    address: SocketAddr,
    seen: mpsc::Receiver<()>,
    release: mpsc::Sender<()>,
    worker: Option<thread::JoinHandle<()>>,
}
impl Gate {
    fn new() -> Self {
        Self::with_usage(None)
    }

    fn with_usage(usage: Option<Value>) -> Self {
        let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
        let address = listener.local_addr().unwrap();
        let (seen_tx, seen) = mpsc::channel();
        let (release, go) = mpsc::channel();
        let worker = thread::spawn(move || {
            listener.set_nonblocking(true).unwrap();
            let end = Instant::now() + Duration::from_secs(8);
            let mut stream = loop {
                match listener.accept() {
                    Ok((stream, _)) => break stream,
                    Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {
                        assert!(Instant::now() < end, "model request was not dispatched");
                        thread::sleep(Duration::from_millis(5));
                    }
                    Err(error) => panic!("fake listener failed: {error}"),
                }
            };
            stream.set_nonblocking(false).unwrap();
            stream
                .set_read_timeout(Some(Duration::from_secs(8)))
                .unwrap();
            stream
                .set_write_timeout(Some(Duration::from_secs(8)))
                .unwrap();
            let mut bytes = Vec::new();
            loop {
                let mut buf = [0; 4096];
                let n = stream.read(&mut buf).unwrap();
                assert!(n > 0);
                bytes.extend_from_slice(&buf[..n]);
                assert!(bytes.len() < 256 * 1024);
                if let Some(at) = bytes.windows(4).position(|b| b == b"\r\n\r\n") {
                    let head = String::from_utf8_lossy(&bytes[..at]).to_ascii_lowercase();
                    let length: usize = head
                        .lines()
                        .find_map(|l| l.strip_prefix("content-length: "))
                        .unwrap()
                        .parse()
                        .unwrap();
                    if bytes.len() >= at + 4 + length {
                        break;
                    }
                }
            }
            seen_tx.send(()).unwrap();
            go.recv_timeout(Duration::from_secs(8)).unwrap();
            let mut response = json!({"choices":[{"message":{"content":"合成回复"}}]});
            if let Some(usage) = usage {
                response["usage"] = usage;
            }
            let body = response.to_string();
            let _ = write!(stream,"HTTP/1.1 200 OK\r\nContent-Length: {}\r\nContent-Type: application/json\r\nConnection: close\r\n\r\n{body}",body.len());
            listener.set_nonblocking(true).unwrap();
            assert!(
                listener.accept().is_err(),
                "idempotent start sent a second request"
            );
        });
        Self {
            address,
            seen,
            release,
            worker: Some(worker),
        }
    }
}
impl Drop for Gate {
    fn drop(&mut self) {
        let _ = self.release.send(());
        if let Some(worker) = self.worker.take() {
            worker.join().unwrap();
        }
    }
}
fn settled(server: &ApiServer, path: &str) -> Value {
    let end = Instant::now() + Duration::from_secs(8);
    loop {
        let (status, view) = call(server, "GET", path, json!(null));
        assert_eq!(status, 200, "{view}");
        if view["physical_running"] == false {
            return view;
        }
        assert!(Instant::now() < end, "worker did not settle");
        thread::sleep(Duration::from_millis(10));
    }
}

#[test]
fn lab_is_opt_in_and_refuses_existing_roots_and_unknown_authority_fields() {
    let temp = tempfile::tempdir().unwrap();
    let existing = temp.path().join("existing");
    std::fs::create_dir(&existing).unwrap();
    assert!(ApiServer::start_draft_lab_new(
        &existing,
        config("http://127.0.0.1:1".into()),
        DraftLabMode::Fake
    )
    .is_err());
    let default = ApiServer::start(Runtime::new_synthetic(Session::open(
        temp.path().join("default"),
    )))
    .unwrap();
    assert_eq!(
        call(
            &default,
            "POST",
            "/v1/lab/draft/prepare",
            json!({"pasted":"synthetic"})
        )
        .0,
        404
    );
    default.shutdown();
    let lab = ApiServer::start_draft_lab_new(
        &temp.path().join("lab"),
        config("http://127.0.0.1:1".into()),
        DraftLabMode::Fake,
    )
    .unwrap();
    assert_eq!(
        call(&lab, "GET", "/v1/lab/info", json!(null)).1["mode"],
        "fake"
    );
    for extra in ["caller", "role", "approved", "origin", "key"] {
        let mut input = json!({"pasted":"synthetic"});
        input[extra] = json!("forged");
        assert_eq!(call(&lab, "POST", "/v1/lab/draft/prepare", input).0, 400);
    }
    assert_eq!(call(&lab, "POST", "/v1/scoped/draft", json!({})).0, 404);
    lab.shutdown();
}

#[test]
fn ordinary_draft_start_is_idempotent_and_cancellation_waits_for_physical_settlement() {
    let temp = tempfile::tempdir().unwrap();
    let gate = Gate::new();
    let lab = ApiServer::start_draft_lab_new(
        &temp.path().join("lab"),
        config(format!("http://{}", gate.address)),
        DraftLabMode::Fake,
    )
    .unwrap();
    let (status, plan) = call(
        &lab,
        "POST",
        "/v1/lab/draft/prepare",
        json!({"pasted":"合成待回消息","include_original":true}),
    );
    assert_eq!(status, 200, "{plan}");
    let id = "019a2000-0000-7000-8000-000000000001";
    let input = json!({"operation_id":id,"approval":{"preparation_id":plan["preparation_id"],"plan_hash":plan["plan_hash"]}});
    let (status, started) = call(&lab, "POST", "/v1/lab/draft/start", input.clone());
    assert_eq!(status, 200, "{started}");
    gate.seen.recv_timeout(Duration::from_secs(8)).unwrap();
    assert_eq!(
        call(&lab, "POST", "/v1/lab/draft/start", input).1["operation_id"],
        id
    );
    let operation = format!("/v1/lab/draft/operations/{id}");
    let (status, cancelled) = call(&lab, "POST", &format!("{operation}/cancel"), json!({}));
    assert_eq!(status, 200);
    assert_eq!(cancelled["state"], "cancelled");
    assert_eq!(cancelled["physical_running"], true);
    assert_eq!(
        call(
            &lab,
            "POST",
            "/v1/lab/draft/prepare",
            json!({"pasted":"replacement"})
        )
        .0,
        409
    );
    gate.release.send(()).unwrap();
    let view = settled(&lab, &operation);
    assert_eq!(view["result_available"], false);
    assert_eq!(
        call(&lab, "GET", &format!("{operation}/result"), json!(null)).0,
        409
    );
    lab.shutdown();
}

#[test]
fn completed_result_reuses_the_only_runtime_readback() {
    let temp = tempfile::tempdir().unwrap();
    let gate = Gate::new();
    let lab = ApiServer::start_draft_lab_new(
        &temp.path().join("lab"),
        config(format!("http://{}", gate.address)),
        DraftLabMode::Fake,
    )
    .unwrap();
    let (_, plan) = call(
        &lab,
        "POST",
        "/v1/lab/draft/prepare",
        json!({"pasted":"合成待回消息","include_original":true}),
    );
    let id = "019a2000-0000-7000-8000-000000000002";
    assert_eq!(call(&lab,"POST","/v1/lab/draft/start",json!({"operation_id":id,"approval":{"preparation_id":plan["preparation_id"],"plan_hash":plan["plan_hash"]}})).0,200);
    gate.seen.recv_timeout(Duration::from_secs(8)).unwrap();
    gate.release.send(()).unwrap();
    let operation = format!("/v1/lab/draft/operations/{id}");
    assert_eq!(settled(&lab, &operation)["state"], "completed");
    let (status, result) = call(&lab, "GET", &format!("{operation}/result"), json!(null));
    assert_eq!(status, 200, "{result}");
    assert_eq!(result["draft"]["text"], "合成回复");
    assert_eq!(result["draft"]["source"], "user_endpoint");
    assert!(result["usage"].is_null() && result["cost"].is_null());
    assert_eq!(
        call(&lab, "POST", "/v1/lab/draft/discard", json!({})).0,
        200
    );
    assert_eq!(
        call(&lab, "GET", &format!("{operation}/result"), json!(null)).0,
        409
    );
    lab.shutdown();
}

#[test]
fn endpoint_usage_survives_the_session_result_slot_without_changing_draft_json() {
    let temp = tempfile::tempdir().unwrap();
    let gate = Gate::with_usage(Some(json!({"prompt_tokens":4500,"completion_tokens":20,
        "prompt_tokens_details":{"cached_tokens":4200},"total_tokens":4520})));
    let lab = ApiServer::start_draft_lab_new(
        &temp.path().join("lab"),
        config(format!("http://{}", gate.address)),
        DraftLabMode::Fake,
    )
    .unwrap();
    let (status, plan) = call(
        &lab,
        "POST",
        "/v1/lab/draft/prepare",
        json!({"pasted":"合成计量测试","include_original":true}),
    );
    assert_eq!(status, 200, "{plan}");
    let id = "019a2000-0000-7000-8000-000000000003";
    assert_eq!(
        call(
            &lab,
            "POST",
            "/v1/lab/draft/start",
            json!({"operation_id":id,
        "approval":{"preparation_id":plan["preparation_id"],"plan_hash":plan["plan_hash"]}})
        )
        .0,
        200
    );
    gate.seen.recv_timeout(Duration::from_secs(8)).unwrap();
    gate.release.send(()).unwrap();
    let operation = format!("/v1/lab/draft/operations/{id}");
    assert_eq!(settled(&lab, &operation)["state"], "completed");
    let (status, result) = call(&lab, "GET", &format!("{operation}/result"), json!(null));
    assert_eq!(status, 200, "{result}");
    assert_eq!(
        result["usage"],
        json!({"prompt_tokens":4500,"completion_tokens":20,"cached_tokens":4200})
    );
    assert!(result["draft"].get("usage").is_none());
    assert!(result["cost"].is_null());
    // Re-read the same sole result slot; no new request or counter accumulation.
    assert_eq!(
        call(&lab, "GET", &format!("{operation}/result"), json!(null)).1["usage"],
        result["usage"]
    );
    assert_eq!(
        call(&lab, "POST", "/v1/lab/draft/discard", json!({})).0,
        200
    );
    assert_eq!(
        call(&lab, "GET", &format!("{operation}/result"), json!(null)).0,
        409
    );
    lab.shutdown();
}

#[test]
fn author_review_purpose_is_narrow_and_requires_both_per_item_confirmations() {
    let temp = tempfile::tempdir().unwrap();
    let review = ApiServer::start_author_review_new(
        &temp.path().join("review"),
        config("http://127.0.0.1:1".into()),
        DraftLabMode::Fake,
    )
    .unwrap();
    let (status, info) = call(&review, "GET", "/v1/review/info", json!(null));
    assert_eq!(status, 200);
    assert_eq!(info["purpose"], "author_review");
    assert_eq!(info["synthetic_only"], false);
    assert_eq!(
        info["source_binding"],
        "offline_snapshot_rechecked_by_local_host"
    );
    for path in [
        "/v1/lab/info",
        "/v1/status",
        "/v1/people",
        "/v1/lab/library/sources",
    ] {
        assert_eq!(call(&review, "GET", path, json!(null)).0, 404);
    }
    for (original, identifiers) in [(false, false), (false, true), (true, false)] {
        assert_eq!(
            call(
                &review,
                "POST",
                "/v1/review/draft/prepare",
                json!({"pasted":"synthetic",
            "third_party_original_confirmed":original,"identifiers_reviewed":identifiers})
            )
            .0,
            409
        );
    }
    for extra in ["caller", "source_path", "origin", "key", "include_original"] {
        let mut request = json!({"pasted":"synthetic","third_party_original_confirmed":true,"identifiers_reviewed":true});
        request[extra] = json!("forged");
        assert_eq!(
            call(&review, "POST", "/v1/review/draft/prepare", request).0,
            400
        );
    }
    let lab = ApiServer::start_draft_lab_new(
        &temp.path().join("lab"),
        config("http://127.0.0.1:1".into()),
        DraftLabMode::Fake,
    )
    .unwrap();
    assert_eq!(call(&lab, "GET", "/v1/review/info", json!(null)).0, 404);
    let default = ApiServer::start(Runtime::new_synthetic(Session::open(
        temp.path().join("default"),
    )))
    .unwrap();
    assert_eq!(call(&default, "GET", "/v1/review/info", json!(null)).0, 404);
    review.shutdown();
    lab.shutdown();
    default.shutdown();
}

#[test]
fn author_review_hidden_identifiers_replace_the_preparation_and_are_not_persisted() {
    let temp = tempfile::tempdir().unwrap();
    let root = temp.path().join("review");
    let review = ApiServer::start_author_review_new(
        &root,
        config("http://127.0.0.1:1".into()),
        DraftLabMode::Fake,
    )
    .unwrap();
    let input = |names: Value, accounts: Value| {
        json!({"pasted":"李雷找小王，联系人privatealias。",
        "names_to_hide":names,"accounts_to_hide":accounts,
        "third_party_original_confirmed":true,"identifiers_reviewed":true})
    };
    let (status, first) = call(
        &review,
        "POST",
        "/v1/review/draft/prepare",
        input(json!([" 李雷 "]), json!([" privatealias "])),
    );
    assert_eq!(status, 200, "{first}");
    let preview = first["body_preview"].as_str().unwrap();
    assert!(
        !preview.contains("李雷") && !preview.contains("privatealias") && preview.contains("小王")
    );
    assert_eq!(first["carries_exempted_original"], true);
    let (status, second) = call(
        &review,
        "POST",
        "/v1/review/draft/prepare",
        input(json!(["小王"]), json!([])),
    );
    assert_eq!(status, 200, "{second}");
    let preview = second["body_preview"].as_str().unwrap();
    assert!(
        preview.contains("李雷") && preview.contains("privatealias") && !preview.contains("小王")
    );
    assert_ne!(first["preparation_id"], second["preparation_id"]);
    assert_eq!(
        call(
            &review,
            "POST",
            "/v1/review/draft/start",
            json!({
        "operation_id":"019a2000-0000-7000-8000-000000000010",
        "approval":{"preparation_id":first["preparation_id"],"plan_hash":first["plan_hash"]}})
        )
        .0,
        409
    );
    assert_eq!(
        call(&review, "POST", "/v1/review/draft/discard", json!({})).0,
        200
    );
    review.shutdown();
    drop(review);
    let mut reopened = Session::open(&root);
    let plan = reopened
        .prepare_draft("李雷 小王 privatealias", Some(true))
        .unwrap();
    assert!(
        plan.body_preview.contains("李雷")
            && plan.body_preview.contains("小王")
            && plan.body_preview.contains("privatealias")
    );
}

#[test]
fn author_review_intent_is_redacted_in_the_approved_material_and_replacement_revokes_old_approval()
{
    let temp = tempfile::tempdir().unwrap();
    let review = ApiServer::start_author_review_new(
        &temp.path().join("review"),
        config("http://127.0.0.1:1".into()),
        DraftLabMode::Fake,
    )
    .unwrap();
    let input = |intent: Value| {
        json!({"pasted":"合成邀约：周五一起吗？",
        "names_to_hide":["李雷"],"accounts_to_hide":["privatealias"],
        "intent":intent,"third_party_original_confirmed":true,"identifiers_reviewed":true})
    };
    let (status, declined) = call(
        &review,
        "POST",
        "/v1/review/draft/prepare",
        input(json!({"kind":"decline","note":"李雷说周五去，我已有安排，联系privatealias"})),
    );
    assert_eq!(status, 200, "{declined}");
    let preview = declined["body_preview"].as_str().unwrap();
    assert!(preview.contains("kind: decline") && preview.contains("我已有安排"));
    assert!(!preview.contains("李雷") && !preview.contains("privatealias"));
    let (status, accepted) = call(
        &review,
        "POST",
        "/v1/review/draft/prepare",
        input(json!({"kind":"accept","note":"周五可以"})),
    );
    assert_eq!(status, 200, "{accepted}");
    assert!(accepted["body_preview"]
        .as_str()
        .unwrap()
        .contains("kind: accept"));
    assert_ne!(accepted["preparation_id"], declined["preparation_id"]);
    assert_eq!(
        call(
            &review,
            "POST",
            "/v1/review/draft/start",
            json!({
        "operation_id":"019a2000-0000-7000-8000-000000000012",
        "approval":{"preparation_id":declined["preparation_id"],"plan_hash":declined["plan_hash"]}})
        )
        .0,
        409
    );
    for kind in ["defer", "custom"] {
        let (status, plan) = call(
            &review,
            "POST",
            "/v1/review/draft/prepare",
            input(json!({"kind":kind,"note":"只讨论周五安排"})),
        );
        assert_eq!(status, 200, "{plan}");
        assert!(plan["body_preview"]
            .as_str()
            .unwrap()
            .contains(&format!("kind: {kind}")));
    }
    let mut omitted = input(Value::Null);
    omitted.as_object_mut().unwrap().remove("intent");
    let (status, default) = call(&review, "POST", "/v1/review/draft/prepare", omitted);
    assert_eq!(status, 200, "{default}");
    assert!(default["body_preview"]
        .as_str()
        .unwrap()
        .contains("kind: answer_only"));
    review.shutdown();
}

#[test]
fn author_review_reuses_existing_strict_intent_validation_before_session_mutation() {
    let temp = tempfile::tempdir().unwrap();
    let review = ApiServer::start_author_review_new(
        &temp.path().join("review"),
        config("http://127.0.0.1:1".into()),
        DraftLabMode::Fake,
    )
    .unwrap();
    for intent in [
        json!({"kind":"invented","note":""}),
        json!({"kind":"custom","note":"  "}),
        json!({"kind":"decline","note":"好".repeat(61)}),
        json!({"kind":"answer_only","note":4}),
        json!({"kind":"decline","note":"保留原边界","caller":"forged"}),
        json!("decline"),
    ] {
        assert_eq!(
            call(
                &review,
                "POST",
                "/v1/review/draft/prepare",
                json!({"pasted":"synthetic",
            "intent":intent,"third_party_original_confirmed":true,"identifiers_reviewed":true})
            )
            .0,
            400
        );
    }
    // The existing constructor counts trimmed Unicode scalar values, not bytes.
    let (status, plan) = call(
        &review,
        "POST",
        "/v1/review/draft/prepare",
        json!({"pasted":"synthetic",
        "intent":{"kind":"custom","note":format!(" {} ","好".repeat(60))},
        "third_party_original_confirmed":true,"identifiers_reviewed":true}),
    );
    assert_eq!(status, 200, "{plan}");
    review.shutdown();
}

#[test]
fn author_review_uses_owned_worker_once_and_keeps_cancelled_result_unavailable_until_settlement() {
    let temp = tempfile::tempdir().unwrap();
    let gate = Gate::new();
    let review = ApiServer::start_author_review_new(
        &temp.path().join("review"),
        config(format!("http://{}", gate.address)),
        DraftLabMode::Fake,
    )
    .unwrap();
    let (status, plan) = call(
        &review,
        "POST",
        "/v1/review/draft/prepare",
        json!({"pasted":"合成本条明确核对后的待回材料",
        "third_party_original_confirmed":true,"identifiers_reviewed":true}),
    );
    assert_eq!(status, 200, "{plan}");
    let id = "019a2000-0000-7000-8000-000000000011";
    let request = json!({"operation_id":id,"approval":{"preparation_id":plan["preparation_id"],"plan_hash":plan["plan_hash"]}});
    assert_eq!(
        call(&review, "POST", "/v1/review/draft/start", request.clone()).0,
        200
    );
    gate.seen.recv_timeout(Duration::from_secs(8)).unwrap();
    assert_eq!(
        call(&review, "POST", "/v1/review/draft/start", request).1["operation_id"],
        id
    );
    let operation = format!("/v1/review/draft/operations/{id}");
    let (status, cancelled) = call(&review, "POST", &format!("{operation}/cancel"), json!({}));
    assert_eq!(status, 200);
    assert_eq!(cancelled["physical_running"], true);
    gate.release.send(()).unwrap();
    assert_eq!(settled(&review, &operation)["result_available"], false);
    assert_eq!(
        call(&review, "GET", &format!("{operation}/result"), json!(null)).0,
        409
    );
    review.shutdown();
}

#[test]
fn imported_selection_search_and_explicit_memory_use_the_shared_core() {
    let temp = tempfile::tempdir().unwrap();
    let lab = ApiServer::start_draft_lab_new(
        &temp.path().join("lab"),
        config("http://127.0.0.1:1".into()),
        DraftLabMode::Fake,
    )
    .unwrap();
    assert_eq!(
        call(
            &lab,
            "POST",
            "/v1/lab/profile/voice",
            json!({"field":"register","option":"plain"})
        )
        .0,
        200
    );
    let text = concat!(
        "{\"type\":\"header\",\"format\":\"soul-import-v1\",\"version\":1,\"exported_at\":\"2026-10-20T00:00:00Z\"}\n",
        "{\"type\":\"message\",\"id\":\"a\",\"occurred_at\":\"2026-10-19T01:00:00Z\",\"sender_scope\":\"self\",\"conversation_id\":\"direct\",\"sender_id\":\"synthetic-owner\",\"text\":\"synthetic needle owner\"}\n",
        "{\"type\":\"message\",\"id\":\"b\",\"occurred_at\":\"2026-10-19T02:00:00Z\",\"sender_scope\":\"third_party\",\"conversation_id\":\"direct\",\"sender_id\":\"synthetic-peer\",\"text\":\"synthetic needle peer early\"}\n",
        "{\"type\":\"message\",\"id\":\"c\",\"occurred_at\":\"2026-10-20T02:00:00Z\",\"sender_scope\":\"third_party\",\"conversation_id\":\"direct\",\"sender_id\":\"synthetic-peer\",\"text\":\"synthetic needle target\"}\n"
    );
    let (status, prepared) = call(
        &lab,
        "POST",
        "/v1/lab/imports/prepare",
        json!({"text":text,"source":"soul-import-v1","namespace_id":null,"legacy_choice":"reject"}),
    );
    assert_eq!(status, 200, "{prepared}");
    let operation = prepared["operation"]["operation_id"].as_str().unwrap();
    let (status, receipt) = call(
        &lab,
        "POST",
        &format!("/v1/imports/{operation}/confirm"),
        json!({"preview_id":prepared["operation"]["preview_id"]}),
    );
    assert_eq!(status, 200, "{receipt}");
    let (status, items) = call(&lab, "POST", "/v1/lab/library/items", json!({"limit":50}));
    assert_eq!(status, 200, "{items}");
    let rows = items["items"].as_array().unwrap();
    assert_eq!(rows.len(), 3);
    let target = rows
        .iter()
        .find(|r| r["occurred_at"] == "2026-10-20T02:00:00Z")
        .unwrap();
    let (status, search) = call(
        &lab,
        "POST",
        "/v1/lab/library/search",
        json!({"text":"needle","contact_id":target["sender_contact_id"],"since":"2026-10-20T00:00:00Z","until":"2026-10-20T23:59:59Z","limit":50}),
    );
    assert_eq!(status, 200, "{search}");
    assert_eq!(search["hits"].as_array().unwrap().len(), 1);
    assert_eq!(search["hits"][0]["item"]["event_id"], target["event_id"]);
    let (status, selection) = call(
        &lab,
        "POST",
        "/v1/lab/draft/selection",
        json!({"conversation":{"namespace_id":target["namespace_id"],"conversation_ref":target["conversation_ref"]},"target_event_id":target["event_id"],"preceding":2}),
    );
    assert_eq!(status, 200, "{selection}");
    assert_eq!(selection["message_count"], 3);
    assert_eq!(
        call(
            &lab,
            "POST",
            "/v1/lab/draft/conversation/local",
            json!({"selection_id":selection["selection_id"]})
        )
        .0,
        200
    );
    let (status, memory) = call(
        &lab,
        "POST",
        "/v1/lab/memories",
        json!({"memory_type":"episodic","title":"Synthetic local memory","summary":"I prefer the synthetic morning schedule."}),
    );
    assert_eq!(status, 200, "{memory}");
    let (status, context) = call(
        &lab,
        "POST",
        "/v1/lab/memory/context",
        json!({"candidate_ids":[memory["memory_id"]],"query":null,"memory_type":null,"time_specific":false}),
    );
    assert_eq!(status, 200, "{context}");
    assert!(context["context_id"].is_string(), "{context}");
    let (status, plan) = call(
        &lab,
        "POST",
        "/v1/lab/draft/memory/prepare",
        json!({"pasted":"Synthetic scheduling reply","context_id":context["context_id"],"owner_memory_ids":[memory["memory_id"]],"include_original":true}),
    );
    assert_eq!(status, 200, "{plan}");
    assert!(
        plan["prepared"]["plan"]["preparation_id"].is_string(),
        "{plan}"
    );
    assert_eq!(
        call(&lab, "POST", "/v1/lab/draft/discard", json!({})).0,
        200
    );
    lab.shutdown();
}
