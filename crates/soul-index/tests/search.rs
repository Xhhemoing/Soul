//! Behaviour of tokenization, ranking, filters and removal on synthetic text.

use soul_index::{tokenize, DocKind, DocMeta, Hit, Index, Query};
use uuid::Uuid;

fn id(n: u128) -> Uuid {
    Uuid::from_u128(n)
}

fn message(n: u128) -> DocMeta {
    DocMeta {
        id: id(n),
        kind: DocKind::Message,
        conversation_id: None,
        contact_ids: Vec::new(),
        occurred_at: None,
    }
}

fn at(n: u128, occurred_at: i64) -> DocMeta {
    DocMeta {
        occurred_at: Some(occurred_at),
        ..message(n)
    }
}

fn ids(hits: &[Hit]) -> Vec<Uuid> {
    hits.iter().map(|hit| hit.id).collect()
}

fn search(index: &Index, text: &str) -> Vec<Hit> {
    index.search(&Query::new(text, 100))
}

#[test]
fn chinese_text_matches_by_bigram() {
    let mut index = Index::new();
    index.upsert(message(1), "今天天气很好");
    index.upsert(message(2), "明天要下雨");

    assert_eq!(tokenize("今天天气"), ["今天", "天天", "天气"]);
    assert_eq!(ids(&search(&index, "天气")), [id(1)]);
    assert_eq!(ids(&search(&index, "气很")), [id(1)]);
    assert_eq!(ids(&search(&index, "明天")), [id(2)]);

    let partial = search(&index, "天气预报");
    assert_eq!(ids(&partial), [id(1)]);
    assert_eq!(partial[0].matched_terms, 1);

    assert!(search(&index, "下雪").is_empty());
}

#[test]
fn a_single_cjk_character_matches_every_document_containing_it() {
    let mut index = Index::new();
    index.upsert(message(1), "我喜欢猫");
    index.upsert(message(2), "狗很可爱");
    index.upsert(message(3), "猫");
    index.upsert(message(4), "看到一只猫。");

    assert_eq!(tokenize("猫"), ["猫"]);
    let mut found = ids(&search(&index, "猫"));
    found.sort();
    assert_eq!(found, [id(1), id(3), id(4)]);
    assert_eq!(ids(&search(&index, "狗")), [id(2)]);
    // A longer query run is matched by its bigrams, not by its characters.
    assert!(search(&index, "猫狗").is_empty());
}

#[test]
fn mixed_scripts_digits_and_width_variants() {
    assert_eq!(
        tokenize("明天3点开会 Meeting at 3pm, Rust1.83!"),
        ["明天", "3", "点开", "开会", "meeting", "at", "3pm", "rust1", "83"]
    );
    assert_eq!(tokenize("ＡＢＣ１２３"), ["abc123"]);
    assert_eq!(tokenize("ｶﾀｶﾅ"), ["カタ", "タカ", "カナ"]);
    assert_eq!(tokenize("한국어 text"), ["한국", "국어", "text"]);
    assert_eq!(tokenize("snake_case-word"), ["snake", "case", "word"]);

    let mut index = Index::new();
    index.upsert(message(1), "明天3点开会 Meeting at 3pm, Rust1.83!");
    index.upsert(message(2), "unrelated words");

    for query in ["MEETING", "开会", "３ＰＭ", "rust1", "3"] {
        assert_eq!(ids(&search(&index, query)), [id(1)], "query {query}");
    }
}

#[test]
fn more_matching_terms_rank_higher() {
    let mut index = Index::new();
    index.upsert(message(1), "苹果 香蕉 橘子");
    index.upsert(message(2), "苹果 葡萄 西瓜");
    index.upsert(message(3), "梨子 桃子 李子");

    let hits = search(&index, "苹果 香蕉");
    assert_eq!(ids(&hits), [id(1), id(2)]);
    assert_eq!(hits[0].matched_terms, 2);
    assert_eq!(hits[1].matched_terms, 1);
    assert!(hits[0].relevance > hits[1].relevance);
}

