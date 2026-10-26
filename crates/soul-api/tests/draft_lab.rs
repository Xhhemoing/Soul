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
            let body = r#"{"choices":[{"message":{"content":"合成回复"}}]}"#;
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
