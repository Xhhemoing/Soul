//! WP10's command surface: draft a reply, summarize a person, and send
//! neither.
//!
//! Thin, like the rest of this module. `soul-draft` decides what a draft says
//! and `soul-policy` decides whether anything may leave; what is here is the
//! wiring, plus the one piece of state that has to outlive a single call.
//!
//! ## Why there are two steps and not one
//!
//! [`DraftSession::prepare`] builds the request body and describes it.
//! [`DraftSession::generate`] sends it. They are separate because the thing
//! between them is a person: the plan the user approves has to be the plan
//! that executes, and `PolicySession::e1_generate` compares the two by hash.
//! A single call would hash a plan nobody had seen.
//!
//! The body is held between the steps rather than rebuilt, for a reason that
//! is easy to miss. A one-shot exemption is consumed when the body is built,
//! so a rebuilt body would be a *different* body — placeheld where the user
//! had confirmed — and the counts the user approved would no longer describe
//! what went out. Holding it also bounds the blast radius: there is room for
//! exactly one prepared body, a second `prepare` replaces it, and a
//! `generate` that runs takes it by value. One body, one request, no way to
//! replay it.
//!
//! The body is bound to the address it was described against as well as to
//! its own shape. `prepare` reads the E1 origin and names it on the screen;
//! `generate` refuses an approval given against a different one, and
//! `Session::set_user_endpoint` throws the preparation away outright.
//!
//! ## What is not here
//!
//! No `send`, and no argument that means one. The one socket this file can
//! reach is `PolicySession::e1_generate`, which goes to the origin the user
//! configured and returns text. Whether the user then sends the draft to
//! anybody is between them and their messaging app.
//!
//! `summarize_person` invents no audit action of its own, and that is
//! deliberate rather than an omission: reading the graph and the evidence rows
//! the graph already cites changes nothing, and
//! `docs/schemas/audit.schema.json` is frozen with no action for it. The
//! entries it can hand back are the ones the *rephrasing* owes — `egress.request`
//! for a request that left, and whatever the refusal already names when one
//! did not. Nothing new is claimed on behalf of the summary itself.

use serde::{Deserialize, Serialize};
use std::time::{Duration, Instant};
use uuid::Uuid;

use soul_draft::analysis::{self, PersonSummary, SummarySource};
use soul_draft::brief::ProfileBrief;
use soul_draft::draft::{BodyFacts, Draft, DraftRequest, Drafter, ReplyGenerator};
use soul_draft::error::{DraftError, GenerationRefused};
use soul_draft::memory_context::{MemoryContext, MemoryContextError};
use soul_draft::task_material::ResolvedTask;
use soul_graph::GraphError;
use soul_policy::audit::AuditContent;
use soul_policy::e1::E1Purpose;
use soul_policy::hitl::{
    ActionKind, ActionRequest, CapabilityScope, HitlDenial, PlanHash, RequestOrigin,
};
use soul_policy::net_guard::Origin;
use soul_policy::redactor::{
    combine_redacted, ExemptionRequest, KnownIdentifiers, OneShotExemption, RedactedBody, Redactor,
    Turn,
};
pub use soul_policy::reply_intent::{ReplyIntent, ReplyIntentError, ReplyIntentKind};
use soul_policy::ReasonCode;
use soul_profile::ProfileError;
use soul_schema::audit::AuditAction;
use soul_schema::contact::ContactClass;
use soul_schema::memory::ForgetState;
use soul_store::SqlCipherStore;
use soul_store_api::types::StoreResult;
use soul_store_api::{BlobStore, GraphStore};

use crate::commands::policy::{e1_plan, E1Dispatch, E1Refusal, PolicySession, TokenRefused};

pub use soul_draft::draft::{
    DraftSource, NeverSent, DEGRADED_NOTICE, ENDPOINT_NOTICE, NOT_SENT_NOTICE, TEMPLATE_NOTICE,
};
pub use soul_draft::template::BODY_SLOT;

// Re-exported so the desktop shell can name what it receives without taking
// `soul-draft` and `soul-policy` as dependencies of its own. A forwarder that
// had them would be a forwarder that could assemble a request body.
pub use soul_draft::brief::ProfileBrief as DraftBrief;
pub use soul_draft::draft::Draft as DraftValue;
pub use soul_policy::redactor::KnownIdentifiers as DraftIdentifiers;

/// What the user is told before a generation request goes out.
///
/// A constant rather than a sentence assembled in the interface, for the same
/// reason WP09 made the cloud notice one: it is a promise about what the
/// build does, and a promise kept in TypeScript is one the Rust tests cannot
/// check.
///
/// It names the request body rather than the panel. The earlier wording said
/// 只有下面这些内容 while the list underneath it is counts, a plan hash and a
/// preparation id — none of which are in the JSON — and said nothing about the
/// owner's profile brief, which is. `soul_policy::e1::E1RequestPlan::json_body`
/// and `soul_draft::draft` are the two places to check this against: a model
/// name, one fixed system instruction, and one user-material message holding
/// the current [`ProfileBrief`] and reply intent separately from quoted history.
pub const E1_PLAN_NOTICE: &str = "确认之后，会发到你自己配置的模型端点的是这些：模型名、\
     一段固定的系统指令，以及下面预览的完整脱敏材料。当前材料部分包括你自己的档案摘要\
     （口吻、口吻来源、有证据支持的要点，和「工作假设，非临床结论」那句）、\
     本次回复意图和补充事实；历史引用部分包括本次纳入的粘贴内容、记忆、洞察或会话片段，\
     其中的本人历史发言也不代表本次意图。第三人正文默认占位，会话片段中的本人历史正文也默认占位；\
     只有你对这一条或本次完整片段二次确认按原文带上时，才在本次请求中带上相应原文，\
     姓名与账号仍然占位。下面的段数、计划哈希与准备编号是给你核对用的，\
     不在发出去的内容里。草稿生成之后仍然由你自己决定要不要发出去，Soul 不会替你发送。";

/// The first half of the sentence that names where this preparation goes.
///
/// [`E1_PLAN_NOTICE`] says 你自己配置的模型端点 and never which one, and 设置 and
/// 起草 are two pages over one [`crate::commands::session::Session`]: a plan
/// described against one address and approved after the address changed would
/// be a request the user agreed to send somewhere else. So the origin is read
/// when the body is built, written into the sentence the user reads, and kept
/// on the preparation — [`DraftSession::generate`] refuses anything that is
/// not that origin, and 设置 throws the preparation away when the address
/// moves.
///
/// What is named is an [`Origin`] rather than the string that was typed:
/// scheme, host and port, with the path, the query and any credentials
/// already gone — `Origin::parse` refuses a `user:password@host` authority
/// outright. A screen is a thing that ends up in screenshots, which is the
/// same reason
/// [`ENDPOINT_UNPARSABLE_NOTICE`](crate::commands::session::ENDPOINT_UNPARSABLE_NOTICE)
/// declines to read a refused address back.
pub const E1_PLAN_ENDPOINT_HEAD: &str = "这一次会发到你在设置里填的这个地址：";

/// And the second half: what the address being named actually buys.
pub const E1_PLAN_ENDPOINT_TAIL: &str = "。这份准备只对这一个地址有效——\
     中途在设置里换了地址或者清掉它，这份准备就作废，要重新准备一次给你看。\
     从准备起两分钟内有效；资料变化或撤回后，旧回复也不会显示。";

/// The same sentence for a session that has no address to name.
///
/// Preparing works with nothing configured, because that is what lets the
/// confirmation screen exist at all. What the screen must not do is let the
/// absence go unmentioned and read as 已配置.
pub const E1_PLAN_NO_ENDPOINT_NOTICE: &str = "设置里现在没有填模型端点，\
     所以这一次准备没有地方可以发：按下确认只会得到一次拒绝，什么都不会离开这台机器。";

/// The model name a session uses until the user names one.
///
/// It only ever reaches anything once an endpoint is configured — the
/// deterministic template does not consult it, and with no endpoint there is
/// nobody to send a model name to. Naming it plainly beats an empty string
/// that would look like a bug in a request log.
pub const UNNAMED_MODEL: &str = "unnamed-model";

