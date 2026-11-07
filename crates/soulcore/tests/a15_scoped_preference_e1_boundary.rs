//! A15: what the explanation memory written by a D109 person/occasion
//! preference can do on the E1 path.
//!
//! Confirming a scoped register also writes an ordinary owner Preference
//! memory whose summary is the confirmation notice. D133 keeps that memory
//! local: it can still be hand-picked as a local reference, but ticking it as
//! an owner excerpt is refused before anything is prepared, whatever state its
//! preference is in. No internal identifier reaches the endpoint either,
//! including a contact id in other owner text: a saved goal on the insight
//! path, and a memory that outlives the contact. All data is synthetic and the
//! endpoint is a loopback mock.

use serde_json::Value;
use soul_draft::memory_context::LOCAL_MEMORY_PLACEHOLDER;
use soul_memory::{MemoryPrivacyClass, SelectionOutcome};
use soul_policy::redactor::{Redactor, ACCOUNT_PLACEHOLDER, NAME_PLACEHOLDER};
use soul_schema::{
    common::{SchemaVersion, SealedSubject},
    contact::{ContactClass, SoulContact},
    memory::{ForgetState, MemoryType},
};
use soul_store_api::import::{ImportSourceKind, LegacyImportChoice};
use soul_store_api::{BlobStore, ForgetOps, ForgetUnit, GraphStore, SealRequest};
use soul_testkit::fixtures;
use soul_testkit::mock_llm::{MockLlm, RecordedRequest};
use soulcore::commands::draft::{known_identifiers, E1DraftPlan};
use soulcore::commands::memory::{MemoryChange, NewMemory};
use soulcore::commands::session::{
    AssistanceContextView, AssistanceItemDetail, AssistanceItemRequest, CreateAssistanceGoal,
    LinkAssistanceObservation, MemoryContextRequest, MemoryDraftPlan,
    PreferenceOccasion as Occasion, ScopedRegisterReceipt, Session, VoiceRegister as Register,
    OWNER_PROFILE_ID,
};
use uuid::Uuid;

/// Seven or more digits in a row are placeheld as a phone number. This id has
/// no such run, so the outbound checks measure how a UUID is treated rather
/// than the digit layout of a random one.
const PERSON: &str = "a15ca1ed-bead-7cab-bfed-facade0b1e55";
const PASTE: &str = "synthetic paste";
const EXPLANATION_TITLE: &str = "我的范围语域偏好";
const EXPLANATION_HEAD: &str = "保存的是我的表达偏好";
const LOCAL_ONLY: &str = "SCOPED_PREFERENCE_LOCAL_ONLY";

struct Fixture {
    session: Session,
    endpoint: MockLlm,
    person: Uuid,
    _dir: tempfile::TempDir,
}

fn fixture() -> Fixture {
    let dir = tempfile::tempdir().unwrap();
    let endpoint = MockLlm::start().unwrap();
    let mut session = Session::open(dir.path());
    session.set_voice("register", "formal").unwrap();
    session.set_user_endpoint(&endpoint.base_url()).unwrap();
    let person = Uuid::parse_str(PERSON).unwrap();
    {
        let shared = session.store().unwrap();
        let mut store = shared.lock().unwrap();
        store
            .put_contact(SoulContact {
                schema_version: SchemaVersion,
                contact_id: person,
                contact_class: ContactClass::ThirdParty,
                display_label_ref: None,
                identifiers: None,
                forget_state: ForgetState::Active,
            })
            .unwrap();
    }
    Fixture {
        session,
        endpoint,
        person,
        _dir: dir,
    }
}

/// The synthetic `soul-import-v1` corpus, with the person its first local
/// insight is about as the person under test. Returns that insight's bundle.
fn imported_fixture() -> (Fixture, Uuid) {
    let dir = tempfile::tempdir().unwrap();
    let endpoint = MockLlm::start().unwrap();
    let mut session = Session::open(dir.path());
    session.set_user_endpoint(&endpoint.base_url()).unwrap();
    let text = fixtures::read_text("import/soul-import-v1/valid_basic.jsonl").unwrap();
    let work = session
        .begin_import_prepare(
            text,
            ImportSourceKind::SoulImportV1,
            None,
            LegacyImportChoice::Reject,
        )
        .unwrap();
    let prepared = session.complete_import_prepare(work.execute()).unwrap();
    let work = session
        .begin_import(
            &prepared.operation.operation_id.to_string(),
            &prepared.operation.preview_id.to_string(),
        )
        .unwrap();
    session.complete_import(work.execute()).unwrap();
    let bundle = session.local_insights().unwrap().remove(0);
    let person = Uuid::parse_str(&bundle.summaries[0].contact_id).unwrap();
    let fixture = Fixture {
        session,
        endpoint,
        person,
        _dir: dir,
    };
    (fixture, bundle.bundle_id)
}

