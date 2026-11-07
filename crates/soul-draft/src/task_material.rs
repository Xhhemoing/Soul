//! v0.5's three task ledgers and the inferred habits, composed into the one
//! result a draft is built from.
//!
//! `docs/design/2026-11-04-perception-modeling-v0.5.md` keeps what the owner
//! wants this time ([`CurrentGoal`]), what the owner has confirmed
//! ([`OwnerView`]) and what the material is ([`EvidenceView`]) apart, and
//! keeps what was only ever inferred ([`InferredHabits`]) below all three.
//! [`resolve`] composes them with one fixed ladder, highest first:
//!
//! 1. this task's explicit choices: the reply intent and a one-time register;
//! 2. what the owner confirmed: a D109 register for this exact person and
//!    occasion when the core supplies one (it does not with hand-picked
//!    memory), then a global register the owner set by hand;
//! 3. what was inferred: a global register nobody locked.
//!
//! Safety and authorization sit above the ladder and are not on it. The core
//! checks the action before anything is rendered, and no ledger has a field
//! that could name a source, a recipient or a request.
//!
//! * The stance is the intent's kind. Evidence is ids and closed codes and
//!   habits are a register, so neither holds anything a stance could be read
//!   from.
//! * A value the ladder sets aside is reported rather than dropped: each one
//!   that differs from the kept value is a [`ConflictRecord`]. Equal values
//!   agree and produce none.
//! * A citation names this task's material or the result is refused. Whether
//!   the material supports a sentence is the second check, which nothing here
//!   makes; [`EvidenceSupport::Unassessed`] says so.
//!
//! As in `soul-graph`'s correction module, nothing here produces a sentence or
//! reads the clock: ids, closed enums and one pure function.

use std::collections::BTreeSet;

use uuid::Uuid;

use soul_policy::reply_intent::{ReplyIntent, ReplyIntentKind};
use soul_profile::voice::{VoiceField, VoiceRegister};

use crate::brief::ProfileBrief;
use crate::memory_context::MemoryContextPrivacy;

/// What the owner asked for this time.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct CurrentGoal {
    pub intent: ReplyIntent,
    /// For this draft only. Nothing writes it: not the profile, a memory, a
    /// preference or the audit chain.
    pub one_time_register: Option<VoiceRegister>,
}

/// A D109 register the owner confirmed for one person and one occasion, with
/// the ids that confirmation lives under.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ScopedRegister {
    pub preference_id: Uuid,
    pub revision: Uuid,
    pub memory_id: Uuid,
    pub register: VoiceRegister,
}

/// What the owner has confirmed that bears on this task.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct OwnerView {
    pub scoped_register: Option<ScopedRegister>,
    /// Only a global register the owner set by hand.
    pub global_register: Option<VoiceRegister>,
}

impl OwnerView {
    pub fn from_brief(brief: &ProfileBrief, scoped_register: Option<ScopedRegister>) -> OwnerView {
        let voice = brief.voice();
        OwnerView {
            scoped_register,
            global_register: voice
                .is_locked(VoiceField::Register)
                .then_some(voice.register),
        }
    }
}

/// What was inferred and never confirmed.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct InferredHabits {
    /// The global register when nobody locked it. An observed value and the
    /// neutral default look the same here, and neither was confirmed.
    pub global_register: Option<VoiceRegister>,
}

impl InferredHabits {
    pub fn from_brief(brief: &ProfileBrief) -> InferredHabits {
        let voice = brief.voice();
        InferredHabits {
            global_register: (!voice.is_locked(VoiceField::Register)).then_some(voice.register),
        }
    }
}

/// One selected piece of material: its id and privacy class, never its words.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct EvidenceMaterial {
    pub memory_id: Uuid,
    pub privacy: MemoryContextPrivacy,
}

