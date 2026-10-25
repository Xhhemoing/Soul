//! R1 configuration uses synthetic values and temporary stores only.
use soulcore::commands::session::{read_stored_config, Session, CONFIG_FILE_NAME};

fn configure(
    session: &mut Session,
    url: &str,
    model: &str,
    timeout_secs: u64,
    key: serde_json::Value,
) -> Result<serde_json::Value, soulcore::commands::session::SessionRefusal> {
    let configuration = serde_json::from_value(serde_json::json!({
        "url": url, "model": model, "timeout_secs": timeout_secs, "key_update": key,
    }))
    .unwrap();
    session
        .configure_user_endpoint(configuration)
        .map(|value| serde_json::to_value(value).unwrap())
}

#[test]
fn restart_restores_endpoint_settings_without_restoring_collection_consent() {
    let directory = tempfile::tempdir().unwrap();
    std::fs::write(
        directory.path().join(CONFIG_FILE_NAME),
        r#"{"wizard_completed":true,"authorized_roots":[],"endpoint":{"origin":"https://example.test","model":"synthetic-model","timeout_secs":17,"protected_key":null}}"#,
    )
    .unwrap();
    assert!(read_stored_config(directory.path()).is_ok());
    let session = Session::open(directory.path());
    let snapshot = serde_json::to_value(session.snapshot()).unwrap();
    assert_eq!(snapshot["llm_endpoint"]["origin"], "https://example.test");
    assert_eq!(snapshot["llm_endpoint"]["model"], "synthetic-model");
    assert_eq!(snapshot["llm_endpoint"]["timeout_secs"], 17);
    assert_eq!(snapshot["llm_endpoint"]["key_configured"], false);
    assert_eq!(snapshot["collect_enabled"], false);
}

#[test]
fn configuration_is_atomic_replaces_existing_file_and_clear_survives_restart() {
    let directory = tempfile::tempdir().unwrap();
    let mut session = Session::open(directory.path());
    configure(
        &mut session,
        "https://EXAMPLE.test:443/v1?discard=synthetic",
        "model-one",
        30,
        serde_json::json!({"action":"keep"}),
    )
    .unwrap();
    let snapshot = configure(
        &mut session,
        "https://example.test",
        "model-two",
        11,
        serde_json::json!({"action":"clear"}),
    )
    .unwrap();
    assert_eq!(snapshot["llm_endpoint"]["origin"], "https://example.test");
    drop(session);
    let mut session = Session::open(directory.path());
    assert_eq!(
        serde_json::to_value(session.snapshot()).unwrap()["llm_endpoint"]["model"],
        "model-two"
    );
    session.clear_user_endpoint().unwrap();
    drop(session);
    assert!(
        !Session::open(directory.path())
            .snapshot()
            .llm_endpoint_configured
    );
}

#[test]
fn invalid_settings_and_failed_persistence_preserve_the_active_settings() {
    let directory = tempfile::tempdir().unwrap();
    let mut session = Session::open(directory.path());
    let before = configure(
        &mut session,
        "https://example.test",
        "synthetic-model",
        30,
        serde_json::json!({"action":"clear"}),
    )
    .unwrap();
    for (model, timeout) in [("", 30), ("synthetic-model", 0), ("synthetic-model", 121)] {
        assert!(configure(
            &mut session,
            "https://elsewhere.test",
            model,
            timeout,
            serde_json::json!({"action":"clear"})
        )
        .is_err());
        assert_eq!(serde_json::to_value(session.snapshot()).unwrap(), before);
    }
    // A directory in the atomic write's temporary-file position makes writes fail.
    std::fs::create_dir(directory.path().join(format!("{CONFIG_FILE_NAME}.partial"))).unwrap();
    assert!(configure(
        &mut session,
        "https://elsewhere.test",
        "other-model",
        20,
        serde_json::json!({"action":"clear"})
    )
    .is_err());
    assert!(session.clear_user_endpoint().is_err());
    assert_eq!(serde_json::to_value(session.snapshot()).unwrap(), before);
}

