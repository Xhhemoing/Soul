//! Foreground collection consent and the questionnaire profile.
use super::*;

/// ------------------------------------------------------------- collect ---
///
/// Collection over the real handler, including the restart. This is the half
/// `soulcore/tests/session_collect.rs` cannot reach: that one holds a
/// `Session` directly, so it proves the gate but not that the gate is
/// registered, spelled the way `core.ts` spells it, and answering with a JSON
/// object the screen can read.
///
/// A CI host has no foreground source, so the grant here records consent and
/// starts nothing — and the answer has to say both halves rather than the
/// comfortable one.
#[test]
fn collection_can_be_granted_and_taken_back_over_the_ipc() {
    let shell = Shell::on(scratch());

    let off = shell.invoke("collect_status", json!({})).expect("a status");
    assert_eq!(off["consent_granted"], json!(false));
    assert_eq!(off["collector_running"], json!(false));
    assert_eq!(off["survives_restart"], json!(false));

    let closed = shell
        .invoke("config_snapshot", json!({}))
        .expect("a snapshot");
    assert_eq!(closed["collect_enabled"], json!(false));
    assert_eq!(closed["fully_closed"], json!(true));

    let granted = shell
        .invoke("grant_collect_consent", json!({}))
        .expect("the store opened, so consent can be recorded");
    assert_eq!(granted["consent_granted"], json!(true));
    assert_eq!(
        granted["collector_running"],
        json!(cfg!(windows)),
        "only a machine with a foreground source may report a running collector",
    );

    // The other half of the same fact, over the same IPC. 概览 renders the
    // snapshot rather than the ledger, and it used to go on saying
    // 全部能力默认关闭 while /collect had a thread running. The grant now
    // reaches the in-memory `Config` the way an endpoint does, so the two
    // screens can no longer contradict each other.
    let open = shell
        .invoke("config_snapshot", json!({}))
        .expect("a snapshot");
    assert_eq!(
        open["collect_enabled"],
        json!(true),
        "consent was recorded and the snapshot the overview draws still says 关",
    );
    assert_eq!(open["fully_closed"], json!(false));
    assert_eq!(open["open_capabilities"], json!(["collect_enabled"]));

    let revoked = shell
        .invoke("revoke_collect_consent", json!({}))
        .expect("taking it back always works");
    assert_eq!(revoked["consent_granted"], json!(false));
    assert_eq!(revoked["collector_running"], json!(false));

    // Nothing else in this test opened anything, so 全部关闭 comes back whole.
    let shut = shell
        .invoke("config_snapshot", json!({}))
        .expect("a snapshot");
    assert_eq!(shut["collect_enabled"], json!(false));
    assert_eq!(shut["fully_closed"], json!(true));
    assert_eq!(shut["open_capabilities"], json!([]));

    let _ = std::fs::remove_dir_all(&shell.directory);
}

/// AC-02 over the IPC: the consent does not come back with the application.
#[test]
fn a_restart_finds_collection_off_again() {
    let shell = Shell::on(scratch());
    assert_eq!(
        shell
            .invoke("grant_collect_consent", json!({}))
            .expect("consent is recorded")["consent_granted"],
        json!(true),
    );

    let next_launch = shell.restart();
    let status = next_launch
        .invoke("collect_status", json!({}))
        .expect("a status");
    assert_eq!(
        status["consent_granted"],
        json!(false),
        "a granted consent came back across a restart",
    );

    // AC-02 as the overview draws it: the in-memory flag the grant set is gone
    // with the process that held it.
    let snapshot = next_launch
        .invoke("config_snapshot", json!({}))
        .expect("a snapshot");
    assert_eq!(snapshot["collect_enabled"], json!(false));
    assert_eq!(snapshot["fully_closed"], json!(true));

    let config = std::fs::read_to_string(
        next_launch
            .directory
            .join(soulcore::commands::session::CONFIG_FILE_NAME),
    )
    .unwrap_or_default();
    for word in ["collect", "consent"] {
        assert!(
            !config.contains(word),
            "`{word}` reached config.json: {config}",
        );
    }

    let _ = std::fs::remove_dir_all(&next_launch.directory);
}

