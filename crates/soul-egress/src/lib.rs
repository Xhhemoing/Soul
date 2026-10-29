//! The one crate that owns an HTTP client.
//!
//! Everything about this crate is an exception being kept narrow:
//!
//! * `deny.toml` bans `reqwest` and `hyper` workspace-wide and readmits them
//!   only when `soul-egress` is the wrapper, so a second crate that adds an
//!   HTTP client fails `cargo deny`;
//! * `xtask e0-audit` treats this crate as the single gateway in the shipped
//!   dependency graph, and fails if any other shipped crate reaches an HTTP
//!   client — or if this one stops holding it, which would mean the exception
//!   has gone stale;
//! * [`send`] takes an [`E1RequestPlan`], which carries an
//!   [`EgressPermit`](soul_policy::EgressPermit) that only `soul-policy`'s net
//!   guard can mint and a [`RedactedBody`](soul_policy::RedactedBody) that only
//!   its redactor can produce. There is no other public entry point, no
//!   exposed client, and no URL-taking overload.
//!
//! What comes back is bounded too. The endpoint is an address the user typed
//! in, so the reply is untrusted in size as well as in content: the read stops
//! at [`MAX_RESPONSE_BYTES`] and refuses, rather than letting a body that
//! keeps arriving decide how much memory this process takes.
//!
//! The redirect policy is the part worth reading twice. `docs/SECURITY.md`
//! says a cross-origin redirect is refused, and a client that follows
//! redirects by default would turn a `302` from the user's endpoint into an
//! outbound request to wherever the response pointed — an E0 connection that
//! no code in the workspace asked for. So the policy compares each hop's
//! origin against the permit and refuses anything else.

#![forbid(unsafe_code)]
#![deny(missing_debug_implementations)]

use std::io::Read;
use std::time::Duration;

use soul_policy::e1::E1RequestPlan;
use soul_policy::net_guard::{EgressClass, Origin};
use soul_policy::ReasonCode;

/// Hops allowed within the permitted origin. Enough for a `/v1` to `/v1/`
/// tidy-up, not enough to be a chain.
const MAX_SAME_ORIGIN_REDIRECTS: usize = 3;

/// How long the connection itself may take to establish.
const CONNECT_TIMEOUT: Duration = Duration::from_secs(10);

/// The most of a response body that will be brought into memory.
///
/// [`REQUEST_TIMEOUT`] bounds how long the endpoint may take; this bounds how
/// much it may say, which is the other half of the same question. The endpoint
/// is whatever address the user typed into the settings page — a machine on
/// the same LAN, not a service with a contract — so a misconfigured or hostile
/// one answering with a body that keeps arriving is a shape the client has to
/// survive, and [`send`] runs with Soul's own state locked. A chat completion
/// is kilobytes; four mebibytes is generous for one and small enough to be an
/// allocation rather than an outage.
pub const MAX_RESPONSE_BYTES: u64 = 4 * 1024 * 1024;

#[derive(Debug, thiserror::Error)]
pub enum EgressError {
    #[error("the endpoint configuration changed before this request was sent")]
    ConfigurationChanged,

    #[error("the configured authentication header is invalid")]
    AuthenticationHeader,

    #[error("the request was redirected off {permitted}, which is not allowed")]
    CrossOriginRedirect { permitted: String },

    #[error("the endpoint answered {status}")]
    HttpStatus { status: u16, body_len: usize },

    #[error("the endpoint's answer was longer than the {limit} bytes this client will read")]
    ResponseTooLarge { limit: u64 },

    #[error("the HTTP client could not be built: {0}")]
    ClientSetup(String),

    #[error("the request to the configured endpoint failed: {0}")]
    Transport(String),
}

