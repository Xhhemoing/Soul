//! Setting the endpoint and generating against a real loopback server.
use super::*;

/// ------------------------------------------------------------ endpoint ---
///
/// The address the user types, over the real handler. `soulcore`'s
/// `tests/session_e1.rs` holds a `Session` directly, so it proves the guard and
/// the file; what only this side can show is that the two commands are
/// registered, spelled the way `core.ts` spells them, and answer with a JSON
/// object the 设置 page can read — one that says whether there is an endpoint
/// and never what it is.
#[test]
fn an_endpoint_can_be_set_and_cleared_over_the_ipc() {
    let shell = Shell::on(scratch());
    let address = "http://127.0.0.1:11434/v1";

    let configured = shell
        .invoke("set_user_endpoint", json!({ "url": address }))
        .expect("a loopback address is an address");
    assert_eq!(configured["llm_endpoint_configured"], json!(true));
    assert_eq!(configured["fully_closed"], json!(false));
    assert_eq!(configured["open_capabilities"], json!(["llm_endpoint"]));
    assert_eq!(
        configured["llm_endpoint_notice"],
        json!(soulcore::commands::shell::LLM_ENDPOINT_SESSION_ONLY_NOTICE),
    );
    assert!(
        !configured.to_string().contains("11434"),
        "the snapshot carried the address back to the WebView: {configured}",
    );

    let cleared = shell
        .invoke("clear_user_endpoint", json!({}))
        .expect("taking it back always works");
    assert_eq!(cleared["llm_endpoint_configured"], json!(false));
    assert_eq!(cleared["fully_closed"], json!(true));

    let _ = std::fs::remove_dir_all(&shell.directory);
}

/// `url` is what `core.ts` sends, and something that is not an address comes
/// back as a refusal the screen can render rather than as a saved endpoint.
#[test]
fn the_endpoint_argument_is_required_and_an_address_that_is_not_one_is_refused() {
    let shell = Shell::on(scratch());
    assert!(
        shell.invoke("set_user_endpoint", json!({})).is_err(),
        "a command that configures from a missing argument would hide a renamed one",
    );

    let refusal = shell
        .invoke(
            "set_user_endpoint",
            json!({ "url": "user:hunter2@nowhere" }),
        )
        .expect_err("that is not an address");
    assert_eq!(refusal["reason_code"], json!("EGRESS_TARGET_UNPARSABLE"));
    assert!(
        !refusal.to_string().contains("hunter2"),
        "the refusal read the address back at the screen: {refusal}",
    );
    assert_eq!(
        shell
            .invoke("config_snapshot", json!({}))
            .expect("a snapshot")["llm_endpoint_configured"],
        json!(false),
    );

    let _ = std::fs::remove_dir_all(&shell.directory);
}

/// AC-02 over the IPC: the address does not come back with the application,
/// and the file beside the store never learned it.
#[test]
fn a_restart_finds_the_endpoint_unconfigured_again() {
    let shell = Shell::on(scratch());
    shell
        .invoke(
            "complete_wizard",
            json!({ "answers": { "acknowledged_defaults_are_off": true } }),
        )
        .expect("the wizard finishes");
    assert_eq!(
        shell
            .invoke(
                "set_user_endpoint",
                json!({ "url": "http://127.0.0.1:11434/v1" })
            )
            .expect("the address is taken")["llm_endpoint_configured"],
        json!(true),
    );

    let next_launch = shell.restart();
    assert_eq!(
        next_launch
            .invoke("config_snapshot", json!({}))
            .expect("a snapshot")["llm_endpoint_configured"],
        json!(false),
        "an endpoint came back across a restart",
    );

    let config = std::fs::read_to_string(
        next_launch
            .directory
            .join(soulcore::commands::session::CONFIG_FILE_NAME),
    )
    .unwrap_or_default();
    for word in ["llm", "endpoint", "http", "11434"] {
        assert!(
            !config.contains(word),
            "`{word}` reached config.json: {config}",
        );
    }

    let _ = std::fs::remove_dir_all(&next_launch.directory);
}

