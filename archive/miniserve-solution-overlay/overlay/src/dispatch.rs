//! Choosing what a request means.
//!
//! There is one entry point rather than a table of routes because most of what
//! miniserve serves is not a route at all: it is whatever the filesystem happens to
//! hold under the served directory. Only the asset and upload paths are fixed, and
//! both have to be recognised ahead of the filesystem, so the decision is written
//! out in the order it is actually made.

use std::io;
use std::path::{Path, PathBuf};

use axum::{
    extract::{Request, State},
    http::{header, request::Parts, HeaderValue, Method, StatusCode},
    response::{IntoResponse, Response},
};

use crate::{
    auth::CurrentUser,
    conn::{self, ConnectionInfo},
    errors::{unthemed, RuntimeError},
    file_response::FileResponse,
    file_op, listing,
    listing::ListingContext,
    serve_path, AppState,
};

/// The one handler the router falls back to.
///
/// The request is taken apart at the top: everything below decides what to answer from
/// the head alone, and the body — which only an upload has any use for — is carried
/// along separately rather than held across every `await` on the way.
pub async fn dispatch(State(state): State<AppState>, request: Request) -> Response {
    let conf = &state.conf;
    let (req, body) = request.into_parts();
    let raw_path = req.uri.path().to_owned();

    // The asset routes come first and answer only GET, so they stay reachable without
    // credentials. Any other method on those paths is left to fall through to
    // whatever the path would otherwise have meant.
    if req.method == Method::GET {
        if raw_path == conf.favicon_route {
            return favicon();
        }
        if raw_path == conf.css_route {
            return css(&state.stylesheet);
        }
    }

    // Everything else has to sit inside the route prefix. `--route-prefix` is a
    // boundary between segments, not a string prefix, so `/prefixfoo` is outside it.
    let Some(tail) = strip_prefix(&raw_path, &conf.route_prefix) else {
        return RuntimeError::RouteNotFoundError(raw_path).into_response();
    };

    // A single served file answers on the root path, whatever the method, and
    // nothing else exists.
    if conf.path.is_file() {
        if tail == "/" || tail.is_empty() {
            return serve_file(&conf.path, &req).await;
        }
        return RuntimeError::RouteNotFoundError(raw_path).into_response();
    }

    // The upload endpoint is matched by exact path, ahead of the filesystem, so it
    // shadows a directory of the same name for as long as uploads are enabled.
    if conf.file_upload && tail == "/upload" {
        if req.method != Method::POST {
            return (
                StatusCode::METHOD_NOT_ALLOWED,
                [(header::ALLOW, HeaderValue::from_static("POST"))],
            )
                .into_response();
        }
        return file_op::upload_file(state, Request::from_parts(req, body)).await;
    }

    if !matches!(req.method, Method::GET | Method::HEAD) {
        return method_not_allowed();
    }

    let relative = match serve_path::resolve(tail, conf.show_hidden) {
        Ok(relative) => relative,
        // A path we refuse to interpret is reported as given, without consulting the
        // filesystem or any of the fallbacks below.
        Err(err) => return bad_path(err),
    };

    let full_path = conf.path.join(&relative);

    // Symlinks are judged on the path as asked for, so a link inside a served
    // directory is refused while a file reached *through* a linked directory is not.
    if conf.no_symlinks && full_path.is_symlink() {
        return fallback(&state, &req, &raw_path).await;
    }

    if full_path.is_dir() {
        // A directory has to be addressed with a trailing slash, otherwise every
        // relative link in the listing would resolve one level too high. The raw path
        // is echoed back, still encoded, and any query is dropped.
        if !raw_path.ends_with('/') {
            return redirect_to_slash(&raw_path);
        }

        if let Some(index) = &conf.index {
            let index_path = full_path.join(index);
            if index_path.is_file() {
                return serve_file(&index_path, &req).await;
            }
        }

        return directory_listing(&state, &req, full_path, &raw_path);
    }

    match FileResponse::open(&full_path).await {
        Ok(file) => file.into_response(&req.method, &req.headers).await,
        Err(_) => fallback(&state, &req, &raw_path).await,
    }
}

/// What answers a request that named nothing servable.
///
/// The single-page and pretty-URL modes are both defined as a second attempt after
/// the filesystem has already declined, which is why they also cover a path refused
/// for being a symlink.
async fn fallback(state: &AppState, req: &Parts, raw_path: &str) -> Response {
    let conf = &state.conf;

    if conf.spa {
        if let Some(index) = &conf.index {
            return serve_file(&conf.path.join(index), req).await;
        }
    }

    if conf.pretty_urls {
        // The rewrite works on the raw path, so a percent-encoded name is looked up
        // as written rather than decoded first.
        let mut candidate = raw_path.trim_start_matches('/').to_owned();
        if candidate.ends_with('/') {
            candidate.pop();
        }
        if !candidate.ends_with("html") {
            candidate.push_str(".html");
        }

        return match FileResponse::open(conf.path.join(candidate)).await {
            Ok(file) => file.into_response(&req.method, &req.headers).await,
            // This attempt reports its own failure, and does so as the plain
            // filesystem error rather than as a page about routes.
            Err(err) => unthemed(io_error(err)),
        };
    }

    RuntimeError::RouteNotFoundError(raw_path.to_owned()).into_response()
}

