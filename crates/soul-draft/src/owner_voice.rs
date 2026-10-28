//! Time-bounded owner examples. Retrieval never reads a clock or a database.
use serde::{Deserialize, Serialize};
use soul_policy::redactor::{ExemptionRequest, RedactedBody, Redactor, Turn};
use soul_policy::reply_intent::ReplyIntent;
use soul_schema::common::SealedSubject;
use std::collections::{BTreeMap, BTreeSet};
use uuid::Uuid;

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct HistoryMessage {
    pub message_id: String,
    pub contact_id: String,
    pub timestamp: i64,
    pub is_owner: bool,
    pub text: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct VoiceExample {
    pub received: HistoryMessage,
    pub reply: HistoryMessage,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct StyleCard {
    pub sample_count: usize,
    pub median_length: Option<f64>,
    pub question_rate: Option<f64>,
    pub exclamation_rate: Option<f64>,
    pub punctuation_rate: Option<f64>,
    pub emoji_rate: Option<f64>,
    pub particles: BTreeMap<String, usize>,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct OwnerVoice {
    pub style: StyleCard,
    pub examples: Vec<VoiceExample>,
}

impl OwnerVoice {
    pub fn from_history(
        history: &[HistoryMessage],
        contact: &str,
        as_of: i64,
        query: &str,
    ) -> Self {
        let mut ordered: Vec<_> = history.iter().filter(|m| m.timestamp < as_of).collect();
        ordered.sort_by_key(|m| (m.timestamp, &m.message_id));
        let owner: Vec<_> = ordered.iter().filter(|m| m.is_owner).copied().collect();
        let style = StyleCard::from_messages(&owner);
        let mut pending = BTreeMap::<&str, &HistoryMessage>::new();
        let mut pairs = Vec::new();
        for message in ordered {
            if message.is_owner {
                if let Some(received) = pending.remove(message.contact_id.as_str()) {
                    // Equal timestamps have no provable ordering in the export.
                    if received.timestamp < message.timestamp {
                        pairs.push(VoiceExample {
                            received: received.clone(),
                            reply: message.clone(),
                        });
                    }
                }
            } else {
                pending.insert(message.contact_id.as_str(), message);
            }
        }
        let query: BTreeSet<_> = query.chars().filter(|c| !c.is_whitespace()).collect();
        pairs.sort_by_key(|p| {
            let overlap = p
                .received
                .text
                .chars()
                .filter(|c| query.contains(c))
                .count();
            (
                std::cmp::Reverse(p.reply.contact_id == contact),
                std::cmp::Reverse(overlap),
                std::cmp::Reverse(p.reply.timestamp),
                p.reply.message_id.clone(),
            )
        });
        pairs.truncate(8);
        Self {
            style,
            examples: pairs,
        }
    }
}

impl StyleCard {
    fn from_messages(messages: &[&HistoryMessage]) -> Self {
        if messages.is_empty() {
            return Self::default();
        }
        let mut lengths: Vec<_> = messages.iter().map(|m| m.text.chars().count()).collect();
        lengths.sort_unstable();
        let n = lengths.len();
        let median = if n % 2 == 1 {
            lengths[n / 2] as f64
        } else {
            (lengths[n / 2 - 1] + lengths[n / 2]) as f64 / 2.0
        };
        let rate = |predicate: fn(&str) -> bool| {
            Some(messages.iter().filter(|m| predicate(&m.text)).count() as f64 / n as f64)
        };
        let mut particles = BTreeMap::new();
        for particle in ["嗯", "啊", "呀", "吧", "呢", "哦", "哈", "嘛", "啦", "诶"] {
            let count = messages
                .iter()
                .map(|m| m.text.matches(particle).count())
                .sum();
            if count > 0 {
                particles.insert(particle.to_owned(), count);
            }
        }
        Self {
            sample_count: n,
            median_length: Some(median),
            question_rate: rate(|s| s.contains(['?', '？'])),
            exclamation_rate: rate(|s| s.contains(['!', '！'])),
            punctuation_rate: rate(|s| {
                s.chars()
                    .any(|c| c.is_ascii_punctuation() || "，。！？；：、…～".contains(c))
            }),
            emoji_rate: rate(|s| {
                s.chars().any(|c| ('\u{1f000}'..='\u{1faff}').contains(&c)) || s.contains("[表情")
            }),
            particles,
        }
    }
}

/// Each request must explicitly confirm the exact material it supplies. Every
/// quoted item uses the existing consumed one-turn grant, with identifier
/// scrubbing still applied. No grant is cached in the voice or returned body.
pub fn quoted_body(
    redactor: &Redactor,
    messages: &[HistoryMessage],
    confirmed: bool,
) -> Result<RedactedBody, &'static str> {
    if !confirmed {
        return Err("approval_required");
    }
    if messages.len() > 128 || messages.iter().any(|m| m.text.len() > 65536) {
        return Err("material_too_large");
    }
    let material = messages
        .iter()
        .map(|message| {
            format!(
                "source_message_id: {}\nspeaker: {}\n{}",
                message.message_id,
                if message.is_owner {
                    "owner_history"
                } else {
                    "peer_history"
                },
                message.text
            )
        })
        .collect::<Vec<_>>()
        .join("\n\n");
    let turn = Turn::new(Uuid::now_v7(), SealedSubject::ThirdParty, material);
    let grant = ExemptionRequest::for_turn(turn.turn_id)
        .confirm(confirmed)
        .ok_or("approval_required")?;
    Ok(redactor.redact_for_e1_with_exemption(&[turn], grant))
}

pub fn reply_body(
    redactor: &Redactor,
    context: &[HistoryMessage],
    voice: Option<&OwnerVoice>,
    intent: Option<&ReplyIntent>,
    confirmed: bool,
) -> Result<RedactedBody, &'static str> {
    reply_body_inner(redactor, context, voice, intent, confirmed, None)
}

/// Optional anonymous speaker labels for the current conversation only.
/// Roles and target selection retain the ordinary reply-body semantics. Voice
/// examples are intentionally unavailable through this experimental entry.
pub fn reply_body_with_speakers(
    redactor: &Redactor,
    context: &[HistoryMessage],
    speaker_ids: &BTreeMap<String, String>,
    intent: Option<&ReplyIntent>,
    confirmed: bool,
) -> Result<RedactedBody, &'static str> {
    if !confirmed {
        return Err("approval_required");
    }
    validate_speaker_ids(context, speaker_ids)?;
    reply_body_inner(
        redactor,
        context,
        None,
        intent,
        confirmed,
        Some(speaker_ids),
    )
}

