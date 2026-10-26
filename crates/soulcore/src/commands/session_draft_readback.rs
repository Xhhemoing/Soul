//! In-memory readback bindings reuse the worker's actual provenance and expiry.
use super::*;

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DraftStartRequest {
    pub operation_id: Uuid,
    pub approval: Approval,
}
#[derive(Debug, Clone, Serialize)]
pub struct DraftOperationView {
    pub operation_id: Uuid,
    pub state: String,
    pub physical_running: bool,
    pub result_available: bool,
    pub reason_code: Option<String>,
}

pub struct DraftReadbackBinding {
    revision: Uuid,
    expires_at: Instant,
    memory: Option<soul_memory::ContextSelection>,
    insight: Option<super::super::insights::SelectedInsightContext>,
    assistance: Option<assistance::AssistanceBinding>,
    segment: Option<SegmentExecution>,
}
pub(super) struct HeldDraftReadback {
    id: Uuid,
    binding: DraftReadbackBinding,
    result: Option<DraftValue>,
}
impl std::fmt::Debug for HeldDraftReadback {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("HeldDraftReadback")
            .field("id", &self.id)
            .field("result_available", &self.result.is_some())
            .finish_non_exhaustive()
    }
}
impl std::fmt::Debug for DraftReadbackBinding {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("DraftReadbackBinding")
            .field("revision", &self.revision)
            .finish_non_exhaustive()
    }
}
impl SessionDraftWork {
    pub fn readback_binding(&self) -> DraftReadbackBinding {
        DraftReadbackBinding {
            revision: self.revision,
            expires_at: self.work.expires_at,
            memory: self.memory.clone(),
            insight: self.insight.clone(),
            assistance: self.assistance.clone(),
            segment: self.segment.as_ref().map(|segment| SegmentExecution {
                held: segment.held.clone(),
                store: Arc::clone(&segment.store),
            }),
        }
    }
}
impl Session {
    /// Reject a trusted host's approval when no preparation remains, without
    /// beginning work or consuming another input. Preserve the core denial audit.
    pub fn refuse_unprepared_draft(&self) -> SessionRefusal {
        self.refuse_draft(DraftRefusal::NothingPrepared)
    }
    pub fn hold_draft_readback(&mut self, id: Uuid, binding: DraftReadbackBinding) {
        self.draft_readback = Some(HeldDraftReadback {
            id,
            binding,
            result: None,
        });
    }
    pub fn clear_draft_readback(&mut self) {
        self.draft_readback = None;
    }
    /// The actual slot identity, without pruning, for trusted runtime bookkeeping.
    pub fn runtime_draft_readback_id(&self) -> Option<Uuid> {
        self.draft_readback.as_ref().map(|held| held.id)
    }
    pub fn draft_readback_current(&mut self, id: Uuid) -> bool {
        let current = self
            .draft_readback
            .as_ref()
            .filter(|held| held.id == id)
            .is_some_and(|held| self.draft_readback_is_current(&held.binding));
        if !current && self.runtime_draft_readback_id() == Some(id) {
            self.draft_readback = None;
        }
        current
    }
    pub fn retain_draft_result(&mut self, id: Uuid, result: DraftValue) -> bool {
        if !self.draft_readback_current(id) {
            return false;
        }
        self.draft_readback.as_mut().expect("current slot").result = Some(result);
        true
    }
    pub fn draft_readback_available(&self, id: Uuid) -> bool {
        self.draft_readback
            .as_ref()
            .is_some_and(|held| held.id == id && held.result.is_some())
    }
    pub fn read_draft_result(&mut self, id: Uuid) -> Option<DraftValue> {
        if !self.draft_readback_current(id) {
            return None;
        }
        self.draft_readback
            .as_ref()
            .and_then(|held| held.result.clone())
    }
    pub fn draft_readback_is_current(&self, binding: &DraftReadbackBinding) -> bool {
        self.draft_revision == binding.revision
            && Instant::now() < binding.expires_at
            && binding
                .memory
                .as_ref()
                .map_or(true, |s| self.revalidate_memory(s).is_ok())
            && binding
                .insight
                .as_ref()
                .map_or(true, |s| self.revalidate_insight(s).is_ok())
            && binding
                .assistance
                .as_ref()
                .map_or(true, |s| self.revalidate_assistance(s).is_ok())
            && binding
                .segment
                .as_ref()
                .map_or(true, SegmentExecution::is_current)
    }
    pub fn runtime_draft_revision(&self) -> Uuid {
        self.draft_revision
    }
    pub fn runtime_draft_preparation(&self) -> Option<String> {
        self.draft.pending_preparation_id()
    }
    pub fn runtime_draft_busy(&self) -> bool {
        self.active_draft
            .as_ref()
            .is_some_and(|active| !active.finished.load(Ordering::Acquire))
    }
    pub fn runtime_draft_has_input(&self) -> bool {
        self.runtime_draft_preparation().is_some()
            || self.held_segment.is_some()
            || self.held_memory.is_some()
            || self.held_insight.is_some()
    }
}
