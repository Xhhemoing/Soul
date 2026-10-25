use super::*;
use soul_testkit::MockLlm;

fn mock_configuration(endpoint: &MockLlm) -> impl FnMut(&mut Session) -> Result<(), Failure> + '_ {
    |session| {
        session
            .configure_user_endpoint(EndpointConfiguration {
                url: endpoint.base_url(),
                model: "mock".to_owned(),
                timeout_secs: 2,
                key_update: EndpointKeyUpdate::Clear,
            })
            .map(|_| ())
            .map_err(|_| Failure {
                code: "ENDPOINT_SETUP_FAILED",
                unknown: false,
            })
    }
}
fn records(bytes: &[u8]) -> Vec<Value> {
    String::from_utf8(bytes.to_vec())
        .unwrap()
        .lines()
        .map(|line| serde_json::from_str(line).unwrap())
        .collect()
}

#[test]
fn manifest_keeps_all_sixteen_case_condition_pairs() {
    let value = manifest("gpt-6.1-sol", "http://127.0.0.1:12345");
    assert_eq!(value["endpoint_origin"], "http://127.0.0.1:12345");
    let slots = value["slots"].as_array().unwrap();
    assert_eq!(slots.len(), 16);
    for id in [
        "question_gate",
        "question_time",
        "invitation_meal",
        "invitation_walk",
        "smalltalk_weather",
        "smalltalk_arrival",
        "decline_help",
        "defer_weekend",
    ] {
        for condition in ["C1", "C2"] {
            assert_eq!(
                slots
                    .iter()
                    .filter(|slot| slot["case_id"] == id && slot["condition"] == condition)
                    .count(),
                1
            );
        }
    }
}

#[test]
fn one_attempt_uses_held_preview_once_and_cleans_the_scratch() {
    let endpoint = MockLlm::start().unwrap();
    endpoint.set_reply(cases::MOCK_REPLY);
    let case = cases::fixed_cases().remove(0);
    for condition in CONDITIONS {
        let before = endpoint.request_count();
        let mut preview = String::new();
        let outcome = attempt(
            &case.input,
            condition,
            &mut mock_configuration(&endpoint),
            &mut |plan, selected| {
                preview = plan.body_preview.clone();
                if condition == Condition::C2 {
                    let selected = selected.unwrap();
                    assert_eq!(selected.message_count, 4);
                    assert_eq!(selected.target_event_id, selected.messages[3].event_id);
                    assert_eq!(
                        selected
                            .messages
                            .iter()
                            .map(|m| m.body.as_str())
                            .collect::<Vec<_>>(),
                        [
                            "集合地点改到北门。",
                            "我记下了。",
                            "南门不再作为集合地点。",
                            "现在应该在哪个门集合？"
                        ]
                    );
                    assert_eq!(
                        selected
                            .messages
                            .iter()
                            .map(|m| m.direction)
                            .collect::<Vec<_>>(),
                        [
                            soul_graph::interaction::Direction::Outgoing,
                            soul_graph::interaction::Direction::Incoming,
                            soul_graph::interaction::Direction::Outgoing,
                            soul_graph::interaction::Direction::Incoming
                        ]
                    );
                } else {
                    assert!(selected.is_none());
                }
                Ok(())
            },
        );
        assert!(outcome.result.is_ok(), "{:?}", outcome.result.err());
        assert_eq!(endpoint.request_count(), before + 1);
        let requests = endpoint.requests();
        let wire: Value = serde_json::from_str(&requests.last().unwrap().body).unwrap();
        assert_eq!(wire["messages"][1]["content"], preview);
        assert!(outcome.endpoint_cleared && outcome.scratch_removed);
    }
}

#[test]
fn recursive_secret_scan_checks_decoded_strings_and_object_keys() {
    let key = "synthetic-key/+123";
    for event in [
        json!({"nested":[{"reply":format!("echo {key}")}]}),
        json!({key:"value"}),
    ] {
        let mut output = Vec::new();
        assert!(!safe_emit(&mut output, event, key).unwrap());
        assert!(!String::from_utf8(output.clone()).unwrap().contains(key));
    }
    let mut output = Vec::new();
    assert!(safe_emit(&mut output, json!({"reply":"safe synthetic reply"}), key).unwrap());
    assert_eq!(records(&output)[0]["reply"], "safe synthetic reply");
}

