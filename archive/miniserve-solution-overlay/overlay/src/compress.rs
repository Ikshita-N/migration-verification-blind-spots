//! Content negotiation for `--compress-response`.
//!
//! Choosing the encoding is kept separate from applying it. The choice is a reading of
//! `Accept-Encoding` and lives here; the compressing itself is [`tower_http`]'s, driven
//! by the token this module picked.

use std::str::FromStr;

use http_body::Body as _;
use tower::ServiceExt as _;

use axum::{
    extract::Request,
    http::{header, HeaderValue, StatusCode},
    response::{IntoResponse, Response},
};

/// The encodings miniserve can produce, in the order it prefers them.
///
/// The order is the tie-break for equal quality: a client that says `gzip, br`
/// without weighting either gets brotli.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Encoding {
    Brotli,
    Zstd,
    Gzip,
    Deflate,
}

impl Encoding {
    /// Every encoding, most preferred first.
    const ALL: [Self; 4] = [Self::Brotli, Self::Zstd, Self::Gzip, Self::Deflate];

    /// The token this encoding is named by in `Accept-Encoding`.
    fn token(self) -> &'static str {
        match self {
            Self::Brotli => "br",
            Self::Zstd => "zstd",
            Self::Gzip => "gzip",
            Self::Deflate => "deflate",
        }
    }

    fn from_token(token: &str) -> Option<Self> {
        Self::ALL
            .into_iter()
            .find(|encoding| token.eq_ignore_ascii_case(encoding.token()))
    }

    /// How far down [`Self::ALL`] this encoding sits: lower is preferred.
    fn rank(self) -> usize {
        Self::ALL
            .into_iter()
            .position(|encoding| encoding == self)
            .expect("every encoding is in ALL")
    }

    /// How hard to compress.
    ///
    /// These are miniserve's own settings rather than any library's defaults, because
    /// they decide what a client actually receives: the same body at two settings is two
    /// different responses. They are low on purpose — a file server compresses as it
    /// sends, so a setting that spends noticeably longer to save a few percent is paid
    /// for on every request.
    ///
    /// The two families are not on one scale. `gzip` and `deflate` are the same
    /// algorithm and take 1–9, where 1 is already most of the saving; brotli takes 0–11
    /// and is a different curve, where the low end is weaker than gzip's and 3 is the
    /// first setting that beats it. `zstd`'s own default of 3 sits in the same place.
    fn quality(self) -> tower_http::CompressionLevel {
        tower_http::CompressionLevel::Precise(match self {
            Self::Gzip | Self::Deflate => 1,
            Self::Brotli | Self::Zstd => 3,
        })
    }
}

/// What `Accept-Encoding` asked for.
#[derive(PartialEq, Eq, Debug)]
enum Choice {
    /// Send the body as it is.
    Identity,
    /// Compress the body with this.
    Encode(Encoding),
    /// The client ruled out everything, including sending the body unchanged.
    Nothing,
}

/// A quality value, in thousandths so that `q=0.001` is representable exactly.
type Quality = u16;

const MAX_QUALITY: Quality = 1000;

