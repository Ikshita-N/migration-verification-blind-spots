//! Serving a single file over HTTP: content typing, validators, and byte ranges.
//!
//! This is miniserve's own static-file responder. Everything it emits is derived from
//! the file's metadata and the request headers, so a file's identity on the wire
//! (`ETag`, `Last-Modified`) tracks the file as it is on disk right now.

use std::io;
use std::path::Path;
use std::time::{SystemTime, UNIX_EPOCH};

use axum::{
    body::Body,
    http::{
        header::{self, HeaderMap, HeaderValue},
        Method, StatusCode,
    },
    response::{IntoResponse, Response},
};
use tokio::fs::File;
use tokio_util::io::ReaderStream;

/// The MIME types miniserve declares as UTF-8.
///
/// Only these six get a `charset=utf-8` parameter. It is a fixed list rather than a
/// rule about `text/*`, because that is what browsers were promised historically:
/// `text/markdown` and friends are served without a charset.
const UTF8_TYPES: &[(&str, &str)] = &[
    ("text", "plain"),
    ("text", "html"),
    ("text", "css"),
    ("text", "csv"),
    ("text", "tab-separated-values"),
    ("application", "javascript"),
];

/// The `application/*` subtypes browsers can display, so they are shown rather than
/// downloaded. Every other `application/*` subtype is sent as an attachment.
const INLINE_APPLICATION_SUBTYPES: &[&str] = &["javascript", "json", "wasm", "xhtml+xml"];

/// Everything a response says *about* a file, as opposed to its contents.
///
/// Kept apart from the open handle so that the headers a file produces can be worked
/// out (and tested) without touching a filesystem.
#[derive(Clone, Debug)]
pub struct FileMeta {
    /// The name shown to the client, taken from the path on disk.
    name: String,
    len: u64,
    modified: Option<SystemTime>,
    /// Inode, when the platform has one; part of the `ETag` so that replacing a file
    /// with a same-sized, same-mtime copy still invalidates caches.
    #[cfg(unix)]
    inode: u64,
}

impl FileMeta {
    fn new(name: String, metadata: &std::fs::Metadata) -> Self {
        Self {
            name,
            len: metadata.len(),
            modified: metadata.modified().ok(),
            #[cfg(unix)]
            inode: {
                use std::os::unix::fs::MetadataExt;
                metadata.ino()
            },
        }
    }

    /// The `ETag` for this file: inode, size and modification time.
    fn etag(&self) -> Option<String> {
        let duration = self.modified?.duration_since(UNIX_EPOCH).ok()?;

        #[cfg(unix)]
        let etag = format!(
            "\"{:x}:{:x}:{:x}:{:x}\"",
            self.inode,
            self.len,
            duration.as_secs(),
            duration.subsec_nanos()
        );
        #[cfg(not(unix))]
        let etag = format!(
            "\"{:x}:{:x}:{:x}\"",
            self.len,
            duration.as_secs(),
            duration.subsec_nanos()
        );

        Some(etag)
    }

    /// Guesses the content type from the file extension.
    fn mime(&self) -> mime::Mime {
        mime_guess::from_path(&self.name).first_or_octet_stream()
    }

    /// The content type as sent, with a charset where miniserve declares one.
    fn content_type(&self) -> HeaderValue {
        let mime = self.mime();
        let is_utf8 = UTF8_TYPES
            .iter()
            .any(|(top, sub)| mime.type_() == *top && mime.subtype() == *sub);

        let rendered = if is_utf8 {
            format!("{}; charset=utf-8", mime.essence_str())
        } else {
            mime.essence_str().to_owned()
        };

        HeaderValue::from_str(&rendered)
            .unwrap_or_else(|_| HeaderValue::from_static("application/octet-stream"))
    }

    /// Whether the browser should display this type or download it.
    fn is_inline(&self) -> bool {
        let mime = self.mime();
        match mime.type_().as_str() {
            "image" | "text" | "audio" | "video" => true,
            "application" => INLINE_APPLICATION_SUBTYPES.contains(&mime.subtype().as_str()),
            _ => false,
        }
    }

    /// `Content-Disposition`, naming the file for the client.
    fn content_disposition(&self) -> HeaderValue {
        let kind = if self.is_inline() {
            "inline"
        } else {
            "attachment"
        };

        let mut rendered = format!("{kind}; filename=\"{}\"", escape_quoted(&self.name));

        // A non-ASCII name cannot be expressed by `filename` alone, so it is also
        // sent in the encoded form from RFC 5987 for clients that understand it.
        if !self.name.is_ascii() {
            rendered.push_str("; filename*=UTF-8''");
            rendered.push_str(&encode_ext_value(&self.name));
        }

        HeaderValue::from_str(&rendered)
            .unwrap_or_else(|_| HeaderValue::from_static("attachment"))
    }

