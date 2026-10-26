//! Synthetic endpoint counters through the production draft parser, without IO.
use serde_json::{json, Value};
use soul_draft::reply::{self, EndpointUsage};
use soul_draft::{
    Draft, DraftRequest, DraftSource, Drafter, GenerationRefused, ProfileBrief, ReplyGenerator,
};
use soul_policy::redactor::{KnownIdentifiers, RedactedBody, Redactor};

#[derive(Debug)]
struct Canned(String);
impl ReplyGenerator for Canned {
    fn generate(&mut self, _body: RedactedBody) -> Result<String, GenerationRefused> {
        Ok(self.0.clone())
    }
}
fn response(usage: Value) -> Value {
    json!({"choices":[{"message":{"content":"合成回复：周五可以。"}}],"usage":usage})
}
fn draft(value: Value) -> Draft {
    Drafter::new(Redactor::new(KnownIdentifiers::new()), "synthetic-model")
        .draft_with(
            &DraftRequest::from_paste(ProfileBrief::neutral(), "合成周五安排"),
            None,
            &mut Canned(value.to_string()),
        )
        .unwrap()
}
fn counters(usage: Value) -> Option<EndpointUsage> {
    reply::read_with_usage(&response(usage).to_string()).1
}

#[test]
fn reported_usage_preserves_prompt_including_cache_and_is_not_added_to_draft_json() {
    let with_usage = draft(response(
        json!({"prompt_tokens":4500,"completion_tokens":20,
        "prompt_tokens_details":{"cached_tokens":4200},"total_tokens":4520,
        "provider_extension":{"arbitrary":"not retained"}}),
    ));
    assert_eq!(with_usage.source, DraftSource::UserEndpoint);
    assert_eq!(
        with_usage.usage,
        Some(EndpointUsage {
            prompt_tokens: Some(4500),
            completion_tokens: Some(20),
            cached_tokens: Some(4200)
        })
    );
    let without_usage = draft(response(Value::Null));
    assert!(without_usage.usage.is_none());
    assert_eq!(
        serde_json::to_value(&with_usage).unwrap(),
        serde_json::to_value(&without_usage).unwrap()
    );
    assert!(serde_json::to_value(&with_usage)
        .unwrap()
        .get("usage")
        .is_none());
    let restored: Draft =
        serde_json::from_value(serde_json::to_value(&with_usage).unwrap()).unwrap();
    assert!(
        restored.usage.is_none(),
        "serialized drafts must not persist measured counters"
    );
    assert_eq!(
        serde_json::to_value(with_usage.usage.unwrap()).unwrap(),
        json!({"prompt_tokens":4500,"completion_tokens":20,"cached_tokens":4200})
    );
}

#[test]
fn missing_and_invalid_usage_are_unknown_while_reported_zero_is_known() {
    for value in [
        Value::Null,
        json!({}),
        json!([]),
        json!("unknown"),
        json!(false),
    ] {
        assert_eq!(counters(value), None);
    }
    assert_eq!(
        counters(json!({"prompt_tokens":0,"completion_tokens":0,
        "prompt_tokens_details":{"cached_tokens":0}})),
        Some(EndpointUsage {
            prompt_tokens: Some(0),
            completion_tokens: Some(0),
            cached_tokens: Some(0)
        })
    );
    assert_eq!(
        counters(json!({"completion_tokens":7})),
        Some(EndpointUsage {
            prompt_tokens: None,
            completion_tokens: Some(7),
            cached_tokens: None
        })
    );
    assert_eq!(
        counters(json!({"prompt_tokens_details":{"cached_tokens":8}})),
        Some(EndpointUsage {
            prompt_tokens: None,
            completion_tokens: None,
            cached_tokens: Some(8)
        })
    );
}

#[test]
fn counters_reject_negative_noninteger_wrong_type_and_nonexact_json_integers_independently() {
    for invalid in [
        json!(-1),
        json!(1.5),
        json!(1.0),
        json!("12"),
        json!(false),
        json!([]),
        json!({}),
        json!(9_007_199_254_740_992_u64),
        json!(u64::MAX),
    ] {
        assert_eq!(
            counters(json!({"prompt_tokens":invalid,"completion_tokens":7})),
            Some(EndpointUsage {
                prompt_tokens: None,
                completion_tokens: Some(7),
                cached_tokens: None
            })
        );
        assert_eq!(
            counters(json!({"prompt_tokens":20,"completion_tokens":invalid,
            "prompt_tokens_details":{"cached_tokens":invalid}})),
            Some(EndpointUsage {
                prompt_tokens: Some(20),
                completion_tokens: None,
                cached_tokens: None
            })
        );
    }
    assert_eq!(
        counters(json!({"prompt_tokens":9_007_199_254_740_991_u64,
        "completion_tokens":9_007_199_254_740_991_u64,
        "prompt_tokens_details":{"cached_tokens":9_007_199_254_740_991_u64}})),
        Some(EndpointUsage {
            prompt_tokens: Some(9_007_199_254_740_991),
            completion_tokens: Some(9_007_199_254_740_991),
            cached_tokens: Some(9_007_199_254_740_991)
        })
    );
    assert_eq!(
        counters(json!({"prompt_tokens":12,"prompt_tokens_details":"invalid"})),
        Some(EndpointUsage {
            prompt_tokens: Some(12),
            completion_tokens: None,
            cached_tokens: None
        })
    );
    assert!(
        reply::read_with_usage(r#"{"choices":[],"usage":{"prompt_tokens":1e999}}"#)
            .1
            .is_none()
    );
}

#[test]
fn inconsistent_cache_is_unknown_without_altering_prompt_and_unusable_reply_can_still_cost_tokens()
{
    assert_eq!(
        counters(json!({"prompt_tokens":10,"completion_tokens":2,
        "prompt_tokens_details":{"cached_tokens":11}})),
        Some(EndpointUsage {
            prompt_tokens: Some(10),
            completion_tokens: Some(2),
            cached_tokens: None
        })
    );
    let fallback = draft(json!({"choices":[{"message":{"content":""}}],
        "usage":{"prompt_tokens":41,"completion_tokens":1}}));
    assert_eq!(fallback.source, DraftSource::ToneTemplate);
    assert!(fallback.degraded.is_some());
    assert_eq!(
        fallback.usage,
        Some(EndpointUsage {
            prompt_tokens: Some(41),
            completion_tokens: Some(1),
            cached_tokens: None
        })
    );
}