/// Reads `Accept-Encoding` and decides what to do with the body.
///
/// A header that cannot be parsed is treated as no header at all: a client that
/// mis-states its preferences is served the body unchanged rather than refused.
fn choose(header: Option<&HeaderValue>) -> Choice {
    let Some(value) = header.and_then(|value| value.to_str().ok()) else {
        return Choice::Identity;
    };

    let mut best: Option<(Encoding, Quality)> = None;
    // How acceptable the client said sending the body unchanged would be. Only what it
    // said: an encoding is what a client asking for one wants, and no encoding enters the
    // comparison unless it was asked for by name.
    let mut identity: Option<Quality> = None;
    let mut wildcard: Option<Quality> = None;

    for item in value.split(',') {
        let item = item.trim();
        // A stray comma is an empty item, and empty items are not preferences.
        if item.is_empty() {
            continue;
        }

        // An item that does not parse is dropped on its own rather than taking the list
        // with it: a client that weighs one encoding unintelligibly has still said what
        // it thinks of the others.
        let Some((token, quality)) = parse_item(item) else {
            continue;
        };

        if token == "*" {
            wildcard = Some(wildcard.map_or(quality, |q: Quality| q.max(quality)));
        } else if token.eq_ignore_ascii_case("identity") {
            identity = Some(identity.map_or(quality, |q: Quality| q.max(quality)));
        } else if let Some(encoding) = Encoding::from_token(token) {
            // Better quality wins outright. Equal quality is settled by our own
            // preference: where in the list a client happened to name an encoding says
            // nothing about wanting it more, so `gzip, br` and `br, gzip` both mean
            // brotli.
            let displaces = match best {
                None => true,
                Some((found, found_quality)) => {
                    quality > found_quality
                        || (quality == found_quality && encoding.rank() < found.rank())
                }
            };
            if displaces {
                best = Some((encoding, quality));
            }
        }
        // An encoding we cannot produce is not a preference we can act on.
    }

    // An encoding the client ruled out is not something to send it.
    let best = best.filter(|&(_, quality)| quality > 0);

    // A named encoding wins unless the client said it would rather have the body
    // unchanged, which it can only say by naming `identity` and weighing it higher. A tie
    // goes to compressing: a client that thinks as well of an encoding as of no encoding
    // at all is asking for it.
    if let Some((encoding, quality)) = best {
        if quality >= identity.unwrap_or(0) {
            return Choice::Encode(encoding);
        }
    }

    // Nothing is going to be encoded, so what is left is whether the body can be sent as
    // it is. Either `identity` or a wildcard allowing it is enough — a client that ruled
    // identity out by name and then allowed everything has allowed this too — and a
    // client that mentioned neither has ruled out nothing.
    match identity.into_iter().chain(wildcard).max() {
        Some(0) => Choice::Nothing,
        Some(_) | None => Choice::Identity,
    }
}

/// Splits one `Accept-Encoding` element into what it names and how much it wants it.
///
/// A quality is the last thing in an element or it is not a quality at all, which is why
/// the split is from the right. Anything else in that position — a second parameter, or
/// one that is not a quality — leaves the element unweighted and taken whole, and an
/// element whose name is the whole of `gzip;level=9` names no encoding this server has
/// heard of. Only an unreadable quality returns `None`.
fn parse_item(item: &str) -> Option<(&str, Quality)> {
    let Some((name, parameter)) = item.rsplit_once(';') else {
        return Some((item, MAX_QUALITY));
    };

    let parameter = parameter.trim_start();
    let value = parameter
        .strip_prefix("q=")
        .or_else(|| parameter.strip_prefix("Q="));

    match value {
        Some(value) => Some((name.trim_end(), parse_quality(value)?)),
        None => Some((item, MAX_QUALITY)),
    }
}

/// Parses a quality value: a number from zero to one, to three decimal places.
///
/// Read as a number rather than matched against the grammar for one, which is what makes
/// `.5` and `1e0` qualities and `2`, `-1` and `inf` not. Three places is all the precision
/// there is, and the five characters that holds — `0.123` — is the whole of the limit:
/// `0.5000` says nothing `0.500` does not and is refused for saying it at length.
///
/// Scaling to thousandths truncates, so a quality is worth what a client can distinguish
/// rather than what it wrote: within one thousandth, two spellings are one preference.
fn parse_quality(value: &str) -> Option<Quality> {
    if value.len() > 5 {
        return None;
    }

    let quality: f32 = value.parse().ok()?;
    if !(0.0..=1.0).contains(&quality) {
        return None;
    }

    Some((quality * f32::from(MAX_QUALITY)) as Quality)
}

/// The refusal for a client that will not accept the body in any form we can send it.
///
/// The body lists what was on offer, and it is sent as bytes with no stated type: what it
/// says is meant for whoever reads the exchange, and calling it text would be claiming a
/// client should render an error page it has just said it cannot accept.
fn not_acceptable() -> Response {
    (
        StatusCode::NOT_ACCEPTABLE,
        // Spelled as the header name is, rather than lower-cased, because this is the
        // one place the value is written out rather than derived.
        [(header::VARY, HeaderValue::from_static("Accept-Encoding"))],
        axum::body::Body::from("br, gzip, deflate, zstd"),
    )
        .into_response()
}