/// A byte ceiling on the real serialized generation request, not an
/// estimated tokenizer budget and not an algorithm-family constant.
pub const MAX_MEMORY_REQUEST_BYTES: usize = 64 * 1024;

pub const MEMORY_PLAN_NOTICE: &str = "本次记忆参考独立于档案；保存的记录未经事实、当前性或语义冲突核验。只有你另行勾选的本人记忆原文会作为素材提供给端点，其余记忆正文占位；粘贴消息的原文豁免不覆盖记忆。下方请求材料预览与保留引用来自最终实际请求，超出字节预算的整条材料已移除。";

/// The drafting state one Soul session carries.
///
/// `identifiers` has to be the same set the [`PolicySession`] was built with:
/// both hold a [`Redactor`], and two redactors that disagree about who exists
/// would placehold different things. The shell builds one
/// [`KnownIdentifiers`] with [`known_identifiers`] and hands it to both, which
/// is what [`DraftSession::set_identifiers`] and
/// [`PolicySession::set_identifiers`] are for.
#[derive(Debug)]
pub struct DraftSession {
    drafter: Drafter,
    /// Room for exactly one. See the module docs.
    pending: Option<Pending>,
}

/// A body that has been built and described, waiting for a person.
#[derive(Debug)]
struct Pending {
    id: Uuid,
    expires_at: Instant,
    request: DraftRequest,
    body: RedactedBody,
    facts: BodyFacts,
    plan_hash: PlanHash,
    /// The E1 origin this body was described against, if there was one.
    ///
    /// Also included in the plan hash by `e1_plan`. It is held here so
    /// [`DraftSession::generate`] compares it: an approval is an answer to a
    /// sentence that named an address, so it authorizes that address and no
    /// other. `None` is a preparation described while 设置 was empty, which
    /// authorizes nothing at all.
    origin: Option<Origin>,
}

impl DraftSession {
    pub fn new(model: impl Into<String>, identifiers: KnownIdentifiers) -> DraftSession {
        DraftSession {
            drafter: Drafter::new(Redactor::new(identifiers), model),
            pending: None,
        }
    }

    pub fn model(&self) -> &str {
        self.drafter.model()
    }

    pub(crate) fn set_model(&mut self, model: String) {
        self.drafter = Drafter::new(self.drafter.redactor().clone(), model);
        self.pending = None;
    }

    /// Teach this session's redactor who exists, keeping the model name.
    ///
    /// `Redactor` holds its set by value and `Drafter` holds the redactor, so
    /// the pair is rebuilt rather than reached into. Only the set changes: a
    /// shell that has just read the contact rows has not changed which model
    /// it is asking.
    ///
    /// Any prepared body is dropped. It was redacted under the previous set,
    /// and a body built before Soul knew a name is exactly the one that must
    /// not be what a later approval sends — the counts the user read would
    /// still describe it, because a name placeheld inside a turn changes
    /// neither `third_party_turns` nor `placeheld_turns`.
    pub fn set_identifiers(&mut self, identifiers: KnownIdentifiers) {
        let model = self.drafter.model().to_owned();
        self.drafter = Drafter::new(Redactor::new(identifiers), model);
        self.pending = None;
    }

    /// The plan hash the user is currently being asked about, if any.
    pub fn pending_plan_hash(&self) -> Option<&PlanHash> {
        self.pending.as_ref().map(|pending| &pending.plan_hash)
    }

    pub(crate) fn pending_preparation_id(&self) -> Option<String> {
        self.pending.as_ref().map(|pending| pending.id.to_string())
    }

    /// Throw away a prepared body without sending it.
    ///
    /// The honest answer to a user who read the plan and said no. Returns
    /// whether there was anything to throw away.
    pub fn discard(&mut self) -> bool {
        self.pending.take().is_some()
    }

    /// AC-17: draft with no key, no model and no socket.
    ///
    /// No body is built on this path, so there is nothing for a bug to leak.
    /// `origin` is a parameter rather than a default: a request the WebView
    /// made because somebody clicked is [`RequestOrigin::User`], and a caller
    /// that derived one from imported text has to say so and be refused.
    pub fn draft_offline(
        &self,
        policy: &mut PolicySession,
        request: &DraftRequest,
        origin: RequestOrigin,
        now_ms: u64,
    ) -> Result<Drafted, DraftRefusal> {
        allow(policy, ActionKind::DraftReply, origin, now_ms)?;
        let draft = self.drafter.draft_offline(request)?;
        Ok(Drafted {
            audit: draft.audit(),
            draft,
        })
    }

    /// [`DraftSession::draft_offline`] for a task the core resolved: the same
    /// check, the same local template, with the task's stance and register.
    pub fn draft_offline_resolved(
        &self,
        policy: &mut PolicySession,
        request: &DraftRequest,
        task: &ResolvedTask,
        origin: RequestOrigin,
        now_ms: u64,
    ) -> Result<Drafted, DraftRefusal> {
        allow(policy, ActionKind::DraftReply, origin, now_ms)?;
        let draft = self.drafter.draft_offline_resolved(request, task)?;
        Ok(Drafted {
            audit: draft.audit(),
            draft,
        })
    }

    /// Step one of the endpoint path: redact, describe, and stop.
    ///
    /// Nothing leaves here. What comes back is what the user is being asked
    /// to approve, and its hash is what [`DraftSession::generate`] will be
    /// held to — as is the address it names, which is read here rather than
    /// when the approval comes back.
    pub fn prepare(
        &mut self,
        policy: &mut PolicySession,
        request: DraftRequest,
        exemption: Option<OneShotExemption>,
        origin: RequestOrigin,
        now_ms: u64,
    ) -> Result<E1DraftPlan, DraftRefusal> {
        allow(policy, ActionKind::GenerateWithUserEndpoint, origin, now_ms)?;

        let body = self.drafter.redact(&request, exemption)?;
        Ok(self.hold_prepared(policy, request, body))
    }

    pub(crate) fn prepare_segment(
        &mut self,
        policy: &mut PolicySession,
        request: DraftRequest,
        include_original: bool,
    ) -> Result<E1DraftPlan, DraftRefusal> {
        allow(
            policy,
            ActionKind::GenerateWithUserEndpoint,
            RequestOrigin::User,
            soul_policy::clock::now_unix_millis(),
        )?;
        self.pending = None;
        let body = self.drafter.redact_segment(&request, include_original)?;
        if soul_policy::e1::encoded_chat_body(E1Purpose::Draft, self.drafter.model(), &body).len()
            > MAX_MEMORY_REQUEST_BYTES
        {
            return Err(DraftRefusal::RequestTooLarge);
        }
        let mut plan = self.hold_prepared(policy, request, body);
        plan.notice=format!("本次仅起草，不发送回复。所选完整会话片段（含本人历史）默认全部正文占位；完整预览后明确确认，仅本次可提供整段脱敏正文，姓名和账号仍占位。每次重新准备都需要重新确认。{}",plan_notice(policy.guard().config().e1_endpoint()));
        Ok(plan)
    }

    /// Build once, then remove complete memory suffix entries until the
    /// actual transport serializer fits. The base original-turn exemption
    /// is consumed exactly once; memory redaction never receives it.
    pub fn prepare_with_memory(
        &mut self,
        policy: &mut PolicySession,
        request: DraftRequest,
        memory: &MemoryContext,
        exemption: Option<OneShotExemption>,
        origin: RequestOrigin,
        now_ms: u64,
    ) -> Result<MemoryPrepared, DraftRefusal> {
        allow(policy, ActionKind::GenerateWithUserEndpoint, origin, now_ms)?;
        // An unsuccessful replacement must not leave an older preparation
        // available for an approval that the new screen no longer describes.
        self.pending = None;
        let mut material = self
            .drafter
            .redact_memory_context(&request, memory, exemption)?;
        loop {
            let body = material.body()?;
            let encoded_bytes =
                soul_policy::e1::encoded_chat_body(E1Purpose::Draft, self.drafter.model(), &body)
                    .len();
            if encoded_bytes <= MAX_MEMORY_REQUEST_BYTES {
                let body_preview = body.as_str().to_owned();
                let retained_memory_ids = material.retained_memory_ids();
                let endpoint_owner_ids = material.endpoint_owner_ids();
                let mut plan = self.hold_prepared(policy, request, body);
                plan.notice.push_str(MEMORY_PLAN_NOTICE);
                return Ok(MemoryPrepared {
                    plan,
                    retained_memory_ids,
                    endpoint_owner_ids,
                    encoded_bytes,
                    body_preview,
                });
            }
            if !material.trim_last() {
                return Err(DraftRefusal::RequestTooLarge);
            }
        }
    }

