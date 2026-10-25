//! One redaction and one nonce survive memory trimming and real serialization.
use soul_draft::draft::{DraftRequest, Drafter};
use soul_draft::{
    EndpointMemoryUse, MemoryContext, MemoryContextEntry, MemoryContextPrivacy, ProfileBrief,
};
use soul_policy::e1::{encoded_chat_body, E1Purpose};
use soul_policy::redactor::{ExemptionRequest, KnownIdentifiers, Redactor};
use soul_policy::reply_intent::{ReplyIntent, ReplyIntentKind};
use uuid::Uuid;

#[test]
fn memory_trimming_retains_current_intent_nonce_and_the_once_redacted_paste() {
    let drafter = Drafter::new(Redactor::new(KnownIdentifiers::new()), "synthetic-model");
    let request =
        DraftRequest::from_paste(ProfileBrief::neutral(), "explicit synthetic paste body")
            .with_intent(ReplyIntent::new(ReplyIntentKind::Defer, "synthetic fact").unwrap());
    let id = request.third_party_turn_ids()[0];
    let memory = MemoryContext::new(
        (0..2)
            .map(|index| {
                MemoryContextEntry::new(
                    Uuid::now_v7(),
                    Uuid::now_v7(),
                    MemoryContextPrivacy::Owner,
                    format!("history-{index}"),
                    format!("historical owner material {index}"),
                    EndpointMemoryUse::OwnerExcerpt,
                )
                .unwrap()
            })
            .collect(),
    )
    .unwrap();
    let mut material = drafter
        .redact_memory_context(
            &request,
            &memory,
            ExemptionRequest::for_turn(id).confirm(true),
        )
        .unwrap();
    let first = material.body().unwrap();
    let repeated = material.body().unwrap();
    assert_eq!(
        encoded_chat_body(E1Purpose::Draft, "synthetic-model", &first),
        encoded_chat_body(E1Purpose::Draft, "synthetic-model", &repeated)
    );
    assert!(first.current_owner().unwrap().contains("kind: defer"));
    assert!(!first
        .current_owner()
        .unwrap()
        .contains("historical owner material"));
    assert!(material.trim_last());
    let trimmed = material.body().unwrap();
    assert_eq!(first.draft_nonce(), trimmed.draft_nonce());
    assert_eq!(first.current_owner(), trimmed.current_owner());
    assert_eq!(trimmed.exempted_turn(), Some(id));
    assert!(trimmed
        .quoted_history()
        .contains("explicit synthetic paste body"));
    assert!(trimmed
        .quoted_history()
        .contains("historical owner material 0"));
    assert!(!trimmed
        .quoted_history()
        .contains("historical owner material 1"));
    assert!(
        encoded_chat_body(E1Purpose::Draft, "synthetic-model", &trimmed).len()
            < encoded_chat_body(E1Purpose::Draft, "synthetic-model", &first).len()
    );
}
