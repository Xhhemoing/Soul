//! People graph, imports that become people, and person summaries.
use super::*;

/// AC-16 over the same wiring: the 人物 page's summary is rephrased by the
/// endpoint the user typed in, and the export's own words stay behind.
///
/// The import is what gives the summary something to be about. Without an
/// endpoint this command answers `counts`, which every other test here sees;
/// `user_endpoint` is only reachable once `set_user_endpoint` and
/// `person_summary` are running against the same session.
#[test]
fn a_person_summary_is_rephrased_over_the_ipc_by_the_endpoint_the_user_configured() {
    const REPHRASED: &str = "你们最近往来比较稳定，多数时候是一对一说话。";

    let endpoint = MockLlm::start().expect("the endpoint the user configured");
    endpoint.set_reply(REPHRASED);
    let shell = Shell::on(scratch());
    let text = fixture("import/telegram/result_basic.json");

    let receipt = shell
        .import("telegram-desktop", &text)
        .expect("a valid export commits");
    assert_eq!(receipt["events_written"], json!(6));
    shell
        .invoke("set_user_endpoint", json!({ "url": endpoint.base_url() }))
        .expect("a loopback address is an address");

    let graph = shell.invoke("people_graph", json!({})).expect("a graph");
    let contact_id = graph["people"]
        .as_array()
        .expect("people")
        .iter()
        .filter(|person| {
            person["is_you"] != json!(true) && person["tie_count"].as_u64().unwrap_or(0) > 0
        })
        .max_by_key(|person| person["interaction_count"].as_u64().unwrap_or(0))
        .expect("the export has somebody in it")["contact_id"]
        .as_str()
        .expect("a contact id")
        .to_owned();

    let summary = shell
        .invoke("person_summary", json!({ "contactId": contact_id }))
        .expect("a summary");
    assert_eq!(
        summary["source"],
        json!("user_endpoint"),
        "the summary degraded to counts, so nothing was rephrased: {summary}",
    );
    assert_eq!(summary["clinical_claim"], json!(false));

    assert_eq!(endpoint.request_count(), 1, "one summary, one request");
    let sent = endpoint.requests();
    for name in ["李 雷", "Roy", "@wang_xiao2", &contact_id] {
        assert!(
            !sent[0].body.contains(name),
            "`{name}` left the machine: {}",
            sent[0].body,
        );
    }

    let _ = std::fs::remove_dir_all(&shell.directory);
}

