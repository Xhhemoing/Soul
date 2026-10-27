//! Structured local production-path scenario; all material and endpoints are synthetic.
use soul_runtime::{Caller, Runtime, RuntimeContext};
use soul_store_api::import::{ImportSourceKind, LegacyImportChoice};
use soul_testkit::{fixtures, MockLlm};
use soulcore::commands::memory::{ForgetConfirmation, NewMemory};
use soulcore::commands::session::*;
use std::time::{Duration, Instant};
use uuid::Uuid;

fn ctx() -> RuntimeContext {
    RuntimeContext::new(Caller::desktop("main"), None)
}
fn fixture() -> (tempfile::TempDir, Runtime) {
    let directory = tempfile::tempdir().unwrap();
    let runtime = Runtime::new(Session::open(directory.path()));
    let imported = runtime
        .prepare_import(
            &ctx(),
            ImportPrepareRequest {
                text: fixtures::read_text("synthetic-qq/expected.jsonl").unwrap(),
                source: ImportSourceKind::SoulImportV1,
                namespace_id: None,
                legacy_choice: LegacyImportChoice::Reject,
            },
        )
        .unwrap();
    runtime
        .confirm_import(
            &ctx(),
            &imported.operation.operation_id.to_string(),
            &imported.operation.preview_id.to_string(),
        )
        .unwrap();
    println!("{{\"stage\":\"import\",\"status\":\"committed\",\"synthetic\":true}}");
    (directory, runtime)
}
fn selected(runtime: &Runtime) -> ConversationSegmentView {
    let key = runtime
        .list_conversations(&ConversationsRequest::default())
        .unwrap()
        .conversations[0]
        .conversation
        .clone();
    let timeline = runtime
        .conversation_timeline(&ConversationTimelineRequest {
            conversation: key.clone(),
            after_event_id: None,
            limit: None,
        })
        .unwrap();
    let target = timeline
        .messages
        .iter()
        .find(|m| format!("{:?}", m.direction) == "Incoming")
        .unwrap()
        .event_id;
    runtime
        .select_conversation_segment(
            &ctx(),
            &ConversationSegmentRequest {
                conversation: key,
                target_event_id: target,
                preceding: Some(1),
            },
        )
        .unwrap()
}
fn settled(runtime: &Runtime, id: Uuid) -> DraftOperationView {
    let until = Instant::now() + Duration::from_secs(10);
    loop {
        let view = runtime.draft_operation(&ctx(), id).unwrap();
        if !view.physical_running {
            return view;
        }
        assert!(Instant::now() < until, "worker did not settle");
        std::thread::sleep(Duration::from_millis(5));
    }
}

