//! Assistance goal, local preparation, notification and work commands.
use super::*;

#[test]
fn local_preparation_commands_require_exact_item_preference_and_template_selection() {
    let shell = Shell::on(scratch());
    let detail = shell
        .invoke(
            "create_assistance_goal",
            json!({"request": {
                "title": "Synthetic local preparation", "summary": "Synthetic private goal",
                "deadline_at": null, "source_observation": null
            }}),
        )
        .unwrap();
    let item = &detail["item"]["item_id"];
    let revision = &detail["item"]["revision"];
    let off = shell
        .invoke("assistance_local_preparation", json!({"itemId": item}))
        .unwrap();
    assert_eq!(off["enabled"], false);
    assert_eq!(off["state"], "off");
    assert!(off["template_id"].is_null());
    assert!(off.get("body").is_none());
    let on = shell
        .invoke(
            "set_assistance_local_preparation",
            json!({"request": {
                "item_id": item, "expected_revision": revision,
                "expected_preference_revision": null, "enabled": true
            }}),
        )
        .unwrap();
    assert_eq!(on["enabled"], true);
    assert!(on["preference_revision"].is_string());
    assert!(on.get("body").is_none());
    assert!(shell
        .invoke(
            "set_assistance_local_preparation",
            json!({"request": {
                "item_id": item, "expected_revision": revision,
                "expected_preference_revision": null, "enabled": false
            }})
        )
        .is_err());
    assert!(shell
        .invoke(
            "preview_assistance_local_template",
            json!({"request": {
                "item_id": item, "expected_revision": revision,
                "expected_preference_revision": on["preference_revision"], "template_id": item
            }})
        )
        .is_err());
    let off = shell
        .invoke(
            "set_assistance_local_preparation",
            json!({"request": {
                "item_id": item, "expected_revision": revision,
                "expected_preference_revision": on["preference_revision"], "enabled": false
            }}),
        )
        .unwrap();
    assert_eq!(off["enabled"], false);
    assert_eq!(off["state"], "off");
    assert_eq!(off["item_revision"], *revision);
    assert_ne!(off["preference_revision"], on["preference_revision"]);
}

/// Produce a real template with the shipped owned work, then hand that same
/// Session to the registered IPC handlers. No template or response is seeded.
fn ready_local_template(endpoint: &MockLlm) -> (Shell, Value) {
    let directory = scratch();
    let mut session = Session::open(&directory);
    assert!(session.status().store_opened);
    session.set_user_endpoint(&endpoint.base_url()).unwrap();
    session.set_voice("register", "plain").unwrap();
    let item = session
        .create_assistance_goal(CreateAssistanceGoal {
            title: "Synthetic local preview goal".into(),
            summary: "SYNTHETIC_PRIVATE_GOAL_IS_NOT_AN_INBOUND_MESSAGE".into(),
            deadline_at: None,
            source_observation: None,
        })
        .unwrap()
        .item;
    let enabled = session
        .set_assistance_local_preparation(SetAssistanceLocalPreparation {
            item_id: item.item_id,
            expected_revision: item.revision,
            expected_preference_revision: None,
            enabled: true,
        })
        .unwrap();
    let work = session.begin_assistance_work().unwrap().unwrap();
    let completed = work.execute();
    session.complete_assistance_work(completed).unwrap();
    assert!(session.begin_assistance_work().unwrap().is_none());
    assert_eq!(endpoint.request_count(), 0);

    let shell = Shell::with_session(directory, session);
    let metadata = shell
        .invoke(
            "assistance_local_preparation",
            json!({"itemId": item.item_id}),
        )
        .expect("the registered handler reads the prepared template metadata");
    assert_eq!(metadata["state"], "ready");
    assert_eq!(metadata["enabled"], true);
    assert_eq!(metadata["item_id"], item.item_id.to_string());
    assert_eq!(metadata["item_revision"], item.revision.to_string());
    assert_eq!(
        metadata["preference_revision"],
        enabled.preference_revision.unwrap().to_string()
    );
    assert!(metadata["template_id"].is_string());
    assert!(metadata.get("body").is_none());
    assert!(metadata.get("summary").is_none());
    let request = json!({"request": {
        "item_id": metadata["item_id"],
        "expected_revision": metadata["item_revision"],
        "expected_preference_revision": metadata["preference_revision"],
        "template_id": metadata["template_id"]
    }});
    let preview = shell
        .invoke("preview_assistance_local_template", request.clone())
        .expect("the real async handler returns the selected local preview");
    for field in [
        "item_id",
        "item_revision",
        "preference_revision",
        "template_id",
    ] {
        assert_eq!(preview[field], metadata[field], "preview field {field}");
    }
    assert_eq!(preview["kind"], "opening_v1");
    assert!(preview["prepared_at"].is_i64());
    let body = preview["body"].as_str().expect("preview body is text");
    assert!(!body.trim().is_empty());
    assert!(body.contains(BODY_SLOT));
    assert!(!body.contains("SYNTHETIC_PRIVATE_GOAL_IS_NOT_AN_INBOUND_MESSAGE"));
    let after_preview = shell
        .invoke(
            "assistance_local_preparation",
            json!({"itemId": item.item_id}),
        )
        .unwrap();
    assert_eq!(after_preview, metadata, "preview does not change metadata");
    let detail = shell
        .invoke("assistance_item", json!({"itemId": item.item_id}))
        .unwrap();
    assert_eq!(detail["item"]["handling"], "open");
    assert_eq!(endpoint.request_count(), 0);
    (shell, request)
}

