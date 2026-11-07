//! Task contexts, import receipts, and selected memory citations.
use super::*;

#[test]
fn task_context_diagnostics_cross_real_ipc_without_releasing_unknown_contexts() {
    let shell = Shell::on(scratch());
    let memory = shell.invoke("create_memory", json!({"memory": {
        "memory_type": "preference", "title": "合成会议", "summary": "时间：九点\n地点：北门"
    }})).unwrap();
    let id = memory["memory_id"].clone();
    let matched = shell
        .invoke(
            "prepare_task_context",
            json!({"request": {
                "candidate_ids": [id], "task": "周五会议\n需要确认：时间、地点"
            }}),
        )
        .unwrap();
    assert_eq!(matched["assessment"]["status"], json!("matched"));
    assert_eq!(matched["assessment"]["question"], Value::Null);
    assert_eq!(
        matched["assessment"]["requirements"][0]["source_ids"],
        json!([id])
    );
    let context = matched["memory"]["context_id"].clone();
    assert!(context.is_string());
    let clarified = shell
        .invoke(
            "prepare_task_context",
            json!({"request": {
                "candidate_ids": [id], "task": "需要确认：联系人"
            }}),
        )
        .unwrap();
    assert_eq!(clarified["assessment"]["status"], json!("clarify"));
    assert!(clarified["assessment"]["question"]
        .as_str()
        .unwrap()
        .contains("联系人"));
    assert_eq!(clarified["memory"]["context_id"], Value::Null);
    assert!(shell
        .invoke(
            "draft_reply_with_memory",
            json!({"pasted": "synthetic", "contextId": context})
        )
        .is_err());
    let unknown = shell
        .invoke(
            "prepare_task_context",
            json!({"request": {
                "candidate_ids": [id], "task": "帮我确认安排"
            }}),
        )
        .unwrap();
    assert_eq!(unknown["assessment"]["status"], json!("unknown"));
    assert_eq!(unknown["memory"]["context_id"], Value::Null);
    assert_eq!(unknown["assessment"]["question"], Value::Null);
    assert!(shell
        .invoke(
            "prepare_task_context",
            json!({"request": {
                "candidate_ids": [id], "task": "需要确认：时间", "owner_ids": [id]
            }})
        )
        .is_err());
}

fn assert_jsonl_prose_absent(answer: &Value, text: &str) {
    let rendered = answer.to_string();
    for line in text.lines() {
        let row: Value = serde_json::from_str(line).expect("a fixture line");
        if let Some(prose) = row["text"].as_str() {
            assert!(
                !rendered.contains(prose),
                "operation metadata quoted a message: {answer}"
            );
        }
    }
}

#[test]
fn committed_import_queries_survive_restart_as_receipts_without_replaying_data() {
    let text = fixture("import/soul-import-v1/valid_basic.jsonl");
    let shell = Shell::on(scratch());
    let prepared = shell
        .prepare_import("soul-import-v1", &text)
        .expect("a valid preparation");
    let id = prepared["operation"]["operation_id"].clone();
    let recovery = shell.invoke("import_recovery_state", json!({})).unwrap();
    assert_eq!(recovery["held_operation_id"], id);
    assert_eq!(recovery["reserved_operations"], json!(1));
    assert_eq!(recovery["can_start_new_intent"], json!(false));
    let committed = shell
        .invoke(
            "confirm_import",
            json!({
                "operationId": id, "previewId": prepared["operation"]["preview_id"]
            }),
        )
        .expect("the exact preparation commits");
    assert_eq!(committed["operation"]["state"], json!("committed"));
    assert_eq!(
        committed["operation"]["receipt"]["events_written"],
        json!(5)
    );
    assert_eq!(committed["prepared_here"], json!(false));
    let namespaces = shell.invoke("list_import_namespaces", json!({})).unwrap();
    assert_eq!(namespaces.as_array().unwrap().len(), 1);
    assert_eq!(
        namespaces[0]["namespace_id"],
        prepared["operation"]["namespace_id"]
    );
    assert_eq!(namespaces[0]["state"], json!("active"));
    let listed = shell.invoke("recent_import_operations", json!({})).unwrap();
    assert_eq!(listed, json!([committed]));
    assert_jsonl_prose_absent(&listed, &text);
    let graph = shell.invoke("people_graph", json!({})).unwrap();

    // restart consumes and fully drops the old WebView/application/Session.
    let restarted = shell.restart();
    let found = restarted
        .invoke("import_operation", json!({ "operationId": id }))
        .unwrap();
    assert_eq!(found, committed);
    assert_eq!(restarted.invoke("people_graph", json!({})).unwrap(), graph);
    let recovery = restarted
        .invoke("import_recovery_state", json!({}))
        .unwrap();
    assert_eq!(recovery["held_operation_id"], Value::Null);
    assert_eq!(recovery["running_operations"], json!(0));
    assert_eq!(recovery["can_start_new_intent"], json!(true));
    assert_jsonl_prose_absent(&found, &text);
}

