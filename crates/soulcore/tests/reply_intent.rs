//! R3 uses synthetic inputs, temporary stores and loopback only.
use soul_testkit::MockLlm;
use soulcore::commands::session::Session;

#[test]
fn default_preparation_sends_explicit_answer_only_intent_separately_from_quoted_history() {
    let directory = tempfile::tempdir().unwrap();
    let endpoint = MockLlm::start().unwrap();
    let mut session = Session::open(directory.path());
    session.set_user_endpoint(&endpoint.base_url()).unwrap();
    let plan = session
        .prepare_draft("synthetic received historical words", None)
        .unwrap();
    let _ = session.generate_draft(&plan.approval());
    let requests = endpoint.requests();
    assert_eq!(requests.len(), 1);
    let actual: serde_json::Value = serde_json::from_str(&requests[0].body).unwrap();
    let user = actual["messages"][1]["content"].as_str().unwrap();
    assert!(
        user.contains("只回答问题，不做新承诺"),
        "default owner intent was absent from the actual request"
    );
    assert!(user.contains("CURRENT_OWNER"));
    assert!(user.contains("QUOTED_HISTORY"));
    assert!(!user.contains("synthetic received historical words"));
}
