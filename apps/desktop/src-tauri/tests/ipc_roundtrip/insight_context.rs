//! Endpoint choices, automatic insights, and insight context commands.
use super::*;

#[test]
fn memory_endpoint_choices_and_paste_exemption_survive_the_real_ipc_serializer() {
    const PASTE: &str = "周五的场地我已经订好了，你直接过来就行";
    let endpoint = MockLlm::start().unwrap();
    endpoint.set_reply(ENDPOINT_REPLY);
    let shell = Shell::on(scratch());
    let memory = write_context_memory(&shell);
    let id = memory["memory_id"].clone();
    let prose = memory["summary"].as_str().unwrap();
    shell
        .invoke("set_user_endpoint", json!({ "url": endpoint.base_url() }))
        .unwrap();
    for (index, allow_owner) in [false, true].into_iter().enumerate() {
        let context = select_context_memory(&shell, &id);
        let owners = if allow_owner { json!([id]) } else { json!([]) };
        let plan = shell
            .invoke(
                "prepare_draft_with_memory",
                json!({
                    "pasted": PASTE, "contextId": context["context_id"],
                    "ownerIds": owners, "includeOriginal": !allow_owner
                }),
            )
            .expect("the exact context and separate Owner choice prepare a request");
        let prepared = &plan["prepared"];
        assert_eq!(prepared["retained_memory_ids"], json!([id]));
        assert_eq!(prepared["endpoint_owner_ids"], owners);
        assert_eq!(
            plan["context"]["selected"][0]["citation"],
            context["preview"]["selected"][0]["citation"]
        );
        assert_eq!(
            prepared["body_preview"].as_str().unwrap().contains(prose),
            allow_owner
        );
        assert_eq!(
            prepared["plan"]["carries_exempted_original"],
            json!(!allow_owner)
        );
        assert_eq!(
            endpoint.request_count(),
            index,
            "preparing never dispatches"
        );
        let approval = json!({ "approval": {
            "preparation_id": prepared["plan"]["preparation_id"],
            "plan_hash": prepared["plan"]["plan_hash"]
        }});
        let drafted = shell
            .invoke("generate_draft", approval.clone())
            .expect("the approved loopback request finishes");
        assert_eq!(drafted["source"], json!("user_endpoint"));
        let sent = endpoint.requests();
        assert_eq!(sent.len(), index + 1);
        assert_eq!(
            sent[index].body.len() as u64,
            prepared["encoded_bytes"].as_u64().unwrap()
        );
        assert_eq!(sent[index].body.contains(prose), allow_owner);
        assert_eq!(sent[index].body.contains(PASTE), !allow_owner);
        assert!(shell.invoke("generate_draft", approval).is_err());
        assert_eq!(
            endpoint.request_count(),
            index + 1,
            "replay opens no second socket"
        );
    }
    let audit = shell.invoke("audit_chain", json!({})).unwrap();
    assert!(!audit.to_string().contains(prose));
    assert!(!audit.to_string().contains(PASTE));
}