#[test]
fn local_workbench_import_browse_search_select_approve_and_read_after_client_leaves() {
    let (directory, runtime) = fixture();
    let sources = runtime.library_sources().unwrap();
    assert_eq!(sources.sources[0].message_count, 7);
    drop(runtime);
    let runtime = Runtime::new(Session::open(directory.path()));
    let input = fixtures::read_text("synthetic-qq/expected.jsonl").unwrap();
    let repeated = runtime
        .prepare_import(
            &ctx(),
            ImportPrepareRequest {
                text: input.clone(),
                source: ImportSourceKind::SoulImportV1,
                namespace_id: Some(sources.sources[0].namespace_id),
                legacy_choice: LegacyImportChoice::Reject,
            },
        )
        .unwrap();
    runtime
        .confirm_import(
            &ctx(),
            &repeated.operation.operation_id.to_string(),
            &repeated.operation.preview_id.to_string(),
        )
        .unwrap();
    assert_eq!(repeated.operation.preview.duplicates, 7);
    assert!(runtime
        .prepare_import(
            &ctx(),
            ImportPrepareRequest {
                text: input.replace("明天下午三点见", "同ID不同合成正文"),
                source: ImportSourceKind::SoulImportV1,
                namespace_id: Some(sources.sources[0].namespace_id),
                legacy_choice: LegacyImportChoice::Reject
            }
        )
        .is_err());
    println!("{{\"stage\":\"reopen-repeat-conflict\",\"status\":\"verified\",\"duplicates\":7}}");
    let items = runtime
        .library_items(&LibraryItemsRequest::default())
        .unwrap();
    assert_eq!(items.items.len(), 7);
    let detail = runtime
        .library_item(&LibraryItemRequest {
            namespace_id: items.items[0].namespace_id,
            event_id: items.items[0].event_id,
        })
        .unwrap();
    let found = runtime
        .search_library(&LibrarySearchRequest {
            text: detail.body.unwrap(),
            ..Default::default()
        })
        .unwrap();
    assert!(!found.hits.is_empty());
    println!("{{\"stage\":\"browse-search\",\"status\":\"verified\",\"items\":7}}");
    let endpoint = MockLlm::start().unwrap();
    endpoint.set_reply("Synthetic local draft result.");
    runtime
        .held_session()
        .set_user_endpoint(&endpoint.base_url())
        .unwrap();
    let selection = selected(&runtime);
    println!("{{\"stage\":\"explicit-selection\",\"status\":\"verified\"}}");
    let plan = runtime
        .prepare_conversation_draft(
            &ctx(),
            &ConversationDraftRequest {
                selection_id: selection.selection_id,
                include_original: true,
                intent: None,
            },
        )
        .unwrap();
    assert_eq!(plan.origin.as_deref(), Some(endpoint.base_url().as_str()));
    let id = Uuid::now_v7();
    let request = DraftStartRequest {
        operation_id: id,
        approval: plan.approval(),
    };
    // Drop the transport-facing receipt immediately; the worker still owns settlement.
    drop(runtime.start_draft(&ctx(), &request).unwrap());
    let view = settled(&runtime, id);
    assert_eq!(view.state, "completed");
    assert!(view.result_available);
    let result = runtime.draft_operation_result(&ctx(), id).unwrap();
    assert!(!result.text.is_empty());
    assert_eq!(
        runtime.start_draft(&ctx(), &request).unwrap().operation_id,
        id
    );
    assert_eq!(endpoint.request_count(), 1);
    println!("{{\"stage\":\"approve-readback-after-receipt-loss\",\"status\":\"completed\",\"fake_requests\":1}}");
    assert!(runtime
        .draft_operation(&RuntimeContext::new(Caller::http(), None), id)
        .is_err());
    runtime.discard_draft(&ctx()).unwrap();
    assert!(
        !runtime
            .draft_operation(&ctx(), id)
            .unwrap()
            .result_available
    );
    assert!(runtime.draft_operation_result(&ctx(), id).is_err());
    let next = runtime
        .prepare_draft(&ctx(), "synthetic new preparation", None, None)
        .unwrap();
    runtime.cancel_draft_operation(&ctx(), id).unwrap();
    let next_id = Uuid::now_v7();
    runtime
        .start_draft(
            &ctx(),
            &DraftStartRequest {
                operation_id: next_id,
                approval: next.approval(),
            },
        )
        .unwrap();
    assert_eq!(settled(&runtime, next_id).state, "completed");
}

#[test]
fn a_foreign_preparation_cannot_destroy_the_selected_source_and_old_approval_is_rejected() {
    let (_directory, runtime) = fixture();
    let endpoint = MockLlm::start().unwrap();
    runtime
        .held_session()
        .set_user_endpoint(&endpoint.base_url())
        .unwrap();
    let selection = selected(&runtime);
    let request = ConversationDraftRequest {
        selection_id: selection.selection_id,
        include_original: false,
        intent: None,
    };
    let first = runtime
        .prepare_conversation_draft(&ctx(), &request)
        .unwrap();
    let other = RuntimeContext::new(Caller::http(), None);
    assert!(runtime
        .prepare_draft(&other, "foreign", None, None)
        .is_err());
    assert_eq!(
        runtime
            .draft_scoped_reply(
                &other,
                "foreign",
                &selection.contact_id.to_string(),
                PreferenceOccasion::Personal
            )
            .unwrap_err()
            .reason_code,
        "RUNTIME_CALLER_MISMATCH"
    );
    let second = runtime
        .prepare_conversation_draft(&ctx(), &request)
        .unwrap();
    assert!(runtime
        .start_draft(
            &ctx(),
            &DraftStartRequest {
                operation_id: Uuid::now_v7(),
                approval: first.approval()
            }
        )
        .is_err());
    runtime.discard_draft(&ctx()).unwrap();
    assert!(runtime
        .start_draft(
            &ctx(),
            &DraftStartRequest {
                operation_id: Uuid::now_v7(),
                approval: second.approval()
            }
        )
        .is_err());
    assert_eq!(endpoint.request_count(), 0);
    println!("{{\"stage\":\"old-approval-foreign-owner-cancel\",\"status\":\"refused-without-dispatch\",\"fake_requests\":0}}");
}

