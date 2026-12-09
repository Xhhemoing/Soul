//! The index, its documents and its queries.

use std::cmp::Ordering;
use std::collections::HashMap;
use std::fmt;
use std::sync::Arc;

use uuid::Uuid;

use crate::tokenize::analyse_document;

/// BM25 term-frequency saturation.
pub const K1: f64 = 1.2;
/// BM25 length normalisation.
pub const B: f64 = 0.75;

/// What a document is.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub enum DocKind {
    Message,
    Memory,
}

/// Everything the index knows about a document besides its terms.
///
/// Ids and a timestamp only; no content.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DocMeta {
    pub id: Uuid,
    pub kind: DocKind,
    pub conversation_id: Option<Uuid>,
    pub contact_ids: Vec<Uuid>,
    /// Unix seconds. `None` means unknown and is never treated as 0: any time
    /// filter excludes such a document, and among equally relevant hits it
    /// sorts after every document with a known time.
    pub occurred_at: Option<i64>,
}

/// A search request.
///
/// Every filter that is set must hold for a document to be returned:
///
/// * `kinds`: the document's kind is in the list. `Some(vec![])` admits
///   nothing.
/// * `conversation_id`: equal to the document's.
/// * `contact_id`: among the document's `contact_ids`.
/// * `since` / `until`: inclusive bounds on `occurred_at`. When either is set,
///   a document whose `occurred_at` is `None` is excluded, because an unknown
///   time cannot be shown to fall inside the window.
///
/// `limit` caps the number of hits; 0 returns none. A `text` that produces
/// no terms returns none — this is a search, not a listing.
#[derive(Clone, PartialEq, Eq)]
pub struct Query {
    pub text: String,
    pub kinds: Option<Vec<DocKind>>,
    pub conversation_id: Option<Uuid>,
    pub contact_id: Option<Uuid>,
    pub since: Option<i64>,
    pub until: Option<i64>,
    pub limit: usize,
}

impl Query {
    /// A query with no filters.
    pub fn new(text: impl Into<String>, limit: usize) -> Self {
        Self {
            text: text.into(),
            kinds: None,
            conversation_id: None,
            contact_id: None,
            since: None,
            until: None,
            limit,
        }
    }

    fn admits(&self, meta: &DocMeta) -> bool {
        if let Some(kinds) = &self.kinds {
            if !kinds.contains(&meta.kind) {
                return false;
            }
        }
        if let Some(conversation) = self.conversation_id {
            if meta.conversation_id != Some(conversation) {
                return false;
            }
        }
        if let Some(contact) = self.contact_id {
            if !meta.contact_ids.contains(&contact) {
                return false;
            }
        }
        if self.since.is_some() || self.until.is_some() {
            let Some(at) = meta.occurred_at else {
                return false;
            };
            if self.since.is_some_and(|since| at < since)
                || self.until.is_some_and(|until| at > until)
            {
                return false;
            }
        }
        true
    }
}

/// The query text is what the user is looking for, so it is not printed.
impl fmt::Debug for Query {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Query")
            .field("text_chars", &self.text.chars().count())
            .field("kinds", &self.kinds)
            .field("conversation_id", &self.conversation_id)
            .field("contact_id", &self.contact_id)
            .field("since", &self.since)
            .field("until", &self.until)
            .field("limit", &self.limit)
            .finish()
    }
}

/// One search result.
#[derive(Debug, Clone, PartialEq)]
pub struct Hit {
    pub id: Uuid,
    /// The BM25 sum over the distinct query terms the document contains.
    pub relevance: f64,
    /// How many distinct query terms the document contains.
    pub matched_terms: usize,
}

#[derive(Clone)]
struct DocEntry {
    meta: DocMeta,
    /// Terms counted for BM25 length normalisation.
    length: u32,
    /// Distinct terms, shared with the dictionary, so removal can find every
    /// posting without scanning.
    terms: Vec<Arc<str>>,
}

