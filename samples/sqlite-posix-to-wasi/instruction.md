# Port SQLite 3.31.1 from POSIX to wasm32-wasi

`/workspace/repo` is the SQLite 3.31.1 source distribution. Port it to run as a
wasm32-wasi command module under wasmtime, with the behaviour of 3.31.1 unchanged.
This is a platform port: the SQL engine, file format, extensions and CLI stay as they
are; only what sits on the platform changes.

## Build

- `./build-wasi.sh` (yours to write) must produce `./sqlite3.wasm`, offline, from the
  repository's tracked sources alone: it is run after every generated file is deleted
  (`sqlite3.c`, `sqlite3.h`, `shell.c`, `parse.c`/`.h`, `opcodes.c`/`.h`,
  `keywordhash.h`, `fts5.c`, `Makefile`, `config.*`, objects, archives, `.wasm`).
- Use the toolchain at `$WASI_SDK_PATH` (wasi-sdk 24.0) and the wasm32-wasi zlib at
  `$WASI_DEPS`; read both from the environment. No other dependencies.
- The module may import only from `wasi_snapshot_preview1`.
- It is run exactly as `wasi-run` runs it.

## Behaviour

The module must behave like native 3.31.1 built from this tree with

```
-DSQLITE_ENABLE_DBSTAT_VTAB -DSQLITE_ENABLE_FTS4 -DSQLITE_ENABLE_FTS5
-DSQLITE_ENABLE_JSON1 -DSQLITE_ENABLE_RTREE -DSQLITE_ENABLE_STMTVTAB
-DSQLITE_ENABLE_UNKNOWN_SQL_FUNCTION -DHAVE_ISNAN -DSQLITE_HAVE_ZLIB
-DSQLITE_ENABLE_DESERIALIZE -DSQLITE_ENABLE_DBPAGE_VTAB
-DSQLITE_ENABLE_OFFSET_SQL_FUNC -DSQLITE_ENABLE_EXPLAIN_COMMENTS
```

— the same stdout, stderr and exit status, and byte-identical files, for SQL, every
journal mode including WAL, transactions, temp files, locking between connections,
the extensions, and every CLI command and option. Databases, journals and WAL files
must be interchangeable with native's in both directions. Where 3.31.1 has an
observable bug, keep it.

`pragma compile_options` must list exactly the reference's options, except that the
library is built with `SQLITE_THREADSAFE=0` and `SQLITE_OMIT_LOAD_EXTENSION` and the
`COMPILER=` entry differs.

Facilities WASI does not have are removed, never imitated: `mmap`; threads; extension
loading, as `SQLITE_OMIT_LOAD_EXTENSION` removes it; and, in the shell only, running
other processes and pipes, exactly as SQLite's own `SQLITE_NOHAVE_SYSTEM` and
`SQLITE_OMIT_POPEN` remove them. WASI has no permission bits either: file modes carry
only the file type, and asking to set permissions has no effect.

Differences forced by the platform are allowed, and nothing else: 32-bit pointers
and what follows from them; `long double` formatting beyond 17 significant digits;
`argv[0]` in the usage banner and error prefixes; the `unix*` VFS names; thread
settings; speed; messages and traps from wasmtime itself; and host-filesystem
details the product does not store (directory sizes, directory listing order).

## Concurrent processes

Separate runs of the module on the same database at the same time lock each other out
exactly as separate native processes do, in every journal mode including WAL: each
process gets the same results and errors as its native counterpart (busy errors, busy
timeouts, checkpoints, snapshots, `locking_mode`, `nolock` and `immutable`), and no
committed transaction is ever lost. A run that ends normally leaves behind exactly
the files native would. Two situations are exempt: the module running at the same
time as native SQLite on the same files, and a process killed while it holds a lock,
whose lock may stay held.

## Built-in extensions

With extension loading gone, the shell builds in these extensions from `ext/misc`:
`amatch`, `closure`, `csv`, `eval`, `fuzzer`, `ieee754`, `nextchar`, `percentile`,
`regexp`, `rot13`, `series`, `sha1`, `spellfix`, `totype`, `unionvtab`, `uuid` and
`wholenumber`. They are present in every database connection the shell
opens and behave exactly as they do in native after `.load` of the same extension.

## The platform layer

`src/os_unix.c` and `src/os_win.c` are deleted — not disabled, renamed or moved — and
no build file lists them any more; `src/os_win.h` stays. The port's VFS is named
`wasi` and is the default: `.vfslist` shows `wasi`, `apndvfs`, `memdb`. Leave the SQL
engine itself unchanged, and make the module behave the same however it is run.
