//! Paste drafting, preparation, and approvals that generate nothing.
use super::*;

/// WP10 over the IPC: a paste goes in, a draft comes back, and the JSON the
/// WebView receives has no field on it that could name a person.
#[test]
fn a_paste_comes_back_as_a_draft_with_nowhere_to_send_it() {
    let draft = invoke(
        "draft_reply",
        json!({ "pasted": "周五的场地我已经订好了，你直接过来就行" }),
    )
    .expect("drafting works with nothing configured");

    assert_eq!(draft["source"], json!("tone_template"));
    assert_eq!(draft["delivery"], json!(false));
    assert!(
        draft["text"].as_str().is_some_and(|text| !text.is_empty()),
        "a draft with no text is not a draft",
    );
    assert_eq!(
        draft["not_sent_notice"],
        json!(soulcore::commands::draft::NOT_SENT_NOTICE),
    );

    // The value the WebView holds is the one `soul-draft` pins, and there is
    // nothing on it a screen could read a recipient out of.
    let fields: Vec<&str> = draft
        .as_object()
        .expect("a record")
        .keys()
        .map(String::as_str)
        .collect();
    for field in &fields {
        for forbidden in ["recipient", "to", "address", "contact", "send", "channel"] {
            assert_ne!(*field, forbidden, "the draft carries a `{forbidden}`");
        }
    }
}

/// WP10's other half, over the IPC. What the confirmation screen is handed is
/// counts and two identifiers — no prose from anywhere, and above all not the
/// paste. The user approves a shape; they have already read the text.
#[test]
fn preparing_a_generation_describes_the_request_without_quoting_it() {
    let shell = Shell::on(scratch());
    let pasted = "周五的场地我已经订好了，你直接过来就行";

    let plan = shell
        .invoke("prepare_draft", json!({ "pasted": pasted }))
        .expect("a paste can always be described");

    assert_eq!(plan["third_party_turns"], json!(1));
    assert_eq!(plan["placeheld_turns"], json!(1));
    assert_eq!(plan["carries_exempted_original"], json!(false));
    // The notice is the core's promise about what leaves, plus the address it
    // would leave for. This shell has none configured, so what the panel has
    // to say is that pressing 确认 buys a refusal rather than a request.
    assert_eq!(
        plan["notice"],
        json!(format!(
            "{}{}",
            soulcore::commands::draft::E1_PLAN_NOTICE,
            soulcore::commands::draft::E1_PLAN_NO_ENDPOINT_NOTICE,
        )),
    );
    assert!(
        plan["plan_hash"]
            .as_str()
            .is_some_and(|hash| hash.len() == 64),
        "a plan the user cannot echo back is one nobody can approve: {plan}",
    );

    // The counts are the request; the text is not in them. A plan carrying the
    // paste would put third-party words on a confirmation screen, which is the
    // one place they must not appear.
    let rendered = plan.to_string();
    assert!(
        !rendered.contains(pasted),
        "the plan quotes the paste: {plan}"
    );
    assert!(
        !rendered.contains("场地"),
        "the plan carries a fragment of the paste: {plan}",
    );

    // AC-02 holds through the confirmation: no endpoint was configured, so the
    // approval the user could give reaches nothing.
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
        .expect_err("nothing is configured to generate against");
    assert!(
        refusal["reason_code"]
            .as_str()
            .is_some_and(|code| !code.is_empty()),
        "a refusal the screen cannot name is one it has to invent words for: {refusal}",
    );
}

/// AC-13 over the IPC: the second confirmation is one more field on the same
/// command, and a call that does not mention it is the placeheld one.
///
/// The field is optional so that `{ pasted }` — every invoke this shell made
/// before the confirmation panel had a second button — still means what it
/// used to. What the exemption changes is the request body the core is
/// holding; the confirmation screen receives the same redacted material so
/// the user can inspect it before approving the request.
#[test]
fn a_second_confirmation_crosses_the_ipc_with_the_redacted_material_to_inspect() {
    let shell = Shell::on(scratch());
    let pasted = "周五的场地我已经订好了，你直接过来就行";

    let placeheld = shell
        .invoke("prepare_draft", json!({ "pasted": pasted }))
        .expect("an invoke that predates the second button still describes a request");
    assert_eq!(placeheld["carries_exempted_original"], json!(false));
    assert_eq!(placeheld["placeheld_turns"], json!(1));
    assert!(!placeheld["body_preview"].as_str().unwrap().contains(pasted));
    assert!(placeheld["body_preview"]
        .as_str()
        .unwrap()
        .contains(THIRD_PARTY_PLACEHOLDER));

    let exempted = shell
        .invoke(
            "prepare_draft",
            json!({ "pasted": pasted, "includeOriginal": true }),
        )
        .expect("the user confirmed twice");
    assert_eq!(exempted["carries_exempted_original"], json!(true));
    assert_eq!(exempted["third_party_turns"], json!(1));
    assert_eq!(
        exempted["placeheld_turns"],
        json!(0),
        "the plan says the turn is exempted and placeheld at the same time: {exempted}",
    );

    assert!(
        exempted["body_preview"].as_str().unwrap().contains(pasted),
        "the confirmation must show the actual redacted material before approval",
    );

    // Saying so out loud is the same as not saying it, and the preparation
    // after an exempted one is placeheld: the permission was spent.
    let after = shell
        .invoke(
            "prepare_draft",
            json!({ "pasted": pasted, "includeOriginal": false }),
        )
        .expect("a plan");
    assert_eq!(after["carries_exempted_original"], json!(false));
    assert_eq!(after["placeheld_turns"], json!(1));
    assert!(!after["body_preview"].as_str().unwrap().contains(pasted));
}

