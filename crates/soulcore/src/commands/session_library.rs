//! Current imported-message browsing. Search terms and plaintext never persist.
use super::*;
use crate::commands::sources::EvidenceEventAvailability;
use soul_schema::common::{ActorSubject, Derivation, Purpose, SealedSubject, Subject};
use soul_schema::contact::ContactClass;
use soul_schema::event::{EventKind, EventSource};
use soul_schema::memory::ForgetState;
use soul_store_api::import::*;
use soul_store_api::{BlobStore, EventStore, GraphStore};

const MAX_ITEMS: usize = 50_000;
const MAX_BYTES: u64 = 4 * import_commands::MAX_MESSAGE_CHARS as u64;
const NOTICE: &str = "只查看当前有效的本机导入文本；搜索结果不是选材或出网许可。导入覆盖不代表外部历史完整，外部缺失数量未知。";

#[derive(Debug, Clone, Serialize)]
pub struct LibrarySource {
    pub namespace_id: Uuid,
    pub source: ImportSourceKind,
    pub state: ImportNamespaceState,
    pub coverage: ImportCoverage,
    pub message_count: usize,
    pub available_body_count: usize,
    pub no_body_count: usize,
    pub unavailable_count: usize,
    pub external_missing_count: Option<usize>,
}
#[derive(Debug, Serialize)]
pub struct LibrarySourcesView {
    pub sources: Vec<LibrarySource>,
    pub notice: String,
}
#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LibraryItemRequest {
    pub namespace_id: Uuid,
    pub event_id: Uuid,
}
#[derive(Debug, Clone, Serialize)]
pub struct LibraryItem {
    pub namespace_id: Uuid,
    pub event_id: Uuid,
    pub source: ImportSourceKind,
    pub conversation_ref: String,
    pub sender_contact_id: Uuid,
    pub occurred_at: Option<String>,
    pub direction: String,
    pub venue: String,
    pub body_chars: Option<u64>,
    pub availability: EvidenceEventAvailability,
}
#[derive(Debug, Default, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LibraryItemsRequest {
    pub namespace_id: Option<Uuid>,
    pub conversation_ref: Option<String>,
    pub after_event_id: Option<Uuid>,
    pub limit: Option<usize>,
}
#[derive(Debug, Serialize)]
pub struct LibraryItemsView {
    pub items: Vec<LibraryItem>,
    pub next_after_event_id: Option<Uuid>,
    pub notice: String,
}
#[derive(Serialize)]
pub struct LibraryItemDetail {
    pub item: LibraryItem,
    pub body: Option<String>,
    pub notice: String,
}
impl std::fmt::Debug for LibraryItemDetail {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("LibraryItemDetail")
            .field("item", &self.item)
            .finish_non_exhaustive()
    }
}
#[derive(Default, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LibrarySearchRequest {
    pub text: String,
    pub namespace_id: Option<Uuid>,
    pub conversation_ref: Option<String>,
    pub contact_id: Option<Uuid>,
    pub since: Option<String>,
    pub until: Option<String>,
    pub limit: Option<usize>,
}
impl std::fmt::Debug for LibrarySearchRequest {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("LibrarySearchRequest")
            .field("text_chars", &self.text.chars().count())
            .finish_non_exhaustive()
    }
}
#[derive(Debug, Serialize)]
pub struct LibrarySearchHit {
    pub item: LibraryItem,
    pub relevance: f64,
    pub matched_terms: usize,
}
#[derive(Debug, Serialize)]
pub struct LibrarySearchView {
    pub hits: Vec<LibrarySearchHit>,
    pub notice: String,
}