    fn prepare_with_insight(
        &mut self,
        policy: &mut PolicySession,
        request: DraftRequest,
        material: InsightMaterial<'_>,
        exemption: Option<OneShotExemption>,
    ) -> Result<InsightPrepared, DraftRefusal> {
        allow(
            policy,
            ActionKind::GenerateWithUserEndpoint,
            RequestOrigin::User,
            soul_policy::clock::now_unix_millis(),
        )?;
        self.pending = None;
        // The one-shot exemption belongs only to the pasted turn. The
        // trusted aggregate uses its existing anonymous redaction factory.
        let base = if let Some(goal) = material.goal {
            // Reuse OwnerExcerpt redaction, but never its suffix trimming:
            // the complete explicitly selected goal must fit with statistics.
            self.drafter
                .redact_memory_context(&request, goal, exemption)?
                .body()?
        } else {
            self.drafter.redact(&request, exemption)?
        };
        let statistics = if material.include_counts {
            analysis::summary_body(material.selected.counts(), policy.redactor())
        } else {
            policy.redactor().redact_for_e1(&[Turn::new(
                Uuid::now_v7(),
                soul_schema::common::SealedSubject::Owner,
                "[本次统计仅供本地参考，计数未向端点提供]",
            )])
        };
        let body =
            combine_redacted(&[&base, &statistics]).map_err(|_| DraftRefusal::RequestTooLarge)?;
        let encoded_bytes =
            soul_policy::e1::encoded_chat_body(E1Purpose::Draft, self.drafter.model(), &body).len();
        if encoded_bytes > MAX_MEMORY_REQUEST_BYTES {
            return Err(DraftRefusal::RequestTooLarge);
        }
        let body_preview = body.as_str().to_owned();
        let mut plan = self.hold_prepared(policy, request, body);
        plan.notice
            .push_str(" 统计引用仅说明本次统计材料的出处，不代表生成草稿逐句已获事实验证。");
        Ok(InsightPrepared {
            plan,
            encoded_bytes,
            body_preview,
            includes_counts: material.include_counts,
            includes_goal: material.goal.is_some(),
        })
    }

    fn hold_prepared(
        &mut self,
        policy: &PolicySession,
        request: DraftRequest,
        body: RedactedBody,
    ) -> E1DraftPlan {
        let facts = BodyFacts::of(&body);
        let plan_hash = PlanHash::of(&e1_plan(
            self.drafter.model(),
            policy.guard().config().e1_endpoint(),
            &body,
        ));
        let id = Uuid::now_v7();
        let endpoint = policy.guard().config().e1_endpoint().cloned();
        let notice = plan_notice(endpoint.as_ref());
        let body_preview = body.as_str().to_owned();

        // A second prepare replaces the first, so an unapproved body cannot
        // sit around waiting for a token that was issued for another one.
        self.pending = Some(Pending {
            id,
            expires_at: Instant::now()
                + Duration::from_millis(soul_policy::hitl::DEFAULT_TOKEN_TTL_MS),
            request,
            body,
            facts,
            plan_hash: plan_hash.clone(),
            origin: endpoint,
        });

        E1DraftPlan {
            preparation_id: id.to_string(),
            plan_hash: plan_hash.as_str().to_owned(),
            model: self.drafter.model().to_owned(),
            origin: policy
                .guard()
                .config()
                .e1_endpoint()
                .map(ToString::to_string),
            third_party_turns: facts.third_party_turns,
            placeheld_turns: facts.placeheld_turns,
            carries_exempted_original: facts.carries_exempted_original,
            body_preview,
            notice,
            not_sent_notice: NOT_SENT_NOTICE.to_owned(),
        }
    }

    /// Step two: the user approved this exact preparation, so run it.
    ///
    /// Both halves of the approval are checked, and they catch different
    /// mistakes:
    ///
    /// * the plan hash catches a body whose *shape* is not the one described
    ///   — a different model, a turn that is no longer placeheld — and it is
    ///   checked again inside `PolicySession::e1_generate` against the plan
    ///   the token was minted for;
    /// * the preparation id catches a body that is a different body of the
    ///   same shape. The plan carries counts and no prose, on purpose, so two
    ///   pastes with one third-party turn each hash identically. Without the
    ///   id, an approval the user gave for one message would send another.
    ///
    /// Neither of them can catch the third mistake, because it is not about
    /// the body at all: the address. The plan named one, so the approval is
    /// an answer about that one, and an endpoint changed on 设置 in between
    /// would otherwise be where an approved body went.
    ///
    /// The token is minted here because this call *is* the approval: the
    /// ledger's job is to make sure one click buys one request.
    ///
    /// The preparation is matched before it is taken, and what happens to it
    /// afterwards depends on which check said no. An id or a hash that does
    /// not match is a confirmation that did not come from the panel on
    /// screen — a stale echo, a replay, a shell that invented one — and the
    /// panel is still there, so the body stays and a correct approval can
    /// still spend it. An address that is not the one the plan named is the
    /// other way round: what the user read is no longer true of anything, so
    /// the body goes. Taking on success is what makes one click one request;
    /// taking first only ever cost a user their confirmation screen.
    pub fn generate(
        &mut self,
        policy: &mut PolicySession,
        approval: &Approval,
        now_ms: u64,
    ) -> Result<Drafted, DraftRefusal> {
        let execution = self.dispatch(policy, approval, now_ms)?.execute();
        let draft = execution.result?;
        let mut audit = execution.egress_audit;
        audit.extend(draft.audit());
        Ok(Drafted { draft, audit })
    }

    /// Match and consume the held body, without waiting on the endpoint.
    pub(crate) fn dispatch(
        &mut self,
        policy: &mut PolicySession,
        approval: &Approval,
        now_ms: u64,
    ) -> Result<DraftWork, DraftRefusal> {
        let Some(held) = self.pending.as_ref() else {
            return Err(DraftRefusal::NothingPrepared);
        };
        if approval.preparation_id != held.id.to_string() {
            return Err(DraftRefusal::NotThePreparedRequest);
        }
        if held.plan_hash.as_str() != approval.plan_hash {
            return Err(HitlDenial::PlanHashMismatch {
                approved: approval.plan_hash.clone(),
                current: held.plan_hash.as_str().to_owned(),
            }
            .into());
        }
        if Instant::now() >= held.expires_at {
            self.pending = None;
            return Err(DraftRefusal::Expired);
        }

        let described = held.origin.clone();
        let current = policy.guard().config().e1_endpoint();
        let bound = described.as_ref() == current;
        let configured = current.is_some();
        if !configured {
            // The same refusal `e1_generate` would have reached a step later,
            // decided here so that a plan describing an address that has gone
            // is not left sitting where the next approval could spend it.
            self.pending = None;
            return Err(E1Refusal::NotConfigured.into());
        }
        if !bound {
            self.pending = None;
            return Err(DraftRefusal::NotThePreparedEndpoint);
        }
        let pending = self.pending.take().expect("the preparation just matched");

        let token = policy
            .issue_token(
                CapabilityScope::E1Generate,
                pending.plan_hash.clone(),
                now_ms,
            )
            .map_err(DraftRefusal::Token)?;
        let dispatch = policy.prepare_e1_for(
            E1Purpose::Draft,
            self.drafter.model(),
            pending.body,
            token.token_id(),
            now_ms,
        )?;
        Ok(DraftWork {
            drafter: self.drafter.clone(),
            request: pending.request,
            facts: pending.facts,
            expires_at: pending.expires_at,
            dispatch,
        })
    }
}

/// An immutable snapshot; it borrows neither Session, PolicySession nor store.
pub(crate) struct DraftWork {
    drafter: Drafter,
    request: DraftRequest,
    facts: BodyFacts,
    pub(crate) expires_at: Instant,
    dispatch: E1Dispatch,
}

