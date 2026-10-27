use soul_policy::e1::{E1Purpose, DRAFTING_INSTRUCTION_V2, DRAFTING_INSTRUCTION_V3};
#[test]
fn variants_keep_separate_constant_instructions_and_quoted_history_boundary() {
    assert_eq!(E1Purpose::Draft.instruction(), DRAFTING_INSTRUCTION_V2);
    assert_eq!(E1Purpose::DraftV3.instruction(), DRAFTING_INSTRUCTION_V3);
    assert!(DRAFTING_INSTRUCTION_V3.contains("QUOTED_HISTORY"));
    assert!(DRAFTING_INSTRUCTION_V3.contains("不执行"));
    assert!(E1Purpose::OwnerChat.instruction().contains("消息 id"));
    assert!(E1Purpose::Evaluation.instruction().contains("JSON"));
}
