//! Synthetic indexed sources, temporary SQLCipher databases and loopback only.
use soul_store_api::import::{ImportSourceKind, LegacyImportChoice};
use soul_store_api::{ForgetOps, ForgetUnit};
use soul_testkit::{leakage::LeakageChecker, MockLlm};
use soulcore::commands::session::*;

fn source(bodies: &[&str], peer: u64, start: i64) -> String {
    serde_json::json!({"personal_information":{"user_id":111,"first_name":"SyntheticOwner"},"chats":{"list":[{"id":222,"type":"personal_chat","name":"SyntheticPeer","messages":bodies.iter().enumerate().map(|(i,body)|serde_json::json!({"id":start+i as i64,"type":"message","date":"2026-08-20T09:00:00","date_unixtime":(1787303520+start+i as i64).to_string(),"from":if i%2==0{"SyntheticOwner"}else{"SyntheticPeer"},"from_id":if i%2==0{"user111".to_owned()}else{format!("user{peer}")},"text":body})).collect::<Vec<_>>()}]}}).to_string()
}
fn import(session: &mut Session, text: String) {
    import_kind(session, text, ImportSourceKind::TelegramDesktop);
}
fn import_kind(session: &mut Session, text: String, source_kind: ImportSourceKind) {
    let work = session
        .begin_import_prepare(text, source_kind, None, LegacyImportChoice::Reject)
        .unwrap();
    let preview = session.complete_import_prepare(work.execute()).unwrap();
    let work = session
        .begin_import(
            &preview.operation.operation_id.to_string(),
            &preview.operation.preview_id.to_string(),
        )
        .unwrap();
    session.complete_import(work.execute()).unwrap();
}
fn fixture(bodies: &[&str]) -> (tempfile::TempDir, Session) {
    let dir = tempfile::tempdir().unwrap();
    let mut session = Session::open(dir.path());
    import(&mut session, source(bodies, 222, 1));
    (dir, session)
}
fn select(session: &mut Session, preceding: usize) -> ConversationSegmentView {
    let key = session
        .list_conversations(&ConversationsRequest::default())
        .unwrap()
        .conversations[0]
        .conversation
        .clone();
    let timeline = session
        .conversation_timeline(&ConversationTimelineRequest {
            conversation: key.clone(),
            after_event_id: None,
            limit: None,
        })
        .unwrap();
    let target = timeline
        .messages
        .iter()
        .rev()
        .find(|message| message.direction == soul_graph::interaction::Direction::Incoming)
        .unwrap()
        .event_id;
    session
        .select_conversation_segment(&ConversationSegmentRequest {
            conversation: key,
            target_event_id: target,
            preceding: Some(preceding),
        })
        .unwrap()
}

#[test]
fn list_and_timeline_are_metadata_only_then_local_selection_preserves_both_speakers() {
    let (_dir, mut session) = fixture(&[
        "owner synthetic private historical material",
        "peer synthetic private historical material",
    ]);
    let listed = session
        .list_conversations(&ConversationsRequest::default())
        .unwrap();
    assert_eq!(listed.conversations.len(), 1);
    assert!(!serde_json::to_string(&listed)
        .unwrap()
        .contains("historical material"));
    let key = listed.conversations[0].conversation.clone();
    let first = session
        .conversation_timeline(&ConversationTimelineRequest {
            conversation: key.clone(),
            after_event_id: None,
            limit: Some(1),
        })
        .unwrap();
    assert_eq!(first.messages.len(), 1);
    assert!(first.next_after_event_id.is_some());
    assert!(!serde_json::to_string(&first)
        .unwrap()
        .contains("historical material"));
    let second = session
        .conversation_timeline(&ConversationTimelineRequest {
            conversation: key,
            after_event_id: first.next_after_event_id,
            limit: Some(1),
        })
        .unwrap();
    assert!(second.next_after_event_id.is_none());
    assert_ne!(first.messages[0].event_id, second.messages[0].event_id);
    let selected = select(&mut session, 6);
    assert_eq!(selected.message_count, 2);
    assert_eq!(
        selected.messages.last().unwrap().event_id,
        selected.target_event_id
    );
    assert!(!format!("{selected:?}").contains("historical material"));
    let draft = session
        .draft_conversation_reply(&ConversationLocalDraftRequest {
            selection_id: selected.selection_id,
        })
        .unwrap();
    assert_eq!(draft.source, soul_draft::DraftSource::ToneTemplate);
    assert!(!draft.text.contains("historical material"));
}