/// AC-16's other half over the same wiring: what the 人物 page receives when
/// the endpoint answers like a clinician.
///
/// `session_e1.rs`'s `a_rephrasing_that_reads_like_a_diagnosis_leaves_the_
/// counts_standing` proves the drop happens inside the session. What only this
/// side can show is that the degrade survives serialization to the WebView —
/// that the JSON says `counts` rather than claiming a rephrasing that was
/// thrown away, and that the sentence the endpoint sent back is nowhere in the
/// body the screen renders. The reply is the same string the session test
/// uses, so the two tests are asking the same denylist the same question.
#[test]
fn a_rephrasing_that_reads_like_a_diagnosis_leaves_the_counts_standing_over_the_ipc() {
    const DIAGNOSTIC: &str = "从往来频率看，对方有明显的焦虑症倾向。";

    let endpoint = MockLlm::start().expect("the endpoint the user configured");
    endpoint.set_reply(DIAGNOSTIC);
    let shell = Shell::on(scratch());
    let text = fixture("import/telegram/result_basic.json");

    let receipt = shell
        .import("telegram-desktop", &text)
        .expect("a valid export commits");
    assert_eq!(receipt["events_written"], json!(6));

    let graph = shell.invoke("people_graph", json!({})).expect("a graph");
    let contact_id = graph["people"]
        .as_array()
        .expect("people")
        .iter()
        .filter(|person| {
            person["is_you"] != json!(true) && person["tie_count"].as_u64().unwrap_or(0) > 0
        })
        .max_by_key(|person| person["interaction_count"].as_u64().unwrap_or(0))
        .expect("the export has somebody in it")["contact_id"]
        .as_str()
        .expect("a contact id")
        .to_owned();

    // Taken before the endpoint exists, so "the points are intact" below is a
    // comparison rather than an assertion that the list is non-empty.
    let counts = shell
        .invoke("person_summary", json!({ "contactId": &contact_id }))
        .expect("a summary");
    assert_eq!(counts["source"], json!("counts"));
    assert!(!counts["points"].as_array().expect("points").is_empty());

    shell
        .invoke("set_user_endpoint", json!({ "url": endpoint.base_url() }))
        .expect("a loopback address is an address");
    let after = shell
        .invoke("person_summary", json!({ "contactId": &contact_id }))
        .expect("a summary");

    assert_eq!(
        after["source"],
        json!("counts"),
        "the summary claimed a rephrasing that was thrown away: {after}",
    );
    assert_eq!(after["clinical_claim"], json!(false));
    assert_eq!(
        after["points"], counts["points"],
        "the points are not negotiable"
    );
    assert_eq!(after["text"], counts["text"]);
    let body = after.to_string();
    for prose in [DIAGNOSTIC, "焦虑症", "焦虑"] {
        assert!(
            !body.contains(prose),
            "`{prose}` reached the screen: {after}",
        );
    }

    // The request happened, and the chain says so. Degrading is not pretending
    // nothing left.
    assert_eq!(endpoint.request_count(), 1, "one summary, one request");
    let chain = shell
        .invoke("audit_chain", json!({}))
        .expect("the chain reads back");
    assert_eq!(chain["verified"], json!(true), "unexpected: {chain}");
    let played = chain.to_string();
    assert!(
        chain["entries"]
            .as_array()
            .expect("entries")
            .iter()
            .any(|entry| entry["action"] == json!("egress.request")),
        "a request left this machine and the chain never heard about it: {chain}",
    );
    assert!(
        !played.contains("焦虑"),
        "the chain carries what the endpoint said: {chain}",
    );

    let _ = std::fs::remove_dir_all(&shell.directory);
}

/// WP08 over the IPC. An empty store is an empty graph rather than an error,
/// and the notice on it is `soul-policy`'s, not a sentence written here.
#[test]
fn the_people_screen_reads_an_empty_store_as_an_empty_graph() {
    let graph = invoke("people_graph", json!({})).expect("an available empty store has a graph");

    assert_eq!(graph["people"], json!([]));
    assert_eq!(graph["ties"], json!([]));
    assert_eq!(graph["third_party_data_is_local_only"], json!(true));
    assert_eq!(
        graph["notice"],
        json!(soulcore::commands::graph::WORKING_HYPOTHESIS_NOTICE),
    );
}

/// `contactId` is what `core.ts` sends, and Tauri has to make it `contact_id`.
#[test]
fn the_person_argument_is_required_and_spelled_the_way_the_webview_spells_it() {
    assert!(
        invoke("person_summary", json!({})).is_err(),
        "a summary of nobody in particular resolved to something",
    );
    // A well-formed identifier for a person who is not in the store: the
    // command has to answer, and the answer has to be a refusal.
    let refusal = invoke(
        "person_summary",
        json!({ "contactId": "0192f000-0000-7000-8000-000000000002" }),
    )
    .expect_err("nobody is in an empty store");
    assert!(refusal["reason_code"].is_string(), "unexpected: {refusal}");
}

/// AC-08's second half, read off the JSON the 人脉 page receives.
///
/// A tie is an inference about two people, and the contract's answer to "why
/// does Soul think that" is the evidence rows behind it. `soul-graph`'s own
/// tests resolve them; what only this side can see is whether they survive
/// `TieEdgeView` and the IPC — an edge that crossed with an empty array would
/// leave the screen asserting a relationship it cannot show a reason for.
fn assert_evidence_backed(graph: &Value) {
    let ties = graph["ties"]
        .as_array()
        .unwrap_or_else(|| panic!("a graph is a list of ties: {graph}"));
    assert!(!ties.is_empty(), "the graph has no ties on it: {graph}");
    for tie in ties {
        let evidence = tie["evidence"]
            .as_array()
            .unwrap_or_else(|| panic!("a tie cites its rows: {tie}"));
        assert!(
            !evidence.is_empty(),
            "an edge nobody observed reached the screen: {tie}",
        );
        for row in evidence {
            for field in ["evidence_id", "kind", "method", "strength"] {
                assert!(
                    row[field].as_str().is_some_and(|word| !word.is_empty()),
                    "the evidence row has no `{field}` the screen could show: {row}",
                );
            }
        }
    }
}

