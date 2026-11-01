//! D124-only local evaluator. No database, files, desktop profile or credential store.
//! Generation uses the production Drafter/redactor/E1 serializer; egress owns sockets.

use serde::Deserialize;
use serde_json::{json, Value};
use soul_draft::{BodyFacts, DraftRequest, Drafter, ProfileBrief};
use soul_policy::e1::{BearerKey, E1Purpose, E1RequestPlan, EndpointTransport};
use soul_policy::net_guard::{EgressConfig, NetGuard, Origin};
use soul_policy::redactor::{ExemptionRequest, KnownIdentifiers, Redactor};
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
                .map(|(key, value)| (key.clone(), redact_material(value, redactor)))
                .collect(),
        ),
        _ => value.clone(),
    }
}

fn prepare(
    input: &Input,
    destination: &str,
) -> Result<(E1RequestPlan, Drafter, DraftRequest), &'static str> {
    if !input.authorized_d124 {
        return Err("APPROVAL_REFUSED");
    }
    let (purpose, model) = match input.operation.as_str() {
        "draft" => (E1Purpose::Draft, GENERATOR),
        "blind" => (E1Purpose::EvaluationBlind, JUDGE),
        "blind_second" => (E1Purpose::EvaluationBlind, GENERATOR),
        "score" => (E1Purpose::EvaluationScore, JUDGE),
        "extract" => (E1Purpose::EvaluationClaims, JUDGE),
        "verify" => (E1Purpose::EvaluationVerify, JUDGE),
        _ => return Err("INVALID_OPERATION"),
    };
    if input.names.len() > 512 || input.accounts.len() > 512 {
        return Err("IDENTIFIERS_OVER_LIMIT");
    }
    let mut identifiers = KnownIdentifiers::new();
    for value in &input.names {
        identifiers.add_name(value);
    }
    for value in &input.accounts {
        identifiers.add_account(value);
    }
    let drafter = Drafter::new(Redactor::new(identifiers), model);
    // Scrub string leaves before JSON escaping, then use the same production
    // redactor again on the assembled paste. Escaping cannot hide identifiers.
    let material = serde_json::to_string(&redact_material(&input.material, drafter.redactor()))
        .map_err(|_| "INVALID_MATERIAL")?;
    let request = DraftRequest::from_paste(ProfileBrief::neutral(), &material);
    // D124 is a scoped batch grant. The existing one-shot token is consumed
    // for this request, rather than changing any product approval function.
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
        .with_completion_limit(input.completion_limit)?;
    Ok((plan, drafter, request))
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
    let (plan, drafter, request) = prepare(&input, &destination)?;
    if !dispatch {
        return Ok(
            json!({"ok":true,"reservation_tokens":plan.encoded_body().len()
                        + input.completion_limit as usize + GATEWAY_TOKEN_MARGIN,
                        "completion_limit":input.completion_limit}),
        );
    }
    // No credential store access or fallback. Only the inherited process
    // variable is consumed in memory; the client never sees or logs its value.
    let bearer = if synthetic.is_some() {
        None
    } else {
        let key =
            Zeroizing::new(std::env::var("XHH_API_KEY").map_err(|_| "CREDENTIAL_UNAVAILABLE")?);
        Some(BearerKey::new(key.to_string()).map_err(|_| "CREDENTIAL_UNAVAILABLE")?)
    };
    let origin = Origin::parse(&destination).map_err(|_| "ORIGIN_REFUSED")?;
    let transport = EndpointTransport::new(origin, 120, bearer).map_err(|_| "TRANSPORT_REFUSED")?;
    let facts = BodyFacts::of(plan.body());
    let plan = plan.with_transport(&transport)?;
    let response = soul_egress::send(&plan).map_err(|error| match error {
        soul_egress::EgressError::HttpStatus { status: 401, .. } => "HTTP_401",
        soul_egress::EgressError::HttpStatus { .. } => "HTTP_ERROR",
        _ => "TRANSPORT_FAILED",
    })?;
    if input.operation == "draft" {
        let draft = drafter
            .finish_reply(&request, facts, &response.body)
            .map_err(|_| "REPLY_INVALID")?;
        Ok(json!({"ok":true,"text":draft.text,"usage":draft.usage,
                  "source":draft.source,"degraded":draft.degraded}))
    } else {
        let (reply, usage) = soul_draft::reply::read_with_usage(&response.body);
        let reply = reply.map_err(|_| "REPLY_INVALID")?;
        Ok(json!({"ok":true,"text":reply.text,"usage":usage}))
    }
}

fn main() {
    let value = run().unwrap_or_else(|code| json!({"ok":false,"code":code}));
    let mut output = std::io::stdout().lock();
    if serde_json::to_writer(&mut output, &value).is_err() || output.write_all(b"\n").is_err() {
        std::process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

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
}