#[test]
fn suppression_never_reintroduces_a_short_credential_in_its_own_marker() {
    let mut output = Vec::new();
    assert!(!safe_emit(&mut output, json!({"reply":"echo"}), "echo").unwrap());
    assert!(!String::from_utf8(output).unwrap().contains("echo"));
    let mut output = Vec::new();
    assert!(!safe_emit(
        &mut output,
        json!({"reply":"observation_suppressed"}),
        "observation"
    )
    .unwrap());
    assert!(!String::from_utf8(output).unwrap().contains("observation"));
}

#[test]
fn exhausted_budget_retains_manifest_and_all_not_started_slots() {
    let mut output = Vec::new();
    run_batch(
        &mut output,
        "mock",
        "http://127.0.0.1:12345",
        "synthetic-key",
        Duration::ZERO,
        &mut |_| panic!("budget exhausted: no Session configuration allowed"),
    )
    .unwrap();
    let events = records(&output);
    assert_eq!(events[0]["slots"].as_array().unwrap().len(), 16);
    assert_eq!(
        events
            .iter()
            .filter(|e| e["outcome"] == "not_started")
            .count(),
        16
    );
    assert_eq!(events.iter().filter(|e| e["type"] == "started").count(), 0);
}

fn normalized_wire(body: &str) -> Value {
    let mut value: Value = serde_json::from_str(body).unwrap();
    let material = value["messages"][1]["content"].as_str().unwrap();
    let nonce = material
        .lines()
        .next()
        .unwrap()
        .strip_prefix("<<<CURRENT_OWNER_")
        .unwrap()
        .strip_suffix(">>>")
        .unwrap();
    value["messages"][1]["content"] = json!(material.replace(nonce, "BOUNDARY"));
    value
}

#[test]
fn preset_intent_and_target_reach_the_real_wire_with_reference_and_future_isolated() {
    let endpoint = MockLlm::start().unwrap();
    endpoint.set_reply(cases::MOCK_REPLY);
    let mut original = cases::fixed_cases().remove(2); // fixed accept, unlike C1 default
    original.reference = "reference-only-secret-sentinel";
    original.future = "future-only-secret-sentinel";
    let mut changed = original.clone();
    changed.reference = "changed-reference-only-sentinel";
    changed.future = "changed-future-only-sentinel";
    for condition in CONDITIONS {
        for case in [&original, &changed] {
            let observed = attempt(
                &case.input,
                condition,
                &mut mock_configuration(&endpoint),
                &mut |_, _| Ok(()),
            );
            assert!(observed.result.is_ok());
        }
        let requests = endpoint.requests();
        let first = normalized_wire(&requests[requests.len() - 2].body);
        let last = normalized_wire(&requests[requests.len() - 1].body);
        assert_eq!(
            first, last,
            "references/future cannot influence production wire"
        );
        let material = first["messages"][1]["content"].as_str().unwrap();
        let (current, history) = material
            .split_once("<<<QUOTED_HISTORY_BOUNDARY>>>")
            .unwrap();
        assert!(history.contains("周六中午一起吃饭吗？"));
        assert!(!current.contains("周六中午一起吃饭吗？"));
        if condition == Condition::C1 {
            assert!(current.contains("kind: answer_only"));
            assert!(!history.contains("我周六中午没有其他安排。"));
        } else {
            assert!(current.contains("kind: accept"));
            assert!(current.contains("愿意参加这次午饭，地点待确认。"));
            assert!(history.contains("我周六中午没有其他安排。"));
        }
        for forbidden in [
            original.reference,
            original.future,
            changed.reference,
            changed.future,
        ] {
            assert!(!material.contains(forbidden));
        }
    }
}

