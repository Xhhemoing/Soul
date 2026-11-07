//! AC-02 and AC-22 over the real IPC.
//!
//! `soulcore` tests the decisions and vitest tests the screen; between them
//! sits the part neither can see — command registration, the camelCase to
//! snake_case argument conversion Tauri does, and the JSON the WebView
//! actually receives. Tauri's mock runtime has no window and no WebView, so
//! this runs on a CI host with no display while still going through
//! `invoke_handler`.
//!
//! The registration under test is `soul_desktop::configure`, which is the same
//! function the shipped binary calls. A second list here would test itself.

use std::path::PathBuf;
use std::sync::atomic::{AtomicU32, Ordering};

use serde_json::{json, Value};
use soul_testkit::mock_llm::MockLlm;
use soulcore::commands::draft::BODY_SLOT;
use soulcore::commands::session::{CreateAssistanceGoal, Session, SetAssistanceLocalPreparation};
use tauri::test::{get_ipc_response, mock_builder, INVOKE_KEY};
use tauri::webview::InvokeRequest;
use tauri::{Manager, WebviewWindowBuilder};

#[path = "ipc_roundtrip/assistance_commands.rs"]
mod assistance_commands;
#[path = "ipc_roundtrip/assistance_forget_flow.rs"]
mod assistance_forget_flow;
#[path = "ipc_roundtrip/collection_profile.rs"]
mod collection_profile;
#[path = "ipc_roundtrip/communication_goal.rs"]
mod communication_goal;
#[path = "ipc_roundtrip/conversation_segment.rs"]
mod conversation_segment;
#[path = "ipc_roundtrip/draft_approval.rs"]
mod draft_approval;
#[path = "ipc_roundtrip/endpoint_configuration.rs"]
mod endpoint_configuration;
#[path = "ipc_roundtrip/endpoint_confirmation.rs"]
mod endpoint_confirmation;
#[path = "ipc_roundtrip/endpoint_generation.rs"]
mod endpoint_generation;
#[path = "ipc_roundtrip/file_scan.rs"]
mod file_scan;
#[path = "ipc_roundtrip/hostile_input.rs"]
mod hostile_input;
#[path = "ipc_roundtrip/insight_context.rs"]
mod insight_context;
#[path = "ipc_roundtrip/library_workbench.rs"]
mod library_workbench;
#[path = "ipc_roundtrip/memory.rs"]
mod memory;
#[path = "ipc_roundtrip/people.rs"]
mod people;
#[path = "ipc_roundtrip/reply_intent.rs"]
mod reply_intent;
#[path = "ipc_roundtrip/research_preview.rs"]
mod research_preview;
#[cfg(windows)]
#[path = "ipc_roundtrip/research_retention.rs"]
mod research_retention;
#[path = "ipc_roundtrip/runtime_reads.rs"]
mod runtime_reads;
#[path = "ipc_roundtrip/scoped_register.rs"]
mod scoped_register;
#[path = "ipc_roundtrip/shell_surface.rs"]
mod shell_surface;
#[path = "ipc_roundtrip/task_context.rs"]
mod task_context;

/// A directory no installation uses.
///
/// `Session::open` writes a configuration file and opens a database, so a test
/// that used the real data directory would be editing whatever is on the
/// machine running it. Every scratch directory here is its own, which is also
/// what lets a test say "restart" by opening a second session on the same one.
fn scratch() -> PathBuf {
    static NEXT: AtomicU32 = AtomicU32::new(0);
    let nth = NEXT.fetch_add(1, Ordering::Relaxed);
    let path = std::env::temp_dir().join(format!("soul-ipc-{}-{nth}", std::process::id(),));
    let _ = std::fs::remove_dir_all(&path);
    path
}

/// Call a command the way the WebView would, and return what it answered.
///
/// The context is the real one — `generate_context!` reads `tauri.conf.json`
/// and `capabilities/`, so the access-control list under test is the one that
/// ships. A synthetic context would allow or refuse commands on its own terms.
fn app_url<R: tauri::Runtime>(app: &tauri::App<R>) -> tauri::Url {
    app.config()
        .build
        .dev_url
        .clone()
        .expect("the configuration names a development server")
}

fn invoke(command: &str, body: Value) -> Result<Value, Value> {
    Shell::on(scratch()).invoke(command, body)
}

/// As [`invoke`], with the option to claim a different origin.
fn invoke_from(command: &str, body: Value, origin: Option<&str>) -> Result<Value, Value> {
    Shell::on(scratch()).invoke_from(command, body, origin)
}

/// One launched application: one session, one store handle, one WebView.
///
/// Most tests below want a single command and do not care what session it ran
/// against. Two do care. The endpoint draft path is prepare then generate, and
/// a second session would have no preparation to approve; and "the wizard
/// survives a restart" is only a claim about disk if the restart is a second
/// [`Shell`] on the same directory.
struct Shell {
    directory: PathBuf,
    webview: tauri::WebviewWindow<tauri::test::MockRuntime>,
    url: tauri::Url,
}

impl Shell {
    fn on(directory: impl Into<PathBuf>) -> Shell {
        let directory = directory.into();
        let session = Session::open(&directory);
        Self::with_session(directory, session)
    }

