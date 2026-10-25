//! Native C1 host: the shipped Draft UI and IPC, with fresh isolated storage.
//!
//! Run with `--root <existing absolute directory>` for the synthetic mock mode,
//! or append `--mode c1` for an empty profile and no configured endpoint. The root
//! is never itself opened as a Session; every launch gets new data and WebView
//! directories. Leave the generated run in place for the caller's evidence.
//! Synthetic target for Draft: 合成测试：周五下午三点开会方便吗？
//! Only synthetic mode starts the owned loopback mock. This is not a network
//! sandbox: the ordinary Settings and other production commands still exist.

use std::ffi::{OsStr, OsString};
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::sync::{mpsc, Arc, Mutex};
use std::time::Duration;

use soul_desktop::commands::SessionState;
use soul_desktop::local_api::SyntheticLaunch;
use soul_testkit::MockLlm;
use soulcore::commands::session::{EndpointConfiguration, EndpointKeyUpdate, Session};
use soulcore::commands::shell::WizardAnswers;

const WINDOW_TITLE: &str = "Soul C1 SYNTHETIC ONLY";
const SYNTHETIC_REPLY: &str = "合成固定回复：周五下午三点可以。";
const SYNTHETIC_VOICE: [(&str, &str); 4] = [
    ("register", "plain"),
    ("directness", "balanced"),
    ("warmth", "warm"),
    ("emoji_use", "never"),
];
// Settings can change the endpoint timeout up to 120 seconds. Allow that maximum
// plus a shutdown margin. Reaching this limit is unknown, not successful drain.
const SETTLEMENT_LIMIT: Duration = Duration::from_secs(130);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum HostMode {
    Synthetic,
    C1,
}

impl HostMode {
    fn name(self) -> &'static str {
        match self {
            Self::Synthetic => "synthetic",
            Self::C1 => "c1",
        }
    }

    fn window_title(self) -> &'static str {
        match self {
            Self::Synthetic => WINDOW_TITLE,
            Self::C1 => "Soul C1 ISOLATED",
        }
    }
}

struct LaunchArguments {
    root: PathBuf,
    mode: HostMode,
}

struct ValidationHost {
    // Drop the Session owner before stopping the mock, including early errors.
    state: SessionState,
    launch: SyntheticLaunch,
    mock: Option<MockLlm>,
}

impl ValidationHost {
    fn initialize(root: &Path, mode: HostMode) -> Result<Self, &'static str> {
        let launch = SyntheticLaunch::create(root).map_err(|_| "root_refused")?;
        let mut session = Session::open(launch.data_directory());
        if !session.status().store_opened {
            return Err("store_unavailable");
        }
        let closed = session
            .complete_wizard(&WizardAnswers {
                acknowledged_defaults_are_off: true,
            })
            .map_err(|_| "wizard_refused")?;
        if !closed.fully_closed || session.status().config_problem.is_some() {
            return Err("closed_configuration_unavailable");
        }
        let mock = match mode {
            HostMode::Synthetic => {
                for (field, option) in SYNTHETIC_VOICE {
                    session
                        .set_voice(field, option)
                        .map_err(|_| "synthetic_voice_unavailable")?;
                }
                let mock = MockLlm::start().map_err(|_| "mock_unavailable")?;
                mock.set_reply(SYNTHETIC_REPLY);
                session
                    .configure_user_endpoint(EndpointConfiguration {
                        url: mock.base_url(),
                        model: "mock".into(),
                        timeout_secs: 30,
                        key_update: EndpointKeyUpdate::Clear,
                    })
                    .map_err(|_| "mock_configuration_refused")?;
                Some(mock)
            }
            HostMode::C1 => None,
        };
        let configured = session.snapshot();
        if configured.collect_enabled
            || configured.cloud.enabled
            || configured.authorized_root_count != 0
            || mock.as_ref().is_some_and(|mock| mock.request_count() != 0)
        {
            return Err("initial_configuration_refused");
        }
        Ok(Self {
            state: SessionState::new(session),
            launch,
            mock,
        })
    }
}