#[test]
fn local_preparation_preview_succeeds_then_opt_out_rejects_the_old_template() {
    let endpoint = MockLlm::start().unwrap();
    let (shell, request) = ready_local_template(&endpoint);
    let selected = &request["request"];
    let off = shell
        .invoke(
            "set_assistance_local_preparation",
            json!({"request": {
                "item_id": selected["item_id"],
                "expected_revision": selected["expected_revision"],
                "expected_preference_revision": selected["expected_preference_revision"],
                "enabled": false
            }}),
        )
        .unwrap();
    assert_eq!(off["state"], "off");
    assert_eq!(off["enabled"], false);
    assert!(off["template_id"].is_null());
    assert!(off.get("body").is_none());
    assert_ne!(
        off["preference_revision"],
        selected["expected_preference_revision"]
    );
    let refusal = shell
        .invoke("preview_assistance_local_template", request)
        .expect_err("opt-out revokes the previously successful preview");
    assert_eq!(
        refusal["reason_code"],
        "ASSISTANCE_LOCAL_PREPARATION_CHANGED"
    );
    assert!(refusal.get("body").is_none());
    assert_eq!(endpoint.request_count(), 0);
}

#[test]
fn local_preparation_preview_succeeds_then_voice_change_rejects_the_old_template() {
    let endpoint = MockLlm::start().unwrap();
    let (shell, request) = ready_local_template(&endpoint);
    shell
        .invoke(
            "set_voice",
            json!({"field": "register", "option": "formal"}),
        )
        .unwrap();
    let metadata = shell
        .invoke(
            "assistance_local_preparation",
            json!({"itemId": request["request"]["item_id"]}),
        )
        .unwrap();
    assert_eq!(metadata["enabled"], true);
    assert_eq!(metadata["state"], "pending");
    assert_eq!(
        metadata["item_revision"],
        request["request"]["expected_revision"]
    );
    assert_eq!(
        metadata["preference_revision"],
        request["request"]["expected_preference_revision"]
    );
    assert!(metadata["template_id"].is_null());
    assert!(metadata.get("body").is_none());
    let refusal = shell
        .invoke("preview_assistance_local_template", request)
        .expect_err("changed owner voice revokes the previously successful preview");
    assert_eq!(
        refusal["reason_code"],
        "ASSISTANCE_LOCAL_PREPARATION_CHANGED"
    );
    assert!(refusal.get("body").is_none());
    assert_eq!(endpoint.request_count(), 0);
}