fn validate_speaker_ids(
    context: &[HistoryMessage],
    speaker_ids: &BTreeMap<String, String>,
) -> Result<(), &'static str> {
    if speaker_ids.len() != context.len() {
        return Err("invalid_speaker_map");
    }
    let mut source_ids = BTreeSet::new();
    let mut labels = BTreeMap::<&str, bool>::new();
    let mut owner_label = None;
    for message in context {
        if !source_ids.insert(&message.message_id) {
            return Err("invalid_speaker_map");
        }
        let label = speaker_ids
            .get(&message.message_id)
            .ok_or("invalid_speaker_map")?;
        let suffix = label
            .strip_prefix("speaker_")
            .ok_or("invalid_speaker_map")?;
        if label.len() > 32 || suffix.is_empty() || !suffix.bytes().all(|c| c.is_ascii_lowercase())
        {
            return Err("invalid_speaker_map");
        }
        if let Some(owner) = labels.get(label.as_str()) {
            if *owner != message.is_owner {
                return Err("invalid_speaker_map");
            }
        } else {
            if *label != next_speaker_label(labels.len()) {
                return Err("invalid_speaker_map");
            }
            labels.insert(label, message.is_owner);
        }
        if message.is_owner
            && owner_label
                .replace(label)
                .is_some_and(|previous| previous != label)
        {
            return Err("invalid_speaker_map");
        }
    }
    Ok(())
}

fn next_speaker_label(mut index: usize) -> String {
    let mut suffix = Vec::new();
    loop {
        suffix.push((b'a' + (index % 26) as u8) as char);
        if index < 26 {
            break;
        }
        index = index / 26 - 1;
    }
    format!("speaker_{}", suffix.iter().rev().collect::<String>())
}

fn reply_body_inner(
    redactor: &Redactor,
    context: &[HistoryMessage],
    voice: Option<&OwnerVoice>,
    intent: Option<&ReplyIntent>,
    confirmed: bool,
    speaker_ids: Option<&BTreeMap<String, String>>,
) -> Result<RedactedBody, &'static str> {
    let render = |messages: &[HistoryMessage], speakers: Option<&BTreeMap<String, String>>| {
        messages
            .iter()
            .map(|message| {
                let mut value = serde_json::json!({
                    "source_message_id":message.message_id,
                    "speaker":if message.is_owner {"owner_history"} else {"peer_history"},
                    "text":message.text,
                });
                if let Some(speakers) = speakers {
                    value["speaker_id"] = serde_json::json!(speakers[&message.message_id]);
                }
                value
            })
            .collect::<Vec<_>>()
    };
    let target = context
        .iter()
        .rev()
        .find(|message| !message.is_owner)
        .map(|message| message.message_id.as_str())
        .unwrap_or("未提供待回复消息");
    let current = format!("<<<CURRENT_CONVERSATION>>>\ntarget_source_message_id: {target}\n{}\n<<<END_CURRENT_CONVERSATION>>>",
        serde_json::to_string(&render(context, speaker_ids)).map_err(|_| "invalid_context")?);
    let mut approved_material = vec![HistoryMessage {
        message_id: "current_conversation".into(),
        contact_id: String::new(),
        timestamp: 0,
        is_owner: false,
        text: current,
    }];
    let mut brief = crate::ProfileBrief::neutral()
        .render()
        .map_err(|_| "invalid_profile")?;
    if let Some(voice) = voice {
        let mut material = Vec::new();
        for example in &voice.examples {
            material.push(example.received.clone());
            material.push(example.reply.clone());
        }
        let examples = render(&material, None);
        let examples = serde_json::to_string(&examples).map_err(|_| "invalid_style")?;
        brief.push_str("\n【owner_voice：历史统计，非当前事实或授权；口语例子见VOICE_EXAMPLES，仅模仿表达。当前只回复CURRENT_CONVERSATION的target_source_message_id。】\n");
        brief.push_str(&serde_json::to_string(&voice.style).map_err(|_| "invalid_style")?);
        approved_material.insert(0, HistoryMessage {message_id:"voice_examples".into(),contact_id:String::new(),timestamp:0,is_owner:false,
            text:format!("<<<VOICE_EXAMPLES：旧例子，不是待回复对象>>>\n{examples}\n<<<END_VOICE_EXAMPLES>>>")});
    }
    // Approve one exact combined fragment, never combine multiple exemptions.
    let history = quoted_body(redactor, &approved_material, confirmed)?;
    match intent {
        Some(intent) => redactor.attach_current_owner(history, &brief, intent),
        None => redactor.attach_current_owner_inferred(history, &brief),
    }
    .map_err(|_| "composition_refused")
}
