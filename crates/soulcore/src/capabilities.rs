//! Shared read/draft/proposal capabilities over a caller-authorized snapshot.
//! No database discovery, filesystem access, or side-effect executor lives here.
use crate::commands::policy::{e1_plan, E1Dispatch, E1Outcome, E1Refusal, PolicySession};
use serde::Serialize;
use serde_json::{json, Value};
pub use soul_draft::owner_voice::HistoryMessage as CapabilityMessage;
use soul_policy::e1::{BearerKey, E1Purpose, EndpointTransport};
use soul_policy::hitl::{CapabilityScope, PlanHash};
use soul_policy::net_guard::{NetGuard, Origin};
use soul_policy::redactor::{KnownIdentifiers, RedactedBody};
use std::collections::BTreeSet;

#[derive(Debug)]
pub struct CapabilityContext<'a> {
    history: &'a [CapabilityMessage],
    as_of: i64,
}

#[derive(Debug, Serialize)]
pub struct PersonEvidence {
    pub message_count: usize,
    pub owner_message_count: usize,
    pub latest_timestamp: Option<i64>,
    pub source_message_ids: Vec<String>,
}

impl<'a> CapabilityContext<'a> {
    pub fn new(history: &'a [CapabilityMessage], as_of: i64) -> Self {
        Self { history, as_of }
    }

    pub fn search_history(
        &self,
        query: &str,
        contact_id: &str,
        limit: usize,
    ) -> Vec<CapabilityMessage> {
        let query: BTreeSet<_> = query.chars().filter(|c| !c.is_whitespace()).collect();
        let mut messages: Vec<_> = self
            .history
            .iter()
            .filter(|m| {
                m.timestamp < self.as_of && (contact_id.is_empty() || m.contact_id == contact_id)
            })
            .collect();
        messages.sort_by_key(|m| {
            (
                std::cmp::Reverse(m.text.chars().filter(|c| query.contains(c)).count()),
                std::cmp::Reverse(m.timestamp),
                &m.message_id,
            )
        });
        messages.into_iter().take(limit.min(32)).cloned().collect()
    }

    pub fn get_person(&self, contact_id: &str) -> PersonEvidence {
        let mut messages: Vec<_> = self
            .history
            .iter()
            .filter(|m| m.timestamp < self.as_of && m.contact_id == contact_id)
            .collect();
        messages.sort_by_key(|m| (m.timestamp, &m.message_id));
        PersonEvidence {
            message_count: messages.len(),
            owner_message_count: messages.iter().filter(|m| m.is_owner).count(),
            latest_timestamp: messages.last().map(|m| m.timestamp),
            source_message_ids: messages
                .iter()
                .rev()
                .take(32)
                .map(|m| m.message_id.clone())
                .collect(),
        }
    }

    pub fn propose_action(action: &str, payload: Value) -> Value {
        json!({"type":"propose_action","action":action,"payload":payload,
            "status":"proposed","executed":false,"requires_owner_approval":true})
    }
}

/// Consume the existing exact-plan approval token once, then use the existing
/// transport and refusal path. `confirmed` belongs to this invocation only.
pub fn generate_approved(
    endpoint: &str,
    model: &str,
    key: Option<BearerKey>,
    identifiers: KnownIdentifiers,
    purpose: E1Purpose,
    body: RedactedBody,
    confirmed: bool,
) -> Result<E1Outcome, E1Refusal> {
    prepare_approved(endpoint, model, key, identifiers, purpose, body, confirmed)?.execute()
}

/// A consumed one-request approval, ready for the transport. Callers may record
/// dispatch metadata before executing without retaining or exposing the body.
pub struct ApprovedGeneration {
    dispatch: E1Dispatch,
    completion_limit: Option<u32>,
}

impl std::fmt::Debug for ApprovedGeneration {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str("ApprovedGeneration { .. }")
    }
}

impl ApprovedGeneration {
    /// Bound this request's output using the existing serializer validation.
    /// Once bounded, this owned approval can only keep or reduce its limit.
    pub fn with_completion_limit(mut self, limit: u32) -> Result<Self, &'static str> {
        if self.completion_limit.is_some_and(|current| limit > current) {
            return Err("completion token limit cannot increase");
        }
        self.dispatch = self.dispatch.with_completion_limit(limit)?;
        self.completion_limit = Some(limit);
        Ok(self)
    }

    /// Execute once. Failure to record the caller's dispatch audit should drop
    /// this value; dropping it never sends a request or restores its approval.
    pub fn execute(self) -> Result<E1Outcome, E1Refusal> {
        self.dispatch.execute()
    }
}

/// Prepare through the same policy checks used by ordinary generation. There
/// is no HTTP request until the returned owned value is explicitly executed.
pub fn prepare_approved(
    endpoint: &str,
    model: &str,
    key: Option<BearerKey>,
    identifiers: KnownIdentifiers,
    purpose: E1Purpose,
    body: RedactedBody,
    confirmed: bool,
) -> Result<ApprovedGeneration, E1Refusal> {
    let mut policy = PolicySession::with_user_endpoint(endpoint, identifiers)
        .map_err(soul_policy::net_guard::EgressDenied::from)?;
    let origin = Origin::parse(endpoint).map_err(soul_policy::net_guard::EgressDenied::from)?;
    let transport =
        EndpointTransport::new(origin, 120, key).map_err(|_| E1Refusal::NotConfigured)?;
    policy.configure_endpoint(NetGuard::new(policy.guard().config().clone()), transport);
    let plan = e1_plan(model, policy.guard().config().e1_endpoint(), &body);
    let now_ms = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_err(|_| E1Refusal::NotConfigured)?
        .as_millis()
        .min(u64::MAX as u128) as u64;
    if !confirmed {
        // No token is issued. The ordinary policy path reports the refusal.
        return policy
            .prepare_e1_for(purpose, model, body, uuid::Uuid::nil(), now_ms)
            .map(|dispatch| ApprovedGeneration {
                dispatch,
                completion_limit: None,
            });
    }
    let token = policy
        .issue_token(CapabilityScope::E1Generate, PlanHash::of(&plan), now_ms)
        .map_err(|_| E1Refusal::NotConfigured)?;
    policy
        .prepare_e1_for(purpose, model, body, token.token_id(), now_ms)
        .map(|dispatch| ApprovedGeneration {
            dispatch,
            completion_limit: None,
        })
}
