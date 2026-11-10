//! D124-only local evaluator. Only the explicit metadata audit file is opened.
//! Generation uses the production Drafter/redactor/E1 serializer; egress owns sockets.

#[path = "soul_eval_bridge/audit.rs"]
mod audit;

use serde::Deserialize;
use serde_json::{json, Value};
use soul_draft::{BodyFacts, DraftRequest, DraftSource, Drafter, ProfileBrief};
use soul_policy::e1::{BearerKey, E1Purpose, E1RequestPlan};
use soul_policy::net_guard::{EgressConfig, NetGuard, Origin};
use soul_policy::redactor::{ExemptionRequest, KnownIdentifiers, Redactor};
use soulcore::capabilities::prepare_approved;
use soulcore::commands::policy::E1Refusal;
use std::io::{Read, Write};
use zeroize::Zeroizing;

// The author supplies the URL on each invocation. Compare the parsed origin
// with D124's host, rather than introducing a built-in network destination.
const D124_HOST: &str = "api.xhh.cloudns.be";
const GENERATOR: &str = "gpt-6.1-sol";
const JUDGE: &str = "gpt-6-sol";
const MAX_INPUT_BYTES: u64 = 1024 * 1024;
// Reserve visible UTF-8 bytes (a conservative local token estimate), output
// limit and ample gateway overhead. Unknown usage or an exceeded reservation
// stops the client; this margin is not a claim about the provider's tokenizer.
const GATEWAY_TOKEN_MARGIN: usize = 65_536;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Input {
    #[serde(default)]
    id: String,
    #[serde(default)]
    audit_path: String,
    operation: String,
    material: Value,
    authorized_d124: bool,
    completion_limit: u32,
    names: Vec<String>,
    accounts: Vec<String>,
}

fn endpoint(synthetic: Option<&str>, configured: Option<&str>) -> Result<String, &'static str> {
    if let Some(value) = synthetic {
        let origin = Origin::parse(value).map_err(|_| "INVALID_SYNTHETIC_ORIGIN")?;
        if !origin.is_loopback() {
            return Err("INVALID_SYNTHETIC_ORIGIN");
        }
        Ok(value.to_owned())
    } else if let Some(value) = configured {
        let origin = Origin::parse(value).map_err(|_| "ORIGIN_REFUSED")?;
        if origin != Origin::new("https", D124_HOST, 443) || value != format!("{origin}/v1") {
            return Err("ORIGIN_REFUSED");
        }
        Ok(value.to_owned())
    } else {
        Err("ENDPOINT_REQUIRED")
    }
}

fn redact_material(value: &Value, redactor: &Redactor) -> Value {
    match value {
        Value::String(text) => Value::String(redactor.scrub_identifiers(text)),
        Value::Array(items) => {
            Value::Array(items.iter().map(|v| redact_material(v, redactor)).collect())
        }
        Value::Object(items) => Value::Object(
            items
                .iter()
                .map(|(key, value)| {
                    (
                        redactor.scrub_identifiers(key),
                        redact_material(value, redactor),
                    )
                })
                .collect(),
        ),
        _ => value.clone(),
    }
}