    /// The headers that describe the file itself, and so travel with every answer
    /// about it — including the ones that carry no body.
    fn describing_headers(&self) -> HeaderMap {
        let mut headers = HeaderMap::new();
        headers.insert(header::CONTENT_TYPE, self.content_type());
        headers.insert(header::CONTENT_DISPOSITION, self.content_disposition());
        if let Some(etag) = self.etag() {
            if let Ok(value) = HeaderValue::from_str(&etag) {
                headers.insert(header::ETAG, value);
            }
        }
        if let Some(modified) = self.modified {
            if let Ok(value) = HeaderValue::from_str(&httpdate::fmt_http_date(modified)) {
                headers.insert(header::LAST_MODIFIED, value);
            }
        }
        headers.insert(header::ACCEPT_RANGES, HeaderValue::from_static("bytes"));
        headers
    }
}

/// A file that is ready to be turned into a response.
pub struct FileResponse {
    file: File,
    meta: FileMeta,
}

impl FileResponse {
    /// Opens `path` and reads the metadata the response depends on.
    pub async fn open(path: impl AsRef<Path>) -> io::Result<Self> {
        let path = path.as_ref();
        let file = File::open(path).await?;
        let metadata = file.metadata().await?;

        // A directory opens successfully on Unix but cannot be read as a body.
        if metadata.is_dir() {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "path is a directory",
            ));
        }

        let name = path
            .file_name()
            .map(|n| n.to_string_lossy().into_owned())
            .unwrap_or_default();

        Ok(Self {
            file,
            meta: FileMeta::new(name, &metadata),
        })
    }

    /// Builds the response for `req_headers`, applying validators and any byte range.
    pub async fn into_response(self, method: &Method, req_headers: &HeaderMap) -> Response {
        let mut res = self.build(method, req_headers).await;

        // The body came from a file, and a file can still be asked for by the byte even
        // if this particular answer has been re-encoded on the way out.
        res.extensions_mut().insert(crate::compress::Seekable);

        // A range that was met is an offset into the stored bytes, so what went out is
        // what is stored — whether or not any of it was sent. A range that could not be
        // met is an error page like any other, and is encoded like one.
        let met = req_headers.contains_key(header::RANGE)
            && res.extensions().get::<crate::compress::Unsatisfiable>().is_none();
        if met {
            res.extensions_mut().insert(crate::compress::Verbatim);
        }

        res
    }

    /// Builds the response, in the order the range and the validators are answered in.
    ///
    /// The range is settled first: a range that cannot be met is the whole answer, and
    /// beats any conditional the request also carried. A range that can be met describes
    /// itself in `Content-Range` before the validators get their say, which is why a
    /// conditional request that names a range is answered with the range it asked about
    /// even though nothing is sent.
    async fn build(self, method: &Method, req_headers: &HeaderMap) -> Response {
        let Self { file, meta } = self;
        let mut headers = meta.describing_headers();

        let (start, end) = match parse_range(req_headers, meta.len) {
            RangeOutcome::None => (0, meta.len.saturating_sub(1)),
            RangeOutcome::Satisfiable { start, end } => (start, end),
            RangeOutcome::Unsatisfiable => {
                let mut res = (StatusCode::RANGE_NOT_SATISFIABLE, headers).into_response();
                // The length goes out as `Content-Range` further out; see the type.
                res.extensions_mut()
                    .insert(crate::compress::Unsatisfiable(meta.len));
                return res;
            }
        };

        let ranged = req_headers.contains_key(header::RANGE);
        let length = if meta.len == 0 { 0 } else { end - start + 1 };

        if ranged {
            headers.insert(
                header::CONTENT_RANGE,
                HeaderValue::from_str(&format!("bytes {start}-{end}/{}", meta.len))
                    .expect("a byte range is always a valid header value"),
            );
        }

        match evaluate_preconditions(req_headers, meta.etag().as_deref(), meta.modified) {
            Precondition::Failed => {
                return (StatusCode::PRECONDITION_FAILED, headers).into_response()
            }
            // A validator response describes the cached entity, so it must not claim
            // a length for a body it does not send.
            Precondition::NotModified => {
                return (StatusCode::NOT_MODIFIED, headers, Body::new(NoBody)).into_response()
            }
            Precondition::Proceed => {}
        }

        headers.insert(
            header::CONTENT_LENGTH,
            HeaderValue::from_str(&length.to_string())
                .expect("a byte count is always a valid header value"),
        );

        // A partial response is only partial when it leaves something out.
        let status = if ranged && !(start == 0 && length == meta.len) {
            StatusCode::PARTIAL_CONTENT
        } else {
            StatusCode::OK
        };

        // A HEAD is answered with the body attached and dropped by the HTTP layer
        // rather than left off here, so that everything downstream — compression above
        // all — sees the same response it would have seen for a GET. Leaving the body
        // off would show through as a `HEAD` that declines to say how it would have
        // been encoded.
        let _ = method;

        let body = match read_range(file, start, length).await {
            Ok(body) => body,
            Err(err) => {
                log::error!("Failed to read {}: {err}", meta.name);
                return StatusCode::INTERNAL_SERVER_ERROR.into_response();
            }
        };

        (status, headers, body).into_response()
    }
}