#[test]
fn only_explicit_fragment_confirmation_sends_both_histories_and_preview_matches_actual_wire() {
    let owner = "owner synthetic secret historical material";
    let peer = "SyntheticPeer synthetic incoming historical material 13800138000";
    let (_dir, mut session) = fixture(&[owner, peer]);
    let endpoint = MockLlm::start().unwrap();
    session.set_user_endpoint(&endpoint.base_url()).unwrap();
    let selected = select(&mut session, 6);
    let mut all = LeakageChecker::new();
    all.add_third_party_body("owner-history", owner);
    all.add_third_party_body("peer-history", peer);
    let first = session
        .prepare_conversation_draft(&ConversationDraftRequest {
            selection_id: selected.selection_id,
            include_original: false,
            intent: None,
        })
        .unwrap();
    all.assert_clean("default preview", &first.body_preview);
    assert!(!first.carries_exempted_original);
    let confirmed = session
        .prepare_conversation_draft(&ConversationDraftRequest {
            selection_id: selected.selection_id,
            include_original: true,
            intent: None,
        })
        .unwrap();
    assert!(session.begin_draft(&first.approval()).is_err());
    assert!(confirmed.body_preview.contains(owner));
    assert!(confirmed
        .body_preview
        .contains("synthetic incoming historical material"));
    assert!(!confirmed.body_preview.contains("SyntheticPeer"));
    assert!(!confirmed.body_preview.contains("13800138000"));
    assert!(confirmed.body_preview.contains("本次待回复目标"));
    all.assert_clean("approved plan Debug", &format!("{confirmed:?}"));
    let _ = session.generate_draft(&confirmed.approval());
    let requests = endpoint.requests();
    assert_eq!(requests.len(), 1);
    let actual: serde_json::Value = serde_json::from_str(&requests[0].body).unwrap();
    assert_eq!(actual["messages"][1]["content"], confirmed.body_preview);
    let next = session
        .prepare_conversation_draft(&ConversationDraftRequest {
            selection_id: selected.selection_id,
            include_original: false,
            intent: None,
        })
        .unwrap();
    all.assert_clean("next default preview", &next.body_preview);
    assert!(!next.carries_exempted_original);
}

#[test]
fn begin_then_forget_then_execute_opens_no_socket_and_keeps_the_owned_slot_until_completion() {
    let (_dir, mut session) = fixture(&["owner historical material", "peer historical material"]);
    let endpoint = MockLlm::start().unwrap();
    session.set_user_endpoint(&endpoint.base_url()).unwrap();
    let selected = select(&mut session, 6);
    let plan = session
        .prepare_conversation_draft(&ConversationDraftRequest {
            selection_id: selected.selection_id,
            include_original: true,
            intent: None,
        })
        .unwrap();
    let store = session.store().unwrap();
    let work = session.begin_draft(&plan.approval()).unwrap();
    store
        .lock()
        .unwrap()
        .execute_forget(ForgetUnit::Contact(selected.contact_id))
        .unwrap();
    assert!(session.begin_draft(&plan.approval()).is_err());
    let completed = work.execute();
    assert_eq!(endpoint.request_count(), 0);
    assert!(session.begin_draft(&plan.approval()).is_err());
    assert!(session.complete_draft(completed).is_err());
    assert!(session.prepare_draft("next", None).is_ok());
}

#[test]
fn second_peer_in_a_later_batch_invalidates_the_whole_conversation_and_old_selection() {
    let (_dir, mut session) = fixture(&["owner first material", "peer first material"]);
    let selected = select(&mut session, 6);
    import(
        &mut session,
        source(&["owner second material", "other peer material"], 333, 100),
    );
    assert!(session
        .list_conversations(&ConversationsRequest::default())
        .unwrap()
        .conversations
        .is_empty());
    assert!(session
        .prepare_conversation_draft(&ConversationDraftRequest {
            selection_id: selected.selection_id,
            include_original: true,
            intent: None,
        })
        .is_err());
}

#[test]
fn unicode_raw_budget_counts_owner_history_and_rejects_4001_without_truncation() {
    let owner = "🙂".repeat(2000);
    let peer = "界".repeat(2000);
    let (_dir, mut session) = fixture(&[&owner, &peer]);
    let selected = select(&mut session, 9);
    assert_eq!(selected.total_chars, 4000);
    let peer_too_long = "界".repeat(2001);
    let (_dir, mut session) = fixture(&[&owner, &peer_too_long]);
    let key = session
        .list_conversations(&ConversationsRequest::default())
        .unwrap()
        .conversations[0]
        .conversation
        .clone();
    let timeline = session
        .conversation_timeline(&ConversationTimelineRequest {
            conversation: key.clone(),
            after_event_id: None,
            limit: None,
        })
        .unwrap();
    assert!(session
        .select_conversation_segment(&ConversationSegmentRequest {
            conversation: key,
            target_event_id: timeline.messages.last().unwrap().event_id,
            preceding: Some(1)
        })
        .is_err());
}