fn operation_spec(operation: &str) -> Result<(E1Purpose, &'static str), &'static str> {
    Ok(match operation {
        "draft" => (E1Purpose::Draft, GENERATOR),
        "blind" => (E1Purpose::EvaluationBlind, JUDGE),
        "blind_second" => (E1Purpose::EvaluationBlind, GENERATOR),
        "quality" => (E1Purpose::EvaluationQuality, JUDGE),
        "extract" => (E1Purpose::EvaluationClaims, JUDGE),
        "verify" => (E1Purpose::EvaluationVerify, JUDGE),
        _ => return Err("INVALID_OPERATION"),
    })
}

fn identifiers(input: &Input) -> KnownIdentifiers {
    let mut identifiers = KnownIdentifiers::new();
    for value in &input.names {
        identifiers.add_name(value);
    }
    for value in &input.accounts {
        identifiers.add_account(value);
    }
    identifiers
}

fn prepare(
    input: &Input,
    destination: &str,
) -> Result<(E1RequestPlan, Drafter, DraftRequest), &'static str> {
    if !input.authorized_d124 {
        return Err("APPROVAL_REFUSED");
    }
    let (purpose, model) = operation_spec(&input.operation)?;
    if input.names.len() > 512 || input.accounts.len() > 512 {
        return Err("IDENTIFIERS_OVER_LIMIT");
    }
    let drafter = Drafter::new(Redactor::new(identifiers(input)), model);
    // Scrub string leaves and keys before JSON escaping, then use the same production
    // redactor again on the assembled paste. Escaping cannot hide identifiers.
    let material = serde_json::to_string(&redact_material(&input.material, drafter.redactor()))
        .map_err(|_| "INVALID_MATERIAL")?;
    let request = DraftRequest::from_paste(ProfileBrief::neutral(), &material);
    // D124's scoped original-text grant is consumed for this quoted turn.
    // The separate exact-plan dispatch approval is consumed only on dispatch.
    let turn_id = *request
        .third_party_turn_ids()
        .first()
        .ok_or("INVALID_MATERIAL")?;
    let grant = ExemptionRequest::for_turn(turn_id).confirm(input.authorized_d124);
    let body = drafter
        .redact(&request, grant)
        .map_err(|_| "REDACTION_REFUSED")?;
    let guard =
        NetGuard::new(EgressConfig::with_user_endpoint(destination).map_err(|_| "ORIGIN_REFUSED")?);
    let permit = guard
        .authorize_e1(destination)
        .map_err(|_| "ORIGIN_REFUSED")?;
    let plan = E1RequestPlan::chat_completions_for(purpose, permit, model, body)
        .with_completion_limit(input.completion_limit)
        .map_err(|_| "INVALID_COMPLETION_LIMIT")?;
    Ok((plan, drafter, request))
}

fn error(code: &str, detail: &str) -> Value {
    json!({"ok":false,"code":code,"scoreable":false,"dispatched":false,
        "http_status":null,"elapsed_ms":null,"usage":null,"source":null,"degraded":null,
        "error":{"code":detail,"http_status":null,"status":null}})
}

fn local_error(code: &str) -> Value {
    let detail = match code {
        "APPROVAL_REFUSED" => "approval_required",
        "INVALID_OPERATION" => "unknown_operation",
        "INVALID_COMPLETION_LIMIT" => "invalid_completion_limit",
        "IDENTIFIERS_OVER_LIMIT" => "identifiers_over_limit",
        "INVALID_MATERIAL" => "invalid_material",
        "REDACTION_REFUSED" => "redaction_refused",
        "ORIGIN_REFUSED" => "origin_not_authorized",
        "CREDENTIAL_UNAVAILABLE" => "key_environment_missing",
        _ => "invalid_request",
    };
    error(code, detail)
}

fn transport_error(failure: &soul_egress::EgressError) -> Value {
    use soul_egress::EgressError;
    let mut response = match failure {
        EgressError::ConfigurationChanged | EgressError::ClientSetup(_) => {
            error("NOT_CONFIGURED", "not_configured")
        }
        EgressError::AuthenticationHeader => error("CREDENTIAL_UNAVAILABLE", "invalid_key"),
        EgressError::CrossOriginRedirect { .. } | EgressError::ResponseTooLarge { .. } => {
            error("GENERATION_REFUSED", "generation_refused")
        }
        EgressError::HttpStatus { status, .. } => {
            let mut response = error(
                if *status == 401 {
                    "HTTP_401"
                } else {
                    "HTTP_ERROR"
                },
                "http_status",
            );
            response["http_status"] = json!(status);
            response["error"]["http_status"] = json!(status);
            response["error"]["status"] = json!(status);
            response
        }
        EgressError::Transport(_) => {
            let mut response = error("TRANSPORT_FAILED", "transport_failed");
            response["error"]["transport_type"] = json!(failure.transport_type());
            response["error"]["transport_phase"] = json!(failure.transport_phase());
            response["error"]["transport_detail"] = json!(failure.transport_detail());
            response
        }
    };
    if let Some(reason) = failure.reason_code() {
        response["error"]["reason_code"] = json!(reason.as_str());
    }
    response
}

fn refusal_error(refusal: &E1Refusal) -> Value {
    match refusal {
        E1Refusal::Transport(failure) => transport_error(failure),
        E1Refusal::NotConfigured => error("NOT_CONFIGURED", "not_configured"),
        E1Refusal::Hitl(_) | E1Refusal::Egress(_) => {
            let mut response = error("GENERATION_REFUSED", "generation_refused");
            response["error"]["reason_code"] = json!(refusal.reason_code().as_str());
            response
        }
    }
}

