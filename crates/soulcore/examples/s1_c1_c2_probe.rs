//! Opt-in fixed synthetic C1/C2 observation through the production Session.
//! C2 changes both context and preset intent; this is not a context ablation.
#[path = "s1_replay/cases.rs"]
#[cfg(test)]
mod cases;
#[path = "s1_replay/inputs.rs"]
mod inputs;
#[path = "s1_c1_c2_probe/tests.rs"]
#[cfg(test)]
mod tests;

use inputs::GenerationInput;
use serde::Serialize;
use serde_json::{json, Value};
use soul_draft::draft::Draft;
use soul_draft::draft::{Degradation, DraftSource};
use soul_policy::e1::BearerKey;
use soul_policy::net_guard::Origin;
use soul_store_api::import::{ImportSourceKind, LegacyImportChoice};
use soulcore::commands::draft::{E1DraftPlan, ReplyIntent, ReplyIntentKind};
use soulcore::commands::session::*;
use std::io::{self, Write};
use std::time::{Duration, Instant};
use zeroize::Zeroizing;

const ENDPOINT_ENV: &str = "SOUL_SYNTHETIC_PROBE_ENDPOINT";
const MODEL_ENV: &str = "SOUL_SYNTHETIC_PROBE_MODEL";
const START_BUDGET: Duration = Duration::from_secs(15 * 60);

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
enum Condition {
    C1,
    C2,
}
const CONDITIONS: [Condition; 2] = [Condition::C1, Condition::C2];

#[derive(Debug)]
struct Failure {
    code: &'static str,
    unknown: bool,
}
impl Failure {
    fn at(code: &'static str) -> Self {
        Self {
            code,
            unknown: false,
        }
    }
    fn generation(refusal: SessionRefusal) -> Self {
        // Never forward explanations, transport strings or endpoint payloads.
        // ROUTINE is ambiguous across transport/worker/store failures. It is
        // not proof that a dispatched request cost nothing or never ran.
        match refusal.reason_code.as_str() {
            "E1_CROSS_ORIGIN_REDIRECT" => Self::at("E1_CROSS_ORIGIN_REDIRECT"),
            "E1_RESPONSE_TOO_LARGE" => Self::at("E1_RESPONSE_TOO_LARGE"),
            "E1_NOT_CONFIGURED" => Self::at("E1_NOT_CONFIGURED"),
            "E1_ORIGIN_MISMATCH" => Self::at("E1_ORIGIN_MISMATCH"),
            "PLAN_HASH_MISMATCH" => Self::at("PLAN_HASH_MISMATCH"),
            "TOKEN_EXPIRED" => Self::at("TOKEN_EXPIRED"),
            "TOKEN_REPLAYED" => Self::at("TOKEN_REPLAYED"),
            "ROUTINE" => Self {
                code: "ROUTINE",
                unknown: true,
            },
            _ => Self {
                code: "GENERATION_TERMINAL_UNKNOWN",
                unknown: true,
            },
        }
    }
}
struct Attempt {
    result: Result<Draft, Failure>,
    endpoint_cleared: bool,
    scratch_removed: bool,
}
fn manifest(model: &str, endpoint_origin: &str) -> Value {
    let slots: Vec<_> = inputs::fixed_inputs()
        .iter()
        .flat_map(|input| {
            CONDITIONS
                .map(|condition| json!({"case_id":input.id,"condition":condition,"model":model}))
        })
        .collect();
    json!({"type":"manifest","format_version":1,"synthetic_only":true,
        "model":model,"endpoint_origin":endpoint_origin,"planned":16,"slots":slots,
        "profile":"default_neutral_empty","comparison":"context_and_preset_intent",
        "start_budget_seconds":START_BUDGET.as_secs(),"usage_state":"unknown",
        "cost_usd":{"state":"unknown","value":null},"semantic_review":"pending"})
}