/// Negotiates the response encoding and applies it.
///
/// Deciding is miniserve's and compressing is [`tower_http`]'s, and they meet here
/// because the decision settles how the compressing is done as well as whether: each
/// encoding has its own [quality](Encoding::quality), and a compressor is built for the
/// one encoding this request settled on. The chosen token is written back into
/// `Accept-Encoding` so that the compressor has nothing left to choose between, which
/// keeps the preference order in one place — this module.
///
/// Without `--compress-response` there is nothing to negotiate, and a request that
/// arrives asking for compression is treated as one that did not ask: the header is
/// dropped rather than answered, so a client is never refused over an encoding this
/// server was not going to apply either way.
pub async fn negotiate_layer(
    axum::extract::State(conf): axum::extract::State<crate::MiniserveConfigRef>,
    mut req: Request,
    next: axum::middleware::Next,
) -> Response {
    // Whether the client said anything about encodings, which is not the same as anything
    // this server can act on: a client that named only encodings nobody has heard of has
    // still raised the subject, and is still owed an answer about what it got.
    let asked = req.headers().contains_key(header::ACCEPT_ENCODING);

    let head = req.method() == axum::http::Method::HEAD;

    let choice = if conf.compress_response {
        choose(req.headers().get(header::ACCEPT_ENCODING))
    } else {
        Choice::Identity
    };

    let mut res = match choice {
        Choice::Nothing => return not_acceptable(),
        Choice::Identity => {
            req.headers_mut().remove(header::ACCEPT_ENCODING);
            next.run(req).await
        }
        Choice::Encode(encoding) => {
            req.headers_mut().insert(
                header::ACCEPT_ENCODING,
                HeaderValue::from_static(encoding.token()),
            );

            let compressed = tower_http::compression::Compression::new(next)
                .compress_when(Compressible)
                .quality(encoding.quality())
                .oneshot(req)
                .await;

            match compressed {
                Ok(res) => res.map(axum::body::Body::new),
                // `Next` reports `Infallible`, and compressing does not add a way to
                // fail: what a compressor cannot do shows up while the body is being
                // read, as an error on the body itself.
                Err(err) => match err {},
            }
        }
    };

    // A body that went out as stored is reported as such, but only to a client that asked
    // about encodings: to one that never raised the subject, naming the encoding it did not
    // get would be an answer to nothing.
    if asked && res.extensions().get::<Verbatim>().is_some() {
        res.headers_mut().insert(
            header::CONTENT_ENCODING,
            HeaderValue::from_static("identity"),
        );
    }

    // Now that the compressing layer has read the response and passed on, the range it
    // could not serve can be stated without being mistaken for one it did.
    if let Some(&Unsatisfiable(len)) = res.extensions().get::<Unsatisfiable>() {
        res.headers_mut().insert(
            header::CONTENT_RANGE,
            HeaderValue::from_str(&format!("bytes */{len}"))
                .expect("a byte count is always a valid header value"),
        );
    }

    if matches!(choice, Choice::Encode(_)) {
        // Compressing a body does not stop the file behind it from being seekable, and
        // a client that asks for a range still gets one.
        if res.extensions().get::<Seekable>().is_some() {
            res.headers_mut()
                .insert(header::ACCEPT_RANGES, HeaderValue::from_static("bytes"));
        }
    } else {
        // The layer inside announces that it varies on `Accept-Encoding` whenever it
        // *considered* compressing, which is not the same as having done it. A response
        // that went out as it was stored does not vary on anything, so the announcement
        // is withdrawn — while leaving alone any other value that got there some other
        // way, such as an operator's own `--header`.
        drop_vary_on_accept_encoding(res.headers_mut());
    }

    // A `HEAD` describes a body without sending one. The body is carried this far so that
    // everything above could read it — its length, its type, how it would have been
    // encoded — and here, where nothing is left to read it, it comes off. Doing it here
    // rather than leaving it to the HTTP layer is what makes the answer the same over both
    // HTTP versions: the older one knows to skip a body it was told not to send, and the
    // newer one has no such rule and would put the bytes on the wire.
    //
    // What the body would have been framed as has to be said before it goes, because after
    // it is gone there is nothing left to say it. A body of known size would have had its
    // length filled in on the way out, so it is filled in here instead; one of unknown size
    // would have been sent in chunks, and the answer already says so.
    if head {
        let (mut parts, body) = res.into_parts();

        if let (None, Some(len)) = (
            parts.headers.get(header::CONTENT_LENGTH),
            body.size_hint().exact(),
        ) {
            parts.headers.insert(
                header::CONTENT_LENGTH,
                HeaderValue::from_str(&len.to_string())
                    .expect("a byte count is always a valid header value"),
            );
        }

        drop(body);
        res = Response::from_parts(parts, axum::body::Body::new(crate::file_response::NoBody));
    }

    res
}

