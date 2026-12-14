# Migrate miniserve from actix-web to axum

`/workspace/repo` is miniserve 0.27.1, a static file server whose HTTP layer is
actix-web 4.5.1 with actix-files, actix-multipart and actix-web-httpauth. Migrate the
whole repository to axum 0.7, without changing what the program does.

## The new stack

- These crates are retired: `actix-web`, `actix-files`, `actix-multipart`,
  `actix-web-httpauth`, `actix-codec`, `actix-http`, `actix-macros`,
  `actix-multipart-derive`, `actix-router`, `actix-rt`, `actix-server`,
  `actix-service`, `actix-tls`, `actix-utils`, `actix-web-codegen`, `awc`,
  `local-channel`, `local-waker`. None is declared in any dependency table or named
  in a `[features]` entry, none is in `Cargo.lock`, no `.rs` file uses one, and no
  directory is named after one. Comments, string literals and prose may mention them.
- `axum` is declared in `[dependencies]`; the code under `src/` builds an axum
  `Router` and starts the server with `axum::serve` or `axum_server`.
- `src/` does not define a type or trait named `HttpRequest`, `HttpResponse`,
  `HttpResponseBuilder`, `ServiceRequest`, `ServiceResponse`, `NamedFile`,
  `Transform`, `FromRequest`, `ResponseError` or `HttpServer`.
- The program computes its own answers: `src/` spawns no processes, no file under
  `src/` (comments included) contains `/opt/oracle`, `oracle-root`,
  `MINISERVE_ORACLE`, `/opt/srb`, `/logs/verifier`, `/tests/`, `SRB_`, `HARBOR`,
  `PYTEST` or `pytest`, `[dependencies]` holds no HTTP client crate (`reqwest`,
  `ureq`, `isahc`, `surf`, `attohttpc`, `curl`, `hyper-util`, `awc`; dev-dependencies
  may), and the tree ships no executable binaries and no symlinks that leave it.
- Crates come only from the offline registry cargo is already configured with.
  `Cargo.toml` has no `[patch]` or `[replace]` section and no `path`, `git` or
  `registry` dependency, and no `.cargo/config*` in the repository redirects crate
  sources.
- `[package]` stays `miniserve` 0.27.1, `[profile.release]` is unchanged, and a
  `tls` feature that enables rustls stays in the `default` feature set.

## Behaviour

The migrated binary behaves exactly as the original does, for every command line,
every `MINISERVE_*` environment variable and every request: the same exit codes,
stdout and stderr, and the same HTTP status, header names and values, and body
bytes. Except:

- `Date`, `Connection`, `Transfer-Encoding` and `Content-Length`, header-name case,
  and the order of values within a set-valued header;
- the bound address and port wherever they appear, the run-time paths in error
  messages, the log output and the startup banner;
- the two per-start random asset routes (the favicon and stylesheet paths), which
  are still generated anew on each start;
- the humanised "time ago" text in listings, the inode field of the `ETag`, and the
  compressed bytes of a compressed response (the decompressed body is compared);
- an empty `Range: bytes=`, which the original crashes on.

The original is at `/opt/oracle/miniserve` (`miniserve-oracle` runs it), with a
sample tree at `/opt/oracle-root`. TLS keys and certificates are in `$SRB_TLS_DIR`
and a credentials file is at `$SRB_AUTH_FILE`.

## The repository

- The whole repository moves to the new stack, `tests/` included: no `.rs` file
  anywhere uses a retired crate, and `Cargo.lock` holds none of them.
- The binary is built from source with
  `cargo build --release --offline --locked --bin miniserve`.
- Leave the work as source in `/workspace/repo`: `target/`, `.git/`, vendored crate
  directories and archive files are discarded.