#[test]
fn automatic_insights_ignore_correction_and_recompute_use_the_production_handler() {
    let endpoint = MockLlm::start().unwrap();
    let shell = Shell::on(scratch());
    shell
        .invoke("set_user_endpoint", json!({ "url": endpoint.base_url() }))
        .unwrap();
    let counts = shell
        .import(
            "soul-import-v1",
            &fixture("import/soul-import-v1/valid_basic.jsonl"),
        )
        .unwrap();
    let first = shell.invoke("local_insights", json!({})).unwrap();
    assert_eq!(first.as_array().unwrap().len(), 1);
    let bundle = first[0].clone();
    assert_eq!(bundle["validity"], json!("active"));
    assert_eq!(bundle["ignored"], json!(false));
    assert_eq!(bundle["counts"], counts);
    let summaries = bundle["summaries"].as_array().unwrap();
    assert!(!summaries.is_empty());
    for summary in summaries {
        assert_eq!(summary["source"], json!("counts"));
        assert!(summary["points"]
            .as_array()
            .unwrap()
            .iter()
            .all(|point| !point["evidence_ids"].as_array().unwrap().is_empty()));
    }
    let id = bundle["bundle_id"].clone();
    let ignored = shell
        .invoke("ignore_local_insight", json!({ "bundleId": id }))
        .unwrap();
    assert_eq!(ignored["ignored"], json!(true));
    assert_eq!(ignored["validity"], json!("active"));
    assert_eq!(ignored["summaries"], json!([]));
    let graph = shell.invoke("people_graph", json!({})).unwrap();
    let relationship = graph["ties"][0]["relationship_id"].clone();
    let corrected = shell
        .invoke(
            "correct_tie",
            json!({ "relationshipId": relationship, "band": "strong" }),
        )
        .unwrap();
    let tie = corrected["ties"]
        .as_array()
        .unwrap()
        .iter()
        .find(|row| row["relationship_id"] == relationship)
        .unwrap();
    assert_eq!(tie["locked_by_user"], json!(true));
    assert_eq!(tie["user_band"], json!("strong"));
    let invalid = shell.invoke("local_insights", json!({})).unwrap();
    assert_eq!(invalid[0]["validity"], json!("invalidated"));
    assert_eq!(invalid[0]["ignored"], json!(true));
    assert_eq!(invalid[0]["counts"], counts);
    let fresh = shell
        .invoke("recompute_local_insight", json!({ "bundleId": id }))
        .unwrap();
    assert_ne!(fresh["bundle_id"], id);
    assert_eq!(fresh["operation_id"], bundle["operation_id"]);
    assert_eq!(fresh["validity"], json!("active"));
    assert_eq!(fresh["ignored"], json!(false));
    assert!(!fresh["summaries"].as_array().unwrap().is_empty());
    shell
        .invoke("release_tie", json!({ "relationshipId": relationship }))
        .unwrap();
    let restarted = shell.restart();
    let after = restarted.invoke("local_insights", json!({})).unwrap();
    let old = after
        .as_array()
        .unwrap()
        .iter()
        .find(|row| row["bundle_id"] == id)
        .unwrap();
    let recomputed = after
        .as_array()
        .unwrap()
        .iter()
        .find(|row| row["bundle_id"] == fresh["bundle_id"])
        .unwrap();
    assert_eq!(old["ignored"], json!(true));
    assert_eq!(recomputed["validity"], json!("invalidated"));
    assert_eq!(recomputed["summaries"], json!([]));
    assert_eq!(
        endpoint.request_count(),
        0,
        "automatic A2 never calls even a configured endpoint"
    );
}