fn pointer(item: &AssistanceItemDetail) -> AssistanceItemRequest {
    AssistanceItemRequest {
        item_id: item.item.item_id,
        expected_revision: item.item.revision,
    }
}

fn save_casual(fixture: &mut Fixture) -> ScopedRegisterReceipt {
    let person = fixture.person.to_string();
    let session = &mut fixture.session;
    let result = session
        .draft_scoped_reply(PASTE, &person, Occasion::Personal)
        .unwrap();
    let proposal = session
        .propose_scoped_register(&result.result_id.to_string(), 1, Register::Casual)
        .unwrap();
    session
        .confirm_scoped_register(
            &proposal.proposal_id.to_string(),
            proposal.expected_revision,
        )
        .unwrap()
}

fn by_id(memory_id: Uuid) -> MemoryContextRequest {
    MemoryContextRequest {
        candidate_ids: vec![memory_id],
        query: None,
        memory_type: None,
        time_specific: false,
    }
}

fn select(session: &mut Session, memory_ids: &[Uuid]) -> String {
    session
        .prepare_memory_context(MemoryContextRequest {
            candidate_ids: memory_ids.to_vec(),
            ..by_id(memory_ids[0])
        })
        .unwrap()
        .context_id
        .expect("owner memories are selectable")
        .to_string()
}

fn prepare(session: &mut Session, memory_id: Uuid, owner_ids: &[Uuid]) -> MemoryDraftPlan {
    let context = select(session, &[memory_id]);
    session
        .prepare_draft_with_memory(PASTE, &context, owner_ids, false)
        .unwrap()
}

fn refuse_ticked(f: &mut Fixture, context: &str, owner_ids: &[Uuid]) {
    let refusal = f
        .session
        .prepare_draft_with_memory(PASTE, context, owner_ids, false)
        .expect_err("a ticked explanation memory never reaches E1");
    assert_eq!(refusal.reason_code, LOCAL_ONLY, "{}", refusal.explanation);
    assert_eq!(f.endpoint.request_count(), 0);
}

fn assert_no_explanation(content: &str) {
    for text in [EXPLANATION_TITLE, EXPLANATION_HEAD, "随意"] {
        assert!(
            !content.contains(text),
            "`{text}` reached the request: {content}"
        );
    }
}

fn approve(fixture: &mut Fixture, plan: &E1DraftPlan) -> RecordedRequest {
    let before = fixture.endpoint.request_count();
    fixture
        .session
        .generate_draft(&plan.approval())
        .expect("the loopback endpoint answers");
    let sent = fixture.endpoint.requests();
    assert_eq!(sent.len(), before + 1, "one approval, one request");
    sent.last().cloned().unwrap()
}

fn user_content(request: &RecordedRequest) -> String {
    let wire: Value = serde_json::from_str(&request.body).unwrap();
    wire["messages"][1]["content"].as_str().unwrap().to_owned()
}

/// Every request fences its sections with a nonce of its own; placeholding
/// must leave all four fences whole and naming the same one.
fn assert_markers_intact(body: &str) {
    let (_, rest) = body
        .split_once("<<<CURRENT_OWNER_")
        .unwrap_or_else(|| panic!("no section marker: {body}"));
    let (nonce, _) = rest.split_once(">>>").unwrap();
    assert!(
        nonce.len() == 32 && nonce.bytes().all(|b| b.is_ascii_hexdigit()),
        "{nonce}"
    );
    for fence in ["END_CURRENT_OWNER", "QUOTED_HISTORY", "END_QUOTED_HISTORY"] {
        let marker = format!("<<<{fence}_{nonce}>>>");
        assert!(body.contains(&marker), "{marker} is missing: {body}");
    }
}

/// `written` is owner text quoting the person's id in its `Display` form. It
/// has to reach the endpoint with the account placeholder where the id stood,
/// and the request has to carry exactly the preview.
fn assert_id_placeheld(f: &mut Fixture, plan: &E1DraftPlan, written: &str) {
    let id = f.person.to_string();
    assert!(written.contains(&id), "{written}");
    let preview = &plan.body_preview;
    let expected = written.replace(&id, ACCOUNT_PLACEHOLDER);
    assert!(
        preview.contains(&expected),
        "`{expected}` is not in {preview}"
    );
    assert!(!preview.contains(&id), "{preview}");
    assert_markers_intact(preview);

    let sent = approve(f, plan);
    assert!(!sent.body.contains(&id), "{}", sent.body);
    assert_eq!(&user_content(&sent), preview);
}