#[test]
fn stored_synthetic_name_and_account_are_redacted_even_with_original_permission() {
    use soul_schema::common::SealedSubject;
    use soul_schema::contact::ContactClass;
    use soul_store_api::types::SealRequest;
    use soul_store_api::{BlobStore, GraphStore};
    let endpoint = MockLlm::start().unwrap();
    endpoint.set_reply(cases::MOCK_REPLY);
    let mut input = cases::fixed_cases().remove(0).input;
    input.target = "SyntheticPeerName 的账号是13800138000，现在应该在哪个门集合？";
    for condition in CONDITIONS {
        let outcome = attempt(
            &input,
            condition,
            &mut |session| {
                let shared = session.store().unwrap();
                let mut store = shared.lock().unwrap();
                let mut peer = store
                    .list_contacts()
                    .unwrap()
                    .into_iter()
                    .find(|contact| contact.contact_class == ContactClass::ThirdParty)
                    .unwrap();
                peer.display_label_ref = Some(
                    store
                        .seal(SealRequest::new(
                            uuid::Uuid::now_v7(),
                            peer.contact_id,
                            "display_label_ref",
                            SealedSubject::ThirdParty,
                            b"SyntheticPeerName".to_vec(),
                        ))
                        .unwrap(),
                );
                store.put_contact(peer).unwrap();
                drop(store);
                mock_configuration(&endpoint)(session)
            },
            &mut |_, _| Ok(()),
        );
        assert!(outcome.result.is_ok());
        let requests = endpoint.requests();
        let wire = &requests.last().unwrap().body;
        assert!(!wire.contains("SyntheticPeerName"));
        assert!(!wire.contains("13800138000"));
        let value: Value = serde_json::from_str(wire).unwrap();
        assert!(value["messages"][1]["content"]
            .as_str()
            .unwrap()
            .contains("现在应该在哪个门集合？"));
    }
}

#[test]
fn empty_response_preserves_actual_template_source_and_refusal_is_separate() {
    let endpoint = MockLlm::start().unwrap();
    endpoint.set_reply("");
    let input = cases::fixed_cases().remove(0).input;
    let outcome = attempt(
        &input,
        Condition::C1,
        &mut mock_configuration(&endpoint),
        &mut |_, _| Ok(()),
    );
    let event = result_event(outcome.result);
    assert_eq!(event["outcome"], "generated");
    assert_eq!(event["actual_source"], "template");
    assert_eq!(event["reason_code"], "REPLY_EMPTY");
    let elsewhere = MockLlm::start().unwrap();
    endpoint.set_redirect(elsewhere.chat_completions_url());
    let outcome = attempt(
        &input,
        Condition::C2,
        &mut mock_configuration(&endpoint),
        &mut |_, _| Ok(()),
    );
    let event = result_event(outcome.result);
    assert_eq!(event["outcome"], "not_generated");
    assert_eq!(event["actual_source"], "none");
    assert_eq!(event["reason_code"], "E1_CROSS_ORIGIN_REDIRECT");
    assert_eq!(elsewhere.request_count(), 0);
}

#[test]
fn failed_preview_observation_cannot_dispatch() {
    let endpoint = MockLlm::start().unwrap();
    let input = cases::fixed_cases().remove(0).input;
    let outcome = attempt(
        &input,
        Condition::C1,
        &mut mock_configuration(&endpoint),
        &mut |_, _| Err(io::Error::other("synthetic output failure")),
    );
    assert_eq!(outcome.result.unwrap_err().code, "OBSERVATION_FAILED");
    assert_eq!(endpoint.request_count(), 0);
    assert!(outcome.endpoint_cleared && outcome.scratch_removed);
}

#[test]
fn unknown_terminal_stops_later_slots_without_shrinking_the_manifest() {
    let mut output = Vec::new();
    let mut invoked = 0;
    run_batch_using(
        &mut output,
        "mock",
        "http://127.0.0.1:12345",
        "synthetic-key",
        Duration::from_secs(60),
        &mut |_, _, _| {
            invoked += 1;
            Attempt {
                result: Err(Failure::generation(SessionRefusal {
                    reason_code: "ROUTINE".to_owned(),
                    explanation: "raw synthetic payload must never appear".to_owned(),
                })),
                endpoint_cleared: true,
                scratch_removed: true,
            }
        },
    )
    .unwrap();
    assert_eq!(invoked, 1);
    let events = records(&output);
    assert_eq!(
        events.iter().filter(|e| e["outcome"] == "unknown").count(),
        1
    );
    assert_eq!(
        events
            .iter()
            .filter(|e| e["outcome"] == "not_started")
            .count(),
        15
    );
    assert_eq!(events.last().unwrap()["planned"], 16);
    assert!(!String::from_utf8(output)
        .unwrap()
        .contains("raw synthetic payload"));
}

