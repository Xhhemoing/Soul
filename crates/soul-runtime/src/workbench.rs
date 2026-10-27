//! Trusted local workbench facade; no external-agent capabilities or approvals.
//! Lock order is Session -> drafts. Worker HTTP runs outside both locks.
use super::{Caller, Runtime, RuntimeContext};
use soulcore::commands::draft::{Approval, DraftValue, E1DraftPlan, ReplyIntent};
use soulcore::commands::session::*;
use std::sync::{Mutex, MutexGuard};
use std::time::Duration;
use uuid::Uuid;

#[derive(Default)]
pub(super) struct DraftControl {
    owner: Option<Caller>,
    revision: Option<Uuid>,
    preparation: Option<String>,
    operation: Option<DraftOperation>,
    operation_owns_slot: bool,
}
impl std::fmt::Debug for DraftControl {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("DraftControl")
            .field("owner", &self.owner)
            .field("operation", &self.operation.as_ref().map(|op| op.view()))
            .finish_non_exhaustive()
    }
}
struct DraftOperation {
    id: Uuid,
    approval: Approval,
    owner: Caller,
    state: &'static str,
    physical_running: bool,
    reason: Option<String>,
    failure: Option<SessionRefusal>,
    result_available: bool,
}
impl DraftOperation {
    fn view(&self) -> DraftOperationView {
        DraftOperationView {
            operation_id: self.id,
            state: self.state.into(),
            physical_running: self.physical_running,
            result_available: self.result_available,
            reason_code: self.reason.clone(),
        }
    }
}
fn lock(m: &Mutex<DraftControl>) -> MutexGuard<'_, DraftControl> {
    m.lock().unwrap_or_else(|p| p.into_inner())
}
fn refusal(code: &str) -> SessionRefusal {
    SessionRefusal {
        reason_code: code.into(),
        explanation: "本次起草已失效、被其他入口占用或尚未结算；没有重新生成。".into(),
    }
}
impl DraftControl {
    fn reconcile(&mut self, session: &mut Session) {
        let changed = self
            .revision
            .is_some_and(|revision| revision != session.runtime_draft_revision())
            || self
                .preparation
                .as_ref()
                .is_some_and(|id| Some(id.clone()) != session.runtime_draft_preparation());
        if let Some(op) = &mut self.operation {
            if (changed || !session.draft_readback_current(op.id))
                && !matches!(op.state, "cancelled" | "failed" | "invalidated")
            {
                op.state = "invalidated";
                op.reason = Some("DRAFT_SOURCE_CHANGED_OR_EXPIRED".into());
                op.result_available = false;
            }
            op.result_available = session.draft_readback_available(op.id);
        }
        let settled_empty = self.operation_owns_slot
            && self.operation.as_ref().is_some_and(|op| {
                !op.physical_running && matches!(op.state, "cancelled" | "failed" | "invalidated")
            })
            && session.runtime_draft_preparation().is_none();
        if (changed || settled_empty)
            && !self
                .operation
                .as_ref()
                .is_some_and(|op| op.physical_running)
        {
            self.owner = None;
            self.preparation = None;
            self.operation_owns_slot = false;
        }
    }
    fn check_owner(&self, ctx: &RuntimeContext) -> Result<(), SessionRefusal> {
        if self
            .owner
            .as_ref()
            .is_some_and(|owner| owner != &ctx.caller)
        {
            Err(refusal("RUNTIME_CALLER_MISMATCH"))
        } else {
            Ok(())
        }
    }
}

impl Runtime {
    /// Trusted-host shutdown waits for actual worker completion, including a
    /// cancelled operation whose request is still physically in flight.
    pub fn wait_for_draft_settlement(&self) {
        loop {
            let running = lock(&self.drafts)
                .operation
                .as_ref()
                .is_some_and(|operation| operation.physical_running);
            if !running {
                return;
            }
            std::thread::sleep(Duration::from_millis(20));
        }
    }