impl EgressError {
    /// A fixed metadata category, never endpoint text or an error-chain message.
    pub fn transport_type(&self) -> &'static str {
        let Self::Transport(message) = self else {
            return "other";
        };
        let description = message
            .split_once("; phase=")
            .map_or(message.as_str(), |(text, _)| text);
        if description.ends_with(" timed out") {
            "timeout"
        } else if description.ends_with(" could not connect") {
            "connect"
        } else if description.ends_with(" connection reset") {
            "reset"
        } else {
            "other"
        }
    }

    /// Typed connection evidence or the known response-body reader; no timing inference.
    pub fn transport_phase(&self) -> &'static str {
        let Self::Transport(message) = self else {
            return "unknown";
        };
        match message
            .rsplit_once("; phase=")
            .map(|(_, phase)| phase.split("; ").next().unwrap_or(phase))
        {
            Some("connect") => "connect",
            Some("response") => "response",
            _ => "unknown",
        }
    }

    /// A fixed typed cause, never a raw HTTP, URL, body, or error-chain value.
    pub fn transport_detail(&self) -> &'static str {
        let Self::Transport(message) = self else {
            return "unknown";
        };
        match message
            .rsplit_once("; detail=")
            .map(|(_, detail)| detail.split("; ").next().unwrap_or(detail))
        {
            Some("incomplete_message") => "incomplete_message",
            Some("http_parse_status") => "http_parse_status",
            Some("http_parse") => "http_parse",
            Some("channel_closed") => "channel_closed",
            Some("canceled") => "canceled",
            Some("body_write_aborted") => "body_write_aborted",
            Some("shutdown") => "shutdown",
            Some("unexpected_eof") => "unexpected_eof",
            Some("invalid_data") => "invalid_data",
            _ => "unknown",
        }
    }

    /// The audit `reason_code`. Never any prose from the wire.
    pub fn reason_code(&self) -> Option<ReasonCode> {
        match self {
            EgressError::CrossOriginRedirect { .. } => Some(ReasonCode::E1CrossOriginRedirect),
            EgressError::ResponseTooLarge { .. } => Some(ReasonCode::E1ResponseTooLarge),
            _ => None,
        }
    }
}

/// What came back. The caller decides what to do with the text; this crate
/// does not parse it, and never treats it as instruction.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct E1Response {
    pub status: u16,
    pub body: String,
}

/// Send one request to the origin the permit names.
///
/// The signature is the enforcement. There is no variant that takes a URL, no
/// exposed `Client`, and `E1RequestPlan` cannot be built without a permit and
/// a redacted body, so a caller who wants to reach an unapproved host has to
/// change `soul-policy` first — and that is where the review attention is.
pub fn send(plan: &E1RequestPlan) -> Result<E1Response, EgressError> {
    if !plan.configuration_is_current() {
        return Err(EgressError::ConfigurationChanged);
    }
    let permitted = plan.permit().origin().clone();
    let client = build_client(&permitted, Duration::from_secs(plan.timeout_secs()))?;

    let mut request = client
        .post(plan.url())
        .header("content-type", "application/json")
        .body(plan.encoded_body());
    if let Some(key) = plan.bearer_token() {
        let mut header = reqwest::header::HeaderValue::from_str(&format!("Bearer {key}"))
            .map_err(|_| EgressError::AuthenticationHeader)?;
        header.set_sensitive(true);
        request = request.header(reqwest::header::AUTHORIZATION, header);
    }
    // Client/body construction does not grant a revoked request a socket.
    if !plan.configuration_is_current() {
        return Err(EgressError::ConfigurationChanged);
    }
    let response = request
        .send()
        .map_err(|error| classify(error, &permitted))?;

    let status = response.status().as_u16();
    let body = read_capped(response, &permitted)?;

    if !(200..300).contains(&status) {
        return Err(EgressError::HttpStatus {
            status,
            body_len: body.len(),
        });
    }

    Ok(E1Response { status, body })
}

/// Read a response body, refusing at [`MAX_RESPONSE_BYTES`] instead of reading
/// whatever arrives.
///
/// Refusing rather than truncating, because a truncated body is a half answer
/// that still looks like one, and every caller of [`send`] would then have to
/// notice. A refusal is a thing the audit chain can name.
fn read_capped(
    response: reqwest::blocking::Response,
    permitted: &Origin,
) -> Result<String, EgressError> {
    // One byte past the cap, which is the difference between a body that is
    // exactly at the limit and one that is over it. The cap is applied to the
    // bytes as they arrive rather than to `content-length`, because a header
    // is what the endpoint says it will send, not what it sends.
    let mut body = Vec::new();
    let read = response
        .take(MAX_RESPONSE_BYTES + 1)
        .read_to_end(&mut body)
        .map_err(|error| classify_io(error, permitted))?;
    if read as u64 > MAX_RESPONSE_BYTES {
        return Err(EgressError::ResponseTooLarge {
            limit: MAX_RESPONSE_BYTES,
        });
    }

    // The same lossy UTF-8 decode `text()` does: the `charset` feature is off,
    // so no endpoint gets to pick the encoding this process decodes with.
    Ok(String::from_utf8_lossy(&body).into_owned())
}

