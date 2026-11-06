//! v0.5 task material: the ladder keeps the higher register and reports every
//! lower one that differs, the stance is the intent whatever else the ledgers
//! hold, and a citation outside this task's evidence refuses the whole result.
//!
//! The ids are constants, so two runs compare byte for byte.

use uuid::Uuid;

use soul_draft::brief::ProfileBrief;
use soul_draft::draft::{DraftRequest, DraftSource, Drafter, TEMPLATE_NOTICE};
use soul_draft::memory_context::MemoryContextPrivacy;
use soul_draft::task_material::{
    resolve, ConflictReason, ConflictRecord, CurrentGoal, EvidenceGap, EvidenceGapReason,
    EvidenceMaterial, EvidenceSupport, EvidenceView, InferredHabits, OwnerView, Rank,
    RankedRegister, RegisterSource, ResolvedTask, ScopedRegister, TaskField, TaskMaterialError,
};
use soul_draft::template::{self, render_resolved, TemplateContext, BODY_SLOT};
use soul_policy::clinical::assert_non_clinical;
use soul_policy::redactor::{KnownIdentifiers, Redactor};
use soul_policy::reply_intent::{ReplyIntent, ReplyIntentKind};
use soul_profile::voice::{
    EmojiUse, VoiceDirectness, VoiceProfile, VoiceRegister, VoiceSetting, VoiceWarmth,
};
use soul_testkit::MockLlm;

const PREFERENCE: Uuid = Uuid::from_u128(0x0192b0c0_7a5c_7000_8000_000000000001);
const REVISION: Uuid = Uuid::from_u128(0x0192b0c0_7a5c_7000_8000_000000000002);
const EXPLANATION: Uuid = Uuid::from_u128(0x0192b0c0_7a5c_7000_8000_000000000003);
const MATERIAL: Uuid = Uuid::from_u128(0x0192b0c0_7a5c_7000_8000_000000000004);
const EXCLUDED: Uuid = Uuid::from_u128(0x0192b0c0_7a5c_7000_8000_000000000005);
const STRANGER: Uuid = Uuid::from_u128(0x0192b0c0_7a5c_7000_8000_000000000006);

const NOTE: &str = "合成补充：只有周日下午有空";

const KINDS: [ReplyIntentKind; 5] = [
    ReplyIntentKind::Accept,
    ReplyIntentKind::Decline,
    ReplyIntentKind::Defer,
    ReplyIntentKind::AnswerOnly,
    ReplyIntentKind::Custom,
];

#[derive(Debug, Clone, Copy)]
enum Rung {
    OneTime,
    Scoped,
    GlobalLocked,
    GlobalUnlocked,
}

impl Rung {
    fn source(self) -> RegisterSource {
        match self {
            Rung::OneTime => RegisterSource::OneTime,
            Rung::Scoped => RegisterSource::ScopedPreference {
                preference_id: PREFERENCE,
                revision: REVISION,
                memory_id: EXPLANATION,
            },
            Rung::GlobalLocked => RegisterSource::GlobalLocked,
            Rung::GlobalUnlocked => RegisterSource::GlobalUnlocked,
        }
    }
}

fn scoped(register: VoiceRegister) -> ScopedRegister {
    ScopedRegister {
        preference_id: PREFERENCE,
        revision: REVISION,
        memory_id: EXPLANATION,
        register,
    }
}

/// Ledgers holding exactly these rungs and nothing else.
fn ledgers(rungs: &[(Rung, VoiceRegister)]) -> (CurrentGoal, OwnerView, InferredHabits) {
    let mut goal = CurrentGoal::default();
    let mut owner = OwnerView::default();
    let mut habits = InferredHabits::default();
    for &(rung, value) in rungs {
        match rung {
            Rung::OneTime => goal.one_time_register = Some(value),
            Rung::Scoped => owner.scoped_register = Some(scoped(value)),
            Rung::GlobalLocked => owner.global_register = Some(value),
            Rung::GlobalUnlocked => habits.global_register = Some(value),
        }
    }
    (goal, owner, habits)
}

fn resolved(rungs: &[(Rung, VoiceRegister)]) -> ResolvedTask {
    let (goal, owner, habits) = ledgers(rungs);
    resolve(&goal, &owner, &EvidenceView::default(), &habits, &[])
        .expect("a register is on the ladder")
}

fn intent(kind: ReplyIntentKind) -> ReplyIntent {
    ReplyIntent::new(kind, NOTE).expect("a short synthetic note fits every kind")
}

