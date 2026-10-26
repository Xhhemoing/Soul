//! Opt-in trusted synthetic HTTP workbench; default uses a local fake model.
//! Never opens an existing root or reads the desktop configuration directory.
use soul_api::{ApiServer, DraftLabMode};
use soulcore::commands::session::{EndpointConfiguration, EndpointKeyUpdate};
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpListener};
use std::path::PathBuf;
use std::sync::{
    atomic::{AtomicBool, Ordering},
    Arc,
};
use std::thread;
use std::time::{Duration, Instant};
use zeroize::Zeroizing;

type Checked<T> = Result<T, ()>;
const MAX_FAKE_REQUEST_BYTES: usize = 256 * 1024;

fn request_end(header_end: usize, content_length: usize) -> Checked<usize> {
    if content_length > MAX_FAKE_REQUEST_BYTES {
        return Err(());
    }
    header_end
        .checked_add(4)
        .and_then(|end| end.checked_add(content_length))
        .filter(|end| *end <= MAX_FAKE_REQUEST_BYTES)
        .ok_or(())
}

struct Args {
    author_review: bool,
    root: PathBuf,
    real: bool,
    origin: Option<String>,
    model: Option<String>,
    timeout: Option<u64>,
    key_env: Option<String>,
    key_stdin: bool,
    delay_ms: u64,
    serve_seconds: u64,
}
impl Args {
    fn parse() -> Checked<Self> {
        let mut args = std::env::args_os().skip(1);
        let mut result = Self {
            author_review: false,
            root: PathBuf::new(),
            real: false,
            origin: None,
            model: None,
            timeout: None,
            key_env: None,
            key_stdin: false,
            delay_ms: 0,
            serve_seconds: 600,
        };
        while let Some(flag) = args.next() {
            let mut value = || args.next().and_then(|s| s.into_string().ok()).ok_or(());
            match flag.to_str() {
                Some("--root") if result.root.as_os_str().is_empty() => {
                    result.root = value()?.into()
                }
                Some("--real") if !result.real => result.real = true,
                Some("--author-review") if !result.author_review => result.author_review = true,
                Some("--origin") if result.origin.is_none() => result.origin = Some(value()?),
                Some("--model") if result.model.is_none() => result.model = Some(value()?),
                Some("--timeout-secs") if result.timeout.is_none() => {
                    result.timeout = Some(value()?.parse().map_err(|_| ())?)
                }
                Some("--key-env") if result.key_env.is_none() => result.key_env = Some(value()?),
                Some("--key-stdin") if !result.key_stdin => result.key_stdin = true,
                Some("--fake-delay-ms") => result.delay_ms = value()?.parse().map_err(|_| ())?,
                Some("--serve-seconds") => {
                    result.serve_seconds = value()?.parse().map_err(|_| ())?
                }
                _ => return Err(()),
            }
        }
        if !result.root.is_absolute()
            || result.root.exists()
            || result.key_env.is_some() && result.key_stdin
            || !(1..=3600).contains(&result.serve_seconds)
            || result.delay_ms > 10_000
            || (result.real
                && (result.origin.is_none() || result.model.is_none() || result.timeout.is_none()))
            || (!result.real
                && (result.origin.is_some()
                    || result.model.is_some()
                    || result.timeout.is_some()
                    || result.key_env.is_some()
                    || result.key_stdin))
        {
            return Err(());
        }
        Ok(result)
    }
}

/// Small bounded fake server. It discards request bytes and never logs bodies.
struct Fake {
    address: SocketAddr,
    stop: Arc<AtomicBool>,
    worker: Option<thread::JoinHandle<()>>,
}
impl Fake {
    fn start(delay_ms: u64) -> Checked<Self> {
        let listener = TcpListener::bind(("127.0.0.1", 0)).map_err(|_| ())?;
        let address = listener.local_addr().map_err(|_| ())?;
        listener.set_nonblocking(true).map_err(|_| ())?;
        let stop = Arc::new(AtomicBool::new(false));
        let stopping = Arc::clone(&stop);
        let worker = thread::spawn(move || {
            while !stopping.load(Ordering::Acquire) {
                match listener.accept() {
                    Ok((mut stream, _)) => {
                        let mut serve = || -> Checked<()> {
                            stream.set_nonblocking(false).map_err(|_| ())?;
                            stream
                                .set_read_timeout(Some(Duration::from_millis(100)))
                                .map_err(|_| ())?;
                            stream
                                .set_write_timeout(Some(Duration::from_secs(3)))
                                .map_err(|_| ())?;
                            let mut bytes = Zeroizing::new(Vec::new());
                            let request_deadline = Instant::now() + Duration::from_secs(3);
                            loop {
                                if stopping.load(Ordering::Acquire)
                                    || Instant::now() >= request_deadline
                                {
                                    return Err(());
                                }
                                let mut buffer = [0; 4096];
                                let n = match stream.read(&mut buffer) {
                                    Ok(n) => n,
                                    Err(error)
                                        if matches!(
                                            error.kind(),
                                            std::io::ErrorKind::TimedOut
                                                | std::io::ErrorKind::WouldBlock
                                        ) =>
                                    {
                                        continue
                                    }
                                    Err(_) => return Err(()),
                                };
                                if n == 0 || bytes.len() + n > MAX_FAKE_REQUEST_BYTES {
                                    return Err(());
                                }
                                bytes.extend_from_slice(&buffer[..n]);
                                if let Some(at) = bytes.windows(4).position(|b| b == b"\r\n\r\n") {
                                    let header =
                                        std::str::from_utf8(&bytes[..at]).map_err(|_| ())?;
                                    let length = header
                                        .lines()
                                        .find_map(|line| {
                                            let (name, value) = line.split_once(':')?;
                                            name.eq_ignore_ascii_case("content-length")
                                                .then(|| value.trim().parse::<usize>().ok())
                                                .flatten()
                                        })
                                        .ok_or(())?;
                                    if bytes.len() >= request_end(at, length)? {
                                        break;
                                    }
                                }
                            }
                            drop(bytes);
                            thread::sleep(Duration::from_millis(delay_ms));
                            let body = r#"{"choices":[{"message":{"content":"合成模型工程回复：已收到本次起草请求。"}}]}"#;
                            let response = format!("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",body.len());
                            stream.write_all(response.as_bytes()).map_err(|_| ())
                        };
                        let _ = serve();
                    }
                    Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {
                        thread::sleep(Duration::from_millis(10))
                    }
                    Err(_) => break,
                }
            }
        });
        Ok(Self {
            address,
            stop,
            worker: Some(worker),
        })
    }
}
impl Drop for Fake {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::Release);
        if let Some(worker) = self.worker.take() {
            let _ = worker.join();
        }
    }
}