/// The index. Never persisted; see the crate docs.
#[derive(Clone, Default)]
pub struct Index {
    /// Dense slot table holding active documents (`None` = freed slot).
    slots: Vec<Option<DocEntry>>,
    /// Freed slot indices available for reuse on future `upsert`s.
    free_slots: Vec<u32>,
    /// Document UUID → dense `u32` slot index.
    id_to_slot: HashMap<Uuid, u32>,
    /// term → sorted `(doc_slot, term_frequency)` postings. A term is present
    /// only while at least one document contains it.
    postings: HashMap<Arc<str>, Vec<(u32, u32)>>,
    total_length: u64,
}

impl Index {
    pub fn new() -> Self {
        Self::default()
    }

    /// Index `text` under `meta.id`, replacing any earlier version of that
    /// document — its metadata and every posting — completely.
    pub fn upsert(&mut self, meta: DocMeta, text: &str) {
        let id = meta.id;
        self.remove(id);

        let slot = if let Some(reused) = self.free_slots.pop() {
            reused
        } else {
            let next = u32::try_from(self.slots.len()).expect("document slot count fits in u32");
            self.slots.push(None);
            next
        };

        let analysed = analyse_document(text);
        let length = u32::try_from(analysed.primary.len()).unwrap_or(u32::MAX);
        let mut frequencies: HashMap<String, u32> = HashMap::new();
        for term in analysed.primary.into_iter().chain(analysed.extra) {
            *frequencies.entry(term).or_default() += 1;
        }

        let mut terms = Vec::with_capacity(frequencies.len());
        for (term, frequency) in frequencies {
            let (key, list) = match self.postings.get_key_value(term.as_str()) {
                Some((existing, _)) => {
                    let key = Arc::clone(existing);
                    let list = self.postings.get_mut(&*key).expect("term key exists");
                    (key, list)
                }
                None => {
                    let key: Arc<str> = Arc::from(term);
                    let list = self.postings.entry(Arc::clone(&key)).or_default();
                    (key, list)
                }
            };
            if list.last().is_none_or(|&(last, _)| last < slot) {
                list.push((slot, frequency));
            } else {
                match list.binary_search_by_key(&slot, |&(s, _)| s) {
                    Ok(pos) => list[pos].1 = frequency,
                    Err(pos) => list.insert(pos, (slot, frequency)),
                }
            }
            terms.push(key);
        }

        self.total_length += u64::from(length);
        self.slots[slot as usize] = Some(DocEntry {
            meta,
            length,
            terms,
        });
        self.id_to_slot.insert(id, slot);
    }

    /// Drop a document and all its postings. Returns whether it was indexed.
    pub fn remove(&mut self, id: Uuid) -> bool {
        let Some(slot) = self.id_to_slot.remove(&id) else {
            return false;
        };
        let entry = self.slots[slot as usize]
            .take()
            .expect("indexed slot must be occupied");
        self.free_slots.push(slot);
        self.total_length -= u64::from(entry.length);
        for term in entry.terms {
            if let Some(list) = self.postings.get_mut(&*term) {
                if let Ok(pos) = list.binary_search_by_key(&slot, |&(s, _)| s) {
                    list.remove(pos);
                }
                if list.is_empty() {
                    self.postings.remove(&*term);
                }
            }
        }
        true
    }

    /// Drop every document whose metadata matches, e.g. all documents of a
    /// forgotten contact or conversation. Returns how many were dropped.
    pub fn remove_matching<F>(&mut self, mut predicate: F) -> usize
    where
        F: FnMut(&DocMeta) -> bool,
    {
        let doomed: Vec<Uuid> = self
            .slots
            .iter()
            .flatten()
            .filter(|entry| predicate(&entry.meta))
            .map(|entry| entry.meta.id)
            .collect();
        for id in &doomed {
            self.remove(*id);
        }
        doomed.len()
    }

    /// Drop everything, e.g. when the session closes.
    pub fn clear(&mut self) {
        self.slots.clear();
        self.free_slots.clear();
        self.id_to_slot.clear();
        self.postings.clear();
        self.total_length = 0;
    }