#[test]
fn cleanup_failure_preserves_generation_and_retains_remaining_slots() {
    let endpoint = MockLlm::start().unwrap();
    endpoint.set_reply(cases::MOCK_REPLY);
    let mut output = Vec::new();
    run_batch_using(
        &mut output,
        "mock",
        &endpoint.base_url(),
        "synthetic-key",
        Duration::from_secs(60),
        &mut |input, condition, observer| {
            let mut outcome = attempt(
                input,
                condition,
                &mut mock_configuration(&endpoint),
                observer,
            );
            // Inject a cleanup report failure at the accounting boundary. Actual
            // Session cleanup has already run; no temp key or directory is leaked.
            outcome.scratch_removed = false;
            outcome
        },
    )
    .unwrap();
    let events = records(&output);
    let generated = events.iter().find(|e| e["outcome"] == "generated").unwrap();
    assert_eq!(generated["actual_source"], "endpoint");
    assert_eq!(generated["text"], cases::MOCK_REPLY);
    assert!(events
        .iter()
        .any(|e| e["type"] == "cleanup" && e["scratch_removed"] == false));
    assert_eq!(
        events
            .iter()
            .filter(|e| e["outcome"] == "not_started")
            .count(),
        15
    );
    assert_eq!(events.last().unwrap()["planned"], 16);
}

#[test]
fn credential_echo_keeps_source_but_suppresses_text_and_stops_further_requests() {
    let endpoint = MockLlm::start().unwrap();
    endpoint.set_reply("echo synthetic-secret/+123");
    let mut output = Vec::new();
    run_batch(
        &mut output,
        "mock",
        &endpoint.base_url(),
        "synthetic-secret/+123",
        Duration::from_secs(60),
        &mut mock_configuration(&endpoint),
    )
    .unwrap();
    assert_eq!(endpoint.request_count(), 1);
    let events = records(&output);
    let generated = events.iter().find(|e| e["outcome"] == "generated").unwrap();
    assert_eq!(generated["actual_source"], "endpoint");
    assert_eq!(generated["observation_suppressed"], true);
    assert_eq!(
        events
            .iter()
            .filter(|e| e["outcome"] == "not_started")
            .count(),
        15
    );
    assert!(!String::from_utf8(output)
        .unwrap()
        .contains("synthetic-secret/+123"));
}

#[test]
fn only_exact_opt_in_and_allowlisted_environment_model_are_accepted() {
    assert!(selected_model(&[], Some("gpt-6.1-sol".to_owned())).is_err());
    assert!(selected_model(
        &[
            "--run-synthetic-endpoint".to_owned(),
            "--endpoint=http://127.0.0.1".to_owned()
        ],
        Some("gpt-6.1-sol".to_owned())
    )
    .is_err());
    assert!(selected_model(
        &["--run-synthetic-endpoint".to_owned()],
        Some("other-model".to_owned())
    )
    .is_err());
    for model in ["gpt-6.1-sol", "gpt-6-luna"] {
        assert_eq!(
            selected_model(
                &["--run-synthetic-endpoint".to_owned()],
                Some(model.to_owned())
            )
            .unwrap(),
            model
        );
    }
}

#[test]
fn runtime_endpoint_rejects_missing_wrong_host_scheme_port_and_malformed_inputs() {
    use soul_policy::net_guard::Origin;
    assert!(selected_endpoint(None).is_err());
    for input in [
        "not-a-url",
        "https://",
        "https://127.0.0.1",
        "http://127.0.0.1:80",
        "ftp://127.0.0.1",
    ] {
        assert!(selected_endpoint(Some(input.to_owned())).is_err());
    }
    // Component-based synthetic fixtures exercise production Origin itself;
    // the executable still only receives an endpoint at runtime.
    for origin in [
        Origin::new("https", "other.invalid", 443),
        Origin::new("https", "api.xhh.cloudns.be.attacker.invalid", 443),
        Origin::new("http", "api.xhh.cloudns.be", 443),
        Origin::new("https", "api.xhh.cloudns.be", 444),
    ] {
        assert!(selected_endpoint(Some(origin.to_string())).is_err());
    }
    let allowed = Origin::new("https", "api.xhh.cloudns.be", 443).to_string();
    assert_eq!(selected_endpoint(Some(allowed.clone())).unwrap(), allowed);
}