pub(crate) struct DraftExecution {
    pub(crate) result: Result<Draft, DraftRefusal>,
    /// Kept even when parsing or later source validation rejects the reply.
    pub(crate) egress_audit: Vec<AuditContent>,
}

impl DraftWork {
    pub(crate) fn execute(self) -> DraftExecution {
        if Instant::now() >= self.expires_at {
            return DraftExecution {
                egress_audit: Vec::new(),
                result: Err(DraftRefusal::Expired),
            };
        }
        match self.dispatch.execute() {
            Ok(outcome) => DraftExecution {
                egress_audit: vec![outcome.audit()],
                result: self
                    .drafter
                    .finish_reply(&self.request, self.facts, &outcome.body)
                    .map_err(Into::into),
            },
            Err(refusal) => DraftExecution {
                egress_audit: Vec::new(),
                result: Err(refusal.into()),
            },
        }
    }
}

/// What the confirmation panel says, with the address it is about in it.
///
/// Composed here rather than in the interface for the reason
/// [`E1_PLAN_NOTICE`] is a constant at all: it is a promise about where a
/// request goes, and a sentence assembled in TypeScript is one no Rust test
/// reads. The panel renders `E1DraftPlan::notice` verbatim.
fn plan_notice(endpoint: Option<&Origin>) -> String {
    match endpoint {
        Some(origin) => {
            format!("{E1_PLAN_NOTICE}{E1_PLAN_ENDPOINT_HEAD}{origin}{E1_PLAN_ENDPOINT_TAIL}")
        }
        None => format!("{E1_PLAN_NOTICE}{E1_PLAN_NO_ENDPOINT_NOTICE}"),
    }
}

/// One draft, and what the chain is owed for it.
///
/// The entries are handed back rather than written, exactly as `policy.rs`
/// and `fileplan.rs` do it: the caller holds the open store, and an entry
/// written from here would be written twice by a caller that also audits.
#[derive(Debug, Clone, PartialEq)]
pub struct Drafted {
    /// The value the shell receives. `tests/never_sends.rs` in `soul-draft`
    /// pins its shape, which is why this is the draft itself and not a view
    /// assembled here — one surface, one test.
    pub draft: Draft,
    pub audit: Vec<AuditContent>,
}

/// The helper's local preview also names the selected memory material.
/// Debug deliberately carries no request material.
#[derive(Clone, PartialEq, Eq, Serialize)]
pub struct MemoryPrepared {
    pub plan: E1DraftPlan,
    pub retained_memory_ids: Vec<Uuid>,
    pub endpoint_owner_ids: Vec<Uuid>,
    pub encoded_bytes: usize,
    pub body_preview: String,
}

impl std::fmt::Debug for MemoryPrepared {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter
            .debug_struct("MemoryPrepared")
            .field("plan", &self.plan)
            .field("retained_memory_ids", &self.retained_memory_ids)
            .field("endpoint_owner_ids", &self.endpoint_owner_ids)
            .field("encoded_bytes", &self.encoded_bytes)
            .finish_non_exhaustive()
    }
}

/// The complete selected statistics item fits, or preparation is refused.
#[derive(Clone, PartialEq, Eq, Serialize)]
pub struct InsightPrepared {
    pub plan: E1DraftPlan,
    pub encoded_bytes: usize,
    pub body_preview: String,
    pub includes_counts: bool,
    pub includes_goal: bool,
}

impl std::fmt::Debug for InsightPrepared {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter
            .debug_struct("InsightPrepared")
            .field("plan", &self.plan)
            .field("encoded_bytes", &self.encoded_bytes)
            .field("includes_counts", &self.includes_counts)
            .field("includes_goal", &self.includes_goal)
            .finish_non_exhaustive()
    }
}

/// What the user reads before deciding whether anything may leave.
///
/// Includes the complete redacted user material held for this preparation,
/// so the user can inspect exactly what they will approve. Debug omits that
/// material, including when another prepared value contains this plan.
#[derive(Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct E1DraftPlan {
    /// Which preparation this is. Echoed back on approval; see
    /// [`DraftSession::generate`] for why the hash alone is not enough.
    pub preparation_id: String,
    pub plan_hash: String,
    pub model: String,
    pub origin: Option<String>,
    pub third_party_turns: usize,
    pub placeheld_turns: usize,
    /// True only when the user has already confirmed twice for one turn.
    pub carries_exempted_original: bool,
    /// Copied from the same held RedactedBody; excludes the fixed transport
    /// instructions and JSON envelope and is never rebuilt for the preview.
    pub body_preview: String,
    pub notice: String,
    pub not_sent_notice: String,
}

impl std::fmt::Debug for E1DraftPlan {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter
            .debug_struct("E1DraftPlan")
            .field("preparation_id", &self.preparation_id)
            .field("plan_hash", &self.plan_hash)
            .field("model", &self.model)
            .field("third_party_turns", &self.third_party_turns)
            .field("placeheld_turns", &self.placeheld_turns)
            .field("carries_exempted_original", &self.carries_exempted_original)
            .field("notice", &self.notice)
            .field("not_sent_notice", &self.not_sent_notice)
            .finish_non_exhaustive()
    }
}

impl E1DraftPlan {
    /// The answer to press-approve, built from the plan the user was shown.
    pub fn approval(&self) -> Approval {
        Approval {
            preparation_id: self.preparation_id.clone(),
            plan_hash: self.plan_hash.clone(),
        }
    }
}

/// What the shell sends back when the user says yes.
///
/// Both fields come from the [`E1DraftPlan`] that was on screen. A shell that
/// invented either one is a shell approving something nobody read.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Approval {
    pub preparation_id: String,
    pub plan_hash: String,
}

/// The pair of sessions a shell with no store yet starts from.
///
/// Both are built here rather than separately because they have to agree:
/// each holds a [`Redactor`], and two redactors that knew about different
/// names would placehold different things. Nothing is configured, so nothing
/// can leave; and the set is empty, because the contact rows that fill it need
/// an open store and this is the constructor for a caller that has none. A
/// caller that does have one calls [`known_identifiers`] and hands the answer
/// to both sessions — `Session::sync_identifiers` is the one place in the
/// product that does. The shape-based scrub still catches addresses, handles
/// and long digit runs, and a third-party turn is placeheld whole regardless
/// of who is in it.
pub fn closed_session() -> (DraftSession, PolicySession) {
    (
        DraftSession::new(UNNAMED_MODEL, KnownIdentifiers::new()),
        PolicySession::closed(),
    )
}

/// The names and contact ids in this store, as the one set both redactors are
/// given.
///
/// The other end of what [`closed_session`] cannot do. Shape matching catches
/// what looks like an identifier — an address, an `@handle`, a run of digits
/// long enough to be a phone number — and nothing can make it catch 李雷,
/// which is two characters that also occur in ordinary sentences. Only a list
/// of the names this machine actually holds can, and the display labels on the
/// contact rows are that list.
///
/// Every row's `contact_id` goes in as an account, whatever its class or
/// forget state. Owner text can quote one, and an owner memory can outlive the
/// person it names; forgetting leaves their row behind as a tombstone, so the
/// id is not something the forget destroyed. The scrub matches exact text:
/// what is registered is the hyphenated lowercase form `Uuid`'s `Display`
/// writes, and an id retyped in another case or shape is not caught. Names
/// are scrubbed before accounts, so a registered name that occurs inside an
/// id — `bead`, `55` — is replaced first and leaves pieces the account no
/// longer matches.
///
/// Four kinds of row contribute no name, and each omission is a decision:
///
/// * [`ContactClass::Owner`]. PRODUCT_LOCK's placeholder is for 第三人姓名;
///   registering the user's own name would redact them out of their own
///   drafts, and the brief that travels with every request is written in it.
/// * anybody whose [`ForgetState`] is no longer `Active`. A name Soul has been
///   told to forget is not a name it may keep in a set in memory.
/// * a label whose content key has been destroyed. [`BlobStore::open`] answers
///   `ContentKeyDestroyed`, and one unreadable label leaves that person out
///   rather than costing the other names their placeholder.
/// * a contact with no label at all, which is most of a `soul-import-v1`
///   corpus: those lines carry a `sender_id` and no display name.
///
/// `identifiers` is not read. Those are digests — `soul-import` hashes a
/// handle before it is written — and there is nothing here that tries to turn
/// one back into a number. Numbers and handles are the shapes the scrub
/// already covers.
///
/// Labels are opened, which is the reason this is here rather than in
/// `graph.rs`: that module draws people and states that it opens no seal, and
/// the view it builds still carries no name. What is opened here goes into a
/// redactor and nowhere else — not to the interface, not into an audit entry,
/// and not into `config.json`.
pub fn known_identifiers(store: &SqlCipherStore) -> StoreResult<KnownIdentifiers> {
    let mut identifiers = KnownIdentifiers::new();
    for contact in store.list_contacts()? {
        identifiers.add_account(&contact.contact_id.to_string());
        if contact.contact_class == ContactClass::Owner
            || contact.forget_state != ForgetState::Active
        {
            continue;
        }
        let Some(sealed) = contact.display_label_ref.as_ref() else {
            continue;
        };
        let Ok(opened) = store.open(sealed) else {
            continue;
        };
        if let Ok(label) = String::from_utf8(opened) {
            identifiers.add_name(label.trim());
        }
    }
    Ok(identifiers)
}

