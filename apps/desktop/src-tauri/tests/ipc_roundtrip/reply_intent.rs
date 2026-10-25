//! Four production prepare handlers receive and hold the same explicit intent.
use super::*;

fn send(shell: &Shell, endpoint: &MockLlm, plan: &Value) {
    let before = endpoint.request_count();
    let _ = shell.invoke(
        "generate_draft",
        json!({"approval":{"preparation_id":plan["preparation_id"],"plan_hash":plan["plan_hash"]}}),
    );
    let requests = endpoint.requests();
    assert_eq!(requests.len(), before + 1);
    let wire: Value = serde_json::from_str(&requests[before].body).unwrap();
    assert_eq!(wire["messages"][1]["content"], plan["body_preview"]);
    let user = wire["messages"][1]["content"].as_str().unwrap();
    assert!(user.contains("kind: decline"));
    assert!(user.starts_with("<<<CURRENT_OWNER_"));
    assert!(user.contains("<<<QUOTED_HISTORY_"));
    assert!(!user.contains("13800138000"));
}

#[test]
fn explicit_intent_crosses_ordinary_memory_insight_and_conversation_ipc_with_exact_preview() {
    let shell = Shell::on(scratch());
    let endpoint = MockLlm::start().unwrap();
    shell
        .invoke("set_user_endpoint", json!({"url":endpoint.base_url()}))
        .unwrap();
    shell
        .import(
            "soul-import-v1",
            &fixture("import/soul-import-v1/valid_basic.jsonl"),
        )
        .unwrap();
    let intent = json!({"kind":"decline","note":"事实：另有安排 13800138000"});
    let plan = shell
        .invoke(
            "prepare_draft",
            json!({"pasted":"synthetic received words","intent":intent}),
        )
        .unwrap();
    send(&shell, &endpoint, &plan);
    let memory = write_context_memory(&shell);
    let id = &memory["memory_id"];
    let context = select_context_memory(&shell, id);
    let prepared=shell.invoke("prepare_draft_with_memory",json!({"pasted":"synthetic received words","contextId":context["context_id"],"ownerIds":[id],"includeOriginal":false,"intent":intent})).unwrap();
    send(&shell, &endpoint, &prepared["prepared"]["plan"]);
    let bundles = shell.invoke("local_insights", json!({})).unwrap();
    let bundle = &bundles[0];
    let context=shell.invoke("prepare_insight_context",json!({"request":{"bundle_id":bundle["bundle_id"],"contact_id":bundle["summaries"][0]["contact_id"]}})).unwrap();
    let prepared=shell.invoke("prepare_draft_with_insight",json!({"pasted":"synthetic received words","contextId":context["context_id"],"includeCounts":true,"includeOriginal":false,"intent":intent})).unwrap();
    send(&shell, &endpoint, &prepared["prepared"]["plan"]);
    let listed = shell
        .invoke("list_conversations", json!({"request":{}}))
        .unwrap();
    let conversation = &listed["conversations"][0]["conversation"];
    let timeline = shell
        .invoke(
            "conversation_timeline",
            json!({"request":{"conversation":conversation}}),
        )
        .unwrap();
    let target = timeline["messages"]
        .as_array()
        .unwrap()
        .iter()
        .rev()
        .find(|row| row["direction"] == "incoming")
        .unwrap()["event_id"]
        .clone();
    let selected = shell
        .invoke(
            "select_conversation_segment",
            json!({"request":{"conversation":conversation,"target_event_id":target}}),
        )
        .unwrap();
    let plan = shell
        .invoke(
            "prepare_conversation_draft",
            json!({"request":{"selection_id":selected["selection_id"],"intent":intent}}),
        )
        .unwrap();
    assert_eq!(plan["carries_exempted_original"], false);
    send(&shell, &endpoint, &plan);
    assert_eq!(endpoint.request_count(), 4);
}

#[test]
fn invalid_custom_and_61_scalar_notes_are_refused_without_echoing_notes_or_contacting_an_endpoint()
{
    let shell = Shell::on(scratch());
    let endpoint = MockLlm::start().unwrap();
    shell
        .invoke("set_user_endpoint", json!({"url":endpoint.base_url()}))
        .unwrap();
    for note in [" \n ".to_owned(), "🙂".repeat(61)] {
        let error = shell
            .invoke(
                "prepare_draft",
                json!({"pasted":"synthetic received words","intent":{"kind":"custom","note":note}}),
            )
            .unwrap_err();
        assert!(!error.to_string().contains("🙂"));
    }
    assert_eq!(endpoint.request_count(), 0);
}