fn unavailable() -> SessionRefusal {
    SessionRefusal {
        reason_code: "LIBRARY_SOURCE_UNAVAILABLE".into(),
        explanation: "该资料的当前来源、用途或内容密钥无法核对；没有显示失效正文。".into(),
    }
}
fn invalid() -> SessionRefusal {
    SessionRefusal {
        reason_code: "LIBRARY_INVALID_REQUEST".into(),
        explanation: "资料查询范围、时间或容量无效。".into(),
    }
}
fn page_limit(limit: Option<usize>) -> Result<usize, SessionRefusal> {
    let limit = limit.unwrap_or(20);
    if (1..=50).contains(&limit) {
        Ok(limit)
    } else {
        Err(invalid())
    }
}

/// Verify the canonical import identity before opening even one body. Group
/// membership grants local viewing only; D114 keeps its separate direct catalog.
fn current_item(
    store: &SqlCipherStore,
    ns: &ImportNamespace,
    id: Uuid,
) -> Result<LibraryItem, SessionRefusal> {
    if ns.state != ImportNamespaceState::Active {
        return Err(unavailable());
    }
    let (identity, actual) = store
        .import_source_for_event(id, MAX_BYTES)
        .map_err(|_| unavailable())?
        .ok_or_else(unavailable)?;
    if actual != *ns {
        return Err(unavailable());
    }
    let owner_id = ns.owner_contact_id.ok_or_else(unavailable)?;
    let owner = store.get_contact(owner_id).map_err(|_| unavailable())?;
    let sender = store
        .get_contact(identity.sender_contact_id)
        .map_err(|_| unavailable())?;
    if owner.contact_class != ContactClass::Owner
        || owner.forget_state != ForgetState::Active
        || sender.forget_state != ForgetState::Active
        || (identity.is_owner && sender.contact_id != owner_id)
        || (!identity.is_owner && sender.contact_class != ContactClass::ThirdParty)
        || !store
            .import_contact_keys(sender.contact_id)
            .map_err(|_| unavailable())?
            .contains(&identity.content_key_id)
    {
        return Err(unavailable());
    }
    let reference = soul_import::indexed::message_conversation_ref(store, ns.source, &identity)
        .map_err(|_| unavailable())?;
    let event = store.get_event(id).map_err(|_| unavailable())?;
    let source = match ns.source {
        ImportSourceKind::SoulImportV1 => EventSource::ImportSoulImportV1,
        ImportSourceKind::TelegramDesktop => EventSource::ImportTelegramDesktop,
    };
    let (subject, actor, sealed_subject) = if identity.is_owner {
        (Subject::Owner, ActorSubject::Owner, SealedSubject::Owner)
    } else {
        (
            Subject::ThirdParty,
            ActorSubject::ThirdParty,
            SealedSubject::ThirdParty,
        )
    };
    if event.event_id != id
        || event.kind != EventKind::ImportItem
        || event.source != source
        || event.actor_subject != actor
        || event.privacy.subject != subject
        || event.privacy.derivation != Derivation::Raw
        || !event.privacy.purposes.contains(&Purpose::Graph)
    {
        return Err(unavailable());
    }
    let availability = match &event.body_ref {
        None => EvidenceEventAvailability::NoBody,
        Some(body) => {
            if body.content_key_id != identity.content_key_id || body.subject != sealed_subject {
                return Err(unavailable());
            }
            let bytes = store
                .event_body_plaintext_bytes(id, body)
                .map_err(|_| unavailable())?;
            if bytes > MAX_BYTES || body.char_count > import_commands::MAX_MESSAGE_CHARS as u64 {
                EvidenceEventAvailability::TooLarge
            } else {
                EvidenceEventAvailability::Available
            }
        }
    };
    Ok(LibraryItem {
        namespace_id: ns.namespace_id,
        event_id: id,
        source: ns.source,
        conversation_ref: reference.as_str().to_owned(),
        sender_contact_id: sender.contact_id,
        occurred_at: soul_import::instant::to_utc(event.ts.as_str()),
        direction: if identity.is_owner {
            "outgoing"
        } else {
            "incoming"
        }
        .into(),
        venue: if identity.group { "group" } else { "direct" }.into(),
        body_chars: event.body_ref.map(|body| body.char_count),
        availability,
    })
}