#[test]
fn discard_and_restart_do_not_restore_an_imports_body_or_confirmation() {
    const OTHER: &str = "0192f000-0000-7000-8000-0000000000f1";
    let text = fixture("import/soul-import-v1/valid_basic.jsonl");
    let shell = Shell::on(scratch());
    let first = shell.prepare_import("soul-import-v1", &text).unwrap();
    let first_id = first["operation"]["operation_id"].clone();
    assert!(shell
        .invoke("discard_import", json!({ "operationId": OTHER }))
        .is_err());
    let retained = shell
        .invoke("import_operation", json!({ "operationId": first_id }))
        .unwrap();
    assert_eq!(retained["prepared_here"], json!(true));
    let discarded = shell
        .invoke("discard_import", json!({ "operationId": first_id }))
        .unwrap();
    assert_eq!(discarded["operation"]["state"], json!("discarded"));
    assert_eq!(discarded["prepared_here"], json!(false));
    assert!(shell
        .invoke(
            "confirm_import",
            json!({
                "operationId": first_id, "previewId": first["operation"]["preview_id"]
            })
        )
        .is_err());
    let second = shell.prepare_import("soul-import-v1", &text).unwrap();
    let second_id = second["operation"]["operation_id"].clone();
    assert_ne!(second_id, first_id);
    let restarted = shell.restart();
    let interrupted = restarted
        .invoke("import_operation", json!({ "operationId": second_id }))
        .unwrap();
    assert_eq!(interrupted["operation"]["state"], json!("interrupted"));
    assert_eq!(interrupted["operation"]["receipt"], Value::Null);
    assert_eq!(interrupted["prepared_here"], json!(false));
    let recovery = restarted
        .invoke("import_recovery_state", json!({}))
        .unwrap();
    assert_eq!(recovery["active_worker"], json!(false));
    assert_eq!(recovery["reserved_operations"], json!(0));
    assert_eq!(recovery["running_operations"], json!(0));
    assert_eq!(recovery["held_operation_id"], Value::Null);
    assert_eq!(recovery["can_start_new_intent"], json!(true));
    assert!(restarted
        .invoke(
            "confirm_import",
            json!({
                "operationId": second_id, "previewId": second["operation"]["preview_id"]
            })
        )
        .is_err());
    assert_eq!(
        restarted.invoke("people_graph", json!({})).unwrap()["people"],
        json!([])
    );
    assert_jsonl_prose_absent(&interrupted, &text);
}

#[test]
fn selected_memory_crosses_the_ipc_with_complete_local_citations_and_one_use() {
    let shell = Shell::on(scratch());
    let memory = write_context_memory(&shell);
    let id = memory["memory_id"].clone();
    let selected = select_context_memory(&shell, &id);
    let context = selected["context_id"].clone();
    assert!(context.is_string());
    assert_eq!(selected["preview"]["outcome"], json!("context"));
    let row = &selected["preview"]["selected"][0];
    assert_eq!(row["memory_id"], id);
    assert_eq!(row["summary"], memory["summary"]);
    assert_eq!(row["citation"]["memory_id"], id);
    for field in ["title_blob_id", "summary_blob_id"] {
        assert!(row["citation"][field]
            .as_str()
            .is_some_and(|id| id.len() == 36));
    }
    assert_ne!(
        row["citation"]["title_blob_id"],
        row["citation"]["summary_blob_id"]
    );
    let plain = shell
        .invoke("draft_reply", json!({ "pasted": "合成的本地回复" }))
        .unwrap();
    let drafted = shell
        .invoke(
            "draft_reply_with_memory",
            json!({
                "pasted": "合成的本地回复", "contextId": context
            }),
        )
        .expect("contextId crosses the handler in WebView spelling");
    assert_eq!(drafted["draft"]["text"], plain["text"]);
    assert_eq!(drafted["draft"]["source"], json!("tone_template"));
    assert_eq!(drafted["context"], selected["preview"]);
    let consumed = shell
        .invoke(
            "draft_reply_with_memory",
            json!({
                "pasted": "不能重放", "contextId": context
            }),
        )
        .expect_err("one local use consumed this context");
    assert_eq!(consumed["reason_code"], json!("MEMORY_CONTEXT_CHANGED"));
    let clarified = shell
        .invoke(
            "prepare_memory_context",
            json!({ "request": {
                "candidate_ids": [id], "query": null, "memory_type": null, "time_specific": true
            }}),
        )
        .unwrap();
    assert_eq!(clarified["context_id"], Value::Null);
    assert_eq!(clarified["preview"]["outcome"], json!("clarify"));
    assert!(shell
        .invoke(
            "draft_reply_with_memory",
            json!({
                "pasted": "澄清不能发许可", "contextId": context
            })
        )
        .is_err());
    let held = select_context_memory(&shell, &id);
    let restarted = shell.restart();
    assert!(restarted
        .invoke(
            "draft_reply_with_memory",
            json!({
                "pasted": "重启不恢复用途", "contextId": held["context_id"]
            })
        )
        .is_err());
    assert_eq!(
        restarted
            .invoke("memory_detail", json!({ "memoryId": id }))
            .unwrap()["summary"],
        memory["summary"]
    );
}
