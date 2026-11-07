//! Second confirmation, imported names, and redirects at the wire.
use super::*;

/// The paste the exemption test sends.
///
/// Somebody else's message, with a number and a handle in it that nobody
/// registered as a contact. A fresh session's contact graph is empty, so what
/// placeholds those two is the shape scrub rather than anything imported —
/// which is the case a user who has imported nothing is in.
const CONFIRMED_PASTE: &str =
    "周五的场地我已经订好了，你直接过来就行，到了打 13800138000 或者找 @xiaoming";

/// AC-13 at the wire, over the real handler.
///
/// `a_second_confirmation_crosses_the_ipc_with_the_redacted_material_to_inspect`
/// proves the field arrives and changes the plan, but with nothing configured
/// no request is ever built, so the only evidence that the exemption reaches
/// the bytes is `soulcore`'s
/// `a_second_confirmation_sends_this_ones_words_and_the_next_preparation_is_placeheld_again`
/// — which holds a `Session` directly. What only this side can show is that
/// the one-shot permission survives Tauri's argument conversion: a shell that
/// dropped `includeOriginal` on the way down, or that prepared against one
/// session and generated against another, would leave the confirmed message
/// behind and the user pressing a button that bought nothing.
#[test]
fn a_second_confirmation_crosses_the_ipc_and_this_ones_words_travel_once() {
    let endpoint = MockLlm::start().expect("the endpoint the user configured");
    endpoint.set_reply(ENDPOINT_REPLY);
    let shell = Shell::on(scratch());

    shell
        .invoke("set_user_endpoint", json!({ "url": endpoint.base_url() }))
        .expect("a loopback address is an address");
    assert_eq!(
        endpoint.request_count(),
        0,
        "filling in the address contacted it",
    );

    // The user read a placeheld plan and pressed 「这一条按原文带上」.
    let exempted = shell
        .invoke(
            "prepare_draft",
            json!({ "pasted": CONFIRMED_PASTE, "includeOriginal": true }),
        )
        .expect("the user confirmed twice");
    assert_eq!(exempted["carries_exempted_original"], json!(true));
    assert_eq!(exempted["placeheld_turns"], json!(0));
    assert_eq!(
        endpoint.request_count(),
        0,
        "an exemption is not a generation",
    );

    let first = shell
        .invoke(
            "generate_draft",
            json!({
                "approval": {
                    "preparation_id": exempted["preparation_id"],
                    "plan_hash": exempted["plan_hash"],
                }
            }),
        )
        .expect("the endpoint the user configured answers");
    assert_eq!(
        first["source"],
        json!("user_endpoint"),
        "the draft came from the template, so nothing was generated: {first}",
    );

    // Nobody cleared anything, and the next preparation is placeheld again.
    let after = shell
        .invoke(
            "prepare_draft",
            json!({ "pasted": CONFIRMED_PASTE, "includeOriginal": false }),
        )
        .expect("a plan");
    assert_eq!(after["carries_exempted_original"], json!(false));
    assert_eq!(after["placeheld_turns"], json!(1));
    assert_ne!(
        after["plan_hash"], exempted["plan_hash"],
        "a differently redacted body is a different plan",
    );

    let second = shell
        .invoke(
            "generate_draft",
            json!({
                "approval": {
                    "preparation_id": after["preparation_id"],
                    "plan_hash": after["plan_hash"],
                }
            }),
        )
        .expect("the endpoint the user configured answers");
    assert_eq!(second["source"], json!("user_endpoint"), "{second}");

    let sent = endpoint.requests();
    assert_eq!(sent.len(), 2, "two approvals, two requests");
    for (request, plan) in sent.iter().zip([&exempted, &after]) {
        let actual: serde_json::Value = serde_json::from_str(&request.body).unwrap();
        assert_eq!(actual["messages"][1]["content"], plan["body_preview"]);
    }
    let preview = exempted["body_preview"].as_str().unwrap();
    assert!(preview.contains("场地"));
    assert!(!preview.contains("13800138000"));
    assert!(!preview.contains("@xiaoming"));
    for request in &sent {
        assert_eq!(request.method, "POST");
    }
    assert!(
        sent[0].body.contains("场地"),
        "the confirmed message did not travel, so the confirmation bought nothing: {}",
        sent[0].body,
    );
    assert!(!sent[0].body.contains(THIRD_PARTY_PLACEHOLDER));
    assert!(
        !sent[1].body.contains("场地"),
        "the exemption was remembered into the next request: {}",
        sent[1].body,
    );
    assert!(sent[1].body.contains(THIRD_PARTY_PLACEHOLDER));

    // The exemption is for one message's prose and nothing else. Confirming to
    // send what somebody wrote is not confirming to publish how to reach them.
    for request in &sent {
        assert!(
            !request.body.contains("13800138000"),
            "the number travelled: {}",
            request.body,
        );
        assert!(
            !request.body.contains("@xiaoming"),
            "the handle travelled: {}",
            request.body,
        );
        assert!(
            !request
                .headers
                .iter()
                .any(|(name, _)| name.eq_ignore_ascii_case("authorization")),
            "this build has no key to send: {:?}",
            request.headers,
        );
    }
    assert!(
        sent[0].body.contains(ACCOUNT_PLACEHOLDER),
        "the exempted body dropped them rather than placeholding them: {}",
        sent[0].body,
    );

    // Only the twice-confirmed plan's preview may contain redacted material.
    // Its metadata, the next default plan, both drafts and the audit must
    // still contain none of the turn's words.
    let chain = shell
        .invoke("audit_chain", json!({}))
        .expect("the chain reads back");
    assert_eq!(chain["verified"], json!(true), "unexpected: {chain}");
    let mut exempted_metadata = exempted.clone();
    exempted_metadata
        .as_object_mut()
        .unwrap()
        .remove("body_preview")
        .expect("the confirmed plan exposes the inspected preview");
    let answered = format!("{exempted_metadata}{first}{after}{second}{chain}");
    assert!(
        !answered.contains("场地"),
        "the IPC echoed the turn outside its confirmed preview: {answered}",
    );
    let all_answers = format!("{exempted}{first}{after}{second}{chain}");
    for account in ["13800138000", "@xiaoming"] {
        assert!(
            !all_answers.contains(account),
            "the IPC answered with an unredacted account: {all_answers}",
        );
    }

    let _ = std::fs::remove_dir_all(&shell.directory);
}

