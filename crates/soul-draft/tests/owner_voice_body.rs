use soul_draft::owner_voice::{reply_body, HistoryMessage, OwnerVoice};
use soul_policy::redactor::{KnownIdentifiers, Redactor};
use soul_policy::reply_intent::ReplyIntent;
#[test]
fn voice_and_context_are_identifier_scrubbed_and_require_one_request_confirmation() {
    let message = HistoryMessage {
        message_id: "source-1".into(),
        contact_id: "contact-a".into(),
        timestamp: 1,
        is_owner: false,
        text: "小明的账号 abc@example.com".into(),
    };
    let redactor = Redactor::new(KnownIdentifiers::new().with_name("小明"));
    let voice = OwnerVoice::from_history(&[], "contact-a", 2, "");
    assert!(reply_body(
        &redactor,
        &[message.clone()],
        Some(&voice),
        Some(&ReplyIntent::default()),
        false
    )
    .is_err());
    let body = reply_body(
        &redactor,
        &[message],
        Some(&voice),
        Some(&ReplyIntent::default()),
        true,
    )
    .unwrap();
    assert!(body.has_current_owner());
    assert!(!body.as_str().contains("小明"));
    assert!(!body.as_str().contains("abc@example.com"));
    assert!(body.as_str().contains("owner_voice"));
}

#[test]
fn multiple_context_messages_and_multiple_voice_pairs_share_one_grant() {
    let make = |id: &str, time, owner, text: &str| HistoryMessage {
        message_id: id.into(),
        contact_id: "contact-a".into(),
        timestamp: time,
        is_owner: owner,
        text: text.into(),
    };
    let messages = vec![
        make("q1", 1, false, "小明说你好"),
        make("r1", 2, true, "好呀"),
        make("q2", 3, false, "小明说再见"),
        make("r2", 4, true, "拜拜"),
        make("q3", 5, false, "今天有空吗"),
    ];
    let voice = OwnerVoice::from_history(&messages, "contact-a", 6, "有空");
    assert_eq!(voice.examples.len(), 2);
    let redactor = Redactor::new(KnownIdentifiers::new().with_name("小明"));
    let body = reply_body(&redactor, &messages[3..], Some(&voice), None, true).unwrap();
    assert!(body.has_current_owner());
    assert!(body.carries_exempted_original());
    assert!(body.as_str().contains("owner_voice"));
    assert!(body.as_str().contains("kind: 未指定"));
    assert!(!body.as_str().contains("小明"));
    assert!(body.as_str().contains("今天有空吗"));
    assert!(body.as_str().contains("target_source_message_id: q3"));
    assert!(body.as_str().contains("CURRENT_CONVERSATION"));
    assert!(body.as_str().contains("VOICE_EXAMPLES"));
    assert_eq!(body.as_str().matches("好呀").count(), 1);
    assert!(
        body.as_str().find("<<<VOICE_EXAMPLES").unwrap()
            < body.as_str().find("<<<CURRENT_CONVERSATION").unwrap()
    );
}