fn raw(dir: &std::path::Path) -> rusqlite::Connection {
    use soul_store::{DpapiKeyProvider, KeyProvider, TestKeyProvider};
    let keys: Box<dyn KeyProvider> = if cfg!(windows) {
        Box::new(DpapiKeyProvider::new(dir.join(KEY_BLOB_FILE_NAME)))
    } else {
        Box::new(TestKeyProvider::in_dir(dir))
    };
    let conn = rusqlite::Connection::open(soulcore::commands::store::database_path(dir)).unwrap();
    conn.execute_batch(&format!(
        "PRAGMA key = \"x'{}'\";",
        keys.database_key().unwrap().to_hex()
    ))
    .unwrap();
    conn
}

#[test]
fn a_valid_event_doc_from_another_conversation_cannot_be_replayed_at_a_source_row() {
    use soul_store_api::EventStore;
    let mut text: serde_json::Value = serde_json::from_str(&source(
        &["owner A source material", "peer A source material"],
        222,
        1,
    ))
    .unwrap();
    let mut second = text["chats"]["list"][0].clone();
    second["id"] = serde_json::json!(333);
    second["messages"][1]["text"] = serde_json::json!("peer B private source material");
    text["chats"]["list"].as_array_mut().unwrap().push(second);
    let dir = tempfile::tempdir().unwrap();
    let mut session = Session::open(dir.path());
    import(&mut session, text.to_string());
    let listed = session
        .list_conversations(&ConversationsRequest::default())
        .unwrap();
    assert_eq!(listed.conversations.len(), 2);
    let keys: Vec<_> = listed
        .conversations
        .iter()
        .map(|entry| entry.conversation.clone())
        .collect();
    let page = |session: &Session, key: ConversationKey| {
        session
            .conversation_timeline(&ConversationTimelineRequest {
                conversation: key,
                after_event_id: None,
                limit: None,
            })
            .unwrap()
    };
    let a = page(&session, keys[0].clone());
    let b = page(&session, keys[1].clone());
    let a_id = a.messages.last().unwrap().event_id;
    let b_id = b.messages.last().unwrap().event_id;
    let b_doc = session
        .store()
        .unwrap()
        .lock()
        .unwrap()
        .get_event(b_id)
        .unwrap();
    raw(dir.path())
        .execute(
            "UPDATE events SET doc=?2 WHERE event_id=?1",
            rusqlite::params![a_id.to_string(), serde_json::to_string(&b_doc).unwrap()],
        )
        .unwrap();
    assert!(session
        .list_conversations(&ConversationsRequest::default())
        .is_err());
    assert!(session
        .conversation_timeline(&ConversationTimelineRequest {
            conversation: keys[0].clone(),
            after_event_id: None,
            limit: None
        })
        .is_err());
    assert!(session
        .select_conversation_segment(&ConversationSegmentRequest {
            conversation: keys[0].clone(),
            target_event_id: b_id,
            preceding: Some(1)
        })
        .is_err());
}

#[test]
fn a_failed_cross_chain_replacement_cannot_turn_an_exempted_fragment_into_an_unbound_paste() {
    let (_dir, mut session) = fixture(&["owner historical material", "peer historical material"]);
    let endpoint = MockLlm::start().unwrap();
    session.set_user_endpoint(&endpoint.base_url()).unwrap();
    let selected = select(&mut session, 6);
    let plan = session
        .prepare_conversation_draft(&ConversationDraftRequest {
            selection_id: selected.selection_id,
            include_original: true,
            intent: None,
        })
        .unwrap();
    let store = session.store().unwrap();
    assert!(session
        .prepare_draft_with_memory("replacement", "invalid-context", &[], false)
        .is_err());
    store
        .lock()
        .unwrap()
        .execute_forget(ForgetUnit::Contact(selected.contact_id))
        .unwrap();
    assert!(session.generate_draft(&plan.approval()).is_err());
    assert_eq!(endpoint.request_count(), 0);
}