/// The whole import path over the real IPC: counts out, then people.
///
/// This is the one thing neither side's own tests can see. `soulcore` proves
/// the file parses and lands sealed, and vitest proves the screen renders
/// counts, but only here is the file text carried across `invoke_handler` the
/// way an installed app carries it — and only here does the JSON that reaches
/// the WebView get searched for the sentences the export contained.
#[test]
fn an_export_crosses_the_ipc_as_counts_and_becomes_people() {
    let text = fixture("import/soul-import-v1/three_partners.jsonl");
    let shell = Shell::on(scratch());

    let prepared = shell
        .prepare_import("soul-import-v1", &text)
        .expect("a valid export prepares");
    let preview = prepared["preview"].clone();
    assert_eq!(preview["source"], json!("soul-import-v1"));
    assert_eq!(preview["participants"], json!(5));
    assert_eq!(preview["messages"], json!(16));
    assert_eq!(preview["writes_anything"], json!(false));

    let committed = shell.invoke("confirm_import", json!({
        "operationId": prepared["operation"]["operation_id"], "previewId": prepared["operation"]["preview_id"]
    })).expect("only the exact immutable preparation commits");
    let receipt = committed["operation"]["receipt"].clone();
    assert_eq!(receipt["contacts_created"], json!(5));
    assert_eq!(receipt["events_written"], json!(16));
    assert_eq!(receipt["evidence_written"], json!(15));
    assert_eq!(
        prepared["operation"]["preview"]["evidence_written"],
        json!(15)
    );
    assert_eq!(receipt["ties_rebuilt"], json!(4));

    let graph = shell.invoke("people_graph", json!({})).expect("a graph");
    assert_eq!(graph["people"].as_array().map(Vec::len), Some(5));
    // AC-08 over the IPC, and the half that would otherwise be vacuous: the
    // receipt's count of rebuilt ties is the number of edges the 人脉 page
    // actually draws, and every one of them cites rows that were resolved out
    // of the store. An edge with an empty `evidence` array is a claim about
    // somebody with nothing behind it.
    assert_eq!(
        graph["ties"].as_array().map(Vec::len),
        receipt["ties_rebuilt"].as_u64().map(|count| count as usize),
        "the graph draws a different number of ties than the receipt counted: {graph}",
    );
    assert_evidence_backed(&graph);

    let someone = graph["people"]
        .as_array()
        .expect("people")
        .iter()
        .filter(|person| {
            person["is_you"] != json!(true) && person["tie_count"].as_u64().unwrap_or(0) > 0
        })
        .max_by_key(|person| person["interaction_count"].as_u64().unwrap_or(0))
        .expect("the export has somebody in it");
    let contact_id = someone["contact_id"]
        .as_str()
        .expect("a contact id")
        .to_owned();
    let summary = shell
        .invoke("person_summary", json!({ "contactId": contact_id }))
        .expect("a summary");
    assert_eq!(summary["source"], json!("counts"));
    assert_eq!(summary["clinical_claim"], json!(false));
    assert_eq!(summary["contact_id"], json!(contact_id));
    assert!(
        summary["points"]
            .as_array()
            .is_some_and(|points| !points.is_empty()),
        "a summary with no points reached the WebView: {summary}",
    );

    // Nothing anybody wrote in that file came back across the IPC, on any of
    // the four answers the screen renders.
    let answered = format!("{preview}{receipt}{graph}{summary}");
    for line in text.lines().filter(|line| line.contains("\"text\"")) {
        let said = line
            .rsplit_once("\"text\":\"")
            .and_then(|(_, rest)| rest.split_once('"'))
            .map(|(said, _)| said)
            .expect("every message line carries a body");
        assert!(
            !answered.contains(said),
            "the IPC answered with something the export said: {said}",
        );
    }

    let _ = std::fs::remove_dir_all(&shell.directory);
}