/// An empty body that declines to say it is empty.
///
/// A `304` describes a body it does not send, so it must not carry a length — and the
/// length in a response is put there on the way out by whoever can see how long the body
/// is. Reporting no exact size keeps that from happening, while ending the stream
/// immediately keeps the answer from being framed as one that runs until the connection
/// closes. A `HEAD` is answered with this for the same reason, once whatever the body had
/// to say about itself has been said.
pub struct NoBody;

impl http_body::Body for NoBody {
    type Data = bytes::Bytes;
    type Error = std::convert::Infallible;

    fn poll_frame(
        self: std::pin::Pin<&mut Self>,
        _cx: &mut std::task::Context<'_>,
    ) -> std::task::Poll<Option<Result<http_body::Frame<Self::Data>, Self::Error>>> {
        std::task::Poll::Ready(None)
    }

    fn is_end_stream(&self) -> bool {
        true
    }

    fn size_hint(&self) -> http_body::SizeHint {
        http_body::SizeHint::default()
    }
}

/// Streams `length` bytes of `file` starting at `start`.
async fn read_range(mut file: File, start: u64, length: u64) -> io::Result<Body> {
    if start != 0 {
        use tokio::io::AsyncSeekExt;
        file.seek(io::SeekFrom::Start(start)).await?;
    }

    let stream = ReaderStream::new(tokio::io::AsyncReadExt::take(file, length));
    Ok(Body::from_stream(stream))
}

/// Escapes a filename for the quoted-string form of a header parameter.
fn escape_quoted(name: &str) -> String {
    let mut out = String::with_capacity(name.len());
    for c in name.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            // Control characters cannot appear in a header value at all.
            c if (c as u32) < 0x20 || c as u32 == 0x7f => {
                let mut buf = [0u8; 4];
                for byte in c.encode_utf8(&mut buf).as_bytes() {
                    out.push_str(&format!("%{byte:02X}"));
                }
            }
            c => out.push(c),
        }
    }
    out
}

/// Percent-encodes a filename for the `filename*` form (RFC 5987 `ext-value`).
fn encode_ext_value(name: &str) -> String {
    /// The characters RFC 5987 allows to stand for themselves.
    fn is_attr_char(byte: u8) -> bool {
        byte.is_ascii_alphanumeric()
            || matches!(
                byte,
                b'!' | b'#' | b'$' | b'&' | b'+' | b'-' | b'.' | b'^' | b'_' | b'`' | b'|' | b'~'
            )
    }

    let mut out = String::with_capacity(name.len());
    for &byte in name.as_bytes() {
        if is_attr_char(byte) {
            out.push(byte as char);
        } else {
            out.push_str(&format!("%{byte:02X}"));
        }
    }
    out
}

/// What the request's conditional headers say should happen.
enum Precondition {
    Proceed,
    NotModified,
    Failed,
}

