use std::str::FromStr;

use axum::{
    body::Body,
    extract::Request,
    http::{header, HeaderValue, StatusCode},
    response::{IntoResponse, Response},
};
use thiserror::Error;

use crate::{renderer::render_error, MiniserveConfig};

#[derive(Debug, Error)]
pub enum StartupError {
    /// Any kind of IO errors
    #[error("{0}\ncaused by: {1}")]
    IoError(String, std::io::Error),

    /// In case miniserve was invoked without an interactive terminal and without an explicit path
    #[error("Refusing to start as no explicit serve path was set and no interactive terminal was attached
Please set an explicit serve path like: `miniserve /my/path`")]
    NoExplicitPathAndNoTerminal,

    /// In case miniserve was invoked with --no-symlinks but the serve path is a symlink
    #[error("The -P|--no-symlinks option was provided but the serve path '{0}' is a symlink")]
    NoSymlinksOptionWithSymlinkServePath(String),
}

#[derive(Debug, Error)]
pub enum RuntimeError {
    /// Any kind of IO errors
    #[error("{0}\ncaused by: {1}")]
    IoError(String, std::io::Error),

    /// Might occur during file upload, when processing the multipart request fails
    #[error("Failed to process multipart request\ncaused by: {0}")]
    MultipartError(String),

    /// Might occur during file upload
    #[error("File already exists, and the overwrite_files option has not been set")]
    DuplicateFileError,

    /// Upload not allowed
    #[error("Upload not allowed to this directory")]
    UploadForbiddenError,

    /// Any error related to an invalid path (failed to retrieve entry name, unexpected entry type, etc)
    #[error("Invalid path\ncaused by: {0}")]
    InvalidPathError(String),

    /// Might occur if the user has insufficient permissions to create an entry in a given directory
    #[error("Insufficient permissions to create file in {0}")]
    InsufficientPermissionsError(String),

    /// Any error related to parsing
    #[error("Failed to parse {0}\ncaused by: {1}")]
    ParseError(String, String),

    /// Might occur when the creation of an archive fails
    #[error("An error occurred while creating the {0}\ncaused by: {1}")]
    ArchiveCreationError(String, Box<RuntimeError>),

    /// More specific archive creation failure reason
    #[error("{0}")]
    ArchiveCreationDetailError(String),

    /// Might occur when the HTTP credentials are not correct
    #[error("Invalid credentials for HTTP authentication")]
    InvalidHttpCredentials,

    /// Might occur when an HTTP request is invalid
    #[error("Invalid HTTP request\ncaused by: {0}")]
    InvalidHttpRequestError(String),

    /// Might occur when trying to access a page that does not exist
    #[error("Route {0} could not be found")]
    RouteNotFoundError(String),
}

impl RuntimeError {
    pub fn status_code(&self) -> StatusCode {
        use RuntimeError as E;
        use StatusCode as S;
        match self {
            E::IoError(_, _) => S::INTERNAL_SERVER_ERROR,
            E::MultipartError(_) => S::BAD_REQUEST,
            E::DuplicateFileError => S::CONFLICT,
            E::UploadForbiddenError => S::FORBIDDEN,
            E::InvalidPathError(_) => S::BAD_REQUEST,
            E::InsufficientPermissionsError(_) => S::FORBIDDEN,
            E::ParseError(_, _) => S::BAD_REQUEST,
            E::ArchiveCreationError(_, err) => err.status_code(),
            E::ArchiveCreationDetailError(_) => S::INTERNAL_SERVER_ERROR,
            E::InvalidHttpCredentials => S::UNAUTHORIZED,
            E::InvalidHttpRequestError(_) => S::BAD_REQUEST,
            E::RouteNotFoundError(_) => S::NOT_FOUND,
        }
    }
}