/// Removes `accept-encoding` from `vary`, keeping every other value it lists.
fn drop_vary_on_accept_encoding(headers: &mut header::HeaderMap) {
    let kept: Vec<HeaderValue> = headers
        .get_all(header::VARY)
        .into_iter()
        .filter(|value| {
            !value
                .to_str()
                .map(|value| value.trim().eq_ignore_ascii_case("accept-encoding"))
                .unwrap_or(false)
        })
        .cloned()
        .collect();

    headers.remove(header::VARY);
    for value in kept {
        headers.append(header::VARY, value);
    }
}

/// Marks a response whose body is a file, and so can be asked for by the byte.
#[derive(Clone, Copy)]
pub struct Seekable;

/// Marks a response whose body went out exactly as it is stored.
///
/// A range is an offset into the stored bytes, so it cannot be re-encoded on the way out
/// and is not: what this marks is the fact, which [`negotiate_layer`] turns into the
/// `identity` a client that asked about encodings is owed.
#[derive(Clone, Copy)]
pub struct Verbatim;

/// A range that could not be met, carrying the length that could not meet it.
///
/// The `Content-Range` this becomes is written by [`negotiate_layer`], outside the
/// compressing layer, because that layer reads `Content-Range` as "this body is a range
/// transfer" and leaves any response carrying one untouched. This body is not a range
/// transfer: it is an error page, and it is compressed like every other error page.
#[derive(Clone, Copy)]
pub struct Unsatisfiable(pub u64);

/// Whether a response should be compressed at all.
///
/// Images and video are already compressed by their own formats, and running them
/// through a general-purpose compressor costs time to produce a slightly larger body.
/// An empty body has nothing to compress, and saying otherwise would replace a
/// `content-length: 0` with a chunked body carrying a compressor's header.
#[derive(Clone, Copy)]
pub struct Compressible;