/// Why a candidate the owner allowed did not become material.
///
/// One-to-one with `soul_memory::ExclusionReason`, which the core maps from;
/// this crate does not depend on `soul-memory`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum EvidenceGapReason {
    DuplicateId,
    NotFound,
    Inactive,
    UnsupportedLinkedSources,
    MissingSealedFields,
    InvalidSealedReference,
    Unreadable,
    NotUtf8,
    EmptyContent,
    EntryBudget,
    TypeMismatch,
    KeywordMismatch,
    SelectionLimit,
    ContextBudget,
    TemporalScopeUnavailable,
    FinalRequestBudget,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct EvidenceGap {
    pub memory_id: Uuid,
    pub reason: EvidenceGapReason,
}

/// How far the material has been checked against what a draft says.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum EvidenceSupport {
    /// Only the first layer holds: every citation is an id of this task's
    /// material. Whether that material supports anything needs per-task
    /// labelling or a person, and nobody has done it.
    #[default]
    Unassessed,
}

/// This task's material by id, and what is missing from it.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct EvidenceView {
    materials: Vec<EvidenceMaterial>,
    gaps: Vec<EvidenceGap>,
    support: EvidenceSupport,
}

impl EvidenceView {
    pub fn new(
        materials: Vec<EvidenceMaterial>,
        gaps: Vec<EvidenceGap>,
    ) -> Result<EvidenceView, TaskMaterialError> {
        let mut seen = BTreeSet::new();
        if let Some(repeated) = materials
            .iter()
            .find(|material| !seen.insert(material.memory_id))
        {
            return Err(TaskMaterialError::DuplicateMaterial {
                memory_id: repeated.memory_id,
            });
        }
        Ok(EvidenceView {
            materials,
            gaps,
            support: EvidenceSupport::Unassessed,
        })
    }

    pub fn materials(&self) -> &[EvidenceMaterial] {
        &self.materials
    }

    pub fn gaps(&self) -> &[EvidenceGap] {
        &self.gaps
    }

    pub fn support(&self) -> EvidenceSupport {
        self.support
    }

    fn holds(&self, memory_id: Uuid) -> bool {
        self.materials
            .iter()
            .any(|material| material.memory_id == memory_id)
    }
}

/// A rung of the ladder, highest first.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Rank {
    CurrentTask,
    OwnerConfirmed,
    /// Not confirmed by the owner, which is all "inferred" means here:
    /// `VoiceProfile` records no provenance beyond `user_set`, so the neutral
    /// default sits on this rung too.
    Inferred,
}

/// Where a register value came from, in ladder order.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RegisterSource {
    OneTime,
    ScopedPreference {
        preference_id: Uuid,
        revision: Uuid,
        memory_id: Uuid,
    },
    GlobalLocked,
    GlobalUnlocked,
}

impl RegisterSource {
    pub fn rank(self) -> Rank {
        match self {
            RegisterSource::OneTime => Rank::CurrentTask,
            RegisterSource::ScopedPreference { .. } | RegisterSource::GlobalLocked => {
                Rank::OwnerConfirmed
            }
            RegisterSource::GlobalUnlocked => Rank::Inferred,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct RankedRegister {
    pub value: VoiceRegister,
    pub rank: Rank,
    pub source: RegisterSource,
}

impl RankedRegister {
    pub fn new(value: VoiceRegister, source: RegisterSource) -> RankedRegister {
        RankedRegister {
            value,
            rank: source.rank(),
            source,
        }
    }
}

/// What a conflict is about.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TaskField {
    Register,
}

/// Why the kept value outranked the one set aside.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ConflictReason {
    /// The owner chose the kept value for this task.
    CurrentTaskChoice,
    /// Both were confirmed, and the one for this exact person and occasion
    /// applies.
    ExactScopeOverGlobal,
    /// A confirmed value outranks one nobody confirmed.
    ConfirmedOverInferred,
}

/// A value the ladder set aside, beside the one it kept.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ConflictRecord {
    pub field: TaskField,
    pub kept: RankedRegister,
    pub set_aside: RankedRegister,
    pub reason: ConflictReason,
}

