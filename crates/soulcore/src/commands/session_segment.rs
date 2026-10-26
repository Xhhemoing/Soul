//! A local fragment snapshot and its separate, per-preparation egress choice.
use super::*;
use crate::commands::conversation::{self, *};

#[derive(Clone)]
pub(super) struct HeldSegment {
    pub selection: conversation::SegmentSelection,
    pub current: Arc<AtomicBool>,
}
impl std::fmt::Debug for HeldSegment {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("HeldSegment")
            .field("selection", &self.selection)
            .finish_non_exhaustive()
    }
}
#[derive(Clone)]
pub(super) struct PendingSegment {
    pub preparation_id: String,
    pub held: HeldSegment,
}
impl std::fmt::Debug for PendingSegment {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("PendingSegment")
            .field("preparation_id", &self.preparation_id)
            .finish_non_exhaustive()
    }
}
pub(super) struct SegmentExecution {
    pub held: HeldSegment,
    pub store: Arc<Mutex<SqlCipherStore>>,
}
impl std::fmt::Debug for SegmentExecution {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("SegmentExecution").finish_non_exhaustive()
    }
}
impl SegmentExecution {
    pub(super) fn is_current(&self) -> bool {
        self.held.current.load(Ordering::Acquire)
            && conversation::revalidate(&hold(&self.store), &self.held.selection).is_ok()
            && self.held.current.load(Ordering::Acquire)
    }
}

impl Session {
    pub fn list_conversations(
        &self,
        request: &ConversationsRequest,
    ) -> Result<ConversationsView, SessionRefusal> {
        let shared = self.opened_store()?;
        let result = conversation::list(&hold(&shared), request);
        result
    }
    pub fn conversation_timeline(
        &self,
        request: &ConversationTimelineRequest,
    ) -> Result<ConversationTimelineView, SessionRefusal> {
        let shared = self.opened_store()?;
        let result = conversation::timeline(&hold(&shared), request);
        result
    }
    pub fn select_conversation_segment(
        &mut self,
        request: &ConversationSegmentRequest,
    ) -> Result<ConversationSegmentView, SessionRefusal> {
        self.invalidate_drafts();
        self.require_draft_slot()?;
        let shared = self.opened_store()?;
        let selection = conversation::select(&hold(&shared), request, Uuid::now_v7())?;
        let current = Arc::new(AtomicBool::new(true));
        let view = selection.view.clone();
        self.segment_current = Some(Arc::clone(&current));
        self.held_segment = Some(HeldSegment { selection, current });
        Ok(view)
    }
    fn selected_segment(&self, id: Uuid) -> Result<HeldSegment, SessionRefusal> {
        let held = self
            .held_segment
            .as_ref()
            .filter(|held| {
                held.selection.view.selection_id == id && held.current.load(Ordering::Acquire)
            })
            .ok_or_else(conversation::changed)?;
        let shared = self.opened_store()?;
        conversation::revalidate(&hold(&shared), &held.selection)?;
        Ok(held.clone())
    }
    pub fn prepare_conversation_draft(
        &mut self,
        request: &ConversationDraftRequest,
    ) -> Result<E1DraftPlan, SessionRefusal> {
        self.draft_readback = None;
        self.require_draft_slot()?;
        self.draft.discard();
        self.pending_segment = None;
        let held = self.selected_segment(request.selection_id)?;
        self.sync_identifiers();
        let draft_request =
            soul_draft::DraftRequest::new(self.owner_brief(), held.selection.turns())
                .with_intent(request.intent.clone().unwrap_or_default());
        let plan = self
            .draft
            .prepare_segment(&mut self.policy, draft_request, request.include_original)
            .map_err(|refusal| self.refuse_draft(refusal))?;
        let signals = held
            .selection
            .turns()
            .iter()
            .map(|turn| injection::scan(&turn.body).len() as u64)
            .sum();
        if let Err(error) = self.note_injection(signals) {
            self.draft.discard();
            return Err(error);
        }
        self.pending_segment = Some(PendingSegment {
            preparation_id: plan.preparation_id.clone(),
            held,
        });
        Ok(plan)
    }
    pub fn draft_conversation_reply(
        &mut self,
        request: &ConversationLocalDraftRequest,
    ) -> Result<DraftValue, SessionRefusal> {
        self.require_draft_slot()?;
        let held = self.selected_segment(request.selection_id)?;
        let draft_request =
            soul_draft::DraftRequest::new(self.owner_brief(), held.selection.turns());
        let drafted = self
            .draft
            .draft_offline(
                &mut self.policy,
                &draft_request,
                RequestOrigin::User,
                now_unix_millis(),
            )
            .map_err(|refusal| self.refuse_draft(refusal))?;
        self.invalidate_drafts();
        self.append_audit(&drafted.audit)?;
        Ok(drafted.draft)
    }
    pub(super) fn clear_segment(&mut self) -> bool {
        // Never detach provenance while leaving its held original body
        // dispatchable as an ordinary paste after a failed replacement.
        let changed = self.pending_segment.is_some() && self.draft.discard();
        if let Some(current) = self.segment_current.take() {
            current.store(false, Ordering::Release);
        }
        self.held_segment = None;
        self.pending_segment = None;
        changed
    }
    pub(super) fn segment_for_dispatch(
        &self,
        approval: &Approval,
    ) -> Result<Option<SegmentExecution>, SessionRefusal> {
        let Some(pending) = &self.pending_segment else {
            return Ok(None);
        };
        if pending.preparation_id != approval.preparation_id
            || !pending.held.current.load(Ordering::Acquire)
        {
            return Err(conversation::changed());
        }
        let store = self.opened_store()?;
        conversation::revalidate(&hold(&store), &pending.held.selection)?;
        Ok(Some(SegmentExecution {
            held: pending.held.clone(),
            store,
        }))
    }
}
