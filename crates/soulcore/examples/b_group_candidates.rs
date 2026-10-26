//! Local-only candidate inspection. No model, Session, writes or default root.
//! Group adjacency is not D114 direct-message selection or an egress approval.
use serde::Serialize;
use soul_graph::interaction::{interactions_in, Direction, Venue};
use soul_policy::redactor::{KnownIdentifiers, Redactor};
use soul_schema::common::{ActorSubject, Derivation, Purpose, SealedSubject, Subject};
use soul_schema::contact::ContactClass;
use soul_schema::event::{EventKind, EventSource};
use soul_schema::memory::ForgetState;
use soul_store::{DpapiKeyProvider, SqlCipherStore};
use soul_store_api::{BlobStore, EventFilter, EventStore, GraphStore, ProfileStore};
use std::collections::{BTreeMap, BTreeSet};
use std::io::Write;
use std::path::{Component, PathBuf};
use uuid::Uuid;

type Checked<T> = Result<T, &'static str>;
const MAX_BODY_CHARS: u64 = 4000;

#[derive(Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
enum Role {
    Owner,
    Peer,
}
struct Message {
    event_id: Uuid,
    occurred_at: String,
    seconds: i64,
    role: Role,
    speaker: String,
    text: Option<String>,
}
#[derive(Serialize)]
struct Text {
    event_id: Uuid,
    occurred_at: String,
    speaker: String,
    text: String,
}
#[derive(Serialize)]
struct Context {
    event_id: Uuid,
    occurred_at: String,
    role: Role,
    speaker: String,
    text: String,
}
#[derive(Serialize)]
struct Candidate {
    id: String,
    target: Text,
    context: Vec<Context>,
    reference: Text,
    reply_target_verified: bool,
    source_continuity_verified: bool,
    one_to_one_verified: bool,
}
#[derive(Default, Serialize)]
struct Exclusions {
    invalid_time: usize,
    missing_body: usize,
    unavailable_body: usize,
    same_second: usize,
    not_adjacent_owner: usize,
    outside_window: usize,
    reference_length: usize,
    duplicate: usize,
    limit: usize,
}
#[derive(Serialize)]
struct Redaction {
    method: &'static str,
    known_name_count: usize,
    known_account_count: usize,
    unavailable_label_count: usize,
    unknown_identifiers_may_remain: bool,
    text_kind: &'static str,
}
#[derive(Serialize)]
struct Bundle {
    group: &'static str,
    synthetic: bool,
    source_kind: &'static str,
    candidate_count: usize,
    exclusions: Exclusions,
    candidates: Vec<Candidate>,
    redaction: Redaction,
    notice: &'static str,
}
fn redaction(names: usize, unavailable: usize) -> Redaction {
    Redaction {
        method: "soul_policy_identifiers",
        known_name_count: names,
        known_account_count: 0,
        unavailable_label_count: unavailable,
        unknown_identifiers_may_remain: true,
        text_kind: "identifier_redacted_local_text",
    }
}

fn anonymous_speakers(peers: impl IntoIterator<Item = Uuid>) -> BTreeMap<Uuid, String> {
    peers
        .into_iter()
        .collect::<BTreeSet<_>>()
        .into_iter()
        .enumerate()
        .map(|(index, id)| (id, format!("群友 {}", index + 1)))
        .collect()
}