fn catalog(
    store: &SqlCipherStore,
) -> Result<(Vec<LibrarySource>, Vec<LibraryItem>), SessionRefusal> {
    let namespaces = store
        .import_namespace_candidates(None, MAX_BYTES)
        .map_err(|_| unavailable())?;
    let mut sources = Vec::new();
    let mut items = Vec::new();
    let mut visited = 0usize;
    for ns in namespaces {
        let mut source = LibrarySource {
            namespace_id: ns.namespace_id,
            source: ns.source,
            state: ns.state,
            coverage: ns.coverage,
            message_count: 0,
            available_body_count: 0,
            no_body_count: 0,
            unavailable_count: 0,
            external_missing_count: None,
        };
        let mut after = None;
        loop {
            let batch = store
                .import_message_candidates(ns.namespace_id, after, 256)
                .map_err(|_| unavailable())?;
            if batch.is_empty() {
                break;
            }
            for identity in &batch {
                visited += 1;
                if visited > MAX_ITEMS {
                    return Err(SessionRefusal {
                        reason_code: "LIBRARY_CAPACITY_EXCEEDED".into(),
                        explanation: "当前导入资料超过本机浏览容量；未返回截短的完整性统计。"
                            .into(),
                    });
                }
                source.message_count += 1;
                match current_item(store, &ns, identity.event_id) {
                    Ok(item) => {
                        match item.availability {
                            EvidenceEventAvailability::Available => {
                                source.available_body_count += 1
                            }
                            EvidenceEventAvailability::NoBody => source.no_body_count += 1,
                            _ => source.unavailable_count += 1,
                        };
                        items.push(item);
                    }
                    Err(_) => source.unavailable_count += 1,
                }
            }
            after = batch.last().map(|identity| identity.identity_id);
            if batch.len() < 256 {
                break;
            }
        }
        sources.push(source);
    }
    sources.sort_by_key(|source| source.namespace_id);
    items.sort_by_key(|item| item.event_id);
    Ok((sources, items))
}
fn open_body(store: &SqlCipherStore, item: &LibraryItem) -> Result<Option<String>, SessionRefusal> {
    if item.availability != EvidenceEventAvailability::Available {
        return Ok(None);
    }
    let event = store.get_event(item.event_id).map_err(|_| unavailable())?;
    let sealed = event.body_ref.as_ref().ok_or_else(unavailable)?;
    let bytes = store.open(sealed).map_err(|_| unavailable())?;
    if bytes.len() as u64 > MAX_BYTES {
        return Err(unavailable());
    }
    let body = String::from_utf8(bytes).map_err(|_| unavailable())?;
    if body.chars().count() as u64 != sealed.char_count {
        return Err(unavailable());
    }
    Ok(Some(body))
}

