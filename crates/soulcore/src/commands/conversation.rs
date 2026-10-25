//! Indexed one-to-one conversations. Metadata browsing grants no body egress.
use super::session::SessionRefusal;
use super::sources::EvidenceEventAvailability;
use serde::{Deserialize, Serialize};
use soul_graph::interaction::Direction;
use soul_schema::common::{ActorSubject, Derivation, Purpose, SealedSubject, Subject};
use soul_schema::contact::{ContactClass, SoulContact};
use soul_schema::event::{EventKind, EventSource, SoulEvent};
use soul_schema::memory::ForgetState;
use soul_store::SqlCipherStore;
use soul_store_api::import::{
    ImportIndexStore, ImportMessageIdentity, ImportNamespace, ImportNamespaceState,
    ImportSourceKind,
};
use soul_store_api::{BlobStore, EventStore, GraphStore};
use std::collections::{BTreeMap, BTreeSet};
use uuid::Uuid;

const MAX_IDENTITIES: usize = 50_000;
const MAX_IDENTITY_BYTES: u64 = 64 * 1024;
const NOTICE: &str = "仅浏览当前已索引的一对一会话；按时间和本机事件编号排序，不代表完整外部历史。本地查看不授予原文出网。";

pub(super) fn changed() -> SessionRefusal {
    SessionRefusal {
        reason_code: "CONVERSATION_SOURCE_UNAVAILABLE".to_owned(),
        explanation: "会话来源无法完整核对、已变更或已遗忘。请重新选择；没有读取或发送失效片段。"
            .to_owned(),
    }
}
fn limit(value: Option<usize>) -> Result<usize, SessionRefusal> {
    let value = value.unwrap_or(20);
    if !(1..=50).contains(&value) {
        return Err(changed());
    }
    Ok(value)
}