#[test]
fn a_rarer_term_weighs_more() {
    let mut index = Index::new();
    for n in 10..20 {
        index.upsert(message(n), &format!("alpha filler{n}"));
    }
    index.upsert(message(1), "alpha filler");
    index.upsert(message(2), "omega filler");

    let hits = search(&index, "alpha omega");
    assert_eq!(hits[0].id, id(2));
    assert_eq!(hits.len(), 12);
    assert!(hits[0].relevance > hits[1].relevance);
}

#[test]
fn filters_by_kind_conversation_contact_and_time() {
    let conversation = id(100);
    let other_conversation = id(101);
    let contact = id(200);

    let mut index = Index::new();
    index.upsert(
        DocMeta {
            conversation_id: Some(conversation),
            contact_ids: vec![contact],
            ..at(1, 1_000)
        },
        "shared",
    );
    index.upsert(
        DocMeta {
            conversation_id: Some(other_conversation),
            ..at(2, 2_000)
        },
        "shared",
    );
    index.upsert(
        DocMeta {
            kind: DocKind::Memory,
            contact_ids: vec![id(201), contact],
            ..message(3)
        },
        "shared",
    );

    let base = Query::new("shared", 10);
    let sorted = |query: &Query| {
        let mut found = ids(&index.search(query));
        found.sort();
        found
    };

    assert_eq!(sorted(&base), [id(1), id(2), id(3)]);
    assert_eq!(
        sorted(&Query {
            kinds: Some(vec![DocKind::Memory]),
            ..base.clone()
        }),
        [id(3)]
    );
    assert_eq!(
        sorted(&Query {
            kinds: Some(vec![]),
            ..base.clone()
        }),
        Vec::<Uuid>::new()
    );
    assert_eq!(
        sorted(&Query {
            conversation_id: Some(conversation),
            ..base.clone()
        }),
        [id(1)]
    );
    assert_eq!(
        sorted(&Query {
            contact_id: Some(contact),
            ..base.clone()
        }),
        [id(1), id(3)]
    );
    // Bounds are inclusive; the document with an unknown time is excluded as
    // soon as any time bound is set.
    assert_eq!(
        sorted(&Query {
            since: Some(1_000),
            ..base.clone()
        }),
        [id(1), id(2)]
    );
    assert_eq!(
        sorted(&Query {
            until: Some(1_000),
            ..base.clone()
        }),
        [id(1)]
    );
    assert_eq!(
        sorted(&Query {
            since: Some(1_001),
            until: Some(2_000),
            ..base.clone()
        }),
        [id(2)]
    );
    assert_eq!(
        sorted(&Query {
            since: Some(i64::MIN),
            ..base.clone()
        }),
        [id(1), id(2)]
    );
}

#[test]
fn upsert_replaces_text_and_metadata() {
    let mut index = Index::new();
    index.upsert(message(1), "apple 苹果");
    index.upsert(
        DocMeta {
            kind: DocKind::Memory,
            ..message(1)
        },
        "banana",
    );

    assert_eq!(index.len(), 1);
    assert!(search(&index, "apple").is_empty());
    assert!(search(&index, "苹果").is_empty());
    assert!(search(&index, "苹").is_empty());
    assert_eq!(ids(&search(&index, "banana")), [id(1)]);
    let memories = Query {
        kinds: Some(vec![DocKind::Memory]),
        ..Query::new("banana", 10)
    };
    assert_eq!(ids(&index.search(&memories)), [id(1)]);

    let mut fresh = Index::new();
    fresh.upsert(message(1), "banana");
    assert_eq!(index.term_count(), fresh.term_count());
}