fn owner_material() -> EvidenceView {
    EvidenceView::new(
        vec![EvidenceMaterial {
            memory_id: MATERIAL,
            privacy: MemoryContextPrivacy::Owner,
        }],
        vec![EvidenceGap {
            memory_id: EXCLUDED,
            reason: EvidenceGapReason::KeywordMismatch,
        }],
    )
    .expect("one material")
}

fn drafter() -> Drafter {
    Drafter::new(Redactor::new(KnownIdentifiers::new()), "local-model")
}

fn stance_line(kind: ReplyIntentKind, warmth: VoiceWarmth) -> &'static str {
    match (kind, warmth) {
        (ReplyIntentKind::Accept, _) => "这件事我可以。",
        (ReplyIntentKind::Decline, _) => "这次我帮不上，先说声抱歉。",
        (ReplyIntentKind::Defer, _) => "这件事我暂时还定不下来。",
        (ReplyIntentKind::Custom, _) => "具体意思我写在下面：",
        (ReplyIntentKind::AnswerOnly, VoiceWarmth::Warm) => "先谢谢你专门说一声。",
        (ReplyIntentKind::AnswerOnly, VoiceWarmth::Even) => "我这边的想法是这样：",
        (ReplyIntentKind::AnswerOnly, VoiceWarmth::Cool) => "直接说重点。",
    }
}

#[test]
fn every_rank_pair_keeps_the_higher_register_and_reports_a_differing_lower_one() {
    use ConflictReason::{ConfirmedOverInferred, CurrentTaskChoice, ExactScopeOverGlobal};
    use Rank::{CurrentTask, Inferred, OwnerConfirmed};
    let pairs = [
        (
            Rung::OneTime,
            CurrentTask,
            Rung::Scoped,
            OwnerConfirmed,
            CurrentTaskChoice,
        ),
        (
            Rung::OneTime,
            CurrentTask,
            Rung::GlobalLocked,
            OwnerConfirmed,
            CurrentTaskChoice,
        ),
        (
            Rung::OneTime,
            CurrentTask,
            Rung::GlobalUnlocked,
            Inferred,
            CurrentTaskChoice,
        ),
        (
            Rung::Scoped,
            OwnerConfirmed,
            Rung::GlobalLocked,
            OwnerConfirmed,
            ExactScopeOverGlobal,
        ),
        (
            Rung::Scoped,
            OwnerConfirmed,
            Rung::GlobalUnlocked,
            Inferred,
            ConfirmedOverInferred,
        ),
        (
            Rung::GlobalLocked,
            OwnerConfirmed,
            Rung::GlobalUnlocked,
            Inferred,
            ConfirmedOverInferred,
        ),
    ];
    for (higher, higher_rank, lower, lower_rank, reason) in pairs {
        let kept = RankedRegister {
            value: VoiceRegister::Formal,
            rank: higher_rank,
            source: higher.source(),
        };
        let set_aside = RankedRegister {
            value: VoiceRegister::Casual,
            rank: lower_rank,
            source: lower.source(),
        };
        // Filled lowest first: the ladder, not the order of arrival, decides.
        let task = resolved(&[
            (lower, VoiceRegister::Casual),
            (higher, VoiceRegister::Formal),
        ]);
        assert_eq!(task.register(), kept, "{higher:?} over {lower:?}");
        assert_eq!(
            task.conflicts(),
            &[ConflictRecord {
                field: TaskField::Register,
                kept,
                set_aside,
                reason,
            }],
            "{higher:?} over {lower:?}"
        );

        let agreeing = resolved(&[
            (lower, VoiceRegister::Plain),
            (higher, VoiceRegister::Plain),
        ]);
        assert_eq!(
            agreeing.register(),
            RankedRegister {
                value: VoiceRegister::Plain,
                ..kept
            }
        );
        assert!(
            agreeing.conflicts().is_empty(),
            "equal values agree: {higher:?} and {lower:?}"
        );
    }
}

#[test]
fn with_every_rung_filled_each_differing_lower_value_is_its_own_record_in_ladder_order() {
    let task = resolved(&[
        (Rung::GlobalUnlocked, VoiceRegister::Casual),
        (Rung::GlobalLocked, VoiceRegister::Plain),
        (Rung::Scoped, VoiceRegister::Formal),
        (Rung::OneTime, VoiceRegister::Casual),
    ]);
    let kept = RankedRegister::new(VoiceRegister::Casual, RegisterSource::OneTime);
    assert_eq!(task.register(), kept);
    assert_eq!(
        task.conflicts(),
        &[
            ConflictRecord {
                field: TaskField::Register,
                kept,
                set_aside: RankedRegister::new(VoiceRegister::Formal, Rung::Scoped.source()),
                reason: ConflictReason::CurrentTaskChoice,
            },
            ConflictRecord {
                field: TaskField::Register,
                kept,
                set_aside: RankedRegister::new(VoiceRegister::Plain, RegisterSource::GlobalLocked),
                reason: ConflictReason::CurrentTaskChoice,
            },
        ]
    );
}