/// What crosses the IPC is counts and booleans. `CollectStatus` has no field
/// that could hold an application name, and this is where that is checked
/// against the JSON the WebView would actually receive.
#[test]
fn the_collection_status_carries_no_name_of_anything() {
    let status = invoke("collect_status", json!({})).expect("a status");
    let object = status.as_object().expect("an object");

    let mut keys: Vec<&str> = object.keys().map(String::as_str).collect();
    keys.sort_unstable();
    assert_eq!(
        keys,
        [
            "collector_running",
            "consent_granted",
            "duration_only_notice",
            "events_collected",
            "notice",
            "source",
            "survives_restart",
        ],
        "the collection status grew a field, and there is no field it could grow \
         that is not a name of something",
    );
    assert!(
        object["events_collected"].is_number() || object["events_collected"].is_null(),
        "the count is the only number the screen gets: {status}",
    );
}

/// ------------------------------------------------------------- profile ---
///
/// The wizard, the profile screen, and the two corrections on it, over the
/// real handler. `soulcore`'s `session_screens.rs` proves what a
/// questionnaire leaves behind and what a correction pins; what only this
/// side can show is that the five commands are registered and that `axisId`
/// — the spelling `core.ts` sends — is still the one that arrives as
/// `axis_id`. If that conversion ever broke, 灵魂档案 would be unable to
/// correct anything while every `soulcore` and vitest test stayed green,
/// because neither of them crosses Tauri.
///
/// The third answer is the one the user typed rather than chose, which is what
/// gives the screen and the chain below something specific to be checked for.
#[test]
fn the_questionnaire_answers_and_leaves_a_profile_the_screen_can_correct() {
    // The boundary answer is the prose one. Named here so the leakage checks
    // below look for exactly the string the answer carried.
    const WRITTEN_BOUNDARY: &str = "工作以外的事";

    let shell = Shell::on(scratch());

    let questions = shell
        .invoke("questionnaire", json!({}))
        .expect("the wizard draws its questions before anything is open");
    assert_eq!(
        questions.as_array().map(Vec::len),
        Some(11),
        "the wizard is handed a different number of questions than it draws: {questions}",
    );

    let receipt = shell
        .invoke(
            "answer_questionnaire",
            json!({
                "answers": [
                    { "question_id": "q.axis.curiosity", "given": "leans_high" },
                    { "question_id": "q.voice.register", "given": "formal" },
                    { "question_id": "q.boundary.topics", "given": WRITTEN_BOUNDARY },
                ]
            }),
        )
        .expect("the synthetic questionnaire records an intake");
    // AC-03 over the IPC: a questionnaire and no import file leaves a profile
    // behind, and the axes nobody answered for stay unknown.
    assert_eq!(receipt["answered"], json!(3));
    assert_eq!(receipt["axes_known"], json!(1));
    assert_eq!(receipt["axes_unknown"], json!(4));
    assert_eq!(receipt["profile_is_empty"], json!(false), "AC-03");

    let screen = shell
        .invoke("profile_screen", json!({}))
        .expect("the profile reads back");
    assert!(
        !screen.to_string().contains(WRITTEN_BOUNDARY),
        "the screen carries the user's own words: {screen}",
    );
    let axis = screen["axes"]
        .as_array()
        .expect("the profile has axes on it")
        .iter()
        .find(|axis| axis["position"] == json!("leans_high"))
        .unwrap_or_else(|| panic!("no axis moved: {screen}"))
        .clone();
    assert_eq!(axis["locked_by_user"], json!(false));
    let axis_id = axis["axis_id"].as_str().expect("an axis id").to_owned();

    // `axisId` is what `core.ts` sends and `axis_id` is what the command
    // takes. This is the one call that proves the two are the same argument.
    let corrected = shell
        .invoke(
            "correct_axis",
            json!({ "axisId": axis_id, "position": "leans_low" }),
        )
        .expect("the user read the axis and said it is wrong");
    let axis = corrected["axes"]
        .as_array()
        .expect("axes")
        .iter()
        .find(|row| row["axis_id"] == json!(axis_id))
        .expect("the same axis");
    assert_eq!(axis["position"], json!("leans_low"));
    assert_eq!(
        axis["locked_by_user"],
        json!(true),
        "AC-07: the correction did not pin the axis: {axis}",
    );

    // The field and the option are read off the screen rather than written
    // out here, so the pair a test sets is one the profile page could offer.
    let field = corrected["voice"]["fields"]
        .as_array()
        .expect("the voice has fields on it")[0]
        .clone();
    let name = field["field"].as_str().expect("a field name").to_owned();
    let option = field["options"]
        .as_array()
        .expect("a field offers options")
        .iter()
        .map(|option| option["value"].clone())
        .find(|value| *value != field["value"])
        .unwrap_or_else(|| field["options"][0]["value"].clone());

    let voiced = shell
        .invoke("set_voice", json!({ "field": name, "option": option }))
        .expect("the user sets one field by hand");
    let set = voiced["voice"]["fields"]
        .as_array()
        .expect("voice fields")
        .iter()
        .find(|row| row["field"] == json!(name))
        .expect("the field that was just set");
    assert_eq!(set["value"], option);
    assert_eq!(set["locked_by_user"], json!(true));

    // AC-23 for the no-file branch of intake, over the IPC. The questionnaire
    // is the other way a profile gets made, and an intake the 审计 page never
    // heard about would leave three sealed answers and no record that anybody
    // was ever asked. What the entry carries is the same count the receipt
    // gave the screen — not the sentence the user typed into the boundary box.
    let chain = shell
        .invoke("audit_chain", json!({}))
        .expect("the chain reads back");
    assert_eq!(chain["verified"], json!(true), "unexpected: {chain}");
    let recorded = chain["entries"]
        .as_array()
        .expect("a chain is a list of entries")
        .iter()
        .find(|entry| entry["action"] == json!("import.commit"))
        .unwrap_or_else(|| {
            panic!("the questionnaire was answered and the chain never heard about it: {chain}")
        });
    assert_eq!(recorded["decision"], json!("allowed"));
    assert_eq!(
        recorded["items"], receipt["answered"],
        "the entry counts something other than what the screen was told: {recorded}",
    );
    assert_eq!(recorded["follows_previous"], json!(true));
    assert!(
        !chain.to_string().contains(WRITTEN_BOUNDARY),
        "the chain carried what the user typed across the IPC: {chain}",
    );

    let _ = std::fs::remove_dir_all(&shell.directory);
}

