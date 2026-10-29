//! P-1: held objects on another connection must not undo a committed forget.
//! All rows, identities and keys are synthetic and confined to a temporary DB.
mod common;

use soul_schema::common::{Purpose, SealedSubject, Subject};
use soul_schema::contact::ContactClass;
use soul_schema::event::EventKind;
use soul_schema::memory::ForgetState;
use soul_store::research_retention::ResearchScope;
use soul_store::{SqlCipherStore, TestKeyProvider};
use soul_store_api::forget::ForgetOutcomeOps;
use soul_store_api::import::{
    ImportCoverage, ImportIndexStore, ImportMessageIdentity, ImportNamespace, ImportNamespaceState,
    ImportParticipantIdentity, ImportSourceKind,
};
use soul_store_api::types::{SealRequest, StoreError};
use soul_store_api::{BlobStore, EventStore, ForgetUnit, GraphStore, MemoryStore};
use uuid::Uuid;

const SEED: &str = "p1 synthetic held writer";

fn setup() -> (tempfile::TempDir, SqlCipherStore, SqlCipherStore) {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("synthetic.db");
    let first = SqlCipherStore::open(&path, &TestKeyProvider::from_seed(SEED)).unwrap();
    let second = SqlCipherStore::open(&path, &TestKeyProvider::from_seed(SEED)).unwrap();
    (dir, first, second)
}

#[test]
fn an_already_open_writer_cannot_reseal_a_destroyed_key_and_preserves_an_unrelated_key() {
    let (dir, mut owner, mut writer) = setup();
    let forgotten_key = Uuid::now_v7();
    let retained_key = Uuid::now_v7();
    let row = Uuid::now_v7();
    let forgotten = owner
        .seal(common::owner_seal(
            forgotten_key,
            row,
            "summary_ref",
            "synthetic forgotten",
        ))
        .unwrap();
    let retained = owner
        .seal(common::owner_seal(
            retained_key,
            Uuid::now_v7(),
            "summary_ref",
            "synthetic retained",
        ))
        .unwrap();
    // Warm both reads before the other connection destroys the key.
    assert_eq!(writer.open(&forgotten).unwrap(), b"synthetic forgotten");
    assert_eq!(writer.open(&retained).unwrap(), b"synthetic retained");
    owner
        .execute_forget_outcome(ForgetUnit::ContentKey(forgotten_key))
        .unwrap();

    assert!(
        matches!(writer.open(&forgotten), Err(StoreError::ContentKeyDestroyed(id)) if id == forgotten_key)
    );
    assert!(
        matches!(writer.seal(common::owner_seal(forgotten_key, row, "summary_ref", "stale synthetic write")), Err(StoreError::ContentKeyDestroyed(id)) if id == forgotten_key)
    );
    assert!(!writer.has_content_key(forgotten_key));
    assert!(writer.content_key_destroyed(forgotten_key).unwrap());
    assert_eq!(writer.open(&retained).unwrap(), b"synthetic retained");
    writer
        .seal(common::owner_seal(
            retained_key,
            Uuid::now_v7(),
            "summary_ref",
            "new retained data",
        ))
        .unwrap();
    drop(writer);
    drop(owner);

    let reopened = SqlCipherStore::open(
        dir.path().join("synthetic.db"),
        &TestKeyProvider::from_seed(SEED),
    )
    .unwrap();
    assert!(reopened.content_key_destroyed(forgotten_key).unwrap());
    assert!(
        matches!(reopened.open(&forgotten), Err(StoreError::ContentKeyDestroyed(id)) if id == forgotten_key)
    );
    assert_eq!(reopened.open(&retained).unwrap(), b"synthetic retained");
}

#[test]
fn a_stale_memory_write_cannot_restore_the_active_state_of_a_forgotten_memory() {
    let (dir, mut owner, mut writer) = setup();
    let memory_id = Uuid::now_v7();
    let key = Uuid::now_v7();
    let summary = owner
        .seal(common::owner_seal(
            key,
            memory_id,
            "summary_ref",
            "synthetic memory",
        ))
        .unwrap();
    owner
        .put_memory(common::memory(
            memory_id,
            key,
            None,
            Some(summary.clone()),
            &[],
        ))
        .unwrap();
    let stale = writer.get_memory(memory_id).unwrap();
    assert_eq!(stale.forget_state, ForgetState::Active);
    owner
        .execute_forget_outcome(ForgetUnit::Memory(memory_id))
        .unwrap();
    assert_eq!(
        owner.get_memory(memory_id).unwrap().forget_state,
        ForgetState::Forgotten
    );

    assert!(matches!(writer.open(&summary), Err(StoreError::ContentKeyDestroyed(id)) if id == key));
    let tombstone = writer.get_memory(memory_id).unwrap();
    assert!(matches!(
        writer.put_memory(stale),
        Err(StoreError::ContractViolation(_))
    ));
    assert!(matches!(
        writer.put_memory(tombstone.clone()),
        Err(StoreError::ContractViolation(_))
    ));
    assert_eq!(writer.get_memory(memory_id).unwrap(), tombstone);
    assert!(!writer.transaction_in_progress());
    drop(writer);
    drop(owner);
    let reopened = SqlCipherStore::open(
        dir.path().join("synthetic.db"),
        &TestKeyProvider::from_seed(SEED),
    )
    .unwrap();
    assert!(reopened.content_key_destroyed(key).unwrap());
    assert_eq!(
        reopened.get_memory(memory_id).unwrap().forget_state,
        ForgetState::Forgotten,
        "a stale writer must not restore an active memory after forgetting and restart"
    );
}

