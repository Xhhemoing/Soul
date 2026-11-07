//! Launch configuration, the wizard, and which commands and origins are accepted.
use super::*;

/// The snapshot the shell renders on launch has nothing switched on.
#[test]
fn the_configuration_that_crosses_the_ipc_is_fully_closed() {
    let snapshot = invoke("config_snapshot", json!({})).expect("the command answers");

    assert_eq!(snapshot["collect_enabled"], json!(false));
    assert_eq!(snapshot["llm_endpoint_configured"], json!(false));
    assert_eq!(snapshot["authorized_root_count"], json!(0));
    assert_eq!(snapshot["fully_closed"], json!(true));
    assert_eq!(snapshot["open_capabilities"], json!([]));
    assert_eq!(snapshot["cloud"]["state"], json!("not_yet_available"));
    assert_eq!(snapshot["cloud"]["label"], json!("尚未启用"));
}

/// AC-02, end to end: the wizard's answer is a closed configuration.
#[test]
fn a_finished_wizard_answers_with_everything_off() {
    let snapshot = invoke(
        "complete_wizard",
        json!({ "answers": { "acknowledged_defaults_are_off": true } }),
    )
    .expect("the wizard finishes");

    assert_eq!(snapshot["fully_closed"], json!(true));
    assert_eq!(snapshot["cloud"]["enabled"], json!(false));
}

/// WP13's second slice, over the IPC: the wizard is asked once.
///
/// Before this the shell held the answer in a React prop, so every launch was
/// a first launch. The restart here is a second application on the same
/// directory, which means the only thing carrying the answer across is the
/// file `Session` wrote.
#[test]
fn a_finished_wizard_is_still_finished_after_a_restart() {
    let shell = Shell::on(scratch());
    assert_eq!(
        shell.invoke("session_status", json!({})).expect("a status")["wizard_completed"],
        json!(false),
    );

    shell
        .invoke(
            "complete_wizard",
            json!({ "answers": { "acknowledged_defaults_are_off": true } }),
        )
        .expect("the wizard finishes");

    let restarted = shell.restart();
    let status = restarted
        .invoke("session_status", json!({}))
        .expect("a status");
    assert_eq!(status["wizard_completed"], json!(true));

    // AC-02: what came back from disk is the wizard's answer and nothing else.
    let snapshot = restarted
        .invoke("config_snapshot", json!({}))
        .expect("a snapshot");
    assert_eq!(snapshot["fully_closed"], json!(true));
    assert_eq!(snapshot["collect_enabled"], json!(false));
    assert_eq!(snapshot["llm_endpoint_configured"], json!(false));
    assert_eq!(snapshot["cloud"]["enabled"], json!(false));
}

/// The refusal reaches the WebView as an error rather than as a configuration
/// that quietly claims to be finished.
#[test]
fn an_unacknowledged_wizard_comes_back_as_an_error() {
    let refusal = invoke(
        "complete_wizard",
        json!({ "answers": { "acknowledged_defaults_are_off": false } }),
    )
    .expect_err("the wizard refuses");

    // Same shape as every other refusal (see WizardRefused / shell_commands):
    // reason_code + explanation — not the old internally-tagged `reason`.
    assert_eq!(refusal["reason_code"], json!("ROUTINE"));
    assert!(
        refusal["explanation"]
            .as_str()
            .is_some_and(|s| !s.is_empty()),
        "unexpected: {refusal}"
    );
}

/// AC-22, end to end: asking for the cloud gets the same notice back.
#[test]
fn pressing_the_cloud_switch_returns_the_same_notice() {
    let asked_on = invoke("cloud_toggle", json!({ "requestedOn": true })).expect("an answer");
    let asked_off = invoke("cloud_toggle", json!({ "requestedOn": false })).expect("an answer");

    assert_eq!(asked_on, asked_off);
    assert_eq!(asked_on["enabled"], json!(false));
    assert_eq!(asked_on["state"], json!("not_yet_available"));
    assert_eq!(asked_on["label"], json!("尚未启用"));
    assert_eq!(asked_on["performs_network_request"], json!(false));
}

/// `requestedOn` is what `core.ts` sends. Tauri converts it to `requested_on`;
/// if that ever stopped being true the switch would silently receive `false`
/// and still look correct, so the conversion is asserted rather than assumed.
#[test]
fn the_webview_spelling_of_the_argument_is_the_one_that_arrives() {
    invoke("cloud_toggle", json!({ "requestedOn": true }))
        .expect("core.ts sends requestedOn, and it has to reach requested_on");

    assert!(
        invoke("cloud_toggle", json!({})).is_err(),
        "a command that tolerates a missing argument would hide a renamed one",
    );
}

/// The screen's empty state is the core's sentence, and its answer about
/// sending is fixed.
#[test]
fn the_notices_the_screen_starts_from_come_from_the_core() {
    let notices = invoke("draft_notices", json!({})).expect("an answer");

    assert_eq!(
        notices["not_sent"],
        json!(soulcore::commands::draft::NOT_SENT_NOTICE),
    );
    assert_eq!(notices["can_send"], json!(false));
}

/// A command the shell does not have must not resolve to something.
#[test]
fn an_unknown_command_is_refused() {
    assert!(invoke("execute_file_plan", json!({})).is_err());
}

/// The names a send button would have to be bound to. None of them exist.
#[test]
fn there_is_no_command_that_sends_a_draft_to_anybody() {
    for name in [
        "send_draft",
        "send_reply",
        "send_message",
        "deliver_draft",
        "post_draft",
    ] {
        assert!(
            invoke(name, json!({})).is_err(),
            "`{name}` resolved to something",
        );
    }
}

/// Nothing but the application's own page may reach the commands. The WebView
/// loads no remote page, so this is a second lock on a door that is already
/// shut — but it is the lock that would matter if the first one ever opened.
#[test]
fn a_call_claiming_a_different_origin_is_refused() {
    let refusal = invoke_from(
        "config_snapshot",
        json!({}),
        Some("https://example.invalid/page"),
    )
    .expect_err("a foreign origin gets nothing");
    assert!(
        refusal.to_string().contains("not allowed"),
        "unexpected refusal: {refusal}",
    );
}