/// Serves one specific file, as `--index`, `--spa` and a single-file root all do.
async fn serve_file(path: &Path, req: &Parts) -> Response {
    match FileResponse::open(path).await {
        Ok(file) => file.into_response(&req.method, &req.headers).await,
        Err(err) => io_error(err),
    }
}

/// Renders the listing for a directory, or reports why it could not be read.
fn directory_listing(state: &AppState, req: &Parts, dir: PathBuf, raw_path: &str) -> Response {
    let conf = &state.conf;
    let tls = conf.tls_rustls_config.is_some();

    let context = ListingContext {
        conf: conf.clone(),
        dir,
        raw_path: raw_path.to_owned(),
        uri: req.uri.clone(),
        conn: ConnectionInfo::new(
            &req.headers,
            &req.uri,
            conn::peer_addr(&req.extensions),
            tls,
        ),
        current_user: req.extensions.get::<CurrentUser>().cloned(),
    };

    match listing::directory_listing(context) {
        Ok(res) => res,
        // Reading the directory failed, which is about the filesystem and not about
        // the request, so it is reported as it happened.
        Err(err) => unthemed(io_error(err)),
    }
}

/// 302 to the same path with a trailing slash.
fn redirect_to_slash(raw_path: &str) -> Response {
    let location = format!("{raw_path}/");
    match HeaderValue::from_str(&location) {
        Ok(value) => (StatusCode::FOUND, [(header::LOCATION, value)]).into_response(),
        Err(_) => StatusCode::FOUND.into_response(),
    }
}

/// The refusal for a path we will not interpret. Plain text, so it gets a page.
fn bad_path(err: serve_path::PathError) -> Response {
    (
        StatusCode::BAD_REQUEST,
        [(
            header::CONTENT_TYPE,
            HeaderValue::from_static("text/plain; charset=utf-8"),
        )],
        err.to_string(),
    )
        .into_response()
}

/// The refusal for a method the filesystem does not answer.
fn method_not_allowed() -> Response {
    (
        StatusCode::METHOD_NOT_ALLOWED,
        [(
            header::CONTENT_TYPE,
            HeaderValue::from_static("text/plain; charset=utf-8"),
        )],
        "Request did not meet this resource's requirements.",
    )
        .into_response()
}

/// Reports a filesystem error to the client, keeping the wording the OS gave us.
fn io_error(err: io::Error) -> Response {
    let status = match err.kind() {
        io::ErrorKind::NotFound => StatusCode::NOT_FOUND,
        io::ErrorKind::PermissionDenied => StatusCode::FORBIDDEN,
        _ => StatusCode::INTERNAL_SERVER_ERROR,
    };

    (
        status,
        [(
            header::CONTENT_TYPE,
            HeaderValue::from_static("text/plain; charset=utf-8"),
        )],
        err.to_string(),
    )
        .into_response()
}

/// The bundled logo, served from the binary.
fn favicon() -> Response {
    (
        [(
            header::CONTENT_TYPE,
            HeaderValue::from_static("image/svg+xml"),
        )],
        include_str!("../data/logo.svg"),
    )
        .into_response()
}

/// The compiled stylesheet, including whichever themes were selected at startup.
fn css(stylesheet: &str) -> Response {
    (
        [(header::CONTENT_TYPE, HeaderValue::from_static("text/css"))],
        stylesheet.to_owned(),
    )
        .into_response()
}

/// Strips the route prefix, returning the remaining path.
///
/// The prefix has to end at a segment boundary: with a prefix of `/p`, the paths `/p`
/// and `/p/x` are inside it and `/pfoo` is not. An empty prefix matches everything.
fn strip_prefix<'a>(path: &'a str, prefix: &str) -> Option<&'a str> {
    if prefix.is_empty() {
        return Some(path);
    }

    let rest = path.strip_prefix(prefix)?;
    if rest.is_empty() || rest.starts_with('/') {
        Some(rest)
    } else {
        None
    }
}

/// Whether a request has to present credentials.
///
/// Auth covers the route prefix, so the asset routes stay reachable without it —
/// but only for the method they actually answer.
pub fn needs_auth(conf: &crate::MiniserveConfig, method: &Method, path: &str) -> bool {
    if conf.auth.is_empty() {
        return false;
    }

    if method == Method::GET && (path == conf.favicon_route || path == conf.css_route) {
        return false;
    }

    strip_prefix(path, &conf.route_prefix).is_some()
}

#[cfg(test)]
mod tests {
    use super::*;
    use pretty_assertions::assert_eq;
    use rstest::rstest;

    #[rstest]
    #[case("/", "", Some("/"))]
    #[case("/test.txt", "", Some("/test.txt"))]
    #[case("/p", "/p", Some(""))]
    #[case("/p/", "/p", Some("/"))]
    #[case("/p/test.txt", "/p", Some("/test.txt"))]
    // A prefix has to end where a segment does.
    #[case("/pfoo", "/p", None)]
    #[case("/other", "/p", None)]
    #[case("/", "/p", None)]
    fn prefix_is_a_segment_boundary(
        #[case] path: &str,
        #[case] prefix: &str,
        #[case] expected: Option<&str>,
    ) {
        assert_eq!(strip_prefix(path, prefix), expected);
    }
}
