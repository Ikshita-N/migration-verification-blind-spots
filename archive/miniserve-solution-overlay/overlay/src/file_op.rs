//! Handlers for file upload and removal

use std::io::ErrorKind;
use std::path::{Component, Path, PathBuf};
use std::sync::{Arc, Mutex};

use axum::{
    extract::Request,
    http::{header, StatusCode},
    response::{IntoResponse, Response},
};
use futures_util::TryStreamExt;
use serde::Deserialize;
use tokio::fs::File;
use tokio::io::AsyncWriteExt;

use crate::{
    errors::RuntimeError, file_utils::contains_symlink, file_utils::sanitize_path, AppState,
};

/// Remembers the end of a body as it streams past.
///
/// Whatever follows the closing delimiter is an epilogue that nobody reads, but the
/// delimiter itself still has to be a line, and that can only be judged once the body has
/// run out. Keeping the tail costs a fixed amount however large the upload is.
#[derive(Default)]
struct Tail {
    bytes: Vec<u8>,
    /// Whether anything has been dropped off the front, which is what decides if the
    /// first byte kept is also the first byte of a line.
    truncated: bool,
}

impl Tail {
    /// Room for the longest delimiter a boundary can spell, and for what follows it.
    const LEN: usize = 256;

    fn push(&mut self, chunk: &[u8]) {
        self.bytes.extend_from_slice(chunk);
        let excess = self.bytes.len().saturating_sub(Self::LEN);
        if excess > 0 {
            self.bytes.drain(..excess);
            self.truncated = true;
        }
    }

    /// Says whether the closing delimiter ended the way a line has to end.
    ///
    /// It is followed either by nothing at all or by a CRLF, so a lone CR, a lone LF, or
    /// anything else leaves the body's last line unterminated. A delimiter that is not at
    /// the start of a line is text in the epilogue rather than a delimiter, and a body
    /// whose epilogue is longer than the tail is given the benefit of the doubt.
    fn closing_delimiter_terminated(&self, boundary: &str) -> bool {
        let delimiter = format!("--{boundary}--").into_bytes();

        let last = (0..self.bytes.len())
            .filter(|start| match start {
                0 => !self.truncated,
                _ => self.bytes[..*start].ends_with(b"\r\n"),
            })
            .filter(|start| self.bytes[*start..].starts_with(&delimiter))
            .last();

        match last {
            None => true,
            Some(start) => {
                let after = &self.bytes[start + delimiter.len()..];
                after.is_empty() || after.starts_with(b"\r\n")
            }
        }
    }
}

/// What a part of a multipart body says about itself in `Content-Disposition`.
///
/// A part has to name the field it belongs to; the file name is what the browser called
/// the file, and only a part that carries one is an upload.
struct Disposition {
    name: String,
    filename: Option<String>,
}

/// Reads a part's `Content-Disposition`, or decides it does not have a usable one.
///
/// `None` means the header is absent, unreadable, of some type other than `form-data`,
/// malformed, or does not name a field — all of which leave nothing to dispatch on and
/// are reported the same way.
///
/// The grammar is RFC 6266's: a disposition type, then `;`-separated parameters whose
/// values are either quoted strings, in which `\` escapes the character after it, or
/// bare tokens running to the next `;`. Parameter names and the type are compared
/// without regard to case, the first of a repeated parameter is the one that counts, and
/// a parameter whose name ends in `*` is RFC 5987's encoded form, which is read past but
/// not used: a file name is taken only from a plain `filename`.
fn parse_disposition(headers: &axum::http::HeaderMap) -> Option<Disposition> {
    // Read as UTF-8 rather than as a header's usual ASCII: a file name is whatever the
    // browser called the file, and browsers do send names with accents in them.
    let value = headers.get(header::CONTENT_DISPOSITION)?.as_bytes();
    let value = std::str::from_utf8(value).ok()?;

    let (disposition, mut rest) = match value.split_once(';') {
        Some((disposition, rest)) => (disposition, rest),
        None => (value, ""),
    };
    if !disposition.trim().eq_ignore_ascii_case("form-data") {
        return None;
    }

    let mut name: Option<String> = None;
    let mut filename: Option<String> = None;

    while !rest.trim().is_empty() {
        // The name runs to the first `=` anywhere in what is left, so a parameter that
        // never says `=` swallows the ones after it rather than being skipped over.
        let (param, after) = rest.split_once('=')?;
        let param = param.trim();
        if param.is_empty() || param == "*" {
            return None;
        }

        let (value, after) = read_param_value(after)?;
        rest = after;

        // An encoded parameter still has to be well formed, but says nothing this
        // server acts on, so it is checked and then set aside.
        if param.ends_with('*') {
            if !is_extended_value(&value) {
                return None;
            }
            continue;
        }
        let slot = if param.eq_ignore_ascii_case("name") {
            &mut name
        } else if param.eq_ignore_ascii_case("filename") {
            &mut filename
        } else {
            continue;
        };
        if slot.is_none() {
            *slot = Some(value);
        }
    }

    Some(Disposition {
        name: name?,
        filename,
    })
}