    pub(super) fn check_workbench_draft(
        &self,
        session: &mut Session,
        ctx: &RuntimeContext,
    ) -> Result<(), SessionRefusal> {
        let mut drafts = lock(&self.drafts);
        drafts.reconcile(session);
        drafts.check_owner(ctx)?;
        if drafts
            .operation
            .as_ref()
            .is_some_and(|op| op.physical_running)
        {
            return Err(refusal("DRAFT_BUSY"));
        }
        Ok(())
    }
    pub fn library_sources(&self) -> Result<LibrarySourcesView, SessionRefusal> {
        self.held_session().library_sources()
    }
    pub fn library_items(
        &self,
        request: &LibraryItemsRequest,
    ) -> Result<LibraryItemsView, SessionRefusal> {
        self.held_session().library_items(request)
    }
    pub fn library_item(
        &self,
        request: &LibraryItemRequest,
    ) -> Result<LibraryItemDetail, SessionRefusal> {
        self.held_session().library_item(request)
    }
    pub fn search_library(
        &self,
        request: &LibrarySearchRequest,
    ) -> Result<LibrarySearchView, SessionRefusal> {
        self.held_session().search_library(request)
    }
    pub fn list_conversations(
        &self,
        request: &ConversationsRequest,
    ) -> Result<ConversationsView, SessionRefusal> {
        self.held_session().list_conversations(request)
    }
    pub fn conversation_timeline(
        &self,
        request: &ConversationTimelineRequest,
    ) -> Result<ConversationTimelineView, SessionRefusal> {
        self.held_session().conversation_timeline(request)
    }

    /// Transitional trusted-host closure. Approval is still the core's exact
    /// preparation/hash pair; the HTTP agent surface does not expose this API.
    pub fn with_draft_session<T>(
        &self,
        ctx: &RuntimeContext,
        body: impl FnOnce(&mut Session) -> Result<T, SessionRefusal>,
    ) -> Result<T, SessionRefusal> {
        let mut session = self.held_session();
        let mut drafts = lock(&self.drafts);
        drafts.reconcile(&mut session);
        drafts.check_owner(ctx)?;
        if session.runtime_draft_busy()
            || drafts
                .operation
                .as_ref()
                .is_some_and(|op| op.physical_running)
        {
            return Err(refusal("DRAFT_BUSY"));
        }
        if drafts.owner.is_none() && session.runtime_draft_preparation().is_some() {
            return Err(refusal("DRAFT_BUSY"));
        }
        drafts.operation_owns_slot = false;
        session.clear_draft_readback();
        if let Some(op) = &mut drafts.operation {
            op.result_available = false;
            if op.state == "completed" {
                op.state = "invalidated";
                op.reason = Some("DRAFT_REPLACED".into());
            }
        }
        let result = body(&mut session);
        drafts.revision = Some(session.runtime_draft_revision());
        drafts.preparation = session.runtime_draft_preparation();
        drafts.owner = if session.runtime_draft_has_input() {
            Some(ctx.caller.clone())
        } else {
            None
        };
        result
    }
    pub fn select_conversation_segment(
        &self,
        ctx: &RuntimeContext,
        request: &ConversationSegmentRequest,
    ) -> Result<ConversationSegmentView, SessionRefusal> {
        self.with_draft_session(ctx, |s| s.select_conversation_segment(request))
    }
    pub fn prepare_conversation_draft(
        &self,
        ctx: &RuntimeContext,
        request: &ConversationDraftRequest,
    ) -> Result<E1DraftPlan, SessionRefusal> {
        self.with_draft_session(ctx, |s| s.prepare_conversation_draft(request))
    }
    pub fn draft_conversation_reply(
        &self,
        ctx: &RuntimeContext,
        request: &ConversationLocalDraftRequest,
    ) -> Result<DraftValue, SessionRefusal> {
        self.with_draft_session(ctx, |s| s.draft_conversation_reply(request))
    }
    pub fn prepare_draft(
        &self,
        ctx: &RuntimeContext,
        pasted: &str,
        original: Option<bool>,
        intent: Option<ReplyIntent>,
    ) -> Result<E1DraftPlan, SessionRefusal> {
        self.with_draft_session(ctx, |s| {
            s.prepare_draft_with_intent(pasted, original, intent)
        })
    }