fn contains_credential(value: &Value, credential: &str) -> bool {
    match value {
        Value::String(text) => text.contains(credential),
        Value::Array(items) => items
            .iter()
            .any(|item| contains_credential(item, credential)),
        Value::Object(items) => items
            .iter()
            .any(|(key, value)| key.contains(credential) || contains_credential(value, credential)),
        _ => false,
    }
}

fn finish_response(
    operation: &str,
    drafter: &Drafter,
    request: &DraftRequest,
    facts: BodyFacts,
    raw: &str,
    credential: Option<&str>,
) -> Value {
    let (reply, usage) = soul_draft::reply::read_with_usage(raw);
    let usage = json!(usage);
    // Judge consumers parse message.content as JSON once more. Inspect that
    // decoded layer before returning text so escapes cannot restore secrets.
    let structured = if operation != "draft" {
        reply
            .as_ref()
            .ok()
            .and_then(|reply| serde_json::from_str::<Value>(&reply.text).ok())
    } else {
        None
    };
    // Check decoded string values as well: JSON escaping must not conceal a
    // credential echo. No endpoint string, including a usage extension, escapes.
    if credential.filter(|key| !key.is_empty()).is_some_and(|key| {
        raw.contains(key)
            || serde_json::from_str::<Value>(raw)
                .is_ok_and(|value| contains_credential(&value, key))
            || structured
                .as_ref()
                .is_some_and(|value| contains_credential(value, key))
    }) {
        let mut response = error("CREDENTIAL_ECHO_REFUSED", "credential_echo_refused");
        response["usage"] = usage;
        return response;
    }
    if operation == "draft" {
        let draft = match drafter.finish_reply(request, facts, raw) {
            Ok(draft) => draft,
            Err(_) => {
                let mut response = error("REPLY_INVALID", "invalid_response");
                response["usage"] = usage;
                return response;
            }
        };
        let text = drafter.redactor().scrub_identifiers(&draft.text);
        let scoreable = draft.source == DraftSource::UserEndpoint
            && draft.degraded.is_none()
            && !text.trim().is_empty();
        json!({"ok":true,"text":text,"usage":usage,"source":draft.source,
            "degraded":draft.degraded,"scoreable":scoreable})
    } else {
        match reply {
            Ok(reply) => json!({"ok":true,
                "text":structured.as_ref().map_or_else(
                    || drafter.redactor().scrub_identifiers(&reply.text),
                    |value| redact_material(value, drafter.redactor()).to_string()),"usage":usage,
                "source":"user_endpoint","degraded":null,"scoreable":true}),
            Err(_) => {
                let mut response = error("REPLY_INVALID", "invalid_response");
                response["usage"] = usage;
                response
            }
        }
    }
}

fn dispatch_inner(
    input: &Input,
    destination: &str,
    synthetic: bool,
    audit: &mut audit::Audit,
    dispatched: &mut bool,
) -> Value {
    let (plan, drafter, request) = match prepare(input, destination) {
        Ok(prepared) => prepared,
        Err(code) => return local_error(code),
    };
    // No credential store access. The inherited variable is consumed only in
    // memory and never copied into a response, audit field or raw error.
    let credential = if synthetic {
        None
    } else {
        match std::env::var("XHH_API_KEY") {
            Ok(key) => Some(Zeroizing::new(key)),
            Err(_) => return local_error("CREDENTIAL_UNAVAILABLE"),
        }
    };
    let bearer = match credential.as_ref() {
        Some(key) => match BearerKey::new(key.to_string()) {
            Ok(key) => Some(key),
            Err(_) => return error("CREDENTIAL_UNAVAILABLE", "invalid_key"),
        },
        None => None,
    };
    let (purpose, model) = match operation_spec(&input.operation) {
        Ok(spec) => spec,
        Err(code) => return local_error(code),
    };
    let facts = BodyFacts::of(plan.body());
    // This is the same redacted body used for the offline reservation. The
    // owned approval buys one execution and reveals no body or HTTP escape.
    let approved = match prepare_approved(
        destination,
        model,
        bearer,
        identifiers(input),
        purpose,
        plan.body().clone(),
        input.authorized_d124,
    ) {
        Ok(approved) => approved,
        Err(refusal) => return refusal_error(&refusal),
    };
    let approved = match approved.with_completion_limit(input.completion_limit) {
        Ok(approved) => approved,
        Err(_) => return local_error("INVALID_COMPLETION_LIMIT"),
    };
    if audit.dispatch().is_err() {
        return error("AUDIT_WRITE_FAILED", "audit_write_failed");
    }
    *dispatched = true;
    let outcome = approved.execute();
    audit.transport_finished();
    let outcome = match outcome {
        Ok(outcome) => outcome,
        Err(refusal) => return refusal_error(&refusal),
    };
    audit.http_status = Some(outcome.status);
    finish_response(
        &input.operation,
        &drafter,
        &request,
        facts,
        &outcome.body,
        credential.as_ref().map(|key| key.as_str()),
    )
}