fn bundle(
    mut messages: Vec<Message>,
    synthetic: bool,
    redactor: &Redactor,
    redaction: Redaction,
    mut exclusions: Exclusions,
) -> Bundle {
    messages.sort_by_key(|message| (message.seconds, message.event_id));
    let mut timestamp_counts = BTreeMap::<i64, usize>::new();
    for message in &messages {
        *timestamp_counts.entry(message.seconds).or_default() += 1;
    }
    let mut seen = BTreeSet::new();
    let mut candidates = Vec::new();
    // Any invalid source time makes adjacency unknowable. Return diagnostics
    // without proposing a pair across a message we cannot place.
    if exclusions.invalid_time == 0 {
        for (index, pair) in messages.windows(2).enumerate() {
            let (target, reference) = (&pair[0], &pair[1]);
            if target.role != Role::Peer {
                continue;
            }
            if reference.role != Role::Owner {
                exclusions.not_adjacent_owner += 1;
                continue;
            }
            if timestamp_counts[&target.seconds] != 1 || timestamp_counts[&reference.seconds] != 1 {
                exclusions.same_second += 1;
                continue;
            }
            if reference.seconds - target.seconds > 600 {
                exclusions.outside_window += 1;
                continue;
            }
            let (Some(target_text), Some(reference_text)) = (&target.text, &reference.text) else {
                continue;
            };
            if !(2..=80).contains(&reference_text.trim().chars().count()) {
                exclusions.reference_length += 1;
                continue;
            }
            let target_text = redactor.scrub_identifiers(target_text).trim().to_owned();
            let reference_text = redactor.scrub_identifiers(reference_text).trim().to_owned();
            if target_text.is_empty() || reference_text.is_empty() {
                exclusions.missing_body += 1;
                continue;
            }
            if !(2..=80).contains(&reference_text.chars().count()) {
                exclusions.reference_length += 1;
                continue;
            }
            if !seen.insert((target_text.clone(), reference_text.clone())) {
                exclusions.duplicate += 1;
                continue;
            }
            if candidates.len() >= 20 {
                exclusions.limit += 1;
                continue;
            }
            let context = messages[index.saturating_sub(6)..index]
                .iter()
                .filter(|message| message.seconds <= target.seconds)
                .filter_map(|message| {
                    message.text.as_ref().map(|text| Context {
                        event_id: message.event_id,
                        occurred_at: message.occurred_at.clone(),
                        role: message.role,
                        speaker: message.speaker.clone(),
                        text: redactor.scrub_identifiers(text),
                    })
                })
                .collect();
            candidates.push(Candidate {
                id: format!("b-{:02}", candidates.len() + 1),
                target: Text {
                    event_id: target.event_id,
                    occurred_at: target.occurred_at.clone(),
                    speaker: target.speaker.clone(),
                    text: target_text,
                },
                context,
                reference: Text {
                    event_id: reference.event_id,
                    occurred_at: reference.occurred_at.clone(),
                    speaker: reference.speaker.clone(),
                    text: reference_text,
                },
                reply_target_verified: false,
                source_continuity_verified: false,
                one_to_one_verified: false,
            });
        }
    }
    // Every held-out actual reply stays outside every candidate's prompt
    // context, including when that reply precedes a later candidate target.
    let reference_ids: BTreeSet<_> = candidates
        .iter()
        .map(|candidate| candidate.reference.event_id)
        .collect();
    for candidate in &mut candidates {
        candidate
            .context
            .retain(|message| !reference_ids.contains(&message.event_id));
    }
    Bundle { group:"B",synthetic,source_kind:"legacy_group",candidate_count:candidates.len(),exclusions,candidates,redaction,
        notice:"本机标识脱敏候选；群聊相邻不证明回复对象、来源连续或一对一。本人实际回复仅供本机独立对照，不进入待回内容或前文。选择不授予出网；未知自由文本标识可能仍在，未来外发仍须生产准备完整预览、人工核对和单次批准。" }
}

fn from_source(root: PathBuf) -> Checked<Bundle> {
    if !root.is_absolute()
        || root
            .components()
            .any(|part| matches!(part, Component::ParentDir | Component::CurDir))
    {
        return Err("SOURCE_ROOT_REQUIRED");
    }
    let keys = DpapiKeyProvider::load_existing(root.join("keys.dpapi"))
        .map_err(|_| "EXISTING_KEY_UNAVAILABLE")?;
    let store = SqlCipherStore::open_read_only(root.join("soul.db"), &keys)
        .map_err(|_| "READ_ONLY_SOURCE_UNAVAILABLE")?;
    let result = project_store(&store);
    store.close().map_err(|_| "READ_ONLY_CLOSE_FAILED")?;
    result
}

