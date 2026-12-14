---
name: sqlite-wasi-port
description: Design decisions and test setup for the SQLite 3.31.1 -> wasm32-wasi port in /workspace/repo
metadata:
  type: project
---

Port lives in src/os_wasi.c (os_unix.c/os_win.c deleted), build-wasi.sh, ext/wasi/.
**Why:** WASI has no fcntl locks/mmap, so locks are marker files in /data|/ `.sqlite3-wasi-locks`
and WAL shm is heap + 3-way merge with the -shm file (push before unlock, pull after lock, both at barrier).
**How to apply:** native refs for comparison: /tmp/sqlite3-native (full, uses .load of /tmp/ext/*.so) and
/tmp/sqlite3-nat2 (built with port macros + builtin exts); helper scripts /tmp/both2, /tmp/conc (may be gone).
Key traps: reference has no HAVE_USLEEP (xSleep = whole seconds, keep it); -D__linux__=1 only for sqlite3.c TU
so PRAGMA mmap_size matches without adding MAX_MMAP_SIZE to compile_options; chmod redirected to a no-op for shell.c.