struct HeldEndpoint {
    url: String,
    received: std::sync::mpsc::Receiver<()>,
    release: std::sync::mpsc::Sender<()>,
    worker: Option<std::thread::JoinHandle<()>>,
}
impl HeldEndpoint {
    fn start() -> Self {
        Self::with_status(200)
    }
    fn with_status(status: u16) -> Self {
        use std::io::{Read, Write};
        let listener = std::net::TcpListener::bind(("127.0.0.1", 0)).unwrap();
        listener.set_nonblocking(true).unwrap();
        let url = format!("http://{}", listener.local_addr().unwrap());
        let (seen, received) = std::sync::mpsc::channel();
        let (release, go) = std::sync::mpsc::channel();
        let worker = std::thread::spawn(move || {
            let deadline = Instant::now() + Duration::from_secs(8);
            let mut stream = loop {
                match listener.accept() {
                    Ok((stream, _)) => break stream,
                    Err(e) if e.kind() == std::io::ErrorKind::WouldBlock => {
                        if Instant::now() > deadline || go.try_recv().is_ok() {
                            return;
                        }
                        std::thread::sleep(Duration::from_millis(2));
                    }
                    Err(e) => panic!("{e}"),
                }
            };
            stream.set_nonblocking(false).unwrap();
            stream
                .set_read_timeout(Some(Duration::from_secs(3)))
                .unwrap();
            stream
                .set_write_timeout(Some(Duration::from_secs(3)))
                .unwrap();
            let mut bytes = Vec::new();
            loop {
                let mut buf = [0u8; 4096];
                let count = stream.read(&mut buf).unwrap();
                assert!(count > 0);
                bytes.extend_from_slice(&buf[..count]);
                if let Some(at) = bytes.windows(4).position(|p| p == b"\r\n\r\n") {
                    let head = String::from_utf8_lossy(&bytes[..at]).to_ascii_lowercase();
                    let length: usize = head
                        .lines()
                        .find_map(|s| s.strip_prefix("content-length: "))
                        .unwrap()
                        .parse()
                        .unwrap();
                    if bytes.len() >= at + 4 + length {
                        break;
                    }
                }
            }
            let _ = seen.send(());
            let _ = go.recv_timeout(Duration::from_secs(8));
            let body =
                serde_json::json!({"choices":[{"message":{"content":"Synthetic held reply."}}]})
                    .to_string();
            let response=format!("HTTP/1.1 {status} Synthetic\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",body.len());
            let _ = stream.write_all(response.as_bytes());
        });
        Self {
            url,
            received,
            release,
            worker: Some(worker),
        }
    }
    fn received(&self) {
        self.received.recv_timeout(Duration::from_secs(5)).unwrap();
    }
    fn respond(&self) {
        let _ = self.release.send(());
    }
}
impl Drop for HeldEndpoint {
    fn drop(&mut self) {
        self.respond();
        if let Some(worker) = self.worker.take() {
            worker.join().unwrap();
        }
    }
}

