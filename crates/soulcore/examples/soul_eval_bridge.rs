//! JSONL adapter for the authorized, local replay harness. No dataset or key
//! discovery: material and one-request approval arrive on stdin; credentials
//! are read only from the explicitly named environment variable.
//!
//! A `prepare` request is answered offline with the tokens it would have to
//! set aside: no credential, no audit file, no connection. A request is sent
//! only when it names a `completion_limit` and its `reservation` covers that
//! amount; what the bridge answers itself needs neither.
use serde::Deserialize;
use serde_json::{json, Value};
use soul_draft::owner_voice::{quoted_body, reply_body, HistoryMessage, OwnerVoice};
use soul_policy::e1::{BearerKey, E1Purpose, E1RequestPlan};
use soul_policy::net_guard::{EgressConfig, NetGuard, Origin};
use soul_policy::redactor::{KnownIdentifiers, RedactedBody, Redactor};
use soul_policy::reply_intent::ReplyIntent;
use soulcore::capabilities::{prepare_approved, CapabilityContext};
use soulcore::commands::policy::E1Refusal;
use std::collections::{BTreeMap, BTreeSet};
use std::io::{self, BufRead, Write};
#[path = "soul_eval_bridge/audit.rs"]
mod audit;
#[path = "soul_eval_bridge/context_selection.rs"]
mod context_selection;
#[path = "soul_eval_bridge/speaker_representation.rs"]
mod speaker_representation;

/// What one request sets aside from its run's token limit before it is sent:
/// every byte of the body the transport will send, its whole completion limit,
/// and this margin for what the gateway adds. The replay bridge uses the same sum.
const GATEWAY_TOKEN_MARGIN: u64 = 65_536;

#[derive(Deserialize, Default)]
struct Approval {
    #[serde(default)]
    confirmed: bool,
}
/// What the runner says it has set aside for this request, under an id of its
/// own choosing that the dispatch audit line repeats.
#[derive(Deserialize)]
struct Reservation {
    id: String,
    tokens: u64,
}
#[derive(Deserialize, Default)]
struct Identifiers {
    #[serde(default)]
    names: Vec<String>,
    #[serde(default)]
    accounts: Vec<String>,
}
#[derive(Deserialize)]
struct Case {
    #[serde(default)]
    contact_id: String,
    as_of: i64,
    #[serde(default)]
    context: Vec<HistoryMessage>,
    #[serde(default)]
    query: String,
    #[serde(default)]
    intent: Option<ReplyIntent>,
}
#[derive(Deserialize)]
struct Request {
    id: Value,
    operation: String,
    #[serde(default)]
    audit_path: String,
    #[serde(default)]
    model: String,
    #[serde(default)]
    endpoint: String,
    #[serde(default)]
    api_key_env: String,
    #[serde(default = "default_variant")]
    variant: String,
    case: Case,
    #[serde(default)]
    history: Vec<HistoryMessage>,
    #[serde(default)]
    approval: Approval,
    #[serde(default)]
    identifiers: Identifiers,
    #[serde(default)]
    payload: Value,
    #[serde(default)]
    tool: String,
    #[serde(default)]
    arguments: Value,
    /// Answer with what this request would have to set aside, and stop there.
    #[serde(default)]
    prepare: bool,
    /// Upper bound on the answer's tokens. A request that would leave must
    /// name one and carry a reservation that covers it.
    #[serde(default)]
    completion_limit: Option<u32>,
    #[serde(default)]
    reservation: Option<Reservation>,
}
fn default_variant() -> String {
    "V3+voice".to_owned()
}

fn requests_reply(request: &Request) -> bool {
    request.operation == "draft"
        || (request.operation == "tool" && request.tool == "draft_reply")
        || (request.operation == "chat"
            && (request.case.intent.is_some()
                || ["帮我回", "替我回", "代回复", "起草回复"]
                    .iter()
                    .any(|term| request.case.query.contains(term))))
}