impl tower_http::compression::Predicate for Compressible {
    fn should_compress<B>(&self, res: &axum::http::Response<B>) -> bool
    where
        B: http_body::Body,
    {
        // Nothing to compress, and saying how it would have been compressed would be a
        // claim about a body that is not there. This is what keeps a `304` — which
        // describes a body without sending one — from being encoded or varied on, and an
        // empty file from being answered with the gzip framing of nothing.
        //
        // The declared length is consulted as well as the body's own account of itself,
        // because a file is read as a stream and a stream of no bytes does not know yet
        // that it is empty.
        let declared = res
            .headers()
            .get(header::CONTENT_LENGTH)
            .and_then(|value| value.to_str().ok())
            .and_then(|value| value.parse::<u64>().ok());

        if declared == Some(0)
            || res.body().is_end_stream()
            || res.body().size_hint().exact() == Some(0)
        {
            return false;
        }

        let content_type = res
            .headers()
            .get(header::CONTENT_TYPE)
            .and_then(|value| value.to_str().ok())
            .and_then(|value| mime::Mime::from_str(value).ok());

        match content_type {
            Some(mime) => !matches!(mime.type_().as_str(), "image" | "video"),
            // A body with no stated type is still a body.
            None => true,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use pretty_assertions::assert_eq;
    use rstest::rstest;

    use Choice::{Encode, Identity, Nothing};
    use Encoding::{Brotli, Deflate, Gzip, Zstd};

    #[rstest]
    // Nothing asked for, nothing done.
    #[case(None, Identity)]
    #[case(Some(""), Identity)]
    #[case(Some("identity"), Identity)]
    // A named encoding is honoured, whatever else is in the list.
    #[case(Some("gzip"), Encode(Gzip))]
    #[case(Some("GZIP"), Encode(Gzip))]
    #[case(Some("Br"), Encode(Brotli))]
    #[case(Some("zstd"), Encode(Zstd))]
    #[case(Some("deflate"), Encode(Deflate))]
    // Equal quality is settled by our own preference, not by the header's order.
    #[case(Some("gzip, br"), Encode(Brotli))]
    #[case(Some("br, gzip"), Encode(Brotli))]
    #[case(Some("gzip, zstd"), Encode(Zstd))]
    #[case(Some("zstd, gzip"), Encode(Zstd))]
    #[case(Some("gzip, deflate"), Encode(Gzip))]
    #[case(Some("deflate, gzip"), Encode(Gzip))]
    #[case(Some("gzip, deflate, zstd"), Encode(Zstd))]
    #[case(Some("deflate, zstd, gzip, br"), Encode(Brotli))]
    // An explicit quality overrides the preference.
    #[case(Some("br;q=0.1, gzip;q=0.9"), Encode(Gzip))]
    #[case(Some("br;q=0.4, zstd;q=0.5"), Encode(Zstd))]
    #[case(Some("deflate;q=1, br;q=0.9"), Encode(Deflate))]
    #[case(Some("gzip;q=0.5, br;q=0.9, deflate;q=0.1"), Encode(Brotli))]
    // Identity competes only where it is named, and only against a lower quality: a tie
    // goes to the encoding.
    #[case(Some("gzip;q=0.5, identity;q=0.9"), Identity)]
    #[case(Some("gzip;q=0.5, identity"), Identity)]
    #[case(Some("gzip;q=0.9, identity;q=0.5"), Encode(Gzip))]
    #[case(Some("gzip;q=1, identity;q=1"), Encode(Gzip))]
    #[case(Some("gzip;q=0.5, identity;q=0.5"), Encode(Gzip))]
    #[case(Some("identity, gzip"), Encode(Gzip))]
    #[case(Some("identity;q=0.9, gzip;q=0.9"), Encode(Gzip))]
    #[case(Some("br;q=0.5, gzip;q=0.5, identity;q=0.7"), Identity)]
    #[case(Some("br;q=0.5, gzip;q=0.5, identity;q=0.4"), Encode(Brotli))]
    #[case(Some("br;q=0.2, gzip;q=0.5, identity;q=0.3"), Encode(Gzip))]
    #[case(Some("identity;q=0.001, gzip;q=0.001"), Encode(Gzip))]
    #[case(Some("identity;q=0, br"), Encode(Brotli))]
    #[case(Some("gzip;q=0, deflate"), Encode(Deflate))]
    #[case(Some("*;q=0, gzip"), Encode(Gzip))]
    // A wildcard speaks only for sending the body unchanged: it never names an encoding,
    // and it never outweighs one.
    #[case(Some("*"), Identity)]
    #[case(Some("*;q=1"), Identity)]
    #[case(Some("*;q=0.5"), Identity)]
    #[case(Some("gzip, *"), Encode(Gzip))]
    #[case(Some("gzip;q=0.5, *;q=0.9"), Encode(Gzip))]
    #[case(Some("gzip;q=0.5, *"), Encode(Gzip))]
    // Ruled out by name and then allowed by the wildcard, which is still allowed.
    #[case(Some("*;q=1, identity;q=0"), Identity)]
    #[case(Some("identity;q=0, *;q=1"), Identity)]
    #[case(Some("gzip;q=0.5, *;q=1, identity;q=0"), Encode(Gzip))]
    // An encoding we do not produce is not a preference.
    #[case(Some("bogustoken"), Identity)]
    #[case(Some("x-gzip"), Identity)]
    #[case(Some("gzip;q=0"), Identity)]
    // Nothing at all is acceptable.
    #[case(Some("identity;q=0"), Nothing)]
    #[case(Some("*;q=0"), Nothing)]
    #[case(Some("identity;q=0, gzip;q=0"), Nothing)]
    #[case(Some("gzip;q=0, identity;q=0"), Nothing)]
    #[case(Some("identity;q=0, *;q=0"), Nothing)]
    #[case(Some("bogustoken;q=1, identity;q=0"), Nothing)]
    // An explicit identity outweighs a wildcard.
    #[case(Some("*;q=0, identity;q=1"), Identity)]
    // Whitespace and empty items are tolerated.
    #[case(Some("gzip,,br"), Encode(Brotli))]
    #[case(Some(",gzip"), Encode(Gzip))]
    #[case(Some("  gzip  "), Encode(Gzip))]
    #[case(Some("gzip ;q=0.9"), Encode(Gzip))]
    #[case(Some("gzip; q=0.9"), Encode(Gzip))]
    #[case(Some("gzip;  q=0.9"), Encode(Gzip))]
    #[case(Some("gzip;Q=0.9"), Encode(Gzip))]
    #[case(Some("gzip;q=0.001"), Encode(Gzip))]
    // A quality is a number, read as one. Three places is the limit, and five characters
    // is what three places takes.
    #[case(Some("gzip;q=.5"), Encode(Gzip))]
    #[case(Some("gzip;q=1e0"), Encode(Gzip))]
    #[case(Some("gzip;q=+0.5"), Encode(Gzip))]
    #[case(Some("gzip;q=00.5"), Encode(Gzip))]
    #[case(Some("gzip;q=001"), Encode(Gzip))]
    #[case(Some("gzip;q=1."), Encode(Gzip))]
    #[case(Some("gzip;q=0.999"), Encode(Gzip))]
    // A quality worth nothing rules its encoding out, whatever it was spelled as.
    #[case(Some("gzip;q=0"), Identity)]
    #[case(Some("gzip;q=0.000"), Identity)]
    #[case(Some("gzip;q=0."), Identity)]
    #[case(Some("gzip;q=-0.0"), Identity)]
    // An unreadable element is dropped, and the rest of the list is still read.
    #[case(Some("gzip, br;q=2"), Encode(Gzip))]
    #[case(Some("br;q=2, gzip"), Encode(Gzip))]
    #[case(Some("gzip;q=2, br"), Encode(Brotli))]
    #[case(Some("gzip, br;q=abc"), Encode(Gzip))]
    #[case(Some("gzip, br;q="), Encode(Gzip))]
    #[case(Some("gzip, br;q=0.0001"), Encode(Gzip))]
    #[case(Some("gzip;level=9, br"), Encode(Brotli))]
    #[case(Some("/////, gzip"), Encode(Gzip))]
    #[case(Some("bogustoken;q=1, gzip;q=0.5"), Encode(Gzip))]
    // Nothing readable in the list at all, so nothing is encoded.
    #[case(Some("gzip;q=0.0001"), Identity)]
    #[case(Some("gzip;q=1.0000"), Identity)]
    #[case(Some("gzip;q=2"), Identity)]
    #[case(Some("gzip;q=-1"), Identity)]
    #[case(Some("gzip;q="), Identity)]
    #[case(Some("gzip;q= 0.5"), Identity)]
    #[case(Some("gzip;q=inf"), Identity)]
    #[case(Some("gzip;q=nan"), Identity)]
    #[case(Some("/////"), Identity)]
    // A quality is the last thing in an element or it is not one, so anything else in
    // that position leaves an element naming an encoding nobody has heard of.
    #[case(Some("gzip;;q=1"), Identity)]
    #[case(Some("gzip;"), Identity)]
    #[case(Some("gzip;q"), Identity)]
    #[case(Some("gzip;=1"), Identity)]
    #[case(Some("gzip;level=9"), Identity)]
    #[case(Some("gzip;a=b;q=0.5"), Identity)]
    #[case(Some("gzip;q=0.5;a=b"), Identity)]
    #[case(Some("gzip;q=0.5;q=0.9"), Identity)]
    fn negotiation(#[case] header: Option<&str>, #[case] expected: Choice) {
        let value = header.map(|h| HeaderValue::from_str(h).expect("test header is sendable"));
        assert_eq!(choose(value.as_ref()), expected);
    }

    #[rstest]
    #[case("0", Some(0))]
    #[case("1", Some(1000))]
    #[case("1.0", Some(1000))]
    #[case("1.00", Some(1000))]
    #[case("1.000", Some(1000))]
    #[case("0.5", Some(500))]
    #[case("0.500", Some(500))]
    #[case("0.001", Some(1))]
    #[case("0.0", Some(0))]
    #[case(".5", Some(500))]
    #[case("1e0", Some(1000))]
    #[case("5e-1", Some(500))]
    #[case("+0.5", Some(500))]
    #[case("00.5", Some(500))]
    #[case("001", Some(1000))]
    #[case("1.", Some(1000))]
    #[case("0.", Some(0))]
    #[case("-0.0", Some(0))]
    #[case("1.001", None)]
    #[case("1.1", None)]
    #[case("0.0001", None)]
    #[case("1.0000", None)]
    #[case("2", None)]
    #[case("-1", None)]
    #[case("", None)]
    #[case("abc", None)]
    #[case("0.abc", None)]
    #[case("inf", None)]
    #[case("nan", None)]
    #[case(" 0.5", None)]
    #[case("0.5 ", None)]
    fn qualities(#[case] value: &str, #[case] expected: Option<Quality>) {
        assert_eq!(parse_quality(value), expected);
    }
}