#[test]
fn explanation_memory_stays_selectable_as_a_local_reference() {
    let mut f = fixture();
    let saved = save_casual(&mut f);
    let rows = f.session.memories().unwrap().memories;
    let row = rows
        .iter()
        .find(|row| row.memory_id == saved.memory_id.to_string())
        .expect("the explanation is an ordinary memory row");
    assert_eq!(row.memory_type, "preference");
    assert_eq!(row.forget_state, "active");
    assert!(!row.third_party_content_present);

    for request in [
        by_id(saved.memory_id),
        MemoryContextRequest {
            memory_type: Some(MemoryType::Preference),
            ..by_id(saved.memory_id)
        },
        MemoryContextRequest {
            query: Some("语域".into()),
            ..by_id(saved.memory_id)
        },
    ] {
        let view = f.session.prepare_memory_context(request).unwrap();
        assert!(view.context_id.is_some());
        assert_eq!(view.preview.outcome, SelectionOutcome::Context);
        assert!(
            view.preview.excluded.is_empty(),
            "{:?}",
            view.preview.excluded
        );
        let [entry] = view.preview.selected.as_slice() else {
            panic!("expected one selected entry: {:?}", view.preview.selected);
        };
        assert_eq!(entry.memory_id, saved.memory_id);
        assert_eq!(entry.memory_type, MemoryType::Preference);
        assert_eq!(entry.privacy_class, MemoryPrivacyClass::Owner);
        assert_eq!(entry.title, EXPLANATION_TITLE);
        assert!(entry.summary.starts_with(EXPLANATION_HEAD));
    }
    assert_eq!(f.endpoint.request_count(), 0);
}

#[test]
fn unticked_explanation_memory_sends_only_the_local_placeholder() {
    let mut f = fixture();
    let saved = save_casual(&mut f);
    let plan = prepare(&mut f.session, saved.memory_id, &[]);
    assert_eq!(plan.prepared.retained_memory_ids, vec![saved.memory_id]);
    assert!(plan.prepared.endpoint_owner_ids.is_empty());

    let sent = approve(&mut f, &plan.prepared.plan);
    let content = user_content(&sent);
    assert_eq!(content, plan.prepared.body_preview);
    assert!(content.contains(LOCAL_MEMORY_PLACEHOLDER), "{content}");
    assert_no_explanation(&content);
    assert!(!sent.body.contains(PERSON), "{}", sent.body);
}

#[test]
fn ticking_the_explanation_memory_is_refused_and_the_grant_survives() {
    let mut f = fixture();
    let saved = save_casual(&mut f);
    let context = select(&mut f.session, &[saved.memory_id]);
    refuse_ticked(&mut f, &context, &[saved.memory_id]);

    let plan = f
        .session
        .prepare_draft_with_memory(PASTE, &context, &[], false)
        .expect("the same local grant drafts with the explanation unticked");
    assert_eq!(plan.prepared.retained_memory_ids, vec![saved.memory_id]);
    assert!(plan.prepared.endpoint_owner_ids.is_empty());
    let sent = approve(&mut f, &plan.prepared.plan);
    assert_no_explanation(&user_content(&sent));
}

#[test]
fn an_explanation_memory_stays_local_after_an_ordinary_edit() {
    let mut f = fixture();
    let saved = save_casual(&mut f);
    let edited = "我改写了这条说明。";
    f.session
        .edit_memory(
            &saved.memory_id.to_string(),
            &MemoryChange {
                summary: Some(edited.into()),
                ..Default::default()
            },
        )
        .unwrap();
    assert!(f
        .session
        .draft_scoped_reply(PASTE, &f.person.to_string(), Occasion::Personal)
        .unwrap()
        .applied_preference
        .is_none());

    let context = select(&mut f.session, &[saved.memory_id]);
    refuse_ticked(&mut f, &context, &[saved.memory_id]);
    let plan = f
        .session
        .prepare_draft_with_memory(PASTE, &context, &[], false)
        .unwrap();
    let content = user_content(&approve(&mut f, &plan.prepared.plan));
    assert!(!content.contains(edited), "{content}");
}

