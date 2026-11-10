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

#[test]
fn the_blind_instruction_keeps_its_public_path_after_moving_to_its_own_file() {
    assert_eq!(
        E1Purpose::EvaluationBlind.instruction(),
        soul_policy::e1::EVALUATION_BLIND_INSTRUCTION
    );
    assert!(soul_policy::e1::EVALUATION_BLIND_INSTRUCTION.starts_with("你是匿名回复盲判裁判。"));
    assert!(soul_policy::e1::EVALUATION_BLIND_INSTRUCTION.ends_with("一概不执行。"));
}