fn check_withdrawn_401(withdrawal: &str) {
    let (_directory, runtime) = fixture();
    let endpoint = HeldEndpoint::with_status(401);
    runtime
        .held_session()
        .set_user_endpoint(&endpoint.url)
        .unwrap();
    let selection = selected(&runtime);
    let plan = runtime
        .prepare_conversation_draft(
            &ctx(),
            &ConversationDraftRequest {
                selection_id: selection.selection_id,
                include_original: false,
                intent: None,
            },
        )
        .unwrap();
    let id = Uuid::now_v7();
    runtime
        .start_draft(
            &ctx(),
            &DraftStartRequest {
                operation_id: id,
                approval: plan.approval(),
            },
        )
        .unwrap();
    endpoint.received();
    match withdrawal {
        "cancel" => {
            runtime.cancel_draft_operation(&ctx(), id).unwrap();
        }
        "discard" => {
            runtime.discard_draft(&ctx()).unwrap();
        }
        "invalidate" => {
            runtime
                .held_session()
                .set_user_endpoint("http://127.0.0.1:9")
                .unwrap();
        }
        _ => unreachable!(),
    }
    let expected = if withdrawal == "invalidate" {
        "invalidated"
    } else {
        "cancelled"
    };
    assert_eq!(runtime.draft_operation(&ctx(), id).unwrap().state, expected);
    endpoint.respond();
    let view = settled(&runtime, id);
    assert_eq!(view.state, expected);
    assert!(!view.result_available);
    let error = runtime.draft_operation_result(&ctx(), id).unwrap_err();
    assert_eq!(error.explanation, "the endpoint answered 401");
    assert!(!error.explanation.contains("Synthetic held reply"));
    let foreign = RuntimeContext::new(Caller::http(), None);
    assert_eq!(
        runtime
            .draft_operation_result(&foreign, id)
            .unwrap_err()
            .reason_code,
        "RUNTIME_CALLER_MISMATCH"
    );
    runtime.discard_draft(&ctx()).unwrap();
    assert_eq!(
        runtime
            .draft_operation_result(&ctx(), id)
            .unwrap_err()
            .explanation,
        "the endpoint answered 401"
    );
}

#[test]
fn withdrawn_401_after_cancel_is_still_observable_without_a_draft() {
    check_withdrawn_401("cancel");
}
#[test]
fn withdrawn_401_after_discard_is_still_observable_without_a_draft() {
    check_withdrawn_401("discard");
}
#[test]
fn withdrawn_401_after_invalidation_is_still_observable_without_a_draft() {
    check_withdrawn_401("invalidate");
}

#[test]
fn local_wait_timeout_and_disconnect_leave_a_readable_operation_while_cancel_discards_late_body() {
    let (_directory, runtime) = fixture();
    let endpoint = HeldEndpoint::start();
    runtime
        .held_session()
        .set_user_endpoint(&endpoint.url)
        .unwrap();
    let selection = selected(&runtime);
    let plan = runtime
        .prepare_conversation_draft(
            &ctx(),
            &ConversationDraftRequest {
                selection_id: selection.selection_id,
                include_original: false,
                intent: None,
            },
        )
        .unwrap();
    let id = Uuid::now_v7();
    let client = runtime.clone();
    client
        .start_draft(
            &ctx(),
            &DraftStartRequest {
                operation_id: id,
                approval: plan.approval(),
            },
        )
        .unwrap();
    endpoint.received();
    // A caller's own bounded wait expires; the source worker is deliberately held.
    let wait_until = Instant::now() + Duration::from_millis(20);
    while Instant::now() < wait_until {
        assert!(client.draft_operation(&ctx(), id).unwrap().physical_running);
        std::thread::sleep(Duration::from_millis(2));
    }
    assert!(client.draft_operation_result(&ctx(), id).is_err());
    drop(client);
    assert_eq!(
        runtime.draft_operation(&ctx(), id).unwrap().state,
        "running"
    );
    endpoint.respond();
    assert_eq!(settled(&runtime, id).state, "completed");
    assert!(runtime.draft_operation_result(&ctx(), id).is_ok());
    runtime.discard_draft(&ctx()).unwrap();
    println!("{{\"stage\":\"caller-wait-timeout-disconnect-readback\",\"status\":\"completed-after-wait\"}}");

    let held = HeldEndpoint::start();
    runtime.held_session().set_user_endpoint(&held.url).unwrap();
    let selection = selected(&runtime);
    let plan = runtime
        .prepare_conversation_draft(
            &ctx(),
            &ConversationDraftRequest {
                selection_id: selection.selection_id,
                include_original: false,
                intent: None,
            },
        )
        .unwrap();
    let id = Uuid::now_v7();
    runtime
        .start_draft(
            &ctx(),
            &DraftStartRequest {
                operation_id: id,
                approval: plan.approval(),
            },
        )
        .unwrap();
    held.received();
    let cancelled = runtime.cancel_draft_operation(&ctx(), id).unwrap();
    assert_eq!(cancelled.state, "cancelled");
    assert!(cancelled.physical_running);
    assert!(!cancelled.result_available);
    assert!(runtime.prepare_draft(&ctx(), "next", None, None).is_err());
    held.respond();
    let settled = settled(&runtime, id);
    assert_eq!(settled.state, "cancelled");
    assert!(!settled.result_available);
    assert!(runtime.draft_operation_result(&ctx(), id).is_err());
    assert!(runtime
        .prepare_draft(
            &RuntimeContext::new(Caller::http(), None),
            "next",
            None,
            None
        )
        .is_ok());
    println!("{{\"stage\":\"in-flight-cancel\",\"status\":\"settled-without-body\"}}");
}

