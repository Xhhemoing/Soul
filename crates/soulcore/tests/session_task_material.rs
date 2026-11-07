//! v0.5 task material end to end, on synthetic temp stores: what this task
//! asks outranks history, a one-time choice is not kept, a correction reaches
//! the next draft in its scope, a forget reaches prepared material, the D109
//! preference stays out of drafts with hand-picked memory or Assistance, and
//! E1 reads none of it.
use soul_draft::memory_context::MemoryContextPrivacy;
use soul_draft::task_material::{
    ConflictReason, ConflictRecord, EvidenceMaterial, EvidenceSupport, RankedRegister,
    RegisterSource, ResolvedTask, TaskField,
};
use soul_profile::voice::VoiceSetting;
use soul_schema::{
    common::SchemaVersion,
    contact::{ContactClass, SoulContact},
    memory::ForgetState,
};
use soul_store_api::forget::{ForgetOps, ForgetUnit};
use soul_store_api::GraphStore;
use soul_testkit::MockLlm;
use soulcore::commands::draft::{DraftSource, E1DraftPlan, ReplyIntent, ReplyIntentKind};
use soulcore::commands::memory::{ForgetConfirmation, NewMemory};
use soulcore::commands::profile as profile_commands;
use soulcore::commands::session::{
    AssistanceContextView, AssistanceItemRequest, AssistanceItemRow, CreateAssistanceGoal,
    MemoryContextRequest, PreferenceOccasion as Occasion, ScopedDraftView, ScopedRegisterReceipt,
    Session, SessionRefusal, VoiceRegister as Register, OWNER_PROFILE_ID,
};
use uuid::Uuid;

const PASTE: &str = "合成消息：周六能来帮我搬家吗？";
const HABIT: &str = "以前这类请求我通常都答应";
const NOTE: &str = "合成补充：只说明周六整天都在外地";
const NOW: i64 = 1_793_000_000;

const FORMAL_ANSWER: &str = "您好，消息我看到了，先回一句。\n我这边的想法是这样：\n（这里写你要说的内容）\n以上，若有需要请随时告知。🙂";
const CASUAL_ANSWER: &str =
    "嗨，消息我看到了，先回一句。\n我这边的想法是这样：\n（这里写你要说的内容）\n先这样，有事再说。🙂";
const FORMAL_DECLINE: &str = "您好，消息我看到了，先回一句。\n这次我没法答应，先说声抱歉。\n（这里写你要说的内容）\n以上，若有需要请随时告知。🙂";
const CASUAL_CUSTOM: &str =
    "嗨，消息我看到了，先回一句。\n具体意思我写在下面：\n（这里写你要说的内容）\n先这样，有事再说。🙂";
const PLAIN_CUSTOM: &str = "你好，消息我看到了，先回一句。\n具体意思我写在下面：\n（这里写你要说的内容）\n先回到这里，有需要随时说。🙂";

enum Global {
    LockedFormal,
    InferredCasual,
}

struct Lab {
    _dir: tempfile::TempDir,
    session: Session,
    endpoint: MockLlm,
    x: Uuid,
    y: Uuid,
}

fn lab(global: Global) -> Lab {
    let dir = tempfile::tempdir().unwrap();
    let mut session = Session::open(dir.path());
    let endpoint = MockLlm::start().unwrap();
    session.set_user_endpoint(&endpoint.base_url()).unwrap();
    match global {
        Global::LockedFormal => {
            session.set_voice("register", "formal").unwrap();
        }
        Global::InferredCasual => {
            let shared = session.store().unwrap();
            let mut store = shared.lock().unwrap();
            assert!(profile_commands::suggest_voice(
                &mut store,
                OWNER_PROFILE_ID,
                VoiceSetting::Register(Register::Casual),
                NOW,
            )
            .unwrap());
        }
    }
    let x = Uuid::now_v7();
    let y = Uuid::now_v7();
    {
        let shared = session.store().unwrap();
        let mut store = shared.lock().unwrap();
        for id in [x, y] {
            store
                .put_contact(SoulContact {
                    schema_version: SchemaVersion,
                    contact_id: id,
                    contact_class: ContactClass::ThirdParty,
                    display_label_ref: None,
                    identifiers: None,
                    forget_state: ForgetState::Active,
                })
                .unwrap();
        }
    }
    Lab {
        _dir: dir,
        session,
        endpoint,
        x,
        y,
    }
}