/// Says whether a value is RFC 5987's encoded form, `charset'language'text`.
///
/// The charset and the text are taken as given — no charset is unknown enough to reject,
/// and the text is only ever percent-encoding, which nothing here decodes. The language
/// is either absent or an RFC 5646 tag, which is the one part with a shape to check.
fn is_extended_value(value: &str) -> bool {
    let Some((_charset, rest)) = value.split_once('\'') else {
        return false;
    };
    let Some((language, _text)) = rest.split_once('\'') else {
        return false;
    };

    language.is_empty() || is_language_tag(language)
}

/// Says whether `tag` is a language tag: a primary subtag of letters, then any number of
/// `-`-separated subtags of letters and digits, none of them empty.
fn is_language_tag(tag: &str) -> bool {
    let mut subtags = tag.split('-');

    let primary = subtags.next().unwrap_or_default();
    if !matches!(primary.len(), 2..=8) || !primary.bytes().all(|b| b.is_ascii_alphabetic()) {
        return false;
    }

    subtags.all(|subtag| {
        matches!(subtag.len(), 1..=8) && subtag.bytes().all(|b| b.is_ascii_alphanumeric())
    })
}

/// Reads one parameter value, and returns it with whatever follows the `;` after it.
///
/// A quoted value ends at its closing quote, and the rest of that parameter is skipped;
/// a bare value ends at the next `;` and may not be empty.
fn read_param_value(after: &str) -> Option<(String, &str)> {
    let Some(quoted) = after.trim_start().strip_prefix('"') else {
        let (value, rest) = match after.split_once(';') {
            Some((value, rest)) => (value, rest),
            None => (after, ""),
        };
        let value = value.trim();
        if value.is_empty() {
            return None;
        }
        return Some((value.to_string(), rest));
    };

    let mut value = String::new();
    let mut chars = quoted.char_indices();
    while let Some((index, c)) = chars.next() {
        match c {
            // Whatever follows a backslash stands for itself, including a quote.
            '\\' => value.push(chars.next()?.1),
            '"' => {
                let after_quote = &quoted[index + 1..];
                let rest = after_quote.split_once(';').map_or("", |(_, rest)| rest);
                return Some((value, rest));
            }
            _ => value.push(c),
        }
    }

    // The quote was never closed, so the header is not a header.
    None
}

/// Describes a multipart failure the way miniserve has always described it.
///
/// The reader underneath reports faults in its own words and at its own granularity;
/// this says what happened in the vocabulary the error pages use, which is coarser: a
/// body that stops early is one fault however far in it got, and a part whose headers
/// cannot be read is another.
fn multipart_message(error: &multer::Error) -> String {
    use multer::Error::*;

    match error {
        // The body ended in the middle of something: between parts, inside a part's
        // headers, or inside a part's content.
        IncompleteStream | IncompleteFieldData { .. } | IncompleteHeaders => {
            "Multipart stream is incomplete"
        }
        // A part began, but what it said about itself was not a header.
        ReadHeaderFailed(_) | DecodeHeaderName { .. } | DecodeHeaderValue { .. } => {
            "invalid Header provided"
        }
        // Everything else is the body being unreadable rather than malformed: a limit
        // hit, a lock poisoned, or the connection failing under us.
        _ => return error.to_string(),
    }
    .to_string()
}