#[test]
fn a_brief_puts_its_global_register_in_exactly_one_ledger() {
    let mut locked = ProfileBrief::neutral();
    locked.set_by_user(VoiceSetting::Register(VoiceRegister::Formal));
    assert_eq!(
        OwnerView::from_brief(&locked, Some(scoped(VoiceRegister::Casual))),
        OwnerView {
            scoped_register: Some(scoped(VoiceRegister::Casual)),
            global_register: Some(VoiceRegister::Formal),
        }
    );
    assert_eq!(
        InferredHabits::from_brief(&locked),
        InferredHabits::default()
    );

    let mut inferred = ProfileBrief::neutral();
    assert!(inferred.apply_inferred(VoiceSetting::Register(VoiceRegister::Casual)));
    assert_eq!(OwnerView::from_brief(&inferred, None), OwnerView::default());
    assert_eq!(
        InferredHabits::from_brief(&inferred),
        InferredHabits {
            global_register: Some(VoiceRegister::Casual),
        }
    );

    let mut other_lock = ProfileBrief::neutral();
    other_lock.set_by_user(VoiceSetting::Warmth(VoiceWarmth::Warm));
    assert_eq!(
        OwnerView::from_brief(&other_lock, None).global_register,
        None
    );
    assert_eq!(
        InferredHabits::from_brief(&other_lock).global_register,
        Some(VoiceRegister::Plain)
    );
}

#[test]
fn ledgers_with_no_register_are_refused_rather_than_given_a_default() {
    assert_eq!(
        resolve(
            &CurrentGoal::default(),
            &OwnerView::default(),
            &EvidenceView::default(),
            &InferredHabits::default(),
            &[],
        ),
        Err(TaskMaterialError::NoRegister)
    );
}

#[test]
fn the_stance_is_the_intent_whatever_the_habits_and_the_evidence_hold() {
    let evidence = [EvidenceView::default(), owner_material()];
    let mut checked = 0;
    for kind in KINDS {
        let goal = CurrentGoal {
            intent: intent(kind),
            one_time_register: None,
        };
        for warmth in [VoiceWarmth::Cool, VoiceWarmth::Even, VoiceWarmth::Warm] {
            for habit in [
                VoiceRegister::Casual,
                VoiceRegister::Plain,
                VoiceRegister::Formal,
            ] {
                let mut voice = VoiceProfile::default();
                voice.set_by_user(VoiceSetting::Warmth(warmth));
                assert!(voice.suggest(VoiceSetting::Register(habit)));
                let brief = ProfileBrief::new(voice);
                for scoped_register in [None, Some(scoped(VoiceRegister::Formal))] {
                    let owner = OwnerView::from_brief(&brief, scoped_register);
                    for evidence in &evidence {
                        let citations: Vec<Uuid> = evidence
                            .materials()
                            .iter()
                            .map(|material| material.memory_id)
                            .collect();
                        let task = resolve(
                            &goal,
                            &owner,
                            evidence,
                            &InferredHabits::from_brief(&brief),
                            &citations,
                        )
                        .unwrap();
                        assert_eq!(task.stance(), kind);
                        let text = render_resolved(&brief, &task, TemplateContext::replying_to(1))
                            .unwrap();
                        assert_eq!(text.lines().nth(1), Some(stance_line(kind, warmth)));
                        checked += 1;
                    }
                }
            }
        }
    }
    assert_eq!(checked, 5 * 3 * 3 * 2 * 2);
}

#[test]
fn resolving_and_drafting_are_functions_of_their_inputs() {
    let mut voice = VoiceProfile::default();
    voice.set_by_user(VoiceSetting::Register(VoiceRegister::Formal));
    let brief = ProfileBrief::new(voice);
    let goal = CurrentGoal {
        intent: intent(ReplyIntentKind::Decline),
        one_time_register: Some(VoiceRegister::Casual),
    };
    let owner = OwnerView::from_brief(&brief, Some(scoped(VoiceRegister::Plain)));
    let habits = InferredHabits::from_brief(&brief);
    let evidence = owner_material();
    let request = DraftRequest::from_paste(brief, "在吗");

    let first = resolve(&goal, &owner, &evidence, &habits, &[MATERIAL]).unwrap();
    let first_draft = drafter().draft_offline_resolved(&request, &first).unwrap();
    for round in 1..32 {
        let again = resolve(&goal, &owner, &evidence, &habits, &[MATERIAL]).unwrap();
        assert_eq!(again, first, "resolution {round} differs from the first");
        assert_eq!(
            drafter().draft_offline_resolved(&request, &again).unwrap(),
            first_draft,
            "draft {round} differs from the first"
        );
    }
}

