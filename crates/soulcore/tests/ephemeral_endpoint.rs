//! Temporary stores and synthetic bearer only; no external endpoint calls.
#![cfg(feature = "local-validation")]
use soulcore::commands::session::{Session, CONFIG_FILE_NAME};

#[test]
fn lab_bearer_is_usable_but_never_saved_or_restored() {
    let directory = tempfile::tempdir().unwrap();
    let endpoint = soul_testkit::MockLlm::start().unwrap();
    let secret = "synthetic-lab-memory-only-bearer";
    let mut session = Session::open(directory.path());
    let configuration = serde_json::from_value(serde_json::json!({
        "url":endpoint.base_url(), "model":"synthetic-model", "timeout_secs":17,
        "key_update":{"action":"replace", "value":secret}
    }))
    .unwrap();
    session
        .configure_ephemeral_user_endpoint(configuration)
        .unwrap();
    assert!(
        !directory.path().join(CONFIG_FILE_NAME).exists(),
        "lab configuration must not write a protected key"
    );
    assert!(!format!("{session:?}").contains(secret));
    let plan = session.prepare_draft("synthetic paste", None).unwrap();
    let _ = session.generate_draft(&plan.approval());
    assert!(endpoint.requests()[0]
        .headers
        .iter()
        .any(|(name, value)| name.eq_ignore_ascii_case("authorization")
            && value == &format!("Bearer {secret}")));
    // An unrelated settings save must still have no ciphertext key to serialize.
    let root = tempfile::tempdir().unwrap();
    session.authorize(root.path().to_str().unwrap()).unwrap();
    let disk = std::fs::read_to_string(directory.path().join(CONFIG_FILE_NAME)).unwrap();
    assert!(!disk.contains(secret));
    let saved: serde_json::Value = serde_json::from_str(&disk).unwrap();
    assert!(saved["endpoint"]["protected_key"].is_null());
    drop(session);
    let mut restarted = Session::open(directory.path());
    let plan = restarted.prepare_draft("synthetic paste", None).unwrap();
    let _ = restarted.generate_draft(&plan.approval());
    let requests = endpoint.requests();
    assert_eq!(requests.len(), 2);
    assert!(!requests[1]
        .headers
        .iter()
        .any(|(name, _)| name.eq_ignore_ascii_case("authorization")));
}

#[test]
fn ephemeral_configuration_cannot_replace_an_existing_endpoint() {
    let directory = tempfile::tempdir().unwrap();
    let endpoint = soul_testkit::MockLlm::start().unwrap();
    let mut session = Session::open(directory.path());
    let configuration = |key| {
        serde_json::from_value(serde_json::json!({
            "url":endpoint.base_url(), "model":"synthetic-model", "timeout_secs":17,
            "key_update":key
        }))
        .unwrap()
    };
    session
        .configure_ephemeral_user_endpoint(configuration(serde_json::json!({"action":"clear"})))
        .unwrap();
    let before = serde_json::to_value(session.snapshot()).unwrap();
    assert!(session
        .configure_ephemeral_user_endpoint(configuration(
            serde_json::json!({"action":"replace", "value":"synthetic-rejected-key"})
        ))
        .is_err());
    assert_eq!(serde_json::to_value(session.snapshot()).unwrap(), before);
    assert!(!directory.path().join(CONFIG_FILE_NAME).exists());
    let plan = session.prepare_draft("synthetic paste", None).unwrap();
    let _ = session.generate_draft(&plan.approval());
    let requests = endpoint.requests();
    assert_eq!(requests.len(), 1);
    assert!(!requests[0]
        .headers
        .iter()
        .any(|(name, _)| name.eq_ignore_ascii_case("authorization")));
}