fn finish_audit(audit: &mut audit::Audit, mut response: Value, dispatched: bool) -> Value {
    response["dispatched"] = json!(dispatched);
    response["elapsed_ms"] = json!(audit.elapsed_ms);
    response["http_status"] = json!(audit.http_status.or_else(|| response
        .get("http_status")
        .and_then(Value::as_u64)
        .and_then(|status| u16::try_from(status).ok())));
    if let Some(usage) = response.get("usage").filter(|usage| usage.is_object()) {
        // Reuse the audit's numeric whitelist after the reply reader has
        // rejected non-integers, oversized counters and cached > prompt.
        audit.record_usage(&json!({"usage":{
            "prompt_tokens":usage.get("prompt_tokens"),
            "completion_tokens":usage.get("completion_tokens"),
            "prompt_tokens_details":{"cached_tokens":usage.get("cached_tokens")}
        }}));
    }
    if audit.finish(&response).is_err() {
        let mut failure = error("AUDIT_WRITE_FAILED", "audit_write_failed");
        // A received answer may have spent tokens even if the final audit
        // write failed. Keep those known counters and remove all reply text.
        for key in ["usage", "http_status", "elapsed_ms", "dispatched"] {
            failure[key] = response.get(key).cloned().unwrap_or(Value::Null);
        }
        failure["error"]["http_status"] = failure["http_status"].clone();
        failure["error"]["status"] = failure["http_status"].clone();
        return failure;
    }
    response
}

fn process(input: &Input, destination: &str, dispatch: bool, synthetic: bool) -> Value {
    if !dispatch {
        return match prepare(input, destination) {
            Ok((plan, _, _)) => json!({"ok":true,
                "reservation_tokens":plan.encoded_body().len()
                    + input.completion_limit as usize + GATEWAY_TOKEN_MARGIN,
                "completion_limit":input.completion_limit,"dispatched":false,
                "scoreable":false,"http_status":null,"elapsed_ms":null}),
            Err(code) => local_error(code),
        };
    }
    let (_, model) = match operation_spec(&input.operation) {
        Ok(spec) => spec,
        Err(code) => return local_error(code),
    };
    let mut audit = match audit::Audit::open(
        &input.audit_path,
        &json!(input.id),
        if input.operation == "draft" {
            "draft_v2"
        } else {
            "evaluation"
        },
        model,
    ) {
        Ok(audit) => audit,
        Err(_) => return error("AUDIT_UNAVAILABLE", "audit_unavailable"),
    };
    let mut dispatched = false;
    let response = dispatch_inner(input, destination, synthetic, &mut audit, &mut dispatched);
    finish_audit(&mut audit, response, dispatched)
}

fn run() -> Result<Value, &'static str> {
    let mut args = std::env::args().skip(1);
    let dispatch = match args.next().as_deref() {
        Some("--prepare") => false,
        Some("--dispatch") => true,
        _ => return Err("INVALID_ARGUMENTS"),
    };
    let (synthetic, configured) = match args.next().as_deref() {
        Some("--synthetic-endpoint") => (Some(args.next().ok_or("INVALID_ARGUMENTS")?), None),
        Some("--endpoint") => (None, Some(args.next().ok_or("INVALID_ARGUMENTS")?)),
        None => (None, None),
        _ => return Err("INVALID_ARGUMENTS"),
    };
    if args.next().is_some() {
        return Err("INVALID_ARGUMENTS");
    }
    let destination = endpoint(synthetic.as_deref(), configured.as_deref())?;
    let mut raw = Zeroizing::new(String::new());
    std::io::stdin()
        .take(MAX_INPUT_BYTES + 1)
        .read_to_string(&mut raw)
        .map_err(|_| "INPUT_FAILED")?;
    if raw.len() as u64 > MAX_INPUT_BYTES {
        return Err("INPUT_TOO_LARGE");
    }
    let input: Input = serde_json::from_str(&raw).map_err(|_| "INVALID_INPUT")?;
    Ok(process(&input, &destination, dispatch, synthetic.is_some()))
}

