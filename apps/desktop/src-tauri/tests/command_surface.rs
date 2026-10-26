//! The IPC surface, from both ends.
//!
//! `apps/desktop/src/core.ts` is the only place the WebView names a command,
//! and `src/commands.rs` is the only place the shell answers one. Neither can
//! check the other at compile time, so the check is here: the two lists have
//! to be the same list.

use soul_desktop::commands::COMMAND_NAMES;

const COMMANDS_RS: &str = include_str!("../src/commands.rs");
const CORE_TS: &str = include_str!("../../src/core.ts");
const LIB_RS: &str = include_str!("../src/lib.rs");

/// Remove comments and whitespace, but preserve every Rust token. In
/// particular, braces in strings/comments must not truncate a closure body.
fn compact_code(source: &str) -> String {
    let bytes = source.as_bytes();
    let mut result = Vec::new();
    let mut at = 0;
    while at < bytes.len() {
        if bytes[at..].starts_with(b"//") {
            at += 2;
            while at < bytes.len() && bytes[at] != b'\n' {
                at += 1;
            }
        } else if bytes[at..].starts_with(b"/*") {
            at += 2;
            let mut depth = 1;
            while at < bytes.len() && depth != 0 {
                if bytes[at..].starts_with(b"/*") {
                    depth += 1;
                    at += 2;
                } else if bytes[at..].starts_with(b"*/") {
                    depth -= 1;
                    at += 2;
                } else {
                    at += 1;
                }
            }
            assert_eq!(depth, 0, "unterminated Rust comment");
        } else if bytes[at] == b'"' {
            result.push(bytes[at]);
            at += 1;
            while at < bytes.len() {
                let current = bytes[at];
                result.push(current);
                at += 1;
                if current == b'\\' && at < bytes.len() {
                    result.push(bytes[at]);
                    at += 1;
                } else if current == b'"' {
                    break;
                }
            }
        } else {
            if !bytes[at].is_ascii_whitespace() {
                result.push(bytes[at]);
            }
            at += 1;
        }
    }
    String::from_utf8(result).expect("source stays UTF-8")
}

fn matching_close(source: &str, open: usize) -> Option<usize> {
    let bytes = source.as_bytes();
    let closing = match *bytes.get(open)? {
        b'(' => b')',
        b'{' => b'}',
        b'[' => b']',
        _ => return None,
    };
    let mut depth = 1;
    let mut at = open + 1;
    while at < bytes.len() {
        if bytes[at] == b'"' {
            at += 1;
            while at < bytes.len() {
                if bytes[at] == b'\\' {
                    at += 2;
                } else if bytes[at] == b'"' {
                    at += 1;
                    break;
                } else {
                    at += 1;
                }
            }
            continue;
        }
        if bytes[at] == bytes[open] {
            depth += 1;
        }
        if bytes[at] == closing {
            depth -= 1;
            if depth == 0 {
                return Some(at);
            }
        }
        at += 1;
    }
    None
}

fn command_parts(source: &str, name: &str) -> Option<(String, String)> {
    let source = compact_code(source);
    let position = source
        .find(&format!("pubfn{name}("))
        .or_else(|| source.find(&format!("pubasyncfn{name}(")))?;
    let rest = &source[position..];
    let open = rest.find('{')?;
    let close = matching_close(rest, open)?;
    Some((rest[..open].to_owned(), rest[open + 1..close].to_owned()))
}

/// Only a final comma in a known argument list is optional. Tuples, extra
/// arguments, nested statements and closure conditions are never normalized.
fn arguments(source: &str, angle_brackets: bool) -> Option<Vec<&str>> {
    let bytes = source.as_bytes();
    let mut result = Vec::new();
    let mut stack = Vec::new();
    let mut start = 0;
    let mut at = 0;
    while at < bytes.len() {
        match bytes[at] {
            b'"' => {
                at += 1;
                while at < bytes.len() {
                    if bytes[at] == b'\\' {
                        at += 2;
                    } else if bytes[at] == b'"' {
                        break;
                    } else {
                        at += 1;
                    }
                }
            }
            b'(' => stack.push(b')'),
            b'[' => stack.push(b']'),
            b'{' => stack.push(b'}'),
            b'<' if angle_brackets => stack.push(b'>'),
            b')' | b']' | b'}' => {
                if stack.pop() != Some(bytes[at]) {
                    return None;
                }
            }
            b'>' if angle_brackets => {
                if stack.pop() != Some(b'>') {
                    return None;
                }
            }
            b',' if stack.is_empty() => {
                if start == at {
                    return None;
                }
                result.push(&source[start..at]);
                start = at + 1;
            }
            _ => {}
        }
        at += 1;
    }
    if !stack.is_empty() {
        return None;
    }
    if start < source.len() {
        result.push(&source[start..]);
    }
    Some(result)
}

