//! What a request says about how it reached us.
//!
//! A miniserve behind a reverse proxy still has to print URLs its clients can use, so
//! the scheme and host come from the forwarding headers when they are present and fall
//! back to the connection itself when they are not.

use std::{
    future::Future,
    io,
    net::SocketAddr,
    pin::Pin,
    task::{ready, Context, Poll},
    time::Duration,
};

use axum::http::{
    header::{HeaderMap, FORWARDED, HOST},
    Uri,
};
use axum_server::accept::Accept;
use futures_util::{future::MapOk, TryFutureExt};
use tokio::{
    io::{AsyncRead, AsyncWrite, ReadBuf},
    time::{Instant, Sleep},
};

/// The scheme and host a request believes it arrived on.
#[derive(Clone, Debug)]
pub struct ConnectionInfo {
    scheme: String,
    host: String,
}

impl ConnectionInfo {
    /// Reads the forwarding headers, falling back to the request target, then to `peer`
    /// and the listener's scheme.
    pub fn new(headers: &HeaderMap, uri: &Uri, peer: Option<SocketAddr>, tls: bool) -> Self {
        let forwarded = headers
            .get(FORWARDED)
            .and_then(|v| v.to_str().ok())
            .map(parse_forwarded)
            .unwrap_or_default();

        let scheme = forwarded
            .proto
            .or_else(|| first_header(headers, "x-forwarded-proto"))
            .unwrap_or_else(|| if tls { "https".to_owned() } else { "http".to_owned() });

        let host = forwarded
            .host
            .or_else(|| first_header(headers, "x-forwarded-host"))
            .or_else(|| {
                headers
                    .get(HOST)
                    .and_then(|v| v.to_str().ok())
                    .map(str::to_owned)
            })
            // Which host a client asked for is not always a header: over HTTP/2 it is part
            // of the request target instead, and the target is where it has to be read
            // from. Consulted after `Host` so that a request carrying both is answered
            // about the one it named in the header, as it was before.
            .or_else(|| uri.authority().map(|authority| authority.to_string()))
            // Nothing said anything about a host, so the only one left to name is the
            // address this arrived on.
            .or_else(|| peer.map(|addr| addr.to_string()))
            .unwrap_or_default();

        Self { scheme, host }
    }

    #[cfg(test)]
    pub fn scheme(&self) -> &str {
        &self.scheme
    }

    pub fn host(&self) -> &str {
        &self.host
    }

    /// Rebuilds `path_and_query` as an absolute URI, for the wget footer and the QR code.
    ///
    /// This can fail: the scheme and host may have come straight from a header, and a
    /// header value is not necessarily something a URI can hold.
    pub fn absolute_uri(&self, path_and_query: &str) -> Result<Uri, axum::http::Error> {
        Uri::builder()
            .scheme(self.scheme.as_str())
            .authority(self.host.as_str())
            .path_and_query(path_and_query)
            .build()
    }
}

/// The address the connection itself came from, whatever the request claims about it.
///
/// This is absent only if the listener did not report one, which in practice it always
/// does; the fallback exists because the address travels as a request extension and an
/// extension is by nature optional.
pub fn peer_addr(extensions: &axum::http::Extensions) -> Option<SocketAddr> {
    extensions
        .get::<axum::extract::ConnectInfo<SocketAddr>>()
        .map(|info| info.0)
}

/// The peer's address without its port, as the access log writes it.
pub fn peer_ip(req: &axum::extract::Request) -> Option<String> {
    peer_addr(req.extensions()).map(|addr| addr.ip().to_string())
}

/// How long a connection may sit without saying anything.
///
/// Five seconds, applied both to a client that has not yet managed a whole request and
/// to one that has been answered and gone quiet.
const IDLE: Duration = Duration::from_secs(5);

/// The answer to a client that opened a connection and never finished asking anything.
const TIMED_OUT: &[u8] = b"HTTP/1.1 408 Request Timeout\r\ncontent-length: 0\r\nconnection: close\r\n\r\n";

/// Puts a clock on every accepted connection.
///
/// Wrap whichever acceptor does the real work, so that the clock counts the bytes a
/// client actually sent us rather than, under TLS, the handshake underneath them.
#[derive(Clone, Copy, Debug)]
pub struct Timed<A>(pub A);

impl<A, I, S> Accept<I, S> for Timed<A>
where
    A: Accept<I, S>,
{
    type Stream = Idle<A::Stream>;
    type Service = A::Service;
    type Future = MapOk<A::Future, fn((A::Stream, A::Service)) -> (Self::Stream, Self::Service)>;

    fn accept(&self, stream: I, service: S) -> Self::Future {
        self.0.accept(stream, service).map_ok(|(stream, service)| {
            (Idle::new(stream), service)
        })
    }
}

/// What the clock is waiting for.
#[derive(Clone, Copy)]
enum Phase {
    /// Nothing has been answered yet, so a whole request has [`IDLE`] to arrive.
    First,
    /// Something has been answered and the client has gone quiet.
    Quiet,
    /// Something has been answered and the client has started speaking again.
    ///
    /// No clock runs here: a request that has begun to arrive is given as long as it
    /// likes to finish, which is what the server this replaces did.
    Speaking,
    /// The clock ran out with nothing answered, and the 408 is on its way out.
    Refusing { sent: usize },
}

