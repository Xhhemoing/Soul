//! A bounded source-fragment grant does not alter single-turn or research APIs.
use soul_policy::redactor::{
    combine_redacted, KnownIdentifiers, OneShotSegmentExemption, Redactor, Turn,
    SEGMENT_BODY_PLACEHOLDER,
};
use soul_schema::common::SealedSubject;
use uuid::Uuid;

fn turns() -> Vec<Turn> {
    vec![
        Turn::new(
            Uuid::now_v7(),
            SealedSubject::Owner,
            "owner private historical words",
        ),
        Turn::new(
            Uuid::now_v7(),
            SealedSubject::ThirdParty,
            "peer private historical words 李雷 13800138000",
        ),
    ]
}

#[test]
fn declining_confirmation_hides_owner_and_peer_history_without_reclassifying_them() {
    let turns = turns();
    let redactor = Redactor::new(KnownIdentifiers::new());
    let grant = OneShotSegmentExemption::confirm(&turns, false).unwrap();
    assert!(grant.is_none());
    let body = redactor.redact_segment_for_e1(&turns, grant).unwrap();
    assert_eq!(turns[0].subject, SealedSubject::Owner);
    assert_eq!(body.third_party_turns(), 1);
    assert_eq!(body.placeheld_turns(), 1);
    assert_eq!(body.as_str().matches(SEGMENT_BODY_PLACEHOLDER).count(), 2);
    assert!(!body.as_str().contains("private historical words"));
    assert!(!body.carries_exempted_original());
}

#[test]
fn a_confirmed_set_cannot_be_reused_for_different_events_or_composed_into_two_grants() {
    let turns = turns();
    let redactor = Redactor::new(KnownIdentifiers::new().with_name("李雷"));
    let body = redactor
        .redact_segment_for_e1(
            &turns,
            OneShotSegmentExemption::confirm(&turns, true).unwrap(),
        )
        .unwrap();
    assert!(body.carries_exempted_original());
    assert!(body.as_str().contains("owner private historical words"));
    assert!(!body.as_str().contains("李雷"));
    assert!(!body.as_str().contains("13800138000"));
    assert!(!format!("{body:?}").contains("private historical words"));
    assert!(combine_redacted(&[&body, &body]).is_err());
    let other = vec![Turn::new(
        Uuid::now_v7(),
        SealedSubject::ThirdParty,
        "different historical body",
    )];
    assert!(redactor
        .redact_segment_for_e1(
            &other,
            OneShotSegmentExemption::confirm(&turns, true).unwrap()
        )
        .is_err());
    let default = redactor.redact_segment_for_e1(&turns, None).unwrap();
    assert!(!default.carries_exempted_original());
    assert!(!default.as_str().contains("private historical words"));
}

#[test]
fn raw_unicode_and_exact_event_set_bounds_are_enforced_before_redaction() {
    let make = |count| {
        (0..count)
            .map(|_| Turn::new(Uuid::now_v7(), SealedSubject::ThirdParty, "text"))
            .collect::<Vec<_>>()
    };
    assert!(OneShotSegmentExemption::confirm(&make(10), true).is_ok());
    assert!(OneShotSegmentExemption::confirm(&make(11), true).is_err());
    let mut duplicate = make(2);
    duplicate[1].turn_id = duplicate[0].turn_id;
    assert!(OneShotSegmentExemption::confirm(&duplicate, true).is_err());
    let allowed = vec![
        Turn::new(Uuid::now_v7(), SealedSubject::Owner, "🙂".repeat(2000)),
        Turn::new(Uuid::now_v7(), SealedSubject::ThirdParty, "界".repeat(2000)),
    ];
    assert!(OneShotSegmentExemption::confirm(&allowed, true).is_ok());
    let too_long = vec![
        allowed[0].clone(),
        Turn::new(Uuid::now_v7(), SealedSubject::ThirdParty, "界".repeat(2001)),
    ];
    assert!(OneShotSegmentExemption::confirm(&too_long, true).is_err());
    assert!(OneShotSegmentExemption::confirm(
        &[Turn::new(
            Uuid::now_v7(),
            SealedSubject::Owner,
            "owner target"
        )],
        true
    )
    .is_err());
}
