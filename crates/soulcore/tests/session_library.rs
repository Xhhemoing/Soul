//! Imported messages are locally browsable without granting reply or egress rights.
use soul_store_api::import::{ImportSourceKind, LegacyImportChoice};
use soul_store_api::{ForgetOps, ForgetUnit};
use soul_testkit::fixtures;
use soulcore::commands::session::*;

fn fixture() -> (tempfile::TempDir, Session) {
    let dir = tempfile::tempdir().unwrap();
    let mut session = Session::open(dir.path());
    let text = fixtures::read_text("synthetic-qq/expected.jsonl").unwrap();
    let work = session
        .begin_import_prepare(
            text,
            ImportSourceKind::SoulImportV1,
            None,
            LegacyImportChoice::Reject,
        )
        .unwrap();
    let prepared = session.complete_import_prepare(work.execute()).unwrap();
    let work = session
        .begin_import(
            &prepared.operation.operation_id.to_string(),
            &prepared.operation.preview_id.to_string(),
        )
        .unwrap();
    session.complete_import(work.execute()).unwrap();
    (dir, session)
}

#[test]
fn imported_group_and_direct_messages_are_browsable_searchable_and_survive_reopen() {
    let (dir, session) = fixture();
    let sources = session.library_sources().unwrap();
    assert_eq!(sources.sources.len(), 1);
    assert_eq!(sources.sources[0].message_count, 7);
    assert_eq!(sources.sources[0].external_missing_count, None);
    let listed = session
        .library_items(&LibraryItemsRequest::default())
        .unwrap();
    assert_eq!(listed.items.len(), 7);
    assert!(listed.items.iter().any(|item| item.venue == "group"));
    assert!(listed.items.iter().any(|item| item.venue == "direct"));
    let item = listed
        .items
        .iter()
        .find(|item| {
            item.availability == soulcore::commands::sources::EvidenceEventAvailability::Available
        })
        .unwrap();
    let detail = session
        .library_item(&LibraryItemRequest {
            namespace_id: item.namespace_id,
            event_id: item.event_id,
        })
        .unwrap();
    let body = detail.body.clone().unwrap();
    assert!(!body.is_empty());
    let query = LibrarySearchRequest {
        text: body.clone(),
        ..Default::default()
    };
    let found = session.search_library(&query).unwrap();
    assert!(found
        .hits
        .iter()
        .any(|hit| hit.item.event_id == item.event_id));
    assert!(!format!("{query:?}").contains(&body));
    assert!(!format!("{detail:?}").contains(&body));
    drop(session);
    let reopened = Session::open(dir.path());
    assert_eq!(
        reopened
            .library_items(&LibraryItemsRequest::default())
            .unwrap()
            .items
            .len(),
        7
    );
    assert!(!reopened.search_library(&query).unwrap().hits.is_empty());
}

#[test]
fn source_identity_and_current_keys_are_required_on_each_read_and_search() {
    let (_dir, session) = fixture();
    let listed = session
        .library_items(&LibraryItemsRequest::default())
        .unwrap();
    let item = listed
        .items
        .iter()
        .find(|item| {
            item.direction == "incoming"
                && item.availability
                    == soulcore::commands::sources::EvidenceEventAvailability::Available
        })
        .unwrap();
    let request = LibraryItemRequest {
        namespace_id: item.namespace_id,
        event_id: item.event_id,
    };
    let detail = session.library_item(&request).unwrap();
    let body = detail.body.unwrap();
    assert!(session
        .library_item(&LibraryItemRequest {
            namespace_id: uuid::Uuid::now_v7(),
            event_id: item.event_id
        })
        .is_err());
    session
        .store()
        .unwrap()
        .lock()
        .unwrap()
        .execute_forget(ForgetUnit::Contact(item.sender_contact_id))
        .unwrap();
    assert!(session.library_item(&request).is_err());
    let found = session
        .search_library(&LibrarySearchRequest {
            text: body,
            ..Default::default()
        })
        .unwrap();
    assert!(!found
        .hits
        .iter()
        .any(|hit| hit.item.event_id == item.event_id));
}