/// Which egress class the request will be recorded under.
pub fn class_of(plan: &E1RequestPlan) -> EgressClass {
    plan.permit().class()
}

fn build_client(
    permitted: &Origin,
    timeout: Duration,
) -> Result<reqwest::blocking::Client, EgressError> {
    let allowed = permitted.clone();
    let policy = reqwest::redirect::Policy::custom(move |attempt| {
        let same_origin = Origin::parse(attempt.url().as_str())
            .map(|origin| origin == allowed)
            .unwrap_or(false);
        if !same_origin {
            // `attempt.error` surfaces as a redirect failure rather than a
            // silent stop, so a cross-origin `302` is loud.
            return attempt.error(CrossOrigin {
                permitted: allowed.to_string(),
            });
        }
        if attempt.previous().len() >= MAX_SAME_ORIGIN_REDIRECTS {
            return attempt.stop();
        }
        attempt.follow()
    });

    reqwest::blocking::Client::builder()
        .redirect(policy)
        .timeout(timeout)
        .connect_timeout(CONNECT_TIMEOUT)
        // No proxy: a system proxy would send the request to a host the guard
        // never approved.
        .no_proxy()
        .user_agent("soul/0.1")
        .build()
        .map_err(|error| EgressError::ClientSetup(error.to_string()))
}

/// The error a refused redirect carries, so the reason survives reqwest's
/// error chain and can be recognised again in [`classify`].
#[derive(Debug)]
struct CrossOrigin {
    permitted: String,
}

impl std::fmt::Display for CrossOrigin {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "refused a redirect away from the permitted origin {}",
            self.permitted,
        )
    }
}

impl std::error::Error for CrossOrigin {}

fn classify(error: reqwest::Error, permitted: &Origin) -> EgressError {
    if error.is_redirect() || chain_contains_cross_origin(&error) {
        return EgressError::CrossOriginRedirect {
            permitted: permitted.to_string(),
        };
    }
    EgressError::Transport(redact_error(&error, permitted, false))
}

fn classify_io(error: std::io::Error, permitted: &Origin) -> EgressError {
    let detail = typed_transport_detail(&error);
    if let Some(kind) = io_transport_type(&error) {
        return EgressError::Transport(transport_description(permitted, kind, "response", detail));
    }
    // reqwest's blocking Read can wrap its typed error in an Other io::Error.
    // get_ref retains that wrapper even when source() skips directly past it.
    if let Some(inner) = error
        .get_ref()
        .and_then(|inner| inner.downcast_ref::<reqwest::Error>())
    {
        return EgressError::Transport(redact_error(inner, permitted, true));
    }
    EgressError::Transport(transport_description(
        permitted, "other", "response", detail,
    ))
}

fn io_transport_type(error: &std::io::Error) -> Option<&'static str> {
    match error.kind() {
        std::io::ErrorKind::TimedOut => Some("timeout"),
        std::io::ErrorKind::ConnectionReset => Some("reset"),
        std::io::ErrorKind::ConnectionRefused | std::io::ErrorKind::NotConnected => Some("connect"),
        _ => None,
    }
}

