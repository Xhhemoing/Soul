//! Fixed synthetic replay through production Session APIs and a loopback mock.
//! No real input, endpoint configuration or answer text is accepted or emitted.

#[path = "s1_replay/cases.rs"]
mod cases;
#[path = "s1_replay/inputs.rs"]
mod inputs;
#[path = "s1_replay/metrics.rs"]
mod metrics;

use cases::Case;
use inputs::GenerationInput;
use serde::Serialize;
use serde_json::{json, Value};
use soul_draft::draft::{Degradation, Draft};
use soul_store_api::import::{ImportSourceKind, LegacyImportChoice};
use soul_testkit::MockLlm;
use soulcore::commands::draft::{DraftSource, ReplyIntent};
use soulcore::commands::session::*;
use std::io::{self, Write};
use std::time::{Instant, SystemTime, UNIX_EPOCH};

#[derive(Clone, Copy, PartialEq, Eq, Serialize)]
enum Condition {
    C0,
    C1,
    C2,
}
impl Condition {
    fn model(self) -> Option<&'static str> {
        if self == Self::C0 {
            None
        } else {
            Some("mock")
        }
    }
}
const CONDITIONS: [Condition; 3] = [Condition::C0, Condition::C1, Condition::C2];

// Finite codes only. Neither a source error nor an endpoint reply is an event.
struct Failure {
    code: &'static str,
    fallback: &'static str,
}
impl Failure {
    fn at(code: &'static str) -> Self {
        Self {
            code,
            fallback: "其他",
        }
    }
    fn generation(refusal: SessionRefusal) -> Self {
        let fallback = match refusal.reason_code.as_str() {
            "E1_NOT_CONFIGURED" => "端点未配置",
            "PLAN_HASH_MISMATCH" | "CAPABILITY_EXPIRED" | "CAPABILITY_REPLAYED" => "审批不匹配",
            code if code.starts_with("E1_") || code.starts_with("EGRESS_") => "网络拒绝",
            _ => "其他",
        };
        Self {
            code: "GENERATION_REFUSED",
            fallback,
        }
    }
}

fn now_ms() -> io::Result<u64> {
    let elapsed = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_err(|_| io::Error::other("clock unavailable"))?;
    u64::try_from(elapsed.as_millis()).map_err(|_| io::Error::other("clock out of range"))
}
fn emit(output: &mut impl Write, event: Value) -> io::Result<()> {
    serde_json::to_writer(&mut *output, &event)?;
    output.write_all(b"\n")?;
    output.flush()
}