/// Renders a runtime error as a plain-text response.
///
/// The response deliberately stays plain text: [`error_page_layer`] later turns any
/// plain-text error into the themed HTML page, and that is the only conversion point.
/// Errors raised on paths that must stay bodiless (an unparseable auth header, say)
/// never travel through here.
impl IntoResponse for RuntimeError {
    fn into_response(self) -> Response {
        log_error_chain(self.to_string());

        let mut res = (
            self.status_code(),
            [(
                header::CONTENT_TYPE,
                HeaderValue::from_static("text/plain; charset=utf-8"),
            )],
            self.to_string(),
        )
            .into_response();

        if let Self::InvalidHttpCredentials = self {
            res.headers_mut().insert(
                header::WWW_AUTHENTICATE,
                HeaderValue::from_static("Basic realm=\"miniserve\""),
            );
        }

        res
    }
}

/// Marks a response as speaking for itself, so [`error_page_layer`] leaves it alone.
///
/// Most errors are about the request — a route that does not exist, a method that is
/// not answered — and a page explaining that is more use than the bare sentence. A
/// few are about the filesystem instead, and for those the sentence the OS produced
/// is the more informative answer, so those keep it.
#[derive(Clone, Copy)]
struct Unthemed;

/// Passes a response through the error page untouched.
pub fn unthemed(mut res: Response) -> Response {
    res.extensions_mut().insert(Unthemed);
    res
}

/// Wraps a service so that plain-text error responses become user-friendly web pages.
///
/// Only 4xx/5xx responses whose content type is exactly `text/plain` are rewritten;
/// everything else (including bodiless errors, responses marked by [`unthemed`], and
/// errors that already carry a content type of their own, such as a range error on a
/// binary file) passes through untouched. The rewritten page keeps the original
/// status and headers and only replaces the body and the content type.
pub async fn error_page_layer(
    axum::extract::State(conf): axum::extract::State<crate::MiniserveConfigRef>,
    req: Request,
    next: axum::middleware::Next,
) -> Response {
    let return_address = req
        .headers()
        .get(header::REFERER)
        .and_then(|h| h.to_str().ok())
        .unwrap_or("/")
        .to_owned();

    let res = next.run(req).await;

    if res.extensions().get::<Unthemed>().is_some() {
        return res;
    }

    let is_error = res.status().is_client_error() || res.status().is_server_error();
    let is_plain_text = res
        .headers()
        .get(header::CONTENT_TYPE)
        .and_then(|h| h.to_str().ok())
        .and_then(|s| mime::Mime::from_str(s).ok())
        .as_ref()
        .map(mime::Mime::essence_str)
        == Some(mime::TEXT_PLAIN.as_ref());

    if !(is_error && is_plain_text) {
        return res;
    }

    map_error_page(res, &conf, &return_address).await
}

async fn map_error_page(res: Response, conf: &MiniserveConfig, return_address: &str) -> Response {
    let (mut parts, body) = res.into_parts();

    // Rendering a page needs the message in hand, and every message we produce is a
    // sentence or two. The cap means a large body is passed along rather than held in
    // memory on the strength of its status code alone.
    const LONGEST_MESSAGE: usize = 64 * 1024;

    let bytes = match axum::body::to_bytes(body, LONGEST_MESSAGE).await {
        Ok(bytes) => bytes,
        // A body we cannot buffer cannot be re-rendered; the status still stands.
        Err(_) => return Response::from_parts(parts, Body::empty()),
    };

    let error_msg = match std::str::from_utf8(&bytes) {
        Ok(msg) => msg,
        Err(_) => return Response::from_parts(parts, Body::from(bytes)),
    };

    let page = render_error(error_msg, parts.status, conf, return_address).into_string();

    parts.headers.insert(
        header::CONTENT_TYPE,
        HeaderValue::from_static("text/html"),
    );
    parts.headers.remove(header::CONTENT_LENGTH);

    Response::from_parts(parts, Body::from(page))
}

pub fn log_error_chain(description: String) {
    for cause in description.lines() {
        log::error!("{}", cause);
    }
}