// Work on decoded JSON strings, including map keys. Serializing before the
// check can hide credentials containing e.g. '/' behind JSON escaping.
fn suppress_secret(value: &mut Value, credential: &str) -> bool {
    match value {
        Value::String(text) if !credential.is_empty() && text.contains(credential) => {
            *value = Value::Null;
            true
        }
        Value::Array(values) => values.iter_mut().fold(false, |found, value| {
            suppress_secret(value, credential) | found
        }),
        Value::Object(values) => {
            let old = std::mem::take(values);
            let mut found = false;
            for (key, mut value) in old {
                if !credential.is_empty() && key.contains(credential) {
                    found = true;
                    continue;
                }
                found |= suppress_secret(&mut value, credential);
                values.insert(key, value);
            }
            found
        }
        _ => false,
    }
}
fn safe_emit(output: &mut impl Write, mut event: Value, credential: &str) -> io::Result<bool> {
    let suppressed = suppress_secret(&mut event, credential);
    if suppressed {
        if let Some(object) = event.as_object_mut() {
            if credential.is_empty() || !"observation_suppressed".contains(credential) {
                object.insert("observation_suppressed".to_owned(), json!(true));
            }
        }
    }
    serde_json::to_writer(&mut *output, &event)?;
    output.write_all(b"\n")?;
    output.flush()?;
    Ok(!suppressed)
}

type Observer<'a> =
    dyn FnMut(&E1DraftPlan, Option<&ConversationSegmentView>) -> io::Result<()> + 'a;

fn attempt(
    input: &GenerationInput,
    condition: Condition,
    configure: &mut impl FnMut(&mut Session) -> Result<(), Failure>,
    observe: &mut Observer<'_>,
) -> Attempt {
    let directory = match tempfile::tempdir() {
        Ok(directory) => directory,
        Err(_) => {
            return Attempt {
                result: Err(Failure::at("SCRATCH_UNAVAILABLE")),
                endpoint_cleared: true,
                scratch_removed: true,
            }
        }
    };
    let mut session = Session::open(directory.path());
    let result = generate(&mut session, input, condition, configure, observe);
    // Always attempt both cleanup steps, even after prepare/dispatch failure.
    // Production stores only DPAPI ciphertext; clearing removes that setting
    // and revokes transport before Session and the encrypted store are dropped.
    let endpoint_cleared = session.clear_user_endpoint().is_ok();
    drop(session);
    let scratch_removed = directory.close().is_ok();
    Attempt {
        result,
        endpoint_cleared,
        scratch_removed,
    }
}