/// Draft a reply to something a person pasted into the interface.
///
/// The one-call entry point a desktop shell binds, and the two small
/// decisions in it are the ones a thin forwarder should not be making:
///
/// * the origin is [`RequestOrigin::User`], because a call arriving over the
///   IPC is a click. A caller that derived the text from imported content has
///   to go through [`DraftSession::draft_offline`] and say so;
/// * the clock is read here. `soul-policy`'s clock module says nothing reads
///   it except at the outermost edge, and a shell entry point is that edge.
///
/// The paste is one third-party turn by construction. Soul cannot tell from
/// the text whose words they are, and the safe reading of "I pasted a message
/// I received" is the one that keeps it off the wire.
///
/// The brief is a parameter rather than [`ProfileBrief::neutral`], because
/// AC-07 is about the voice the user pinned reaching the thing that writes:
/// a caller with a store open builds one with [`brief`], and a caller with no
/// store — the headless smoke, a session whose database did not open — passes
/// the neutral one and gets the voice a blank profile would have given anyway.
///
/// What comes back is [`Drafted`], not the draft alone. The entries are the
/// caller's to append for the reason the type says: whoever holds the open
/// store is the one that can write them, and a draft whose `draft.create`
/// entry was dropped on the floor is a draft `/audit` never heard about.
///
/// This is the local path: no request body is built, so there is nothing for
/// a bug to leak. The endpoint path is [`DraftSession::prepare`] and
/// [`DraftSession::generate`], which need a screen for the person in between.
pub fn draft_pasted(
    drafting: &DraftSession,
    policy: &mut PolicySession,
    brief: ProfileBrief,
    pasted: &str,
) -> Result<Drafted, DraftRefusal> {
    let request = DraftRequest::from_paste(brief, pasted);
    drafting.draft_offline(
        policy,
        &request,
        RequestOrigin::User,
        soul_policy::clock::now_unix_millis(),
    )
}

/// The template remains a template. Selected prose and citations are
/// returned separately by the Session adapter, never pasted into its text.
pub fn draft_pasted_with_memory(
    drafting: &DraftSession,
    policy: &mut PolicySession,
    brief: ProfileBrief,
    pasted: &str,
    memory: &MemoryContext,
) -> Result<Drafted, DraftRefusal> {
    let request = DraftRequest::from_paste(brief, pasted);
    memory.validate_for(&request)?;
    let mut result = drafting.draft_offline(
        policy,
        &request,
        RequestOrigin::User,
        soul_policy::clock::now_unix_millis(),
    )?;
    result.draft.injection_signals.extend(
        memory
            .injection_signals()
            .into_iter()
            .map(|signal| signal.as_str().to_owned()),
    );
    result.draft.injection_signals.sort();
    result.draft.injection_signals.dedup();
    result.audit = result.draft.audit();
    Ok(result)
}

/// Step one of the endpoint path, for something a person pasted.
///
/// The sibling of [`draft_pasted`], and the two make the same two decisions:
/// the origin is [`RequestOrigin::User`] because a call arriving over the IPC
/// is a click, and the clock is read here because a shell entry point is the
/// outermost edge.
///
/// What comes back is a description, not a draft. Nothing has left: the body
/// is built and held so that the counts the user is about to read are the
/// counts of the request that would go out, and [`generate_prepared`] is the
/// only thing that can spend it.
///
/// `include_original` is the second confirmation PRODUCT_LOCK asks for, and
/// the screen it comes from is the confirmation panel: the user has already
/// read a plan saying every third-party turn is placeheld, and pressing
/// 「这一条按原文带上」 prepares the same paste again with this set. It is an
/// argument rather than state for the reason [`OneShotExemption`] is consumed
/// by value — a later call that does not pass `true` is placeheld again,
/// because there is nowhere for the permission to have been kept.
///
/// A paste is one third-party turn by construction, so there is exactly one
/// id an exemption could name.
///
/// The brief travels in the body's material slot, so the voice the user
/// pinned is part of what the plan's counts describe and part of what the
/// endpoint is asked to write like. See [`draft_pasted`] for why it is a
/// parameter.
pub fn prepare_pasted(
    drafting: &mut DraftSession,
    policy: &mut PolicySession,
    brief: ProfileBrief,
    pasted: &str,
    include_original: bool,
) -> Result<E1DraftPlan, DraftRefusal> {
    prepare_pasted_with_intent(drafting, policy, brief, pasted, include_original, None)
}
pub fn prepare_pasted_with_intent(
    drafting: &mut DraftSession,
    policy: &mut PolicySession,
    brief: ProfileBrief,
    pasted: &str,
    include_original: bool,
    intent: Option<ReplyIntent>,
) -> Result<E1DraftPlan, DraftRefusal> {
    let request = DraftRequest::from_paste(brief, pasted).with_intent(intent.unwrap_or_default());
    let exemption = match include_original {
        true => request
            .third_party_turn_ids()
            .first()
            .and_then(|turn_id| ExemptionRequest::for_turn(*turn_id).confirm(true)),
        false => None,
    };
    drafting.prepare(
        policy,
        request,
        exemption,
        RequestOrigin::User,
        soul_policy::clock::now_unix_millis(),
    )
}

pub fn prepare_pasted_with_memory(
    drafting: &mut DraftSession,
    policy: &mut PolicySession,
    brief: ProfileBrief,
    pasted: &str,
    include_original: bool,
    memory: &MemoryContext,
) -> Result<MemoryPrepared, DraftRefusal> {
    prepare_pasted_with_memory_and_intent(
        drafting,
        policy,
        brief,
        pasted,
        include_original,
        memory,
        None,
    )
}
pub fn prepare_pasted_with_memory_and_intent(
    drafting: &mut DraftSession,
    policy: &mut PolicySession,
    brief: ProfileBrief,
    pasted: &str,
    include_original: bool,
    memory: &MemoryContext,
    intent: Option<ReplyIntent>,
) -> Result<MemoryPrepared, DraftRefusal> {
    let request = DraftRequest::from_paste(brief, pasted).with_intent(intent.unwrap_or_default());
    let exemption = if include_original {
        request
            .third_party_turn_ids()
            .first()
            .and_then(|turn_id| ExemptionRequest::for_turn(*turn_id).confirm(true))
    } else {
        None
    };
    drafting.prepare_with_memory(
        policy,
        request,
        memory,
        exemption,
        RequestOrigin::User,
        soul_policy::clock::now_unix_millis(),
    )
}

pub(crate) struct InsightMaterial<'a> {
    pub selected: &'a super::insights::SelectedInsightContext,
    pub include_counts: bool,
    pub goal: Option<&'a MemoryContext>,
}

pub(crate) fn prepare_pasted_with_insight_and_intent(
    drafting: &mut DraftSession,
    policy: &mut PolicySession,
    brief: ProfileBrief,
    pasted: &str,
    include_original: bool,
    material: InsightMaterial<'_>,
    intent: Option<ReplyIntent>,
) -> Result<InsightPrepared, DraftRefusal> {
    let request = DraftRequest::from_paste(brief, pasted).with_intent(intent.unwrap_or_default());
    let exemption = if include_original {
        request
            .third_party_turn_ids()
            .first()
            .and_then(|turn_id| ExemptionRequest::for_turn(*turn_id).confirm(true))
    } else {
        None
    };
    drafting.prepare_with_insight(policy, request, material, exemption)
}