fn main() {
    let value = run().unwrap_or_else(local_error);
    let mut output = std::io::stdout().lock();
    if serde_json::to_writer(&mut output, &value).is_err() || output.write_all(b"\n").is_err() {
        std::process::exit(1);
    }
}

#[cfg(test)]
#[path = "replay_eval_bridge/tests.rs"]
mod regression_tests;

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dispatch_input_accepts_anonymous_request_id_and_explicit_audit_path() {
        let value = json!({
            "id":"replay-00001", "audit_path":"C:/synthetic/replay-audit.jsonl",
            "operation":"draft", "material":{"text":"合成材料"},
            "authorized_d124":true,"completion_limit":2048,"names":[],"accounts":[]
        });
        assert!(
            serde_json::from_value::<Input>(value).is_ok(),
            "dispatch metadata must reach the audit boundary instead of failing input decoding"
        );
    }

    fn input(operation: &str) -> Input {
        serde_json::from_value(serde_json::json!({
            "operation":operation, "material":{"context":[{"speaker":"peer_0","text":"合成甲 13800138000"}]},
            "authorized_d124":true,"completion_limit":2048,"names":["合成甲"],"accounts":[]
        })).unwrap()
    }

    #[test]
    fn draft_serialization_keeps_production_instruction_and_scrubs_content() {
        let (plan, _, _) = prepare(&input("draft"), "http://127.0.0.1:9000").unwrap();
        let body = plan.json_body();
        assert_eq!(
            body["messages"][0]["content"],
            soul_policy::e1::DRAFTING_INSTRUCTION_V2
        );
        assert_eq!(body["max_completion_tokens"], 2048);
        assert!(!body.to_string().contains("合成甲"));
        assert!(!body.to_string().contains("13800138000"));
        assert!(body.to_string().contains("CURRENT_OWNER"));
    }

    #[test]
    fn the_quality_operation_sends_the_quality_instruction_to_the_primary_judge() {
        let (plan, _, _) = prepare(&input("quality"), "http://127.0.0.1:9000").unwrap();
        let body = plan.json_body();
        assert_eq!(
            body["messages"][0]["content"],
            soul_policy::e1::EVALUATION_QUALITY_INSTRUCTION
        );
        assert_eq!(body["model"], JUDGE);
        assert!(!body.to_string().contains("合成甲"));
    }

    #[test]
    fn no_grant_and_unknown_operation_are_refused_before_egress() {
        let mut request = input("draft");
        request.authorized_d124 = false;
        assert!(prepare(&request, "http://127.0.0.1:9000").is_err());
        assert!(prepare(&input("raw_prompt"), "http://127.0.0.1:9000").is_err());
    }

    #[test]
    fn synthetic_destination_cannot_point_to_an_external_origin() {
        assert!(endpoint(Some("https://soul.local/schemas/"), None).is_err());
        assert!(endpoint(Some("http://127.0.0.1:9000"), None).is_ok());
        assert!(endpoint(None, None).is_err());
        assert!(endpoint(None, Some("http://127.0.0.1:9000")).is_err());
    }

    #[test]
    fn identifiers_with_json_escape_characters_are_scrubbed_before_encoding() {
        let mut request = input("draft");
        request.names = vec!["合成\"甲".to_owned()];
        request.accounts = vec!["ORG\\alice".to_owned()];
        request.material = json!({"text":"合成\"甲 ORG\\alice"});
        let (plan, _, _) = prepare(&request, "http://127.0.0.1:9000").unwrap();
        let body = plan.json_body();
        let content = body["messages"][1]["content"].as_str().unwrap();
        assert!(!content.contains("合成"));
        assert!(!content.contains("ORG"));
    }

    #[test]
    fn identifiers_in_json_object_keys_are_scrubbed_before_encoding() {
        let mut request = input("draft");
        request.names = vec!["合成\"甲".to_owned()];
        request.accounts = vec!["ORG\\alice".to_owned()];
        request.material = json!({"合成\"甲":"合成值", "ORG\\alice":"另一个合成值"});
        let (plan, _, _) = prepare(&request, "http://127.0.0.1:9000").unwrap();
        let body = plan.json_body();
        let content = body["messages"][1]["content"].as_str().unwrap();
        assert!(
            !content.contains("合成\\\"甲"),
            "escaped names in keys must not leave"
        );
        assert!(
            !content.contains("ORG"),
            "escaped accounts in keys must not leave"
        );
    }
}