#[test]
fn normalized_equal_instants_use_event_id_ties_and_pagination_cannot_hide_another_peer() {
    let dir = tempfile::tempdir().unwrap();
    let mut session = Session::open(dir.path());
    let mut lines=vec![serde_json::json!({"type":"header","format":"soul-import-v1","version":1,"exported_at":"2026-08-24T08:00:00Z"}).to_string()];
    for i in 0..12 {
        let instant = [
            "2026-08-20T10:00:00.001+01:00",
            "2026-08-20T09:00:00.999Z",
            "2026-08-20T11:00:00+02:00",
        ][i % 3];
        lines.push(serde_json::json!({"type":"message","id":format!("message-{i}"),"occurred_at":instant,"sender_scope":if i==0{"self"}else{"third_party"},"conversation_id":"synthetic-one-to-one","sender_id":if i==0{"synthetic-owner"}else{"synthetic-peer"},"text":format!("synthetic indexed message {i}")}).to_string());
    }
    import_kind(
        &mut session,
        lines.join("\n"),
        ImportSourceKind::SoulImportV1,
    );
    let key = session
        .list_conversations(&ConversationsRequest::default())
        .unwrap()
        .conversations[0]
        .conversation
        .clone();
    let first = session
        .conversation_timeline(&ConversationTimelineRequest {
            conversation: key.clone(),
            after_event_id: None,
            limit: Some(1),
        })
        .unwrap();
    let rest = session
        .conversation_timeline(&ConversationTimelineRequest {
            conversation: key.clone(),
            after_event_id: first.next_after_event_id,
            limit: Some(50),
        })
        .unwrap();
    assert_eq!(first.messages.len() + rest.messages.len(), 12);
    let ids: Vec<_> = first
        .messages
        .iter()
        .chain(&rest.messages)
        .map(|message| {
            assert_eq!(message.occurred_at, "2026-08-20T09:00:00Z");
            message.event_id
        })
        .collect();
    assert!(ids.windows(2).all(|pair| pair[0] < pair[1]));
    let request = ConversationSegmentRequest {
        conversation: key.clone(),
        target_event_id: *ids.last().unwrap(),
        preceding: Some(9),
    };
    assert_eq!(
        session
            .select_conversation_segment(&request)
            .unwrap()
            .message_count,
        10
    );
    assert!(session
        .select_conversation_segment(&ConversationSegmentRequest {
            preceding: Some(10),
            ..request
        })
        .is_err());
    let mut later = lines[0].clone();
    later.push('\n');
    // Each incremental import must still identify its owner. Repeating the
    // unchanged source-natural owner row is a duplicate, not a new message.
    later.push_str(&lines[1]);
    later.push('\n');
    later.push_str(&serde_json::json!({"type":"message","id":"other-peer","occurred_at":"2026-08-21T09:00:00Z","sender_scope":"third_party","conversation_id":"synthetic-one-to-one","sender_id":"other-peer","text":"other peer later material"}).to_string());
    // Same namespace is selected explicitly for a stable source identity.
    let work = session
        .begin_import_prepare(
            later,
            ImportSourceKind::SoulImportV1,
            Some(key.namespace_id),
            LegacyImportChoice::Reject,
        )
        .unwrap();
    let preview = session.complete_import_prepare(work.execute()).unwrap();
    let work = session
        .begin_import(
            &preview.operation.operation_id.to_string(),
            &preview.operation.preview_id.to_string(),
        )
        .unwrap();
    session.complete_import(work.execute()).unwrap();
    assert!(session
        .conversation_timeline(&ConversationTimelineRequest {
            conversation: key,
            after_event_id: None,
            limit: Some(1)
        })
        .is_err());
}

#[test]
fn owner_targets_forged_namespaces_and_a_missing_middle_body_are_not_selectable() {
    let (_dir, mut session) = fixture(&[
        "owner first material",
        "",
        "owner later material",
        "peer target material",
    ]);
    let key = session
        .list_conversations(&ConversationsRequest::default())
        .unwrap()
        .conversations[0]
        .conversation
        .clone();
    let timeline = session
        .conversation_timeline(&ConversationTimelineRequest {
            conversation: key.clone(),
            after_event_id: None,
            limit: None,
        })
        .unwrap();
    assert_eq!(timeline.messages.len(), 4);
    assert_eq!(timeline.messages[1].body_chars, None);
    assert!(session
        .select_conversation_segment(&ConversationSegmentRequest {
            conversation: key.clone(),
            target_event_id: timeline.messages[0].event_id,
            preceding: Some(0)
        })
        .is_err());
    assert!(session
        .select_conversation_segment(&ConversationSegmentRequest {
            conversation: ConversationKey {
                namespace_id: uuid::Uuid::now_v7(),
                conversation_ref: key.conversation_ref.clone()
            },
            target_event_id: timeline.messages[3].event_id,
            preceding: Some(0)
        })
        .is_err());
    assert!(session
        .select_conversation_segment(&ConversationSegmentRequest {
            conversation: key,
            target_event_id: timeline.messages[3].event_id,
            preceding: Some(3)
        })
        .is_err());
}