/// A stream that stops being readable once the client has been quiet for too long.
///
/// The timeout lives here, below the HTTP implementation, because that is the only place
/// where "the client has said nothing at all" can be told apart from "the client is
/// halfway through a sentence". Running out of time reads as end-of-stream, which the
/// layer above turns into a closed connection; the one case that also gets an answer is
/// a connection that never managed a whole request, since there a 408 is the answer.
pub struct Idle<S> {
    inner: S,
    /// Boxed to keep `Self: Unpin`, which is what lets the polls below project by hand.
    sleep: Pin<Box<Sleep>>,
    phase: Phase,
}

impl<S> Idle<S> {
    fn new(inner: S) -> Self {
        Self {
            inner,
            sleep: Box::pin(tokio::time::sleep(IDLE)),
            phase: Phase::First,
        }
    }

    /// Notes that we have just written, so the clock now measures the client's silence.
    fn answered(&mut self) {
        self.phase = Phase::Quiet;
        self.sleep.as_mut().reset(Instant::now() + IDLE);
    }
}

impl<S: AsyncRead + AsyncWrite + Unpin> AsyncRead for Idle<S> {
    fn poll_read(
        self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        buf: &mut ReadBuf<'_>,
    ) -> Poll<io::Result<()>> {
        let this = self.get_mut();

        // Once the 408 is out the stream is finished, whatever else the client sends.
        if let Phase::Refusing { .. } = this.phase {
            ready!(this.refuse(cx))?;
            return Poll::Ready(Ok(()));
        }

        let before = buf.filled().len();
        match Pin::new(&mut this.inner).poll_read(cx, buf) {
            Poll::Ready(result) => {
                if buf.filled().len() > before {
                    if let Phase::Quiet = this.phase {
                        this.phase = Phase::Speaking;
                    }
                }
                Poll::Ready(result)
            }
            Poll::Pending => {
                match this.phase {
                    Phase::Speaking => return Poll::Pending,
                    Phase::Refusing { .. } => unreachable!("handled above"),
                    Phase::First | Phase::Quiet => {}
                }

                if this.sleep.as_mut().poll(cx).is_pending() {
                    return Poll::Pending;
                }

                match this.phase {
                    // Answered once already, so the client is simply done with us and
                    // the connection closes without further comment.
                    Phase::Quiet => Poll::Ready(Ok(())),
                    _ => {
                        this.phase = Phase::Refusing { sent: 0 };
                        ready!(this.refuse(cx))?;
                        Poll::Ready(Ok(()))
                    }
                }
            }
        }
    }
}

impl<S: AsyncWrite + Unpin> Idle<S> {
    /// Pushes out the 408, resuming where an earlier attempt left off.
    ///
    /// Ends in the `sent == len` state whatever happens, so that a stream polled again
    /// after this returns tries to flush at most once more and never rewrites the answer.
    fn refuse(&mut self, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        let done = Phase::Refusing {
            sent: TIMED_OUT.len(),
        };

        while let Phase::Refusing { sent } = self.phase {
            if sent == TIMED_OUT.len() {
                // A failed flush is the client's problem, not ours.
                return Pin::new(&mut self.inner).poll_flush(cx).map(|_| Ok(()));
            }
            match ready!(Pin::new(&mut self.inner).poll_write(cx, &TIMED_OUT[sent..])) {
                Ok(0) => self.phase = done,
                Ok(n) => self.phase = Phase::Refusing { sent: sent + n },
                // The client is gone; it will not be told what it missed.
                Err(_) => self.phase = done,
            }
        }

        Poll::Ready(Ok(()))
    }
}

impl<S: AsyncWrite + Unpin> AsyncWrite for Idle<S> {
    fn poll_write(
        self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        buf: &[u8],
    ) -> Poll<io::Result<usize>> {
        let this = self.get_mut();
        let written = ready!(Pin::new(&mut this.inner).poll_write(cx, buf))?;
        this.answered();
        Poll::Ready(Ok(written))
    }