#[test]
fn endpoint_timeout_reports_failure_without_claiming_a_result() {
    let (_directory, runtime) = fixture();
    let endpoint = HeldEndpoint::start();
    runtime
        .held_session()
        .configure_user_endpoint(EndpointConfiguration {
            url: endpoint.url.clone(),
            model: "synthetic-timeout-model".into(),
            timeout_secs: 1,
            key_update: EndpointKeyUpdate::Clear,
        })
        .unwrap();
    let selection = selected(&runtime);
    let plan = runtime
        .prepare_conversation_draft(
            &ctx(),
            &ConversationDraftRequest {
                selection_id: selection.selection_id,
                include_original: false,
                intent: None,
            },
        )
        .unwrap();
    let id = Uuid::now_v7();
    runtime
        .start_draft(
            &ctx(),
            &DraftStartRequest {
                operation_id: id,
                approval: plan.approval(),
            },
        )
        .unwrap();
    endpoint.received();
    let view = settled(&runtime, id);
    assert_eq!(view.state, "failed");
    assert!(!view.result_available);
    assert!(view.reason_code.is_some());
    let refusal = runtime.draft_operation_result(&ctx(), id).unwrap_err();
    assert_eq!(Some(refusal.reason_code), view.reason_code);
    endpoint.respond();
    println!("{{\"stage\":\"endpoint-timeout\",\"status\":\"failed-without-body\"}}");
}

#[test]
fn synchronous_generation_preserves_the_original_core_refusal() {
    let (_directory, runtime) = fixture();
    let endpoint = MockLlm::start().unwrap();
    endpoint.set_redirect("http://127.0.0.1:9");
    let baseline_dir = tempfile::tempdir().unwrap();
    let mut baseline = Session::open(baseline_dir.path());
    baseline.set_user_endpoint(&endpoint.base_url()).unwrap();
    let plan = baseline.prepare_draft("synthetic refusal", None).unwrap();
    let expected = baseline.generate_draft(&plan.approval()).unwrap_err();
    runtime
        .held_session()
        .set_user_endpoint(&endpoint.base_url())
        .unwrap();
    let plan = runtime
        .prepare_draft(&ctx(), "synthetic refusal", None, None)
        .unwrap();
    let observed = runtime
        .generate_draft(&ctx(), &plan.approval())
        .unwrap_err();
    assert_eq!(observed, expected);
}

#[test]
fn completed_plaintext_slot_is_cleared_synchronously_by_session_source_mutation() {
    let (_directory, runtime) = fixture();
    let endpoint = MockLlm::start().unwrap();
    endpoint.set_reply("Synthetic retained body.");
    runtime
        .held_session()
        .set_user_endpoint(&endpoint.base_url())
        .unwrap();
    let selection = selected(&runtime);
    let plan = runtime
        .prepare_conversation_draft(
            &ctx(),
            &ConversationDraftRequest {
                selection_id: selection.selection_id,
                include_original: true,
                intent: None,
            },
        )
        .unwrap();
    let id = Uuid::now_v7();
    runtime
        .start_draft(
            &ctx(),
            &DraftStartRequest {
                operation_id: id,
                approval: plan.approval(),
            },
        )
        .unwrap();
    assert_eq!(settled(&runtime, id).state, "completed");
    assert_eq!(runtime.held_session().runtime_draft_readback_id(), Some(id));
    // No runtime reconcile/read occurs between mutation and the actual slot assertion.
    runtime
        .held_session()
        .set_voice("register", "formal")
        .unwrap();
    assert_eq!(runtime.held_session().runtime_draft_readback_id(), None);
    assert!(runtime.draft_operation_result(&ctx(), id).is_err());
}