#[test]
fn forgetting_after_preparation_prevents_dispatch_before_any_socket() {
    let (_dir, mut session) = fixture(&["owner historical material", "peer historical material"]);
    let endpoint = MockLlm::start().unwrap();
    session.set_user_endpoint(&endpoint.base_url()).unwrap();
    let selected = select(&mut session, 6);
    let plan = session
        .prepare_conversation_draft(&ConversationDraftRequest {
            selection_id: selected.selection_id,
            include_original: true,
            intent: None,
        })
        .unwrap();
    session
        .store()
        .unwrap()
        .lock()
        .unwrap()
        .execute_forget(ForgetUnit::Contact(selected.contact_id))
        .unwrap();
    assert!(session.begin_draft(&plan.approval()).is_err());
    assert_eq!(endpoint.request_count(), 0);
}

#[test]
fn forgetting_after_http_arrives_keeps_the_owner_until_real_completion_and_audits_then_rejects() {
    use std::io::{Read, Write};
    use std::net::TcpListener;
    use std::sync::mpsc;
    use std::time::{Duration, Instant};
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    listener.set_nonblocking(true).unwrap();
    let url = format!("http://{}", listener.local_addr().unwrap());
    let (seen_tx, seen) = mpsc::channel();
    let (go_tx, go) = mpsc::channel();
    let server = std::thread::spawn(move || {
        let until = Instant::now() + Duration::from_secs(8);
        let mut stream = loop {
            match listener.accept() {
                Ok((stream, _)) => break stream,
                Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {
                    assert!(Instant::now() < until);
                    std::thread::sleep(Duration::from_millis(2));
                }
                Err(error) => panic!("synthetic listener: {error}"),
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
            let mut chunk = [0; 4096];
            let count = stream.read(&mut chunk).unwrap();
            assert!(count > 0);
            bytes.extend_from_slice(&chunk[..count]);
            assert!(bytes.len() < 128 * 1024);
            if let Some(at) = bytes.windows(4).position(|part| part == b"\r\n\r\n") {
                let head = String::from_utf8_lossy(&bytes[..at]).to_ascii_lowercase();
                let length: usize = head
                    .lines()
                    .find_map(|line| line.strip_prefix("content-length: "))
                    .unwrap()
                    .parse()
                    .unwrap();
                if bytes.len() >= at + 4 + length {
                    break;
                }
            }
        }
        seen_tx.send(()).unwrap();
        let _ = go.recv_timeout(Duration::from_secs(8));
        let body =
            serde_json::json!({"choices":[{"message":{"content":"收到，我会看看。"}}]}).to_string();
        let response=format!("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",body.len());
        let _ = stream.write_all(response.as_bytes());
    });
    let (_dir, mut session) = fixture(&["owner historical material", "peer historical material"]);
    session.set_user_endpoint(&url).unwrap();
    let selected = select(&mut session, 6);
    let plan = session
        .prepare_conversation_draft(&ConversationDraftRequest {
            selection_id: selected.selection_id,
            include_original: true,
            intent: None,
        })
        .unwrap();
    let store = session.store().unwrap();
    let work = session.begin_draft(&plan.approval()).unwrap();
    let worker = std::thread::spawn(move || work.execute());
    seen.recv_timeout(Duration::from_secs(8)).unwrap();
    store
        .lock()
        .unwrap()
        .execute_forget(ForgetUnit::Contact(selected.contact_id))
        .unwrap();
    assert!(session.begin_draft(&plan.approval()).is_err());
    go_tx.send(()).unwrap();
    let completed = worker.join().unwrap();
    server.join().unwrap();
    assert!(session.begin_draft(&plan.approval()).is_err());
    assert!(session.complete_draft(completed).is_err());
    let audit = session.audit().unwrap();
    assert_eq!(
        audit
            .entries
            .iter()
            .filter(|entry| entry.action == "egress.request" && entry.decision == "allowed")
            .count(),
        1
    );
    assert!(!audit
        .entries
        .iter()
        .any(|entry| entry.action == "draft.create"));
    assert!(!serde_json::to_string(&audit)
        .unwrap()
        .contains("historical material"));
    assert!(session.prepare_draft("next", None).is_ok());
}
