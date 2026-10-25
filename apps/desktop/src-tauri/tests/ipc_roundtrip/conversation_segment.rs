//! R2 source selection goes through the same registered commands as the UI.
use super::{json, scratch, Shell};

#[test]
fn a_fresh_install_lists_no_conversations_without_creating_an_egress_grant() {
    let shell = Shell::on(scratch());
    let listed = shell.invoke("list_conversations", json!({"request":{}}));
    assert!(
        listed.is_ok(),
        "the conversation-list command must be registered: {listed:?}"
    );
    let listed = listed.unwrap();
    assert_eq!(listed["conversations"], json!([]));
    assert!(listed["next_cursor"].is_null());
    assert_eq!(
        shell.invoke("config_snapshot", json!({})).unwrap()["llm_endpoint_configured"],
        false
    );
}

#[test]
fn indexed_import_timeline_selection_local_and_confirmed_endpoint_draft_cross_the_real_ipc() {
    let shell = Shell::on(scratch());
    let endpoint = soul_testkit::MockLlm::start().unwrap();
    shell
        .invoke("set_user_endpoint", json!({"url":endpoint.base_url()}))
        .unwrap();
    shell
        .import(
            "telegram-desktop",
            &soul_testkit::fixtures::read_text("import/telegram/result_basic.json").unwrap(),
        )
        .unwrap();
    let list = shell
        .invoke("list_conversations", json!({"request":{}}))
        .unwrap();
    assert_eq!(list["conversations"].as_array().unwrap().len(), 1);
    assert!(!list.to_string().contains("公司门口"));
    let conversation = &list["conversations"][0]["conversation"];
    let timeline = shell
        .invoke(
            "conversation_timeline",
            json!({"request":{"conversation":conversation}}),
        )
        .unwrap();
    assert_eq!(timeline["messages"].as_array().unwrap().len(), 3);
    assert!(!timeline.to_string().contains("公司门口"));
    let target = &timeline["messages"][2]["event_id"];
    let select = || {
        shell
            .invoke(
                "select_conversation_segment",
                json!({"request":{"conversation":conversation,"target_event_id":target}}),
            )
            .unwrap()
    };
    let selection = select();
    assert_eq!(selection["message_count"], 3);
    assert!(selection["messages"][0]["body"]
        .as_str()
        .unwrap()
        .contains("公司门口"));
    let local = shell
        .invoke(
            "draft_conversation_reply",
            json!({"request":{"selection_id":selection["selection_id"]}}),
        )
        .unwrap();
    assert_eq!(local["source"], "tone_template");
    assert_eq!(endpoint.request_count(), 0);
    let selection = select();
    let default = shell
        .invoke(
            "prepare_conversation_draft",
            json!({"request":{"selection_id":selection["selection_id"]}}),
        )
        .unwrap();
    assert!(!default["body_preview"]
        .as_str()
        .unwrap()
        .contains("公司门口"));
    assert_eq!(default["carries_exempted_original"], false);
    let confirmed = shell
        .invoke(
            "prepare_conversation_draft",
            json!({"request":{"selection_id":selection["selection_id"],"include_original":true}}),
        )
        .unwrap();
    assert_eq!(confirmed["carries_exempted_original"], true);
    assert!(confirmed["body_preview"]
        .as_str()
        .unwrap()
        .contains("公司门口"));
    let _=shell.invoke("generate_draft",json!({"approval":{"preparation_id":confirmed["preparation_id"],"plan_hash":confirmed["plan_hash"]}}));
    let requests = endpoint.requests();
    assert_eq!(requests.len(), 1);
    let wire: serde_json::Value = serde_json::from_str(&requests[0].body).unwrap();
    assert_eq!(wire["messages"][1]["content"], confirmed["body_preview"]);
}