/// `axisId` is what `core.ts` sends, and a command that tolerated it missing
/// would hide a renamed one — the same argument
/// `the_webview_spelling_of_the_argument_is_the_one_that_arrives` makes about
/// the cloud switch, on the two commands the profile page has.
#[test]
fn the_profile_arguments_are_required_and_spelled_the_way_the_webview_spells_them() {
    for body in [
        json!({}),
        json!({ "position": "mixed" }),
        json!({ "axisId": "0192f000-0000-7000-8000-000000000004" }),
    ] {
        assert!(
            invoke("correct_axis", body.clone()).is_err(),
            "a half-filled correction resolved to something: {body}",
        );
    }
    for body in [
        json!({}),
        json!({ "field": "warmth" }),
        json!({ "option": "warm" }),
    ] {
        assert!(
            invoke("set_voice", body.clone()).is_err(),
            "a half-filled voice setting resolved to something: {body}",
        );
    }

    // Both arguments present and naming something that is not one of the
    // five: the command has to answer, and the answer has to be a refusal
    // with a code on it rather than a panic.
    let refusal = invoke(
        "correct_axis",
        json!({ "axisId": "not-an-axis", "position": "mixed" }),
    )
    .expect_err("that is not one of the five");
    assert!(refusal["reason_code"].is_string(), "unexpected: {refusal}");
}