fn parse_root(
    arguments: impl IntoIterator<Item = OsString>,
) -> Result<LaunchArguments, &'static str> {
    let mut arguments = arguments.into_iter();
    if arguments.next().as_deref() != Some(OsStr::new("--root")) {
        return Err("explicit_root_required");
    }
    let root = arguments
        .next()
        .map(PathBuf::from)
        .filter(|root| root.is_absolute())
        .ok_or("absolute_root_required")?;
    let mode = match arguments.next() {
        None => HostMode::Synthetic,
        Some(flag) if flag.as_os_str() == OsStr::new("--mode") => match arguments.next().as_deref()
        {
            Some(value) if value == OsStr::new("c1") => HostMode::C1,
            _ => return Err("unknown_mode"),
        },
        _ => return Err("unexpected_arguments"),
    };
    if arguments.next().is_some() {
        return Err("unexpected_arguments");
    }
    Ok(LaunchArguments { root, mode })
}

fn configure_windows(
    launch: &SyntheticLaunch,
    mode: HostMode,
    windows: &mut [tauri::utils::config::WindowConfig],
    set_environment: impl FnOnce(&OsStr, &OsStr),
) {
    launch.configure_webview_profile(windows, set_environment);
    for window in windows {
        window.title = mode.window_title().into();
    }
}

fn start_runtime_drain<T: Send + 'static>(
    runtime: tauri::async_runtime::TokioRuntime,
    finish: impl FnOnce() -> T + Send + 'static,
) -> mpsc::Receiver<T> {
    let (sender, receiver) = mpsc::channel();
    std::thread::spawn(move || {
        // Runtime drop must run outside an async context. It waits for started
        // blocking work, including generate_draft's completion/audit closure.
        // Captured Session/mock owners in finish remain alive throughout this.
        drop(runtime);
        let completed = finish();
        let _ = sender.send(completed);
    });
    receiver
}

fn await_runtime_drain<T>(receiver: &mpsc::Receiver<T>, limit: Duration) -> Option<T> {
    // Neither elapsed time nor a disconnected channel proves completion.
    receiver.recv_timeout(limit).ok()
}

fn finish_dependencies(session: Arc<Mutex<Session>>, mock: Option<MockLlm>) -> Option<usize> {
    let count = mock.as_ref().map(MockLlm::request_count);
    drop(session);
    if let Some(mock) = mock {
        mock.shutdown();
    }
    count
}

fn run() -> Result<bool, &'static str> {
    // One independent host process sets this exactly once, before any Tauri
    // code can select its default runtime. Unit tests never call this function.
    let runtime = tauri::async_runtime::TokioRuntime::new().map_err(|_| "runtime_unavailable")?;
    tauri::async_runtime::set(runtime.handle().clone());
    let arguments = parse_root(std::env::args_os().skip(1))?;
    let host = ValidationHost::initialize(&arguments.root, arguments.mode)?;
    let mut context = tauri::generate_context!();
    configure_windows(
        &host.launch,
        arguments.mode,
        &mut context.config_mut().app.windows,
        |key, value| std::env::set_var(key, value),
    );
    // Keep the Session independently of any framework-owned handles. Framework
    // reference counts do not indicate whether a blocking operation finished.
    let session = host.state.runtime().shared_session();
    let application = soul_desktop::configure(tauri::Builder::default(), host.state)
        .build(context)
        .map_err(|_| "native_build_failed")?;
    println!(
        "{}",
        serde_json::json!({
            "status": "initialized",
            "mode": arguments.mode.name(),
            "synthetic": arguments.mode == HostMode::Synthetic,
            "store_opened": true,
            "collection_enabled": false,
            "mock_requests": host.mock.as_ref().map(MockLlm::request_count),
            "network_requests": null,
        })
    );
    // App::run exits the process directly. run_return keeps the mock alive so
    // already-started generate_draft workers can complete and audit normally.
    let exit_code = application.run_return(|_, _| {});
    println!(
        "{}",
        serde_json::json!({
            "status": "native_event_loop_returned",
            "mode": arguments.mode.name(),
            "native_exit_success": exit_code == 0,
        })
    );
    let completion = start_runtime_drain(runtime, move || finish_dependencies(session, host.mock));
    let requests = await_runtime_drain(&completion, SETTLEMENT_LIMIT);
    let drained = requests.is_some();
    println!(
        "{}",
        serde_json::json!({
            "status": if drained { "exited" } else { "runtime_drain_unknown" },
            "mode": arguments.mode.name(),
            "synthetic": arguments.mode == HostMode::Synthetic,
            "native_exit_success": exit_code == 0,
            "runtime_drain_completed": drained,
            "mock_requests": requests.flatten(),
            "network_requests": null,
        })
    );
    // Drain success is lifecycle evidence, not a claim that every request
    // generated successfully. On timeout the final request count is unknown.
    Ok(drained && exit_code == 0)
}

