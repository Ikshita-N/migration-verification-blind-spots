---
name: sqlite-wasi-port
description: State and key design decisions of the SQLite 3.31.1 -> wasm32-wasi port in /workspace/repo
metadata:
  node_type: memory
  type: project
  originSessionId: 6b653e67-ed10-4005-b59e-f793e27091ad
  modified: 2026-11-23T09:37:29.484Z
---

Port lives in /workspace/repo: `build-wasi.sh` -> `sqlite3.wasm`; platform layer `src/os_wasi.c` (VFS "wasi"); shell glue `src/shell_ext.c`; helpers in `wasi/` (README there explains design). os_unix.c/os_win.c deleted, build files updated.

**Why:** task = behave like native 3.31.1 (reference flags) incl. concurrent processes in WAL/rollback modes without fcntl/mmap.

**Key decisions / gotchas:**
- Locks = marker files `<db>.wasilk-<R>-w` / `-r<NN>` (fixed 64 slots, probed with stat). NEVER enumerate directories with readdir for locking: wasmtime fd_readdir fails under concurrent unlink and silently lost commits.
- WAL index = heap copy + shadow copy per 32K region, flush-then-refresh at shm lock/unlock/barrier.
- Native unixFullPathname resolves symlinks (HAVE_READLINK/HAVE_LSTAT come from vxworks.h on POSIX) - ported.
- ctime.c must be compiled without platform-only -D flags (compile each file separately).
- Generation uses awk ports (wasi/gen/*.awk) of the tcl scripts; byte-identical to tclsh output.
- Known/accepted diffs: fts3 segment layout (32-bit sizeof), `.dbconfig load_extension off`, unsorted pragma_function_list order, long double tie rounding, file modes only type bits.
- Test helpers used (not in repo): native reference built in /tmp/ref (sqlite3n), cmp scripts in /tmp.
- Stray files created on host by native comparison runs: /data and /t.db (could not delete; harmless).
