//! The research preview crosses as counts.
use super::*;

/// ------------------------------------------------------------ research ---
///
/// AC-20 over the real handler. `soulcore`'s `session_screens.rs` proves the
/// preview writes no file; what only this side can show is that the command
/// is registered and that the JSON the 研究 page receives has no third-party
/// row on it — asked of a store with an export already in it, which is when
/// there is something to exclude rather than nothing to find.
#[test]
fn the_research_preview_crosses_the_ipc_as_counts_and_no_third_party_row() {
    let text = fixture("import/soul-import-v1/three_partners.jsonl");
    let shell = Shell::on(scratch());

    let receipt = shell
        .import("soul-import-v1", &text)
        .expect("the synthetic source commits");
    assert_eq!(
        receipt["events_written"],
        json!(16),
        "the store has to hold third-party rows for this test to mean anything",
    );

    // Imported chat is research_export:deny (session_research.rs). The rows
    // AC-20 shows are trait axes from the questionnaire — answer one so the
    // preview is not an empty exclusion of everybody else's messages alone.
    let intake = shell
        .invoke(
            "answer_questionnaire",
            json!({
                "answers": [
                    { "question_id": "q.axis.curiosity", "given": "leans_high" },
                    { "question_id": "q.voice.register", "given": "formal" },
                    { "question_id": "q.boundary.topics", "given": "工作以外的话题" },
                ]
            }),
        )
        .unwrap_or_else(|refusal| {
            panic!("answer_questionnaire must succeed for AC-20 owner trait rows; got {refusal}")
        });
    assert_eq!(intake["answered"], json!(3));

    let before: Vec<PathBuf> = std::fs::read_dir(&shell.directory)
        .expect("read the data directory")
        .map(|entry| entry.expect("an entry").path())
        .collect();

    let research = shell
        .invoke("research_preview", json!({}))
        .expect("a preview");
    assert_eq!(research["written_to_disk"], json!(false));
    assert_eq!(research["third_party_rows"], json!(0));
    assert_eq!(research["export_kind"], json!("research_preview"));
    assert_eq!(research["third_party_body"], json!("excluded"));

    assert!(
        research["third_party_rows_excluded"]
            .as_u64()
            .unwrap_or_default()
            > 0,
        "nothing was excluded, so the zero above is an empty query rather than \
         a query that left somebody out: {research}",
    );
    assert!(
        research["rows"].as_array().is_some_and(|rows| {
            !rows.is_empty()
                && rows
                    .iter()
                    .any(|row| row.get("self_trait_axis").map_or(false, |v| !v.is_null()))
        }),
        "the research page needs an owner trait-axis row after the questionnaire; \
         import-only is deny and must not fill the preview: {research}",
    );
    assert!(
        research["candidate_rows_total"]
            .as_u64()
            .unwrap_or_default()
            > 0,
        "the query produced no candidates at all: {research}",
    );

    let after: Vec<PathBuf> = std::fs::read_dir(&shell.directory)
        .expect("read the data directory")
        .map(|entry| entry.expect("an entry").path())
        .collect();
    assert_eq!(before, after, "a preview-only export left a file behind");

    let chain = shell
        .invoke("audit_chain", json!({}))
        .expect("the chain reads back");
    assert_eq!(chain["verified"], json!(true), "unexpected: {chain}");

    // Sixteen messages went into that store, and not one of them may come
    // back out — on the preview the 研究 page draws or on the chain beside it.
    let answered = format!("{research}{chain}");
    for line in text.lines().filter(|line| line.contains("\"text\"")) {
        let said = line
            .rsplit_once("\"text\":\"")
            .and_then(|(_, rest)| rest.split_once('"'))
            .map(|(said, _)| said)
            .expect("every message line carries a body");
        assert!(
            !answered.contains(said),
            "the research preview answered with something the export said: {said}",
        );
    }

    let _ = std::fs::remove_dir_all(&shell.directory);
}