fn chain_contains_cross_origin(error: &reqwest::Error) -> bool {
    let mut source: Option<&(dyn std::error::Error + 'static)> = Some(error);
    while let Some(current) = source {
        if current.downcast_ref::<CrossOrigin>().is_some() {
            return true;
        }
        source = current.source();
    }
    false
}

/// Keep whatever a failing endpoint said out of Soul's own error text.
///
/// A hostile endpoint controls the error message it produces, and error
/// strings end up in logs. Only the permitted origin and the error's own
/// classification survive.
fn redact_error(error: &reqwest::Error, permitted: &Origin, response_known: bool) -> String {
    let detail = typed_transport_detail(error);
    let phase = if error.is_connect() {
        "connect"
    } else if response_known || error.is_body() || error.is_decode() {
        "response"
    } else {
        "unknown"
    };
    if error.is_timeout() {
        let kind = if error.is_connect() {
            "connect"
        } else {
            "timeout"
        };
        return transport_description(permitted, kind, phase, detail);
    }
    let mut source = std::error::Error::source(error);
    while let Some(current) = source {
        if let Some(kind) = current
            .downcast_ref::<std::io::Error>()
            .and_then(io_transport_type)
        {
            return transport_description(permitted, kind, phase, detail);
        }
        source = current.source();
    }
    // is_connect() also covers TLS handshake failures. Without a recognised
    // typed source, retain "other" rather than inventing a narrower cause.
    transport_description(permitted, "other", phase, detail)
}

fn typed_transport_detail(error: &(dyn std::error::Error + 'static)) -> &'static str {
    let mut source = Some(error);
    while let Some(current) = source {
        if let Some(error) = current.downcast_ref::<hyper::Error>() {
            if error.is_incomplete_message() {
                return "incomplete_message";
            }
            if error.is_parse_status() {
                return "http_parse_status";
            }
            if error.is_parse() {
                return "http_parse";
            }
            if error.is_closed() {
                return "channel_closed";
            }
            if error.is_canceled() {
                return "canceled";
            }
            if error.is_body_write_aborted() {
                return "body_write_aborted";
            }
            if error.is_shutdown() {
                return "shutdown";
            }
        }
        if let Some(error) = current.downcast_ref::<std::io::Error>() {
            match error.kind() {
                std::io::ErrorKind::UnexpectedEof => return "unexpected_eof",
                std::io::ErrorKind::InvalidData => return "invalid_data",
                _ => {}
            }
        }
        source = current.source();
    }
    "unknown"
}

fn transport_description(permitted: &Origin, kind: &str, phase: &str, detail: &str) -> String {
    let description = match kind {
        "timeout" => "timed out",
        "connect" => "could not connect",
        "reset" => "connection reset",
        _ => "failed",
    };
    format!("request to {permitted} {description}; phase={phase}; detail={detail}")
}

#[cfg(test)]
mod typed_transport_tests {
    use super::*;
    use std::io::Write;
    use std::net::TcpListener;
    use std::sync::mpsc;
    use std::thread::{self, JoinHandle};
    use std::time::Instant;

    const PRIVATE_PATH: &str = "synthetic-private-route";
    const PRIVATE_QUERY: &str = "synthetic-private-value";
    const PRIVATE_BODY: &str = "synthetic-private-body";
    const TEST_TIMEOUT: Duration = Duration::from_millis(300);

    #[derive(Debug)]
    struct StalledEndpoint {
        origin: Origin,
        url: String,
        release: mpsc::Sender<()>,
        worker: Option<JoinHandle<()>>,
    }

    impl StalledEndpoint {
        fn start(headers_first: bool) -> Self {
            let listener = TcpListener::bind("127.0.0.1:0").expect("bind synthetic loopback");
            listener.set_nonblocking(true).expect("bound accept wait");
            let base = format!("http://{}", listener.local_addr().unwrap());
            let origin = Origin::parse(&base).unwrap();
            let url = format!("{base}/{PRIVATE_PATH}?value={PRIVATE_QUERY}");
            let (release, receiver) = mpsc::channel();
            let worker = thread::spawn(move || {
                let deadline = Instant::now() + Duration::from_secs(3);
                let mut socket = loop {
                    match listener.accept() {
                        Ok((socket, _)) => break socket,
                        Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {
                            assert!(Instant::now() < deadline, "loopback request did not arrive");
                            thread::sleep(Duration::from_millis(5));
                        }
                        Err(error) => panic!("loopback accept failed: {error}"),
                    }
                };
                socket.set_nonblocking(false).unwrap();
                socket
                    .set_read_timeout(Some(Duration::from_secs(3)))
                    .unwrap();
                socket
                    .set_write_timeout(Some(Duration::from_secs(3)))
                    .unwrap();
                let mut request = Vec::new();
                let mut chunk = [0u8; 1024];
                while !request.windows(4).any(|bytes| bytes == b"\r\n\r\n") {
                    let read = socket.read(&mut chunk).expect("read synthetic GET headers");
                    assert!(read > 0, "synthetic GET ended before its headers");
                    request.extend_from_slice(&chunk[..read]);
                    assert!(request.len() <= 8192, "synthetic GET headers too large");
                }
                if headers_first {
                    write!(
                        socket,
                        "HTTP/1.1 200 OK\r\nContent-Length: 128\r\nConnection: close\r\n\r\n{PRIVATE_BODY}",
                    )
                    .expect("write partial synthetic response");
                    socket.flush().unwrap();
                }
                // Keep the socket open until the client observes its own deadline.
                let _ = receiver.recv_timeout(Duration::from_secs(3));
            });
            Self {
                origin,
                url,
                release,
                worker: Some(worker),
            }
        }

        fn request(&self) -> Result<reqwest::blocking::Response, reqwest::Error> {
            build_client(&self.origin, TEST_TIMEOUT)
                .expect("build loopback client")
                .get(&self.url)
                .send()
        }
    }

    impl Drop for StalledEndpoint {
        fn drop(&mut self) {
            let _ = self.release.send(());
            if let Some(worker) = self.worker.take() {
                worker.join().expect("synthetic loopback worker");
            }
        }
    }

    fn assert_private_transport(error: EgressError, origin: &Origin, kind: &str) {
        let EgressError::Transport(ref message) = error else {
            panic!("expected a transport failure");
        };
        for rendered in [error.to_string(), format!("{error:?}")] {
            for private in [PRIVATE_PATH, PRIVATE_QUERY, PRIVATE_BODY] {
                assert!(
                    !rendered.contains(private),
                    "transport output leaked private material"
                );
            }
        }
        assert_eq!(
            message.split_once("; phase=").unwrap().0,
            format!("request to {origin} {kind}")
        );
    }

    fn assert_display_has_no_transport_category(display: &str) {
        assert!(!display.contains("timed out"));
        assert!(!display.contains("timeout"));
        assert!(!display.contains("connect"));
        assert!(!display.contains("Connection"));
    }

    #[test]
    fn request_timeout_keeps_typed_category_without_leaking_url() {
        let endpoint = StalledEndpoint::start(false);
        let error = endpoint
            .request()
            .expect_err("headers must miss the deadline");
        assert!(error.is_timeout(), "fixture must produce a typed timeout");
        assert_display_has_no_transport_category(&error.to_string());
        let error = classify(error, &endpoint.origin);
        assert_eq!(error.transport_phase(), "unknown");
        assert_private_transport(error, &endpoint.origin, "timed out");
    }

    #[test]
    fn connection_failure_keeps_typed_category_without_leaking_url() {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let base = format!("http://{}", listener.local_addr().unwrap());
        let origin = Origin::parse(&base).unwrap();
        let url = format!("{base}/{PRIVATE_PATH}?value={PRIVATE_QUERY}");
        drop(listener);
        let error = build_client(&origin, Duration::from_secs(3))
            .unwrap()
            .get(url)
            .send()
            .expect_err("closed loopback listener must refuse the connection");
        assert!(
            error.is_connect(),
            "fixture must produce a typed connect failure"
        );
        assert!(!error.is_timeout(), "fixture must fail before its deadline");
        assert_display_has_no_transport_category(&error.to_string());
        assert_private_transport(classify(error, &origin), &origin, "could not connect");
    }

    #[test]
    fn response_body_timeout_keeps_wrapped_type_without_leaking_material() {
        // Characterize the actual Read error before checking the production reader.
        let endpoint = StalledEndpoint::start(true);
        let mut response = endpoint
            .request()
            .expect("receive headers before the deadline");
        let error = response
            .read_to_end(&mut Vec::new())
            .expect_err("body must stall");
        let inner = error
            .get_ref()
            .and_then(|source| source.downcast_ref::<reqwest::Error>())
            .expect("reqwest Read preserves its typed error inside io::Error");
        assert!(
            inner.is_timeout(),
            "wrapped error must retain the timeout type"
        );
        assert_display_has_no_transport_category(&error.to_string());
        drop(endpoint);

        let endpoint = StalledEndpoint::start(true);
        let response = endpoint
            .request()
            .expect("receive headers before the deadline");
        let error = read_capped(response, &endpoint.origin).expect_err("body must stall");
        assert_eq!(error.transport_phase(), "response");
        assert_private_transport(error, &endpoint.origin, "timed out");
    }

    #[test]
    fn untyped_private_error_words_do_not_invent_a_transport_category() {
        let origin = Origin::parse("http://127.0.0.1:12345").unwrap();
        let error = std::io::Error::new(
            std::io::ErrorKind::Other,
            format!("{PRIVATE_PATH} {PRIVATE_QUERY} {PRIVATE_BODY} timeout connect"),
        );
        assert_private_transport(classify_io(error, &origin), &origin, "failed");
    }

    #[test]
    fn typed_io_failures_have_safe_categories_even_when_messages_lie() {
        let origin = Origin::parse("http://127.0.0.1:12345").unwrap();
        for (kind, expected) in [
            (std::io::ErrorKind::TimedOut, "timeout"),
            (std::io::ErrorKind::ConnectionReset, "reset"),
            (std::io::ErrorKind::ConnectionRefused, "connect"),
            (std::io::ErrorKind::Other, "other"),
        ] {
            let error = classify_io(
                std::io::Error::new(kind, format!("{PRIVATE_BODY} timeout tls connect")),
                &origin,
            );
            assert_eq!(error.transport_type(), expected);
            assert!(!error.to_string().contains(PRIVATE_BODY));
        }
    }

    fn closed_response_error(reply: &[u8], read_body: bool) -> (Origin, EgressError) {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let base = format!("http://{}", listener.local_addr().unwrap());
        let origin = Origin::parse(&base).unwrap();
        let reply = reply.to_vec();
        let worker = thread::spawn(move || {
            let (mut socket, _) = listener.accept().unwrap();
            socket
                .set_read_timeout(Some(Duration::from_secs(3)))
                .unwrap();
            socket
                .set_write_timeout(Some(Duration::from_secs(3)))
                .unwrap();
            let mut request = Vec::new();
            let mut chunk = [0u8; 1024];
            let header_end = loop {
                let read = socket.read(&mut chunk).unwrap();
                assert!(read > 0, "synthetic POST ended before headers");
                request.extend_from_slice(&chunk[..read]);
                assert!(request.len() < 8192, "synthetic request too large");
                if let Some(index) = request.windows(4).position(|bytes| bytes == b"\r\n\r\n") {
                    break index + 4;
                }
            };
            let headers = std::str::from_utf8(&request[..header_end]).unwrap();
            assert!(headers.contains(PRIVATE_PATH));
            assert!(headers.contains(PRIVATE_QUERY));
            let content_length = headers
                .lines()
                .find_map(|line| {
                    let (name, value) = line.split_once(':')?;
                    name.eq_ignore_ascii_case("content-length")
                        .then(|| value.trim().parse::<usize>().unwrap())
                })
                .expect("POST content length");
            while request.len() < header_end + content_length {
                let read = socket.read(&mut chunk).unwrap();
                assert!(read > 0, "synthetic POST ended before body");
                request.extend_from_slice(&chunk[..read]);
            }
            assert_eq!(
                &request[header_end..header_end + content_length],
                PRIVATE_BODY.as_bytes()
            );
            socket.write_all(&reply).unwrap();
            socket.flush().unwrap();
            // Consume the entire request before a normal FIN, so this fixture
            // cannot accidentally turn the intended HTTP failure into a reset.
            socket.shutdown(std::net::Shutdown::Write).unwrap();
        });
        let response = build_client(&origin, Duration::from_secs(3))
            .unwrap()
            .post(format!("{base}/{PRIVATE_PATH}?value={PRIVATE_QUERY}"))
            .body(PRIVATE_BODY)
            .send();
        let error = if read_body {
            read_capped(
                response.expect("receive complete response headers"),
                &origin,
            )
            .expect_err("synthetic body is incomplete")
        } else {
            classify(
                response.expect_err("synthetic response headers are invalid"),
                &origin,
            )
        };
        worker.join().unwrap();
        (origin, error)
    }

    #[test]
    fn incomplete_headers_have_typed_detail_without_leaking_material() {
        let reply = format!("HTTP/1.1 200 OK\r\nX-Synthetic: {PRIVATE_BODY}");
        let (origin, error) = closed_response_error(reply.as_bytes(), false);
        assert_eq!(error.transport_type(), "other");
        assert_eq!(error.transport_phase(), "unknown");
        assert_eq!(error.transport_detail(), "incomplete_message");
        assert_private_transport(error, &origin, "failed");
    }

    #[test]
    fn invalid_status_has_typed_detail_without_leaking_material() {
        let reply = format!("HTTP/1.1 {PRIVATE_BODY}\r\nConnection: close\r\n\r\n");
        let (origin, error) = closed_response_error(reply.as_bytes(), false);
        assert_eq!(error.transport_phase(), "unknown");
        assert_eq!(error.transport_detail(), "http_parse_status");
        assert_private_transport(error, &origin, "failed");
    }

    #[test]
    fn invalid_header_has_typed_detail_without_leaking_material() {
        let reply = format!("HTTP/1.1 200 OK\r\nbad header: {PRIVATE_BODY}\r\n\r\n");
        let (origin, error) = closed_response_error(reply.as_bytes(), false);
        assert_eq!(error.transport_phase(), "unknown");
        assert_eq!(error.transport_detail(), "http_parse");
        assert_private_transport(error, &origin, "failed");
    }

    #[test]
    fn incomplete_body_has_typed_detail_without_leaking_material() {
        let reply = format!(
            "HTTP/1.1 200 OK\r\nContent-Length: 128\r\nConnection: close\r\n\r\n{PRIVATE_BODY}"
        );
        let (origin, error) = closed_response_error(reply.as_bytes(), true);
        assert_eq!(error.transport_phase(), "response");
        assert_eq!(error.transport_detail(), "unexpected_eof");
        assert_private_transport(error, &origin, "failed");
    }

    #[test]
    fn detail_is_allowlisted_and_legacy_phase_still_parses() {
        let legacy = EgressError::Transport("request failed; phase=response".into());
        assert_eq!(legacy.transport_detail(), "unknown");
        assert_eq!(legacy.transport_phase(), "response");
        let untrusted = EgressError::Transport(format!(
            "request failed; phase=response; detail={PRIVATE_BODY}"
        ));
        assert_eq!(untrusted.transport_detail(), "unknown");
        assert_eq!(untrusted.transport_phase(), "response");
        for (kind, detail) in [
            (std::io::ErrorKind::UnexpectedEof, "unexpected_eof"),
            (std::io::ErrorKind::InvalidData, "invalid_data"),
            (std::io::ErrorKind::Other, "unknown"),
        ] {
            let origin = Origin::parse("http://127.0.0.1:12345").unwrap();
            let error = classify_io(std::io::Error::new(kind, PRIVATE_BODY), &origin);
            assert_eq!(error.transport_detail(), detail);
            assert_private_transport(error, &origin, "failed");
        }
        assert_eq!(
            EgressError::AuthenticationHeader.transport_detail(),
            "unknown"
        );
    }

    #[test]
    fn tls_connector_timeout_is_connect_phase_not_response_timeout() {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let base = format!("https://{}", listener.local_addr().unwrap());
        let origin = Origin::parse(&base).unwrap();
        let (release, receiver) = mpsc::channel();
        let worker = thread::spawn(move || {
            let (mut socket, _) = listener.accept().unwrap();
            socket
                .set_read_timeout(Some(Duration::from_secs(3)))
                .unwrap();
            let mut handshake = [0u8; 1];
            assert!(socket.read(&mut handshake).unwrap() > 0);
            let _ = receiver.recv_timeout(Duration::from_secs(3));
        });
        let raw = reqwest::blocking::Client::builder()
            .no_proxy()
            .connect_timeout(TEST_TIMEOUT)
            .timeout(Duration::from_secs(2))
            .build()
            .unwrap()
            .get(format!("{base}/{PRIVATE_PATH}?q={PRIVATE_QUERY}"))
            .send()
            .expect_err("synthetic TLS peer never completes its handshake");
        let _ = release.send(());
        worker.join().unwrap();
        assert!(
            raw.is_connect(),
            "fixture must retain connector phase evidence"
        );
        assert!(
            raw.is_timeout(),
            "fixture must retain typed timeout evidence"
        );
        let error = classify(raw, &origin);
        assert_eq!(error.transport_type(), "connect");
        assert_eq!(error.transport_phase(), "connect");
        assert!(!error.to_string().contains(PRIVATE_PATH));
    }
}