#[derive(Default)]
struct Aliases {
    forward: BTreeMap<String, String>,
    reverse: BTreeMap<String, String>,
}
impl Aliases {
    fn new(messages: &[HistoryMessage]) -> Self {
        let ids: BTreeSet<_> = messages.iter().map(|m| m.message_id.clone()).collect();
        let mut aliases = Self::default();
        for (i, id) in ids.into_iter().enumerate() {
            let mut index = i;
            let mut suffix = String::new();
            loop {
                suffix.push((b'a' + (index % 26) as u8) as char);
                index /= 26;
                if index == 0 {
                    break;
                }
            }
            let alias = format!("src_{suffix}_ref");
            aliases.reverse.insert(alias.clone(), id.clone());
            aliases.forward.insert(id, alias);
        }
        aliases
    }
    fn encode(&self, text: &str) -> String {
        replace_all(text, &self.forward)
    }
    fn decode(&self, text: &str) -> String {
        replace_all(text, &self.reverse)
    }
    fn value(&self, value: &Value) -> Value {
        match value {
            Value::String(s) => Value::String(self.encode(s)),
            Value::Array(items) => {
                Value::Array(items.iter().map(|item| self.value(item)).collect())
            }
            Value::Object(items) => Value::Object(
                items
                    .iter()
                    .map(|(k, v)| (k.clone(), self.value(v)))
                    .collect(),
            ),
            _ => value.clone(),
        }
    }
    fn message(&self, message: &HistoryMessage) -> HistoryMessage {
        let mut message = message.clone();
        message.message_id = self
            .forward
            .get(&message.message_id)
            .cloned()
            .unwrap_or_default();
        // Contact IDs are local routing keys, never sent in prompt material.
        message.text = self.encode(&message.text);
        message
    }
}
fn replace_all(text: &str, replacements: &BTreeMap<String, String>) -> String {
    let mut pairs: Vec<_> = replacements
        .iter()
        .filter(|(key, _)| !key.is_empty())
        .collect();
    pairs.sort_by_key(|(key, _)| std::cmp::Reverse(key.len()));
    pairs
        .into_iter()
        .fold(text.to_owned(), |text, (from, to)| text.replace(from, to))
}
fn error(id: &Value, code: &str, status: Option<u16>) -> Value {
    json!({"id":id,"ok":false,"error":{"code":code,"http_status":status,"status":status}})
}
fn transport_error(id: &Value, failure: &soul_egress::EgressError) -> Value {
    use soul_egress::EgressError;
    let mut response = match failure {
        EgressError::ConfigurationChanged | EgressError::ClientSetup(_) => {
            error(id, "not_configured", None)
        }
        EgressError::AuthenticationHeader => error(id, "invalid_key", None),
        EgressError::CrossOriginRedirect { .. } | EgressError::ResponseTooLarge { .. } => {
            error(id, "generation_refused", None)
        }
        EgressError::HttpStatus { status, .. } => error(id, "http_status", Some(*status)),
        EgressError::Transport(_) => {
            let mut response = error(id, "transport_failed", None);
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
fn citations(
    text: &str,
    aliases: &Aliases,
    allowed: &BTreeSet<String>,
) -> Result<Vec<String>, &'static str> {
    let mut found = BTreeSet::new();
    for piece in text.split("[source:").skip(1) {
        let id = piece.split(']').next().ok_or("invalid_citation")?.trim();
        if !allowed.contains(id) {
            return Err("unresolvable_citation");
        }
        found.insert(
            aliases
                .reverse
                .get(id)
                .cloned()
                .ok_or("unresolvable_citation")?,
        );
    }
    Ok(found.into_iter().collect())
}

/// The body is serialized by the transport's own serializer, so the count is
/// of the bytes that would leave. The plan and its permit exist only for that
/// and are dropped here, before any credential is read; nothing executes them.
fn reservation_tokens(
    request: &Request,
    purpose: E1Purpose,
    body: &RedactedBody,
    limit: u32,
) -> Result<u64, &'static str> {
    let config =
        EgressConfig::with_user_endpoint(&request.endpoint).map_err(|_| "invalid_endpoint")?;
    let permit = NetGuard::new(config)
        .authorize_e1(&request.endpoint)
        .map_err(|_| "invalid_endpoint")?;
    let plan = E1RequestPlan::chat_completions_for(purpose, permit, &request.model, body.clone())
        .with_completion_limit(limit)
        .map_err(|_| "invalid_completion_limit")?;
    Ok(plan.encoded_body().len() as u64 + u64::from(limit) + GATEWAY_TOKEN_MARGIN)
}

fn process(request: Request) -> Value {
    // Every answer to a request that named a limit repeats it. A bridge built
    // before limits existed ignores the field, sends the request unbounded and
    // repeats nothing, which is how a runner tells the two apart.
    let limit = request.completion_limit;
    let mut response = route(request);
    if let Some(limit) = limit {
        response["completion_limit"] = json!(limit);
    }
    response
}

fn route(request: Request) -> Value {
    if request.prepare {
        // Prepare is for requests that would leave, and it names no audit
        // file, key or reservation. A bridge built before prepare existed
        // ignores the flag, so the missing audit file is what makes it answer
        // audit_unavailable instead of sending the request.
        let local = request.operation == "context_select"
            || (request.operation == "tool" && request.tool != "draft_reply");
        if local
            || !request.audit_path.is_empty()
            || !request.api_key_env.is_empty()
            || request.reservation.is_some()
        {
            return error(&request.id, "invalid_prepare_request", None);
        }
        return process_inner(request, None);
    }
    if request.operation == "context_select" {
        if let Err(code) = speaker_representation::ensure_supported(&request) {
            return error(&request.id, code, None);
        }
        return context_selection::select(&request);
    }
    if request.operation == "tool" && request.tool != "draft_reply" {
        return process_inner(request, None);
    }
    let purpose = if requests_reply(&request) {
        if request.variant.starts_with("V3") {
            "draft_v3"
        } else {
            "draft_v2"
        }
    } else if request.operation == "judge" {
        "evaluation"
    } else {
        "owner_chat"
    };
    let mut audit =
        match audit::Audit::open(&request.audit_path, &request.id, purpose, &request.model) {
            Ok(audit) => audit,
            Err(_) => return error(&request.id, "audit_unavailable", None),
        };
    let mut response = process_inner(request, Some(&mut audit));
    response["elapsed_ms"] = json!(audit.elapsed_ms);
    response["http_status"] = json!(audit.http_status.or_else(|| response
        .pointer("/error/http_status")
        .and_then(Value::as_u64)
        .and_then(|value| u16::try_from(value).ok())));
    if audit.finish(&response).is_err() {
        return error(&response["id"], "audit_write_failed", audit.http_status);
    }
    response
}

fn process_inner(request: Request, audit: Option<&mut audit::Audit>) -> Value {
    let id = &request.id;
    if request.operation == "tool" && request.tool != "draft_reply" {
        if let Err(code) = speaker_representation::ensure_supported(&request) {
            return error(id, code, None);
        }
        let context = CapabilityContext::new(&request.history, request.case.as_of);
        let contact = request
            .arguments
            .get("contact_id")
            .and_then(Value::as_str)
            .unwrap_or(&request.case.contact_id);
        let query = request
            .arguments
            .get("query")
            .and_then(Value::as_str)
            .unwrap_or(&request.case.query);
        let result = match request.tool.as_str() {
            "search_history" => json!(context.search_history(query, contact, 8)),
            "get_person" => json!(context.get_person(contact)),
            "propose_action" => CapabilityContext::propose_action(
                request
                    .arguments
                    .get("action")
                    .and_then(Value::as_str)
                    .unwrap_or("unspecified"),
                request
                    .arguments
                    .get("payload")
                    .cloned()
                    .unwrap_or(Value::Null),
            ),
            _ => return error(id, "unknown_tool", None),
        };
        return json!({"id":id,"ok":true,"result":result,"executed":false});
    }
    if !request.approval.confirmed {
        return error(id, "approval_required", None);
    }
    if let Err(code) = speaker_representation::ensure_supported(&request) {
        return error(id, code, None);
    }
    let Ok(origin) = Origin::parse(&request.endpoint) else {
        return error(id, "invalid_endpoint", None);
    };
    // D124 authorizes this origin. Loopback is reserved for synthetic tests.
    let authorized =
        origin.scheme() == "https" && origin.host() == "api.xhh.cloudns.be" && origin.port() == 443;
    if !authorized && !origin.is_loopback() {
        return error(id, "origin_not_authorized", None);
    }
    if !matches!(
        request.variant.as_str(),
        "V2" | "V2+voice" | "V3" | "V3+voice"
    ) {
        return error(id, "invalid_variant", None);
    }
    let mut identifiers = KnownIdentifiers::new();
    for name in &request.identifiers.names {
        identifiers.add_name(name);
    }
    for account in &request.identifiers.accounts {
        identifiers.add_account(account);
    }
    let redactor = Redactor::new(identifiers.clone());
    let mut history: Vec<_> = request
        .history
        .iter()
        .filter(|m| m.timestamp < request.case.as_of)
        .cloned()
        .collect();
    let context: Vec<_> = request
        .case
        .context
        .iter()
        .filter(|m| m.timestamp < request.case.as_of)
        .cloned()
        .collect();
    let mut source = history.clone();
    source.extend(context.iter().cloned());
    let aliases = Aliases::new(&source);
    let speaker_ids = match speaker_representation::remap(&request, &context, &aliases) {
        Ok(speakers) => speakers,
        Err(code) => return error(id, code, None),
    };
    let context: Vec<_> = context.iter().map(|m| aliases.message(m)).collect();
    history = history.iter().map(|m| aliases.message(m)).collect();
    let query = aliases.encode(&request.case.query);
    let read = CapabilityContext::new(&history, request.case.as_of);
    let mut selected = read.search_history(&query, &request.case.contact_id, 24);
    if selected.is_empty() {
        selected = read.search_history(&query, "", 24);
    }
    let is_reply = requests_reply(&request);
    let purpose;
    let body;
    let mut allowed = BTreeSet::new();
    if is_reply {
        purpose = if request.variant.starts_with("V3") {
            E1Purpose::DraftV3
        } else {
            E1Purpose::Draft
        };
        let voice = request.variant.ends_with("+voice").then(|| {
            OwnerVoice::from_history(
                &history,
                &request.case.contact_id,
                request.case.as_of,
                context.last().map(|m| m.text.as_str()).unwrap_or(&query),
            )
        });
        let default_intent = ReplyIntent::default();
        let intent = request
            .case
            .intent
            .as_ref()
            .or_else(|| (!request.variant.starts_with("V3")).then_some(&default_intent));
        let mut draft_context = context.clone();
        if draft_context.is_empty() && request.operation == "chat" {
            draft_context = selected.clone();
            draft_context.sort_by_key(|m| (m.timestamp, m.message_id.clone()));
        }
        let composed = match speaker_ids.as_ref() {
            Some(speakers) => soul_draft::owner_voice::reply_body_with_speakers(
                &redactor,
                &draft_context,
                speakers,
                intent,
                true,
            ),
            None => reply_body(&redactor, &draft_context, voice.as_ref(), intent, true),
        };
        body = match composed {
            Ok(body) => body,
            Err(code) => return error(id, code, None),
        };
    } else if request.operation == "judge" {
        purpose = E1Purpose::Evaluation;
        let task = request
            .payload
            .get("task")
            .and_then(Value::as_str)
            .unwrap_or_default();
        if !matches!(
            task,
            "build_selfqa"
                | "verify_qa_answer"
                | "reply_blind"
                | "reply_quality"
                | "extract_assertions"
                | "verify_assertion"
                | "chat_quality"
                | "failure_attribution"
        ) {
            return error(id, "unknown_evaluation_task", None);
        }
        let material = HistoryMessage {
            message_id: "evaluation_payload".into(),
            contact_id: String::new(),
            timestamp: 0,
            is_owner: false,
            text: aliases.value(&request.payload).to_string(),
        };
        body = match quoted_body(&redactor, &[material], true) {
            Ok(body) => body,
            Err(code) => return error(id, code, None),
        };
    } else if matches!(request.operation.as_str(), "chat" | "agent") {
        purpose = E1Purpose::OwnerChat;
        selected.extend(context.iter().cloned());
        let mut seen = BTreeSet::new();
        selected.retain(|m| seen.insert(m.message_id.clone()));
        allowed.extend(selected.iter().map(|m| m.message_id.clone()));
        let person = read.get_person(&request.case.contact_id);
        selected.push(HistoryMessage {
            message_id: "person_statistics".into(),
            contact_id: String::new(),
            timestamp: 0,
            is_owner: false,
            text: format!("人物统计（仅计数，不推断偏好）：{}", json!(person)),
        });
        selected.push(HistoryMessage {
            message_id: "current_query".into(),
            contact_id: String::new(),
            timestamp: 0,
            is_owner: true,
            text: format!("本次本人问题：{query}"),
        });
        body = match quoted_body(&redactor, &selected, true) {
            Ok(body) => body,
            Err(code) => return error(id, code, None),
        };
    } else {
        return error(id, "unknown_operation", None);
    }
    // Settled before the key is read: how much this request has to set aside,
    // and whether the runner did. A request that names no limit has no bound
    // to hold, so it is never sent.
    let Some(limit) = request.completion_limit else {
        return error(id, "completion_limit_required", None);
    };
    let needed = match reservation_tokens(&request, purpose, &body, limit) {
        Ok(needed) => needed,
        Err(code) => return error(id, code, None),
    };
    if request.prepare {
        return json!({"id":id,"ok":true,"prepared":true,"dispatched":false,
            "reservation_tokens":needed});
    }
    let Some(held) = &request.reservation else {
        return error(id, "reservation_required", None);
    };
    if !audit::is_metadata_id(&held.id) {
        return error(id, "invalid_reservation", None);
    }
    if held.tokens < needed {
        return error(id, "reservation_insufficient", None);
    }
    if request.api_key_env.is_empty()
        || !request
            .api_key_env
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_')
    {
        return error(id, "invalid_key_environment_name", None);
    }
    let credential = match std::env::var(&request.api_key_env) {
        Ok(value) => zeroize::Zeroizing::new(value),
        Err(_) => return error(id, "key_environment_missing", None),
    };
    let key = match BearerKey::new(credential.to_string()) {
        Ok(key) => key,
        Err(_) => return error(id, "invalid_key", None),
    };
    let dispatch = match prepare_approved(
        &request.endpoint,
        &request.model,
        Some(key),
        identifiers,
        purpose,
        body,
        true,
    ) {
        Ok(dispatch) => dispatch,
        Err(ref refusal @ (E1Refusal::Hitl(_) | E1Refusal::Egress(_))) => {
            let mut response = error(id, "generation_refused", None);
            response["error"]["reason_code"] = json!(refusal.reason_code().as_str());
            return response;
        }
        Err(E1Refusal::NotConfigured) => return error(id, "not_configured", None),
        Err(E1Refusal::Transport(failure)) => return transport_error(id, &failure),
    };
    let dispatch = match dispatch.with_completion_limit(limit) {
        Ok(dispatch) => dispatch,
        Err(_) => return error(id, "invalid_completion_limit", None),
    };
    let Some(audit) = audit else {
        return error(id, "audit_unavailable", None);
    };
    // From the dispatch line on, the ledger says how much this request holds.
    if audit.reserve(&held.id, held.tokens).is_err() {
        return error(id, "invalid_reservation", None);
    }
    if audit.dispatch().is_err() {
        return error(id, "audit_write_failed", None);
    }
    let outcome = dispatch.execute();
    audit.transport_finished();
    let outcome = match outcome {
        Ok(outcome) => outcome,
        Err(E1Refusal::Transport(soul_egress::EgressError::HttpStatus { status, .. })) => {
            return error(id, "http_status", Some(status))
        }
        Err(E1Refusal::Hitl(_) | E1Refusal::Egress(_)) => {
            return error(id, "generation_refused", None)
        }
        Err(E1Refusal::NotConfigured) => return error(id, "not_configured", None),
        Err(E1Refusal::Transport(failure)) => return transport_error(id, &failure),
    };
    audit.http_status = Some(outcome.status);
    let Ok(raw) = serde_json::from_str::<Value>(&outcome.body) else {
        return error(id, "invalid_response", None);
    };
    audit.record_usage(&raw);
    let Some(text) = raw
        .pointer("/choices/0/message/content")
        .and_then(Value::as_str)
        .filter(|text| !text.trim().is_empty())
    else {
        return error(id, "empty_response", None);
    };
    if text.contains(credential.as_str()) {
        return error(id, "credential_echo_refused", None);
    }
    let usage = raw.get("usage").cloned().unwrap_or(Value::Null);
    let sources = match citations(text, &aliases, &allowed) {
        Ok(sources) => sources,
        Err(code) => return error(id, code, None),
    };
    let text = aliases.decode(text);
    if request.operation == "agent" {
        return json!({"id":id,"ok":true,"text":text,"citations":sources,"usage":usage,
            "result":{"text":text,"citations":sources,"actions":[],"drafts":[],"steps":1,"executed":false}});
    }
    json!({"id":id,"ok":true,"text":text,"citations":sources,"usage":usage,"executed":false,
        "capability":if is_reply { "draft_reply" } else if request.operation == "judge" {"evaluation"} else {"owner_chat"}})
}

fn main() -> io::Result<()> {
    let stdin = io::stdin();
    let mut output = io::stdout().lock();
    let mut stopped = false;
    for line in stdin.lock().lines() {
        let line = line?;
        let parsed = serde_json::from_str::<Request>(&line);
        let record = match parsed {
            Ok(request) if stopped => error(&request.id, "stopped_after_refusal", None),
            Ok(request) => process(request),
            Err(_) => error(&Value::Null, "invalid_request", None),
        };
        if record.pointer("/error/http_status").and_then(Value::as_u64) == Some(401)
            || matches!(
                record.pointer("/error/code").and_then(Value::as_str),
                Some("approval_required" | "generation_refused")
            )
        {
            stopped = true;
        }
        writeln!(output, "{record}")?;
        output.flush()?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    fn request(extra: Value) -> Request {
        let audit =
            std::env::temp_dir().join(format!("soul-eval-audit-{}.jsonl", uuid::Uuid::now_v7()));
        let mut value = json!({"id":"test","operation":"draft","model":"gpt-6.1-sol",
            "audit_path":audit,"case":{"contact_id":"contact-a","as_of":10,"context":[]}});
        for (key, value_extra) in extra.as_object().unwrap() {
            value[key] = value_extra.clone();
        }
        serde_json::from_value(value).unwrap()
    }
    /// An approved judge request for a loopback port these tests never
    /// connect to. It names no audit file and no key; a test adds what it needs.
    fn judge(extra: Value) -> Value {
        let mut value = json!({"id":"test","operation":"judge","model":"gpt-6-sol",
            "endpoint":"http://127.0.0.1:9","approval":{"confirmed":true},
            "case":{"as_of":10,"context":[]},
            "payload":{"task":"verify_qa_answer","data":{"text":"合成材料"},"rubric":"仅合成"}});
        for (key, value_extra) in extra.as_object().unwrap() {
            value[key] = value_extra.clone();
        }
        value
    }
    fn answer(value: Value) -> Value {
        process(serde_json::from_value(value).unwrap())
    }
    fn audit_file() -> std::path::PathBuf {
        std::env::temp_dir().join(format!("soul-eval-audit-{}.jsonl", uuid::Uuid::now_v7()))
    }
    #[test]
    fn absent_request_approval_is_refused_before_credentials_or_network() {
        let response = process(request(json!({})));
        assert_eq!(response["error"]["code"], "approval_required");
    }
    #[test]
    fn prepare_answers_offline_with_the_body_bytes_the_limit_and_the_margin() {
        let prepared = |text: &str, limit: u32| {
            let response = answer(judge(json!({"prepare":true,"completion_limit":limit,
                "payload":{"task":"verify_qa_answer","data":{"text":text},"rubric":"仅合成"}})));
            assert_eq!(response["ok"], true, "{response}");
            assert_eq!(response["prepared"], true);
            assert_eq!(response["dispatched"], false);
            assert_eq!(response["completion_limit"], limit);
            response["reservation_tokens"].as_u64().unwrap()
        };
        let base = prepared("合成材料", 2048);
        assert!(base > 2048 + 65_536);
        // Seven more bytes of material, or a thousand more tokens of limit,
        // are held one for one.
        assert_eq!(prepared("合成材料abcdefg", 2048), base + 7);
        assert_eq!(prepared("合成材料", 3048), base + 1000);
    }
    #[test]
    fn prepare_is_refused_when_it_names_an_audit_file_a_key_a_reservation_or_a_local_operation() {
        let audit = audit_file();
        let codes: Vec<_> = [
            json!({"audit_path":audit}),
            json!({"api_key_env":"SOUL_SYNTHETIC_KEY_NEVER_SET"}),
            json!({"reservation":{"id":"r-1","tokens":100_000}}),
            json!({"operation":"context_select"}),
            json!({"operation":"tool","tool":"search_history"}),
        ]
        .into_iter()
        .map(|extra| {
            let mut value = judge(json!({"prepare":true,"completion_limit":2048}));
            for (key, value_extra) in extra.as_object().unwrap() {
                value[key] = value_extra.clone();
            }
            answer(value)["error"]["code"].clone()
        })
        .collect();
        let written = audit.exists();
        let _ = std::fs::remove_file(&audit);
        assert_eq!(codes, vec![json!("invalid_prepare_request"); 5]);
        assert!(!written);
    }
    #[test]
    fn prepare_needs_approval_an_authorized_origin_and_a_limit_the_serializer_accepts() {
        let code = |extra: Value| {
            let mut value = judge(json!({"prepare":true}));
            for (key, value_extra) in extra.as_object().unwrap() {
                value[key] = value_extra.clone();
            }
            answer(value)["error"]["code"].clone()
        };
        assert_eq!(code(json!({})), "completion_limit_required");
        assert_eq!(
            code(json!({"completion_limit":0})),
            "invalid_completion_limit"
        );
        assert_eq!(
            code(json!({"completion_limit":8193})),
            "invalid_completion_limit"
        );
        assert_eq!(
            code(json!({"completion_limit":2048,"approval":{"confirmed":false}})),
            "approval_required"
        );
        assert_eq!(
            code(json!({"completion_limit":2048,"endpoint":"https://example.invalid"})),
            "origin_not_authorized"
        );
    }
    #[test]
    fn a_dispatch_is_refused_before_the_key_is_read_unless_its_reservation_covers_it() {
        let needed = answer(judge(json!({"prepare":true,"completion_limit":2048})))
            ["reservation_tokens"]
            .as_u64()
            .unwrap();
        // The key variable is never set: a request that gets as far as the key
        // answers key_environment_missing, and none gets further.
        let dispatch = |extra: &Value| {
            let audit = audit_file();
            let mut value = judge(json!({"audit_path":audit,
                "api_key_env":"SOUL_SYNTHETIC_KEY_NEVER_SET"}));
            for (key, value_extra) in extra.as_object().unwrap() {
                value[key] = value_extra.clone();
            }
            let response = answer(value);
            let rows: Vec<Value> = std::fs::read_to_string(&audit)
                .unwrap()
                .lines()
                .map(|line| serde_json::from_str(line).unwrap())
                .collect();
            std::fs::remove_file(audit).unwrap();
            (response, rows)
        };
        let held = |tokens: u64| json!({"id":"r-1","tokens":tokens});
        for (extra, code) in [
            (json!({"completion_limit":2048}), "reservation_required"),
            (
                json!({"reservation":held(needed)}),
                "completion_limit_required",
            ),
            (
                json!({"completion_limit":2048,"reservation":held(needed - 1)}),
                "reservation_insufficient",
            ),
            (
                json!({"completion_limit":2048,"reservation":{"id":"two words","tokens":needed}}),
                "invalid_reservation",
            ),
            (
                json!({"completion_limit":8193,"reservation":held(needed)}),
                "invalid_completion_limit",
            ),
            (
                json!({"completion_limit":2048,"reservation":held(needed)}),
                "key_environment_missing",
            ),
            // Holding more than the request needs is allowed.
            (
                json!({"completion_limit":2048,"reservation":held(needed + 1000)}),
                "key_environment_missing",
            ),
            // Neither: there is no bound to hold, so it is not sent either.
            (json!({}), "completion_limit_required"),
        ] {
            let (response, rows) = dispatch(&extra);
            assert_eq!(response["error"]["code"], code, "{extra}");
            // The answer repeats the limit it was given, and only then.
            assert_eq!(
                response.get("completion_limit"),
                extra.get("completion_limit"),
                "{extra}"
            );
            // Nothing left, so nothing is held: one refused line, no reservation.
            assert_eq!(rows.len(), 1, "{extra}");
            assert_eq!(rows[0]["event"], "refused");
            assert_eq!(rows[0]["dispatched"], false);
            assert!(rows[0].get("reservation_id").is_none(), "{extra}");
            assert!(rows[0].get("reserved_tokens").is_none(), "{extra}");
        }
    }
    #[test]
    fn a_request_that_names_no_limit_is_never_sent_whatever_it_asks_for() {
        // The key variable is never set: a request that got as far as the key
        // would answer key_environment_missing.
        for extra in [
            json!({}),
            json!({"operation":"draft","model":"gpt-6.1-sol"}),
            json!({"operation":"chat","model":"gpt-6.1-sol"}),
            json!({"operation":"agent","model":"gpt-6.1-sol"}),
            json!({"operation":"tool","tool":"draft_reply","model":"gpt-6.1-sol"}),
            // A chat that asks for a reply is routed to the drafting capability.
            json!({"operation":"chat","model":"gpt-6.1-sol",
                "case":{"as_of":10,"context":[],"query":"帮我回一下他刚刚的邀请"}}),
        ] {
            let send = |more: Value| {
                let audit = audit_file();
                let mut value = judge(json!({"audit_path":audit,
                    "api_key_env":"SOUL_SYNTHETIC_KEY_NEVER_SET"}));
                for part in [&extra, &more] {
                    for (key, value_extra) in part.as_object().unwrap() {
                        value[key] = value_extra.clone();
                    }
                }
                let response = answer(value);
                let rows: Vec<Value> = std::fs::read_to_string(&audit)
                    .unwrap()
                    .lines()
                    .map(|line| serde_json::from_str(line).unwrap())
                    .collect();
                std::fs::remove_file(audit).unwrap();
                (response, rows)
            };
            let (response, rows) = send(json!({}));
            assert_eq!(
                response["error"]["code"], "completion_limit_required",
                "{extra}"
            );
            assert_eq!(rows.len(), 1, "{extra}");
            assert_eq!(rows[0]["event"], "refused", "{extra}");
            assert_eq!(rows[0]["dispatched"], false, "{extra}");
            // The same request with a limit and a hold gets as far as the key,
            // so the limit was the only thing it lacked.
            let (response, _) = send(json!({"completion_limit":2048,
                "reservation":{"id":"r-1","tokens":3_000_000}}));
            assert_eq!(
                response["error"]["code"], "key_environment_missing",
                "{extra}"
            );
        }
        // What the bridge answers itself was never going to leave and needs none.
        let local = process(request(json!({"operation":"tool","tool":"search_history"})));
        assert!(local["result"].is_array(), "{local}");
    }
    #[test]
    fn a_request_without_a_limit_is_refused_first_for_what_it_was_refused_for_before() {
        // Runners latch on these answers, so the missing limit must not hide them.
        for (extra, code) in [
            (json!({"approval":{"confirmed":false}}), "approval_required"),
            (
                json!({"endpoint":"https://example.invalid"}),
                "origin_not_authorized",
            ),
            (json!({"variant":"V9"}), "invalid_variant"),
        ] {
            let audit = audit_file();
            let mut value = judge(json!({"audit_path":audit,
                "api_key_env":"SOUL_SYNTHETIC_KEY_NEVER_SET"}));
            for (key, value_extra) in extra.as_object().unwrap() {
                value[key] = value_extra.clone();
            }
            let response = answer(value);
            std::fs::remove_file(audit).unwrap();
            assert_eq!(response["error"]["code"], code, "{extra}");
        }
    }
    #[test]
    fn owner_chat_explicit_reply_requests_route_to_the_same_drafting_capability() {
        let mut value = request(json!({"operation":"chat"}));
        value.case.query = "帮我回一下他刚刚的邀请".into();
        assert!(requests_reply(&value));
        value.case.query = "上周谁找过我".into();
        assert!(!requests_reply(&value));
    }
    #[test]
    fn local_tools_are_time_bounded_and_proposals_never_execute() {
        let response = process(request(json!({"operation":"tool","tool":"search_history",
            "history":[{"message_id":"old","contact_id":"contact-a","timestamp":1,"is_owner":false,"text":"会议"},
                {"message_id":"future","contact_id":"contact-a","timestamp":10,"is_owner":false,"text":"会议"}]})));
        assert_eq!(response["result"].as_array().unwrap().len(), 1);
        assert_eq!(response["result"][0]["message_id"], "old");
        let response = process(request(
            json!({"operation":"tool","tool":"propose_action","arguments":{"action":"send"}}),
        ));
        assert_eq!(response["result"]["executed"], false);
        assert_eq!(response["result"]["requires_owner_approval"], true);
    }
    #[test]
    fn aliases_hide_identifier_shapes_and_reject_unseen_citations() {
        let message = HistoryMessage {
            message_id: "qq:123456789#event:12345678".into(),
            contact_id: "qq:c2c:123456789".into(),
            timestamp: 1,
            is_owner: false,
            text: "你好".into(),
        };
        let aliases = Aliases::new(&[message.clone()]);
        let encoded = aliases.message(&message);
        assert!(!encoded.message_id.contains("123456789"));
        let scrubbed =
            Redactor::new(KnownIdentifiers::new()).scrub_identifiers(&encoded.message_id);
        assert_eq!(scrubbed, encoded.message_id);
        let allowed = BTreeSet::from([encoded.message_id.clone()]);
        assert_eq!(
            citations(
                &format!("[source:{}]", encoded.message_id),
                &aliases,
                &allowed
            )
            .unwrap(),
            vec![message.message_id]
        );
        assert!(citations("[source:not_given]", &aliases, &allowed).is_err());
    }
}