/// The display name `fixtures/import/telegram/result_basic.json` seals.
///
/// Spelled with the space, because that is how the export writes it. The
/// spelling is checked against the store rather than against the fixture by
/// `soulcore`'s `session_e1.rs::the_label_this_export_sealed_is_the_one_the_paste_uses`;
/// what is repeated here is the string, so this crate does not have to open a
/// seal to know what to look for.
const IMPORTED_NAME: &str = "李 雷";

/// A paste that names the person it came from, the way one does.
///
/// Nothing in it has an identifier's *shape*: no digits, no `@`, no address.
/// Two Chinese characters and a space are what the shape scrub cannot see and
/// the contact graph can.
const PASTE_NAMING_A_CONTACT: &str = "李 雷 说周五的场地他已经订好了，你直接过来就行";

/// AC-12 and AC-13 together, over the real handler: an imported name never
/// travels, not even inside a body the user confirmed twice.
///
/// `soulcore`'s
/// `session_e1.rs::a_name_this_soul_imported_is_placeheld_even_in_a_body_the_user_confirmed`
/// makes this claim about a `Session` it holds. Three things sit between that
/// and an installed Soul, and each of them could break it on its own: the
/// import has to land in the same session the drafting commands run against,
/// `includeOriginal` has to survive Tauri's conversion into `include_original`
/// so the exemption is real, and the identifier set has to be re-read after
/// the commit rather than at launch. A shell that got any of those wrong would
/// send a contact's display name to the user's endpoint while every
/// `soulcore` test stayed green.
///
/// The exemption is deliberately the hardest case. The whole turn travels
/// verbatim because the user confirmed twice, so a placeholder in the bytes a
/// real loopback server received can only have come from the contact rows.
#[test]
fn an_imported_name_is_placeheld_over_the_ipc_even_in_a_body_the_user_confirmed() {
    let endpoint = MockLlm::start().expect("the endpoint the user configured");
    endpoint.set_reply(ENDPOINT_REPLY);
    let shell = Shell::on(scratch());
    let text = fixture("import/telegram/result_basic.json");

    let receipt = shell
        .import("telegram-desktop", &text)
        .expect("a valid export commits");
    assert_eq!(receipt["contacts_created"], json!(3));
    assert!(
        PASTE_NAMING_A_CONTACT.contains(IMPORTED_NAME),
        "the paste has to carry the name for this test to mean anything",
    );

    shell
        .invoke("set_user_endpoint", json!({ "url": endpoint.base_url() }))
        .expect("a loopback address is an address");

    // The user read a placeheld plan and pressed 「这一条按原文带上」.
    let plan = shell
        .invoke(
            "prepare_draft",
            json!({ "pasted": PASTE_NAMING_A_CONTACT, "includeOriginal": true }),
        )
        .expect("the user confirmed twice");
    assert_eq!(plan["carries_exempted_original"], json!(true));
    assert_eq!(
        plan["placeheld_turns"],
        json!(0),
        "the turn is exempted, so the placeholder below is one name: {plan}",
    );
    let preview = plan["body_preview"].as_str().unwrap();
    assert!(!preview.contains(IMPORTED_NAME));
    assert!(preview.contains(NAME_PLACEHOLDER));
    assert!(preview.contains("场地"));
    assert_eq!(
        endpoint.request_count(),
        0,
        "an exemption is not a generation",
    );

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

    let sent = endpoint.requests();
    assert_eq!(sent.len(), 1, "one approval, one request");
    assert!(
        !sent[0].body.contains(IMPORTED_NAME),
        "the contact's name reached the endpoint: {}",
        sent[0].body,
    );
    assert!(
        sent[0].body.contains(NAME_PLACEHOLDER),
        "the name was dropped rather than placeheld: {}",
        sent[0].body,
    );
    // And the confirmation still bought what it was for: the message itself
    // travelled, so what was replaced is one name rather than the turn.
    assert!(
        sent[0].body.contains("场地"),
        "the confirmed message did not travel: {}",
        sent[0].body,
    );
    assert!(!sent[0].body.contains(THIRD_PARTY_PLACEHOLDER));

    // Names are read out of the store into a redactor and go nowhere else.
    // None of the three documents the WebView is holding carries this one.
    let chain = shell
        .invoke("audit_chain", json!({}))
        .expect("the chain reads back");
    assert_eq!(chain["verified"], json!(true), "unexpected: {chain}");
    let answered = format!("{plan}{draft}{chain}");
    for prose in [IMPORTED_NAME, "李", "雷"] {
        assert!(
            !answered.contains(prose),
            "the IPC answered with `{prose}`: {answered}",
        );
    }
    // Only the approved redacted preview includes the turn's material;
    // the generated reply and audit still do not echo it back.
    assert!(!format!("{draft}{chain}").contains("场地"));

    let _ = std::fs::remove_dir_all(&shell.directory);
}