    fn with_session(directory: PathBuf, session: Session) -> Shell {
        let status = session.status();
        assert!(
            status.store_opened,
            "an IPC fixture needs the real encrypted store: {}",
            status.store_notice,
        );
        let app = soul_desktop::configure(
            mock_builder(),
            soul_desktop::commands::SessionState::new(session),
        )
        .build(tauri::generate_context!())
        .expect("the mock application builds");
        let webview = WebviewWindowBuilder::new(&app, "main", Default::default())
            .build()
            .expect("a mock webview");
        let url = app_url(&app);
        Shell {
            directory,
            webview,
            url,
        }
    }

    /// Shut this one down and launch another on the same directory.
    fn restart(self) -> Shell {
        let directory = self.directory.clone();
        // MockRuntime does not emit Destroyed, so its manager/webview cycle
        // keeps managed state alive even after the last Shell is dropped.
        // Only explicit restart removes it: all invoke calls have returned,
        // this fixture retains no State borrows, and configure starts no
        // background owners. Never do this from Drop or an unwinding path.
        #[allow(deprecated)]
        let session = self
            .webview
            .unmanage::<soul_desktop::commands::SessionState>()
            .expect("the old shell owns its Session");
        drop(session);
        drop(self);
        // The normal open assertion checks that the old OS lease was really
        // released; no busy refusal, retry or lease override is accepted.
        Shell::on(directory)
    }

    fn invoke(&self, command: &str, body: Value) -> Result<Value, Value> {
        self.invoke_from(command, body, None)
    }

    fn prepare_import(&self, source: &str, text: &str) -> Result<Value, Value> {
        self.invoke(
            "prepare_import",
            json!({ "request": {
                "text": text, "source": source, "namespace_id": null, "legacy_choice": "reject"
            }}),
        )
    }

    fn import(&self, source: &str, text: &str) -> Result<Value, Value> {
        let prepared = self.prepare_import(source, text)?;
        let committed = self.invoke(
            "confirm_import",
            json!({
                "operationId": prepared["operation"]["operation_id"],
                "previewId": prepared["operation"]["preview_id"]
            }),
        )?;
        Ok(committed["operation"]["receipt"].clone())
    }

    fn invoke_from(
        &self,
        command: &str,
        body: Value,
        origin: Option<&str>,
    ) -> Result<Value, Value> {
        let url = match origin {
            Some(url) => url.parse().expect("a url"),
            None => self.url.clone(),
        };

        let response = get_ipc_response(
            &self.webview,
            InvokeRequest {
                cmd: command.to_owned(),
                callback: tauri::ipc::CallbackFn(0),
                error: tauri::ipc::CallbackFn(1),
                url,
                body: body.into(),
                headers: Default::default(),
                invoke_key: INVOKE_KEY.to_owned(),
            },
        );

        match response {
            Ok(value) => Ok(value.deserialize::<Value>().expect("a JSON body")),
            Err(value) => Err(value),
        }
    }
}

/// `soul_policy::redactor::THIRD_PARTY_PLACEHOLDER`, spelled out.
///
/// This crate is its own workspace and depends on `soulcore` alone, so the
/// constant cannot be imported here. Spelling it out is also the stronger
/// assertion: a build that renamed the placeholder to the empty string would
/// still satisfy a test that asked the redactor what it says.
const THIRD_PARTY_PLACEHOLDER: &str = "[第三人正文已占位]";

/// `soul_policy::redactor::ACCOUNT_PLACEHOLDER`, spelled out for the same
/// reason.
const ACCOUNT_PLACEHOLDER: &str = "[账号已占位]";

/// `soul_policy::redactor::NAME_PLACEHOLDER`, spelled out for the same reason.
const NAME_PLACEHOLDER: &str = "[姓名已占位]";

/// What the mock endpoint answers with.
///
/// A reply has to be non-empty and non-clinical or `soul-draft` throws it away
/// and degrades to the template — which would leave `source` at
/// `tone_template` and make the assertion below pass for the wrong reason.
/// None of these words are in the paste, so a draft carrying them is one that
/// came back over the wire.
const ENDPOINT_REPLY: &str = "收到，我按时到，到了再跟你说一声。";

/// One line of a fixture in this repository, read the way the WebView reads a
/// file the user picked: as text, from outside the core.
fn fixture(relative: &str) -> String {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../..")
        .join("fixtures")
        .join(relative);
    std::fs::read_to_string(&path).unwrap_or_else(|error| panic!("{}: {error}", path.display()))
}

/// These helpers still call the production handler. They hold JSON identifiers,
/// never a second Session or store Arc that could keep the runtime lease alive.
fn write_context_memory(shell: &Shell) -> Value {
    shell
        .invoke(
            "create_memory",
            json!({ "memory": {
                "memory_type": "preference", "title": "本次合成偏好",
                "summary": "本次合成记录：希望先列出安排，再说明原因。"
            }}),
        )
        .expect("the synthetic owner memory is written")
}

fn select_context_memory(shell: &Shell, id: &Value) -> Value {
    shell.invoke("prepare_memory_context", json!({ "request": {
        "candidate_ids": [id], "query": null, "memory_type": "preference", "time_specific": false
    }})).expect("the explicit candidate becomes a local context")
}