/// Applies the request's conditional headers in the order RFC 9110 lays out.
///
/// `If-Match` and `If-Unmodified-Since` guard against acting on a stale entity and so
/// are answered with a failure; `If-None-Match` and `If-Modified-Since` ask whether a
/// cached copy is still good and so are answered with "not modified". An unparseable
/// date is treated as no date at all rather than as a failure.
fn evaluate_preconditions(
    headers: &HeaderMap,
    etag: Option<&str>,
    modified: Option<SystemTime>,
) -> Precondition {
    if let Some(if_match) = headers.get(header::IF_MATCH).and_then(|v| v.to_str().ok()) {
        if !etag_matches(if_match, etag, false) {
            return Precondition::Failed;
        }
    } else if let (Some(since), Some(modified)) =
        (header_date(headers, header::IF_UNMODIFIED_SINCE), modified)
    {
        if seconds(modified) > seconds(since) {
            return Precondition::Failed;
        }
    }

    if let Some(if_none_match) = headers
        .get(header::IF_NONE_MATCH)
        .and_then(|v| v.to_str().ok())
    {
        return if etag_matches(if_none_match, etag, true) {
            Precondition::NotModified
        } else {
            // An explicit etag question has been answered; the date is not consulted.
            Precondition::Proceed
        };
    }

    if let (Some(since), Some(modified)) =
        (header_date(headers, header::IF_MODIFIED_SINCE), modified)
    {
        if seconds(modified) <= seconds(since) {
            return Precondition::NotModified;
        }
    }

    Precondition::Proceed
}

