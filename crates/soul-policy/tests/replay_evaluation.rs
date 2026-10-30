use soul_policy::e1::{E1Purpose, E1RequestPlan, DRAFTING_INSTRUCTION_V2};
use soul_policy::net_guard::{EgressConfig, NetGuard};
use soul_policy::redactor::{ExemptionRequest, KnownIdentifiers, Redactor, Turn};
use soul_schema::common::SealedSubject;
use uuid::Uuid;

#[test]
fn bounded_replay_uses_the_production_serializer_and_redactor() {
    let redactor = Redactor::new(KnownIdentifiers::new().with_name("合成甲"));
    let turn = Turn::new(
        Uuid::now_v7(),
        SealedSubject::ThirdParty,
        "合成甲 13800138000",
    );
    let grant = ExemptionRequest::for_turn(turn.turn_id)
        .confirm(true)
        .unwrap();
    let body = redactor.redact_for_e1_with_exemption(&[turn], grant);
    let guard = NetGuard::new(EgressConfig::with_user_endpoint("http://127.0.0.1:9000").unwrap());
    let permit = guard.authorize_e1("http://127.0.0.1:9000").unwrap();
    let plan =
        E1RequestPlan::chat_completions_for(E1Purpose::EvaluationBlind, permit, "test", body)
            .with_completion_limit(2048)
            .unwrap();
    let value = plan.json_body();
    assert_eq!(value["max_completion_tokens"], 2048);
    assert_eq!(
        serde_json::from_str::<serde_json::Value>(&plan.encoded_body()).unwrap(),
        value
    );
    let encoded = plan.encoded_body();
    assert!(!encoded.contains("合成甲"));
    assert!(!encoded.contains("13800138000"));
    assert!(encoded.contains("QUOTED_EXTERNAL_MATERIAL"));
    assert_eq!(E1Purpose::Draft.instruction(), DRAFTING_INSTRUCTION_V2);
    assert_ne!(
        E1Purpose::EvaluationBlind.instruction(),
        DRAFTING_INSTRUCTION_V2
    );
}

#[test]
fn completion_limit_cannot_be_zero_or_unbounded() {
    for limit in [0, 8193, u32::MAX] {
        let guard =
            NetGuard::new(EgressConfig::with_user_endpoint("http://127.0.0.1:9000").unwrap());
        let body = Redactor::default().redact_for_e1(&[]);
        let plan = E1RequestPlan::chat_completions(
            guard.authorize_e1("http://127.0.0.1:9000").unwrap(),
            "test",
            body,
        );
        assert!(plan.with_completion_limit(limit).is_err());
    }
}
