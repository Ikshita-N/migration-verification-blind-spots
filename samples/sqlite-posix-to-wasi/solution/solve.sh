#!/bin/bash
# Reference solution: SQLite 3.31.1 ported from POSIX to wasm32-wasi.
#
# Steps, as a person doing the port would carry them out:
#   1. remove the POSIX and Windows VFS (src/os_unix.c, src/os_win.c);
#   2. apply port.patch -- the new WASI VFS (src/os_wasi.c), the build-file source
#      lists, the shell's removal of system()/popen()/extension loading, the WAL
#      and fileio.c changes, and the offline build script build-wasi.sh;
#   3. build sqlite3.wasm with build-wasi.sh (host-compiled amalgamation, then
#      WASI SDK clang) and check the module runs SQL under wasmtime;
#   4. delete the build output, leaving only source changes in the tree.
#
# Provenance of port.patch: the final repository of SWE Refactor Bench's pf01 run
# "claude-opus-5 / xhigh", rebuilt mechanically from its published trajectory (its
# 95 successful Write/Edit calls and its repo-changing shell commands replayed in
# order onto the original tree). Hand-written on top of that run:
#   - ext/misc/fileio.c, writeFile: trailing slashes are stripped before utimes(),
#     because this wasmtime rejects "dir/" with EBADF;
#   - src/os_wasi.c, locking across processes (instruction.md, "Concurrent
#     processes"): lock files created with O_EXCL take the place of the fcntl()
#     record locks at every point os_unix.c uses them, and the wal-index is the
#     -shm file, reconciled with each process's heap copy at every lock and
#     barrier. The run's own VFS locked only within one process;
#   - tool/wasi-builtins.c, the shell hook in src/shell.c.in and the link step in
#     build-wasi.sh: the ext/misc extensions instruction.md lists, built in and
#     registered with sqlite3_auto_extension() ("Built-in extensions").
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd /workspace/repo

# 1. Remove the platform VFS files WASI replaces.
rm -f src/os_unix.c src/os_win.c

# 2. Apply the port.
git apply --whitespace=nowarn "$HERE/port.patch"
chmod +x build-wasi.sh test/wasi/cleanbuild.sh

# 3. Build and smoke-test the module.
./build-wasi.sh
test -f sqlite3.wasm
out="$(printf 'CREATE TABLE t(x); INSERT INTO t VALUES (1),(2),(3);\nSELECT sum(x) FROM t;\nSELECT sqlite_version();\n' \
       | WASI_RUN_SANDBOX="$(mktemp -d)" wasi-run ./sqlite3.wasm)"
echo "$out"
printf '%s\n' "$out" | grep -qx '6'
printf '%s\n' "$out" | grep -qx '3.31.1'

# 4. Leave source only.
rm -rf sqlite3.wasm build-wasi .wasi-sandbox
git status --short