    fn poll_write_vectored(
        self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        bufs: &[io::IoSlice<'_>],
    ) -> Poll<io::Result<usize>> {
        let this = self.get_mut();
        let written = ready!(Pin::new(&mut this.inner).poll_write_vectored(cx, bufs))?;
        this.answered();
        Poll::Ready(Ok(written))
    }

    fn is_write_vectored(&self) -> bool {
        self.inner.is_write_vectored()
    }

    fn poll_flush(self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        Pin::new(&mut self.get_mut().inner).poll_flush(cx)
    }

    fn poll_shutdown(self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        Pin::new(&mut self.get_mut().inner).poll_shutdown(cx)
    }
}

/// The fields of a `Forwarded` header that we care about.
#[derive(Default)]
struct Forwarded {
    proto: Option<String>,
    host: Option<String>,
}

/// Reads the first value of each field in a `Forwarded` header (RFC 7239).
///
/// The first value wins because the leftmost element is the one closest to the client.
fn parse_forwarded(value: &str) -> Forwarded {
    let mut out = Forwarded::default();

    for pair in value.split(';').flat_map(|part| part.split(',')) {
        let Some((name, val)) = pair.split_once('=') else {
            continue;
        };
        let val = val.trim().trim_matches('"');
        if val.is_empty() {
            continue;
        }

        let slot = match name.trim().to_ascii_lowercase().as_str() {
            "proto" => &mut out.proto,
            "host" => &mut out.host,

            _ => continue,
        };
        slot.get_or_insert_with(|| val.to_owned());
    }

    out
}

/// The first comma-separated value of a header, which is the one closest to the client.
fn first_header(headers: &HeaderMap, name: &str) -> Option<String> {
    let value = headers.get(name)?.to_str().ok()?;
    let first = value.split(',').next()?.trim();
    (!first.is_empty()).then(|| first.to_owned())
}

#[cfg(test)]
mod tests {
    use super::*;
    use pretty_assertions::assert_eq;
    use rstest::rstest;

    fn headers(pairs: &[(&str, &str)]) -> HeaderMap {
        let mut headers = HeaderMap::new();
        for (name, value) in pairs {
            headers.append(
                axum::http::HeaderName::from_bytes(name.as_bytes()).unwrap(),
                value.parse().unwrap(),
            );
        }
        headers
    }

    #[rstest]
    #[case(&[], "http", "127.0.0.1:1234")]
    #[case(&[("host", "example.com:9999")], "http", "example.com:9999")]
    #[case(&[("x-forwarded-proto", "https")], "https", "127.0.0.1:1234")]
    #[case(&[("x-forwarded-host", "fwd.example")], "http", "fwd.example")]
    #[case(&[("forwarded", "host=f.example;proto=https")], "https", "f.example")]
    // The forwarding headers outrank `Host`.
    #[case(&[("host", "h"), ("x-forwarded-host", "x")], "http", "x")]
    #[case(&[("host", "h"), ("forwarded", "host=f"), ("x-forwarded-host", "x")], "http", "f")]
    // The leftmost element of a list is the one closest to the client.
    #[case(&[("x-forwarded-host", "first, second")], "http", "first")]
    #[case(&[("forwarded", "host=a, host=b")], "http", "a")]
    // A quoted value and odd spacing are both fine.
    #[case(&[("forwarded", "proto=\"https\"; host=\"q.example\"")], "https", "q.example")]
    // Junk falls back rather than propagating.
    #[case(&[("forwarded", "garbage")], "http", "127.0.0.1:1234")]
    #[case(&[("x-forwarded-host", "")], "http", "127.0.0.1:1234")]
    fn scheme_and_host(
        #[case] pairs: &[(&str, &str)],
        #[case] scheme: &str,
        #[case] host: &str,
    ) {
        let peer = Some("127.0.0.1:1234".parse().unwrap());
        let info = ConnectionInfo::new(&headers(pairs), &origin_form(), peer, false);
        assert_eq!(info.scheme(), scheme);
        assert_eq!(info.host(), host);
    }

    /// A request target as HTTP/1.1 sends it: a path, naming no host.
    fn origin_form() -> Uri {
        Uri::from_static("/")
    }

    #[test]
    fn tls_changes_only_the_fallback() {
        let peer = Some("127.0.0.1:1234".parse().unwrap());
        let uri = origin_form();
        assert_eq!(
            ConnectionInfo::new(&HeaderMap::new(), &uri, peer, true).scheme(),
            "https"
        );
        let forced = headers(&[("x-forwarded-proto", "http")]);
        assert_eq!(
            ConnectionInfo::new(&forced, &uri, peer, true).scheme(),
            "http"
        );
    }

    /// Over HTTP/2 the host arrives in the request target rather than in a header.
    #[rstest]
    // Nothing else names one, so the target does.
    #[case(&[], "h2.example:8080")]
    // A `Host` names one, and it is the one the client wrote out.
    #[case(&[("host", "hdr.example")], "hdr.example")]
    // So does a forwarding header, which outranks both.
    #[case(&[("x-forwarded-host", "fwd.example")], "fwd.example")]
    fn authority_from_request_target(#[case] pairs: &[(&str, &str)], #[case] host: &str) {
        let uri = Uri::from_static("https://h2.example:8080/dira/");
        let peer = Some("127.0.0.1:1234".parse().unwrap());
        let info = ConnectionInfo::new(&headers(pairs), &uri, peer, true);
        assert_eq!(info.host(), host);
    }

    #[test]
    fn absolute_uri_round_trip() {
        let info = ConnectionInfo::new(
            &headers(&[("host", "example.com:9999")]),
            &origin_form(),
            None,
            false,
        );
        assert_eq!(
            info.absolute_uri("/dira/?raw=true").unwrap().to_string(),
            "http://example.com:9999/dira/?raw=true"
        );

        // A host that cannot be an authority is reported rather than papered over.
        let bad = ConnectionInfo::new(
            &headers(&[("host", "has space")]),
            &origin_form(),
            None,
            false,
        );
        assert!(bad.absolute_uri("/").is_err());
    }
}