#[test]
fn new_command_arguments_use_camel_case_outside_and_contract_fields_inside_requests() {
    const ID: &str = "0192f000-0000-7000-8000-0000000000f1";
    let endpoint = MockLlm::start().unwrap();
    let shell = Shell::on(scratch());
    shell
        .invoke("set_user_endpoint", json!({ "url": endpoint.base_url() }))
        .unwrap();
    let text = fixture("import/soul-import-v1/valid_basic.jsonl");
    let memory = write_context_memory(&shell);
    let memory_id = memory["memory_id"].clone();
    let selected = select_context_memory(&shell, &memory_id);
    let context_id = selected["context_id"].clone();
    assert!(context_id.is_string());
    let invalid = [
        ("prepare_import", json!({})),
        (
            "prepare_import",
            json!({ "request": { "text": text, "source": "soul-import-v1", "namespaceId": null, "legacy_choice": "reject" }}),
        ),
        (
            "confirm_import",
            json!({ "operation_id": ID, "preview_id": ID }),
        ),
        ("import_operation", json!({})),
        ("discard_import", json!({ "operationId": 7 })),
        (
            "prepare_memory_context",
            json!({ "request": { "candidateIds": [memory_id], "query": null, "memory_type": null, "time_specific": false }}),
        ),
        (
            "prepare_memory_context",
            json!({ "request": { "candidate_ids": ["not-a-uuid"], "query": null, "memory_type": null, "time_specific": false }}),
        ),
        (
            "prepare_memory_context",
            json!({ "request": { "candidate_ids": [memory_id], "query": null, "memory_type": "preference", "time_specific": false, "unexpected": true }}),
        ),
        (
            "draft_reply_with_memory",
            json!({ "pasted": "synthetic", "context_id": context_id }),
        ),
        (
            "prepare_draft_with_memory",
            json!({ "pasted": "synthetic", "contextId": context_id, "owner_ids": [memory_id], "includeOriginal": false }),
        ),
        (
            "prepare_draft_with_memory",
            json!({ "pasted": "synthetic", "contextId": context_id, "ownerIds": ["not-a-uuid"], "includeOriginal": false }),
        ),
        (
            "prepare_draft_with_memory",
            json!({ "pasted": "synthetic", "contextId": context_id, "ownerIds": [], "includeOriginal": "false" }),
        ),
        ("ignore_local_insight", json!({ "bundle_id": ID })),
        ("recompute_local_insight", json!({ "bundleId": 7 })),
    ];
    for (command, body) in invalid {
        // Tauri deserialization errors need not have SessionRefusal's shape.
        assert!(
            shell.invoke(command, body).is_err(),
            "{command} accepted a malformed wire argument"
        );
    }
    assert_eq!(
        shell.invoke("recent_import_operations", json!({})).unwrap(),
        json!([])
    );
    assert_eq!(
        shell.invoke("local_insights", json!({})).unwrap(),
        json!([])
    );
    // These exact candidates/context would have worked: argument rejection did
    // not consume them, and did not dispatch the configured endpoint.
    let valid = shell
        .invoke(
            "prepare_draft_with_memory",
            json!({
                "pasted": "synthetic", "contextId": context_id,
                "ownerIds": [memory_id], "includeOriginal": false
            }),
        )
        .expect("correct casing and UUID types preserve the valid context");
    assert_eq!(valid["prepared"]["retained_memory_ids"], json!([memory_id]));
    assert_eq!(valid["prepared"]["endpoint_owner_ids"], json!([memory_id]));
    assert_eq!(endpoint.request_count(), 0);
    shell
        .invoke("discard_draft", json!({}))
        .expect("discard the positive preparation without dispatch");
    let valid_import = shell
        .prepare_import("soul-import-v1", &text)
        .expect("the same valid text prepares with namespace_id spelled correctly");
    assert_eq!(valid_import["operation"]["state"], json!("reserved"));
    shell
        .invoke(
            "discard_import",
            json!({ "operationId": valid_import["operation"]["operation_id"] }),
        )
        .unwrap();
    assert_eq!(endpoint.request_count(), 0);
}

#[test]
fn foreign_origins_cannot_prepare_imports_consume_contexts_or_ignore_insights() {
    const FOREIGN: &str = "https://example.invalid/page";
    let shell = Shell::on(scratch());
    let text = fixture("import/soul-import-v1/valid_basic.jsonl");
    let refusal = shell.invoke_from("prepare_import", json!({ "request": {
        "text": text, "source": "soul-import-v1", "namespace_id": null, "legacy_choice": "reject"
    }}), Some(FOREIGN)).expect_err("a foreign origin cannot reserve an import");
    assert!(refusal.to_string().contains("not allowed"));
    assert_eq!(
        shell.invoke("recent_import_operations", json!({})).unwrap(),
        json!([])
    );
    let memory = write_context_memory(&shell);
    let selected = select_context_memory(&shell, &memory["memory_id"]);
    let body = json!({ "pasted": "合成输入", "contextId": selected["context_id"] });
    let refusal = shell
        .invoke_from("draft_reply_with_memory", body.clone(), Some(FOREIGN))
        .expect_err("a foreign origin cannot spend the context");
    assert!(refusal.to_string().contains("not allowed"));
    shell
        .invoke("draft_reply_with_memory", body)
        .expect("the rejected origin did not consume the context");
    shell.import("soul-import-v1", &text).unwrap();
    let bundles = shell.invoke("local_insights", json!({})).unwrap();
    let id = bundles[0]["bundle_id"].clone();
    let refusal = shell
        .invoke_from(
            "ignore_local_insight",
            json!({ "bundleId": id }),
            Some(FOREIGN),
        )
        .expect_err("a foreign origin cannot hide feedback");
    assert!(refusal.to_string().contains("not allowed"));
    assert_eq!(
        shell.invoke("local_insights", json!({})).unwrap()[0]["ignored"],
        json!(false)
    );
}