/// D109's own propose/confirm flow, as the owner would go through it.
fn confirm(
    session: &mut Session,
    person: Uuid,
    occasion: Occasion,
    register: Register,
) -> ScopedRegisterReceipt {
    let result = session
        .draft_scoped_reply("synthetic", &person.to_string(), occasion)
        .unwrap();
    let proposal = session
        .propose_scoped_register(&result.result_id.to_string(), 1, register)
        .unwrap();
    session
        .confirm_scoped_register(
            &proposal.proposal_id.to_string(),
            proposal.expected_revision,
        )
        .unwrap()
}

fn intent(kind: ReplyIntentKind, note: &str) -> ReplyIntent {
    ReplyIntent::new(kind, note).unwrap()
}

fn task(
    session: &mut Session,
    person: Uuid,
    occasion: Occasion,
    intent: ReplyIntent,
    one_time: Option<Register>,
    context: Option<&str>,
) -> Result<(ScopedDraftView, ResolvedTask), SessionRefusal> {
    session.draft_scoped_task(
        PASTE,
        &person.to_string(),
        occasion,
        intent,
        one_time,
        context,
    )
}

fn answer(
    session: &mut Session,
    person: Uuid,
    occasion: Occasion,
) -> (ScopedDraftView, ResolvedTask) {
    task(
        session,
        person,
        occasion,
        ReplyIntent::default(),
        None,
        None,
    )
    .unwrap()
}

fn scoped(receipt: &ScopedRegisterReceipt) -> RegisterSource {
    RegisterSource::ScopedPreference {
        preference_id: receipt.preference_id,
        revision: receipt.revision,
        memory_id: receipt.memory_id,
    }
}

fn applied(view: &ScopedDraftView) -> Option<(Uuid, Uuid, Uuid, Register)> {
    view.applied_preference.as_ref().map(|receipt| {
        (
            receipt.preference_id,
            receipt.revision,
            receipt.memory_id,
            receipt.register,
        )
    })
}

fn as_tuple(receipt: &ScopedRegisterReceipt) -> Option<(Uuid, Uuid, Uuid, Register)> {
    Some((
        receipt.preference_id,
        receipt.revision,
        receipt.memory_id,
        receipt.register,
    ))
}

fn owner_memory(session: &mut Session, summary: &str) -> Uuid {
    Uuid::parse_str(
        &session
            .write_memory(&NewMemory {
                memory_type: "preference".to_owned(),
                title: "合成记录".to_owned(),
                summary: summary.to_owned(),
            })
            .unwrap()
            .memory_id,
    )
    .unwrap()
}

fn context(session: &mut Session, id: Uuid) -> String {
    session
        .prepare_memory_context(MemoryContextRequest {
            candidate_ids: vec![id],
            query: None,
            memory_type: None,
            time_specific: false,
        })
        .unwrap()
        .context_id
        .expect("one owner memory is context")
        .to_string()
}

fn assistance_goal(session: &mut Session) -> AssistanceItemRow {
    session
        .create_assistance_goal(CreateAssistanceGoal {
            title: "合成目标".to_owned(),
            summary: "合成目标：周五前交周报".to_owned(),
            deadline_at: None,
            source_observation: None,
        })
        .unwrap()
        .item
}

/// The memory context the Assistance page prepares for a manual goal.
fn assistance_context(session: &mut Session, goal: &AssistanceItemRow) -> String {
    let AssistanceContextView::Memory { memory, .. } = session
        .prepare_assistance_context(AssistanceItemRequest {
            item_id: goal.item_id,
            expected_revision: goal.revision,
        })
        .unwrap()
    else {
        panic!("a manual goal prepares a memory context");
    };
    memory.context_id.unwrap().to_string()
}

fn status_json(session: &Session, person: Uuid, occasion: Occasion) -> serde_json::Value {
    serde_json::to_value(
        session
            .scoped_register_status(&person.to_string(), occasion)
            .unwrap(),
    )
    .unwrap()
}

fn audit_json(session: &Session) -> String {
    serde_json::to_string(&session.audit().unwrap()).unwrap()
}