impl Session {
    pub fn library_sources(&self) -> Result<LibrarySourcesView, SessionRefusal> {
        let shared = self.opened_store()?;
        let (sources, _) = catalog(&hold(&shared))?;
        Ok(LibrarySourcesView {
            sources,
            notice: NOTICE.into(),
        })
    }
    pub fn library_items(
        &self,
        request: &LibraryItemsRequest,
    ) -> Result<LibraryItemsView, SessionRefusal> {
        let limit = page_limit(request.limit)?;
        if request.conversation_ref.is_some() && request.namespace_id.is_none() {
            return Err(invalid());
        }
        let shared = self.opened_store()?;
        let (_, mut all) = catalog(&hold(&shared))?;
        all.retain(|item| {
            request
                .namespace_id
                .map_or(true, |id| id == item.namespace_id)
                && request
                    .conversation_ref
                    .as_ref()
                    .map_or(true, |reference| reference == &item.conversation_ref)
        });
        let start = match request.after_event_id {
            Some(id) => {
                all.iter()
                    .position(|item| item.event_id == id)
                    .ok_or_else(invalid)?
                    + 1
            }
            None => 0,
        };
        let more = all.len() > start + limit;
        let items: Vec<_> = all.into_iter().skip(start).take(limit).collect();
        let next_after_event_id = if more {
            items.last().map(|item| item.event_id)
        } else {
            None
        };
        Ok(LibraryItemsView {
            items,
            next_after_event_id,
            notice: NOTICE.into(),
        })
    }
    pub fn library_item(
        &self,
        request: &LibraryItemRequest,
    ) -> Result<LibraryItemDetail, SessionRefusal> {
        let shared = self.opened_store()?;
        let store = hold(&shared);
        let ns = store
            .import_namespace(request.namespace_id)
            .map_err(|_| unavailable())?;
        let item = current_item(&store, &ns, request.event_id)?;
        let body = open_body(&store, &item)?;
        Ok(LibraryItemDetail {
            item,
            body,
            notice: NOTICE.into(),
        })
    }
    pub fn search_library(
        &self,
        request: &LibrarySearchRequest,
    ) -> Result<LibrarySearchView, SessionRefusal> {
        let limit = page_limit(request.limit)?;
        if request.text.chars().count() > 4000
            || (request.conversation_ref.is_some() && request.namespace_id.is_none())
        {
            return Err(invalid());
        }
        let since = request
            .since
            .as_deref()
            .map(|s| soul_import::instant::to_utc(s).ok_or_else(invalid))
            .transpose()?;
        let until = request
            .until
            .as_deref()
            .map(|s| soul_import::instant::to_utc(s).ok_or_else(invalid))
            .transpose()?;
        if since
            .as_ref()
            .zip(until.as_ref())
            .is_some_and(|(a, b)| a > b)
        {
            return Err(invalid());
        }
        let shared = self.opened_store()?;
        let store = hold(&shared);
        let (_, all) = catalog(&store)?;
        // A per-call index cannot outlive a forgotten key or revoked namespace.
        // Canonical timestamp filtering and tie ordering stay outside the index.
        let mut index = soul_index::Index::new();
        for item in &all {
            if let Some(body) = open_body(&store, item)? {
                index.upsert(
                    soul_index::DocMeta {
                        id: item.event_id,
                        kind: soul_index::DocKind::Message,
                        conversation_id: None,
                        contact_ids: vec![item.sender_contact_id],
                        occurred_at: None,
                    },
                    &body,
                );
            }
        }
        let mut hits = Vec::new();
        for hit in index.search(&soul_index::Query::new(&request.text, all.len())) {
            let item = all
                .binary_search_by_key(&hit.id, |item| item.event_id)
                .ok()
                .map(|at| &all[at])
                .ok_or_else(unavailable)?;
            if !request
                .namespace_id
                .map_or(true, |id| id == item.namespace_id)
                || !request
                    .conversation_ref
                    .as_ref()
                    .map_or(true, |r| r == &item.conversation_ref)
                || !request
                    .contact_id
                    .map_or(true, |id| id == item.sender_contact_id)
            {
                continue;
            }
            if since.is_some() || until.is_some() {
                let Some(at) = &item.occurred_at else {
                    continue;
                };
                if since.as_ref().is_some_and(|s| at < s) || until.as_ref().is_some_and(|u| at > u)
                {
                    continue;
                }
            }
            hits.push(LibrarySearchHit {
                item: item.clone(),
                relevance: hit.relevance,
                matched_terms: hit.matched_terms,
            });
        }
        hits.sort_by(|a, b| {
            b.relevance
                .total_cmp(&a.relevance)
                .then_with(|| b.item.occurred_at.cmp(&a.item.occurred_at))
                .then_with(|| a.item.event_id.cmp(&b.item.event_id))
        });
        hits.truncate(limit);
        Ok(LibrarySearchView {
            hits,
            notice: NOTICE.into(),
        })
    }
}