/// AC-11, AC-12 and AC-16 over the real handler, with a socket at the end.
///
/// Every other `generate_draft` in this file crosses the IPC in order to be
/// refused: nothing is configured, so the approval reaches a closed guard and
/// the assertion is about the refusal. That leaves the half that matters
/// untested from this side — a shell where `set_user_endpoint` and
/// `generate_draft` were registered but wired to different sessions, or where
/// Tauri's conversion dropped a half of the approval record, would pass every
/// test above while an installed Soul could never generate anything.
///
/// `soulcore`'s `session_e1.rs` proves the same path against a `Session` it
/// holds directly. What only this side can show is that the two commands share
/// one session across `invoke_handler`, and that the bytes a real loopback
/// server receives are placeheld even though the request was assembled behind
/// Tauri's argument conversion.
#[test]
fn an_approved_generation_crosses_the_ipc_and_reaches_the_address_the_user_typed() {
    let endpoint = MockLlm::start().expect("the endpoint the user configured");
    endpoint.set_reply(ENDPOINT_REPLY);
    let shell = Shell::on(scratch());
    let pasted = "周五的场地我已经订好了，你直接过来就行";

    let configured = shell
        .invoke("set_user_endpoint", json!({ "url": endpoint.base_url() }))
        .expect("a loopback address is an address");
    assert_eq!(configured["llm_endpoint_configured"], json!(true));
    assert_eq!(
        endpoint.request_count(),
        0,
        "filling in the address contacted it",
    );

    let plan = shell
        .invoke("prepare_draft", json!({ "pasted": pasted }))
        .expect("a paste can always be described");
    assert_eq!(plan["third_party_turns"], json!(1));
    assert_eq!(plan["placeheld_turns"], json!(1));

    // The approval is the value the core handed over, echoed back the way
    // `core.ts`'s `generateDraft` echoes it: the two halves keep the spelling
    // they arrived with, inside one `approval` record. `Approval` is
    // `deny_unknown_fields`, so a shell that re-cased them would be refused.
    let draft = shell
        .invoke(
            "generate_draft",
            json!({
                "approval": {
                    "preparation_id": plan["preparation_id"],
                    "plan_hash": plan["plan_hash"],
                }
            }),
        )
        .expect("the endpoint the user configured answers");

    assert_eq!(
        draft["source"],
        json!("user_endpoint"),
        "the draft came from the template, so nothing was generated: {draft}",
    );
    assert_eq!(draft["delivery"], json!(false));
    assert!(
        draft["text"]
            .as_str()
            .is_some_and(|text| text.contains(ENDPOINT_REPLY)),
        "what the endpoint said never reached the drafting panel: {draft}",
    );

    // AC-12 on the wire. One request, to the path the user's address implies,
    // carrying a placeholder where the third party's message was.
    let sent = endpoint.requests();
    assert_eq!(sent.len(), 1, "one approval, one request");
    assert_eq!(sent[0].method, "POST");
    assert_eq!(sent[0].path, "/v1/chat/completions");
    assert!(
        sent[0].body.contains(THIRD_PARTY_PLACEHOLDER),
        "the third party's turn was not placeheld: {}",
        sent[0].body,
    );
    for prose in [pasted, "场地", "订好了"] {
        assert!(
            !sent[0].body.contains(prose),
            "`{prose}` left the machine: {}",
            sent[0].body,
        );
    }
    assert!(
        !sent[0]
            .headers
            .iter()
            .any(|(name, _)| name.eq_ignore_ascii_case("authorization")),
        "this build has no key to send: {:?}",
        sent[0].headers,
    );

    // And the paste does not come back on the answer the WebView renders.
    let answered = format!("{plan}{draft}");
    for prose in [pasted, "场地", "订好了"] {
        assert!(
            !answered.contains(prose),
            "the IPC answered with `{prose}`: {draft}",
        );
    }

    // AC-23: a request left this machine and a draft came back, and the chain
    // the 审计 page reads over the IPC says both without repeating either.
    let chain = shell
        .invoke("audit_chain", json!({}))
        .expect("the chain reads back");
    assert_eq!(chain["verified"], json!(true), "unexpected: {chain}");
    let entries = chain["entries"]
        .as_array()
        .expect("a chain is a list of entries");
    for action in ["egress.request", "draft.create"] {
        assert!(
            entries.iter().any(|entry| entry["action"] == json!(action)),
            "`{action}` is missing from the chain: {chain}",
        );
    }
    let request = entries
        .iter()
        .find(|entry| entry["action"] == json!("egress.request"))
        .expect("the entry is there");
    assert_eq!(request["decision"], json!("allowed"));
    assert_eq!(request["egress_class"], json!("E1"));

    let played = chain.to_string();
    for prose in [pasted, "场地", "订好了", ENDPOINT_REPLY] {
        assert!(
            !played.contains(prose),
            "the chain carried `{prose}` across the IPC: {chain}",
        );
    }

    let _ = std::fs::remove_dir_all(&shell.directory);
}