fn conflict(
    kept: RankedRegister,
    set_aside: RankedRegister,
    reason: ConflictReason,
) -> ConflictRecord {
    ConflictRecord {
        field: TaskField::Register,
        kept,
        set_aside,
        reason,
    }
}

/// The current-owner section of an E1 body, as `reply_intent_chains.rs` reads it.
fn current_owner(plan: &E1DraftPlan) -> String {
    let first = plan.body_preview.lines().next().unwrap();
    let nonce = first
        .strip_prefix("<<<CURRENT_OWNER_")
        .and_then(|line| line.strip_suffix(">>>"))
        .unwrap();
    let content = plan
        .body_preview
        .strip_prefix(&format!("{first}\n"))
        .unwrap();
    let (owner, _) = content
        .split_once(&format!(
            "\n<<<END_CURRENT_OWNER_{nonce}>>>\n<<<QUOTED_HISTORY_{nonce}>>>\n"
        ))
        .unwrap();
    owner.to_owned()
}

#[test]
fn s1_a_past_habit_of_accepting_does_not_turn_this_decline_into_an_accept() {
    let Lab {
        _dir,
        mut session,
        endpoint,
        x,
        ..
    } = lab(Global::LockedFormal);
    let habit = owner_memory(&mut session, HABIT);
    let decline = || intent(ReplyIntentKind::Decline, "");

    let held = context(&mut session, habit);
    let wrong = task(
        &mut session,
        x,
        Occasion::Personal,
        decline(),
        None,
        Some(&Uuid::now_v7().to_string()),
    )
    .unwrap_err();
    assert_eq!(wrong.reason_code, "MEMORY_CONTEXT_CHANGED");
    let spent = task(
        &mut session,
        x,
        Occasion::Personal,
        decline(),
        None,
        Some(&held),
    )
    .unwrap_err();
    assert_eq!(spent.reason_code, "MEMORY_CONTEXT_CHANGED");

    let held = context(&mut session, habit);
    let unknown = task(
        &mut session,
        Uuid::now_v7(),
        Occasion::Personal,
        decline(),
        None,
        Some(&held),
    )
    .unwrap_err();
    assert_ne!(unknown.reason_code, "MEMORY_CONTEXT_CHANGED");
    let spent = task(
        &mut session,
        x,
        Occasion::Personal,
        decline(),
        None,
        Some(&held),
    )
    .unwrap_err();
    assert_eq!(spent.reason_code, "MEMORY_CONTEXT_CHANGED");

    let held = context(&mut session, habit);
    let (view, resolved) = task(
        &mut session,
        x,
        Occasion::Personal,
        decline(),
        None,
        Some(&held),
    )
    .unwrap();

    assert_eq!(view.draft.text, FORMAL_DECLINE);
    assert!(!view.draft.text.contains("这件事我可以。"));
    assert_eq!(view.draft.source, DraftSource::ToneTemplate);
    assert_eq!(resolved.stance(), ReplyIntentKind::Decline);
    assert_eq!(
        resolved.register(),
        RankedRegister::new(Register::Formal, RegisterSource::GlobalLocked)
    );
    assert!(resolved.conflicts().is_empty());
    assert!(resolved.citations().is_empty());
    assert_eq!(
        resolved.evidence().materials(),
        &[EvidenceMaterial {
            memory_id: habit,
            privacy: MemoryContextPrivacy::Owner,
        }]
    );
    assert!(resolved.evidence().gaps().is_empty());
    assert_eq!(resolved.evidence().support(), EvidenceSupport::Unassessed);
    assert!(view.applied_preference.is_none());
    let surfaces = format!(
        "{}{resolved:?}{}",
        serde_json::to_string(&view).unwrap(),
        audit_json(&session)
    );
    assert!(!surfaces.contains(HABIT));
    assert!(!surfaces.contains("合成记录"));
    assert!(!surfaces.contains(PASTE));

    let spent = task(
        &mut session,
        x,
        Occasion::Personal,
        decline(),
        None,
        Some(&held),
    )
    .unwrap_err();
    assert_eq!(spent.reason_code, "MEMORY_CONTEXT_CHANGED");
    assert_eq!(endpoint.request_count(), 0);
}