#[test]
fn assistance_notification_commands_preserve_explicit_cas_and_metadata_boundaries() {
    let shell = Shell::on(scratch());
    let detail = shell
        .invoke(
            "create_assistance_goal",
            json!({"request": {
                "title": "Synthetic reminder", "summary": "Synthetic private context",
                "deadline_at": null, "source_observation": null
            }}),
        )
        .unwrap();
    let item = &detail["item"]["item_id"];
    let revision = &detail["item"]["revision"];
    let reminder = shell
        .invoke("assistance_reminder", json!({"itemId": item}))
        .unwrap();
    assert_eq!(reminder["state"], "off");
    assert!(reminder["schedule_revision"].is_null());
    assert!(reminder.get("summary").is_none());
    let scheduled = shell
        .invoke(
            "set_assistance_reminder",
            json!({"request": {
                "item_id": item, "expected_revision": revision,
                "expected_schedule_revision": null, "remind_at": "2099-01-01T12:00:00+08:00"
            }}),
        )
        .unwrap();
    assert_eq!(scheduled["state"], "scheduled");
    assert_eq!(scheduled["item_revision"], *revision);
    assert!(shell
        .invoke(
            "set_assistance_reminder",
            json!({"request": {
                "item_id": item, "expected_revision": revision,
                "expected_schedule_revision": null, "remind_at": null
            }})
        )
        .is_err());
    let feedback = shell
        .invoke("assistance_feedback", json!({"itemId": item}))
        .unwrap();
    assert_eq!(feedback["value"], "none");
    let helpful = shell
        .invoke(
            "set_assistance_feedback",
            json!({"request": {
                "item_id": item, "expected_revision": revision,
                "expected_feedback_revision": null, "value": "helpful"
            }}),
        )
        .unwrap();
    assert_eq!(helpful["value"], "helpful");
    assert_eq!(helpful["item_revision"], *revision);
    let preferences = shell
        .invoke("assistance_category_preferences", json!({}))
        .unwrap();
    assert_eq!(preferences["preferences"].as_array().unwrap().len(), 2);
    let muted = shell
        .invoke(
            "set_assistance_category_preference",
            json!({"request": {
                "category": "manual_goal", "expected_revision": null, "muted": true
            }}),
        )
        .unwrap();
    assert_eq!(muted["muted"], true);
    assert!(muted["revision"].is_string());
    assert_eq!(
        shell
            .invoke("assistance_reminder", json!({"itemId": item}))
            .unwrap()["state"],
        "suppressed"
    );
    assert!(shell
        .invoke(
            "retry_assistance_notification_withdrawal",
            json!({"request": {
                "attempt_id": item, "expected_withdrawal_id": null
            }})
        )
        .is_err());
    // configure does not start any runtime in handler tests.
    assert_eq!(
        shell
            .invoke("assistance_notification_runtime_status", json!({}))
            .unwrap()["state"],
        "not_started"
    );
    assert_eq!(
        shell
            .invoke("assistance_item", json!({"itemId": item}))
            .unwrap()["item"]["revision"],
        *revision
    );
}

#[test]
fn assistance_work_commands_use_the_registered_session_and_exact_request_shape() {
    let shell = Shell::on(scratch());
    let detail = shell
        .invoke(
            "create_assistance_goal",
            json!({"request": {
                "title": "Synthetic goal", "summary": "Synthetic local-only context",
                "deadline_at": null, "source_observation": null
            }}),
        )
        .unwrap();
    let status = shell.invoke("assistance_work_status", json!({})).unwrap();
    assert_eq!(status["runtime_state"], "not_started");
    assert_eq!(status["pending_items"], 1);
    let metadata = shell
        .invoke(
            "assistance_item_work",
            json!({"itemId": detail["item"]["item_id"]}),
        )
        .unwrap();
    assert_eq!(metadata["state"], "pending");
    assert_eq!(metadata["item_revision"], detail["item"]["revision"]);
    assert!(metadata.get("summary").is_none());
    // A pending item is not a failed attempt and cannot be retried from the UI.
    assert!(shell
        .invoke(
            "retry_assistance_work",
            json!({"request": {
                "item_id": detail["item"]["item_id"],
                "expected_revision": detail["item"]["revision"]
            }})
        )
        .is_err());
}