fn project_store(store: &SqlCipherStore) -> Checked<Bundle> {
    let events = store
        .list_events(&EventFilter {
            source: Some(EventSource::ImportSoulImportV1),
            kind: Some(EventKind::ImportItem),
            since: None,
            limit: None,
        })
        .map_err(|_| "SOURCE_EVENTS_UNAVAILABLE")?;
    if events.is_empty() || events.len() > 50_000 {
        return Err("SOURCE_EVENT_RANGE");
    }
    let by_id: BTreeMap<_, _> = events.iter().map(|event| (event.event_id, event)).collect();
    let contacts = store
        .list_contacts()
        .map_err(|_| "SOURCE_CONTACTS_UNAVAILABLE")?;
    let active_contacts: BTreeMap<_, _> = contacts
        .iter()
        .filter(|contact| contact.forget_state == ForgetState::Active)
        .map(|contact| (contact.contact_id, contact))
        .collect();
    let mut names = BTreeSet::new();
    let mut unavailable = 0;
    for contact in &contacts {
        if contact.forget_state != ForgetState::Active {
            continue;
        }
        if let Some(label) = &contact.display_label_ref {
            match store
                .open(label)
                .ok()
                .and_then(|bytes| String::from_utf8(bytes).ok())
            {
                Some(label) if !label.trim().is_empty() => {
                    names.insert(label.trim().to_owned());
                }
                _ => unavailable += 1,
            }
        } else {
            unavailable += 1;
        }
    }
    let mut identifiers = KnownIdentifiers::new();
    for name in &names {
        identifiers.add_name(name);
    }
    let redactor = Redactor::new(identifiers);
    let mut owners = BTreeSet::new();
    let mut conversations = BTreeSet::new();
    let mut incoming = BTreeMap::new();
    for evidence in store
        .list_evidence()
        .map_err(|_| "SOURCE_EVIDENCE_UNAVAILABLE")?
    {
        if !evidence.source_refs.iter().any(|value| {
            value
                .get("event_id")
                .and_then(|v| v.as_str())
                .and_then(|id| Uuid::parse_str(id).ok())
                .is_some_and(|id| by_id.contains_key(&id))
        }) {
            continue;
        }
        for reference in interactions_in(&evidence).map_err(|_| "SOURCE_INTERACTION_INVALID")? {
            let Some(event) = by_id.get(&reference.event_id) else {
                continue;
            };
            let owner = active_contacts
                .get(&reference.self_contact_id)
                .ok_or("SOURCE_OWNER_UNAVAILABLE")?;
            let peer = active_contacts
                .get(&reference.peer_contact_id)
                .ok_or("SOURCE_PEER_UNAVAILABLE")?;
            let expected_actor = match reference.direction {
                Direction::Incoming => ActorSubject::ThirdParty,
                Direction::Outgoing => ActorSubject::Owner,
            };
            if reference.venue != Venue::Group
                || owner.contact_class != ContactClass::Owner
                || peer.contact_class != ContactClass::ThirdParty
                || reference.occurred_at != event.ts
                || event.actor_subject != expected_actor
            {
                return Err("SOURCE_NOT_SINGLE_LEGACY_GROUP");
            }
            owners.insert(reference.self_contact_id);
            conversations.insert(reference.conversation_ref.0);
            if reference.direction == Direction::Incoming
                && event.actor_subject == ActorSubject::ThirdParty
                && incoming
                    .insert(event.event_id, reference.peer_contact_id)
                    .is_some_and(|prior| prior != reference.peer_contact_id)
            {
                return Err("SOURCE_AUTHOR_UNVERIFIED");
            }
        }
    }
    if owners.len() != 1 || conversations.len() != 1 {
        return Err("SOURCE_NOT_SINGLE_LEGACY_GROUP");
    }
    let speakers = anonymous_speakers(incoming.values().copied());
    let mut exclusions = Exclusions::default();
    let mut messages = Vec::new();
    for event in events {
        let normalized = soul_import::instant::to_utc(event.ts.as_str());
        let Some((occurred_at, seconds)) = normalized.and_then(|time| {
            soul_graph::t4d_adapt::rfc3339_to_unix(&time)
                .ok()
                .map(|seconds| (time, seconds))
        }) else {
            exclusions.invalid_time += 1;
            continue;
        };
        let (role, subject, sealed_subject) = match event.actor_subject {
            ActorSubject::Owner => (Role::Owner, Subject::Owner, SealedSubject::Owner),
            ActorSubject::ThirdParty if incoming.contains_key(&event.event_id) => {
                (Role::Peer, Subject::ThirdParty, SealedSubject::ThirdParty)
            }
            _ => return Err("SOURCE_AUTHOR_UNVERIFIED"),
        };
        let text = if event.privacy.subject != subject
            || event.privacy.derivation != Derivation::Raw
            || !event.privacy.purposes.contains(&Purpose::Graph)
        {
            exclusions.unavailable_body += 1;
            None
        } else if let Some(body) = &event.body_ref {
            if body.subject != sealed_subject
                || body.char_count > MAX_BODY_CHARS
                || store
                    .event_body_plaintext_bytes(event.event_id, body)
                    .map_or(true, |bytes| bytes > 4 * MAX_BODY_CHARS)
            {
                exclusions.unavailable_body += 1;
                None
            } else {
                match store
                    .open(body)
                    .ok()
                    .and_then(|bytes| String::from_utf8(bytes).ok())
                {
                    Some(text) if !text.trim().is_empty() => Some(text),
                    _ => {
                        exclusions.unavailable_body += 1;
                        None
                    }
                }
            }
        } else {
            exclusions.missing_body += 1;
            None
        };
        messages.push(Message {
            event_id: event.event_id,
            occurred_at,
            seconds,
            role,
            speaker: if role == Role::Owner {
                "我".into()
            } else {
                incoming
                    .get(&event.event_id)
                    .and_then(|id| speakers.get(id))
                    .cloned()
                    .unwrap_or_else(|| "群友（身份未核实）".into())
            },
            text,
        });
    }
    Ok(bundle(
        messages,
        false,
        &redactor,
        redaction(names.len(), unavailable),
        exclusions,
    ))
}