/// AC-11's redirect half, at the boundary the drafting panel reads.
///
/// `soulcore`'s `session_e1.rs::an_endpoint_that_redirects_elsewhere_is_refused_and_the_target_is_never_contacted`
/// proves the session refuses to follow a `302` off the configured origin. What
/// it holds is a `Session`; what a user holds is a panel that renders whatever
/// crosses the IPC. Between the two are the two commands, Tauri's conversion of
/// the approval, and the `Result` the handler serializes — and a shell that
/// turned the refusal into an empty draft, or retried past it, would be an
/// installed Soul forwarding a redacted conversation to an address the user
/// never typed while every `soulcore` test stayed green.
///
/// The redirect target is a second real loopback server, so `request_count()`
/// on it is a statement about sockets.
#[test]
fn an_endpoint_that_redirects_elsewhere_is_refused_over_the_ipc_and_the_target_is_never_contacted()
{
    let endpoint = MockLlm::start().expect("the endpoint the user configured");
    let elsewhere = MockLlm::start().expect("somewhere the user did not configure");
    endpoint.set_redirect(elsewhere.chat_completions_url());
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
    assert_eq!(
        elsewhere.request_count(),
        0,
        "filling in one address contacted another",
    );

    // The exemption is not what this test is about: an ordinary placeheld plan
    // is what the user would be approving.
    let plan = shell
        .invoke("prepare_draft", json!({ "pasted": pasted }))
        .expect("a paste can always be described");
    assert_eq!(plan["placeheld_turns"], json!(1));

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
        .expect_err("the configured endpoint pointed somewhere else");

    // This is the JSON the drafting panel receives. A shell that swallowed the
    // `302` into a draft would have answered `Ok` above; one that lost the code
    // on the way across would leave the screen with nothing to name.
    assert_eq!(
        refusal["reason_code"],
        json!("E1_CROSS_ORIGIN_REDIRECT"),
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
        "the first hop is the one the user authorized, and it happens once",
    );
    assert_eq!(
        elsewhere.request_count(),
        0,
        "the redirect was followed to an address nobody configured",
    );
    assert_eq!(endpoint.requests()[0].path, "/v1/chat/completions");

    // Nothing was retried into a draft the user would have believed, and the
    // session behind the IPC is still pointed where it was.
    let snapshot = shell
        .invoke("config_snapshot", json!({}))
        .expect("the snapshot reads back");
    assert_eq!(snapshot["llm_endpoint_configured"], json!(true));

    // AC-23: if the chain heard about this at all it heard counts and a code.
    // The paste is the third party's words and a refusal is not a licence to
    // keep them, and neither is it a licence to write down where the endpoint
    // tried to send them.
    let chain = shell
        .invoke("audit_chain", json!({}))
        .expect("the chain reads back");
    assert_eq!(chain["verified"], json!(true), "unexpected: {chain}");
    let entries = chain["entries"]
        .as_array()
        .expect("a chain is a list of entries");
    for entry in entries
        .iter()
        .filter(|entry| entry["decision"] == json!("denied"))
    {
        assert_eq!(
            entry["follows_previous"],
            json!(true),
            "a denial broke the chain: {entry}",
        );
    }

    let played = chain.to_string();
    for prose in ["周五的场地", "直接过来", &elsewhere.port().to_string()] {
        assert!(
            !played.contains(prose),
            "the chain carried `{prose}` across the IPC: {chain}",
        );
        assert!(
            !refusal.to_string().contains(prose),
            "the refusal carried `{prose}` across the IPC: {refusal}",
        );
    }

    let _ = std::fs::remove_dir_all(&shell.directory);
}
