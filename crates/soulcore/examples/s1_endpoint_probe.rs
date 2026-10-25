//! Opt-in, one-request S1 connectivity probe through the production Session.
//! Set SOUL_SYNTHETIC_PROBE_ENDPOINT and SOUL_SYNTHETIC_PROBE_MODEL, then pass
//! the key on stdin. Only the fixed synthetic prompt can leave the machine.
//! The temporary store holds DPAPI ciphertext, never a real user database.
use std::io;
use std::time::Instant;

use serde_json::json;
use soul_policy::e1::BearerKey;
use soulcore::commands::draft::DraftSource;
use soulcore::commands::session::{EndpointConfiguration, EndpointKeyUpdate, Session};
use zeroize::Zeroizing;

fn main() {
    if run().is_err() {
        // Errors deliberately never format input, keys, replies, or paths.
        println!("{}", json!({"outcome":"probe_setup_failed"}));
        std::process::exit(1);
    }
}

fn run() -> Result<(), ()> {
    let endpoint = std::env::var("SOUL_SYNTHETIC_PROBE_ENDPOINT").map_err(|_| ())?;
    let model = std::env::var("SOUL_SYNTHETIC_PROBE_MODEL").map_err(|_| ())?;
    let mut input = Zeroizing::new(String::new());
    io::stdin().read_line(&mut input).map_err(|_| ())?;
    let key = BearerKey::new(input.trim_end_matches(['\r', '\n']).to_owned()).map_err(|_| ())?;
    drop(input);
    let directory = tempfile::tempdir().map_err(|_| ())?;
    let mut session = Session::open(directory.path());
    if !session.status().store_opened {
        return Err(());
    }
    session
        .configure_user_endpoint(EndpointConfiguration {
            url: endpoint,
            model: model.clone(),
            timeout_secs: 30,
            key_update: EndpointKeyUpdate::Replace { value: key },
        })
        .map_err(|_| ())?;
    // Exercise persisted configuration, without restoring any approval.
    drop(session);
    let mut session = Session::open(directory.path());
    // This explicit probe authorizes just this fixed synthetic turn, never
    // caller-provided text or imported conversations.
    let plan = session
        .prepare_draft(
            "合成测试：对方发来消息‘今天的测试已完成’，请起草一句简短的确认回复。",
            Some(true),
        )
        .map_err(|_| ())?;
    let started = Instant::now();
    let result = session.generate_draft(&plan.approval());
    let (record, success) = match result {
        Ok(draft) => {
            let success = draft.source == DraftSource::UserEndpoint
                && draft.degraded.is_none()
                && !draft.text.trim().is_empty();
            (
                json!({
                    "outcome": if success { "generated" } else { "degraded" },
                    "model":model,
                    "source":draft.source,
                    "degraded":draft.degraded,
                    "output_characters":draft.text.chars().count(),
                    "elapsed_ms":started.elapsed().as_millis(),
                    "synthetic_only":true,
                    "usage":null,
                    "cost":null
                }),
                success,
            )
        }
        Err(refusal) => (
            json!({
                "outcome":"refused",
                "model":model,
                "reason_code":refusal.reason_code,
                "elapsed_ms":started.elapsed().as_millis(),
                "synthetic_only":true,
                "usage":null,
                "cost":null
            }),
            false,
        ),
    };
    // Destroy the temporary test store and its protected endpoint settings
    // before returning; no approval or endpoint is installed into the app.
    drop(session);
    directory.close().map_err(|_| ())?;
    println!("{record}");
    if success {
        Ok(())
    } else {
        // Keep the single structured record as the only failure output.
        std::process::exit(2);
    }
}