/// Exercises the production configure/handler wire when native prerequisites
/// are present. Static command inventory checks do not execute this test.
#[test]
fn insight_context_commands_bind_exact_ids_and_explicit_counts_on_the_real_handler() {
    let shell = Shell::on(scratch());
    let endpoint = MockLlm::start().unwrap();
    endpoint.set_reply("收到，我们稍后再聊。");
    shell
        .invoke("set_user_endpoint", json!({"url": endpoint.base_url()}))
        .unwrap();
    shell
        .import(
            "soul-import-v1",
            &fixture("import/soul-import-v1/valid_basic.jsonl"),
        )
        .unwrap();
    let bundles = shell.invoke("local_insights", json!({})).unwrap();
    let bundle = &bundles[0];
    let request = json!({"bundle_id": bundle["bundle_id"], "contact_id": bundle["summaries"][0]["contact_id"]});
    for invalid in [
        json!({"request": {"bundleId": bundle["bundle_id"], "contact_id": bundle["summaries"][0]["contact_id"]}}),
        json!({"request": {"bundle_id": bundle["bundle_id"], "contact_id": bundle["summaries"][0]["contact_id"], "text": "untrusted prose"}}),
    ] {
        assert!(shell.invoke("prepare_insight_context", invalid).is_err());
    }
    let selected = shell
        .invoke("prepare_insight_context", json!({"request": request}))
        .unwrap();
    assert!(selected["context_id"].is_string());
    assert_eq!(selected["reference"]["bundle_id"], bundle["bundle_id"]);
    assert_eq!(selected["reference"]["summary"]["source"], "counts");
    assert!(!selected["reference"]["sources"]
        .as_array()
        .unwrap()
        .is_empty());
    let context_id = selected["context_id"].clone();
    // Malformed outer casing must not consume this known-good context.
    assert!(shell
        .invoke(
            "local_draft_with_insight",
            json!({"pasted": "synthetic", "context_id": context_id})
        )
        .is_err());
    assert!(shell.invoke("prepare_draft_with_insight", json!({"pasted": "synthetic", "contextId": context_id, "include_counts": false, "includeOriginal": false})).is_err());
    let local = shell
        .invoke(
            "local_draft_with_insight",
            json!({"pasted": "synthetic", "contextId": context_id}),
        )
        .unwrap();
    assert_eq!(local["draft"]["source"], "tone_template");
    assert_eq!(local["draft"]["delivery"], false);
    assert_eq!(local["reference"], selected["reference"]);
    assert!(shell
        .invoke(
            "local_draft_with_insight",
            json!({"pasted": "synthetic", "contextId": context_id})
        )
        .is_err());
    assert_eq!(endpoint.request_count(), 0);
    for include_counts in [false, true] {
        let selected = shell
            .invoke("prepare_insight_context", json!({"request": request}))
            .unwrap();
        let context_id = selected["context_id"].clone();
        let body = json!({"pasted": "PASTE_SYNTHETIC_934", "contextId": context_id, "includeCounts": include_counts, "includeOriginal": false});
        let denied = shell
            .invoke_from(
                "prepare_draft_with_insight",
                body.clone(),
                Some("https://example.invalid/page"),
            )
            .unwrap_err();
        assert!(denied.to_string().contains("not allowed"));
        let plan = shell.invoke("prepare_draft_with_insight", body).unwrap();
        assert_eq!(plan["prepared"]["includes_counts"], include_counts);
        assert_eq!(plan["reference"], selected["reference"]);
        assert!(!plan["prepared"]["body_preview"]
            .as_str()
            .unwrap()
            .contains("PASTE_SYNTHETIC_934"));
        let approval = json!({"preparation_id": plan["prepared"]["plan"]["preparation_id"], "plan_hash": plan["prepared"]["plan"]["plan_hash"]});
        let draft = shell
            .invoke("generate_draft", json!({"approval": approval}))
            .unwrap();
        assert_eq!(draft["source"], "user_endpoint");
        assert_eq!(draft["delivery"], false);
        let recorded = endpoint.requests().pop().unwrap();
        assert_eq!(
            recorded.body.len(),
            plan["prepared"]["encoded_bytes"].as_u64().unwrap() as usize
        );
        assert_eq!(recorded.body.contains("本机统计"), include_counts);
        assert!(!recorded
            .body
            .contains(bundle["bundle_id"].as_str().unwrap()));
    }
    assert_eq!(endpoint.request_count(), 2);
}