fn run() -> Checked<()> {
    let args = Args::parse()?;
    let fake = (!args.real)
        .then(|| Fake::start(args.delay_ms))
        .transpose()?;
    let (url, model, timeout_secs) = if let Some(fake) = &fake {
        (
            format!("http://{}", fake.address),
            "synthetic-fake".into(),
            30,
        )
    } else {
        (
            args.origin.ok_or(())?,
            args.model.ok_or(())?,
            args.timeout.ok_or(())?,
        )
    };
    let key_update = if args.key_env.is_some() || args.key_stdin {
        let mut key = Zeroizing::new(String::new());
        if let Some(name) = args.key_env {
            *key = std::env::var(name).map_err(|_| ())?;
        } else {
            std::io::stdin().read_line(&mut key).map_err(|_| ())?;
        }
        let value = serde_json::from_value(serde_json::Value::String(
            key.trim_end_matches(['\r', '\n']).to_owned(),
        ))
        .map_err(|_| ())?;
        EndpointKeyUpdate::Replace { value }
    } else {
        EndpointKeyUpdate::Clear
    };
    let configuration = EndpointConfiguration {
        url,
        model,
        timeout_secs,
        key_update,
    };
    let mode = if args.real {
        DraftLabMode::Real
    } else {
        DraftLabMode::Fake
    };
    let server = if args.author_review {
        ApiServer::start_author_review_new(&args.root, configuration, mode)
    } else {
        ApiServer::start_draft_lab_new(&args.root, configuration, mode)
    }
    .map_err(|_| ())?;
    server
        .write_credentials_new(&args.root.join("credentials.json"))
        .map_err(|_| ())?;
    println!(
        "{}",
        serde_json::json!({"outcome":"ready", "mode":if args.real {"real"} else {"fake"},
            "purpose":if args.author_review {"author_review"} else {"synthetic_lab"},
            "synthetic_only":!args.author_review})
    );
    let end = Instant::now() + Duration::from_secs(args.serve_seconds);
    while Instant::now() < end && !args.root.join("stop").exists() {
        thread::sleep(Duration::from_millis(50));
    }
    server.shutdown();
    drop(server);
    drop(fake);
    Ok(())
}
fn main() {
    if run().is_err() {
        eprintln!("{{\"outcome\":\"lab_setup_failed\"}}");
        std::process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fake_request_length_rejects_oversized_and_overflowing_input() {
        assert!(request_end(100, usize::MAX).is_err());
        assert!(request_end(usize::MAX, 0).is_err());
        assert!(request_end(100, MAX_FAKE_REQUEST_BYTES + 1).is_err());
        assert!(request_end(100, MAX_FAKE_REQUEST_BYTES).is_err());
        assert_eq!(request_end(100, 200).unwrap(), 304);
        assert_eq!(
            request_end(100, MAX_FAKE_REQUEST_BYTES - 104).unwrap(),
            MAX_FAKE_REQUEST_BYTES
        );
    }

    #[test]
    fn slow_incomplete_request_cannot_hold_fake_shutdown_open() {
        let fake = Fake::start(0).unwrap();
        let mut stream = std::net::TcpStream::connect(fake.address).unwrap();
        stream
            .set_write_timeout(Some(Duration::from_millis(200)))
            .unwrap();
        // Keep resetting an idle timeout without ever completing a header.
        // The old reader waits for this entire drip before Drop can join it.
        let drip = thread::spawn(move || {
            let end = Instant::now() + Duration::from_secs(3);
            while Instant::now() < end {
                if stream.write_all(b"x").is_err() {
                    break;
                }
                thread::sleep(Duration::from_millis(50));
            }
        });
        thread::sleep(Duration::from_millis(150));
        let started = Instant::now();
        drop(fake);
        assert!(
            started.elapsed() < Duration::from_secs(1),
            "fake shutdown waited for incomplete request"
        );
        drip.join().unwrap();
    }
}