#[test]
fn s2_a_confirmed_formal_scope_outranks_an_inferred_casual_habit_and_says_so() {
    let Lab {
        _dir,
        mut session,
        endpoint,
        x,
        y,
    } = lab(Global::InferredCasual);
    let formal = confirm(&mut session, x, Occasion::Personal, Register::Formal);
    let profile = session.profile().unwrap();

    let (view, resolved) = answer(&mut session, x, Occasion::Personal);
    assert_eq!(view.draft.text, FORMAL_ANSWER);
    let kept = RankedRegister::new(Register::Formal, scoped(&formal));
    assert_eq!(resolved.register(), kept);
    assert_eq!(
        resolved.conflicts(),
        &[conflict(
            kept,
            RankedRegister::new(Register::Casual, RegisterSource::GlobalUnlocked),
            ConflictReason::ConfirmedOverInferred,
        )]
    );
    assert_eq!(applied(&view), as_tuple(&formal));

    let (other, resolved) = answer(&mut session, y, Occasion::Personal);
    assert_eq!(other.draft.text, CASUAL_ANSWER);
    assert_eq!(
        resolved.register(),
        RankedRegister::new(Register::Casual, RegisterSource::GlobalUnlocked)
    );
    assert!(resolved.conflicts().is_empty());
    assert!(other.applied_preference.is_none());

    assert_eq!(session.profile().unwrap(), profile);
    assert_eq!(endpoint.request_count(), 0);
}

#[test]
fn s3_a_one_time_register_reaches_this_draft_only_and_the_note_is_neither_drafted_nor_kept() {
    let Lab {
        _dir,
        mut session,
        endpoint,
        x,
        ..
    } = lab(Global::InferredCasual);
    let formal = confirm(&mut session, x, Occasion::Personal, Register::Formal);
    let profile = session.profile().unwrap();
    let memories = session.memories().unwrap();
    let status = status_json(&session, x, Occasion::Personal);
    let audit_before = session.audit().unwrap().entries.len();

    let (view, resolved) = task(
        &mut session,
        x,
        Occasion::Personal,
        intent(ReplyIntentKind::Custom, NOTE),
        Some(Register::Casual),
        None,
    )
    .unwrap();
    assert_eq!(view.draft.text, CASUAL_CUSTOM);
    let kept = RankedRegister::new(Register::Casual, RegisterSource::OneTime);
    assert_eq!(resolved.register(), kept);
    assert_eq!(
        resolved.conflicts(),
        &[conflict(
            kept,
            RankedRegister::new(Register::Formal, scoped(&formal)),
            ConflictReason::CurrentTaskChoice,
        )]
    );
    assert!(view.applied_preference.is_none());
    assert_eq!(
        session.audit().unwrap().entries.len(),
        audit_before + view.draft.audit().len()
    );

    let (next, resolved) = answer(&mut session, x, Occasion::Personal);
    assert_eq!(next.draft.text, FORMAL_ANSWER);
    assert_eq!(
        resolved.register(),
        RankedRegister::new(Register::Formal, scoped(&formal))
    );

    assert_eq!(session.memories().unwrap(), memories);
    assert_eq!(status_json(&session, x, Occasion::Personal), status);
    assert_eq!(session.profile().unwrap(), profile);
    let surfaces = format!(
        "{}{}{view:?}{resolved:?}",
        audit_json(&session),
        serde_json::to_string(&view).unwrap()
    );
    assert!(!surfaces.contains(NOTE));
    assert!(!surfaces.contains(PASTE));
    assert_eq!(endpoint.request_count(), 0);
}

#[test]
fn s4_a_correction_changes_the_next_draft_in_its_own_scope_only() {
    let Lab {
        _dir,
        mut session,
        endpoint,
        x,
        ..
    } = lab(Global::InferredCasual);
    confirm(&mut session, x, Occasion::Personal, Register::Formal);
    let work = confirm(&mut session, x, Occasion::Work, Register::Formal);
    let (before, _) = answer(&mut session, x, Occasion::Personal);
    assert_eq!(before.draft.text, FORMAL_ANSWER);
    let (work_before, work_resolved) = answer(&mut session, x, Occasion::Work);

    let casual = confirm(&mut session, x, Occasion::Personal, Register::Casual);
    let (after, resolved) = answer(&mut session, x, Occasion::Personal);
    assert_eq!(after.draft.text, CASUAL_ANSWER);
    assert_eq!(
        resolved.register(),
        RankedRegister::new(Register::Casual, scoped(&casual))
    );
    assert!(resolved.conflicts().is_empty());
    assert_eq!(applied(&after), as_tuple(&casual));

    let (work_after, work_again) = answer(&mut session, x, Occasion::Work);
    assert_eq!(work_after.draft.text, FORMAL_ANSWER);
    assert_eq!(work_after.draft.text, work_before.draft.text);
    assert_eq!(work_again, work_resolved);
    assert_eq!(applied(&work_after), as_tuple(&work));
    assert_eq!(endpoint.request_count(), 0);
}