/// AC-19's replay cell, over the real handler.
///
/// `an_approval_that_does_not_echo_the_plan_generates_nothing` sends an
/// approval that never matched anything, and `soulcore`'s
/// `session_e1.rs::the_same_approval_twice_opens_one_socket_and_the_replay_is_recorded_as_a_denial`
/// replays a spent one against a `Session` it holds. Neither is the shape a
/// compromised WebView is in: it holds the exact `approval` record the core
/// handed back, it has already watched one generation succeed, and it can call
/// `generate_draft` again with those same two strings. A shell that rebuilt
/// the request body per invoke, or a core that kept the prepared body around
/// after spending it, would answer that second call with a second request to
/// the user's endpoint — and the only place that is visible is a socket.
#[test]
fn the_same_approval_replayed_over_the_ipc_opens_one_socket_and_is_refused() {
    let endpoint = MockLlm::start().expect("the endpoint the user configured");
    endpoint.set_reply(ENDPOINT_REPLY);
    let shell = Shell::on(scratch());
    let pasted = "周五的场地我已经订好了，你直接过来就行";

    shell
        .invoke("set_user_endpoint", json!({ "url": endpoint.base_url() }))
        .expect("a loopback address is an address");
    let plan = shell
        .invoke("prepare_draft", json!({ "pasted": pasted }))
        .expect("a paste can always be described");

    // The record the confirmation screen holds, kept so the second call is
    // byte-for-byte the first one rather than a new approval that looks alike.
    let approval = json!({
        "approval": {
            "preparation_id": plan["preparation_id"],
            "plan_hash": plan["plan_hash"],
        }
    });

    let draft = shell
        .invoke("generate_draft", approval.clone())
        .expect("the endpoint the user configured answers");
    assert_eq!(
        draft["source"],
        json!("user_endpoint"),
        "the draft came from the template, so nothing was generated: {draft}",
    );
    assert_eq!(endpoint.request_count(), 1, "one approval, one request");

    let refusal = shell
        .invoke("generate_draft", approval)
        .expect_err("the first approval spent the preparation");
    assert_eq!(
        refusal["reason_code"],
        json!("PLAN_HASH_MISMATCH"),
        "unexpected: {refusal}",
    );
    assert!(
        refusal["explanation"]
            .as_str()
            .is_some_and(|explanation| !explanation.is_empty()),
        "the drafting panel is shown a blank refusal: {refusal}",
    );
    assert_eq!(
        endpoint.request_count(),
        1,
        "a replayed approval opened a second socket",
    );

    // AC-23: the replay is a stop the product made on the user's behalf, and
    // the 审计 page reads it back over the same IPC as counts and a code.
    let chain = shell
        .invoke("audit_chain", json!({}))
        .expect("the chain reads back");
    assert_eq!(chain["verified"], json!(true), "unexpected: {chain}");
    let denied = chain["entries"]
        .as_array()
        .expect("a chain is a list of entries")
        .iter()
        .find(|entry| entry["action"] == json!("hitl.deny"))
        .unwrap_or_else(|| {
            panic!("an approval was replayed and the IPC chain never heard about it: {chain}")
        });
    assert_eq!(denied["decision"], json!("denied"));
    assert_eq!(denied["reason_code"], json!("PLAN_HASH_MISMATCH"));
    assert_eq!(denied["follows_previous"], json!(true));

    let played = format!("{refusal}{chain}");
    for prose in [pasted, "场地", "订好了", ENDPOINT_REPLY] {
        assert!(
            !played.contains(prose),
            "the IPC answered with `{prose}`: {played}",
        );
    }

    let _ = std::fs::remove_dir_all(&shell.directory);
}

/// AC-11 across the two pages that share one session, over the real handler.
///
/// 设置 and 起草 are separate routes and one `Session`, so the sequence below is
/// what a user who fills the endpoint form mid-flight actually performs:
/// describe a request, change the address, come back and press 确认 on the
/// panel that is still there. The plan carries counts and a model name, so its
/// hash is the same for both addresses; only the origin the preparation was
/// described against can tell them apart.
///
/// Both endpoints are real loopback servers. Two zeros are the whole claim.
#[test]
fn an_approval_read_against_one_address_reaches_neither_after_settings_moves_it() {
    let described = MockLlm::start().expect("the endpoint the plan named");
    let elsewhere = MockLlm::start().expect("the endpoint the user typed next");
    let shell = Shell::on(scratch());
    let pasted = "周五的场地我已经订好了，你直接过来就行";

    shell
        .invoke("set_user_endpoint", json!({ "url": described.base_url() }))
        .expect("a loopback address is an address");
    let plan = shell
        .invoke("prepare_draft", json!({ "pasted": pasted }))
        .expect("a paste can always be described");
    assert!(
        plan["notice"]
            .as_str()
            .is_some_and(|notice| notice.contains(&described.port().to_string())),
        "the confirmation screen never named the address it describes: {plan}",
    );

    shell
        .invoke("set_user_endpoint", json!({ "url": elsewhere.base_url() }))
        .expect("the second address is an address too");

    let refusal = shell
        .invoke(
            "generate_draft",
            json!({
                "approval": {
                    "preparation_id": plan["preparation_id"],
                    "plan_hash": plan["plan_hash"],
                }
            }),
        )
        .expect_err("the approval was read against the first address");
    assert!(
        refusal["explanation"]
            .as_str()
            .is_some_and(|explanation| !explanation.is_empty()),
        "the drafting panel is shown a blank refusal: {refusal}",
    );
    assert_eq!(
        (described.request_count(), elsewhere.request_count()),
        (0, 0),
        "an approval given for one address opened a socket: {refusal}",
    );
    assert_eq!(
        shell.invoke("discard_draft", json!({})).expect("an answer"),
        json!(false),
        "the preparation outlived the address it was described against",
    );

    let _ = std::fs::remove_dir_all(&shell.directory);
}