fn synthetic_memory(store: &mut SqlCipherStore) -> soul_schema::memory::SoulMemory {
    let id = Uuid::now_v7();
    let key = Uuid::now_v7();
    let summary = store
        .seal(common::owner_seal(
            key,
            id,
            "summary_ref",
            "synthetic memory",
        ))
        .unwrap();
    let memory = common::memory(id, key, None, Some(summary), &[]);
    store.put_memory(memory.clone()).unwrap();
    memory
}

#[test]
fn refused_forgotten_write_rolls_back_prior_memory_write_in_outer_transaction() {
    let (_dir, mut owner, mut writer) = setup();
    let stale = synthetic_memory(&mut owner);
    let retained = synthetic_memory(&mut owner);
    owner
        .execute_forget_outcome(ForgetUnit::Memory(stale.memory_id))
        .unwrap();
    let tombstone = writer.get_memory(stale.memory_id).unwrap();
    let mut changed = retained.clone();
    changed.third_party_content_present = Some(true);
    let result: Result<(), StoreError> = writer.transact(|store| {
        store.put_memory(changed)?;
        store.put_memory(stale.clone())?;
        Ok(())
    });
    assert!(matches!(result, Err(StoreError::ContractViolation(_))));
    assert!(!writer.transaction_in_progress());
    assert_eq!(writer.get_memory(retained.memory_id).unwrap(), retained);
    assert_eq!(writer.get_memory(stale.memory_id).unwrap(), tombstone);
    assert!(writer.content_key_destroyed(stale.content_key_id).unwrap());
}

#[test]
fn caught_forgotten_write_refusal_allows_unrelated_memory_insert_and_update_to_commit() {
    let (dir, mut owner, mut writer) = setup();
    let stale = synthetic_memory(&mut owner);
    let retained = synthetic_memory(&mut owner);
    owner
        .execute_forget_outcome(ForgetUnit::Memory(stale.memory_id))
        .unwrap();
    let tombstone = writer.get_memory(stale.memory_id).unwrap();
    let mut changed = retained.clone();
    changed.third_party_content_present = Some(true);
    let inserted: Result<_, StoreError> = writer.transact(|store| {
        assert!(matches!(
            store.put_memory(stale.clone()),
            Err(StoreError::ContractViolation(_))
        ));
        store.put_memory(changed.clone())?;
        Ok(synthetic_memory(store))
    });
    let inserted = inserted.unwrap();
    assert!(!writer.transaction_in_progress());
    drop(writer);
    drop(owner);
    let reopened = SqlCipherStore::open(
        dir.path().join("synthetic.db"),
        &TestKeyProvider::from_seed(SEED),
    )
    .unwrap();
    assert_eq!(reopened.get_memory(stale.memory_id).unwrap(), tombstone);
    assert_eq!(reopened.get_memory(retained.memory_id).unwrap(), changed);
    assert_eq!(reopened.get_memory(inserted.memory_id).unwrap(), inserted);
    assert_eq!(
        reopened
            .open(inserted.summary_ref.as_ref().unwrap())
            .unwrap(),
        b"synthetic memory"
    );
}

struct IndexedSource {
    namespace: ImportNamespace,
    participant: ImportParticipantIdentity,
    message: ImportMessageIdentity,
}

fn indexed_source(store: &mut SqlCipherStore) -> IndexedSource {
    let contact = Uuid::now_v7();
    let key = Uuid::now_v7();
    let event = Uuid::now_v7();
    let namespace = ImportNamespace {
        namespace_id: Uuid::now_v7(),
        source: ImportSourceKind::SoulImportV1,
        state: ImportNamespaceState::Active,
        coverage: ImportCoverage::FullFromCreation,
        owner_contact_id: None,
        account_ref: None,
    };
    store
        .put_contact(common::contact(contact, ContactClass::ThirdParty))
        .unwrap();
    store.put_import_namespace(&namespace).unwrap();
    let participant = ImportParticipantIdentity {
        identity_id: Uuid::now_v7(),
        namespace_id: namespace.namespace_id,
        contact_id: contact,
        content_key_id: key,
        identity_ref: store
            .seal(SealRequest::new(
                key,
                contact,
                "import_participant_identity",
                SealedSubject::ThirdParty,
                b"synthetic participant".to_vec(),
            ))
            .unwrap(),
    };
    let message = ImportMessageIdentity {
        identity_id: Uuid::now_v7(),
        namespace_id: namespace.namespace_id,
        event_id: event,
        sender_contact_id: contact,
        content_key_id: key,
        identity_ref: store
            .seal(SealRequest::new(
                key,
                event,
                "import_message_identity",
                SealedSubject::ThirdParty,
                b"synthetic message".to_vec(),
            ))
            .unwrap(),
        group: false,
        is_owner: false,
    };
    store.put_import_participant(&participant).unwrap();
    store.put_import_message(&message).unwrap();
    IndexedSource {
        namespace,
        participant,
        message,
    }
}