#[test]
fn s5_a_forget_leaves_prepared_material_unusable() {
    let Lab {
        _dir,
        mut session,
        endpoint,
        x,
        ..
    } = lab(Global::LockedFormal);
    let decline = || intent(ReplyIntentKind::Decline, "");

    let first = owner_memory(&mut session, HABIT);
    let held = context(&mut session, first);
    let preview = session.preview_forget(&first.to_string()).unwrap();
    session
        .forget_memory(&ForgetConfirmation {
            preview_id: preview.preview_id,
            memory_id: first.to_string(),
        })
        .unwrap();
    let refused = task(
        &mut session,
        x,
        Occasion::Personal,
        decline(),
        None,
        Some(&held),
    )
    .unwrap_err();
    assert_eq!(refused.reason_code, "MEMORY_CONTEXT_CHANGED");

    let second = owner_memory(&mut session, "合成记录：另一条旧习惯");
    let held = context(&mut session, second);
    {
        let shared = session.store().unwrap();
        let mut store = shared.lock().unwrap();
        store.execute_forget(ForgetUnit::Memory(second)).unwrap();
    }
    let refused = task(
        &mut session,
        x,
        Occasion::Personal,
        decline(),
        None,
        Some(&held),
    )
    .unwrap_err();
    assert_eq!(refused.reason_code, "MEMORY_CONTEXT_CHANGED");

    let (fresh, resolved) =
        task(&mut session, x, Occasion::Personal, decline(), None, None).unwrap();
    assert_eq!(fresh.draft.text, FORMAL_DECLINE);
    assert!(resolved.citations().is_empty());
    assert!(resolved.evidence().materials().is_empty());
    assert!(resolved.evidence().gaps().is_empty());
    let seen = format!("{resolved:?}{}", serde_json::to_string(&fresh).unwrap());
    assert!(!seen.contains(&first.to_string()));
    assert!(!seen.contains(&second.to_string()));
    assert_eq!(endpoint.request_count(), 0);
}

#[test]
fn s6_e1_current_owner_material_is_the_same_before_and_after_a_task_draft() {
    let Lab {
        _dir,
        mut session,
        endpoint,
        x,
        ..
    } = lab(Global::LockedFormal);
    confirm(&mut session, x, Occasion::Personal, Register::Casual);
    let habit = owner_memory(&mut session, HABIT);
    let e1_intent = || intent(ReplyIntentKind::Decline, "合成事实：周六已另有安排");

    let before = current_owner(
        &session
            .prepare_draft_with_intent("synthetic received words", None, Some(e1_intent()))
            .unwrap(),
    );

    let held = context(&mut session, habit);
    let (view, resolved) = task(
        &mut session,
        x,
        Occasion::Personal,
        intent(ReplyIntentKind::Custom, NOTE),
        Some(Register::Plain),
        Some(&held),
    )
    .unwrap();
    assert_eq!(view.draft.text, PLAIN_CUSTOM);
    assert_eq!(
        resolved.conflicts(),
        &[conflict(
            RankedRegister::new(Register::Plain, RegisterSource::OneTime),
            RankedRegister::new(Register::Formal, RegisterSource::GlobalLocked),
            ConflictReason::CurrentTaskChoice,
        )]
    );

    let plan = session
        .prepare_draft_with_intent("synthetic received words", None, Some(e1_intent()))
        .unwrap();
    let after = current_owner(&plan);
    assert_eq!(after, before);
    assert!(after.contains("语气：正式"));
    assert!(after.contains("kind: decline"));
    for absent in ["随意", "平实", NOTE, HABIT, "具体意思", "语域偏好"] {
        assert!(!plan.body_preview.contains(absent), "{absent} reached E1");
    }

    assert_eq!(endpoint.request_count(), 0);
    let _ = session.generate_draft(&plan.approval());
    let requests = endpoint.requests();
    assert_eq!(requests.len(), 1);
    let wire: serde_json::Value = serde_json::from_str(&requests[0].body).unwrap();
    assert_eq!(wire["messages"][1]["content"], plan.body_preview);
}

