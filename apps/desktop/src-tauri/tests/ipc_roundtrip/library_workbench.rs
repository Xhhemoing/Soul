//! These are the actual registered IPC handlers and their JSON arguments.
use super::{json, scratch, Shell};
use std::time::{Duration, Instant};

#[test]
fn imported_library_reads_and_owned_draft_readback_cross_registered_ipc() {
    let shell = Shell::on(scratch());
    shell
        .import(
            "soul-import-v1",
            &soul_testkit::fixtures::read_text("synthetic-qq/expected.jsonl").unwrap(),
        )
        .unwrap();
    let sources = shell.invoke("library_sources", json!({})).unwrap();
    assert_eq!(sources["sources"][0]["message_count"], 7);
    assert!(sources["sources"][0]["external_missing_count"].is_null());
    let items = shell
        .invoke("library_items", json!({"request":{}}))
        .unwrap();
    assert_eq!(items["items"].as_array().unwrap().len(), 7);
    let item = &items["items"][0];
    let detail = shell
        .invoke(
            "library_item",
            json!({"request":{"namespace_id":item["namespace_id"],"event_id":item["event_id"]}}),
        )
        .unwrap();
    assert!(detail["body"].is_string());
    assert!(shell
        .invoke(
            "library_item",
            json!({"request":{"namespace_id":"00000000-0000-4000-8000-000000000001","event_id":item["event_id"]}})
        )
        .is_err());
    let found = shell
        .invoke("search_library", json!({"request":{"text":detail["body"]}}))
        .unwrap();
    assert!(!found["hits"].as_array().unwrap().is_empty());
    let endpoint = soul_testkit::MockLlm::start().unwrap();
    endpoint.set_reply("Synthetic IPC reply.");
    shell
        .invoke("set_user_endpoint", json!({"url":endpoint.base_url()}))
        .unwrap();
    let list = shell
        .invoke("list_conversations", json!({"request":{}}))
        .unwrap();
    let key = &list["conversations"][0]["conversation"];
    let timeline = shell
        .invoke(
            "conversation_timeline",
            json!({"request":{"conversation":key}}),
        )
        .unwrap();
    let target = timeline["messages"]
        .as_array()
        .unwrap()
        .iter()
        .find(|message| message["direction"] == "incoming")
        .unwrap();
    let selection=shell.invoke("select_conversation_segment",json!({"request":{"conversation":key,"target_event_id":target["event_id"],"preceding":1}})).unwrap();
    let plan = shell
        .invoke(
            "prepare_conversation_draft",
            json!({"request":{"selection_id":selection["selection_id"]}}),
        )
        .unwrap();
    assert_eq!(plan["origin"], endpoint.base_url());
    let id = "00000000-0000-4000-8000-000000000002";
    let request = json!({"operation_id":id,"approval":{"preparation_id":plan["preparation_id"],"plan_hash":plan["plan_hash"]}});
    shell
        .invoke("start_draft", json!({"request":request}))
        .unwrap();
    let until = Instant::now() + Duration::from_secs(10);
    let view = loop {
        let view = shell
            .invoke("draft_operation", json!({"operationId":id}))
            .unwrap();
        if view["physical_running"] == false {
            break view;
        }
        assert!(Instant::now() < until);
        std::thread::sleep(Duration::from_millis(5));
    };
    assert_eq!(view["state"], "completed");
    assert_eq!(view["result_available"], true);
    assert!(shell
        .invoke("draft_operation_result", json!({"operationId":id}))
        .unwrap()["text"]
        .is_string());
    shell
        .invoke("start_draft", json!({"request":request}))
        .unwrap();
    assert_eq!(endpoint.request_count(), 1);
    let cancelled = shell
        .invoke("cancel_draft_operation", json!({"operationId":id}))
        .unwrap();
    assert_eq!(cancelled["state"], "cancelled");
    assert!(shell
        .invoke("draft_operation_result", json!({"operationId":id}))
        .is_err());
}
