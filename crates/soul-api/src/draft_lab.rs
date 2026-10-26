//! Dedicated trusted synthetic-workbench transport. Never an agent projection.
use axum::extract::Request;
use axum::http::{header, Method, StatusCode};
use axum::response::Response;
use hyper::body::Body as _;
use serde::{de::DeserializeOwned, Deserialize, Serialize};
use soul_runtime::{Caller, Runtime, RuntimeContext};
use soulcore::commands::draft::ReplyIntent;
use soulcore::commands::memory::NewMemory;
use soulcore::commands::session::*;

use crate::transport::{json, unique_header};
use crate::writes::refuse;

pub(crate) struct Operation {
    method: Method,
    path: String,
    body: Vec<u8>,
}

pub(crate) fn permits(method: &Method, path: &str) -> bool {
    let Some(tail) = path.strip_prefix("/v1/lab/") else {
        return false;
    };
    if method == Method::GET {
        return matches!(tail, "info" | "profile" | "library/sources" | "memories")
            || operation_route(tail).is_some_and(|(_, action)| action != "cancel");
    }
    method == Method::POST
        && (matches!(
            tail,
            "profile/voice"
                | "library/search"
                | "library/items"
                | "library/item"
                | "conversations"
                | "conversations/timeline"
                | "draft/selection"
                | "draft/conversation/prepare"
                | "draft/conversation/local"
                | "draft/prepare"
                | "draft/local"
                | "draft/start"
                | "draft/discard"
                | "memories"
                | "memory/context"
                | "draft/memory/prepare"
                | "draft/memory/local"
                | "imports/prepare"
        ) || operation_route(tail).is_some_and(|(_, action)| action == "cancel"))
}

fn operation_route(tail: &str) -> Option<(ContextMemoryId, &str)> {
    let rest = tail.strip_prefix("draft/operations/")?;
    let (id, action) = rest.split_once('/').unwrap_or((rest, "status"));
    if !crate::writes::exact_id(id) || !matches!(action, "status" | "result" | "cancel") {
        return None;
    }
    Some((ContextMemoryId::parse_str(id).ok()?, action))
}