/// Whole seconds since the epoch, the resolution HTTP dates carry.
fn seconds(time: SystemTime) -> u64 {
    time.duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

/// Parses an HTTP-date header, ignoring values that are not one.
fn header_date(headers: &HeaderMap, name: header::HeaderName) -> Option<SystemTime> {
    let value = headers.get(name)?.to_str().ok()?;
    httpdate::parse_http_date(value).ok()
}

/// Matches an entity tag against an `If-Match`/`If-None-Match` list.
///
/// `weak` selects the weak comparison `If-None-Match` uses, where a `W/` prefix on
/// either side is ignored.
fn etag_matches(list: &str, etag: Option<&str>, weak: bool) -> bool {
    let list = list.trim();
    if list == "*" {
        // `*` asks whether the entity exists at all, and it does.
        return true;
    }

    let Some(etag) = etag else { return false };

    list.split(',').any(|candidate| {
        let candidate = candidate.trim();
        if weak {
            candidate.strip_prefix("W/").unwrap_or(candidate) == etag
        } else {
            candidate == etag
        }
    })
}

/// The result of looking for a byte range in the request.
enum RangeOutcome {
    None,
    Satisfiable { start: u64, end: u64 },
    Unsatisfiable,
}

/// Reads the `Range` header.
///
/// Only the first range of a list is served: a multipart range response is more work
/// for every client than it saves, and a single range is what clients actually ask
/// for. A range that falls outside the file is reported as unsatisfiable so the client
/// learns the real length instead of silently getting the wrong bytes.
fn parse_range(headers: &HeaderMap, len: u64) -> RangeOutcome {
    let Some(value) = headers.get(header::RANGE) else {
        return RangeOutcome::None;
    };
    let Ok(value) = value.to_str() else {
        return RangeOutcome::Unsatisfiable;
    };

    match http_range::HttpRange::parse(value, len) {
        Ok(ranges) => match ranges.first() {
            Some(range) => RangeOutcome::Satisfiable {
                start: range.start,
                end: range.start + range.length - 1,
            },
            // A syntactically valid header that selects nothing.
            None => RangeOutcome::Unsatisfiable,
        },
        Err(_) => RangeOutcome::Unsatisfiable,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use pretty_assertions::assert_eq;
    use rstest::rstest;

    #[rstest]
    #[case("plain.txt", "inline", "text/plain; charset=utf-8")]
    #[case("page.html", "inline", "text/html; charset=utf-8")]
    #[case("style.css", "inline", "text/css; charset=utf-8")]
    #[case("data.csv", "inline", "text/csv; charset=utf-8")]
    #[case("script.js", "inline", "application/javascript; charset=utf-8")]
    #[case("notes.md", "inline", "text/markdown")]
    #[case("photo.png", "inline", "image/png")]
    #[case("clip.mp4", "inline", "video/mp4")]
    #[case("vector.svg", "inline", "image/svg+xml")]
    #[case("data.json", "inline", "application/json")]
    #[case("doc.pdf", "attachment", "application/pdf")]
    #[case("bundle.zip", "attachment", "application/zip")]
    #[case("mystery.unknownext", "attachment", "application/octet-stream")]
    #[case("noextension", "attachment", "application/octet-stream")]
    #[case("UPPER.TXT", "inline", "text/plain; charset=utf-8")]
    fn content_type_and_disposition(
        #[case] name: &str,
        #[case] disposition: &str,
        #[case] content_type: &str,
    ) {
        let meta = probe(name);
        assert_eq!(meta.content_type(), content_type);
        let actual = meta.content_disposition();
        assert!(
            actual.to_str().unwrap().starts_with(disposition),
            "{name} should be {disposition}, got {actual:?}"
        );
    }

    #[rstest]
    #[case("simple.txt", r#"inline; filename="simple.txt""#)]
    #[case(r#"quote".csv"#, r#"inline; filename="quote\".csv""#)]
    #[case(r"back\slash.test", r#"attachment; filename="back\\slash.test""#)]
    #[case("new\nline", r#"attachment; filename="new%0Aline""#)]
    #[case("⎙.mp4", "inline; filename=\"⎙.mp4\"; filename*=UTF-8''%E2%8E%99.mp4")]
    #[case(
        "😀.data",
        "attachment; filename=\"😀.data\"; filename*=UTF-8''%F0%9F%98%80.data"
    )]
    fn disposition_escaping(#[case] name: &str, #[case] expected: &str) {
        assert_eq!(probe(name).content_disposition(), expected);
    }

    #[rstest]
    #[case("bytes=0-9", Some((0, 9)))]
    #[case("bytes= 0-9", Some((0, 9)))]
    #[case("bytes=00-09", Some((0, 9)))]
    #[case("bytes=100-", Some((100, 4199)))]
    #[case("bytes=-20", Some((4180, 4199)))]
    #[case("bytes=0-", Some((0, 4199)))]
    #[case("bytes=0-99999", Some((0, 4199)))]
    #[case("bytes=0-4,10-14", Some((0, 4)))]
    #[case("bytes=4200-", None)]
    #[case("bytes=-0", None)]
    #[case("bytes=20-10", None)]
    #[case("bytes=abc", None)]
    #[case("items=0-10", None)]
    fn ranges(#[case] value: &str, #[case] expected: Option<(u64, u64)>) {
        let mut headers = HeaderMap::new();
        headers.insert(header::RANGE, HeaderValue::from_str(value).unwrap());
        let actual = match parse_range(&headers, 4200) {
            RangeOutcome::Satisfiable { start, end } => Some((start, end)),
            RangeOutcome::Unsatisfiable => None,
            RangeOutcome::None => panic!("a Range header was set"),
        };
        assert_eq!(actual, expected);
    }

    #[test]
    fn unparseable_dates_are_ignored() {
        // The weekday has to agree with the date, or the value is not a date.
        let mut headers = HeaderMap::new();
        headers.insert(
            header::IF_UNMODIFIED_SINCE,
            HeaderValue::from_static("Wed, 21 Oct 2001 07:28:00 GMT"),
        );
        assert!(header_date(&headers, header::IF_UNMODIFIED_SINCE).is_none());

        headers.insert(
            header::IF_UNMODIFIED_SINCE,
            HeaderValue::from_static("Sun, 21 Oct 2001 07:28:00 GMT"),
        );
        assert!(header_date(&headers, header::IF_UNMODIFIED_SINCE).is_some());
    }

    #[rstest]
    #[case("\"abc\"", true)]
    #[case("*", true)]
    #[case("\"x\", \"abc\"", true)]
    #[case("W/\"abc\"", true)]
    #[case("\"nope\"", false)]
    fn weak_etag_matching(#[case] list: &str, #[case] expected: bool) {
        assert_eq!(etag_matches(list, Some("\"abc\""), true), expected);
    }

    #[test]
    fn etag_shape() {
        let meta = FileMeta {
            name: "test.txt".to_owned(),
            len: 14,
            modified: Some(UNIX_EPOCH + std::time::Duration::from_secs(1623760496)),
            #[cfg(unix)]
            inode: 42463056,
        };
        #[cfg(unix)]
        assert_eq!(meta.etag().unwrap(), "\"287ef50:e:60c89e70:0\"");
        #[cfg(not(unix))]
        assert_eq!(meta.etag().unwrap(), "\"e:60c89e70:0\"");
        assert_eq!(
            httpdate::fmt_http_date(meta.modified.unwrap()),
            "Tue, 15 Jun 2021 12:34:56 GMT"
        );
    }

    /// File metadata with no file behind it, for testing header derivation.
    fn probe(name: &str) -> FileMeta {
        FileMeta {
            name: name.to_owned(),
            len: 0,
            modified: None,
            #[cfg(unix)]
            inode: 0,
        }
    }
}