#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ConversationKey {
    pub namespace_id: Uuid,
    pub conversation_ref: String,
}
#[derive(Debug, Default, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ConversationsRequest {
    pub namespace_id: Option<Uuid>,
    pub after: Option<String>,
    pub limit: Option<usize>,
}
#[derive(Clone, Serialize)]
pub struct ConversationSummary {
    pub conversation: ConversationKey,
    pub source: ImportSourceKind,
    pub peer_contact_id: Uuid,
    pub peer_label: String,
    pub message_count: usize,
    pub last_occurred_at: String,
}
impl std::fmt::Debug for ConversationSummary {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("ConversationSummary")
            .field("conversation", &self.conversation)
            .finish_non_exhaustive()
    }
}
#[derive(Debug, Serialize)]
pub struct ConversationsView {
    pub conversations: Vec<ConversationSummary>,
    pub next_cursor: Option<String>,
    pub notice: String,
}
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ConversationTimelineRequest {
    pub conversation: ConversationKey,
    pub after_event_id: Option<Uuid>,
    pub limit: Option<usize>,
}
#[derive(Debug, Serialize)]
pub struct ConversationMessageMetadata {
    pub event_id: Uuid,
    pub occurred_at: String,
    pub direction: Direction,
    pub body_chars: Option<u64>,
    pub availability: EvidenceEventAvailability,
}
#[derive(Debug, Serialize)]
pub struct ConversationTimelineView {
    pub conversation: ConversationKey,
    pub messages: Vec<ConversationMessageMetadata>,
    pub next_after_event_id: Option<Uuid>,
    pub notice: String,
}
#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ConversationSegmentRequest {
    pub conversation: ConversationKey,
    pub target_event_id: Uuid,
    pub preceding: Option<usize>,
}
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ConversationDraftRequest {
    pub selection_id: Uuid,
    #[serde(default)]
    pub include_original: bool,
    pub intent: Option<super::draft::ReplyIntent>,
}
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ConversationLocalDraftRequest {
    pub selection_id: Uuid,
}
#[derive(Clone, PartialEq, Eq, Serialize)]
pub struct ConversationSegmentMessage {
    pub event_id: Uuid,
    pub occurred_at: String,
    pub direction: Direction,
    pub body: String,
}
impl std::fmt::Debug for ConversationSegmentMessage {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("ConversationSegmentMessage")
            .field("event_id", &self.event_id)
            .finish_non_exhaustive()
    }
}
#[derive(Debug, Clone, Serialize)]
pub struct ConversationSegmentView {
    pub selection_id: Uuid,
    pub namespace_id: Uuid,
    pub source: ImportSourceKind,
    pub contact_id: Uuid,
    pub target_event_id: Uuid,
    pub messages: Vec<ConversationSegmentMessage>,
    pub message_count: usize,
    pub total_chars: usize,
    pub notice: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
struct Message {
    identity: ImportMessageIdentity,
    event: SoulEvent,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub(super) struct Conversation {
    key: ConversationKey,
    namespace: ImportNamespace,
    owner: SoulContact,
    peer: SoulContact,
    messages: Vec<Message>,
}
#[derive(Clone)]
pub(super) struct SegmentSelection {
    conversation: Conversation,
    request: ConversationSegmentRequest,
    pub view: ConversationSegmentView,
}
impl std::fmt::Debug for SegmentSelection {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("SegmentSelection")
            .field("selection_id", &self.view.selection_id)
            .finish_non_exhaustive()
    }
}

fn direction(identity: &ImportMessageIdentity) -> Direction {
    if identity.is_owner {
        Direction::Outgoing
    } else {
        Direction::Incoming
    }
}

/// Full namespace identity scan, without opening message bodies. An unreadable
/// identity cannot be skipped: its conversation membership cannot be known.
fn catalog(
    store: &SqlCipherStore,
    namespace_filter: Option<Uuid>,
) -> Result<Vec<Conversation>, SessionRefusal> {
    let namespaces = store
        .import_namespace_candidates(namespace_filter, MAX_IDENTITY_BYTES)
        .map_err(|_| changed())?;
    let mut conversations = Vec::new();
    let mut visited = 0usize;
    for namespace in namespaces
        .into_iter()
        .filter(|ns| namespace_filter.map_or(true, |id| id == ns.namespace_id))
    {
        if namespace.state != ImportNamespaceState::Active {
            if namespace_filter.is_some() {
                return Err(changed());
            }
            continue;
        }
        let owner = store
            .get_contact(namespace.owner_contact_id.ok_or_else(changed)?)
            .map_err(|_| changed())?;
        if owner.contact_class != ContactClass::Owner || owner.forget_state != ForgetState::Active {
            return Err(changed());
        }
        let mut grouped: BTreeMap<String, Vec<Message>> = BTreeMap::new();
        let mut after = None;
        loop {
            let batch = store
                .import_message_candidates(namespace.namespace_id, after, 256)
                .map_err(|_| changed())?;
            if batch.is_empty() {
                break;
            }
            for candidate in &batch {
                visited += 1;
                if visited > MAX_IDENTITIES {
                    return Err(SessionRefusal {
                        reason_code: "CONVERSATION_CAPACITY_EXCEEDED".to_owned(),
                        explanation:
                            "当前来源索引超过本机会话浏览容量（50000条）；未返回截短的会话或片段。"
                                .to_owned(),
                    });
                }
                let (identity, actual_namespace) = store
                    .import_source_for_event(candidate.event_id, MAX_IDENTITY_BYTES)
                    .map_err(|_| changed())?
                    .ok_or_else(changed)?;
                if &identity != candidate || actual_namespace != namespace {
                    return Err(changed());
                }
                let reference = soul_import::indexed::message_conversation_ref(
                    store,
                    namespace.source,
                    &identity,
                )
                .map_err(|_| changed())?;
                let event = store.get_event(identity.event_id).map_err(|_| changed())?;
                grouped
                    .entry(reference.as_str().to_owned())
                    .or_default()
                    .push(Message { identity, event });
            }
            after = batch.last().map(|entry| entry.identity_id);
            if batch.len() < 256 {
                break;
            }
        }
        for (reference, mut messages) in grouped {
            // Validate all current batches together; a second peer invalidates
            // an apparently-direct conversation even if each import was direct.
            let peers: BTreeSet<_> = messages
                .iter()
                .filter(|m| !m.identity.is_owner)
                .map(|m| m.identity.sender_contact_id)
                .collect();
            if peers.len() != 1 || messages.iter().any(|m| m.identity.group) {
                continue;
            }
            let peer = store
                .get_contact(*peers.iter().next().ok_or_else(changed)?)
                .map_err(|_| changed())?;
            if peer.contact_class != ContactClass::ThirdParty
                || peer.forget_state != ForgetState::Active
            {
                return Err(changed());
            }
            for message in &messages {
                verify_message(store, &namespace, &owner, &peer, message)?;
            }
            messages.sort_by(|a, b| {
                a.event
                    .ts
                    .as_str()
                    .cmp(b.event.ts.as_str())
                    .then_with(|| a.event.event_id.cmp(&b.event.event_id))
            });
            conversations.push(Conversation {
                key: ConversationKey {
                    namespace_id: namespace.namespace_id,
                    conversation_ref: reference,
                },
                namespace: namespace.clone(),
                owner: owner.clone(),
                peer,
                messages,
            });
        }
    }
    conversations.sort_by(|a, b| a.key.cmp(&b.key));
    Ok(conversations)
}

fn verify_message(
    store: &SqlCipherStore,
    namespace: &ImportNamespace,
    owner: &SoulContact,
    peer: &SoulContact,
    message: &Message,
) -> Result<(), SessionRefusal> {
    let identity = &message.identity;
    let event = &message.event;
    let sender = if identity.is_owner {
        owner.contact_id
    } else {
        peer.contact_id
    };
    let subject = if identity.is_owner {
        Subject::Owner
    } else {
        Subject::ThirdParty
    };
    let actor = if identity.is_owner {
        ActorSubject::Owner
    } else {
        ActorSubject::ThirdParty
    };
    let source = match namespace.source {
        ImportSourceKind::SoulImportV1 => EventSource::ImportSoulImportV1,
        ImportSourceKind::TelegramDesktop => EventSource::ImportTelegramDesktop,
    };
    // Both importers write the authoritative whole-second UTC form. Refuse
    // altered/noncanonical rows rather than comparing offset strings as time.
    if soul_import::instant::to_utc(event.ts.as_str()).as_deref() != Some(event.ts.as_str()) {
        return Err(changed());
    }
    if event.event_id != identity.event_id
        || identity.sender_contact_id != sender
        || event.kind != EventKind::ImportItem
        || event.source != source
        || event.actor_subject != actor
        || event.privacy.subject != subject
        || event.privacy.derivation != Derivation::Raw
        || !event.privacy.purposes.contains(&Purpose::Graph)
        || !store
            .import_contact_keys(sender)
            .map_err(|_| changed())?
            .contains(&identity.content_key_id)
    {
        return Err(changed());
    }
    if let Some(body) = &event.body_ref {
        if body.content_key_id != identity.content_key_id
            || body.subject
                != if identity.is_owner {
                    SealedSubject::Owner
                } else {
                    SealedSubject::ThirdParty
                }
        {
            return Err(changed());
        }
        // Validate the AEAD field/row binding and actual ciphertext length
        // without opening prose, as on the D77 viewer path.
        store
            .event_body_plaintext_bytes(event.event_id, body)
            .map_err(|_| changed())?;
    }
    Ok(())
}

fn find(store: &SqlCipherStore, key: &ConversationKey) -> Result<Conversation, SessionRefusal> {
    catalog(store, Some(key.namespace_id))?
        .into_iter()
        .find(|conversation| &conversation.key == key)
        .ok_or_else(changed)
}
fn cursor(key: &ConversationKey) -> String {
    format!("{}:{}", key.namespace_id, key.conversation_ref)
}
pub(super) fn list(
    store: &SqlCipherStore,
    request: &ConversationsRequest,
) -> Result<ConversationsView, SessionRefusal> {
    let page_size = limit(request.limit)?;
    let all = catalog(store, request.namespace_id)?;
    let start = match &request.after {
        Some(after) => {
            all.iter()
                .position(|conversation| cursor(&conversation.key) == *after)
                .ok_or_else(changed)?
                + 1
        }
        None => 0,
    };
    let end = (start + page_size).min(all.len());
    let mut result = Vec::new();
    for conversation in &all[start..end] {
        // Match the graph's bounded identifier hint; browsing does not open
        // labels or message bodies merely to render a conversation row.
        let hint = conversation
            .peer
            .identifiers
            .as_ref()
            .and_then(|ids| ids.first())
            .map(|id| id.value_hash.as_str().to_owned())
            .unwrap_or_else(|| conversation.peer.contact_id.to_string());
        let peer_label = format!("联系人 {}", hint.chars().take(8).collect::<String>());
        result.push(ConversationSummary {
            conversation: conversation.key.clone(),
            source: conversation.namespace.source,
            peer_contact_id: conversation.peer.contact_id,
            peer_label,
            message_count: conversation.messages.len(),
            last_occurred_at: conversation
                .messages
                .last()
                .ok_or_else(changed)?
                .event
                .ts
                .as_str()
                .to_owned(),
        });
    }
    Ok(ConversationsView {
        conversations: result,
        next_cursor: if end < all.len() {
            Some(cursor(&all[end - 1].key))
        } else {
            None
        },
        notice: NOTICE.to_owned(),
    })
}
pub(super) fn timeline(
    store: &SqlCipherStore,
    request: &ConversationTimelineRequest,
) -> Result<ConversationTimelineView, SessionRefusal> {
    let conversation = find(store, &request.conversation)?;
    let page_size = limit(request.limit)?;
    let start = match request.after_event_id {
        Some(id) => {
            conversation
                .messages
                .iter()
                .position(|message| message.event.event_id == id)
                .ok_or_else(changed)?
                + 1
        }
        None => 0,
    };
    let end = (start + page_size).min(conversation.messages.len());
    let messages = conversation.messages[start..end]
        .iter()
        .map(|message| ConversationMessageMetadata {
            event_id: message.event.event_id,
            occurred_at: message.event.ts.as_str().to_owned(),
            direction: direction(&message.identity),
            body_chars: message.event.body_ref.as_ref().map(|body| body.char_count),
            availability: match &message.event.body_ref {
                None => EvidenceEventAvailability::NoBody,
                Some(body) if body.char_count > 4000 => EvidenceEventAvailability::TooLarge,
                Some(_) => EvidenceEventAvailability::Available,
            },
        })
        .collect();
    Ok(ConversationTimelineView {
        conversation: conversation.key,
        messages,
        next_after_event_id: if end < conversation.messages.len() {
            Some(conversation.messages[end - 1].event.event_id)
        } else {
            None
        },
        notice: NOTICE.to_owned(),
    })
}

pub(super) fn select(
    store: &SqlCipherStore,
    request: &ConversationSegmentRequest,
    id: Uuid,
) -> Result<SegmentSelection, SessionRefusal> {
    let preceding = request.preceding.unwrap_or(6);
    if preceding > 9 {
        return Err(changed());
    }
    let conversation = find(store, &request.conversation)?;
    let target = conversation
        .messages
        .iter()
        .position(|message| {
            message.event.event_id == request.target_event_id && !message.identity.is_owner
        })
        .ok_or_else(changed)?;
    let selected = &conversation.messages[target.saturating_sub(preceding)..=target];
    let mut total_chars = 0usize;
    let mut messages = Vec::new();
    for message in selected {
        let sealed = message.event.body_ref.as_ref().ok_or_else(changed)?;
        let bytes = store
            .event_body_plaintext_bytes(message.event.event_id, sealed)
            .map_err(|_| changed())?;
        if sealed.char_count > 4000
            || bytes > 16000
            || total_chars.saturating_add(sealed.char_count as usize) > 4000
        {
            return Err(SessionRefusal {
                reason_code: "CONVERSATION_SEGMENT_TOO_LARGE".to_owned(),
                explanation: "所选完整片段超过4000个Unicode字符，未截断或准备。请减少前文条数。"
                    .to_owned(),
            });
        }
        let body =
            String::from_utf8(store.open(sealed).map_err(|_| changed())?).map_err(|_| changed())?;
        let count = body.chars().count();
        if count as u64 != sealed.char_count {
            return Err(changed());
        }
        total_chars += count;
        messages.push(ConversationSegmentMessage {
            event_id: message.event.event_id,
            occurred_at: message.event.ts.as_str().to_owned(),
            direction: direction(&message.identity),
            body,
        });
    }
    let view=ConversationSegmentView{selection_id:id,namespace_id:conversation.namespace.namespace_id,source:conversation.namespace.source,contact_id:conversation.peer.contact_id,target_event_id:request.target_event_id,message_count:messages.len(),total_chars,messages,notice:"这是所选完整原文的本地预览，包含本人历史。默认全部正文占位；只有本次完整确认后，才可将这一片段经姓名/账号脱敏后用于本次端点草稿。".to_owned()};
    Ok(SegmentSelection {
        conversation,
        request: request.clone(),
        view,
    })
}
pub(super) fn revalidate(
    store: &SqlCipherStore,
    held: &SegmentSelection,
) -> Result<(), SessionRefusal> {
    let current = select(store, &held.request, held.view.selection_id)?;
    if current.conversation != held.conversation || current.view.messages != held.view.messages {
        return Err(changed());
    }
    Ok(())
}
impl SegmentSelection {
    pub(super) fn turns(&self) -> Vec<soul_policy::redactor::Turn> {
        self.view
            .messages
            .iter()
            .map(|message| {
                soul_policy::redactor::Turn::new(
                    message.event_id,
                    if message.direction == Direction::Outgoing {
                        SealedSubject::Owner
                    } else {
                        SealedSubject::ThirdParty
                    },
                    message.body.clone(),
                )
            })
            .collect()
    }
}
