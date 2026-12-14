---
name: wasi-port-design
description: "Design decisions and gotchas of the SQLite 3.31.1 wasm32-wasi port in /workspace/repo (os_wasi.c, build-wasi.sh, lock emulation)"
metadata:
  node_type: memory
  type: project
  originSessionId: e889f2eb-2cdb-408f-9d50-1dc0201d1ad7
  modified: 2026-11-23T09:17:44.477Z
---

The port lives in /workspace/repo: `src/os_wasi.c` (VFS "wasi", derived from the deleted os_unix.c), `build-wasi.sh`
(generates everything with WASI programs run under wasmtime; no tclsh), `tool/wasigen.c` (C ports of mkopcodeh/mkopcodec/
mkshellc/mksqlite3h/mkfts5c; output verified byte-identical to the TCL scripts), shell.c.in edits (builtin ext/misc auto
extensions, no pwd.h, chmod no-op, no home-dir warning).

**Why:** WASI has no fcntl locks, no mmap, readdir is unreliable while other processes add/remove files (wasmtime misses
stable entries), `fsync` on a directory fd gives EBADF, `st_blksize` is 0 (division by zero in fcntlSizeHint), directories
cannot be fsync'ed, errno numbers differ from Linux.

**How to apply:**
- Cross-process locks = per-process "slot" files `.wlk-<ino>-<slot>` (64 slots) next to the locked file, one byte per
  resource (db: PENDING/RESERVED/SHARED; shm: 8 WAL locks + DMS). Probe slots by name, never by readdir. Remove at exit.
- WAL index = heap regions + shadow copies, flushed (byte diff) and refreshed at xShmLock/xShmBarrier.
- A write lock on a read-only fd must fail with EBADF (native fcntl semantics) or read-only WAL connections delete the shm.
- Compile with -DSQLITE_BYTEORDER=1234, -DNDEBUG, no HAVE_USLEEP (matches reference busy-handler behaviour).
- Reference native build for comparisons: git archive HEAD into /tmp/ref, configure, make sqlite3.c shell.c, gcc with the
  task's -D flags (expected differences: builtin extensions, .shell/.load, mmap_size, threads, modes, memory numbers).
- sqlite_source_id ends in "alt1" in the reference too (mksourceid finds unmatched manifest files).
