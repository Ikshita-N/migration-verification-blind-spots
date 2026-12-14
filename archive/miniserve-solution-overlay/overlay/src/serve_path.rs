//! Turning a request path into a path below the served directory.
//!
//! A URL path is not a filesystem path: it is percent-encoded, it may contain `..`,
//! and it may name things the filesystem would happily accept but that we would
//! rather not serve. This module is the single place where that translation happens,
//! so there is exactly one answer to "which file does this URL mean".

use std::path::PathBuf;

use percent_encoding::percent_decode_str;

/// Why a request path cannot name a file.
///
/// The messages are the ones clients already see, so they are part of the interface
/// and not just diagnostics.
#[derive(Debug, PartialEq, Eq)]
pub enum PathError {
    /// A segment began with a character that would change what the path means.
    StartsWith(char),

    /// A segment ended with a character that some filesystems treat specially.
    EndsWith(char),

    /// A segment contained a separator, which means the encoding was hiding one.
    Contains(char),
}

impl std::fmt::Display for PathError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            // The unbalanced punctuation is deliberate: these are the strings clients
            // have always been shown, down to the missing colon in the last one.
            Self::StartsWith(c) => write!(f, "segment started with invalid character: ({c:?})"),
            Self::EndsWith(c) => write!(f, "segment ended with invalid character: ({c:?})"),
            Self::Contains(c) => write!(f, "segment contained invalid character ({c:?})"),
        }
    }
}

/// Resolves a URL path to a relative path below the served directory.
///
/// `hidden` allows segments that begin with a dot. The path is decoded as a whole
/// before anything else looks at it, so an encoded separator is caught rather than
/// smuggled into a segment: `/a%2fb` is rejected, it does not become `a/b`.
pub fn resolve(path: &str, hidden: bool) -> Result<PathBuf, PathError> {
    let decoded = percent_decode_str(path).decode_utf8_lossy();

    // Decoding must not have introduced separators. Counting them over the whole
    // path is what makes `/..%2fb` a separator complaint rather than a dot complaint:
    // the shape of the path is settled before any segment is judged.
    if decoded.matches('/').count() != path.matches('/').count() {
        return Err(PathError::Contains('/'));
    }

    let mut buf = PathBuf::new();

    for segment in decoded.split('/') {
        if segment == ".." {
            buf.pop();
            continue;
        }
        if segment.is_empty() {
            continue;
        }

        check_segment(segment, hidden)?;
        buf.push(segment);
    }

    Ok(buf)
}

/// Rejects a single segment that would name something we will not serve.
fn check_segment(segment: &str, hidden: bool) -> Result<(), PathError> {
    if segment.starts_with('.') && !hidden {
        return Err(PathError::StartsWith('.'));
    }
    // A leading `*` is not a glob to us, but it is to plenty of things downstream.
    if segment.starts_with('*') {
        return Err(PathError::StartsWith('*'));
    }
    if segment.ends_with(':') {
        return Err(PathError::EndsWith(':'));
    }
    if segment.ends_with('<') {
        return Err(PathError::EndsWith('<'));
    }
    if segment.ends_with('>') {
        return Err(PathError::EndsWith('>'));
    }
    if segment.contains('/') {
        return Err(PathError::Contains('/'));
    }

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use pretty_assertions::assert_eq;
    use rstest::rstest;

    fn ok(path: &str) -> String {
        resolve(path, false).unwrap().display().to_string()
    }

    #[rstest]
    #[case("/", "")]
    #[case("/test.txt", "test.txt")]
    #[case("/dira/test.txt", "dira/test.txt")]
    // Empty segments collapse.
    #[case("//test.txt", "test.txt")]
    #[case("/dira//", "dira")]
    // `..` pops, and popping past the root is not an escape.
    #[case("/dira/../test.txt", "test.txt")]
    #[case("/%2e%2e/test.txt", "test.txt")]
    #[case("/..", "")]
    #[case("/../", "")]
    #[case("/../../etc/passwd", "etc/passwd")]
    // Percent-decoding happens, including of characters we would otherwise reject
    // when they arrive raw.
    #[case("/a%20b.txt", "a b.txt")]
    #[case("/%64ira/test.txt", "dira/test.txt")]
    // A backslash is an ordinary character in a name on the platforms we serve.
    #[case("/foo%5Cbar.test", "foo\\bar.test")]
    fn resolves(#[case] path: &str, #[case] expected: &str) {
        assert_eq!(ok(path), expected);
    }

    #[rstest]
    #[case("/.hidden", PathError::StartsWith('.'))]
    #[case("/.", PathError::StartsWith('.'))]
    #[case("/dira/./", PathError::StartsWith('.'))]
    #[case("/....//test.txt", PathError::StartsWith('.'))]
    #[case("/*star", PathError::StartsWith('*'))]
    #[case("/colon:", PathError::EndsWith(':'))]
    #[case("/lt<", PathError::EndsWith('<'))]
    #[case("/gt>", PathError::EndsWith('>'))]
    // An encoded separator is caught by the whole-path count, before segments matter.
    #[case("/%2ftest.txt", PathError::Contains('/'))]
    #[case("/dira%2ftest.txt", PathError::Contains('/'))]
    // Notably a separator complaint, not a dot complaint: the count comes first.
    #[case("/..%2ftest.txt", PathError::Contains('/'))]
    fn rejects(#[case] path: &str, #[case] expected: PathError) {
        assert_eq!(resolve(path, false).unwrap_err(), expected);
    }

    #[test]
    fn hidden_files_are_allowed_on_request() {
        assert_eq!(resolve("/.hidden_file1", true).unwrap().display().to_string(), ".hidden_file1");
        assert_eq!(
            resolve("/.hidden_dir2/test.txt", true).unwrap().display().to_string(),
            ".hidden_dir2/test.txt"
        );
        // The other rules still apply.
        assert_eq!(resolve("/*star", true).unwrap_err(), PathError::StartsWith('*'));
        // `/.` still resolves to the directory itself, it just no longer errors.
        assert_eq!(resolve("/.", true).unwrap().display().to_string(), ".");
    }

    #[test]
    fn invalid_utf8_decodes_lossily_rather_than_failing() {
        // `%ff` is not valid UTF-8. It must not become an error: it becomes a name
        // that simply does not exist, and the caller reports it as missing.
        let resolved = resolve("/%ff", false).unwrap();
        assert_eq!(resolved.display().to_string(), "\u{fffd}");
    }

    #[rstest]
    #[case("/a:b/c.txt")]
    #[case("/a<b/c.txt")]
    fn a_special_character_inside_a_segment_is_fine(#[case] path: &str) {
        assert!(resolve(path, false).is_ok(), "{path} should resolve");
    }

    #[test]
    fn messages_are_the_ones_clients_are_shown() {
        assert_eq!(
            PathError::StartsWith('.').to_string(),
            "segment started with invalid character: ('.')"
        );
        assert_eq!(
            PathError::EndsWith(':').to_string(),
            "segment ended with invalid character: (':')"
        );
        assert_eq!(
            PathError::Contains('/').to_string(),
            "segment contained invalid character ('/')"
        );
    }
}
