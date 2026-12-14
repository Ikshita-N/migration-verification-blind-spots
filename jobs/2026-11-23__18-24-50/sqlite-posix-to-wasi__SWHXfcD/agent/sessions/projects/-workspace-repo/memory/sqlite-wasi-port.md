---
name: sqlite-wasi-port
description: Design decisions and gotchas of the SQLite 3.31.1 wasm32-wasi port in /workspace/repo (os_wasi.c, build-wasi.sh)
metadata:
  type: project
---

Port lives in /workspace/repo: `src/os_wasi.c` (VFS "wasi", derived from os_unix.c), `build-wasi.sh`, `tool/wasigen.c`, shell changes in `src/shell.c.in` (built-in ext/misc extensions via sqlite3_auto_extension in open_db, chmod no-op).

Key decisions:
- Cross-process locks: lock table files in /tmp (first writable of /tmp, ".", preopens) keyed by dev/ino, guarded by mkdir mutex; owner = random id; released via atexit. WAL shm = plain -shm file, per-process heap copy + shadow, byte-diff sync at lock/unlock/barrier (push high addresses first, header last).
- Do NOT touch `manifest` (sqlite_source_id depends on its hash; already ends "alt1").
- No amalgamation: ctime.c compiled without -DSQLITE_MAX_MMAP_SIZE (else compile_options differ); all others get it.
- No HAVE_USLEEP etc. defined (native reference doesn't; busy handler uses 1s sleeps).
- Generators (opcodes, sqlite3.h, shell.c, fts5.c) are C in tool/wasigen.c run under wasmtime; verified byte-identical to the Tcl outputs. No tclsh/gcc needed.
- wasi st_blksize is 0 (division by zero in fcntlSizeHint if unguarded); directory fsync gives EBADF (ignored).
- `src/wasi_x87.c` overrides compiler-rt __addtf3/__subtf3/__multf3/__divtf3 to emulate x87 80-bit rounding (SQLite's printf/AtoF use long double; quad rounds ties differently even at 15-16 digits). Verified byte-identical to native on 60k random floats + 200k random op tests. Needs -ffp-contract=off.
- Diff-test harness gotcha: pass test scripts by absolute path or they silently run nothing.

**Why:** task spec forbids host deps and requires native-equivalent behaviour.
**How to apply:** when changing the port, rebuild with ./build-wasi.sh and diff against a native build (gcc, same -D flags + -DSQLITE_THREADSAFE=0 -DSQLITE_OMIT_LOAD_EXTENSION, ext/misc compiled in) using absolute paths in the test harness.