fn generate(
    session: &mut Session,
    input: &GenerationInput,
    condition: Condition,
    configure: &mut impl FnMut(&mut Session) -> Result<(), Failure>,
    observe: &mut Observer<'_>,
) -> Result<Draft, Failure> {
    if !session.status().store_opened {
        return Err(Failure::at("SESSION_UNAVAILABLE"));
    }
    let work = session
        .begin_import_prepare(
            inputs::import_prefix(input),
            ImportSourceKind::SoulImportV1,
            None,
            LegacyImportChoice::Reject,
        )
        .map_err(|_| Failure::at("IMPORT_FAILED"))?;
    let preview = session
        .complete_import_prepare(work.execute())
        .map_err(|_| Failure::at("IMPORT_FAILED"))?;
    let work = session
        .begin_import(
            &preview.operation.operation_id.to_string(),
            &preview.operation.preview_id.to_string(),
        )
        .map_err(|_| Failure::at("IMPORT_FAILED"))?;
    session
        .complete_import(work.execute())
        .map_err(|_| Failure::at("IMPORT_FAILED"))?;
    // No set_voice/profile correction or reference/future material is used.
    configure(session)?;
    let mut selected = None;
    let plan = match condition {
        Condition::C1 => session
            .prepare_draft(input.target, Some(true))
            .map_err(|_| Failure::at("PREPARE_REFUSED"))?,
        Condition::C2 => {
            let mut listed = session
                .list_conversations(&ConversationsRequest::default())
                .map_err(|_| Failure::at("SOURCE_UNAVAILABLE"))?;
            if listed.conversations.len() != 1 || listed.next_cursor.is_some() {
                return Err(Failure::at("SOURCE_UNAVAILABLE"));
            }
            let conversation = listed.conversations.remove(0).conversation;
            let timeline = session
                .conversation_timeline(&ConversationTimelineRequest {
                    conversation: conversation.clone(),
                    after_event_id: None,
                    limit: None,
                })
                .map_err(|_| Failure::at("SOURCE_UNAVAILABLE"))?;
            if timeline.messages.len() != 4 || timeline.next_after_event_id.is_some() {
                return Err(Failure::at("SOURCE_UNAVAILABLE"));
            }
            let target_event_id = timeline.messages[3].event_id;
            let selection = session
                .select_conversation_segment(&ConversationSegmentRequest {
                    conversation,
                    target_event_id,
                    preceding: Some(3),
                })
                .map_err(|_| Failure::at("SOURCE_UNAVAILABLE"))?;
            let expected = [
                input.owner_history,
                input.peer_history,
                input.owner_followup,
                input.target,
            ];
            if selection.message_count != 4
                || selection.messages.len() != 4
                || selection.target_event_id != target_event_id
                || !selection
                    .messages
                    .iter()
                    .zip(expected)
                    .all(|(message, text)| message.body == text)
            {
                return Err(Failure::at("SOURCE_UNAVAILABLE"));
            }
            let intent = ReplyIntent::new(input.kind, input.note)
                .map_err(|_| Failure::at("PREPARE_REFUSED"))?;
            let plan = session
                .prepare_conversation_draft(&ConversationDraftRequest {
                    selection_id: selection.selection_id,
                    include_original: true,
                    intent: Some(intent),
                })
                .map_err(|_| Failure::at("PREPARE_REFUSED"))?;
            selected = Some(selection);
            plan
        }
    };
    // Observe the actual held value, not a reconstructed prompt or envelope.
    observe(&plan, selected.as_ref()).map_err(|_| Failure::at("OBSERVATION_FAILED"))?;
    session
        .generate_draft(&plan.approval())
        .map_err(Failure::generation)
}

fn intent_name(kind: ReplyIntentKind) -> &'static str {
    match kind {
        ReplyIntentKind::Accept => "accept",
        ReplyIntentKind::Decline => "decline",
        ReplyIntentKind::Defer => "defer",
        ReplyIntentKind::AnswerOnly => "answer_only",
        ReplyIntentKind::Custom => "custom",
    }
}

fn result_event(result: Result<Draft, Failure>) -> Value {
    match result {
        Ok(draft) => {
            let source = match draft.source {
                DraftSource::UserEndpoint => "endpoint",
                DraftSource::ToneTemplate => "template",
            };
            let (reason, fallback) = match draft.degraded {
                None => (None, "none"),
                Some(Degradation::ReplyEmpty) => (Some("REPLY_EMPTY"), "reply_empty"),
                Some(Degradation::ReplyUnreadable) => {
                    (Some("REPLY_UNREADABLE"), "reply_unreadable")
                }
                Some(Degradation::ReplyClinical) => (Some("REPLY_CLINICAL"), "reply_clinical"),
            };
            json!({"type":"result","outcome":"generated","actual_source":source,
                "reason_code":reason,"fallback_reason":fallback,"text":draft.text})
        }
        Err(failure) => {
            json!({"type":"result","outcome":if failure.unknown {"unknown"} else {"not_generated"},
            "actual_source":if failure.unknown {"unknown"} else {"none"},
            "reason_code":failure.code,"fallback_reason":null,"text":null})
        }
    }
}

