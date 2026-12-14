//! The two layers that have something to say about every response.
//!
//! Both of them are about what surrounds an answer rather than what it is: the headers
//! the operator asked to be present, and the record of the exchange having happened.

use std::pin::Pin;
use std::task::{Context, Poll};
use std::time::Instant;

use axum::{
    body::Body,
    extract::{Request, State},
    http::{header, HeaderMap, StatusCode},
    middleware::Next,
    response::Response,
};
use bytes::Bytes;
use http_body::{Body as HttpBody, Frame, SizeHint};

use crate::{config::MiniserveConfigRef, conn::peer_ip};

/// Adds the `--header` values, without displacing anything already there.
///
/// A header miniserve itself decided is the more informed answer — a file's own
/// `content-type` outranks a blanket one — so these fill gaps rather than overwrite.
/// The same reasoning applies among the values themselves: where two `--header`
/// arguments name the same header, the first has already filled the gap by the time
/// the second is considered.
pub async fn default_headers_layer(
    State(conf): State<MiniserveConfigRef>,
    req: Request,
    next: Next,
) -> Response {
    let mut res = next.run(req).await;

    for (name, value) in conf.header.iter().flatten() {
        if !is_settable(name, &res) {
            continue;
        }
        if !res.headers().contains_key(name) {
            res.headers_mut().insert(name, value.clone());
        }
    }

    res
}

/// Whether a header is one an operator gets to fill in on this response.
///
/// Three of them describe how the response is put on the connection rather than what it
/// says, and so are not the operator's to decide. Whether the connection lives on
/// afterwards is settled per connection, and never taken from a configured value at all.
/// The two that delimit the body are taken while the body's length is known — either would
/// contradict the length that is actually sent, and a response that contradicts its own
/// framing is one no client can read.
fn is_settable(name: &header::HeaderName, res: &Response) -> bool {
    if name == header::CONNECTION {
        return false;
    }
    if name == header::CONTENT_LENGTH || name == header::TRANSFER_ENCODING {
        return !length_is_settled(res);
    }

    true
}

/// Whether this response will go out with its length declared.
///
/// A body whose size is known is measured and announced, so the length counts as settled
/// even while the header is not on the response yet — and a body that reads from a file is
/// such a body without being able to say so, having only a length its headers already
/// carry. What is left is the response that describes a body without sending one, which is
/// framed with no length at all: there the gap is real, and a value of the operator's
/// fills it.
fn length_is_settled(res: &Response) -> bool {
    res.headers().contains_key(header::CONTENT_LENGTH) || res.body().size_hint().exact().is_some()
}

/// Logs one line per request, once the response body has been delivered in full.
///
/// The line is written when the body is dropped rather than when the response is
/// returned, so a slow download is reported with the time it actually took and the
/// number of bytes that actually went out.
pub async fn access_log_layer(req: Request, next: Next) -> Response {
    let record = Record::new(&req);

    let res = next.run(req).await;
    let (parts, body) = res.into_parts();

    // A body of declared length is reported at that length even when it is not sent,
    // which is what makes a `HEAD` log the size of the file it asked about.
    let declared = parts
        .headers
        .get(header::CONTENT_LENGTH)
        .and_then(|value| value.to_str().ok())
        .and_then(|value| value.parse::<u64>().ok());

    let logged = Logged {
        inner: body,
        status: parts.status,
        declared,
        counted: 0,
        record,
    };

    Response::from_parts(parts, Body::new(logged))
}

/// Everything the log line needs that is known before the response exists.
struct Record {
    peer: String,
    request_line: String,
    referer: String,
    user_agent: String,
    start: Instant,
}

impl Record {
    fn new(req: &Request) -> Self {
        Self {
            // The address the connection came from, not the one a forwarding header
            // claims: this is a record of what happened, and what happened is a
            // connection from a peer.
            peer: peer_ip(req).unwrap_or_else(|| "-".to_owned()),
            request_line: format!("{} {} {:?}", req.method(), req.uri(), req.version()),
            referer: header_or_dash(req.headers(), header::REFERER),
            user_agent: header_or_dash(req.headers(), header::USER_AGENT),
            start: Instant::now(),
        }
    }
}

/// A header's value, or `-` for one that is absent or unreadable.
fn header_or_dash(headers: &HeaderMap, name: header::HeaderName) -> String {
    headers
        .get(name)
        .and_then(|value| value.to_str().ok())
        .unwrap_or("-")
        .to_owned()
}

/// A response body that counts what passes through it and logs once it is done.
struct Logged {
    inner: Body,
    status: StatusCode,
    declared: Option<u64>,
    counted: u64,
    record: Record,
}

impl HttpBody for Logged {
    type Data = Bytes;
    type Error = axum::Error;

    fn poll_frame(
        self: Pin<&mut Self>,
        cx: &mut Context<'_>,
    ) -> Poll<Option<Result<Frame<Self::Data>, Self::Error>>> {
        let this = self.get_mut();
        let polled = Pin::new(&mut this.inner).poll_frame(cx);

        if let Poll::Ready(Some(Ok(frame))) = &polled {
            if let Some(data) = frame.data_ref() {
                this.counted += data.len() as u64;
            }
        }

        polled
    }

    fn size_hint(&self) -> SizeHint {
        self.inner.size_hint()
    }

    fn is_end_stream(&self) -> bool {
        self.inner.is_end_stream()
    }
}

impl Drop for Logged {
    fn drop(&mut self) {
        log::info!(
            "{} \"{}\" {} {} \"{}\" \"{}\" {:.6}",
            self.record.peer,
            self.record.request_line,
            self.status.as_u16(),
            self.declared.unwrap_or(self.counted),
            self.record.referer,
            self.record.user_agent,
            self.record.start.elapsed().as_secs_f64(),
        );
    }
}