/// What `result_missing_fields.json` calls its chats and its owner, copied
/// from `soulcore`'s `session_import.rs`. A personal chat's title is the other
/// person's name, so a refusal that named one would be a refusal that named
/// somebody — and this is the side that sees the JSON the WebView receives.
const NAMES_IN_THE_BROKEN_EXPORT: &[&str] = &[
    "缺 messages 的会话",
    "缺 id 的会话",
    "字段缺失的会话",
    "Roy",
];

/// Every message body a Telegram export contains, flattened the way the
/// adapter flattens it.
///
/// Read off the file rather than written out here, so the sweep below covers a
/// fixture that grew a message rather than the four somebody remembered.
fn telegram_bodies(text: &str) -> Vec<String> {
    let document: Value = serde_json::from_str(text).expect("the fixture is JSON");
    let mut bodies = Vec::new();
    for chat in document["chats"]["list"].as_array().expect("chats.list") {
        for message in chat["messages"].as_array().expect("messages") {
            let body = match &message["text"] {
                Value::String(said) => said.clone(),
                Value::Array(runs) => runs
                    .iter()
                    .filter_map(|run| run.as_str().or_else(|| run["text"].as_str()))
                    .collect(),
                _ => String::new(),
            };
            if !body.is_empty() {
                bodies.push(body);
            }
        }
    }
    assert!(bodies.len() >= 4, "the fixture went thin: {bodies:?}");
    bodies
}

/// AC-05 over the real IPC: the other format, all the way to people.
///
/// Both formats use the immutable preparation protocol. A parser or identity
/// refusal is a failing positive fixture, never a reason to skip this path.
#[test]
fn a_telegram_export_crosses_the_ipc_as_counts_and_becomes_people() {
    let text = fixture("import/telegram/result_basic.json");
    let shell = Shell::on(scratch());

    let prepared = shell
        .prepare_import("telegram-desktop", &text)
        .expect("a valid Telegram export prepares");
    let preview = prepared["preview"].clone();
    assert_eq!(preview["source"], json!("telegram-desktop"));
    assert_eq!(preview["participants"], json!(3));
    assert_eq!(preview["messages"], json!(6));
    assert_eq!(preview["owner_identified"], json!(true));
    assert_eq!(preview["writes_anything"], json!(false));
    assert_eq!(preview["messages_with_injection_markers"], json!(0));

    let committed = shell
        .invoke(
            "confirm_import",
            json!({
                "operationId": prepared["operation"]["operation_id"],
                "previewId": prepared["operation"]["preview_id"]
            }),
        )
        .expect("only the prepared Telegram export commits");
    let receipt = committed["operation"]["receipt"].clone();
    assert_eq!(committed["operation"]["source"], json!("telegram-desktop"));
    assert_eq!(receipt["contacts_created"], json!(3));
    assert_eq!(receipt["events_written"], json!(6));
    assert_eq!(receipt["ties_rebuilt"], json!(2));

    let graph = shell.invoke("people_graph", json!({})).expect("a graph");
    assert_eq!(graph["people"].as_array().map(Vec::len), Some(3));
    assert_eq!(graph["third_party_data_is_local_only"], json!(true));
    // AC-08 on the other format: the same two claims, so a Telegram import
    // that produced people and no defensible edges would be caught here
    // rather than left to the count above.
    assert_eq!(
        graph["ties"].as_array().map(Vec::len),
        receipt["ties_rebuilt"].as_u64().map(|count| count as usize),
        "the graph draws a different number of ties than the receipt counted: {graph}",
    );
    assert_evidence_backed(&graph);

    let someone = graph["people"]
        .as_array()
        .expect("people")
        .iter()
        .filter(|person| {
            person["is_you"] != json!(true) && person["tie_count"].as_u64().unwrap_or(0) > 0
        })
        .max_by_key(|person| person["interaction_count"].as_u64().unwrap_or(0))
        .expect("the export has somebody in it");
    let contact_id = someone["contact_id"]
        .as_str()
        .expect("a contact id")
        .to_owned();
    let summary = shell
        .invoke("person_summary", json!({ "contactId": contact_id }))
        .expect("a summary");
    assert_eq!(summary["source"], json!("counts"));
    assert_eq!(summary["clinical_claim"], json!(false));

    // Nothing anybody wrote in that export came back across the IPC, and
    // neither did the names the file carries: on a personal chat the title is
    // the other person's name, and `from` repeats it on every message.
    let answered = format!("{preview}{receipt}{graph}{summary}");
    for said in telegram_bodies(&text) {
        assert!(
            !answered.contains(&said),
            "the IPC answered with something the export said: {said}",
        );
    }
    for name in ["李 雷", "Wang Xiao", "@wang_xiao2", "Roy", "方案讨论组"] {
        assert!(
            !answered.contains(name),
            "the IPC answered with `{name}`, which is somebody: {graph}",
        );
    }

    let _ = std::fs::remove_dir_all(&shell.directory);
}