/// The one checked result a draft is built from.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ResolvedTask {
    stance: ReplyIntentKind,
    register: RankedRegister,
    conflicts: Vec<ConflictRecord>,
    citations: Vec<Uuid>,
    evidence: EvidenceView,
}

impl ResolvedTask {
    pub fn stance(&self) -> ReplyIntentKind {
        self.stance
    }

    pub fn register(&self) -> RankedRegister {
        self.register
    }

    /// In ladder order of the value set aside.
    pub fn conflicts(&self) -> &[ConflictRecord] {
        &self.conflicts
    }

    pub fn citations(&self) -> &[Uuid] {
        &self.citations
    }

    pub fn evidence(&self) -> &EvidenceView {
        &self.evidence
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, thiserror::Error)]
pub enum TaskMaterialError {
    #[error("material {memory_id} is cited but is not part of this task's evidence")]
    CitationOutsideEvidence { memory_id: Uuid },
    #[error("material {memory_id} is cited more than once")]
    DuplicateCitation { memory_id: Uuid },
    #[error("material {memory_id} is listed more than once in this task's evidence")]
    DuplicateMaterial { memory_id: Uuid },
    /// Refused rather than filled with a default: a missing register is not a
    /// neutral one.
    #[error("no ledger holds a register for this task")]
    NoRegister,
}

/// Compose one task.
pub fn resolve(
    goal: &CurrentGoal,
    owner: &OwnerView,
    evidence: &EvidenceView,
    habits: &InferredHabits,
    citations: &[Uuid],
) -> Result<ResolvedTask, TaskMaterialError> {
    let mut cited = BTreeSet::new();
    for &memory_id in citations {
        if !evidence.holds(memory_id) {
            return Err(TaskMaterialError::CitationOutsideEvidence { memory_id });
        }
        if !cited.insert(memory_id) {
            return Err(TaskMaterialError::DuplicateCitation { memory_id });
        }
    }

    let ladder: Vec<RankedRegister> = [
        goal.one_time_register
            .map(|value| RankedRegister::new(value, RegisterSource::OneTime)),
        owner.scoped_register.map(|scoped| {
            RankedRegister::new(
                scoped.register,
                RegisterSource::ScopedPreference {
                    preference_id: scoped.preference_id,
                    revision: scoped.revision,
                    memory_id: scoped.memory_id,
                },
            )
        }),
        owner
            .global_register
            .map(|value| RankedRegister::new(value, RegisterSource::GlobalLocked)),
        habits
            .global_register
            .map(|value| RankedRegister::new(value, RegisterSource::GlobalUnlocked)),
    ]
    .into_iter()
    .flatten()
    .collect();
    let Some((&kept, lower)) = ladder.split_first() else {
        return Err(TaskMaterialError::NoRegister);
    };
    let conflicts = lower
        .iter()
        .filter(|candidate| candidate.value != kept.value)
        .map(|&set_aside| ConflictRecord {
            field: TaskField::Register,
            kept,
            set_aside,
            reason: reason(kept, set_aside),
        })
        .collect();

    Ok(ResolvedTask {
        stance: goal.intent.kind(),
        register: kept,
        conflicts,
        citations: citations.to_vec(),
        evidence: evidence.clone(),
    })
}

/// `kept` is above `set_aside` on the ladder, and the only confirmed value
/// below another confirmed one is the global lock below the exact scope.
fn reason(kept: RankedRegister, set_aside: RankedRegister) -> ConflictReason {
    match (kept.rank, set_aside.rank) {
        (Rank::CurrentTask, _) => ConflictReason::CurrentTaskChoice,
        (_, Rank::OwnerConfirmed) => ConflictReason::ExactScopeOverGlobal,
        _ => ConflictReason::ConfirmedOverInferred,
    }
}