/// Step two: the user read the plan and approved this exact preparation.
///
/// The approval has to echo both halves of what was on screen, and the
/// address the screen named has to still be the one configured. An approval
/// that names another preparation, or another shape of the same preparation,
/// reaches no endpoint; nor does one given against an address that has since
/// changed, which [`DraftSession::generate`] discards the preparation over.
pub fn generate_prepared(
    drafting: &mut DraftSession,
    policy: &mut PolicySession,
    approval: &Approval,
) -> Result<Drafted, DraftRefusal> {
    drafting.generate(policy, approval, soul_policy::clock::now_unix_millis())
}

/// The profile a draft prompt is allowed to know about.
///
/// Blank profiles resolve to the neutral voice rather than failing, because
/// drafting before an import is a thing a user may reasonably do.
pub fn brief(store: &SqlCipherStore, profile_id: Uuid) -> Result<ProfileBrief, DraftRefusal> {
    Ok(ProfileBrief::from_view(&soul_profile::profile_view(
        store, profile_id,
    )?)?)
}

/// One person summary, and what the chain is owed for it.
///
/// The same shape [`Drafted`] has, and for the same reason: the caller holds
/// the open store. A summary that never left the machine owes nothing, so the
/// list is empty on the counts path — which is every session with no endpoint
/// configured.
#[derive(Debug, Clone, PartialEq)]
pub struct Summarized {
    pub view: PersonSummaryView,
    pub audit: Vec<AuditContent>,
}

/// Everything Soul will say about one person, and what each line rests on.
///
/// AC-16. The evidence is resolved out of the store before the summary is
/// built, so a point cannot cite a row that has been forgotten; `soul-draft`
/// refuses the whole summary rather than returning a shorter one.
///
/// With an endpoint configured the counts are then offered to it for
/// rephrasing, which is the half PRODUCT_LOCK's 无 key 时统计降级 needs in
/// order to be a degradation rather than the only path there is. What goes out
/// is [`analysis::summary_body`] — the statements this machine derived, no
/// third-party prose — and the Graph click is the user trigger the token is
/// minted against, so there is no second screen and no second command.
///
/// AC-17 is the other half: an endpoint that refuses, times out, or answers
/// with something the clinical check drops leaves the counts summary exactly as
/// it was. The chain still hears about the attempt.
pub fn summarize_person(
    drafting: &DraftSession,
    policy: &mut PolicySession,
    store: &SqlCipherStore,
    contact_id: Uuid,
    origin: RequestOrigin,
    now_ms: u64,
) -> Result<Summarized, DraftRefusal> {
    let execution =
        prepare_person_summary(drafting, policy, store, contact_id, origin, now_ms)?.execute();
    Ok(Summarized {
        view: execution.result?,
        audit: execution.audit,
    })
}

/// Read the evidence and issue a permit without doing any network work.
pub(crate) fn prepare_person_summary(
    drafting: &DraftSession,
    policy: &mut PolicySession,
    store: &SqlCipherStore,
    contact_id: Uuid,
    origin: RequestOrigin,
    now_ms: u64,
) -> Result<SummaryWork, DraftRefusal> {
    allow(policy, ActionKind::AnalysePeople, origin, now_ms)?;

    let graph = soul_graph::load(store)?;
    let edge = graph
        .edges_for(contact_id)
        .into_iter()
        .max_by_key(|edge| edge.tie_strength.interaction_count)
        .ok_or(DraftError::NoSuchTie { contact_id })?
        .clone();
    let resolved = soul_graph::resolve_evidence(store, &edge)?;

    let counts = analysis::summarize_person(&graph, contact_id, &resolved)?;
    let redactor = policy.redactor().clone();
    let mut rephraser = Rephraser {
        dispatch: None,
        material: String::new(),
        audit: Vec::new(),
    };
    if policy.guard().config().e1_endpoint().is_some() {
        let body = analysis::summary_body(&counts, &redactor);
        rephraser.material = body.as_str().to_owned();
        let plan = PlanHash::of(&e1_plan(
            drafting.model(),
            policy.guard().config().e1_endpoint(),
            &body,
        ));
        let prepared = policy
            .issue_token(CapabilityScope::E1Generate, plan, now_ms)
            .map_err(DraftRefusal::Token)
            .and_then(|token| {
                policy
                    .prepare_e1_for(
                        E1Purpose::PersonSummary,
                        drafting.model(),
                        body,
                        token.token_id(),
                        now_ms,
                    )
                    .map_err(Into::into)
            });
        match prepared {
            Ok(dispatch) => rephraser.dispatch = Some(dispatch),
            Err(refusal) => rephraser.audit.extend(refusal.audit()),
        }
    }

    Ok(SummaryWork {
        counts,
        redactor,
        rephraser,
    })
}

/// An immutable evidence snapshot and, optionally, one owned E1 permit.
pub(crate) struct SummaryWork {
    counts: PersonSummary,
    redactor: Redactor,
    rephraser: Rephraser,
}

pub(crate) struct SummaryExecution {
    pub(crate) result: Result<PersonSummaryView, DraftRefusal>,
    pub(crate) audit: Vec<AuditContent>,
}

impl SummaryWork {
    pub(crate) fn needs_worker(&self) -> bool {
        self.rephraser.dispatch.is_some()
    }

    pub(crate) fn execute(self) -> SummaryExecution {
        self.execute_with(|counts, redactor, rephraser| {
            analysis::phrase_with(counts, redactor, rephraser).ok()
        })
    }

    fn execute_with(
        mut self,
        phrase: impl FnOnce(&PersonSummary, &Redactor, &mut Rephraser) -> Option<PersonSummary>,
    ) -> SummaryExecution {
        // Keep the generator outside the unwind boundary: a parse panic must
        // not lose the request audit it recorded before returning the body.
        let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            let phrased = if self.rephraser.dispatch.is_some() {
                phrase(&self.counts, &self.redactor, &mut self.rephraser)
            } else {
                None
            };
            PersonSummaryView::of(phrased.as_ref().unwrap_or(&self.counts))
        }))
        .unwrap_or(Err(DraftRefusal::WorkerFailed));
        SummaryExecution {
            result,
            audit: self.rephraser.audit,
        }
    }
}

/// What the person summary's rephrasing is told when the endpoint did not
/// produce one. Never the endpoint's own words: a hostile endpoint controls
/// those, and this string is only ever read by the fallback above anyway.
const REPHRASING_REFUSED: &str = "the summary rephrasing did not come back";

/// One rephrasing request against the endpoint the user configured.
///
/// The purpose is [`E1Purpose::PersonSummary`], which is the whole of what
/// separates this from a draft: the body is counts and the system instruction
/// asks for a rewrite of them. Drafting uses the same permit protocol with
/// [`E1Purpose::Draft`].
///
/// `phrase_with` rebuilds the same statistical material for its answer check.
/// It must equal the prepared body before the owned dispatch can execute.
///
/// The audit entries are collected rather than returned, because the trait's
/// error type carries no room for one and because the entries are owed either
/// way: a request that left owes `egress.request`, and one that was refused
/// owes whatever [`DraftRefusal::audit`] already names.
struct Rephraser {
    dispatch: Option<E1Dispatch>,
    material: String,
    audit: Vec<AuditContent>,
}

impl Rephraser {
    /// Record what the chain is owed, and say no without quoting anything.
    fn refused(&mut self, refusal: DraftRefusal) -> GenerationRefused {
        self.audit.extend(refusal.audit());
        GenerationRefused::new(REPHRASING_REFUSED).because(refusal.reason_code())
    }
}

impl ReplyGenerator for Rephraser {
    fn generate(&mut self, body: RedactedBody) -> Result<String, GenerationRefused> {
        if body.as_str() != self.material {
            self.dispatch = None;
            return Err(self.refused(DraftRefusal::WorkerFailed));
        }
        let Some(dispatch) = self.dispatch.take() else {
            return Err(self.refused(DraftRefusal::WorkerFailed));
        };
        match dispatch.execute() {
            Ok(outcome) => {
                self.audit.push(outcome.audit());
                Ok(outcome.body)
            }
            Err(refusal) => Err(self.refused(refusal.into())),
        }
    }
}