#[test]
fn an_exact_scope_preference_outranks_a_locked_global_register_and_says_so() {
    let Lab {
        _dir,
        mut session,
        endpoint,
        x,
        y,
    } = lab(Global::LockedFormal);
    let casual = confirm(&mut session, x, Occasion::Personal, Register::Casual);

    let (view, resolved) = answer(&mut session, x, Occasion::Personal);
    assert_eq!(view.draft.text, CASUAL_ANSWER);
    let kept = RankedRegister::new(Register::Casual, scoped(&casual));
    assert_eq!(resolved.register(), kept);
    assert_eq!(
        resolved.conflicts(),
        &[conflict(
            kept,
            RankedRegister::new(Register::Formal, RegisterSource::GlobalLocked),
            ConflictReason::ExactScopeOverGlobal,
        )]
    );
    assert_eq!(applied(&view), as_tuple(&casual));

    let (other, resolved) = answer(&mut session, y, Occasion::Personal);
    assert_eq!(other.draft.text, FORMAL_ANSWER);
    assert_eq!(
        resolved.register(),
        RankedRegister::new(Register::Formal, RegisterSource::GlobalLocked)
    );
    assert!(resolved.conflicts().is_empty());
    assert!(other.applied_preference.is_none());
    assert_eq!(endpoint.request_count(), 0);
}

#[test]
fn a_hand_picked_memory_context_keeps_the_scoped_preference_out_of_the_task() {
    let Lab {
        _dir,
        mut session,
        endpoint,
        x,
        ..
    } = lab(Global::LockedFormal);
    let casual = confirm(&mut session, x, Occasion::Personal, Register::Casual);
    let habit = owner_memory(&mut session, HABIT);
    let held = context(&mut session, habit);

    let (view, resolved) = task(
        &mut session,
        x,
        Occasion::Personal,
        ReplyIntent::default(),
        None,
        Some(&held),
    )
    .unwrap();
    assert_eq!(view.draft.text, FORMAL_ANSWER);
    assert_eq!(
        resolved.register(),
        RankedRegister::new(Register::Formal, RegisterSource::GlobalLocked)
    );
    assert!(resolved.conflicts().is_empty());
    assert!(view.applied_preference.is_none());

    let (without, _) = answer(&mut session, x, Occasion::Personal);
    assert_eq!(applied(&without), as_tuple(&casual));
    assert_eq!(endpoint.request_count(), 0);
}

#[test]
fn a_memory_context_bound_to_an_assistance_item_is_refused_and_spent() {
    let Lab {
        _dir,
        mut session,
        endpoint,
        x,
        ..
    } = lab(Global::LockedFormal);
    let goal = assistance_goal(&mut session);
    let bound = assistance_context(&mut session, &goal);

    let refused = task(
        &mut session,
        x,
        Occasion::Personal,
        ReplyIntent::default(),
        None,
        Some(&bound),
    )
    .unwrap_err();
    assert_eq!(refused.reason_code, "MEMORY_CONTEXT_CHANGED");
    let reused = session.draft_pasted_with_memory(PASTE, &bound).unwrap_err();
    assert_eq!(reused.reason_code, "MEMORY_CONTEXT_CHANGED");

    let fresh = assistance_context(&mut session, &goal);
    assert!(session.draft_pasted_with_memory(PASTE, &fresh).is_ok());
    assert_eq!(endpoint.request_count(), 0);
}

#[test]
fn a_task_draft_holds_no_result_a_scoped_preference_could_be_proposed_from() {
    let Lab {
        _dir,
        mut session,
        endpoint,
        x,
        ..
    } = lab(Global::InferredCasual);
    let (view, _) = task(
        &mut session,
        x,
        Occasion::Personal,
        ReplyIntent::default(),
        Some(Register::Formal),
        None,
    )
    .unwrap();

    let refused = session
        .propose_scoped_register(&view.result_id.to_string(), 1, Register::Formal)
        .unwrap_err();
    assert_eq!(refused.reason_code, "ROUTINE");
    assert_eq!(endpoint.request_count(), 0);
}