fn generate(
    input: &GenerationInput,
    condition: Condition,
    endpoint: &MockLlm,
    directory: &std::path::Path,
) -> Result<Draft, Failure> {
    let mut session = Session::open(directory);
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
    // Every condition starts from the same imported prefix and stored voice.
    // No candidate output, reference, future turn, or supplied environment is
    // involved in building the profile or the explicit intent.
    session
        .set_voice("warmth", "warm")
        .map_err(|_| Failure::at("SESSION_UNAVAILABLE"))?;
    session
        .set_voice("register", "formal")
        .map_err(|_| Failure::at("SESSION_UNAVAILABLE"))?;
    if condition == Condition::C0 {
        session
            .draft_pasted(input.target)
            .map_err(Failure::generation)
    } else {
        session
            .configure_user_endpoint(EndpointConfiguration {
                url: endpoint.base_url(),
                model: "mock".to_owned(),
                timeout_secs: 30,
                key_update: EndpointKeyUpdate::Clear,
            })
            .map_err(|_| Failure {
                code: "ENDPOINT_SETUP_FAILED",
                fallback: "端点未配置",
            })?;
        let plan = if condition == Condition::C1 {
            // Omitted intent means the current production AnswerOnly default;
            // Some(true) grants only this one fixed synthetic target turn.
            session
                .prepare_draft(input.target, Some(true))
                .map_err(|_| Failure::at("PREPARE_REFUSED"))?
        } else {
            let mut conversations = session
                .list_conversations(&ConversationsRequest::default())
                .map_err(|_| Failure::at("SOURCE_UNAVAILABLE"))?
                .conversations;
            if conversations.len() != 1 {
                return Err(Failure::at("SOURCE_UNAVAILABLE"));
            }
            let conversation = conversations.remove(0).conversation;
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
            let target_event_id = timeline
                .messages
                .last()
                .ok_or_else(|| Failure::at("SOURCE_UNAVAILABLE"))?
                .event_id;
            let selection = session
                .select_conversation_segment(&ConversationSegmentRequest {
                    conversation,
                    target_event_id,
                    preceding: Some(3),
                })
                .map_err(|_| Failure::at("SOURCE_UNAVAILABLE"))?;
            if selection.message_count != 4
                || selection
                    .messages
                    .last()
                    .map(|message| message.body.as_str())
                    != Some(input.target)
            {
                return Err(Failure::at("SOURCE_UNAVAILABLE"));
            }
            let intent = ReplyIntent::new(input.kind, input.note)
                .map_err(|_| Failure::at("PREPARE_REFUSED"))?;
            session
                .prepare_conversation_draft(&ConversationDraftRequest {
                    selection_id: selection.selection_id,
                    include_original: true,
                    intent: Some(intent),
                })
                .map_err(|_| Failure::at("PREPARE_REFUSED"))?
        };
        session
            .generate_draft(&plan.approval())
            .map_err(Failure::generation)
    }
}

fn result_event(
    run_id: &str,
    case: &Case,
    condition: Condition,
    elapsed_ms: u64,
    result: Result<Draft, Failure>,
) -> io::Result<Value> {
    let (outcome, actual_source, fallback, reason, auto_metrics) = match result {
        Ok(draft) => {
            let source = match draft.source {
                DraftSource::ToneTemplate => "template",
                DraftSource::UserEndpoint => "endpoint",
            };
            let (fallback, reason) = match draft.degraded {
                None => ("无", None),
                Some(Degradation::ReplyUnreadable) => ("回复不可读", Some("REPLY_UNREADABLE")),
                Some(Degradation::ReplyEmpty) => ("回复为空", Some("REPLY_EMPTY")),
                Some(Degradation::ReplyClinical) => ("其他", Some("REPLY_CLINICAL")),
            };
            (
                "generated",
                source,
                fallback,
                reason,
                Some(metrics::compare(&draft.text, case.reference)),
            )
        }
        Err(failure) => (
            "not_generated",
            "none",
            if condition == Condition::C0 {
                "无"
            } else {
                failure.fallback
            },
            Some(failure.code),
            None,
        ),
    };
    let applicable = condition != Condition::C0;
    Ok(json!({
        "type":"result", "run_id":run_id, "at_ms":now_ms()?,
        "case_id":case.input.id, "condition":condition, "model":condition.model(),
        "outcome":outcome, "actual_source":actual_source,
        "fallback_reason":fallback, "reason_code":reason,
        "generation_elapsed_ms":elapsed_ms,
        "usage_state":if applicable {"unknown"} else {"not_applicable"},
        "cost_usd":{"state":if applicable {"unknown"} else {"not_applicable"},"value":null},
        "auto_metrics":auto_metrics
    }))
}

