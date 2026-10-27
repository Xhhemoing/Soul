use soul_draft::owner_voice::{HistoryMessage, OwnerVoice};
fn msg(id: &str, contact: &str, timestamp: i64, owner: bool, text: &str) -> HistoryMessage {
    HistoryMessage {
        message_id: id.into(),
        contact_id: contact.into(),
        timestamp,
        is_owner: owner,
        text: text.into(),
    }
}
#[test]
fn retrieval_is_strictly_before_cutoff_and_prefers_the_same_contact() {
    let history = vec![
        msg("q1", "a", 1, false, "吃饭吗"),
        msg("r1", "a", 2, true, "好呀"),
        msg("q2", "b", 3, false, "吃饭吗"),
        msg("r2", "b", 4, true, "走"),
        msg("q3", "a", 9, false, "吃饭吗"),
        msg("future", "a", 10, true, "秘密答案"),
    ];
    let voice = OwnerVoice::from_history(&history, "a", 10, "吃饭");
    assert_eq!(voice.examples.len(), 2);
    assert_eq!(voice.examples[0].reply.message_id, "r1");
    assert!(!voice
        .examples
        .iter()
        .any(|pair| pair.reply.message_id == "future"));
    assert_eq!(voice.style.sample_count, 2);
    assert_eq!(voice.style.median_length, Some(1.5));
}
#[test]
fn interleaved_contacts_are_paired_without_crossing_speakers() {
    let history = vec![
        msg("qa", "a", 1, false, "下午？"),
        msg("qb", "b", 2, false, "明天？"),
        msg("ra", "a", 3, true, "好！"),
        msg("rb", "b", 4, true, "嗯？"),
    ];
    let voice = OwnerVoice::from_history(&history, "a", 5, "下午");
    assert_eq!(voice.examples[0].received.message_id, "qa");
    assert_eq!(voice.examples[0].reply.message_id, "ra");
    assert_eq!(voice.style.question_rate, Some(0.5));
    assert_eq!(voice.style.exclamation_rate, Some(0.5));
}
#[test]
fn missing_history_preserves_missing_statistics() {
    let voice = OwnerVoice::from_history(&[], "a", 10, "你好");
    assert_eq!(voice.style.median_length, None);
    assert_eq!(voice.style.question_rate, None);
}