#[test]
fn supplied_v1_path_is_normalized_like_production_endpoint_configuration() {
    use soul_policy::net_guard::Origin;
    let allowed = Origin::new("https", "api.xhh.cloudns.be", 443).to_string();
    let supplied = format!("{allowed}/v1");
    assert_eq!(
        selected_endpoint(Some(supplied.clone())).unwrap(),
        Origin::parse(&supplied).unwrap().to_string()
    );
    let directory = tempfile::tempdir().unwrap();
    let mut session = Session::open(directory.path());
    let snapshot = session
        .configure_user_endpoint(EndpointConfiguration {
            url: supplied,
            model: "gpt-6.1-sol".to_owned(),
            timeout_secs: 1,
            key_update: EndpointKeyUpdate::Clear,
        })
        .unwrap();
    assert_eq!(snapshot.llm_endpoint.unwrap().origin, allowed);
    session.clear_user_endpoint().unwrap();
    drop(session);
    directory.close().unwrap();
    // Also exercise the path at the real wire boundary without any remote I/O.
    let endpoint = MockLlm::start().unwrap();
    let input = cases::fixed_cases().remove(0).input;
    let outcome = attempt(
        &input,
        Condition::C1,
        &mut |session| {
            session
                .configure_user_endpoint(EndpointConfiguration {
                    url: format!("{}/v1", endpoint.base_url()),
                    model: "mock".to_owned(),
                    timeout_secs: 2,
                    key_update: EndpointKeyUpdate::Clear,
                })
                .map(|_| ())
                .map_err(|_| Failure::at("ENDPOINT_SETUP_FAILED"))
        },
        &mut |_, _| Ok(()),
    );
    assert!(outcome.result.is_ok());
    assert_eq!(endpoint.requests()[0].path, "/v1/chat/completions");
}

#[test]
#[cfg(windows)]
fn synthetic_key_uses_dpapi_persistence_authorization_and_actual_cleanup_without_output_echo() {
    let endpoint = MockLlm::start().unwrap();
    let key = BearerKey::new("synthetic-auth-key/+123".to_owned()).unwrap();
    endpoint.set_reply(format!("synthetic response echo {}", key.expose()));
    let mut scratch = None;
    let input = cases::fixed_cases().remove(0).input;
    let outcome = attempt(
        &input,
        Condition::C2,
        &mut |session| {
            scratch = Some(session.directory().to_owned());
            let configure = |session: &mut Session| {
                session.configure_user_endpoint(EndpointConfiguration {
                    url: endpoint.base_url(),
                    model: "mock".to_owned(),
                    timeout_secs: 2,
                    key_update: EndpointKeyUpdate::Replace { value: key.clone() },
                })
            };
            configure(session).unwrap();
            let stored = read_stored_config(session.directory()).unwrap();
            let protected = stored.endpoint.unwrap().protected_key.unwrap();
            assert!(!protected.is_empty());
            assert!(!protected
                .windows(key.expose().len())
                .any(|window| window == key.expose().as_bytes()));
            let file = std::fs::read_to_string(config_path(session.directory())).unwrap();
            assert!(!file.contains(key.expose()));
            session.clear_user_endpoint().unwrap();
            assert!(read_stored_config(session.directory())
                .unwrap()
                .endpoint
                .is_none());
            configure(session).unwrap();
            Ok(())
        },
        &mut |_, _| Ok(()),
    );
    assert!(outcome.endpoint_cleared && outcome.scratch_removed);
    assert!(!scratch.unwrap().exists());
    let requests = endpoint.requests();
    assert_eq!(requests.len(), 1);
    let authorization = requests[0]
        .headers
        .iter()
        .find(|(name, _)| name.eq_ignore_ascii_case("authorization"))
        .unwrap();
    assert_eq!(authorization.1, format!("Bearer {}", key.expose()));
    assert!(!requests[0].body.contains(key.expose()));
    let mut output = Vec::new();
    assert!(!safe_emit(&mut output, result_event(outcome.result), key.expose()).unwrap());
    let event = records(&output).remove(0);
    assert_eq!(event["actual_source"], "endpoint");
    assert_eq!(event["text"], Value::Null);
    assert!(!String::from_utf8(output).unwrap().contains(key.expose()));
}
