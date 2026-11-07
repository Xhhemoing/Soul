//! Memory writes, reads, edits and forgetting.
use super::*;

/// -------------------------------------------------------------- memory ---
///
/// What one memory says. Written here so the leakage checks below have
/// something specific to look for on every answer the 记忆 page receives.
const MEMORY_TITLE: &str = "搬家那天";
const MEMORY_SUMMARY: &str = "下午三点交的钥匙。";
const MEMORY_RETITLED: &str = "交钥匙那天";

/// WP04 over the real handler, both halves: the four writes the 记忆 page
/// makes, and the forget that ends them.
///
/// `soulcore`'s `session_screens.rs` proves the forget refuses a preview
/// nobody read and that the key destruction is real. What only this side can
/// show is that all six commands are registered, that `memoryId` survives
/// Tauri's conversion into `memory_id`, and that the JSON crossing back is a
/// digest until somebody opens one — a list that carried the prose would put
/// every memory on a screen the user only asked for an index of.
#[test]
fn a_memory_is_written_read_edited_and_forgotten_over_the_ipc() {
    let shell = Shell::on(scratch());

    let written = shell
        .invoke(
            "create_memory",
            json!({
                "memory": {
                    "memory_type": "episodic",
                    "title": MEMORY_TITLE,
                    "summary": MEMORY_SUMMARY,
                }
            }),
        )
        .expect("the synthetic memory is written");
    let memory_id = written["memory_id"]
        .as_str()
        .expect("a memory id")
        .to_owned();
    assert_eq!(written["title"], json!(MEMORY_TITLE));
    assert_eq!(written["memory_type"], json!("episodic"));

    let listed = shell.invoke("memory_list", json!({})).expect("the list");
    assert_eq!(listed["memories"].as_array().map(Vec::len), Some(1));
    assert_eq!(listed["memories"][0]["forget_state"], json!("active"));
    let rendered = listed.to_string();
    for prose in [MEMORY_TITLE, MEMORY_SUMMARY] {
        assert!(
            !rendered.contains(prose),
            "the list carries `{prose}`, and a list is character counts: {listed}",
        );
    }

    let detail = shell
        .invoke("memory_detail", json!({ "memoryId": memory_id }))
        .expect("the user asked for this one");
    assert_eq!(detail["title"], json!(MEMORY_TITLE));
    assert_eq!(detail["summary"], json!(MEMORY_SUMMARY));

    let edited = shell
        .invoke(
            "update_memory",
            json!({ "memoryId": memory_id, "change": { "title": MEMORY_RETITLED } }),
        )
        .expect("an edit");
    assert_eq!(edited["title"], json!(MEMORY_RETITLED));
    assert_eq!(
        edited["summary"],
        json!(MEMORY_SUMMARY),
        "an absent field is left as it is, and this one was rewritten: {edited}",
    );
    assert_eq!(
        edited["content_key_id"], written["content_key_id"],
        "an edit reseals under the same key, so the memory stays one forget unit",
    );

    let preview = shell
        .invoke("preview_forget", json!({ "memoryId": memory_id }))
        .expect("the price");
    assert_eq!(preview["destroys_anything"], json!(false));
    assert_eq!(preview["memory_id"], json!(memory_id));
    assert_eq!(preview["content_key_count"], json!(1));

    // A confirmation that does not echo the preview the user was shown
    // destroys nothing, and the memory still opens afterwards.
    let refusal = shell
        .invoke(
            "forget_memory",
            json!({
                "confirmation": {
                    "preview_id": "0192f000-0000-7000-8000-0000000000f1",
                    "memory_id": memory_id,
                }
            }),
        )
        .expect_err("that is not the preview on screen");
    assert_eq!(refusal["reason_code"], json!("PLAN_HASH_MISMATCH"));
    assert!(
        shell
            .invoke("memory_detail", json!({ "memoryId": memory_id }))
            .is_ok(),
        "a refused forget destroyed something",
    );

    // The refusal spent the held preview, so the user reads the price again
    // before the one that runs.
    let preview = shell
        .invoke("preview_forget", json!({ "memoryId": memory_id }))
        .expect("the price again");
    let receipt = shell
        .invoke(
            "forget_memory",
            json!({
                "confirmation": {
                    "preview_id": preview["preview_id"],
                    "memory_id": memory_id,
                }
            }),
        )
        .expect("the user read it and said yes");
    assert_eq!(receipt["content_keys_destroyed"], json!(1));
    assert_eq!(
        receipt["matched_preview"],
        json!(true),
        "the receipt charged something other than what the preview quoted: {receipt}",
    );

    assert!(
        shell
            .invoke("memory_detail", json!({ "memoryId": memory_id }))
            .is_err(),
        "the content key is gone and the prose came back anyway",
    );
    let listed = shell.invoke("memory_list", json!({})).expect("the list");
    assert_eq!(
        listed["memories"][0]["forget_state"],
        json!("forgotten"),
        "the row stays as a tombstone: {listed}",
    );

    // AC-15 is key destruction rather than a flag on a row, so the launch
    // after it cannot open the memory either.
    let next_launch = shell.restart();
    assert!(
        next_launch
            .invoke("memory_detail", json!({ "memoryId": memory_id }))
            .is_err(),
        "a restart decrypted a memory whose content key was destroyed",
    );

    // AC-23 for all of it: the chain heard about the writes and the forget,
    // and none of it says what the memory was about.
    let chain = next_launch
        .invoke("audit_chain", json!({}))
        .expect("the chain reads back");
    assert_eq!(chain["verified"], json!(true), "unexpected: {chain}");
    let played = chain.to_string();
    for prose in [MEMORY_TITLE, MEMORY_SUMMARY, MEMORY_RETITLED] {
        assert!(
            !played.contains(prose),
            "the chain carried `{prose}` across the IPC: {chain}",
        );
    }

    let _ = std::fs::remove_dir_all(&next_launch.directory);
}