#[test]
fn local_evidence_commands_use_exact_nested_anchors_without_opening_a_model_path() {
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
    let graph = shell.invoke("people_graph", json!({})).unwrap();
    let tie = &graph["ties"][0];
    let peer = if tie["from_contact_id"] == graph["self_contact_id"] {
        &tie["to_contact_id"]
    } else {
        &tie["from_contact_id"]
    };
    let request = json!({"contact_id":peer,"relationship_id":tie["relationship_id"],"evidence_id":tie["evidence"][0]["evidence_id"]});
    let audit_before = shell.invoke("audit_chain", json!({})).unwrap();
    assert!(shell.invoke("evidence_sources", json!({"request":{"contactId":peer,"relationship_id":tie["relationship_id"],"evidence_id":tie["evidence"][0]["evidence_id"]}})).is_err());
    let sources = shell
        .invoke("evidence_sources", json!({"request":request}))
        .unwrap();
    assert_eq!(sources["contact_id"], *peer);
    assert_eq!(sources["relationship_id"], tie["relationship_id"]);
    assert!(sources.get("body").is_none());
    let event = sources["events"]
        .as_array()
        .unwrap()
        .iter()
        .find(|event| event["availability"] == "available")
        .expect("the valid fixture has a viewable indexed source");
    let mut raw_request = request.clone();
    raw_request["event_id"] = event["event_id"].clone();
    let mut bad = raw_request.clone();
    bad["blob_id"] = json!("0192f000-0000-7000-8000-0000000000f1");
    assert!(shell
        .invoke("read_evidence_event", json!({"request":bad}))
        .is_err());
    let foreign = shell
        .invoke_from(
            "read_evidence_event",
            json!({"request":raw_request}),
            Some("https://example.invalid/page"),
        )
        .unwrap_err();
    assert!(foreign.to_string().contains("not allowed"));
    let body = shell
        .invoke("read_evidence_event", json!({"request":raw_request}))
        .unwrap();
    for key in ["contact_id", "relationship_id", "evidence_id", "event_id"] {
        assert_eq!(body[key], raw_request[key]);
    }
    assert_eq!(body["namespace_id"], event["namespace_id"]);
    assert!(!body["body"].as_str().unwrap().is_empty());
    assert_eq!(
        shell.invoke("audit_chain", json!({})).unwrap(),
        audit_before
    );
    assert_eq!(endpoint.request_count(), 0);
}