/// What the desktop shell may display about one person.
///
/// Not [`PersonSummary`] itself — it carries a `relationship_id` the shell
/// has no use for — and the rendered text is here rather than built in
/// TypeScript, so the sentences the user reads are the ones that went through
/// the denylist.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PersonSummaryView {
    pub contact_id: String,
    /// `counts` or `user_endpoint`.
    pub source: String,
    /// Every line, each naming how many rows are behind it.
    pub text: String,
    /// Non-empty, and every point cites at least one evidence row.
    pub points: Vec<SummaryPointView>,
    /// `工作假设，非临床结论`.
    pub notice: String,
    /// Always false, and there is no code path that sets it.
    pub clinical_claim: bool,
}

impl PersonSummaryView {
    pub fn of(summary: &PersonSummary) -> Result<PersonSummaryView, DraftRefusal> {
        Ok(PersonSummaryView {
            contact_id: summary.contact_id.to_string(),
            source: match summary.source {
                SummarySource::Counts => "counts",
                SummarySource::UserEndpoint => "user_endpoint",
            }
            .to_owned(),
            text: analysis::render(summary)?,
            points: summary
                .points
                .iter()
                .map(|point| SummaryPointView {
                    statement: point.statement().to_owned(),
                    evidence_ids: point.evidence_ids().iter().map(Uuid::to_string).collect(),
                    band: crate::commands::graph::band_word(point.band()).to_owned(),
                })
                .collect(),
            notice: summary.notice.clone(),
            clinical_claim: false,
        })
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SummaryPointView {
    pub statement: String,
    /// Never empty. `SummaryPoint::new` refuses to build a point without one.
    pub evidence_ids: Vec<String>,
    pub band: String,
}

/// The gate every command here goes through first.
///
/// The plan is the action name alone: nothing on this surface is approved in
/// advance, so there is no earlier hash to compare against, and what the
/// check is doing is refusing an unknown action and refusing external content
/// as authority. `GenerateWithUserEndpoint` needs a token, which is why
/// `prepare` — which sends nothing — is the only place it appears, and why
/// the token check is skipped by asking about the action rather than
/// executing it.
fn allow(
    policy: &mut PolicySession,
    kind: ActionKind,
    origin: RequestOrigin,
    now_ms: u64,
) -> Result<(), DraftRefusal> {
    if origin == RequestOrigin::ExternalContent {
        return Err(HitlDenial::ExternalContentNotAuthority.into());
    }
    if kind.needs_capability_token() {
        // Preparing is not generating. The token is checked in `generate`,
        // where a request actually leaves.
        return Ok(());
    }
    policy.check_action(&ActionRequest::new(kind.as_str(), origin), now_ms)?;
    Ok(())
}

#[derive(Debug, thiserror::Error)]
pub enum DraftRefusal {
    #[error(transparent)]
    MemoryContext(#[from] MemoryContextError),
    #[error("请求材料超过本次起草的字节预算，请缩短粘贴内容后重新准备；没有发送请求。")]
    RequestTooLarge,
    #[error(transparent)]
    Hitl(#[from] HitlDenial),
    #[error(transparent)]
    Draft(#[from] DraftError),
    #[error(transparent)]
    Profile(#[from] ProfileError),
    #[error(transparent)]
    Graph(#[from] GraphError),
    #[error(transparent)]
    E1(#[from] E1Refusal),
    #[error(transparent)]
    Token(TokenRefused),
    #[error("nothing has been prepared, so there is no request to approve")]
    NothingPrepared,
    #[error("上一次模型请求仍在结束，请等它结束后重试；没有发送新的请求。")]
    Busy,
    #[error("资料或端点已变化，或这次请求已撤回；旧结果不再显示，请重新发起。")]
    SourceChanged,
    #[error("这份准备已超过两分钟，请重新准备并核对后再生成。")]
    Expired,
    #[error("模型请求没有正常结束，未返回结果；请重新发起。")]
    WorkerFailed,
    #[error("the approval names a request that is no longer the prepared one")]
    NotThePreparedRequest,
    #[error(
        "the address configured now is not the one this preparation was described against, \
         so the approval does not cover it"
    )]
    NotThePreparedEndpoint,
}

impl DraftRefusal {
    /// The code the audit entry carries. Never any prose.
    pub fn reason_code(&self) -> ReasonCode {
        match self {
            DraftRefusal::Hitl(denial) => denial.reason_code(),
            DraftRefusal::E1(refusal) => refusal.reason_code(),
            DraftRefusal::Token(refused) => refused.reason,
            DraftRefusal::Draft(error) => error.reason_code().unwrap_or(ReasonCode::Routine),
            DraftRefusal::NothingPrepared
            | DraftRefusal::NotThePreparedRequest
            | DraftRefusal::SourceChanged
            | DraftRefusal::Expired => ReasonCode::PlanHashMismatch,
            DraftRefusal::NotThePreparedEndpoint => ReasonCode::E1OriginMismatch,
            DraftRefusal::Profile(_) | DraftRefusal::Graph(_) => ReasonCode::Routine,
            DraftRefusal::Busy | DraftRefusal::WorkerFailed => ReasonCode::Routine,
            DraftRefusal::MemoryContext(_) | DraftRefusal::RequestTooLarge => ReasonCode::Routine,
        }
    }

    /// The audit entry this refusal owes the chain, where it owes one.
    ///
    /// No action is invented here: `hitl.deny`, `capability.reject` and
    /// `egress.request` are the three `audit.schema.json` already has for a
    /// refused generation, and each variant is mapped onto the one it is.
    /// [`E1Refusal::audit`] decides for itself, because a refusal that never
    /// reached the guard and one the guard turned away are different entries.
    ///
    /// `None` for the variants that describe a value rather than a decision —
    /// a profile that will not resolve, a graph that has no such tie. There is
    /// no denial there for the chain to record, and a `hitl.deny` written for
    /// one would say the user was refused something they never asked for.
    pub fn audit(&self) -> Option<AuditContent> {
        match self {
            DraftRefusal::E1(refusal) => Some(refusal.audit()),
            DraftRefusal::Hitl(HitlDenial::Token(_)) => Some(AuditContent::denied(
                AuditAction::CapabilityReject,
                self.reason_code(),
            )),
            DraftRefusal::Hitl(_)
            | DraftRefusal::NothingPrepared
            | DraftRefusal::NotThePreparedRequest
            | DraftRefusal::Busy
            | DraftRefusal::SourceChanged
            | DraftRefusal::Expired
            | DraftRefusal::WorkerFailed
            | DraftRefusal::MemoryContext(_)
            | DraftRefusal::RequestTooLarge
            | DraftRefusal::NotThePreparedEndpoint => Some(AuditContent::denied(
                AuditAction::HitlDeny,
                self.reason_code(),
            )),
            DraftRefusal::Token(refused) => Some(AuditContent::denied(
                AuditAction::CapabilityReject,
                refused.reason,
            )),
            DraftRefusal::Draft(_) | DraftRefusal::Profile(_) | DraftRefusal::Graph(_) => None,
        }
    }
}

/// What the WebView is told when drafting is refused.
///
/// A code and a sentence. The sentence is Soul's own — a refusal that quoted
/// an endpoint would carry that endpoint's words into the interface, and
/// `soul-egress` already redacts its error strings for the same reason.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DraftRefusalView {
    pub reason_code: String,
    pub explanation: String,
}

impl DraftRefusalView {
    pub fn of(refusal: &DraftRefusal) -> DraftRefusalView {
        DraftRefusalView {
            reason_code: refusal.reason_code().as_str().to_owned(),
            explanation: refusal.to_string(),
        }
    }
}

#[cfg(test)]
mod memory_preparation_tests {
    use super::*;
    use soul_draft::memory_context::{EndpointMemoryUse, MemoryContextEntry, MemoryContextPrivacy};
    use soul_testkit::mock_llm::MockLlm;

    fn context(count: usize, summary_chars: usize) -> MemoryContext {
        MemoryContext::new(
            (0..count)
                .map(|index| {
                    MemoryContextEntry::new(
                        Uuid::now_v7(),
                        Uuid::now_v7(),
                        MemoryContextPrivacy::Owner,
                        format!("memory-{index}"),
                        format!("synthetic-{index}:{}", "x".repeat(summary_chars)),
                        EndpointMemoryUse::OwnerExcerpt,
                    )
                    .unwrap()
                })
                .collect(),
        )
        .unwrap()
    }

    #[test]
    fn final_real_json_budget_trims_whole_entries_and_the_held_body_matches_preview() {
        let endpoint = MockLlm::start().unwrap();
        let mut policy =
            PolicySession::with_user_endpoint(&endpoint.base_url(), KnownIdentifiers::new())
                .unwrap();
        let mut drafting = DraftSession::new("模型\"\\", KnownIdentifiers::new());
        let memory = context(8, 12_000);
        let prepared = prepare_pasted_with_memory(
            &mut drafting,
            &mut policy,
            ProfileBrief::neutral(),
            "synthetic paste",
            false,
            &memory,
        )
        .unwrap();
        assert_eq!(endpoint.request_count(), 0);
        assert!(prepared.retained_memory_ids.len() < memory.entries().len());
        assert!(!prepared.retained_memory_ids.is_empty());
        assert_eq!(prepared.endpoint_owner_ids, prepared.retained_memory_ids);
        assert!(prepared.encoded_bytes <= MAX_MEMORY_REQUEST_BYTES);
        for (index, entry) in memory.entries().iter().enumerate() {
            assert_eq!(
                prepared
                    .body_preview
                    .contains(&format!("synthetic-{index}:")),
                prepared.retained_memory_ids.contains(&entry.memory_id())
            );
        }
        assert!(!format!("{prepared:?}").contains("synthetic-0:"));
        let expected_material = prepared.body_preview.clone();
        let expected_bytes = prepared.encoded_bytes;
        drafting
            .generate(
                &mut policy,
                &prepared.plan.approval(),
                soul_policy::clock::now_unix_millis(),
            )
            .unwrap();
        let requests = endpoint.requests();
        assert_eq!(requests.len(), 1);
        assert_eq!(requests[0].body.len(), expected_bytes);
        let actual: serde_json::Value = serde_json::from_str(&requests[0].body).unwrap();
        assert_eq!(actual["messages"][1]["content"], expected_material);
    }

    #[test]
    fn an_oversized_base_refuses_without_retaining_a_stale_preparation_or_sending() {
        let endpoint = MockLlm::start().unwrap();
        let mut policy =
            PolicySession::with_user_endpoint(&endpoint.base_url(), KnownIdentifiers::new())
                .unwrap();
        let mut drafting = DraftSession::new("model", KnownIdentifiers::new());
        prepare_pasted(
            &mut drafting,
            &mut policy,
            ProfileBrief::neutral(),
            "old paste",
            false,
        )
        .unwrap();
        let result = prepare_pasted_with_memory(
            &mut drafting,
            &mut policy,
            ProfileBrief::neutral(),
            &"原文\"\\".repeat(20_000),
            true,
            &MemoryContext::default(),
        );
        assert!(matches!(result, Err(DraftRefusal::RequestTooLarge)));
        assert!(drafting.pending_plan_hash().is_none());
        assert_eq!(endpoint.request_count(), 0);
    }

    #[test]
    fn local_memory_reference_does_not_change_or_append_to_the_template() {
        let mut policy = PolicySession::closed();
        let drafting = DraftSession::new("model", KnownIdentifiers::new());
        let memory = context(1, 20);
        let plain = draft_pasted(
            &drafting,
            &mut policy,
            ProfileBrief::neutral(),
            "same paste",
        )
        .unwrap();
        let selected = draft_pasted_with_memory(
            &drafting,
            &mut policy,
            ProfileBrief::neutral(),
            "same paste",
            &memory,
        )
        .unwrap();
        assert_eq!(plain.draft.text, selected.draft.text);
        assert!(!selected.draft.text.contains("synthetic-0:"));
    }
}

#[cfg(test)]
mod expiry_tests {
    use super::*;

    #[test]
    fn an_expired_preparation_is_consumed_without_issuing_a_dispatch() {
        let (mut draft, mut policy) = closed_session();
        policy.set_user_endpoint("http://127.0.0.1:9").unwrap();
        let plan = prepare_pasted(
            &mut draft,
            &mut policy,
            ProfileBrief::neutral(),
            "synthetic",
            false,
        )
        .unwrap();
        draft.pending.as_mut().unwrap().expires_at = Instant::now();
        let refusal = draft
            .dispatch(&mut policy, &plan.approval(), 0)
            .err()
            .unwrap();
        assert!(matches!(refusal, DraftRefusal::Expired));
        assert!(draft.pending.is_none());
    }

    #[test]
    fn an_expired_issued_work_does_not_contact_the_endpoint() {
        let endpoint = soul_testkit::mock_llm::MockLlm::start().unwrap();
        let (mut draft, mut policy) = closed_session();
        policy.set_user_endpoint(&endpoint.base_url()).unwrap();
        let plan = prepare_pasted(
            &mut draft,
            &mut policy,
            ProfileBrief::neutral(),
            "synthetic",
            false,
        )
        .unwrap();
        let mut work = draft.dispatch(&mut policy, &plan.approval(), 0).unwrap();
        work.expires_at = Instant::now();
        let execution = work.execute();
        assert!(matches!(execution.result, Err(DraftRefusal::Expired)));
        assert!(execution.egress_audit.is_empty());
        assert_eq!(endpoint.request_count(), 0);
    }
}

#[cfg(test)]
mod summary_worker_tests {
    use super::*;
    use soul_schema::common::{NotAClinicalClaim, SupportedBand};

    fn work(endpoint: &str) -> SummaryWork {
        let (draft, mut policy) = closed_session();
        policy.set_user_endpoint(endpoint).unwrap();
        let counts = PersonSummary {
            contact_id: Uuid::now_v7(),
            relationship_id: Uuid::now_v7(),
            points: vec![analysis::SummaryPoint::new(
                "你们有 2 次一对一往来。",
                SupportedBand::Weak,
                vec![Uuid::now_v7()],
            )
            .unwrap()],
            source: SummarySource::Counts,
            narrative: None,
            notice: soul_policy::clinical::WORKING_HYPOTHESIS_NOTICE.to_owned(),
            clinical_claim: NotAClinicalClaim,
        };
        let redactor = policy.redactor().clone();
        let body = analysis::summary_body(&counts, &redactor);
        let material = body.as_str().to_owned();
        let plan = PlanHash::of(&e1_plan(
            draft.model(),
            policy.guard().config().e1_endpoint(),
            &body,
        ));
        let token = policy
            .issue_token(CapabilityScope::E1Generate, plan, 0)
            .unwrap();
        let dispatch = policy
            .prepare_e1_for(
                E1Purpose::PersonSummary,
                draft.model(),
                body,
                token.token_id(),
                0,
            )
            .unwrap();
        SummaryWork {
            counts,
            redactor,
            rephraser: Rephraser {
                dispatch: Some(dispatch),
                material,
                audit: Vec::new(),
            },
        }
    }

    #[test]
    fn mismatched_summary_material_falls_back_without_executing_the_permit() {
        let endpoint = soul_testkit::mock_llm::MockLlm::start().unwrap();
        let mut work = work(&endpoint.base_url());
        let counts = PersonSummaryView::of(&work.counts).unwrap();
        work.rephraser.material.push_str(" changed");
        let execution = work.execute();
        assert_eq!(execution.result.unwrap(), counts);
        assert_eq!(endpoint.request_count(), 0);
        assert_eq!(execution.audit.len(), 1);
    }

    #[test]
    fn a_parse_panic_retains_the_already_recorded_request_audit() {
        let endpoint = soul_testkit::mock_llm::MockLlm::start().unwrap();
        let execution = work(&endpoint.base_url()).execute_with(|counts, redactor, generator| {
            generator
                .generate(analysis::summary_body(counts, redactor))
                .unwrap();
            panic!("synthetic parser failure");
        });
        assert!(matches!(execution.result, Err(DraftRefusal::WorkerFailed)));
        assert_eq!(endpoint.request_count(), 1);
        assert_eq!(execution.audit.len(), 1);
    }
}
