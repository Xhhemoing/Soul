//! Build and query cost at a realistic personal scale, on synthetic text.

use std::time::Instant;

use soul_index::{DocKind, DocMeta, Index, Query};
use uuid::Uuid;

const DOCS: usize = 50_000;
const QUERIES: usize = 100;

const HAN: &[&str] = &[
    "今天", "明天", "吃饭", "开会", "项目", "周末", "电影", "天气", "朋友", "工作", "学习", "旅行",
    "咖啡", "晚上", "早上", "地铁", "下雨", "生日", "礼物", "医院", "考试", "猫", "狗", "书",
];
const LATIN: &[&str] = &[
    "ok", "meeting", "rust", "deadline", "lunch", "photo", "link", "call", "review", "plan", "3pm",
    "v2",
];

/// A small deterministic generator, so the corpus is the same on every run.
struct Lcg(u64);

impl Lcg {
    fn next(&mut self) -> usize {
        self.0 = self
            .0
            .wrapping_mul(6_364_136_223_846_793_005)
            .wrapping_add(1_442_695_040_888_963_407);
        (self.0 >> 33) as usize
    }

    fn pick<'a>(&mut self, words: &[&'a str]) -> &'a str {
        words[self.next() % words.len()]
    }
}

fn sentence(rng: &mut Lcg) -> String {
    let words = 4 + rng.next() % 12;
    let mut text = String::new();
    for _ in 0..words {
        if rng.next() % 4 == 0 {
            text.push(' ');
            text.push_str(rng.pick(LATIN));
            text.push(' ');
        } else {
            text.push_str(rng.pick(HAN));
        }
        if rng.next() % 6 == 0 {
            text.push('，');
        }
    }
    text
}

#[test]
fn fifty_thousand_documents_and_a_hundred_queries() {
    let mut rng = Lcg(0x5EED);
    let contacts: Vec<Uuid> = (0..50u128)
        .map(|n| Uuid::from_u128(1_000_000 + n))
        .collect();
    let conversations: Vec<Uuid> = (0..200u128)
        .map(|n| Uuid::from_u128(2_000_000 + n))
        .collect();

    let started = Instant::now();
    let mut index = Index::new();
    for n in 0..DOCS {
        let meta = DocMeta {
            id: Uuid::from_u128(n as u128 + 1),
            kind: if n % 20 == 0 {
                DocKind::Memory
            } else {
                DocKind::Message
            },
            conversation_id: Some(conversations[rng.next() % conversations.len()]),
            contact_ids: vec![contacts[rng.next() % contacts.len()]],
            occurred_at: (n % 50 != 0).then_some(1_700_000_000 + n as i64 * 60),
        };
        index.upsert(meta, &sentence(&mut rng));
    }
    let built = started.elapsed();
    assert_eq!(index.len(), DOCS);

    let started = Instant::now();
    let mut total_hits = 0usize;
    for q in 0..QUERIES {
        let text = match q % 4 {
            0 => rng.pick(HAN).to_owned(),
            1 => format!("{}{}", rng.pick(HAN), rng.pick(HAN)),
            2 => format!("{} {}", rng.pick(LATIN), rng.pick(HAN)),
            _ => rng.pick(&["猫", "狗", "书", "天", "会"]).to_owned(),
        };
        let mut query = Query::new(text, 20);
        if q % 5 == 0 {
            query.contact_id = Some(contacts[q % contacts.len()]);
        }
        if q % 7 == 0 {
            query.since = Some(1_700_000_000 + 600_000);
        }
        let hits = index.search(&query);
        assert!(hits.len() <= 20);
        assert!(hits
            .windows(2)
            .all(|pair| pair[0].relevance >= pair[1].relevance));
        total_hits += hits.len();
    }
    let queried = started.elapsed();
    assert!(total_hits > 0);

    eprintln!(
        "soul-index scale: {DOCS} docs built in {built:?}, {} terms; {QUERIES} queries in {queried:?}",
        index.term_count()
    );
}