/// Uses configure's actual handler, so nested request fields, itemId conversion,
/// and the prepared context all pass through the same Session as the application.
#[test]
fn assistance_goal_navigation_edit_and_terminal_state_share_one_item_over_ipc() {
    let shell = Shell::on(scratch());
    let created = shell
        .invoke(
            "create_assistance_goal",
            json!({"request": {
                "title": "Synthetic confirmed goal",
                "summary": "Synthetic private goal description",
                "deadline_at": "2030-01-02T15:00:00+08:00",
                "source_observation": null
            }}),
        )
        .unwrap();
    let item_id = created["item"]["item_id"].as_str().unwrap().to_owned();
    let revision = created["item"]["revision"].as_str().unwrap().to_owned();
    let listed = shell.invoke("assistance_items", json!({})).unwrap();
    assert_eq!(listed["items"].as_array().unwrap().len(), 1);
    assert_eq!(listed["items"][0]["item_id"], item_id);
    assert!(!listed.to_string().contains("Synthetic confirmed goal"));
    assert!(!listed
        .to_string()
        .contains("Synthetic private goal description"));
    assert_eq!(
        shell
            .invoke("assistance_item", json!({"itemId": item_id}))
            .unwrap(),
        created
    );

    let prepared = shell
        .invoke(
            "prepare_assistance_context",
            json!({"request": {
                "item_id": item_id, "expected_revision": revision
            }}),
        )
        .unwrap();
    assert_eq!(prepared["kind"], "memory");
    assert_eq!(prepared["item_id"], item_id);
    let context_id = prepared["memory"]["context_id"].as_str().unwrap();
    let local = shell
        .invoke(
            "draft_reply_with_memory",
            json!({
                "pasted": "Synthetic explicit input", "contextId": context_id
            }),
        )
        .unwrap();
    assert_eq!(local["draft"]["delivery"], false);
    assert_eq!(local["draft"]["source"], "tone_template");

    let edited = shell
        .invoke(
            "edit_assistance_goal",
            json!({"request": {
                "item_id": item_id, "expected_revision": revision,
                "title": "Synthetic revised goal", "summary": "Synthetic changed description",
                "deadline_at": null
            }}),
        )
        .unwrap();
    assert_eq!(edited["item"]["item_id"], item_id);
    assert_ne!(edited["item"]["revision"], revision);
    assert!(edited["item"]["deadline_at"].is_null());
    assert!(shell
        .invoke(
            "act_assistance_item",
            json!({"request": {
                "item_id": item_id, "expected_revision": revision, "action": "cancel"
            }})
        )
        .is_err());
    let terminal = shell
        .invoke(
            "act_assistance_item",
            json!({"request": {
                "item_id": item_id, "expected_revision": edited["item"]["revision"],
                "action": "complete_self_reported"
            }}),
        )
        .unwrap();
    assert_eq!(terminal["item"]["handling"], "resolved_reported");
    assert!(shell
        .invoke(
            "prepare_assistance_context",
            json!({"request": {
                "item_id": item_id, "expected_revision": terminal["item"]["revision"]
            }})
        )
        .is_err());
    let restarted = shell.restart();
    let current = restarted
        .invoke("assistance_item", json!({"itemId": item_id}))
        .unwrap();
    assert_eq!(current["item"], terminal["item"]);
}

#[test]
fn assistance_commands_reject_missing_wire_arguments_on_the_real_handler() {
    let shell = Shell::on(scratch());
    for command in [
        "assistance_item",
        "create_assistance_goal",
        "edit_assistance_goal",
        "link_assistance_observation",
        "refresh_assistance_observation",
        "bind_assistance_goal_source",
        "act_assistance_item",
        "prepare_assistance_context",
    ] {
        assert!(shell.invoke(command, json!({})).is_err(), "{command}");
    }
    assert!(shell
        .invoke(
            "create_assistance_goal",
            json!({"request": {
                "title": "Synthetic", "summary": "Synthetic", "deadline_at": "tomorrow",
                "source_observation": null
            }})
        )
        .is_err());
    assert!(
        shell.invoke("assistance_items", json!({})).unwrap()["items"]
            .as_array()
            .unwrap()
            .is_empty()
    );
}