fn call_arguments<'a>(source: &'a str, callee: &str) -> Option<Vec<&'a str>> {
    let rest = source.strip_prefix(callee)?;
    if !rest.starts_with('(') || matching_close(rest, 0)? != rest.len() - 1 {
        return None;
    }
    arguments(&rest[1..rest.len() - 1], false)
}

fn exact_call(source: &str, callee: &str, expected: &[&str]) -> bool {
    call_arguments(source, callee).is_some_and(|actual| actual == expected)
}

fn closure_expression<'a>(source: &'a str, prefix: &str) -> Option<&'a str> {
    let expression = source.strip_prefix(prefix)?;
    if expression.starts_with('{') {
        if matching_close(expression, 0)? != expression.len() - 1 {
            return None;
        }
        Some(&expression[1..expression.len() - 1])
    } else {
        Some(expression)
    }
}

fn has_trusted_ui_caller(signature: &str) -> bool {
    let Some(open) = signature.find('(') else {
        return false;
    };
    let Some(close) = matching_close(signature, open) else {
        return false;
    };
    arguments(&signature[open + 1..close], true).is_some_and(|parameters| {
        parameters
            .iter()
            .filter(|parameter| **parameter == "caller:UiCaller")
            .count()
            == 1
    })
}

enum RuntimeForward {
    Context(&'static str, &'static [&'static str]),
    Direct(&'static str, &'static [&'static str], bool, bool),
    Generate,
}

fn runtime_forward(name: &str) -> Option<RuntimeForward> {
    use RuntimeForward::{Context, Direct, Generate};
    Some(match name {
        "prepare_assistance_context" => Context("prepare_assistance_context", &["request"]),
        "prepare_insight_context" => Context("prepare_insight_context", &["request"]),
        "local_draft_with_insight" => {
            Context("local_draft_with_insight", &["&pasted", "&context_id"])
        }
        "prepare_draft_with_insight" => Context(
            "prepare_draft_with_insight_and_goal_and_intent",
            &[
                "&pasted",
                "&context_id",
                "include_counts",
                "include_original",
                "include_goal.unwrap_or(false)",
                "intent",
            ],
        ),
        "prepare_memory_context" => Context("prepare_memory_context", &["request"]),
        "prepare_task_context" => Context("prepare_task_context", &["request"]),
        "draft_reply_with_memory" => {
            Context("draft_pasted_with_memory", &["&pasted", "&context_id"])
        }
        "prepare_draft_with_memory" => Context(
            "prepare_draft_with_memory_and_intent",
            &[
                "&pasted",
                "&context_id",
                "&owner_ids",
                "include_original",
                "intent",
            ],
        ),
        "draft_reply" => Context("draft_pasted", &["&pasted"]),
        "prepare_draft" => Direct(
            "prepare_draft",
            &[
                "&caller.context(None)",
                "&pasted",
                "include_original",
                "intent",
            ],
            true,
            false,
        ),
        "list_conversations" => Direct("list_conversations", &["&request"], false, false),
        "conversation_timeline" => Direct("conversation_timeline", &["&request"], false, false),
        "select_conversation_segment" => Direct(
            "select_conversation_segment",
            &["&caller.context(None)", "&request"],
            true,
            false,
        ),
        "prepare_conversation_draft" => Direct(
            "prepare_conversation_draft",
            &["&caller.context(None)", "&request"],
            true,
            false,
        ),
        "draft_conversation_reply" => Direct(
            "draft_conversation_reply",
            &["&caller.context(None)", "&request"],
            true,
            false,
        ),
        "discard_draft" => Direct("discard_draft", &["&caller.context(None)"], true, false),
        "library_sources" => Direct("library_sources", &[], false, false),
        "library_items" => Direct("library_items", &["&request"], false, false),
        "library_item" => Direct("library_item", &["&request"], false, false),
        "search_library" => Direct("search_library", &["&request"], false, false),
        "start_draft" => Direct(
            "start_draft",
            &["&caller.context(None)", "&request"],
            true,
            true,
        ),
        "draft_operation" => Direct(
            "draft_operation",
            &["&caller.context(None)", "operation_id"],
            true,
            false,
        ),
        "draft_operation_result" => Direct(
            "draft_operation_result",
            &["&caller.context(None)", "operation_id"],
            true,
            false,
        ),
        "cancel_draft_operation" => Direct(
            "cancel_draft_operation",
            &["&caller.context(None)", "operation_id"],
            true,
            false,
        ),
        "generate_draft" => Generate,
        _ => return None,
    })
}

fn matches_runtime_forward(source: &str, name: &str, rule: &RuntimeForward) -> bool {
    let Some((signature, body)) = command_parts(source, name) else {
        return false;
    };
    match rule {
        RuntimeForward::Context(method, expected) => {
            if !has_trusted_ui_caller(&signature) {
                return false;
            }
            let Some(args) = call_arguments(&body, "session.0.with_draft_session") else {
                return false;
            };
            if args.len() != 2 || args[0] != "&caller.context(None)" {
                return false;
            }
            closure_expression(args[1], "|s|")
                .is_some_and(|expression| exact_call(expression, &format!("s.{method}"), expected))
        }
        RuntimeForward::Direct(method, expected, caller, product_mode) => {
            if *caller && !has_trusted_ui_caller(&signature) {
                return false;
            }
            let expression = if *product_mode {
                let Some(rest) = body.strip_prefix("session.require_product_mode()?;") else {
                    return false;
                };
                rest
            } else {
                body.as_str()
            };
            exact_call(expression, &format!("session.0.{method}"), expected)
        }
        RuntimeForward::Generate => {
            if !has_trusted_ui_caller(&signature) {
                return false;
            }
            let Some(expression) = body.strip_prefix("session.require_product_mode()?;letsession=session.inner().clone();letcontext=caller.context(None);")
                .and_then(|body| body.strip_suffix(".await.map_err(|_|SessionRefusal::from(DraftRefusal::WorkerFailed))?")) else { return false; };
            let Some(args) = call_arguments(expression, "tauri::async_runtime::spawn_blocking")
            else {
                return false;
            };
            args.len() == 1
                && closure_expression(args[0], "move||").is_some_and(|expression| {
                    exact_call(
                        expression,
                        "session.0.generate_draft",
                        &["&context", "&approval"],
                    )
                })
        }
    }
}

#[test]
fn runtime_forwarding_rejects_extra_logic_and_owner_bypasses() {
    let good = "pub fn prepare_memory_context(session: State<'_, SessionState>, caller: UiCaller, request: MemoryContextRequest) -> Result<MemoryContextView, SessionRefusal> { session.0.with_draft_session(&caller.context(None), |s| { s.prepare_memory_context(request,) },) }";
    let rule = runtime_forward("prepare_memory_context").unwrap();
    assert!(matches_runtime_forward(
        good,
        "prepare_memory_context",
        &rule
    ));
    for bad in [
        good.replace(
            "s.prepare_memory_context(request,)",
            "record();s.prepare_memory_context(request,)",
        ),
        good.replace(
            "s.prepare_memory_context(request,)",
            "if allowed {s.prepare_memory_context(request,)}else{panic!()}",
        ),
        good.replace("},)", "},);authorize_e1();"),
        good.replace("&caller.context(None)", "&untrusted_context"),
        good.replace("caller: UiCaller", "other_caller: UiCaller"),
        good.replace(
            "s.prepare_memory_context(request,)",
            "session.held().prepare_memory_context(request)",
        ),
        good.replace("request,)", "(request,),)"),
        good.replace(
            "s.prepare_memory_context(request,)",
            "s.prepare_memory_context(request,extra)",
        ),
    ] {
        assert!(
            !matches_runtime_forward(&bad, "prepare_memory_context", &rule),
            "must reject {bad}"
        );
    }
    let good = "pub async fn generate_draft(session: State<'_,SessionState>, caller: UiCaller, approval: Approval) -> Result<DraftValue,SessionRefusal> { session.require_product_mode()?;let session=session.inner().clone();let context=caller.context(None);tauri::async_runtime::spawn_blocking(move || { session.0.generate_draft(&context,&approval) }).await.map_err(|_|SessionRefusal::from(DraftRefusal::WorkerFailed))? }";
    let rule = runtime_forward("generate_draft").unwrap();
    assert!(matches_runtime_forward(good, "generate_draft", &rule));
    for bad in [
        good.replace("session.0.generate_draft", "session.held().generate_draft"),
        good.replace(
            "{ session.0.generate_draft",
            "{ authorize_e1();session.0.generate_draft",
        ),
        good.replace("session.require_product_mode()?;", ""),
        good.replace("caller: UiCaller", "other_caller: UiCaller"),
    ] {
        assert!(
            !matches_runtime_forward(&bad, "generate_draft", &rule),
            "must reject {bad}"
        );
    }
}

/// Command names as `core.ts` spells them, read out of the `COMMANDS` object.
fn names_the_webview_uses() -> Vec<String> {
    let start = CORE_TS
        .find("export const COMMANDS")
        .expect("core.ts declares COMMANDS");
    let body = &CORE_TS[start..];
    let end = body.find("} as const;").expect("the object is closed");
    body[..end]
        .lines()
        .filter_map(|line| {
            let (_, rest) = line.split_once(": \"")?;
            let (name, _) = rest.split_once('"')?;
            Some(name.to_owned())
        })
        .collect()
}

#[test]
fn both_sides_name_the_same_commands() {
    let mut webview = names_the_webview_uses();
    webview.sort();
    assert!(!webview.is_empty(), "core.ts names no commands at all");

    let mut shell: Vec<String> = COMMAND_NAMES
        .iter()
        .map(|name| (*name).to_owned())
        .collect();
    shell.sort();

    assert_eq!(webview, shell);
}

/// `COMMAND_NAMES` is a list a human maintains, so it has to be checked
/// against the attributes rather than trusted.
#[test]
fn every_named_command_is_actually_a_command() {
    for name in COMMAND_NAMES {
        let declaration = format!("pub fn {name}(");
        let position = COMMANDS_RS
            .find(&declaration)
            .or_else(|| COMMANDS_RS.find(&format!("pub async fn {name}(")))
            .unwrap_or_else(|| panic!("{name} is listed but not defined"));
        let before = &COMMANDS_RS[..position];
        assert!(
            before.trim_end().ends_with("#[tauri::command]"),
            "{name} is defined but not exposed over the IPC",
        );
        assert!(
            LIB_RS.contains(&format!("commands::{name}")),
            "{name} is defined but not registered with the builder",
        );
    }
}

/// The other direction: a command that exists but is not on the list would be
/// callable from the WebView without appearing in either inventory.
#[test]
fn no_command_exists_outside_the_list() {
    let declared: Vec<&str> = COMMANDS_RS
        .match_indices("#[tauri::command]")
        .filter_map(|(at, _)| {
            let rest = &COMMANDS_RS[at..];
            let declaration = rest.lines().find(|line| line.starts_with("pub "))?;
            let prefix = if declaration.starts_with("pub async fn ") {
                "pub async fn "
            } else {
                "pub fn "
            };
            let start = rest.find(prefix)? + prefix.len();
            let end = rest[start..].find('(')? + start;
            Some(rest[start..end].trim())
        })
        .collect();

    for name in &declared {
        assert!(
            COMMAND_NAMES.contains(name),
            "{name} is a command but is not in COMMAND_NAMES",
        );
    }
    assert_eq!(declared.len(), COMMAND_NAMES.len());
}

/// `Session::grant_collect_consent_with_source` exists so AC-09 and AC-10 can
/// be proven on a host with no desktop. It is a way to hand the collector a
/// foreground source of the caller's choosing, and the shipped shell must not
/// have one: a build that could substitute the source could collect from
/// somewhere the user was never told about.
#[test]
fn the_shell_never_hands_the_collector_a_source_of_its_own() {
    for (name, source) in [("commands.rs", COMMANDS_RS), ("lib.rs", LIB_RS)] {
        assert!(
            !source.contains("_with_source"),
            "{name} injects a foreground source; only tests may do that",
        );
        assert!(
            !source.contains("ForegroundSource"),
            "{name} names a foreground source, which is the core's business",
        );
    }
}

/// The address the user types is parsed in one place, and it is not here.
///
/// `soul-policy`'s `Origin::parse` is what the whole egress promise rests on:
/// it decides what counts as the configured endpoint, and the redirect check
/// inside `soul-egress` has to mean the same thing by it. A shell that
/// normalized, defaulted or pre-validated an address before forwarding it would
/// be a second parser, and the two would agree right up until they did not —
/// at which point the origin the user approved and the origin that is contacted
/// would be different strings.
#[test]
fn the_shell_never_reads_an_endpoint_address_itself() {
    for (name, source) in [("commands.rs", COMMANDS_RS), ("lib.rs", LIB_RS)] {
        for parser in ["Origin", "EgressConfig", "NetGuard", "with_user_endpoint"] {
            assert!(
                !source.contains(parser),
                "{name} names {parser}; deciding what an address means is the core's business",
            );
        }
    }
}

/// WP09's brief: the shell forwards, it does not decide. A command body long
/// enough to hold a decision is the signal that something moved into the UI
/// layer that belongs in `soulcore`.
#[test]
fn the_command_layer_stays_thin() {
    for name in COMMAND_NAMES {
        if let Some(rule) = runtime_forward(name) {
            assert!(
                matches_runtime_forward(COMMANDS_RS, name, &rule),
                "{name} must only inject trusted context and perform its exact Runtime delegation"
            );
            continue;
        }
        if matches!(
            *name,
            "prepare_import" | "confirm_import" | "prepare_synthetic_import"
        ) {
            let position = COMMANDS_RS.find(&format!("pub async fn {name}(")).unwrap();
            let body = &COMMANDS_RS[position..];
            let open = body.find('{').unwrap();
            let mut depth = 0;
            let close = body[open..]
                .char_indices()
                .find_map(|(index, c)| {
                    if c == '{' {
                        depth += 1;
                    }
                    if c == '}' {
                        depth -= 1;
                        if depth == 0 {
                            return Some(open + index);
                        }
                    }
                    None
                })
                .unwrap();
            let compact: String = body[open + 1..close]
                .chars()
                .filter(|c| !c.is_whitespace())
                .collect();
            let compact = compact
                .replace("move||{", "move||")
                .replace("}).await", ").await");
            let guard = if *name == "prepare_import" {
                "session.require_product_mode()?;"
            } else {
                ""
            };
            let arguments = if *name == "confirm_import" {
                "&operation_id,&preview_id"
            } else {
                "request"
            };
            assert_eq!(compact, format!("{guard}letruntime=session.runtime();letcontext=caller.context(correlation_id);tauri::async_runtime::spawn_blocking(move||runtime.{name}(&context,{arguments})).await.map_err(|_|SessionRefusal::from(DraftRefusal::WorkerFailed))?"), "{name} must only inject trusted context and forward the owned blocking operation");
            continue;
        }
        if matches!(*name, "prepare_research_save" | "cancel_research_save") {
            let start = COMMANDS_RS.find(&format!("pub async fn {name}(")).unwrap();
            let body = COMMANDS_RS[start..]
                .split("#[tauri::command]")
                .next()
                .unwrap();
            let compact: String = body.chars().filter(|c| !c.is_whitespace()).collect();
            let argument = if *name == "prepare_research_save" {
                "request"
            } else {
                "&request_id"
            };
            assert!(compact.contains(&format!(
                "spawn_blocking(move||session.held().{name}({argument}))"
            )));
            assert_eq!(compact.matches("session.held()").count(), 1);
            for forbidden in [
                "issue_token",
                "authorize_e1",
                "RedactedBody",
                "letmutguard",
                "letguard",
                "std::fs",
            ] {
                assert!(
                    !compact.contains(forbidden),
                    "{name} must only schedule forwarding"
                );
            }
            continue;
        }
        if matches!(
            *name,
            "person_summary"
                | "preview_plan"
                | "prepare_import"
                | "confirm_import"
                | "confirm_research_save"
                | "preview_assistance_local_template"
        ) {
            // Scheduling is the exception. Policy/body construction
            // must still be in core, and no Session guard may cross execute.
            let start = COMMANDS_RS.find(&format!("pub async fn {name}(")).unwrap();
            let body = COMMANDS_RS[start..]
                .split("#[tauri::command]")
                .next()
                .unwrap();
            assert!(body.contains("tauri::async_runtime::spawn_blocking(move ||"));
            let (begin, complete) = if *name == "person_summary" {
                (
                    "begin_person_summary(&contact_id)",
                    "complete_person_summary(completed)",
                )
            } else if *name == "preview_plan" {
                ("begin_file_plan(&path)", "complete_file_plan(completed)")
            } else if *name == "prepare_import" {
                (
                    "begin_import_prepare_request(request)",
                    "complete_import_prepare(completed)",
                )
            } else if *name == "confirm_research_save" {
                (
                    "begin_research_save(&request_id)",
                    "complete_research_save(completed)",
                )
            } else if *name == "preview_assistance_local_template" {
                (
                    "begin_assistance_local_template_preview(request)",
                    "complete_assistance_local_template_preview(completed)",
                )
            } else {
                (
                    "begin_import(&operation_id, &preview_id)",
                    "complete_import(completed)",
                )
            };
            // rustfmt may wrap a long method chain. Normalize only whitespace
            // for these exact scheduling structures, preserving every token.
            let compact = |source: &str| {
                source
                    .chars()
                    .filter(|character| !character.is_whitespace())
                    .collect::<String>()
            };
            let structure = compact(body);
            assert!(structure.contains(&compact(&format!("let work = session.held().{begin}?;"))));
            assert!(structure.contains("letcompleted=work.execute();"));
            assert!(structure.contains(&compact(&format!("session.held().{complete}"))));
            for forbidden in [
                "issue_token",
                "authorize_e1",
                "RedactedBody",
                "let mut guard",
                "let guard",
            ] {
                assert!(
                    !body.contains(forbidden),
                    "{name} scheduling grew policy or a held guard"
                );
            }
            continue;
        }
        let position = COMMANDS_RS
            .find(&format!("pub fn {name}("))
            .expect("the command is defined");
        let body = &COMMANDS_RS[position..];
        let open = body.find('{').expect("a body");
        let close = body[open..].find('}').expect("the body ends") + open;
        let expression = body[open + 1..close]
            .lines()
            .map(str::trim)
            .filter(|line| !line.is_empty() && !line.starts_with("//"))
            .collect::<String>()
            .chars()
            .filter(|character| !character.is_whitespace())
            .collect::<String>();
        let expression = if matches!(
            *name,
            "authorize_directory"
                | "set_user_endpoint"
                | "configure_user_endpoint"
                | "preview_soul_import_v1"
                | "preview_telegram"
                | "commit_soul_import_v1"
                | "commit_telegram"
                | "grant_collect_consent"
        ) {
            expression
                .strip_prefix("session.require_product_mode()?;")
                .expect("restricted commands refuse synthetic mode before forwarding")
        } else {
            expression.as_str()
        };
        let forwarded = if *name == "draft_notices" {
            expression == "DraftNotices::of_this_build()"
        } else if *name == "retry_forget_cleanup" {
            expression == "soulcore::commands::memory::retry_cleanup_for_session(&session.held())"
        } else if let Some(expected) = match *name {
            "session_status" => Some("session.0.legacy_status()"),
            "people_graph" => Some("session.0.legacy_people()"),
            "memory_detail" => Some("session.0.legacy_memory(&memory_id)"),
            "runtime_status" => Some("session.0.status()"),
            "runtime_people" => Some("session.0.people(request)"),
            "runtime_memory" => Some("session.0.memory(request)"),
            "runtime_event_snapshot" => Some("session.0.event_snapshot()"),
            "import_operation" => Some("session.0.import_operation(&operation_id)"),
            "discard_import" => Some("session.0.discard_import(&caller.context(correlation_id),&operation_id)"),
            "scoped_register_status" => Some("session.0.scoped_register_status(&person_id,occasion)"),
            "draft_scoped_reply" => Some("session.0.draft_scoped_reply(&caller.context(correlation_id),&pasted,&person_id,occasion)"),
            "propose_scoped_register" => Some("session.0.propose_scoped_register(&caller.context(correlation_id),&result_id,edit_revision,register)"),
            "confirm_scoped_register" => Some("session.0.confirm_scoped_register(&caller.context(correlation_id),&proposal_id,expected_revision)"),
            "discard_scoped_register_proposal" => Some("session.0.discard_scoped_register_proposal(&caller.context(correlation_id),&proposal_id)"),
            "update_memory" => Some("session.0.edit_memory(&caller.context(correlation_id),&memory_id,&change)"),
            "preview_forget" => Some("session.0.preview_forget(&caller.context(correlation_id),&memory_id)"),
            "forget_memory" => Some("session.0.forget_memory(&caller.context(correlation_id),&confirmation)"),
            _ => None,
        } {
            // rustfmt adds the optional final argument comma when it expands
            // a call. Accept only that outer trailing comma; every other
            // token, including trusted context and arguments, stays exact.
            expression == expected
                || expression.strip_suffix(",)").is_some_and(|prefix| {
                    expected
                        .strip_suffix(')')
                        .is_some_and(|expected_prefix| prefix == expected_prefix)
                })
        } else {
            expression.starts_with("session.held().")
                && expression.ends_with(')')
                && expression.matches("session.held()").count() == 1
        };
        assert!(
            forwarded && !expression.contains([';', '{', '}']),
            "{name} must be one forwarding expression, regardless of rustfmt line breaks",
        );
    }
}