    /// Number of indexed documents.
    pub fn len(&self) -> usize {
        self.id_to_slot.len()
    }

    pub fn is_empty(&self) -> bool {
        self.id_to_slot.is_empty()
    }

    pub fn contains(&self, id: Uuid) -> bool {
        self.id_to_slot.contains_key(&id)
    }

    /// Number of distinct terms in the dictionary. A count only; the terms
    /// themselves are never exposed.
    pub fn term_count(&self) -> usize {
        self.postings.len()
    }

    /// Ranked hits, best first.
    ///
    /// Order: relevance descending, then `occurred_at` descending (unknown
    /// last), then id ascending, so equal inputs always give equal output.
    /// N and the average length in BM25 are over the whole index, not the
    /// filtered subset, so a filter never changes a document's relevance.
    pub fn search(&self, query: &Query) -> Vec<Hit> {
        if query.limit == 0 || self.id_to_slot.is_empty() {
            return Vec::new();
        }
        let mut terms = crate::tokenize::tokenize(&query.text);
        terms.sort_unstable();
        terms.dedup();
        if terms.is_empty() {
            return Vec::new();
        }

        let n = self.id_to_slot.len() as f64;
        let average_length = self.total_length as f64 / n;
        let mut admitted: HashMap<u32, bool> = HashMap::new();
        let mut accumulated: HashMap<u32, (f64, usize)> = HashMap::new();

        // Terms are visited in sorted order, so each document's sum is formed
        // in the same order on every run.
        for term in &terms {
            let Some(list) = self.postings.get(term.as_str()) else {
                continue;
            };
            let df = list.len() as f64;
            let idf = (1.0 + (n - df + 0.5) / (df + 0.5)).ln();
            for &(slot, frequency) in list {
                let entry = self.slots[slot as usize]
                    .as_ref()
                    .expect("posting must reference a live document slot");
                if !*admitted
                    .entry(slot)
                    .or_insert_with(|| query.admits(&entry.meta))
                {
                    continue;
                }
                let relative_length = if average_length > 0.0 {
                    f64::from(entry.length) / average_length
                } else {
                    0.0
                };
                let tf = f64::from(frequency);
                let part = idf * tf * (K1 + 1.0) / (tf + K1 * (1.0 - B + B * relative_length));
                let acc = accumulated.entry(slot).or_insert((0.0, 0));
                acc.0 += part;
                acc.1 += 1;
            }
        }

        let mut ranked: Vec<(Hit, Option<i64>)> = accumulated
            .into_iter()
            .map(|(slot, (relevance, matched_terms))| {
                let entry = self.slots[slot as usize]
                    .as_ref()
                    .expect("accumulated slot must be live");
                (
                    Hit {
                        id: entry.meta.id,
                        relevance,
                        matched_terms,
                    },
                    entry.meta.occurred_at,
                )
            })
            .collect();
        ranked.sort_by(|(a, a_at), (b, b_at)| {
            b.relevance
                .total_cmp(&a.relevance)
                .then_with(|| newest_first(*a_at, *b_at))
                .then_with(|| a.id.cmp(&b.id))
        });
        ranked.truncate(query.limit);
        ranked.into_iter().map(|(hit, _)| hit).collect()
    }
}

fn newest_first(a: Option<i64>, b: Option<i64>) -> Ordering {
    match (a, b) {
        (Some(a), Some(b)) => b.cmp(&a),
        (Some(_), None) => Ordering::Less,
        (None, Some(_)) => Ordering::Greater,
        (None, None) => Ordering::Equal,
    }
}

/// Counts only. The dictionary is derived from content and is never printed.
impl fmt::Debug for Index {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Index")
            .field("docs", &self.id_to_slot.len())
            .field("terms", &self.postings.len())
            .finish()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn meta(n: u128) -> DocMeta {
        DocMeta {
            id: Uuid::from_u128(n),
            kind: DocKind::Message,
            conversation_id: None,
            contact_ids: Vec::new(),
            occurred_at: None,
        }
    }