#[test]
fn remove_purges_postings_and_dictionary() {
    let mut index = Index::new();
    index.upsert(message(1), "common 共同 alpha");
    index.upsert(message(2), "common 共同 secretword 秘密话");

    assert!(index.remove(id(2)));
    assert!(!index.remove(id(2)));
    assert!(!index.contains(id(2)));
    assert_eq!(index.len(), 1);
    assert!(search(&index, "secretword").is_empty());
    assert!(search(&index, "秘密").is_empty());
    assert!(search(&index, "秘").is_empty());
    assert_eq!(ids(&search(&index, "common")), [id(1)]);

    let mut survivor_only = Index::new();
    survivor_only.upsert(message(1), "common 共同 alpha");
    assert_eq!(index.term_count(), survivor_only.term_count());

    assert!(index.remove(id(1)));
    assert!(index.is_empty());
    assert_eq!(index.term_count(), 0);
}

#[test]
fn remove_matching_forgets_a_contact() {
    let forgotten = id(300);
    let mut index = Index::new();
    index.upsert(
        DocMeta {
            contact_ids: vec![forgotten],
            ..message(1)
        },
        "hello 再见 onlyforgotten",
    );
    index.upsert(
        DocMeta {
            contact_ids: vec![id(301), forgotten],
            ..message(2)
        },
        "hello again 也是秘密",
    );
    index.upsert(
        DocMeta {
            contact_ids: vec![id(301)],
            ..message(3)
        },
        "hello there",
    );

    let removed = index.remove_matching(|meta| meta.contact_ids.contains(&forgotten));
    assert_eq!(removed, 2);
    assert_eq!(index.len(), 1);
    assert_eq!(ids(&search(&index, "hello")), [id(3)]);
    for gone in ["onlyforgotten", "再见", "秘密", "again"] {
        assert!(search(&index, gone).is_empty(), "{gone}");
    }

    let mut survivor_only = Index::new();
    survivor_only.upsert(message(3), "hello there");
    assert_eq!(index.term_count(), survivor_only.term_count());
    assert_eq!(index.remove_matching(|_| false), 0);
}

#[test]
fn ties_break_by_newest_then_id_and_are_stable() {
    let docs = [
        (5, None),
        (4, Some(100)),
        (3, Some(300)),
        (2, Some(300)),
        (1, Some(200)),
        (6, None),
    ];
    let build = |order: &[usize]| {
        let mut index = Index::new();
        for &i in order {
            let (n, time) = docs[i];
            index.upsert(
                DocMeta {
                    occurred_at: time,
                    ..message(n)
                },
                "same text",
            );
        }
        index
    };
    let forward = build(&[0, 1, 2, 3, 4, 5]);
    let backward = build(&[5, 4, 3, 2, 1, 0]);

    let expected = [id(2), id(3), id(1), id(4), id(5), id(6)];
    assert_eq!(ids(&search(&forward, "same")), expected);
    assert_eq!(
        search(&forward, "same text"),
        search(&backward, "same text")
    );
    assert_eq!(search(&forward, "same"), search(&forward, "same"));
}

#[test]
fn an_empty_query_or_zero_limit_returns_nothing() {
    let mut index = Index::new();
    index.upsert(message(1), "anything 什么");
    assert!(search(&index, "").is_empty());
    assert!(search(&index, "   ,,,!!? ——").is_empty());
    assert!(index.search(&Query::new("anything", 0)).is_empty());
    assert!(Index::new().search(&Query::new("anything", 5)).is_empty());
}

#[test]
fn limit_keeps_the_best_hits() {
    let mut index = Index::new();
    for n in 1..=10u128 {
        let repeats = "word ".repeat(n as usize);
        index.upsert(message(n), &format!("{repeats} pad"));
    }
    let all = search(&index, "word");
    assert_eq!(all.len(), 10);
    let top = index.search(&Query::new("word", 3));
    assert_eq!(top.len(), 3);
    assert_eq!(top, all[..3]);
}

#[test]
fn debug_output_carries_counts_not_content() {
    let mut index = Index::new();
    index.upsert(message(1), "secretword 机密内容");
    let printed = format!("{index:?}");
    assert!(!printed.contains("secretword"));
    assert!(!printed.contains("机密"));
    assert!(printed.contains("docs: 1"));

    let query = format!("{:?}", Query::new("secretword", 3));
    assert!(!query.contains("secretword"));
}