#[test]
fn a_citation_outside_this_tasks_evidence_refuses_the_whole_result() {
    let evidence = owner_material();
    let (goal, owner, habits) = ledgers(&[(Rung::GlobalUnlocked, VoiceRegister::Plain)]);
    let attempt = |citations: &[Uuid]| resolve(&goal, &owner, &evidence, &habits, citations);

    assert_eq!(
        attempt(&[STRANGER]),
        Err(TaskMaterialError::CitationOutsideEvidence {
            memory_id: STRANGER
        })
    );
    assert_eq!(
        attempt(&[MATERIAL, EXCLUDED]),
        Err(TaskMaterialError::CitationOutsideEvidence {
            memory_id: EXCLUDED
        }),
        "a gap is a candidate that did not become material"
    );
    assert_eq!(
        attempt(&[MATERIAL, MATERIAL]),
        Err(TaskMaterialError::DuplicateCitation {
            memory_id: MATERIAL
        })
    );

    let task = attempt(&[MATERIAL]).unwrap();
    assert_eq!(task.citations(), &[MATERIAL]);
    assert_eq!(task.evidence(), &evidence);
    assert_eq!(task.evidence().support(), EvidenceSupport::Unassessed);
    assert!(attempt(&[]).unwrap().citations().is_empty());

    let material = EvidenceMaterial {
        memory_id: MATERIAL,
        privacy: MemoryContextPrivacy::Owner,
    };
    assert_eq!(
        EvidenceView::new(vec![material, material], Vec::new()),
        Err(TaskMaterialError::DuplicateMaterial {
            memory_id: MATERIAL
        })
    );
}

#[test]
fn each_intent_kind_has_its_own_line_and_a_custom_note_is_never_rendered() {
    let brief = ProfileBrief::neutral();
    for (kind, expected) in [
        (
            ReplyIntentKind::Accept,
            "你好，消息我看到了，先回一句。\n这件事我可以。\n（这里写你要说的内容）\n先回到这里，有需要随时说。🙂",
        ),
        (
            ReplyIntentKind::Decline,
            "你好，消息我看到了，先回一句。\n这次我帮不上，先说声抱歉。\n（这里写你要说的内容）\n先回到这里，有需要随时说。🙂",
        ),
        (
            ReplyIntentKind::Defer,
            "你好，消息我看到了，先回一句。\n这件事我暂时还定不下来。\n（这里写你要说的内容）\n先回到这里，有需要随时说。🙂",
        ),
        (
            ReplyIntentKind::AnswerOnly,
            "你好，消息我看到了，先回一句。\n我这边的想法是这样：\n（这里写你要说的内容）\n先回到这里，有需要随时说。🙂",
        ),
        (
            ReplyIntentKind::Custom,
            "你好，消息我看到了，先回一句。\n具体意思我写在下面：\n（这里写你要说的内容）\n先回到这里，有需要随时说。🙂",
        ),
    ] {
        let goal = CurrentGoal {
            intent: intent(kind),
            one_time_register: None,
        };
        let task = resolve(
            &goal,
            &OwnerView::from_brief(&brief, None),
            &EvidenceView::default(),
            &InferredHabits::from_brief(&brief),
            &[],
        )
        .unwrap();
        let text = render_resolved(&brief, &task, TemplateContext::replying_to(1)).unwrap();
        assert_eq!(text, expected, "{kind:?}");
        assert!(!format!("{text}{goal:?}{task:?}").contains(NOTE));
    }
}