/// Saves file data from a multipart form field (`field`) to `file_path`, optionally overwriting
/// existing file.
///
/// Returns total bytes written to file.
async fn save_file(
    field: multer::Field<'_>,
    file_path: PathBuf,
    overwrite_files: bool,
) -> Result<u64, RuntimeError> {
    if !overwrite_files && file_path.exists() {
        return Err(RuntimeError::DuplicateFileError);
    }

    let mut file = match File::create(&file_path).await {
        Err(err) if err.kind() == ErrorKind::PermissionDenied => Err(
            RuntimeError::InsufficientPermissionsError(file_path.display().to_string()),
        ),
        Err(err) => Err(RuntimeError::IoError(
            format!("Failed to create {}", file_path.display()),
            err,
        )),
        Ok(v) => Ok(v),
    }?;

    // The field is written out as it arrives rather than buffered, so an upload costs
    // no more memory than one chunk however large the file is.
    let mut field = field.map_err(|e| RuntimeError::MultipartError(multipart_message(&e)));
    let mut written_len = 0u64;

    while let Some(bytes) = field.try_next().await? {
        file.write_all(bytes.as_ref())
            .await
            .map_err(|e| RuntimeError::IoError("Failed to write to file".to_string(), e))?;
        written_len += bytes.len() as u64;
    }

    Ok(written_len)
}

/// Handles a single field in a multipart form
async fn handle_multipart(
    mut field: multer::Field<'_>,
    path: PathBuf,
    overwrite_files: bool,
    allow_mkdir: bool,
    allow_hidden_paths: bool,
    allow_symlinks: bool,
) -> Result<u64, RuntimeError> {
    // A part has to say what it is. Without a name there is nothing to dispatch on,
    // and the upload form always sends one.
    let disposition = parse_disposition(field.headers()).ok_or_else(|| {
        RuntimeError::MultipartError("No Content-Disposition `form-data` header".to_string())
    })?;

    // A part that calls itself multipart is a body inside a body. Reading one would mean
    // deciding what a file uploaded in two nested envelopes is called and where it goes,
    // and the form never sends one — so it is refused before anything is done with it.
    // A type that cannot be parsed is no claim at all and is passed over here.
    if field.content_type().map(|mime| mime.type_()) == Some(mime::MULTIPART) {
        return Err(RuntimeError::MultipartError(
            "Nested multipart is not supported".to_string(),
        ));
    }

    let field_name = disposition.name;

    match tokio::fs::metadata(&path).await {
        Err(_) => Err(RuntimeError::InsufficientPermissionsError(
            path.display().to_string(),
        )),
        Ok(metadata) if !metadata.is_dir() => Err(RuntimeError::InvalidPathError(format!(
            "cannot upload file to {}, since it's not a directory",
            &path.display()
        ))),
        Ok(_) => Ok(()),
    }?;

    if field_name == "mkdir" {
        if !allow_mkdir {
            return Err(RuntimeError::InsufficientPermissionsError(
                path.display().to_string(),
            ));
        }

        let mut user_given_path = PathBuf::new();
        let mut absolute_path = path.clone();

        // Get the path the user gave.
        //
        // Only the first chunk is read, which is what a field carrying a path needs. A
        // field with no content at all yields an empty chunk rather than no chunk, and an
        // empty name is no more a path than a missing one is.
        let mkdir_path_bytes = field.chunk().await;
        match mkdir_path_bytes {
            // A body that failed on the way in is reported as the body's fault, not as an
            // unreadable path: there was never a path to read.
            Err(e) => return Err(RuntimeError::MultipartError(multipart_message(&e))),
            Ok(Some(mkdir_path_bytes)) if !mkdir_path_bytes.is_empty() => {
                let mkdir_path = std::str::from_utf8(&mkdir_path_bytes).map_err(|e| {
                    RuntimeError::ParseError(
                        "Failed to parse 'mkdir' path".to_string(),
                        e.to_string(),
                    )
                })?;
                let mkdir_path = mkdir_path.replace('\\', "/");
                absolute_path.push(&mkdir_path);
                user_given_path.push(&mkdir_path);
            }
            _ => {
                return Err(RuntimeError::ParseError(
                    "Failed to parse 'mkdir' path".to_string(),
                    "".to_string(),
                ))
            }
        };

        // Disallow using `..` (parent) in mkdir path
        if user_given_path
            .components()
            .any(|c| c == Component::ParentDir)
        {
            return Err(RuntimeError::InvalidPathError(
                "Cannot use '..' in mkdir path".to_string(),
            ));
        }
        // Hidden paths check
        sanitize_path(&user_given_path, allow_hidden_paths).ok_or_else(|| {
            RuntimeError::InvalidPathError("Cannot use hidden paths in mkdir path".to_string())
        })?;

        // Ensure there are no illegal symlinks
        if !allow_symlinks {
            match contains_symlink(&absolute_path) {
                Err(err) => Err(RuntimeError::InsufficientPermissionsError(err.to_string()))?,
                Ok(true) => Err(RuntimeError::InsufficientPermissionsError(format!(
                    "{user_given_path:?} traverses through a symlink"
                )))?,
                Ok(false) => (),
            }
        }

        return match tokio::fs::create_dir_all(&absolute_path).await {
            Err(err) if err.kind() == ErrorKind::PermissionDenied => Err(
                RuntimeError::InsufficientPermissionsError(path.display().to_string()),
            ),
            Err(err) => Err(RuntimeError::IoError(
                format!("Failed to create {}", user_given_path.display()),
                err,
            )),
            Ok(_) => Ok(0),
        };
    }

    let filename = disposition.filename.ok_or_else(|| {
        RuntimeError::ParseError(
            "HTTP header".to_string(),
            "Failed to retrieve the name of the file to upload".to_string(),
        )
    })?;

    let filename_path = sanitize_path(Path::new(&filename), allow_hidden_paths)
        .ok_or_else(|| RuntimeError::InvalidPathError("Invalid file name to upload".to_string()))?;

    // Ensure there are no illegal symlinks in the file upload path
    if !allow_symlinks {
        match contains_symlink(&path) {
            Err(err) => Err(RuntimeError::InsufficientPermissionsError(err.to_string()))?,
            Ok(true) => Err(RuntimeError::InsufficientPermissionsError(format!(
                "{path:?} traverses through a symlink"
            )))?,
            Ok(false) => (),
        }
    }

    save_file(field, path.join(filename_path), overwrite_files).await
}