    pub fn start_draft(
        &self,
        ctx: &RuntimeContext,
        request: &DraftStartRequest,
    ) -> Result<DraftOperationView, SessionRefusal> {
        let (work, view) = {
            let mut session = self.held_session();
            let mut drafts = lock(&self.drafts);
            drafts.reconcile(&mut session);
            if let Some(op) = &drafts.operation {
                if op.id == request.operation_id {
                    if op.owner != ctx.caller {
                        return Err(refusal("RUNTIME_CALLER_MISMATCH"));
                    }
                    if op.approval != request.approval {
                        return Err(refusal("DRAFT_OPERATION_CONFLICT"));
                    }
                    return Ok(op.view());
                }
            }
            drafts.check_owner(ctx)?;
            if session.runtime_draft_busy()
                || drafts
                    .operation
                    .as_ref()
                    .is_some_and(|op| op.physical_running)
            {
                return Err(refusal("DRAFT_BUSY"));
            }
            if drafts.owner.as_ref() != Some(&ctx.caller) {
                if session.runtime_draft_preparation().is_none() {
                    return Err(session.refuse_unprepared_draft());
                }
                return Err(refusal("RUNTIME_CONFIRMATION_UNAVAILABLE"));
            }
            let work = session.begin_draft(&request.approval)?;
            let binding = work.readback_binding();
            session.hold_draft_readback(request.operation_id, binding);
            drafts.operation = Some(DraftOperation {
                id: request.operation_id,
                approval: request.approval.clone(),
                owner: ctx.caller.clone(),
                state: "running",
                physical_running: true,
                reason: None,
                failure: None,
                result_available: false,
            });
            drafts.operation_owns_slot = true;
            drafts.preparation = None;
            drafts.revision = Some(session.runtime_draft_revision());
            let view = drafts
                .operation
                .as_ref()
                .expect("inserted operation")
                .view();
            (work, view)
        };
        let runtime = self.clone();
        let id = request.operation_id;
        if std::thread::Builder::new()
            .name("soul-draft-work".into())
            .spawn(move || {
                let completed =
                    std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| work.execute()));
                let mut session = runtime.held_session();
                let result = completed.and_then(|completed| {
                    std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                        session.complete_draft(completed)
                    }))
                });
                let mut drafts = lock(&runtime.drafts);
                if let Some(op) = drafts.operation.as_mut().filter(|op| op.id == id) {
                    op.physical_running = false;
                    if op.state == "running" {
                        match result {
                            Ok(Ok(value)) => {
                                if session.retain_draft_result(id, value) {
                                    op.state = "completed";
                                    op.result_available = true;
                                } else {
                                    op.state = "invalidated";
                                    op.reason = Some("DRAFT_SOURCE_CHANGED_OR_EXPIRED".into());
                                }
                            }
                            Ok(Err(error)) => {
                                op.state = "failed";
                                op.reason = Some(error.reason_code.clone());
                                op.failure = Some(error);
                                session.clear_draft_readback();
                                session.discard_draft();
                            }
                            Err(_) => {
                                op.state = "failed";
                                op.reason = Some("DRAFT_WORKER_UNCONFIRMED".into());
                                op.failure = Some(refusal("DRAFT_WORKER_UNCONFIRMED"));
                                session.clear_draft_readback();
                                session.discard_draft();
                            }
                        }
                    } else if matches!(op.state, "cancelled" | "invalidated") {
                        // Withdrawal still suppresses the draft and keeps its
                        // state. Preserve only this fixed transport refusal so
                        // the author host can stop instead of retrying a key
                        // that was rejected while the request was in flight.
                        if let Ok(Err(error)) = result {
                            if error.explanation == "the endpoint answered 401" {
                                op.failure = Some(error);
                            }
                        }
                    }
                }
                drafts.reconcile(&mut session);
            })
            .is_err()
        {
            let mut session = self.held_session();
            let mut drafts = lock(&self.drafts);
            session.discard_draft();
            if let Some(op) = &mut drafts.operation {
                op.physical_running = false;
                op.state = "failed";
                op.reason = Some("DRAFT_WORKER_UNAVAILABLE".into());
                op.failure = Some(refusal("DRAFT_WORKER_UNAVAILABLE"));
            }
            drafts.reconcile(&mut session);
            return Err(refusal("DRAFT_WORKER_UNAVAILABLE"));
        }
        Ok(view)
    }
    pub fn draft_operation(
        &self,
        ctx: &RuntimeContext,
        id: Uuid,
    ) -> Result<DraftOperationView, SessionRefusal> {
        let mut session = self.held_session();
        let mut drafts = lock(&self.drafts);
        drafts.reconcile(&mut session);
        let op = drafts
            .operation
            .as_ref()
            .filter(|op| op.id == id)
            .ok_or_else(|| refusal("DRAFT_OPERATION_UNAVAILABLE"))?;
        if op.owner != ctx.caller {
            return Err(refusal("RUNTIME_CALLER_MISMATCH"));
        }
        Ok(op.view())
    }
    pub fn draft_operation_result(
        &self,
        ctx: &RuntimeContext,
        id: Uuid,
    ) -> Result<DraftValue, SessionRefusal> {
        let mut session = self.held_session();
        let mut drafts = lock(&self.drafts);
        drafts.reconcile(&mut session);
        let op = drafts
            .operation
            .as_ref()
            .filter(|op| op.id == id)
            .ok_or_else(|| refusal("DRAFT_OPERATION_UNAVAILABLE"))?;
        if op.owner != ctx.caller {
            return Err(refusal("RUNTIME_CALLER_MISMATCH"));
        }
        if let Some(failure) = &op.failure {
            return Err(failure.clone());
        }
        session
            .read_draft_result(id)
            .ok_or_else(|| refusal(op.reason.as_deref().unwrap_or("DRAFT_RESULT_UNAVAILABLE")))
    }
    pub fn cancel_draft_operation(
        &self,
        ctx: &RuntimeContext,
        id: Uuid,
    ) -> Result<DraftOperationView, SessionRefusal> {
        let mut session = self.held_session();
        let mut drafts = lock(&self.drafts);
        drafts.reconcile(&mut session);
        let op = drafts
            .operation
            .as_mut()
            .filter(|op| op.id == id)
            .ok_or_else(|| refusal("DRAFT_OPERATION_UNAVAILABLE"))?;
        if op.owner != ctx.caller {
            return Err(refusal("RUNTIME_CALLER_MISMATCH"));
        }
        if matches!(op.state, "cancelled" | "failed" | "invalidated") {
            return Ok(op.view());
        }
        session.discard_draft();
        op.result_available = false;
        op.state = "cancelled";
        op.reason = Some("DRAFT_CANCELLED".into());
        op.failure = None;
        let view = op.view();
        drafts.revision = Some(session.runtime_draft_revision());
        drafts.preparation = None;
        if !view.physical_running {
            drafts.owner = None;
        }
        Ok(view)
    }
    pub fn discard_draft(&self, ctx: &RuntimeContext) -> Result<bool, SessionRefusal> {
        let mut session = self.held_session();
        let mut drafts = lock(&self.drafts);
        drafts.reconcile(&mut session);
        drafts.check_owner(ctx)?;
        let changed = session.discard_draft();
        if drafts.operation_owns_slot {
            if let Some(op) = &mut drafts.operation {
                op.result_available = false;
                op.state = "cancelled";
                op.reason = Some("DRAFT_CANCELLED".into());
                op.failure = None;
            }
        }
        drafts.revision = Some(session.runtime_draft_revision());
        drafts.preparation = None;
        if !drafts
            .operation
            .as_ref()
            .is_some_and(|op| op.physical_running)
        {
            drafts.owner = None;
        }
        Ok(changed)
    }
    pub fn generate_draft(
        &self,
        ctx: &RuntimeContext,
        approval: &Approval,
    ) -> Result<DraftValue, SessionRefusal> {
        let id = Uuid::now_v7();
        self.start_draft(
            ctx,
            &DraftStartRequest {
                operation_id: id,
                approval: approval.clone(),
            },
        )?;
        loop {
            let view = self.draft_operation(ctx, id)?;
            if !view.physical_running {
                return self.draft_operation_result(ctx, id);
            }
            std::thread::sleep(Duration::from_millis(50));
        }
    }
}