#[test]
fn reconfiguration_revokes_previews_and_unstarted_dispatch_without_releasing_ownership() {
    let directory = tempfile::tempdir().unwrap();
    let endpoint = soul_testkit::MockLlm::start().unwrap();
    let mut session = Session::open(directory.path());
    configure(
        &mut session,
        &endpoint.base_url(),
        "synthetic-model",
        30,
        serde_json::json!({"action":"clear"}),
    )
    .unwrap();
    let old = session
        .prepare_draft("synthetic paste", None)
        .unwrap()
        .approval();
    configure(
        &mut session,
        &endpoint.base_url(),
        "synthetic-model",
        20,
        serde_json::json!({"action":"keep"}),
    )
    .unwrap();
    assert!(session.begin_draft(&old).is_err());
    let approval = session
        .prepare_draft("synthetic paste", None)
        .unwrap()
        .approval();
    let work = session.begin_draft(&approval).unwrap();
    configure(
        &mut session,
        &endpoint.base_url(),
        "synthetic-model",
        19,
        serde_json::json!({"action":"keep"}),
    )
    .unwrap();
    assert!(session.prepare_draft("next", None).is_err());
    let completed = work.execute();
    assert_eq!(endpoint.request_count(), 0);
    assert!(session.prepare_draft("next", None).is_err());
    assert!(session.complete_draft(completed).is_err());
    assert!(session.prepare_draft("next", None).is_ok());
}

#[cfg(not(windows))]
#[test]
fn saving_a_key_off_windows_fails_without_a_plaintext_fallback() {
    let directory = tempfile::tempdir().unwrap();
    let mut session = Session::open(directory.path());
    let result = configure(
        &mut session,
        "https://example.test",
        "synthetic-model",
        30,
        serde_json::json!({"action":"replace", "value":"synthetic-only-key"}),
    );
    assert!(result.is_err());
    assert!(!session.snapshot().llm_endpoint_configured);
    assert!(!directory.path().join(CONFIG_FILE_NAME).exists());
}

#[test]
fn secret_input_debug_and_invalid_secret_deserialization_never_echo_the_secret() {
    use soulcore::commands::session::EndpointConfiguration;
    let configuration: EndpointConfiguration = serde_json::from_value(serde_json::json!({
        "url":"https://example.test", "model":"synthetic-model", "key_update":{"action":"replace","value":"synthetic-only-key"}
    })).unwrap();
    assert_eq!(configuration.timeout_secs, 30);
    assert!(!format!("{configuration:?}").contains("synthetic-only-key"));
    let error = serde_json::from_value::<EndpointConfiguration>(serde_json::json!({
        "url":"https://example.test", "model":"synthetic-model", "key_update":{"action":"replace","value":"synthetic-key\r\ninjected"}
    })).unwrap_err();
    assert!(!error.to_string().contains("synthetic-key"));
}

#[test]
fn keep_without_an_existing_key_can_change_origin() {
    let directory = tempfile::tempdir().unwrap();
    let mut session = Session::open(directory.path());
    configure(
        &mut session,
        "https://example.test",
        "synthetic-model",
        30,
        serde_json::json!({"action":"keep"}),
    )
    .unwrap();
    let next = configure(
        &mut session,
        "https://elsewhere.test",
        "synthetic-model",
        30,
        serde_json::json!({"action":"keep"}),
    )
    .unwrap();
    assert_eq!(next["llm_endpoint"]["origin"], "https://elsewhere.test");
    assert_eq!(next["llm_endpoint"]["key_configured"], false);
}

