//! Local EXP-008 selection: existing BM25, same-contact history before C12.
//! Only the response on local stdout contains messages; nothing is persisted.
use super::{error, HistoryMessage, Request};
use serde_json::{json, Value};
use soul_index::{DocKind, DocMeta, Index, Query};
use std::collections::{BTreeMap, BTreeSet};
use uuid::Uuid;

pub(super) fn select(request: &Request) -> Value {
    if request.payload.get("condition").and_then(Value::as_str) != Some("C12+R") {
        return error(&request.id, "invalid_context_condition", None);
    }
    let Some(until) = request.case.as_of.checked_sub(1) else {
        return error(&request.id, "invalid_as_of", None);
    };
    if request.case.contact_id.is_empty() {
        return error(&request.id, "invalid_context_contact", None);
    }
    // Python supplies twelve turns, which may project to more than twelve
    // production messages. Preserve every safe input message in input order.
    let context: Vec<&HistoryMessage> = request
        .case
        .context
        .iter()
        .filter(|message| {
            message.contact_id == request.case.contact_id && message.timestamp <= until
        })
        .collect();
    let earliest = context.iter().map(|message| message.timestamp).min();
    let context_ids: BTreeSet<&str> = context
        .iter()
        .map(|message| message.message_id.as_str())
        .collect();
    // The index itself contains only eligible history: future or unrelated
    // documents cannot alter its corpus counts, average length or IDF.
    let mut candidates = BTreeMap::new();
    for message in &request.history {
        if message.contact_id == request.case.contact_id
            && message.timestamp <= until
            && earliest.is_some_and(|earliest| message.timestamp < earliest)
            && !context_ids.contains(message.message_id.as_str())
        {
            candidates
                .entry(message.message_id.as_str())
                .or_insert(message);
        }
    }
    let mut index = Index::new();
    let mut documents = BTreeMap::new();
    // Lexicographic source IDs map to increasing local Uuids, preserving the
    // existing Index tie order (score, newest timestamp, ID) without hashing.
    for (position, message) in candidates.into_values().enumerate() {
        let id = Uuid::from_u128(position as u128 + 1);
        index.upsert(
            DocMeta {
                id,
                kind: DocKind::Message,
                conversation_id: None,
                contact_ids: vec![],
                occurred_at: Some(message.timestamp),
            },
            &message.text,
        );
        documents.insert(id, message);
    }
    // Fixed strategy: all supplied safe C12 messages, including the final
    // target turn. Never case.query, payload references or a model call.
    let query_text = context
        .iter()
        .map(|message| message.text.as_str())
        .collect::<Vec<_>>()
        .join("\n");
    let mut query = Query::new(query_text, 5);
    query.until = Some(until); // Query.until is inclusive; as_of is exclusive.
    let ranked: Vec<&HistoryMessage> = index
        .search(&query)
        .iter()
        .filter_map(|hit| documents.get(&hit.id).copied())
        .collect();
    let retrieved_ids: Vec<&str> = ranked
        .iter()
        .map(|message| message.message_id.as_str())
        .collect();
    let mut selected = ranked;
    selected.sort_by(|a, b| {
        a.timestamp
            .cmp(&b.timestamp)
            .then_with(|| a.message_id.cmp(&b.message_id))
    });
    selected.extend(context);
    json!({"id":request.id,"ok":true,"result":{
        "retrieved_ids":retrieved_ids,"until":until,"context":selected,
        "query_scope":"C12 messages only"},"executed":false})
}