#[test]
fn contact_forget_removes_matching_indexes_and_rejects_a_stale_writers_identity_replay() {
    let (dir, mut owner, mut writer) = setup();
    let gone = indexed_source(&mut owner);
    let kept = indexed_source(&mut owner);
    let participants = writer
        .import_participant_batch(gone.namespace.namespace_id, None, 10)
        .unwrap();
    let messages = writer
        .import_message_batch(gone.namespace.namespace_id, None, 10)
        .unwrap();
    assert_eq!(participants, vec![gone.participant.clone()]);
    assert_eq!(messages, vec![gone.message.clone()]);
    let outcome = owner
        .execute_forget_outcome(ForgetUnit::Contact(gone.participant.contact_id))
        .unwrap();
    assert_eq!(outcome.receipt.impact.import_namespaces_revoked, 1);
    assert!(writer
        .import_participant_batch(gone.namespace.namespace_id, None, 10)
        .unwrap()
        .is_empty());
    assert!(writer
        .import_message_batch(gone.namespace.namespace_id, None, 10)
        .unwrap()
        .is_empty());
    assert!(writer.put_import_participant(&participants[0]).is_err());
    assert!(writer.put_import_message(&messages[0]).is_err());
    assert!(writer.put_import_namespace(&gone.namespace).is_err());
    drop(writer);
    drop(owner);

    let reopened = SqlCipherStore::open(
        dir.path().join("synthetic.db"),
        &TestKeyProvider::from_seed(SEED),
    )
    .unwrap();
    assert_eq!(
        reopened
            .get_contact(gone.participant.contact_id)
            .unwrap()
            .forget_state,
        ForgetState::Forgotten
    );
    assert_eq!(
        reopened
            .import_namespace(gone.namespace.namespace_id)
            .unwrap()
            .state,
        ImportNamespaceState::Revoked
    );
    assert!(reopened
        .import_participant_batch(gone.namespace.namespace_id, None, 10)
        .unwrap()
        .is_empty());
    assert!(reopened
        .import_message_batch(gone.namespace.namespace_id, None, 10)
        .unwrap()
        .is_empty());
    assert_eq!(
        reopened
            .import_participant_batch(kept.namespace.namespace_id, None, 10)
            .unwrap(),
        vec![kept.participant]
    );
    assert_eq!(
        reopened
            .import_message_batch(kept.namespace.namespace_id, None, 10)
            .unwrap(),
        vec![kept.message]
    );
    assert_eq!(
        reopened
            .import_namespace(kept.namespace.namespace_id)
            .unwrap()
            .state,
        ImportNamespaceState::Active
    );
}

#[test]
fn forgetting_on_another_connection_invalidates_a_held_research_dataset_before_publish() {
    let (dir, mut publisher, mut writer) = setup();
    let key = Uuid::now_v7();
    let id = Uuid::now_v7();
    let mut event = common::bucketed_event(
        id,
        "2024-02-29T09:10:00Z",
        EventKind::AppForeground,
        Subject::Owner,
    );
    event.privacy.purposes = vec![Purpose::Research];
    event.body_ref = Some(
        writer
            .seal(common::owner_seal(
                key,
                id,
                "body_ref",
                "synthetic research source",
            ))
            .unwrap(),
    );
    writer.append_event(event).unwrap();
    let scope = ResearchScope {
        from_day: "2024-02-29".into(),
        to_day: "2024-03-01".into(),
    };
    let held = publisher.prepare_research_retention(&scope).unwrap();
    assert_eq!(held.dataset().counts.included_events, 1);
    writer
        .execute_forget_outcome(ForgetUnit::ContentKey(key))
        .unwrap();
    let mut called = false;
    let result = publisher.publish_research_retention(&held, || {
        called = true;
        Ok(())
    });
    assert_eq!(
        result.unwrap_err(),
        StoreError::ContractViolation("RESEARCH_SOURCE_CHANGED".into())
    );
    assert!(
        !called,
        "the held count must not reach the publication callback"
    );
    assert!(!publisher.transaction_in_progress());
    drop(writer);
    drop(publisher);

    let reopened = SqlCipherStore::open(
        dir.path().join("synthetic.db"),
        &TestKeyProvider::from_seed(SEED),
    )
    .unwrap();
    let current = reopened.prepare_research_retention(&scope).unwrap();
    assert_eq!(current.dataset().counts.included_events, 0);
    assert_eq!(current.dataset().counts.excluded_unavailable_events, 1);
    assert!(current.dataset().rows.is_empty());
}