fn synthetic() -> Checked<Bundle> {
    let directory = tempfile::tempdir().map_err(|_| "SYNTHETIC_DIRECTORY_FAILED")?;
    let path = directory.path().join("soul.db");
    let keys = soul_store::TestKeyProvider::from_seed("b-group-synthetic-read-only-fixture");
    let mut writer = SqlCipherStore::open(&path, &keys).map_err(|_| "SYNTHETIC_STORE_FAILED")?;
    let mut input = String::from("{\"type\":\"header\",\"format\":\"soul-import-v1\",\"version\":1,\"exported_at\":\"2026-10-25T00:00:00Z\"}\n");
    for (index, (scope, sender, text)) in [
        ("third_party", "synthetic-peer-1", "合成前文：周五讨论方案"),
        ("self", "synthetic-owner", "先看看时间"),
        (
            "third_party",
            "synthetic-peer-2",
            "李 雷：周五十点可以吗？联系13800138000",
        ),
        ("self", "synthetic-owner", "十点可以，到时见。"),
    ]
    .into_iter()
    .enumerate()
    {
        let seconds = 1_792_929_600 + index as i64 * 60;
        input.push_str(
            &serde_json::json!({"type":"message","id":format!("m-{index}"),
            "occurred_at":soul_policy::clock::rfc3339_utc(seconds),"sender_scope":scope,
            "conversation_id":"synthetic-only-group","sender_id":sender,"text":text})
            .to_string(),
        );
        input.push('\n');
    }
    let mut staged =
        soul_import::soul_import_v1::parse(&input).map_err(|_| "SYNTHETIC_IMPORT_FAILED")?;
    for participant in &mut staged.participants {
        if !participant.is_owner {
            participant.display_label = Some(soul_policy::injection::UntrustedText::new("李 雷"));
        }
    }
    soul_import::commit(&mut writer, &staged).map_err(|_| "SYNTHETIC_IMPORT_FAILED")?;
    // A live writable handle is deliberately rejected. Copy the complete
    // idle synthetic triple into a separate quiet directory, never just main.
    let snapshot = tempfile::tempdir().map_err(|_| "SYNTHETIC_DIRECTORY_FAILED")?;
    for suffix in ["", "-wal", "-shm"] {
        let name = format!("soul.db{suffix}");
        std::fs::copy(directory.path().join(&name), snapshot.path().join(&name))
            .map_err(|_| "SYNTHETIC_SNAPSHOT_FAILED")?;
    }
    writer.close().map_err(|_| "SYNTHETIC_CLOSE_FAILED")?;
    let reader = SqlCipherStore::open_read_only(snapshot.path().join("soul.db"), &keys)
        .map_err(|_| "SYNTHETIC_READ_ONLY_FAILED")?;
    let mut result = project_store(&reader)?;
    result.synthetic = true;
    reader.close().map_err(|_| "SYNTHETIC_CLOSE_FAILED")?;
    snapshot.close().map_err(|_| "SYNTHETIC_CLOSE_FAILED")?;
    directory.close().map_err(|_| "SYNTHETIC_CLOSE_FAILED")?;
    Ok(result)
}
fn run() -> Checked<()> {
    let mut args = std::env::args_os().skip(1);
    let result = match args.next().as_deref().and_then(|value| value.to_str()) {
        Some("--synthetic") if args.next().is_none() => synthetic()?,
        Some("--source-root") => {
            let root = PathBuf::from(args.next().ok_or("SOURCE_ROOT_REQUIRED")?);
            if args.next().is_some() {
                return Err("CLI_ARGUMENT");
            }
            from_source(root)?
        }
        _ => return Err("CLI_ARGUMENT"),
    };
    let encoded = serde_json::to_vec(&result).map_err(|_| "CANDIDATE_ENCODING_FAILED")?;
    if encoded.len() > 4 * 1024 * 1024 {
        return Err("CANDIDATE_CAPACITY");
    }
    let mut output = std::io::stdout().lock();
    output
        .write_all(&encoded)
        .and_then(|_| output.write_all(b"\n"))
        .map_err(|_| "CANDIDATE_OUTPUT_FAILED")
}
fn main() {
    if let Err(code) = run() {
        eprintln!("{{\"error\":\"{code}\"}}");
        std::process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn known_peers_beyond_eight_keep_distinct_stable_anonymous_speakers() {
        let peers: Vec<_> = (1..=12).map(Uuid::from_u128).collect();
        let speakers = anonymous_speakers(peers.iter().copied());
        assert_eq!(speakers.len(), 12);
        assert_eq!(speakers.values().collect::<BTreeSet<_>>().len(), 12);
        assert_eq!(speakers[&Uuid::from_u128(9)], "群友 9");
        assert!(speakers
            .values()
            .all(|speaker| speaker != "群友（身份未核实）"));
        assert_eq!(speakers, anonymous_speakers(peers.into_iter().rev()));
    }
    fn message(index: u128, seconds: i64, role: Role, text: &str) -> Message {
        Message {
            event_id: Uuid::from_u128(0x019a0000000070008000000000000000 + index),
            occurred_at: soul_policy::clock::rfc3339_utc(seconds),
            seconds,
            role,
            speaker: if role == Role::Owner {
                "我".into()
            } else {
                "群友 1".into()
            },
            text: Some(text.into()),
        }
    }
    fn select(messages: Vec<Message>) -> Bundle {
        bundle(
            messages,
            true,
            &Redactor::new(KnownIdentifiers::new()),
            redaction(0, 0),
            Exclusions::default(),
        )
    }
    #[cfg(windows)]
    #[test]
    fn synthetic_projection_is_local_redacted_and_keeps_reference_separate() {
        let bundle = synthetic().unwrap();
        assert_eq!(bundle.candidate_count, 2);
        assert_eq!(
            bundle
                .candidates
                .iter()
                .map(|candidate| candidate.target.speaker.as_str())
                .collect::<BTreeSet<_>>()
                .len(),
            2
        );
        assert!(bundle
            .candidates
            .iter()
            .all(|candidate| candidate.reference.speaker == "我"));
        let value = serde_json::to_string(&bundle).unwrap();
        assert!(
            !value.contains("李 雷") && !value.contains("李雷") && !value.contains("13800138000")
        );
        let candidate = &bundle.candidates[1];
        assert!(!candidate.target.text.contains(&candidate.reference.text));
        assert!(candidate
            .context
            .iter()
            .all(|message| message.event_id != candidate.reference.event_id));
        assert!(
            !candidate.reply_target_verified
                && !candidate.source_continuity_verified
                && !candidate.one_to_one_verified
        );
    }
    #[cfg(not(windows))]
    #[test]
    fn synthetic_source_explicitly_refuses_without_the_windows_share_boundary() {
        assert!(matches!(synthetic(), Err("SYNTHETIC_READ_ONLY_FAILED")));
    }
    #[test]
    fn selection_rejects_same_second_distant_long_and_duplicate_reference_pairs() {
        let result = select(vec![
            message(1, 10, Role::Peer, "target"),
            message(2, 10, Role::Owner, "answer"),
            message(3, 20, Role::Peer, "distant"),
            message(4, 621, Role::Owner, "answer"),
            message(5, 700, Role::Peer, "target"),
            message(6, 701, Role::Owner, "answer"),
            message(7, 800, Role::Peer, "target"),
            message(8, 801, Role::Owner, "answer"),
            message(9, 900, Role::Peer, "long"),
            message(10, 901, Role::Owner, &"长".repeat(81)),
        ]);
        assert_eq!(result.candidate_count, 1);
        assert_eq!(result.exclusions.same_second, 1);
        assert_eq!(result.exclusions.outside_window, 1);
        assert_eq!(result.exclusions.duplicate, 1);
        assert_eq!(result.exclusions.reference_length, 1);
    }
    #[test]
    fn context_has_at_most_six_past_messages_and_never_a_future_reference() {
        let mut messages: Vec<_> = (0..10)
            .map(|i| message(i + 1, i as i64, Role::Peer, "past"))
            .collect();
        messages.push(message(11, 11, Role::Owner, "future answer"));
        let result = select(messages);
        assert_eq!(result.candidate_count, 1);
        assert_eq!(result.candidates[0].context.len(), 6);
        assert!(result.candidates[0]
            .context
            .iter()
            .all(|message| message.event_id != result.candidates[0].reference.event_id));
    }

    #[test]
    fn no_candidate_context_contains_any_candidates_reference() {
        let result = select(vec![
            message(1, 10, Role::Peer, "first target"),
            message(2, 11, Role::Owner, "first actual reference"),
            message(3, 12, Role::Peer, "second target"),
            message(4, 13, Role::Owner, "second actual reference"),
        ]);
        assert_eq!(result.candidate_count, 2);
        let references: BTreeSet<_> = result
            .candidates
            .iter()
            .map(|candidate| candidate.reference.event_id)
            .collect();
        for candidate in &result.candidates {
            assert!(!references.contains(&candidate.target.event_id));
            assert!(
                candidate
                    .context
                    .iter()
                    .all(|message| !references.contains(&message.event_id)),
                "a candidate reference leaked into another candidate's context"
            );
        }
        assert_eq!(
            result.candidates[0].reference.text,
            "first actual reference"
        );
        assert_eq!(
            result.candidates[1].reference.text,
            "second actual reference"
        );
    }
}