    fn has_term(index: &Index, term: &str) -> bool {
        index.postings.contains_key(term)
    }

    #[test]
    fn removal_leaves_no_term_of_the_removed_document() {
        let mut index = Index::new();
        index.upsert(meta(1), "共享 shared 甲乙");
        index.upsert(meta(2), "共享 shared 独有词 uniqueword");

        for term in ["独有", "有词", "独", "有", "词", "uniqueword"] {
            assert!(has_term(&index, term), "{term} indexed");
        }
        let removed_slot = index.id_to_slot[&Uuid::from_u128(2)];
        assert!(index.remove(Uuid::from_u128(2)));
        for term in ["独有", "有词", "独", "有", "词", "uniqueword"] {
            assert!(!has_term(&index, term), "{term} purged");
        }
        for term in ["共享", "共", "享", "shared", "甲乙"] {
            assert!(has_term(&index, term), "{term} kept for the survivor");
        }
        assert!(index.postings.values().all(|list| !list.is_empty()));
        assert!(index
            .postings
            .values()
            .all(|list| list.binary_search_by_key(&removed_slot, |&(s, _)| s).is_err()));
    }

    #[test]
    fn replacing_upsert_drops_the_old_terms() {
        let mut index = Index::new();
        index.upsert(meta(1), "oldterm 旧文");
        index.upsert(meta(1), "newterm");
        assert!(!has_term(&index, "oldterm"));
        assert!(!has_term(&index, "旧文"));
        assert!(!has_term(&index, "旧"));
        assert!(has_term(&index, "newterm"));
        assert_eq!(index.term_count(), 1);
        assert_eq!(index.total_length, 1);
        assert_eq!(index.slots.len(), 1);
        assert!(index.free_slots.is_empty());
    }

    #[test]
    fn remove_matching_drops_terms_and_length() {
        let mut index = Index::new();
        index.upsert(meta(1), "keep this");
        index.upsert(meta(2), "drop that");
        let removed = index.remove_matching(|m| m.id == Uuid::from_u128(2));
        assert_eq!(removed, 1);
        assert!(!has_term(&index, "drop"));
        assert!(!has_term(&index, "that"));
        assert_eq!(index.total_length, 2);
    }

    #[test]
    fn slot_reuse_keeps_postings_strictly_sorted_and_search_exact() {
        let mut index = Index::new();
        index.upsert(meta(1), "alpha beta");
        index.upsert(meta(2), "alpha gamma");
        index.upsert(meta(3), "alpha delta");
        assert_eq!(index.slots.len(), 3);

        // Remove middle slot (slot 1) and insert doc 4 -> reuses slot 1 (out-of-order vs slot 2)
        assert!(index.remove(Uuid::from_u128(2)));
        index.upsert(meta(4), "alpha delta delta");
        assert_eq!(index.slots.len(), 3);
        assert!(index.free_slots.is_empty());
        assert_eq!(index.len(), 3);

        for list in index.postings.values() {
            assert!(
                list.windows(2).all(|w| w[0].0 < w[1].0),
                "postings must remain strictly sorted by slot"
            );
        }

        let hits = index.search(&Query::new("alpha delta", 10));
        assert_eq!(hits.len(), 3);
        // Doc 4 matches both alpha and delta (tf=2 on rarer term delta), doc 3 matches both (tf=1,1), doc 1 matches alpha only.
        assert_eq!(hits[0].id, Uuid::from_u128(4));
        assert_eq!(hits[1].id, Uuid::from_u128(3));
        assert_eq!(hits[2].id, Uuid::from_u128(1));
        assert_eq!(hits[0].matched_terms, 2);
        assert_eq!(hits[2].matched_terms, 1);

        index.clear();
        assert!(index.is_empty());
        assert_eq!(index.slots.len(), 0);
        assert_eq!(index.free_slots.len(), 0);
        assert_eq!(index.term_count(), 0);
    }
}
