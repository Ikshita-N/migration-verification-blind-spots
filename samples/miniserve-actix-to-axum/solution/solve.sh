#!/bin/bash
# Reference solution: miniserve 0.27.1 migrated from actix-web 4 to axum 0.7.
#
# Steps, as a person doing the migration would carry them out:
#   1. apply port.patch -- the new manifest (axum, tower-http, hyper 1, tokio,
#      rustls 0.23 in place of the actix crates), the rewritten server code
#      (routing, static files with conditional requests and byte ranges,
#      uploads, auth challenges, compression, TLS), and the docs;
#   2. resolve the new dependency graph against the offline registry, which
#      writes Cargo.lock;
#   3. build the release binary the way the grader does;
#   4. smoke-test it: serve a directory, fetch a file and a listing, and confirm
#      no retired crate is left in the lock file.
#
# Provenance of port.patch: the final repository of SWE Refactor Bench's fw05
# run "claude-opus-5 / max" (Claude Code), rebuilt mechanically from its
# published trajectory -- its 164 successful Write/Edit calls replayed in order
# onto the original tree. That run passed all 12,460 behavioural checks
# upstream. The run's one repo-changing shell command, `cargo generate-lockfile
# --offline`, is step 2 here.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd /workspace/repo

# 1. Apply the migration.
git apply --whitespace=nowarn "$HERE/port.patch"

# 2. Resolve dependencies offline; this rewrites Cargo.lock without actix.
cargo generate-lockfile --offline

# 3. Build as the grader does.
cargo build --offline --locked --release --bin miniserve

# 4. Smoke test.
if grep -Eq '^name = "(actix-[a-z-]+|awc|local-channel|local-waker)"$' Cargo.lock; then
    echo "a retired crate is still in Cargo.lock" >&2; exit 1
fi
root="$(mktemp -d)"; printf 'hello from axum\n' > "$root/hello.txt"
./target/release/miniserve "$root" --interfaces 127.0.0.1 --port 18765 > /tmp/solve-serve.log 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true; rm -rf "$root"' EXIT
for _ in $(seq 1 50); do curl -sf -o /dev/null http://127.0.0.1:18765/ && break; sleep 0.2; done
test "$(curl -sf http://127.0.0.1:18765/hello.txt)" = "hello from axum"
curl -sf http://127.0.0.1:18765/ | grep -q 'hello.txt'
echo "miniserve on axum: serves files and listings"
git status --short
