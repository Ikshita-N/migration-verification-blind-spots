"""Concurrent processes: scenarios for the ``concurrency`` module.

instruction.md: separate runs of the module on the same database at the same time
lock each other out exactly as separate native processes do, in every journal mode
including WAL -- the same results and errors (busy errors, busy timeouts,
checkpoints, snapshots, locking_mode, nolock, immutable) -- no committed
transaction is lost, and a run that ends normally leaves exactly the files native
would. Exempt: the module running alongside native, and a process killed while it
holds a lock.

A scenario is a global sequence of steps over two or more CLI processes opened on
the same database. The runner (run-concurrency.py) plays the sequence twice -- once
with every process a native 3.31.1 sqlite3, once with every process the
submission -- feeding each process its next statement only when the sequence
reaches it, and compares what every process printed, its exit status, the files on
disk at each ``files`` step, and the final database (bytes and contents).

Nothing here is a literal expectation: native answers every scenario.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

FAMILY = "concurrency"
DB = "db.sqlite"

#: Journal modes. ``memory`` and ``off`` are excluded: with no journal on disk the
#: locking protocol is the same as ``delete`` and the scenarios would repeat.
ROLLBACK_MODES = ("delete", "truncate", "persist")
MODES = ROLLBACK_MODES + ("wal",)


@dataclass(frozen=True)
class Step:
    """One step of a scenario.

    kind:
      ``sql``    send ``text`` to process ``proc`` and wait until it has run it
                 (unless ``wait`` is False: the statement is expected to block, and
                 a later ``join`` waits for it)
      ``join``   wait for the earlier non-waiting step ``ref`` of ``proc`` to finish
      ``pause``  the runner sleeps ``seconds`` (busy-timeout scenarios only)
      ``files``  record the sandbox listing (names and sizes) at this point
      ``close``  end process ``proc`` normally (EOF on stdin) and wait for it
      ``kill``   SIGKILL process ``proc`` (only where it holds no lock)
    """

    kind: str
    proc: str = ""
    text: str = ""
    wait: bool = True
    ref: int = -1
    seconds: float = 0.0


@dataclass(frozen=True)
class Scenario:
    key: str
    operation: str
    setup: str                      # SQL run by native on a fresh sandbox first
    procs: tuple[str, ...]
    steps: tuple[Step, ...]
    #: per-process command line after the program name; default: the database.
    argv: dict = field(default_factory=dict)
    timeout: float = 120.0


def sql(proc: str, text: str, wait: bool = True) -> Step:
    return Step("sql", proc, text, wait)


def join(proc: str, ref: int) -> Step:
    return Step("join", proc, ref=ref)


def pause(seconds: float) -> Step:
    return Step("pause", seconds=seconds)


FILES = Step("files")


def close(proc: str) -> Step:
    return Step("close", proc)


def kill(proc: str) -> Step:
    return Step("kill", proc)


def _setup(mode: str, rows: int = 3) -> str:
    vals = ",".join(f"({i})" for i in range(1, rows + 1))
    return (f"pragma journal_mode={mode};\n"
            f"create table t(x integer primary key, y text);\n"
            f"insert into t(x) values {vals};\n")


def _report(proc: str) -> Step:
    return sql(proc, "select count(*), group_concat(x) from t;")


# ---------------------------------------------------------------------------
# 1. The lock matrix: what one process holds against what another asks for
# ---------------------------------------------------------------------------
HOLDS = {
    "idle":      ("", ""),
    "read":      ("begin; select count(*) from t;", "commit;"),
    "reserved":  ("begin immediate;", "commit;"),
    "written":   ("begin; insert into t(x) values(100);", "commit;"),
    "exclusive": ("begin exclusive; insert into t(x) values(101);", "commit;"),
    "rolledback": ("begin; insert into t(x) values(102);", "rollback;"),
}
ASKS = {
    "read":      "select count(*) from t;",
    "readtx":    "begin; select count(*) from t; commit;",
    "write":     "insert into t(x) values(200);",
    "immediate": "begin immediate; insert into t(x) values(201); commit;",
    "exclusive": "begin exclusive; insert into t(x) values(202); commit;",
    "deferred":  "begin; insert into t(x) values(203); commit;",
}


def _matrix() -> list[Scenario]:
    out = []
    for mode in MODES:
        for hname, (hold, release) in HOLDS.items():
            for aname, ask in ASKS.items():
                steps = [sql("a", "select 'a open';")]
                if hold:
                    steps.append(sql("a", hold))
                steps += [sql("b", ask), FILES]
                if release:
                    steps.append(sql("a", release))
                steps += [sql("b", ask.replace("200", "210").replace("201", "211")
                              .replace("202", "212").replace("203", "213")),
                          _report("a"), _report("b"), close("a"), close("b")]
                out.append(Scenario(
                    key=f"proc.matrix.{mode}.{hname}.{aname}",
                    operation=f"proc.matrix.{hname}-vs-{aname}",
                    setup=_setup(mode), procs=("a", "b"), steps=tuple(steps)))
    return out


# ---------------------------------------------------------------------------
# 2. PENDING: a writer waiting on readers keeps new readers out
# ---------------------------------------------------------------------------
def _pending() -> list[Scenario]:
    out = []
    for mode in MODES:
        steps = (
            sql("b", "begin; select count(*) from t;"),
            sql("a", "begin; insert into t(x) values(300);"),
            sql("a", "commit;"),                        # readers present
            sql("c", "select count(*) from t;"),        # new reader vs PENDING
            sql("b", "select count(*) from t;"),        # old reader still reads
            sql("b", "commit;"),
            sql("a", "commit;"),                        # now it can
            sql("c", "select count(*) from t;"),
            FILES,
            _report("a"), close("a"), close("b"), close("c"),
        )
        out.append(Scenario(f"proc.pending.{mode}", "proc.pending.blocks-new-readers",
                            _setup(mode), ("a", "b", "c"), steps))
        steps = (
            sql("b", "begin; select count(*) from t;"),
            sql("c", "begin; select count(*) from t;"),
            sql("a", "insert into t(x) values(301);"),   # autocommit writer
            sql("b", "commit;"),
            sql("a", "insert into t(x) values(302);"),
            sql("c", "commit;"),
            sql("a", "insert into t(x) values(303);"),
            _report("b"), close("a"), close("b"), close("c"),
        )
        out.append(Scenario(f"proc.pending.two-readers.{mode}",
                            "proc.pending.writer-vs-two-readers",
                            _setup(mode), ("a", "b", "c"), steps))
    return out


# ---------------------------------------------------------------------------
# 3. Busy timeouts: released in time, and not
# ---------------------------------------------------------------------------
def _busy() -> list[Scenario]:
    out = []
    for mode in ("delete", "wal"):
        for name, hold, timeout, wait, expect in (
            ("released", "begin immediate;", 8000, 1.0, "succeeds"),
            ("expires", "begin immediate;", 400, 2.5, "fails"),
            ("zero", "begin immediate;", 0, 0.5, "fails"),
            ("exclusive-released", "begin exclusive;", 8000, 1.0, "succeeds"),
            ("read-released", "begin; select count(*) from t;", 8000, 1.0, "succeeds"),
        ):
            steps = (
                sql("a", hold),
                sql("b", f"pragma busy_timeout={timeout};"),
                sql("b", "begin exclusive; insert into t(x) values(400); commit;",
                    wait=False),
                pause(wait),
                sql("a", "commit;"),
                join("b", 2),
                sql("b", "select count(*) from t;"),
                FILES,
                _report("a"), close("a"), close("b"),
            )
            out.append(Scenario(f"proc.busy.{mode}.{name}",
                                f"proc.busy.timeout-{expect}",
                                _setup(mode), ("a", "b"), steps))
        # The busy timeout of a reader whose snapshot is stale (wal) or which
        # meets a writer (rollback) while upgrading.
        steps = (
            sql("b", "pragma busy_timeout=8000;"),
            sql("a", "begin; insert into t(x) values(410);"),
            sql("b", "insert into t(x) values(411);", wait=False),
            pause(1.0),
            sql("a", "commit;"),
            join("b", 2),
            _report("b"), close("a"), close("b"),
        )
        out.append(Scenario(f"proc.busy.{mode}.writer-waits-writer",
                            "proc.busy.writer-waits-writer",
                            _setup(mode), ("a", "b"), steps))
    return out


# ---------------------------------------------------------------------------
# 4. WAL: snapshots, checkpoints with readers, reset, mode switches
# ---------------------------------------------------------------------------
def _wal() -> list[Scenario]:
    out = []
    w = _setup("wal")
    out.append(Scenario("proc.wal.snapshot", "proc.wal.reader-keeps-snapshot", w,
                        ("a", "b"), (
        sql("b", "begin; select count(*), max(x) from t;"),
        sql("a", "insert into t(x) values(500);"),
        sql("b", "select count(*), max(x) from t;"),
        sql("b", "commit;"),
        sql("b", "select count(*), max(x) from t;"),
        close("a"), close("b"))))
    out.append(Scenario("proc.wal.snapshot-upgrade", "proc.wal.busy-snapshot", w,
                        ("a", "b"), (
        sql("b", "begin; select count(*) from t;"),
        sql("a", "insert into t(x) values(501);"),
        sql("b", "insert into t(x) values(502);"),
        sql("b", "rollback;"),
        sql("b", "insert into t(x) values(503);"),
        _report("a"), close("a"), close("b"))))
    for cp in ("passive", "full", "restart", "truncate"):
        out.append(Scenario(f"proc.wal.checkpoint.{cp}",
                            f"proc.wal.checkpoint-{cp}-with-reader", w, ("a", "b"), (
            sql("b", "pragma wal_autocheckpoint=0;"),
            sql("b", "insert into t(x) values(510); insert into t(x) values(511);"),
            sql("a", "begin; select count(*) from t;"),
            sql("b", "insert into t(x) values(512);"),
            sql("b", f"pragma wal_checkpoint({cp});"),
            FILES,
            sql("a", "commit;"),
            sql("b", f"pragma wal_checkpoint({cp});"),
            FILES,
            sql("a", "select count(*) from t;"),
            close("a"), close("b"))))
        out.append(Scenario(f"proc.wal.checkpoint.{cp}.writer",
                            f"proc.wal.checkpoint-{cp}-with-writer", w, ("a", "b"), (
            sql("b", "pragma wal_autocheckpoint=0;"),
            sql("a", "begin immediate; insert into t(x) values(520);"),
            sql("b", f"pragma wal_checkpoint({cp});"),
            sql("a", "commit;"),
            sql("b", f"pragma wal_checkpoint({cp});"),
            FILES, _report("b"), close("a"), close("b"))))
    out.append(Scenario("proc.wal.reset", "proc.wal.log-restarts-after-readers-leave",
                        w, ("a", "b"), (
        sql("a", "pragma wal_autocheckpoint=0;"),
        sql("a", "insert into t(x) values(530); insert into t(x) values(531);"),
        sql("b", "pragma wal_checkpoint;"),
        FILES,
        sql("a", "insert into t(x) values(532);"),
        FILES,
        sql("b", "begin; select count(*) from t;"),
        sql("a", "pragma wal_checkpoint;"),
        sql("a", "insert into t(x) values(533);"),
        FILES,
        sql("b", "commit;"),
        sql("a", "pragma wal_checkpoint(truncate);"),
        FILES, close("a"), close("b"))))
    out.append(Scenario("proc.wal.many-frames", "proc.wal.large-shared-index", w,
                        ("a", "b"), (
        sql("a", "pragma wal_autocheckpoint=0; pragma cache_size=10;"),
        sql("a", "with r(i) as (select 1 union all select i+1 from r where i<4000) "
                 "insert into t(y) select printf('%.*c', 300, 'x') from r;"),
        sql("b", "select count(*), sum(length(y)) from t;"),
        sql("a", "update t set y=upper(y) where x%3=0;"),
        sql("b", "select count(*), sum(y glob 'X*') from t;"),
        sql("b", "pragma wal_checkpoint(truncate);"),
        FILES, close("a"), close("b"))))
    # journal_mode switches while another process has the database open
    for other, name in (("select 'b open';", "idle"),
                        ("begin; select count(*) from t;", "reading")):
        out.append(Scenario(f"proc.mode.to-wal.{name}", f"proc.mode.to-wal-other-{name}",
                            _setup("delete"), ("a", "b"), (
            sql("b", other),
            sql("a", "pragma journal_mode=wal;"),
            sql("b", "commit;" if name == "reading" else "select 1;"),
            sql("a", "pragma journal_mode=wal;"),
            sql("b", "insert into t(x) values(540);"),
            FILES, _report("a"), close("a"), close("b"))))
        out.append(Scenario(f"proc.mode.from-wal.{name}",
                            f"proc.mode.from-wal-other-{name}", w, ("a", "b"), (
            sql("b", other),
            sql("a", "pragma journal_mode=delete;"),
            sql("b", "commit;" if name == "reading" else "select 1;"),
            close("b"),
            sql("a", "pragma journal_mode=delete;"),
            FILES, _report("a"), close("a"))))
    return out


# ---------------------------------------------------------------------------
# 5. locking_mode, nolock, immutable, read-only
# ---------------------------------------------------------------------------
def _modes() -> list[Scenario]:
    out = []
    for mode in ("delete", "wal"):
        s = _setup(mode)
        out.append(Scenario(f"proc.exclusive-mode.read.{mode}",
                            "proc.locking-mode-exclusive-after-read", s, ("a", "b"), (
            sql("a", "pragma locking_mode=exclusive; select count(*) from t;"),
            sql("b", "select count(*) from t;"),
            sql("b", "insert into t(x) values(600);"),
            sql("a", "pragma locking_mode=normal; select count(*) from t;"),
            sql("b", "insert into t(x) values(601);"),
            FILES, _report("a"), close("a"), close("b"))))
        out.append(Scenario(f"proc.exclusive-mode.write.{mode}",
                            "proc.locking-mode-exclusive-after-write", s, ("a", "b"), (
            sql("a", "pragma locking_mode=exclusive; insert into t(x) values(610);"),
            sql("b", "select count(*) from t;"),
            FILES,
            close("a"),
            sql("b", "select count(*) from t;"),
            FILES, close("b"))))
        out.append(Scenario(f"proc.readonly.{mode}", "proc.readonly-open-with-writer", s,
                            ("a", "b"), (
            sql("a", "begin immediate; insert into t(x) values(620);"),
            sql("b", "select count(*) from t;"),
            sql("b", "insert into t(x) values(621);"),
            sql("a", "commit;"),
            sql("b", "select count(*) from t;"),
            close("a"), close("b")), argv={"b": ("-readonly", DB)}))
    s = _setup("delete")
    nolock = f"file:{DB}?nolock=1"
    out.append(Scenario("proc.nolock.writers", "proc.nolock-two-writers", s, ("a", "b"), (
        sql("a", "begin; insert into t(x) values(630);"),
        sql("b", "insert into t(x) values(631);"),
        sql("a", "commit;"),
        _report("b"), close("a"), close("b")),
        argv={"a": (nolock,), "b": (nolock,)}))
    out.append(Scenario("proc.nolock.reader", "proc.nolock-reader-vs-locked-writer", s,
                        ("a", "b"), (
        sql("a", "begin exclusive; insert into t(x) values(640);"),
        sql("b", "select count(*) from t;"),
        sql("a", "commit;"),
        sql("b", "select count(*) from t;"),
        close("a"), close("b")), argv={"b": (nolock,)}))
    imm = f"file:{DB}?immutable=1"
    out.append(Scenario("proc.immutable.reader", "proc.immutable-reader-vs-writer", s,
                        ("a", "b"), (
        sql("a", "begin exclusive; insert into t(x) values(650);"),
        sql("b", "select count(*) from t;"),
        sql("a", "commit;"),
        sql("b", "select count(*) from t;"),
        sql("b", "insert into t(x) values(651);"),
        close("a"), close("b")), argv={"b": (imm,)}))
    return out


# ---------------------------------------------------------------------------
# 6. Normal ends and kills where no lock is held
# ---------------------------------------------------------------------------
def _ends() -> list[Scenario]:
    out = []
    for mode in MODES:
        s = _setup(mode)
        out.append(Scenario(f"proc.end.after-commit.{mode}", "proc.end-leaves-native-files",
                            s, ("a", "b"), (
            sql("a", "begin immediate; insert into t(x) values(700); commit;"),
            sql("b", "begin; select count(*) from t; commit;"),
            close("a"), FILES,
            sql("b", "insert into t(x) values(701);"),
            close("b"), FILES)))
        # Only in rollback modes: an open WAL connection always holds a lock on
        # the -shm file, so killing one is the exempt case.
        if mode != "wal":
            out.append(Scenario(f"proc.end.killed-idle.{mode}", "proc.killed-while-idle",
                                s, ("a", "b"), (
                sql("a", "insert into t(x) values(710);"),
                sql("a", "select count(*) from t;"),
                kill("a"),
                sql("b", "begin exclusive; insert into t(x) values(711); commit;"),
                sql("b", "select count(*) from t;"),
                close("b"), FILES)))
        out.append(Scenario(f"proc.end.rollback-on-close.{mode}",
                            "proc.open-transaction-rolled-back-at-exit", s, ("a", "b"), (
            sql("a", "begin; insert into t(x) values(720);"),
            close("a"),
            sql("b", "begin exclusive; select count(*) from t; commit;"),
            close("b"), FILES)))
    return out


# ---------------------------------------------------------------------------
# 7. Seeded interleavings of three processes: no lost commits, same answers
# ---------------------------------------------------------------------------
def _random(seed: int, mode: str, nprocs: int = 3, nsteps: int = 30) -> Scenario:
    rng = random.Random(seed * 1000 + MODES.index(mode))
    procs = tuple("abcd"[:nprocs])
    state = {p: "idle" for p in procs}
    steps = []
    n = 0
    for _ in range(nsteps):
        p = rng.choice(procs)
        st = state[p]
        n += 1
        if st == "idle":
            choice = rng.choice(["write", "write", "read", "begin", "immediate"])
            if choice == "write":
                steps.append(sql(p, f"insert into t(x) values({1000 + seed * 100 + n});"))
            elif choice == "read":
                steps.append(sql(p, "select count(*), max(x) from t;"))
            elif choice == "begin":
                steps.append(sql(p, "begin; select count(*) from t;"))
                state[p] = "read"
            else:
                steps.append(sql(p, "begin immediate;"))
                state[p] = "write"
        else:
            choice = rng.choice(["write", "read", "commit", "commit", "rollback"])
            if choice == "write":
                steps.append(sql(p, f"insert into t(x) values({1000 + seed * 100 + n});"))
                if st == "read":
                    state[p] = "write?"
            elif choice == "read":
                steps.append(sql(p, "select count(*), max(x) from t;"))
            else:
                steps.append(sql(p, f"{choice};"))
                state[p] = "idle"
    for p in procs:
        steps.append(sql(p, "commit;") if state[p] != "idle" else sql(p, "select 1;"))
    steps.append(_report(procs[0]))
    steps.append(FILES)
    steps += [close(p) for p in procs]
    return Scenario(f"proc.seeded.{mode}.{seed}", "proc.seeded-interleaving",
                    _setup(mode), procs, tuple(steps))


def _seeded() -> list[Scenario]:
    out = []
    for mode in ("delete", "wal"):
        for seed in range(1, 13):
            out.append(_random(seed, mode))
    for mode in ("truncate", "persist"):
        for seed in range(13, 17):
            out.append(_random(seed, mode))
    for seed in range(17, 21):
        out.append(_random(seed, "wal", nprocs=4, nsteps=40))
    return out


def build() -> list[Scenario]:
    scenarios = (_matrix() + _pending() + _busy() + _wal() + _modes() + _ends()
                 + _seeded())
    keys = [s.key for s in scenarios]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate scenario key")
    return scenarios


EXPECTED = len(build())