#[test]
fn an_ordinary_owner_memory_beside_the_explanation_can_still_be_ticked() {
    let mut f = fixture();
    let saved = save_casual(&mut f);
    let written = "下周三之前回复报价。";
    let kept = f
        .session
        .write_memory(&NewMemory {
            memory_type: "commitment".into(),
            title: "报价".into(),
            summary: written.into(),
        })
        .unwrap();
    let kept = Uuid::parse_str(&kept.memory_id).unwrap();
    let context = select(&mut f.session, &[saved.memory_id, kept]);
    refuse_ticked(&mut f, &context, &[kept, saved.memory_id]);

    let plan = f
        .session
        .prepare_draft_with_memory(PASTE, &context, &[kept], false)
        .unwrap();
    assert_eq!(plan.prepared.endpoint_owner_ids, vec![kept]);
    let content = user_content(&approve(&mut f, &plan.prepared.plan));
    assert!(content.contains(written), "{content}");
    assert_no_explanation(&content);
}

#[test]
fn no_internal_identifier_reaches_the_e1_preview_or_request() {
    let mut f = fixture();
    let saved = save_casual(&mut f);
    let content_key = f
        .session
        .memory(&saved.memory_id.to_string())
        .unwrap()
        .content_key_id;
    let plan = prepare(&mut f.session, saved.memory_id, &[]);
    assert!(plan.prepared.endpoint_owner_ids.is_empty());
    let citation = plan.context.selected[0].citation.clone();
    let sent = approve(&mut f, &plan.prepared.plan);
    let wire = serde_json::to_string(&sent).unwrap();

    let ids = [
        ("contact id", f.person),
        ("owner profile id", OWNER_PROFILE_ID),
        ("memory id", saved.memory_id),
        ("preference id", saved.preference_id),
        ("preference revision", saved.revision),
        ("content key id", Uuid::parse_str(&content_key).unwrap()),
        ("title blob id", citation.title_blob_id),
        ("summary blob id", citation.summary_blob_id),
    ];
    let mut leaks = Vec::new();
    for (surface, text) in [
        ("E1 body preview", &plan.prepared.body_preview),
        ("E1 plan body preview", &plan.prepared.plan.body_preview),
        ("recorded request", &wire),
    ] {
        let text = text.to_lowercase();
        for (label, id) in ids {
            for form in [id.hyphenated().to_string(), id.simple().to_string()] {
                if text.contains(&form) {
                    leaks.push(format!("{surface}: {label} {form}"));
                }
            }
        }
    }
    assert!(
        leaks.is_empty(),
        "internal identifiers reached E1:\n{}\nE1 body preview:\n{}",
        leaks.join("\n"),
        plan.prepared.body_preview,
    );
    assert_markers_intact(&plan.prepared.body_preview);
}

#[test]
fn scoped_register_is_applied_neither_to_e1_nor_to_manual_memory_drafts() {
    let mut f = fixture();
    let saved = save_casual(&mut f);
    let scoped = f
        .session
        .draft_scoped_reply(PASTE, &f.person.to_string(), Occasion::Personal)
        .unwrap();
    assert_eq!(
        scoped.applied_preference.map(|applied| applied.memory_id),
        Some(saved.memory_id)
    );
    assert!(scoped.draft.text.starts_with("嗨"), "{}", scoped.draft.text);

    let context = f
        .session
        .prepare_memory_context(by_id(saved.memory_id))
        .unwrap()
        .context_id
        .unwrap()
        .to_string();
    let local = f.session.draft_pasted_with_memory(PASTE, &context).unwrap();
    assert_eq!(local.context.selected[0].memory_id, saved.memory_id);
    assert!(local.draft.text.starts_with("您好"), "{}", local.draft.text);

    let plan = f.session.prepare_draft(PASTE, None).unwrap();
    assert!(
        plan.body_preview.contains("语气：正式"),
        "{}",
        plan.body_preview
    );
    assert!(!plan.body_preview.contains("随意"), "{}", plan.body_preview);
    let sent = approve(&mut f, &plan);
    assert_eq!(user_content(&sent), plan.body_preview);
}

