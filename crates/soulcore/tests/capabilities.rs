use soulcore::capabilities::{CapabilityContext, CapabilityMessage};
fn message(id: &str, time: i64, text: &str) -> CapabilityMessage {
    CapabilityMessage {
        message_id: id.into(),
        contact_id: "contact-a".into(),
        timestamp: time,
        is_owner: false,
        text: text.into(),
    }
}
#[test]
fn history_and_person_reads_cannot_observe_future_or_wrong_contacts() {
    let history = vec![
        message("old", 1, "会议决定明天"),
        message("future", 10, "未来答案"),
    ];
    let context = CapabilityContext::new(&history, 10);
    let found = context.search_history("会议", "contact-a", 8);
    assert_eq!(found.len(), 1);
    assert_eq!(found[0].message_id, "old");
    assert_eq!(
        context.get_person("contact-a").source_message_ids,
        vec!["old"]
    );
    assert!(context.get_person("unknown").source_message_ids.is_empty());
}
#[test]
fn proposed_actions_have_no_execution_capability() {
    let proposal = CapabilityContext::propose_action("发送回复", serde_json::json!({"text":"好"}));
    assert_eq!(proposal["status"], "proposed");
    assert_eq!(proposal["executed"], false);
    assert_eq!(proposal["requires_owner_approval"], true);
}