fn run_mock(output: &mut impl Write) -> io::Result<()> {
    let run_id = uuid::Uuid::now_v7().to_string();
    let cases = cases::fixed_cases();
    let slots: Vec<_> = cases
        .iter()
        .flat_map(|case| {
            CONDITIONS.map(|condition| {
                json!({
                    "case_id":case.input.id,"condition":condition,"model":condition.model()
                })
            })
        })
        .collect();
    emit(
        output,
        json!({
            "type":"manifest","run_id":run_id,"at_ms":now_ms()?,
            "format_version":1,"synthetic_only":true,"mode":"synthetic_mock",
            "cases":cases.iter().map(|case|case.input.id).collect::<Vec<_>>(),
            "models":["mock"],"slots":slots
        }),
    )?;
    let endpoint = MockLlm::start().map_err(|_| io::Error::other("mock unavailable"))?;
    endpoint.set_reply(cases::MOCK_REPLY);
    for case in &cases {
        for condition in CONDITIONS {
            emit(
                output,
                json!({
                    "type":"started","run_id":run_id,"at_ms":now_ms()?,
                    "case_id":case.input.id,"condition":condition,"model":condition.model()
                }),
            )?;
            let started = Instant::now();
            let directory = tempfile::tempdir();
            let result = match &directory {
                Ok(directory) => generate(&case.input, condition, &endpoint, directory.path()),
                Err(_) => Err(Failure::at("SESSION_UNAVAILABLE")),
            };
            let elapsed = u64::try_from(started.elapsed().as_millis())
                .map_err(|_| io::Error::other("elapsed out of range"))?;
            emit(
                output,
                result_event(&run_id, case, condition, elapsed, result)?,
            )?;
            // Preserve the actual generation result even if later cleanup
            // fails; then end without finished rather than overwriting it.
            if let Ok(directory) = directory {
                directory.close()?;
            }
        }
    }
    emit(
        output,
        json!({"type":"finished","run_id":run_id,"at_ms":now_ms()?}),
    )
}

