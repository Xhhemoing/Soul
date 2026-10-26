//! DS-001: the QQ sidecar's synthetic output goes through the real
//! `soul-import-v1` parser and the natural-key import path unchanged.
//!
//! `fixtures/synthetic-qq/expected.jsonl` is produced by
//! `scripts/qq-readonly/export_jsonl.py` from an invented QQ-shaped database;
//! no QQ client, account or message was read.

use soul_import::indexed::{commit_indexed, new_namespace, prepare_indexed};
use soul_import::{ImportSource, StagedImport};
use soul_schema::soul_import_v1::SenderScope;
use soul_store::{SqlCipherStore, TestKeyProvider};
use soul_store_api::import::*;
use soul_store_api::types::EventFilter;
use soul_store_api::EventStore;
use soul_testkit::fixtures;

fn staged() -> StagedImport {
    let text = fixtures::read_text("synthetic-qq/expected.jsonl").expect("DS-001 fixture");
    soul_import::soul_import_v1::parse(&text).expect("the sidecar output is valid soul-import-v1")
}

#[test]
fn the_synthetic_qq_export_parses_with_the_expected_shape() {
    let staged = staged();
    assert_eq!(staged.source, ImportSource::SoulImportV1);
    assert_eq!(
        staged.exported_at.as_ref().map(|at| at.as_str()),
        Some("2025-10-25T12:00:00Z"),
    );
    assert_eq!(staged.messages.len(), 7);
    assert_eq!(staged.conversation_count(), 2);
    assert!(
        staged.owner().is_some(),
        "the QQ owner maps to `sender_scope: self`"
    );
    assert_eq!(staged.peers().count(), 3);
    let own = staged
        .messages
        .iter()
        .filter(|message| message.scope == SenderScope::Owner)
        .count();
    assert_eq!(own, 3);
    // The group has two other speakers; the 1:1 chat has one.
    for message in &staged.messages {
        assert_eq!(message.group, message.conversation_id == "qq:group:900001");
    }
}

#[test]
fn importing_the_same_export_twice_adds_nothing_the_second_time() {
    let dir = tempfile::tempdir().unwrap();
    let mut store = SqlCipherStore::open(
        dir.path().join("soul.db"),
        &TestKeyProvider::from_seed("synthetic qq"),
    )
    .unwrap();
    let input = staged();
    let ns = new_namespace(input.source, ImportCoverage::FullFromCreation);
    let id = ns.namespace_id;
    let plan = prepare_indexed(&store, &input, ns, LegacyImportChoice::Reject).unwrap();
    assert_eq!(plan.new_messages(), 7);
    store
        .transact(|store| {
            let receipt = commit_indexed(store, &input, &plan)?;
            for audit in receipt.audit.clone() {
                soul_policy::audit::append_or_store_error(store, audit, 1_800_000_000)?;
            }
            soul_graph::rebuild(store)
                .map_err(|_| soul_import::ImportError::IdentityUnavailable)?;
            Ok::<_, soul_import::ImportError>(receipt)
        })
        .unwrap();
    assert_eq!(store.count_events(&EventFilter::all()).unwrap(), 7);

    // A second, byte-identical export resolves entirely by natural key.
    let again = staged();
    let ns = store.import_namespace(id).unwrap();
    let plan = prepare_indexed(&store, &again, ns, LegacyImportChoice::Reject).unwrap();
    assert_eq!(plan.new_messages(), 0);
    assert_eq!(plan.duplicate_messages(), 7);
}
