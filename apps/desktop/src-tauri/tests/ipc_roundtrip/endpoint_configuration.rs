//! Production IPC configuration with synthetic settings and temporary stores.
use super::{json, scratch, MockLlm, Shell};

#[test]
fn saved_endpoint_roundtrips_through_registered_ipc_and_restart() {
    let endpoint = MockLlm::start().unwrap();
    let shell = Shell::on(scratch());
    let snapshot = shell
        .invoke(
            "configure_user_endpoint",
            json!({"configuration": {
                "url": format!("{}/v1?discard=synthetic", endpoint.base_url()),
                "model": "synthetic-ipc-model", "timeout_secs": 9,
                "key_update": {"action":"keep"}
            }}),
        )
        .unwrap();
    assert_eq!(snapshot["llm_endpoint"]["origin"], endpoint.base_url());
    assert_eq!(snapshot["llm_endpoint"]["model"], "synthetic-ipc-model");
    assert_eq!(snapshot["llm_endpoint"]["timeout_secs"], 9);
    assert_eq!(snapshot["llm_endpoint"]["key_configured"], false);
    assert_eq!(endpoint.request_count(), 0);
    let plan = shell
        .invoke("prepare_draft", json!({"pasted":"synthetic paste"}))
        .unwrap();
    let shell = shell.restart();
    let restored = shell.invoke("config_snapshot", json!({})).unwrap();
    assert_eq!(restored["llm_endpoint"], snapshot["llm_endpoint"]);
    assert_eq!(restored["collect_enabled"], false);
    assert!(shell
        .invoke(
            "generate_draft",
            json!({"approval": {
                "preparation_id":plan["preparation_id"], "plan_hash":plan["plan_hash"]
            }})
        )
        .is_err());
    assert_eq!(endpoint.request_count(), 0);
    shell.invoke("clear_user_endpoint", json!({})).unwrap();
    assert_eq!(
        shell
            .restart()
            .invoke("config_snapshot", json!({}))
            .unwrap()["llm_endpoint_configured"],
        false
    );
}

#[test]
fn persistence_failure_crosses_ipc_as_refusal_and_keeps_the_saved_endpoint() {
    let directory = scratch();
    let shell = Shell::on(&directory);
    let before = shell
        .invoke(
            "configure_user_endpoint",
            json!({"configuration": {
                "url":"https://example.test/v1", "model":"synthetic-model", "timeout_secs":30,
                "key_update":{"action":"clear"}
            }}),
        )
        .unwrap();
    std::fs::create_dir(directory.join("config.json.partial")).unwrap();
    let refusal = shell.invoke("clear_user_endpoint", json!({})).unwrap_err();
    assert!(refusal["explanation"].is_string());
    assert_eq!(shell.invoke("config_snapshot", json!({})).unwrap(), before);
}