fn main() {
    // This tool has no live mode, input filename, stdin prompt or environment
    // based endpoint. The only socket originates from MockLlm::start above.
    if std::env::args_os().len() != 1 {
        eprintln!("SYNTHETIC_REPLAY_NO_ARGUMENTS");
        std::process::exit(1);
    }
    if run_mock(&mut io::stdout().lock()).is_err() {
        eprintln!("SYNTHETIC_REPLAY_FAILED");
        std::process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fixed_manifest_and_results_preserve_all_twenty_four_unrated_slots() {
        let mut output = Vec::new();
        super::run_mock(&mut output).unwrap();
        let events: Vec<serde_json::Value> = String::from_utf8(output)
            .unwrap()
            .lines()
            .map(|line| serde_json::from_str(line).unwrap())
            .collect();
        assert_eq!(events[0]["type"], "manifest");
        assert_eq!(events[0]["cases"].as_array().unwrap().len(), 8);
        assert_eq!(events[0]["slots"].as_array().unwrap().len(), 24);
        assert_eq!(events.iter().filter(|e| e["type"] == "started").count(), 24);
        assert_eq!(events.iter().filter(|e| e["type"] == "result").count(), 24);
        assert_eq!(events.last().unwrap()["type"], "finished");
        for result in events.iter().filter(|e| e["type"] == "result") {
            assert_eq!(result["outcome"], "generated");
            assert!(result.get("text").is_none());
            assert!(result.get("reference_reply").is_none());
            assert!(result.get("content_acceptable").is_none());
            assert!(result.get("severe_error").is_none());
            assert!(result.get("edit_ratio").is_none());
            assert!(result["auto_metrics"].is_object());
        }
    }

    fn generate_wire(input: &GenerationInput, condition: Condition, endpoint: &MockLlm) -> Draft {
        let directory = tempfile::tempdir().unwrap();
        match generate(input, condition, endpoint, directory.path()) {
            Ok(draft) => draft,
            Err(failure) => panic!("fixed synthetic generation failed: {}", failure.code),
        }
    }

    fn wire_without_generated_nonce(body: &str) -> Value {
        let mut wire: Value = serde_json::from_str(body).unwrap();
        let user = wire["messages"][1]["content"].as_str().unwrap();
        let nonce = user
            .lines()
            .next()
            .unwrap()
            .strip_prefix("<<<CURRENT_OWNER_")
            .unwrap()
            .strip_suffix(">>>")
            .unwrap();
        wire["messages"][1]["content"] = Value::String(user.replace(nonce, "PREPARED_BOUNDARY"));
        wire
    }

    #[test]
    fn actual_wire_excludes_reference_and_future_and_c1_retains_target_original() {
        let endpoint = MockLlm::start().unwrap();
        endpoint.set_reply(cases::MOCK_REPLY);
        let case = cases::fixed_cases().remove(0);
        let mut changed = case.clone();
        changed.reference = "隐藏参考哨兵只用于比较，不得作为生成输入。";
        changed.future = "未来消息哨兵只用于隔离反例，不得被导入。";
        assert!(case.input == changed.input);
        for condition in [Condition::C1, Condition::C2] {
            let draft = generate_wire(&case.input, condition, &endpoint);
            let second = generate_wire(&changed.input, condition, &endpoint);
            assert_eq!(draft.text, second.text);
            assert_eq!(draft.text, cases::MOCK_REPLY);
            let requests = endpoint.requests();
            let first = wire_without_generated_nonce(&requests[requests.len() - 2].body);
            let last = wire_without_generated_nonce(&requests[requests.len() - 1].body);
            assert_eq!(
                first, last,
                "changing only references cannot change generation material"
            );
            let material = first["messages"][1]["content"].as_str().unwrap();
            assert!(material.contains(case.input.target));
            assert!(!material.contains(soul_policy::redactor::THIRD_PARTY_PLACEHOLDER));
            for private in [
                case.reference,
                case.future,
                changed.reference,
                changed.future,
            ] {
                assert!(!material.contains(private));
            }
            let (current, history) = material
                .split_once("<<<QUOTED_HISTORY_PREPARED_BOUNDARY>>>")
                .unwrap();
            assert!(current.contains("kind: answer_only"));
            assert!(history.contains(case.input.target));
            assert!(!current.contains(case.input.target));
            if condition == Condition::C2 {
                assert!(history.contains(case.input.owner_history));
                assert!(history.contains(case.input.peer_history));
                assert!(history.contains(case.input.owner_followup));
            } else {
                assert!(!history.contains(case.input.owner_history));
            }
        }
        let before = endpoint.request_count();
        let local = generate_wire(&case.input, Condition::C0, &endpoint);
        assert_eq!(local.source, DraftSource::ToneTemplate);
        assert_eq!(endpoint.request_count(), before);
    }

    #[test]
    fn real_degradation_and_origin_refusal_keep_distinct_source_and_failure_codes() {
        let endpoint = MockLlm::start().unwrap();
        let elsewhere = MockLlm::start().unwrap();
        let case = cases::fixed_cases().remove(0);
        endpoint.set_reply("");
        let draft = generate_wire(&case.input, Condition::C1, &endpoint);
        let degraded = result_event("synthetic-run", &case, Condition::C1, 1, Ok(draft)).unwrap();
        assert_eq!(degraded["outcome"], "generated");
        assert_eq!(degraded["actual_source"], "template");
        assert_eq!(degraded["reason_code"], "REPLY_EMPTY");
        assert_eq!(degraded["fallback_reason"], "回复为空");
        endpoint.set_redirect(elsewhere.chat_completions_url());
        let directory = tempfile::tempdir().unwrap();
        let refused = generate(&case.input, Condition::C1, &endpoint, directory.path());
        assert!(refused.is_err());
        let refused = result_event("synthetic-run", &case, Condition::C1, 2, refused).unwrap();
        assert_eq!(refused["outcome"], "not_generated");
        assert_eq!(refused["actual_source"], "none");
        assert_eq!(refused["reason_code"], "GENERATION_REFUSED");
        assert_eq!(refused["fallback_reason"], "网络拒绝");
        assert!(refused["auto_metrics"].is_null());
        assert_eq!(elsewhere.request_count(), 0);
        let local_failure = result_event(
            "synthetic-run",
            &case,
            Condition::C0,
            0,
            Err(Failure::at("SESSION_UNAVAILABLE")),
        )
        .unwrap();
        assert_eq!(local_failure["fallback_reason"], "无");
        assert_eq!(local_failure["usage_state"], "not_applicable");
    }
}