#[test]
fn a_contact_id_in_a_saved_goal_is_placeheld_on_the_insight_path() {
    let (mut f, bundle_id) = imported_fixture();
    let observation = f
        .session
        .link_assistance_observation(LinkAssistanceObservation {
            bundle_id,
            contact_id: f.person,
        })
        .unwrap();
    let written = format!("跟进联系人 {} 的安排，不承诺具体时间。", f.person);
    let goal = f
        .session
        .create_assistance_goal(CreateAssistanceGoal {
            title: "合成沟通目标".into(),
            summary: written.clone(),
            deadline_at: None,
            source_observation: Some(pointer(&observation)),
        })
        .unwrap();
    let AssistanceContextView::Insight {
        insight,
        goal_preview,
        ..
    } = f
        .session
        .prepare_assistance_context(pointer(&goal))
        .unwrap()
    else {
        panic!("a goal tied to an observation selects the insight");
    };
    let goal_preview = goal_preview.expect("the goal has a local preview");
    assert_eq!(goal_preview.selected[0].summary, written);

    let plan = f
        .session
        .prepare_draft_with_insight_and_goal(
            PASTE,
            &insight.context_id.to_string(),
            false,
            false,
            true,
        )
        .unwrap();
    assert!(plan.prepared.includes_goal);
    assert_id_placeheld(&mut f, &plan.prepared.plan, &written);
}

#[test]
fn a_forgotten_contacts_id_in_an_owner_memory_is_placeheld() {
    let mut f = fixture();
    assert_eq!(f.person.to_string(), PERSON);
    // The scoped preference gives the person a content key; without one,
    // forgetting them destroys nothing and leaves no tombstone.
    save_casual(&mut f);
    let written = format!("答应过联系人 {} 下周回电。", f.person);
    let kept = f
        .session
        .write_memory(&NewMemory {
            memory_type: "commitment".into(),
            title: "回电".into(),
            summary: written.clone(),
        })
        .unwrap();
    let kept = Uuid::parse_str(&kept.memory_id).unwrap();
    {
        let shared = f.session.store().unwrap();
        let mut store = shared.lock().unwrap();
        store.execute_forget(ForgetUnit::Contact(f.person)).unwrap();
        let tombstone = store.get_contact(f.person).unwrap();
        assert_eq!(tombstone.forget_state, ForgetState::Forgotten);
    }

    let context = f
        .session
        .prepare_memory_context(by_id(kept))
        .unwrap()
        .context_id
        .expect("the owner's memory outlives the contact")
        .to_string();
    let plan = f
        .session
        .prepare_draft_with_memory(PASTE, &context, &[kept], false)
        .unwrap();
    assert_eq!(plan.prepared.endpoint_owner_ids, vec![kept]);
    assert_id_placeheld(&mut f, &plan.prepared.plan, &written);
}

/// Every contact id is registered as an account and every active third
/// party's label as a name, so a contact called `bead` puts a name inside
/// `PERSON`. The id still reaches the endpoint only as the account
/// placeholder, with no piece of it left beside a name placeholder.
#[test]
fn a_contact_named_inside_the_persons_id_leaves_the_id_whole() {
    let mut f = fixture();
    {
        let shared = f.session.store().unwrap();
        let mut store = shared.lock().unwrap();
        let named = Uuid::now_v7();
        let label = store
            .seal(SealRequest::new(
                Uuid::now_v7(),
                named,
                "display_label_ref",
                SealedSubject::ThirdParty,
                b"bead".to_vec(),
            ))
            .unwrap();
        store
            .put_contact(SoulContact {
                schema_version: SchemaVersion,
                contact_id: named,
                contact_class: ContactClass::ThirdParty,
                display_label_ref: Some(label),
                identifiers: None,
                forget_state: ForgetState::Active,
            })
            .unwrap();
        let known = Redactor::new(known_identifiers(&store).unwrap());
        assert_eq!(known.scrub_identifiers("bead"), NAME_PLACEHOLDER);
    }
    let written = format!("答应过联系人 {} 下周回电。", f.person);
    let kept = f
        .session
        .write_memory(&NewMemory {
            memory_type: "commitment".into(),
            title: "回电".into(),
            summary: written.clone(),
        })
        .unwrap();
    let kept = Uuid::parse_str(&kept.memory_id).unwrap();
    let context = f
        .session
        .prepare_memory_context(by_id(kept))
        .unwrap()
        .context_id
        .expect("an owner memory is selectable")
        .to_string();
    let plan = f
        .session
        .prepare_draft_with_memory(PASTE, &context, &[kept], false)
        .unwrap();
    assert_eq!(plan.prepared.endpoint_owner_ids, vec![kept]);
    assert_id_placeheld(&mut f, &plan.prepared.plan, &written);
    let sent = f.endpoint.requests().pop().unwrap();
    for piece in ["a15ca1ed", "facade0b1e55"] {
        assert!(
            !sent.body.contains(piece),
            "`{piece}` reached E1: {}",
            sent.body
        );
    }
}