/// A confirmation the user did not give sends nothing.
///
/// The preparation is real and the approval echoes the wrong hash, which is the
/// shape a replayed or tampered-with confirmation arrives in. What survives it
/// is the confirmation panel: the plan the user is looking at was not the thing
/// that went wrong, so the body stays and `discard_draft` still has something to
/// throw away — the other half of the same promise, the user reading the plan
/// and saying no.
///
/// The endpoint is configured before any of it, which is what makes the
/// refusal mean something. On a shell with nothing configured this call is
/// refused either way, and `E1_NOT_CONFIGURED` would pass a build whose hash
/// comparison had been deleted; here the guard is open and there is a real
/// loopback server behind it, so `PLAN_HASH_MISMATCH` and a request count of
/// zero are together the statement that the hash gate is the thing that
/// stopped it.
#[test]
fn an_approval_that_does_not_echo_the_plan_generates_nothing() {
    let endpoint = MockLlm::start().expect("the endpoint the user configured");
    let shell = Shell::on(scratch());
    shell
        .invoke("set_user_endpoint", json!({ "url": endpoint.base_url() }))
        .expect("a loopback address is an address");

    let plan = shell
        .invoke("prepare_draft", json!({ "pasted": "一句话" }))
        .expect("a plan");

    let refusal = shell
        .invoke(
            "generate_draft",
            json!({
                "approval": {
                    "preparation_id": plan["preparation_id"],
                    "plan_hash": "d5".repeat(32),
                }
            }),
        )
        .expect_err("a mismatched approval is refused");
    assert_eq!(
        refusal["reason_code"],
        json!("PLAN_HASH_MISMATCH"),
        "the refusal is not the hash gate: {refusal}",
    );
    assert!(refusal["explanation"].is_string(), "unexpected: {refusal}");
    assert_eq!(
        endpoint.request_count(),
        0,
        "an approval nobody gave reached the address the user typed",
    );

    // The plan on screen is still there — a mismatched approval says nothing
    // about it — and saying no is what disposes of it.
    assert_eq!(
        shell.invoke("discard_draft", json!({})).expect("an answer"),
        json!(true),
    );
    assert_eq!(
        shell.invoke("discard_draft", json!({})).expect("an answer"),
        json!(false),
        "and now there is nothing left to approve a second time",
    );
    assert_eq!(endpoint.request_count(), 0);

    let _ = std::fs::remove_dir_all(&shell.directory);
}

/// An approval nobody prepared is the same refusal, arriving on a session that
/// has never been asked to prepare anything.
#[test]
fn an_approval_with_no_preparation_behind_it_generates_nothing() {
    let refusal = invoke(
        "generate_draft",
        json!({
            "approval": {
                "preparation_id": "0192f000-0000-7000-8000-0000000000f1",
                "plan_hash": "d5".repeat(32),
            }
        }),
    )
    .expect_err("an approval nobody prepared is refused");

    assert!(refusal["explanation"].is_string(), "unexpected: {refusal}");
}

/// The user read the plan and said no: the preparation goes away, and a later
/// approval of it reaches nothing.
#[test]
fn discarding_a_plan_leaves_nothing_an_approval_could_reach() {
    let shell = Shell::on(scratch());
    let plan = shell
        .invoke("prepare_draft", json!({ "pasted": "一句话" }))
        .expect("a plan");

    assert_eq!(
        shell.invoke("discard_draft", json!({})).expect("an answer"),
        json!(true),
        "there was a preparation to throw away",
    );
    assert!(
        shell
            .invoke(
                "generate_draft",
                json!({
                    "approval": {
                        "preparation_id": plan["preparation_id"],
                        "plan_hash": plan["plan_hash"],
                    }
                }),
            )
            .is_err(),
        "a discarded plan was still approvable",
    );
}

/// `approval` is a record rather than two arguments, so the conversion Tauri
/// does to it is the one that would silently drop half of a confirmation.
#[test]
fn the_approval_argument_is_required_and_must_carry_both_halves() {
    for body in [
        json!({}),
        json!({ "approval": { "preparation_id": "0192f000-0000-7000-8000-0000000000f1" } }),
        json!({ "approval": { "plan_hash": "d5".repeat(32) } }),
    ] {
        assert!(
            invoke("generate_draft", body.clone()).is_err(),
            "a half-filled approval resolved to something: {body}",
        );
    }
}

/// `pasted` is what `core.ts` sends. It is a single word, so Tauri's camelCase
/// conversion leaves it alone — which is exactly the kind of thing that is
/// true until somebody renames the argument, so it is asserted.
#[test]
fn the_paste_argument_is_required_and_spelled_the_way_the_webview_spells_it() {
    invoke("draft_reply", json!({ "pasted": "一句话" })).expect("core.ts sends `pasted`");
    assert!(
        invoke("draft_reply", json!({})).is_err(),
        "a command that drafts from a missing argument would hide a renamed one",
    );
}