/// AC-05's failure half over the IPC: the refusal the 导入 page renders names
/// the fields and nobody.
///
/// `soulcore`'s `session_import.rs` makes the same claim about
/// `SessionRefusal`. What only this side can show is the JSON — Tauri
/// serializes the refusal itself, so a shell that wrapped it in a message of
/// its own, or that stringified the parser's error instead, would put a
/// personal chat's title on screen with every `soulcore` test still green.
#[test]
fn a_broken_telegram_export_is_refused_over_the_ipc_without_naming_a_partner() {
    let text = fixture("import/telegram/result_missing_fields.json");
    let shell = Shell::on(scratch());

    let refusal = shell
        .prepare_import("telegram-desktop", &text)
        .expect_err("the export is missing required fields");

    assert_eq!(refusal["reason_code"], json!("ROUTINE"));
    let explanation = refusal["explanation"]
        .as_str()
        .expect("the screen is handed something to render");
    assert!(
        explanation.contains("没有导入"),
        "a refusal has to say that nothing landed: {explanation}",
    );
    for field in ["messages", "date"] {
        assert!(
            explanation.contains(field),
            "the refusal does not say which field is missing: {explanation}",
        );
    }

    // The whole answer, not only the sentence: a name that reached the
    // WebView on any other field of the refusal is still a name on screen.
    let rendered = refusal.to_string();
    for name in NAMES_IN_THE_BROKEN_EXPORT {
        assert!(
            !rendered.contains(name),
            "the preparation repeated {name:?} out of the file: {refusal}",
        );
    }
    assert_eq!(
        shell.invoke("recent_import_operations", json!({})).unwrap(),
        json!([])
    );

    // A refused preparation creates neither a reservation nor domain data.
    let graph = shell.invoke("people_graph", json!({})).expect("a graph");
    assert_eq!(graph["people"], json!([]), "a refusal wrote somebody in");

    let _ = std::fs::remove_dir_all(&shell.directory);
}

/// Retired entry points cannot bypass identity and immutable preparation.
#[test]
fn the_import_argument_is_required_and_spelled_the_way_the_webview_spells_it() {
    let shell = Shell::on(scratch());
    for command in [
        "preview_soul_import_v1",
        "preview_telegram",
        "commit_soul_import_v1",
        "commit_telegram",
    ] {
        assert!(
            shell.invoke(command, json!({})).is_err(),
            "{command} imported from a missing argument, which would hide a renamed one",
        );
        let text = if command.ends_with("telegram") {
            fixture("import/telegram/result_basic.json")
        } else {
            fixture("import/soul-import-v1/valid_basic.jsonl")
        };
        let refusal = shell
            .invoke(command, json!({ "text": text }))
            .expect_err("even a valid export needs the modern preparation protocol");
        assert_eq!(refusal["reason_code"], json!("IMPORT_PREPARATION_REQUIRED"));
    }
    assert_eq!(
        shell.invoke("recent_import_operations", json!({})).unwrap(),
        json!([])
    );
    assert_eq!(
        shell.invoke("people_graph", json!({})).unwrap()["people"],
        json!([])
    );
}