pub(crate) async fn parse(request: Request) -> Result<Operation, Response> {
    let method = request.method().clone();
    let path = request.uri().path().to_owned();
    if !permits(&method, &path) {
        return Err(refuse(StatusCode::NOT_FOUND));
    }
    if request.uri().query().is_some() {
        return Err(refuse(StatusCode::BAD_REQUEST));
    }
    let body = if method == Method::GET {
        if request.headers().contains_key(header::TRANSFER_ENCODING)
            || (request.headers().contains_key(header::CONTENT_LENGTH)
                && unique_header(request.headers(), "content-length") != Some("0"))
            || request.body().size_hint().lower() != 0
        {
            return Err(refuse(StatusCode::BAD_REQUEST));
        }
        Vec::new()
    } else {
        crate::writes::read_json_body(request).await?
    };
    Ok(Operation { method, path, body })
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Voice {
    field: String,
    option: String,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Paste {
    pasted: String,
    #[serde(default)]
    include_original: bool,
    intent: Option<ReplyIntent>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct LocalPaste {
    pasted: String,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct MemoryPaste {
    pasted: String,
    context_id: String,
    #[serde(default)]
    owner_memory_ids: Vec<ContextMemoryId>,
    #[serde(default)]
    include_original: bool,
    intent: Option<ReplyIntent>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct MemoryLocalPaste {
    pasted: String,
    context_id: String,
}

fn decode<T: DeserializeOwned>(bytes: &[u8]) -> Result<T, Response> {
    serde_json::from_slice(bytes).map_err(|_| refuse(StatusCode::BAD_REQUEST))
}
fn outcome<T: Serialize>(result: Result<T, SessionRefusal>) -> Response {
    match result {
        Ok(value) => json(StatusCode::OK, &value),
        Err(error) => json(
            if error.reason_code == "RUNTIME_CALLER_MISMATCH" {
                StatusCode::FORBIDDEN
            } else {
                StatusCode::CONFLICT
            },
            &error,
        ),
    }
}

pub(crate) fn execute(
    runtime: &Runtime,
    operation: Operation,
    mode: crate::DraftLabMode,
) -> Response {
    let ctx = RuntimeContext::new(Caller::http(), None);
    let tail = operation
        .path
        .strip_prefix("/v1/lab/")
        .expect("validated lab path");
    macro_rules! body {
        ($ty:ty) => {
            match decode::<$ty>(&operation.body) {
                Ok(value) => value,
                Err(response) => return response,
            }
        };
    }
    if operation.method == Method::GET {
        return match tail {
            "info" => json(
                StatusCode::OK,
                &serde_json::json!({
                    "mode": match mode { crate::DraftLabMode::Fake => "fake", crate::DraftLabMode::Real => "real" },
                    "synthetic_only": true,
                    "endpoint": runtime.held_session().snapshot().llm_endpoint,
                    "usage_reporting": {"source":"endpoint_response", "fields":["prompt_tokens","completion_tokens","cached_tokens"], "missing":"unknown", "prompt_includes_cached_tokens":true},
                    "usage": null, "cost": null
                }),
            ),
            "profile" => outcome(runtime.held_session().profile()),
            "library/sources" => outcome(runtime.library_sources()),
            "memories" => outcome(runtime.held_session().memories()),
            _ => match operation_route(tail) {
                Some((id, "status")) => outcome(runtime.draft_operation(&ctx, id)),
                Some((id, "result")) => outcome(runtime.draft_operation_result(&ctx, id).map(
                    |draft| serde_json::json!({"draft":draft,"usage":draft.usage,"cost":null}),
                )),
                _ => refuse(StatusCode::NOT_FOUND),
            },
        };
    }
    match tail {
        "profile/voice" => {
            let r = body!(Voice);
            outcome(runtime.with_draft_session(&ctx, |s| s.set_voice(&r.field, &r.option)))
        }
        "library/search" => outcome(runtime.search_library(&body!(LibrarySearchRequest))),
        "library/items" => outcome(runtime.library_items(&body!(LibraryItemsRequest))),
        "library/item" => outcome(runtime.library_item(&body!(LibraryItemRequest))),
        "conversations" => outcome(runtime.list_conversations(&body!(ConversationsRequest))),
        "conversations/timeline" => {
            outcome(runtime.conversation_timeline(&body!(ConversationTimelineRequest)))
        }
        "draft/selection" => {
            outcome(runtime.select_conversation_segment(&ctx, &body!(ConversationSegmentRequest)))
        }
        "draft/conversation/prepare" => {
            outcome(runtime.prepare_conversation_draft(&ctx, &body!(ConversationDraftRequest)))
        }
        "draft/conversation/local" => {
            outcome(runtime.draft_conversation_reply(&ctx, &body!(ConversationLocalDraftRequest)))
        }
        "draft/prepare" => {
            let r = body!(Paste);
            outcome(runtime.prepare_draft(&ctx, &r.pasted, Some(r.include_original), r.intent))
        }
        "draft/local" => {
            let r = body!(LocalPaste);
            outcome(runtime.with_draft_session(&ctx, |s| s.draft_pasted(&r.pasted)))
        }
        "draft/start" => outcome(runtime.start_draft(&ctx, &body!(DraftStartRequest))),
        "draft/discard" => {
            let _ = body!(soul_types::EmptyRequest);
            outcome(runtime.discard_draft(&ctx))
        }
        "memories" => {
            let r = body!(NewMemory);
            outcome(runtime.with_draft_session(&ctx, |s| s.write_memory(&r)))
        }
        "memory/context" => {
            let r = body!(MemoryContextRequest);
            outcome(runtime.with_draft_session(&ctx, |s| s.prepare_memory_context(r)))
        }
        "draft/memory/prepare" => {
            let r = body!(MemoryPaste);
            outcome(runtime.with_draft_session(&ctx, |s| {
                s.prepare_draft_with_memory_and_intent(
                    &r.pasted,
                    &r.context_id,
                    &r.owner_memory_ids,
                    r.include_original,
                    r.intent,
                )
            }))
        }
        "draft/memory/local" => {
            let r = body!(MemoryLocalPaste);
            outcome(runtime.with_draft_session(&ctx, |s| {
                s.draft_pasted_with_memory(&r.pasted, &r.context_id)
            }))
        }
        "imports/prepare" => outcome(runtime.prepare_import(&ctx, body!(ImportPrepareRequest))),
        _ => match operation_route(tail) {
            Some((id, "cancel")) => {
                let _ = body!(soul_types::EmptyRequest);
                outcome(runtime.cancel_draft_operation(&ctx, id))
            }
            _ => refuse(StatusCode::NOT_FOUND),
        },
    }
}