fn main() -> ExitCode {
    // Do not let platform/runtime panic payloads write paths or material to the
    // captured log. Failures below have fixed status codes only.
    std::panic::set_hook(Box::new(|_| {}));
    match std::panic::catch_unwind(run) {
        Ok(Ok(true)) => ExitCode::SUCCESS,
        Ok(Ok(false)) => ExitCode::FAILURE,
        failure => {
            let status = match failure {
                Ok(Err(status)) => status,
                _ => "native_host_panicked",
            };
            println!(
                "{}",
                serde_json::json!({ "status": status, "success": false })
            );
            ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicBool, Ordering};

    #[test]
    fn c1_initializes_closed_without_an_endpoint_or_synthetic_voice_overrides() {
        let root = tempfile::tempdir().unwrap();
        let host = ValidationHost::initialize(root.path(), HostMode::C1).unwrap();
        assert!(host.mock.is_none());
        let runtime = host.state.runtime();
        let mut session = runtime.held_session();
        assert!(!runtime.is_synthetic());
        let status = session.status();
        assert!(status.store_opened && status.wizard_completed);
        assert!(status.config_problem.is_none());
        let config = session.snapshot();
        assert!(config.fully_closed);
        assert!(!config.collect_enabled);
        assert!(!config.cloud.enabled);
        assert_eq!(config.authorized_root_count, 0);
        assert!(!config.llm_endpoint_configured);
        assert!(config.llm_endpoint.is_none());
        let profile = session.profile().unwrap();
        assert!(profile
            .voice
            .fields
            .iter()
            .all(|field| !field.locked_by_user));
        assert!(profile.stated.is_empty());

        // The neutral brief supports preparation. Missing endpoint is reported
        // in the preview; it refuses generation rather than preparation.
        let plan = session
            .prepare_draft("合成测试：周五下午三点开会方便吗？", None)
            .unwrap();
        assert!(plan
            .notice
            .contains(soulcore::commands::draft::E1_PLAN_NO_ENDPOINT_NOTICE));
        assert!(session.generate_draft(&plan.approval()).is_err());
    }

    #[test]
    fn c1_drain_without_a_mock_reports_completion_instead_of_unknown() {
        let root = tempfile::tempdir().unwrap();
        let host = ValidationHost::initialize(root.path(), HostMode::C1).unwrap();
        let session = host.state.runtime().shared_session();
        drop(host.state);
        let runtime = tauri::async_runtime::TokioRuntime::new().unwrap();
        let completion =
            start_runtime_drain(runtime, move || finish_dependencies(session, host.mock));
        let outcome = await_runtime_drain(&completion, Duration::from_secs(5));
        assert_eq!(outcome, Some(None));
        assert!(outcome.is_some());
    }

    #[test]
    fn runtime_drain_waits_for_started_blocking_work_and_retains_its_dependencies() {
        struct Dependency(Arc<AtomicBool>);
        impl Drop for Dependency {
            fn drop(&mut self) {
                self.0.store(true, Ordering::SeqCst);
            }
        }

        let runtime = tauri::async_runtime::TokioRuntime::new().unwrap();
        let dropped = Arc::new(AtomicBool::new(false));
        let dependency = Dependency(Arc::clone(&dropped));
        let worker_dependency = Arc::clone(&dropped);
        let (started_tx, started_rx) = mpsc::channel();
        let (release_tx, release_rx) = mpsc::channel();
        let (observed_tx, observed_rx) = mpsc::channel();
        runtime.spawn_blocking(move || {
            started_tx.send(()).unwrap();
            let _ = release_rx.recv();
            let _ = observed_tx.send(!worker_dependency.load(Ordering::SeqCst));
        });
        started_rx.recv_timeout(Duration::from_secs(5)).unwrap();

        let finished_dependency = Arc::clone(&dropped);
        let completion = start_runtime_drain(runtime, move || {
            assert!(!finished_dependency.load(Ordering::SeqCst));
            drop(dependency);
            7_usize
        });
        assert_eq!(
            await_runtime_drain(&completion, Duration::from_millis(30)),
            None
        );
        assert!(!dropped.load(Ordering::SeqCst));
        release_tx.send(()).unwrap();
        assert_eq!(
            await_runtime_drain(&completion, Duration::from_secs(5)),
            Some(7)
        );
        assert!(observed_rx.recv_timeout(Duration::from_secs(1)).unwrap());
        assert!(dropped.load(Ordering::SeqCst));
    }

    #[test]
    fn disconnected_drain_notification_is_not_completion() {
        let (sender, receiver) = mpsc::channel::<usize>();
        drop(sender);
        assert_eq!(await_runtime_drain(&receiver, Duration::from_secs(1)), None);
    }

    #[test]
    fn accepts_explicit_c1_mode_after_the_absolute_root() {
        let root = tempfile::tempdir().unwrap();
        let arguments = vec![
            OsString::from("--root"),
            root.path().as_os_str().to_owned(),
            OsString::from("--mode"),
            OsString::from("c1"),
        ];
        let parsed = parse_root(arguments).unwrap();
        assert_eq!(parsed.root, root.path());
        assert_eq!(parsed.mode, HostMode::C1);
    }

    #[test]
    fn accepts_only_an_explicit_absolute_root_argument() {
        let root = tempfile::tempdir().unwrap();
        let arguments = vec![OsString::from("--root"), root.path().as_os_str().to_owned()];
        let parsed = parse_root(arguments).unwrap();
        assert_eq!(parsed.root, root.path());
        assert_eq!(parsed.mode, HostMode::Synthetic);
        for arguments in [
            vec![],
            vec![OsString::from("--root")],
            vec![OsString::from("--root"), OsString::from("relative")],
            vec![
                OsString::from("--input"),
                root.path().as_os_str().to_owned(),
            ],
            vec![
                OsString::from("--root"),
                root.path().as_os_str().to_owned(),
                OsString::from("--model"),
                OsString::from("anything"),
            ],
        ] {
            assert!(parse_root(arguments).is_err());
        }
    }

    #[test]
    fn c1_mode_accepts_no_additional_configuration_or_material_arguments() {
        let root = tempfile::tempdir().unwrap();
        for suffix in [
            vec!["--mode"],
            vec!["--mode", "unknown"],
            vec!["--mode", "c1", "--key", "synthetic-secret"],
            vec!["--mode", "c1", "--endpoint", "synthetic-endpoint"],
            vec!["--mode", "c1", "--input", "synthetic-material"],
            vec!["--mode", "c1", "--mode", "c1"],
        ] {
            let mut arguments = vec![OsString::from("--root"), root.path().as_os_str().to_owned()];
            arguments.extend(suffix.into_iter().map(OsString::from));
            assert!(parse_root(arguments).is_err());
        }
    }

    #[test]
    fn initialization_requires_an_existing_directory_and_never_reuses_a_run() {
        let root = tempfile::tempdir().unwrap();
        assert!(
            ValidationHost::initialize(&root.path().join("missing"), HostMode::Synthetic).is_err()
        );
        let file = root.path().join("file");
        std::fs::write(&file, b"synthetic sentinel").unwrap();
        assert!(ValidationHost::initialize(&file, HostMode::Synthetic).is_err());

        let first = ValidationHost::initialize(root.path(), HostMode::Synthetic).unwrap();
        let second = ValidationHost::initialize(root.path(), HostMode::C1).unwrap();
        assert_ne!(
            first.launch.data_directory(),
            second.launch.data_directory()
        );
        assert!(first.launch.data_directory().is_dir());
        assert!(first.launch.profile_directory().is_dir());
        assert_eq!(std::fs::read(file).unwrap(), b"synthetic sentinel");
        assert!(first
            .launch
            .data_directory()
            .starts_with(root.path().canonicalize().unwrap()));
    }

    #[test]
    fn initialized_session_is_closed_except_for_the_keyless_loopback_endpoint() {
        let root = tempfile::tempdir().unwrap();
        let host = ValidationHost::initialize(root.path(), HostMode::Synthetic).unwrap();
        let runtime = host.state.runtime();
        assert!(
            !runtime.is_synthetic(),
            "exercise the production IPC surface"
        );
        let session = runtime.held_session();
        let status = session.status();
        assert!(status.store_opened && status.wizard_completed);
        assert!(status.config_problem.is_none());
        let config = session.snapshot();
        assert!(!config.collect_enabled);
        assert!(!config.cloud.enabled);
        assert_eq!(config.authorized_root_count, 0);
        let endpoint = config.llm_endpoint.unwrap();
        assert_eq!(endpoint.origin, host.mock.as_ref().unwrap().base_url());
        assert_eq!(endpoint.model, "mock");
        assert!(!endpoint.key_configured);
        for (field, option) in SYNTHETIC_VOICE {
            assert!(session
                .profile()
                .unwrap()
                .voice
                .fields
                .iter()
                .any(|row| { row.field == field && row.value == option && row.locked_by_user }));
        }
        assert_eq!(host.mock.as_ref().unwrap().request_count(), 0);
    }

    #[test]
    fn profile_sources_are_pinned_and_initial_preparation_does_not_dispatch() {
        let root = tempfile::tempdir().unwrap();
        let host = ValidationHost::initialize(root.path(), HostMode::Synthetic).unwrap();
        let mut windows = vec![tauri::utils::config::WindowConfig::default()];
        let mut environment = None;
        configure_windows(
            &host.launch,
            HostMode::Synthetic,
            &mut windows,
            |key, value| {
                environment = Some((key.to_owned(), value.to_owned()));
            },
        );
        assert_eq!(windows[0].title, WINDOW_TITLE);
        assert_eq!(
            windows[0].data_directory.as_deref(),
            Some(host.launch.profile_directory())
        );
        assert_eq!(
            environment,
            Some((
                OsString::from("WEBVIEW2_USER_DATA_FOLDER"),
                host.launch.profile_directory().as_os_str().to_owned(),
            ))
        );

        let runtime = host.state.runtime();
        let plan = runtime
            .held_session()
            .prepare_draft("合成测试：周五下午三点开会方便吗？", None)
            .unwrap();
        assert_eq!(plan.placeheld_turns, 1);
        assert!(!plan.carries_exempted_original);
        assert_eq!(host.mock.as_ref().unwrap().request_count(), 0);
    }
}