/// Query parameters used by upload and rm APIs
#[derive(Deserialize, Default)]
pub struct FileOpQueryParameters {
    path: PathBuf,
}

/// Handle incoming request to upload a file or create a directory.
///
/// Target file path is expected as path parameter in URI and is interpreted as relative from
/// server root directory. Any path which will go outside of this directory is considered
/// invalid.
pub async fn upload_file(state: AppState, req: Request) -> Response {
    let return_path = req
        .headers()
        .get(header::REFERER)
        .and_then(|h| h.to_str().ok())
        .unwrap_or("/")
        .to_owned();

    match upload(&state, req).await {
        Ok(()) => {
            let location = header::HeaderValue::from_str(&return_path)
                .unwrap_or_else(|_| header::HeaderValue::from_static("/"));
            (StatusCode::SEE_OTHER, [(header::LOCATION, location)]).into_response()
        }
        Err(err) => err,
    }
}

/// Reads the multipart body and applies every part, or reports the first failure.
///
/// The failure is a whole response rather than a [`RuntimeError`] because not every
/// way of getting this wrong is a runtime error: a query string that does not even
/// name a target is reported as the deserialiser saw it.
async fn upload(state: &AppState, req: Request) -> Result<(), Response> {
    let conf = &state.conf;

    let query: FileOpQueryParameters = serde_urlencoded::from_str(req.uri().query().unwrap_or(""))
        .map_err(|e| plain_error(format!("Query deserialize error: {e}")))?;

    let upload_path = sanitize_path(&query.path, conf.show_hidden).ok_or_else(|| {
        RuntimeError::InvalidPathError("Invalid value for 'path' parameter".to_string())
            .into_response()
    })?;
    let app_root_dir = conf.path.canonicalize().map_err(|e| {
        RuntimeError::IoError("Failed to resolve path served by miniserve".to_string(), e)
            .into_response()
    })?;

    // Disallow paths outside of allowed directories
    let upload_allowed = conf.allowed_upload_dir.is_empty()
        || conf
            .allowed_upload_dir
            .iter()
            .any(|s| upload_path.starts_with(s));

    if !upload_allowed {
        return Err(RuntimeError::UploadForbiddenError.into_response());
    }

    // Disallow the target path to go outside of the served directory
    // The target directory shouldn't be canonicalized when it gets passed to
    // handle_multipart so that it can check for symlinks if needed
    let non_canonicalized_target_dir = app_root_dir.join(upload_path);
    match non_canonicalized_target_dir.canonicalize() {
        Ok(path) if !conf.no_symlinks => Ok(path),
        Ok(path) if path.starts_with(&app_root_dir) => Ok(path),
        _ => Err(
            RuntimeError::InvalidHttpRequestError("Invalid value for 'path' parameter".to_string())
                .into_response(),
        ),
    }?;

    let boundary = boundary(&req).map_err(|e| RuntimeError::MultipartError(e).into_response())?;

    // The reader hands back parts, not bytes, so the end of the body is watched as it goes
    // past for the one thing the parts cannot say: whether it ended on a whole line.
    let tail = Arc::new(Mutex::new(Tail::default()));
    let body = {
        let tail = tail.clone();
        req.into_body().into_data_stream().inspect_ok(move |chunk| {
            if let Ok(mut tail) = tail.lock() {
                tail.push(chunk);
            }
        })
    };
    let mut multipart = multer::Multipart::new(body, boundary.clone());
    let mut parts = 0usize;

    loop {
        let field = match multipart.next_field().await {
            Ok(Some(field)) => field,
            Ok(None) => break,
            Err(e) => {
                return Err(RuntimeError::MultipartError(multipart_message(&e)).into_response());
            }
        };
        parts += 1;

        handle_multipart(
            field,
            non_canonicalized_target_dir.clone(),
            conf.overwrite_files,
            conf.mkdir_enabled,
            conf.show_hidden,
            !conf.no_symlinks,
        )
        .await
        .map_err(IntoResponse::into_response)?;
    }

    // A body with no parts in it never held an upload: it ran out before the first one
    // began, whatever it spent its length on.
    if parts == 0 {
        return Err(
            RuntimeError::MultipartError("Multipart stream is incomplete".to_string())
                .into_response(),
        );
    }

    let terminated = tail
        .lock()
        .map(|tail| tail.closing_delimiter_terminated(&boundary))
        .unwrap_or(true);
    if !terminated {
        return Err(
            RuntimeError::MultipartError("Multipart boundary is not found".to_string())
                .into_response(),
        );
    }

    Ok(())
}

/// Reads the multipart boundary out of the request's content type.
///
/// The type only has to *carry* a boundary; it is not required to be `form-data`,
/// which keeps a `multipart/mixed` body readable rather than rejected on sight.
///
/// Each way of failing is reported separately, since a request that said nothing about
/// its type and one that said something unreadable are different mistakes.
fn boundary(req: &Request) -> Result<String, String> {
    let content_type = req
        .headers()
        .get(header::CONTENT_TYPE)
        .ok_or("No Content-Type header found")?;

    let content_type = content_type
        .to_str()
        .ok()
        .and_then(|value| value.parse::<mime::Mime>().ok())
        .ok_or("Can not parse Content-Type header")?;

    content_type
        .get_param(mime::BOUNDARY)
        .map(|boundary| boundary.as_str().to_owned())
        .ok_or_else(|| "Multipart boundary is not found".to_string())
}

/// A bare plain-text error, for failures that are not [`RuntimeError`]s.
fn plain_error(message: String) -> Response {
    crate::errors::log_error_chain(message.clone());

    (
        StatusCode::BAD_REQUEST,
        [(
            header::CONTENT_TYPE,
            header::HeaderValue::from_static("text/plain; charset=utf-8"),
        )],
        message,
    )
        .into_response()
}