#[test]
fn stale_approval_keeps_core_reason_after_source_change_forget_and_restart() {
    for mutation in ["source", "forget", "restart"] {
        let (directory, mut runtime) = fixture();
        let endpoint = MockLlm::start().unwrap();
        runtime
            .held_session()
            .set_user_endpoint(&endpoint.base_url())
            .unwrap();
        let memory = runtime
            .held_session()
            .write_memory(&NewMemory {
                memory_type: "episodic".into(),
                title: "Synthetic independent memory".into(),
                summary: "Synthetic forget refusal material".into(),
            })
            .unwrap();
        let selection = selected(&runtime);
        let plan = runtime
            .prepare_conversation_draft(
                &ctx(),
                &ConversationDraftRequest {
                    selection_id: selection.selection_id,
                    include_original: false,
                    intent: None,
                },
            )
            .unwrap();
        let request = DraftStartRequest {
            operation_id: Uuid::now_v7(),
            approval: plan.approval(),
        };
        assert_eq!(
            runtime
                .start_draft(&RuntimeContext::new(Caller::http(), None), &request)
                .unwrap_err()
                .reason_code,
            "RUNTIME_CALLER_MISMATCH"
        );
        assert_eq!(
            runtime
                .held_session()
                .runtime_draft_preparation()
                .as_deref(),
            Some(plan.preparation_id.as_str())
        );
        match mutation {
            "source" => {
                runtime
                    .held_session()
                    .set_voice("register", "formal")
                    .unwrap();
            }
            "forget" => {
                let preview = runtime.preview_forget(&ctx(), &memory.memory_id).unwrap();
                runtime
                    .forget_memory(
                        &ctx(),
                        &ForgetConfirmation {
                            preview_id: preview.preview_id,
                            memory_id: memory.memory_id,
                        },
                    )
                    .unwrap();
            }
            "restart" => {
                drop(runtime);
                runtime = Runtime::new(Session::open(directory.path()));
            }
            _ => unreachable!(),
        }
        assert!(runtime.held_session().runtime_draft_preparation().is_none());
        let before = runtime.held_session().audit().unwrap().entries.len();
        assert_eq!(
            runtime
                .start_draft(&ctx(), &request)
                .unwrap_err()
                .reason_code,
            "PLAN_HASH_MISMATCH"
        );
        let audit = runtime.held_session().audit().unwrap();
        assert_eq!(audit.entries.len(), before + 1);
        let last = audit.entries.last().unwrap();
        assert_eq!(last.action, "hitl.deny");
        assert_eq!(last.reason_code.as_deref(), Some("PLAN_HASH_MISMATCH"));
        assert_eq!(
            runtime
                .generate_draft(&ctx(), &plan.approval())
                .unwrap_err()
                .reason_code,
            "PLAN_HASH_MISMATCH"
        );
        assert_eq!(endpoint.request_count(), 0);
    }
}

#[test]
fn an_unowned_valid_core_preparation_cannot_be_adopted_or_consumed_by_runtime() {
    let (_directory, runtime) = fixture();
    let endpoint = MockLlm::start().unwrap();
    endpoint.set_reply("Synthetic directly approved reply.");
    runtime
        .held_session()
        .set_user_endpoint(&endpoint.base_url())
        .unwrap();
    let plan = runtime
        .held_session()
        .prepare_draft("Synthetic unowned preparation", None)
        .unwrap();
    let request = DraftStartRequest {
        operation_id: Uuid::now_v7(),
        approval: plan.approval(),
    };
    for caller in [ctx(), RuntimeContext::new(Caller::http(), None)] {
        assert_eq!(
            runtime
                .start_draft(&caller, &request)
                .unwrap_err()
                .reason_code,
            "RUNTIME_CONFIRMATION_UNAVAILABLE"
        );
        assert_eq!(
            runtime
                .held_session()
                .runtime_draft_preparation()
                .as_deref(),
            Some(plan.preparation_id.as_str())
        );
    }
    assert_eq!(endpoint.request_count(), 0);
    assert!(!runtime
        .held_session()
        .generate_draft(&plan.approval())
        .unwrap()
        .text
        .is_empty());
    assert_eq!(endpoint.request_count(), 1);
    assert_eq!(
        runtime
            .start_draft(&ctx(), &request)
            .unwrap_err()
            .reason_code,
        "PLAN_HASH_MISMATCH"
    );
    assert_eq!(endpoint.request_count(), 1);
}
