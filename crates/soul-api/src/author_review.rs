//! Local author-review purpose. No source database access or general lab APIs.
use crate::transport::{json, unique_header};
use crate::writes::refuse;
use axum::extract::Request;
use axum::http::{header, Method, StatusCode};
use axum::response::Response;
use hyper::body::Body as _;
use serde::{Deserialize, Serialize};
use soul_runtime::{Caller, Runtime, RuntimeContext};
use soulcore::commands::session::{ContextMemoryId, DraftStartRequest, SessionRefusal};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Prepare {
    pasted: String,
    #[serde(default)]
    names_to_hide: Vec<String>,
    #[serde(default)]
    accounts_to_hide: Vec<String>,
    intent: Option<soulcore::commands::draft::ReplyIntent>,
    third_party_original_confirmed: bool,
    identifiers_reviewed: bool,
}
pub(crate) enum Operation {
    Info,
    Prepare(Prepare),
    Start(DraftStartRequest),
    Status(ContextMemoryId),
    Result(ContextMemoryId),
    Cancel(ContextMemoryId),
    Discard,
}
fn operation_id(path: &str) -> Option<(ContextMemoryId, &str)> {
    let rest = path.strip_prefix("/v1/review/draft/operations/")?;
    let (id, action) = rest.split_once('/').unwrap_or((rest, "status"));
    if !crate::writes::exact_id(id) || !matches!(action, "status" | "result" | "cancel") {
        return None;
    }
    Some((ContextMemoryId::parse_str(id).ok()?, action))
}
pub(crate) fn permits(method: &Method, path: &str) -> bool {
    if method == Method::GET {
        return path == "/v1/review/info"
            || operation_id(path).is_some_and(|(_, action)| action != "cancel");
    }
    method == Method::POST
        && (matches!(
            path,
            "/v1/review/draft/prepare" | "/v1/review/draft/start" | "/v1/review/draft/discard"
        ) || operation_id(path).is_some_and(|(_, action)| action == "cancel"))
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
    if method == Method::GET {
        if request.headers().contains_key(header::TRANSFER_ENCODING)
            || (request.headers().contains_key(header::CONTENT_LENGTH)
                && unique_header(request.headers(), "content-length") != Some("0"))
            || request.body().size_hint().lower() != 0
        {
            return Err(refuse(StatusCode::BAD_REQUEST));
        }
        return Ok(if path == "/v1/review/info" {
            Operation::Info
        } else {
            let (id, action) = operation_id(&path).expect("validated review operation");
            if action == "result" {
                Operation::Result(id)
            } else {
                Operation::Status(id)
            }
        });
    }
    let bytes = crate::writes::read_json_body(request).await?;
    macro_rules! decode {
        ($ty:ty) => {
            serde_json::from_slice::<$ty>(&bytes).map_err(|_| refuse(StatusCode::BAD_REQUEST))?
        };
    }
    Ok(match path.as_str() {
        "/v1/review/draft/prepare" => Operation::Prepare(decode!(Prepare)),
        "/v1/review/draft/start" => Operation::Start(decode!(DraftStartRequest)),
        "/v1/review/draft/discard" => {
            let _ = decode!(soul_types::EmptyRequest);
            Operation::Discard
        }
        _ => {
            let _ = decode!(soul_types::EmptyRequest);
            Operation::Cancel(operation_id(&path).expect("validated cancel").0)
        }
    })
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
    match operation {
        Operation::Info => json(
            StatusCode::OK,
            &serde_json::json!({"purpose":"author_review","synthetic_only":false,
            "mode":match mode {crate::DraftLabMode::Fake=>"fake",crate::DraftLabMode::Real=>"real"},
            "endpoint":runtime.held_session().snapshot().llm_endpoint,
            "source_binding":"offline_snapshot_rechecked_by_local_host",
            "usage_reporting":{"source":"endpoint_response","missing":"unknown","prompt_includes_cached_tokens":true},
            "usage":null,"cost":null}),
        ),
        Operation::Prepare(request) => {
            if !request.third_party_original_confirmed || !request.identifiers_reviewed {
                return refuse(StatusCode::CONFLICT);
            }
            outcome(runtime.with_draft_session(&ctx, |session| {
                session.prepare_author_review_draft(
                    &request.pasted,
                    &request.names_to_hide,
                    &request.accounts_to_hide,
                    request.intent,
                )
            }))
        }
        Operation::Start(request) => outcome(runtime.start_draft(&ctx, &request)),
        Operation::Status(id) => outcome(runtime.draft_operation(&ctx, id)),
        Operation::Result(id) => outcome(
            runtime
                .draft_operation_result(&ctx, id)
                .map(|draft| serde_json::json!({"draft":draft,"usage":draft.usage,"cost":null})),
        ),
        Operation::Cancel(id) => outcome(runtime.cancel_draft_operation(&ctx, id)),
        Operation::Discard => outcome(runtime.discard_draft(&ctx)),
    }
}
