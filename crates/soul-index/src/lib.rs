//! In-memory full-text index over messages and memories.
//!
//! `soul-store` seals every body under a per-unit content key (CK), and
//! forgetting is crypto-shredding: destroy the key and the ciphertext is
//! noise. A token index written to disk would break that promise — its
//! postings are derived from the plaintext and would survive in free pages
//! after the key is gone. So this index lives only in process memory. The core
//! rebuilds it from decrypted content when a session opens and keeps it in
//! step on import and forget; none of that wiring lives here.
//!
//! What this crate is responsible for:
//!
//! * a tokenizer that works for Chinese, Japanese and Korean as well as for
//!   space-separated scripts (see [`tokenize`]);
//! * BM25 ranking with k1 = 1.2, b = 0.75 and
//!   `idf = ln(1 + (N - df + 0.5) / (df + 0.5))`, the same formula as the
//!   earlier HIST-001 experiment;
//! * filters by kind, conversation, contact and time, where an unknown time
//!   is never read as zero — a time filter excludes it instead;
//! * removal that leaves no trace: [`Index::remove`], [`Index::remove_matching`]
//!   and a replacing [`Index::upsert`] drop the old postings outright, with no
//!   tombstones, and drop a term from the dictionary when its last document
//!   goes.
//!
//! What it deliberately does not do:
//!
//! * keep the document text. Only a bag of terms per document is held, which
//!   is what removal needs;
//! * print content. `Debug` for [`Index`] reports counts, and `Debug` for
//!   [`Query`] reports the length of the query text rather than the text;
//! * scrub freed heap memory. Dropped terms are released to the allocator like
//!   any other string; the guarantee is about what the index can still return
//!   and what reaches disk, not about the process heap.

#![forbid(unsafe_code)]
#![deny(missing_debug_implementations)]

mod index;
mod tokenize;

pub use index::{DocKind, DocMeta, Hit, Index, Query, B, K1};
pub use tokenize::tokenize;
