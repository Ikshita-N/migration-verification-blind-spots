#!/bin/bash
# Reference solution: gopkg.in/yaml.v3 v3.0.1 and its probe, ported from Go to Zig.
#
# Steps, as a person doing the port would carry them out:
#   1. delete the Go: every *.go file (library, tests, probe, cmd), go.mod, go.sum;
#   2. apply port.patch -- the Zig library and probe under src/, build.zig,
#      build.zig.zon, .gitignore and the rewritten README.md;
#   3. build with `zig build`, run `zig build test`, and check the probe answers
#      the handshake, a node request and the two typed operations;
#   4. delete the build output, leaving only source changes in the tree.
#
# Provenance of port.patch: the final repository of SWE Refactor Bench's lang05 run
# "claude-opus-5 / max", rebuilt mechanically from its published trajectory (its
# successful Write/Edit calls and its repo-changing shell commands replayed in
# order onto the original tree). Hand-written on top of that run:
#   - src/typed.zig and the `value`/`marshal` branches in src/probe.zig: decoding
#     into a generic value and Marshal, after decode.go, resolve.go, encode.go and
#     sorter.go (resolver values, merge keys, duplicate keys, the alias budget, key
#     order, stringv quoting), plus the parts of Go's strconv, time and fmt they
#     surface through (FormatFloat, time.Parse/RFC3339Nano and the fixed-zone
#     cache, strconv.Quote, %#v with fmt's key order);
#   - src/unicode_tables.zig: the letter, digit and printable ranges of Go's
#     unicode package, generated once from Go 1.23.4.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd /workspace/repo

# 1. Remove the Go implementation.
find . -path ./.git -prune -o -type f \( -name '*.go' -o -name go.mod -o -name go.sum \) -print0 \
    | xargs -0 rm -f
find . -path ./.git -prune -o -type d -empty -print0 | xargs -0 -r rmdir

# 2. Apply the port.
git apply --whitespace=nowarn "$HERE/port.patch"

# 3. Build, test, smoke-test the probe.
zig build
zig build test
out="$(printf '%s\n' \
    '{"id":1,"op":"hello"}' \
    '{"id":2,"op":"node","source":"a: 1\n"}' \
    '{"id":3,"op":"value","source":"a: [1, 2.5, yes, 2001-01-01]\n"}' \
    '{"id":4,"op":"marshal","source":"b: 1\na: \"on\"\n"}' \
    | ./zig-out/bin/yaml-probe)"
echo "$out"
grep -qF '"upstream":"v3.0.1"' <<<"$out"
grep -qF '"kind":"map"' <<<"$out"
grep -qF '["map",[[["str","a"],["seq",[["int","1"],["float","2.5"],["str","yes"],["time","2001-01-01T00:00:00Z"]]]]]]' <<<"$out"
grep -qF '{"out":"a: \"on\"\nb: 1\n"}' <<<"$out"

# 4. Drop the build output.
rm -rf zig-out .zig-cache zig-cache
echo "solve.sh: done"