fn annotate(mut event: Value, id: &str, condition: Condition, model: &str, run_id: &str) -> Value {
    let object = event.as_object_mut().expect("fixed event object");
    object.insert("case_id".to_owned(), json!(id));
    object.insert("condition".to_owned(), json!(condition));
    object.insert("model".to_owned(), json!(model));
    object.insert("run_id".to_owned(), json!(run_id));
    object.insert("usage_state".to_owned(), json!("unknown"));
    object.insert(
        "cost_usd".to_owned(),
        json!({"state":"unknown","value":null}),
    );
    event
}

fn run_batch(
    output: &mut impl Write,
    model: &str,
    endpoint_origin: &str,
    credential: &str,
    budget: Duration,
    configure: &mut impl FnMut(&mut Session) -> Result<(), Failure>,
) -> io::Result<()> {
    run_batch_using(
        output,
        model,
        endpoint_origin,
        credential,
        budget,
        &mut |input, condition, observe| attempt(input, condition, configure, observe),
    )
}

fn run_batch_using(
    output: &mut impl Write,
    model: &str,
    endpoint_origin: &str,
    credential: &str,
    budget: Duration,
    invoke: &mut impl FnMut(&GenerationInput, Condition, &mut Observer<'_>) -> Attempt,
) -> io::Result<()> {
    let run_id = uuid::Uuid::now_v7().to_string();
    let mut header = manifest(model, endpoint_origin);
    header["run_id"] = json!(run_id);
    safe_emit(output, header, credential)?;
    let start = Instant::now();
    let mut stop = None;
    let mut started = 0;
    let mut outcomes = [0usize; 4]; // generated, not_generated, unknown, not_started
    for input in inputs::fixed_inputs() {
        for condition in CONDITIONS {
            if stop.is_none() && start.elapsed() >= budget {
                stop = Some("START_BUDGET_EXHAUSTED");
            }
            if let Some(reason) = stop {
                outcomes[3] += 1;
                safe_emit(
                    output,
                    annotate(
                        json!({"type":"result","outcome":"not_started","actual_source":"none","reason_code":reason}),
                        input.id,
                        condition,
                        model,
                        &run_id,
                    ),
                    credential,
                )?;
                continue;
            }
            // This flushed durable intent precedes Session setup and dispatch.
            safe_emit(
                output,
                annotate(
                    json!({"type":"started","outcome":"started"}),
                    input.id,
                    condition,
                    model,
                    &run_id,
                ),
                credential,
            )?;
            started += 1;
            let began = Instant::now();
            let mut preview_suppressed = false;
            let attempt = invoke(&input, condition, &mut |plan, _selected| {
                let safe = safe_emit(
                    output,
                    annotate(
                        json!({"type":"prepared","body_preview":plan.body_preview,"intent":if condition == Condition::C1 {"answer_only"} else {intent_name(input.kind)}}),
                        input.id,
                        condition,
                        model,
                        &run_id,
                    ),
                    credential,
                )?;
                preview_suppressed |= !safe;
                // A contaminated preview is not dispatched.
                if safe {
                    Ok(())
                } else {
                    Err(io::Error::other("observation suppressed"))
                }
            });
            let mut event = result_event(attempt.result);
            match event["outcome"].as_str() {
                Some("generated") => outcomes[0] += 1,
                Some("unknown") => {
                    outcomes[2] += 1;
                    stop = Some("STOPPED_AFTER_UNKNOWN");
                }
                _ => outcomes[1] += 1,
            }
            event["elapsed_ms"] = json!(began.elapsed().as_millis());
            let safe = safe_emit(
                output,
                annotate(event, input.id, condition, model, &run_id),
                credential,
            )?;
            if !safe || preview_suppressed {
                stop = Some("STOPPED_AFTER_CREDENTIAL_ECHO");
            }
            safe_emit(
                output,
                annotate(
                    json!({"type":"cleanup","endpoint_cleared":attempt.endpoint_cleared,"scratch_removed":attempt.scratch_removed}),
                    input.id,
                    condition,
                    model,
                    &run_id,
                ),
                credential,
            )?;
            if !attempt.endpoint_cleared || !attempt.scratch_removed {
                stop = Some("STOPPED_AFTER_CLEANUP_FAILURE");
            }
        }
    }
    safe_emit(
        output,
        json!({"type":"finished","run_id":run_id,"model":model,"planned":16,"started":started,
        "generated":outcomes[0],"not_generated":outcomes[1],"unknown":outcomes[2],"not_started":outcomes[3],
        "usage_state":"unknown","cost_usd":{"state":"unknown","value":null},"semantic_review":"pending"}),
        credential,
    )?;
    Ok(())
}

fn selected_model(arguments: &[String], model: Option<String>) -> Result<String, Failure> {
    if arguments != ["--run-synthetic-endpoint"] {
        return Err(Failure::at("EXPLICIT_OPT_IN_REQUIRED"));
    }
    match model.as_deref() {
        Some("gpt-6.1-sol" | "gpt-6-luna") => Ok(model.expect("validated model")),
        _ => Err(Failure::at("MODEL_NOT_ALLOWLISTED")),
    }
}

fn selected_endpoint(endpoint: Option<String>) -> Result<String, Failure> {
    let supplied = endpoint.ok_or_else(|| Failure::at("ENDPOINT_REQUIRED"))?;
    let origin = Origin::parse(&supplied).map_err(|_| Failure::at("INVALID_ENDPOINT"))?;
    if origin.scheme() != "https" || origin.host() != "api.xhh.cloudns.be" || origin.port() != 443 {
        return Err(Failure::at("ENDPOINT_NOT_ALLOWLISTED"));
    }
    // Match production configure_user_endpoint: paths such as /v1 are not
    // transport routing overrides. Production appends its fixed chat path.
    Ok(origin.to_string())
}

fn real_run(output: &mut impl Write) -> Result<(), Failure> {
    let arguments: Vec<_> = std::env::args().skip(1).collect();
    let model = selected_model(&arguments, std::env::var(MODEL_ENV).ok())?;
    let endpoint_origin = selected_endpoint(std::env::var(ENDPOINT_ENV).ok())?;
    // Only the exact allowlisted runtime origin is accepted. No material file
    // or target override exists. Bearer plaintext never enters argv, a file,
    // a log, Debug output or an error string.
    let mut line = Zeroizing::new(String::new());
    io::stdin()
        .read_line(&mut line)
        .map_err(|_| Failure::at("STDIN_UNAVAILABLE"))?;
    let key = BearerKey::new(line.trim_end_matches(['\r', '\n']).to_owned())
        .map_err(|_| Failure::at("INVALID_CREDENTIAL"))?;
    drop(line);
    run_batch(
        output,
        &model,
        &endpoint_origin,
        key.expose(),
        START_BUDGET,
        &mut |session| {
            session
                .configure_user_endpoint(EndpointConfiguration {
                    url: endpoint_origin.clone(),
                    model: model.clone(),
                    timeout_secs: 60,
                    key_update: EndpointKeyUpdate::Replace { value: key.clone() },
                })
                .map(|_| ())
                .map_err(|_| Failure::at("ENDPOINT_SETUP_FAILED"))
        },
    )
    .map_err(|_| Failure::at("OUTPUT_FAILED"))
}

fn main() {
    // Unexpected panics may otherwise print endpoint-derived strings. Started
    // without a terminal result remains unknown; this hook invents no result.
    std::panic::set_hook(Box::new(|_| {
        let _ = writeln!(
            io::stderr(),
            "synthetic probe interrupted; unfinished started slots are unknown"
        );
    }));
    if let Err(failure) = real_run(&mut io::stdout().lock()) {
        let _ = safe_emit(
            &mut io::stdout().lock(),
            json!({"type":"probe_failed","reason_code":failure.code,"usage_state":"unknown","cost_usd":{"state":"unknown","value":null}}),
            "",
        );
        std::process::exit(2);
    }
}