/// What three memories say. AC-14's Given is a store with several in it, so
/// the leakage checks below have three titles and three summaries to look for
/// on the JSON the 记忆 page receives.
const THREE_MEMORIES: [(&str, &str, &str); 3] = [
    ("episodic", "搬家那天", "下午三点交的钥匙。"),
    ("commitment", "周五之前回信", "答应过对方周五之前给个说法。"),
    (
        "preference",
        "早上不接电话",
        "十点以前只看文字消息，电话都不接。",
    ),
];

/// What the first of them is edited to.
const THREE_RETITLED: &str = "交钥匙那天";
const THREE_RESUMMARIZED: &str = "钥匙是下午三点交的，房东没上来。";

/// AC-14 over the real handler, with the Given the matrix actually names.
///
/// `a_memory_is_written_read_edited_and_forgotten_over_the_ipc` above carries
/// one memory the whole way, which cannot show whether the WebView is handed
/// back the memory it asked for. Three can: the list has to be three rows, a
/// `memory_detail` on each id has to answer with that memory's prose rather
/// than the last one written, and an `update_memory` naming one has to leave
/// the other two alone. The list stays counts across all three, and the chain
/// after all of it carries none of the six sentences.
#[test]
fn three_memories_cross_the_ipc_as_themselves_and_the_chain_holds_none_of_them() {
    let shell = Shell::on(scratch());

    let mut written: Vec<Value> = Vec::new();
    for (memory_type, title, summary) in THREE_MEMORIES {
        let created = shell
            .invoke(
                "create_memory",
                json!({
                    "memory": {
                        "memory_type": memory_type,
                        "title": title,
                        "summary": summary,
                    }
                }),
            )
            .expect("each synthetic memory is written");
        assert_eq!(created["memory_type"], json!(memory_type));
        assert_eq!(created["title"], json!(title));
        assert_eq!(created["summary"], json!(summary));
        written.push(created);
    }

    let listed = shell.invoke("memory_list", json!({})).expect("the list");
    assert_eq!(listed["memories"].as_array().map(Vec::len), Some(3));
    for created in &written {
        let row = listed["memories"]
            .as_array()
            .expect("rows")
            .iter()
            .find(|row| row["memory_id"] == created["memory_id"])
            .unwrap_or_else(|| panic!("a memory is missing from the list: {listed}"));
        assert_eq!(row["forget_state"], json!("active"));
        assert_eq!(row["memory_type"], created["memory_type"]);
    }
    let rendered = listed.to_string();
    for (_, title, summary) in THREE_MEMORIES {
        for prose in [title, summary] {
            assert!(
                !rendered.contains(prose),
                "the list carries `{prose}`, and a list is character counts: {listed}",
            );
        }
    }

    // The prose the user asked to open is the prose that memory was written
    // with, one id at a time.
    for ((_, title, summary), created) in THREE_MEMORIES.iter().zip(&written) {
        let detail = shell
            .invoke("memory_detail", json!({ "memoryId": created["memory_id"] }))
            .expect("the user asked for this one");
        assert_eq!(detail, *created, "`{title}` did not read back as itself");
        assert_eq!(detail["title"], json!(title));
        assert_eq!(detail["summary"], json!(summary));
    }

    // An edit names one memory and reaches only that one.
    let edited = shell
        .invoke(
            "update_memory",
            json!({
                "memoryId": written[0]["memory_id"],
                "change": { "title": THREE_RETITLED, "summary": THREE_RESUMMARIZED },
            }),
        )
        .expect("an edit");
    assert_eq!(edited["title"], json!(THREE_RETITLED));
    assert_eq!(edited["summary"], json!(THREE_RESUMMARIZED));
    assert_eq!(
        edited["content_key_id"], written[0]["content_key_id"],
        "an edit reseals under the same key, so the memory stays one forget unit",
    );
    for created in written.iter().skip(1) {
        let detail = shell
            .invoke("memory_detail", json!({ "memoryId": created["memory_id"] }))
            .expect("still readable");
        assert_eq!(detail, *created, "editing one memory changed another");
    }
    let listed = shell.invoke("memory_list", json!({})).expect("the list");
    assert_eq!(
        listed["memories"].as_array().map(Vec::len),
        Some(3),
        "an edit is not a fourth memory: {listed}",
    );

    // AC-23 for all three: verified, and none of what they said crossed.
    let chain = shell
        .invoke("audit_chain", json!({}))
        .expect("the chain reads back");
    assert_eq!(chain["verified"], json!(true), "unexpected: {chain}");
    let played = chain.to_string();
    for (_, title, summary) in THREE_MEMORIES {
        for prose in [title, summary] {
            assert!(
                !played.contains(prose),
                "the chain carried `{prose}` across the IPC: {chain}",
            );
        }
    }
    for prose in [THREE_RETITLED, THREE_RESUMMARIZED] {
        assert!(
            !played.contains(prose),
            "the chain carried `{prose}` across the IPC: {chain}",
        );
    }

    let _ = std::fs::remove_dir_all(&shell.directory);
}

/// `memoryId` is what `core.ts` sends, for the three commands that name one.
#[test]
fn the_memory_arguments_are_required_and_spelled_the_way_the_webview_spells_them() {
    for command in ["memory_detail", "preview_forget"] {
        assert!(
            invoke(command, json!({})).is_err(),
            "{command} resolved a memory from a missing argument, which would hide a renamed one",
        );
    }
    for (command, body) in [
        ("update_memory", json!({ "change": { "title": "一句话" } })),
        ("create_memory", json!({})),
        ("forget_memory", json!({})),
    ] {
        assert!(
            invoke(command, body.clone()).is_err(),
            "{command} wrote from a missing argument: {body}",
        );
    }

    // A well-formed identifier for a memory that is not in the store: the
    // command has to answer, and the answer has to be a refusal with a code.
    let refusal = invoke(
        "memory_detail",
        json!({ "memoryId": "0192f000-0000-7000-8000-000000000003" }),
    )
    .expect_err("nothing is in an empty store");
    assert!(refusal["reason_code"].is_string(), "unexpected: {refusal}");
}