#[test]
fn malformed_saved_key_never_reaches_the_configuration_error() {
    let directory = tempfile::tempdir().unwrap();
    std::fs::write(directory.path().join(CONFIG_FILE_NAME), r#"{"endpoint":{"origin":"https://example.test","model":"synthetic-model","timeout_secs":30,"protected_key":"synthetic-secret-in-malformed-file"}}"#).unwrap();
    let session = Session::open(directory.path());
    assert!(!session.snapshot().llm_endpoint_configured);
    assert!(!session
        .status()
        .config_problem
        .unwrap()
        .contains("synthetic-secret-in-malformed-file"));
}

#[test]
fn legacy_set_cannot_mutate_or_persist_over_saved_settings() {
    let directory = tempfile::tempdir().unwrap();
    let mut session = Session::open(directory.path());
    let before = configure(
        &mut session,
        "https://example.test",
        "synthetic-model",
        30,
        serde_json::json!({"action":"clear"}),
    )
    .unwrap();
    let old = session
        .prepare_draft("synthetic paste", None)
        .unwrap()
        .approval();
    let disk_before = std::fs::read(directory.path().join(CONFIG_FILE_NAME)).unwrap();
    assert!(session.set_user_endpoint("https://elsewhere.test").is_err());
    assert_eq!(serde_json::to_value(session.snapshot()).unwrap(), before);
    assert_eq!(
        std::fs::read(directory.path().join(CONFIG_FILE_NAME)).unwrap(),
        disk_before
    );
    // Rejecting a legacy call has not invalidated an already reviewed plan.
    drop(session.begin_draft(&old).unwrap());
    drop(session);
    assert_eq!(
        serde_json::to_value(Session::open(directory.path()).snapshot()).unwrap(),
        before
    );
}

#[test]
fn unavailable_protected_key_can_be_cleared_without_becoming_an_active_endpoint() {
    let directory = tempfile::tempdir().unwrap();
    let endpoint = soul_testkit::MockLlm::start().unwrap();
    std::fs::write(directory.path().join(CONFIG_FILE_NAME), serde_json::json!({
        "endpoint":{"origin":endpoint.base_url(),"model":"synthetic-model","timeout_secs":30,"protected_key":[1,2,3]}
    }).to_string()).unwrap();
    let mut session = Session::open(directory.path());
    let snapshot = serde_json::to_value(session.snapshot()).unwrap();
    assert_eq!(snapshot["llm_endpoint_configured"], false);
    assert_eq!(snapshot["llm_endpoint"]["origin"], endpoint.base_url());
    assert_eq!(snapshot["llm_endpoint"]["key_configured"], true);
    let approval = session
        .prepare_draft("synthetic paste", None)
        .unwrap()
        .approval();
    assert!(session.generate_draft(&approval).is_err());
    assert_eq!(endpoint.request_count(), 0);
    session.clear_user_endpoint().unwrap();
    drop(session);
    let snapshot = serde_json::to_value(Session::open(directory.path()).snapshot()).unwrap();
    assert!(snapshot["llm_endpoint"].is_null());
    assert_eq!(snapshot["llm_endpoint_configured"], false);
}

#[cfg(windows)]
#[test]
fn dpapi_key_is_bound_to_origin_and_reaches_only_the_authorization_header() {
    let directory = tempfile::tempdir().unwrap();
    let endpoint = soul_testkit::MockLlm::start().unwrap();
    let elsewhere = soul_testkit::MockLlm::start().unwrap();
    let secret = "synthetic-r1-secret-never-real";
    let mut session = Session::open(directory.path());
    let snapshot = configure(
        &mut session,
        &endpoint.base_url(),
        "synthetic-model",
        30,
        serde_json::json!({"action":"replace", "value": secret}),
    )
    .unwrap();
    assert_eq!(snapshot["llm_endpoint"]["key_configured"], true);
    assert!(!snapshot.to_string().contains(secret));
    assert!(!format!("{session:?}").contains(secret));
    let disk = std::fs::read_to_string(directory.path().join(CONFIG_FILE_NAME)).unwrap();
    assert!(!disk.contains(secret));
    assert!(configure(
        &mut session,
        &elsewhere.base_url(),
        "synthetic-model",
        30,
        serde_json::json!({"action":"keep"})
    )
    .is_err());
    drop(session);
    let mut session = Session::open(directory.path());
    let plan = session.prepare_draft("synthetic paste", None).unwrap();
    assert!(!serde_json::to_string(&plan).unwrap().contains(secret));
    // Empty mock replies may be refused by the draft parser after the request.
    let _ = session.generate_draft(&plan.approval());
    let recorded = endpoint.requests();
    assert_eq!(recorded.len(), 1);
    assert!(recorded[0]
        .headers
        .iter()
        .any(|(name, value)| name.eq_ignore_ascii_case("authorization")
            && value == &format!("Bearer {secret}")));
    assert!(!recorded[0].body.contains(secret));
    assert_eq!(
        serde_json::from_str::<serde_json::Value>(&recorded[0].body).unwrap()["model"],
        "synthetic-model"
    );
    assert!(!serde_json::to_string(&session.audit().unwrap())
        .unwrap()
        .contains(secret));
    endpoint.set_redirect(elsewhere.chat_completions_url());
    let plan = session.prepare_draft("synthetic paste", None).unwrap();
    assert!(session.generate_draft(&plan.approval()).is_err());
    assert_eq!(elsewhere.request_count(), 0);
}