#[test]
fn with_nothing_to_override_a_resolved_draft_reads_exactly_like_the_plain_template() {
    let mut compared = 0usize;
    for locked in [true, false] {
        for register in [
            VoiceRegister::Casual,
            VoiceRegister::Plain,
            VoiceRegister::Formal,
        ] {
            for directness in [
                VoiceDirectness::Reserved,
                VoiceDirectness::Balanced,
                VoiceDirectness::Direct,
            ] {
                for warmth in [VoiceWarmth::Cool, VoiceWarmth::Even, VoiceWarmth::Warm] {
                    for emoji in [EmojiUse::Never, EmojiUse::Sparing, EmojiUse::Frequent] {
                        let mut voice = VoiceProfile::default();
                        if locked {
                            voice.set_by_user(VoiceSetting::Register(register));
                        } else {
                            assert!(voice.suggest(VoiceSetting::Register(register)));
                        }
                        voice.set_by_user(VoiceSetting::Directness(directness));
                        voice.set_by_user(VoiceSetting::Warmth(warmth));
                        voice.set_by_user(VoiceSetting::EmojiUse(emoji));
                        let brief = ProfileBrief::new(voice);
                        let task = resolve(
                            &CurrentGoal::default(),
                            &OwnerView::from_brief(&brief, None),
                            &EvidenceView::default(),
                            &InferredHabits::from_brief(&brief),
                            &[],
                        )
                        .unwrap();
                        for context in [TemplateContext::opening(), TemplateContext::replying_to(2)]
                        {
                            assert_eq!(
                                render_resolved(&brief, &task, context).unwrap(),
                                template::render(&brief, context).unwrap()
                            );
                            compared += 1;
                        }
                    }
                }
            }
        }
    }
    assert_eq!(compared, 2 * 81 * 2);
}

#[test]
fn every_register_voice_intent_and_shape_renders_something_this_product_may_say() {
    let mut rendered = 0usize;
    for one_time in [
        VoiceRegister::Casual,
        VoiceRegister::Plain,
        VoiceRegister::Formal,
    ] {
        for directness in [
            VoiceDirectness::Reserved,
            VoiceDirectness::Balanced,
            VoiceDirectness::Direct,
        ] {
            for warmth in [VoiceWarmth::Cool, VoiceWarmth::Even, VoiceWarmth::Warm] {
                for emoji in [EmojiUse::Never, EmojiUse::Sparing, EmojiUse::Frequent] {
                    let mut voice = VoiceProfile::default();
                    voice.set_by_user(VoiceSetting::Directness(directness));
                    voice.set_by_user(VoiceSetting::Warmth(warmth));
                    voice.set_by_user(VoiceSetting::EmojiUse(emoji));
                    let brief = ProfileBrief::new(voice);
                    for kind in KINDS {
                        let task = resolve(
                            &CurrentGoal {
                                intent: intent(kind),
                                one_time_register: Some(one_time),
                            },
                            &OwnerView::from_brief(&brief, None),
                            &EvidenceView::default(),
                            &InferredHabits::from_brief(&brief),
                            &[],
                        )
                        .unwrap();
                        for context in [TemplateContext::opening(), TemplateContext::replying_to(3)]
                        {
                            let text = render_resolved(&brief, &task, context).unwrap();
                            assert_non_clinical(&text).unwrap();
                            assert!(text.contains(BODY_SLOT));
                            rendered += 1;
                        }
                    }
                }
            }
        }
    }
    assert_eq!(rendered, 3 * 3 * 3 * 3 * 5 * 2);
}

#[test]
fn a_resolved_draft_is_a_local_template_and_leaves_the_brief_alone() {
    let mock = MockLlm::start().expect("a mock endpoint nobody is configured to use");
    let mut voice = VoiceProfile::default();
    voice.set_by_user(VoiceSetting::Register(VoiceRegister::Formal));
    let brief = ProfileBrief::new(voice);
    let task = resolve(
        &CurrentGoal {
            intent: intent(ReplyIntentKind::Decline),
            one_time_register: Some(VoiceRegister::Casual),
        },
        &OwnerView::from_brief(&brief, None),
        &EvidenceView::default(),
        &InferredHabits::from_brief(&brief),
        &[],
    )
    .unwrap();
    let request = DraftRequest::from_paste(brief.clone(), "明天上午十点在公司门口见");
    let draft = drafter().draft_offline_resolved(&request, &task).unwrap();

    assert_eq!(
        draft.text,
        "嗨，消息我看到了，先回一句。\n这次我帮不上，先说声抱歉。\n（这里写你要说的内容）\n先这样，有事再说。🙂"
    );
    assert_eq!(draft.source, DraftSource::ToneTemplate);
    assert_eq!(draft.degraded, None);
    assert_eq!(draft.source_notice, TEMPLATE_NOTICE);
    assert!(!draft.text.contains("公司门口"));
    assert!(!draft.text.contains(NOTE));
    assert_eq!(request.brief(), &brief);
    assert_eq!(mock.request_count(), 0);
}
