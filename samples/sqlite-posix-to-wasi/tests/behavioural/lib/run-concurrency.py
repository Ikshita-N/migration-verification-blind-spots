"""The ``concurrency`` module: play every scenario with native and with the port.

Each scenario (cases_concurrency.py) is a global sequence of steps over several CLI
processes on one database. It is played twice in fresh sandboxes: once with every
process the native reference, once with every process the submission. A process is
fed its next statement only when the sequence reaches it, so it blocks on stdin in
between -- no spinning, no timing races -- and reports that a statement has run by
writing a marker file, ``.sync/d<step>``, with SQL (fileio's ``writefile``), which
both implementations have.

Compared per scenario: every process's stdout, stderr and exit status; the sandbox
listing (names and sizes) at each ``files`` step and at the end; and the final
database, as raw bytes and as native reads it (``integrity_check`` and ``.dump``).
A scenario agrees only if all of it does.

Usage in the suite: ``SRB_MODULE_ID=concurrency``, targets from the build ledger.
By hand: ``run-concurrency.py --native BIN --wasm MODULE [--wasmtime BIN] [-k KEY]``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

import cases_concurrency as cc

BASE_ENV = {
    "LANG": "C", "LC_ALL": "C", "TZ": "UTC", "PATH": "/usr/bin:/bin",
    "HOME": "/tmp", "TMPDIR": "/tmp", "SQLITE_TMPDIR": "/tmp",
}
STEP_TIMEOUT = 60.0


class Impl:
    def __init__(self, name: str, native: str | None = None,
                 wasm: str | None = None, wasmtime: str | None = None) -> None:
        self.name, self.native, self.wasm, self.wasmtime = name, native, wasm, wasmtime

    def argv(self, args: tuple[str, ...], sandbox: str, tmpdir: str) -> list[str]:
        if self.native:
            return [self.native, *args]
        cmd = [self.wasmtime, "run", "--dir", f"{sandbox}::/data",
               "--dir", f"{tmpdir}::/tmp", "--dir", f"{sandbox}::."]
        for k, v in sorted(BASE_ENV.items()):
            cmd += ["--env", f"{k}={v}"]
        return cmd + [self.wasm, *args]

    def env(self, tmpdir: str) -> dict[str, str]:
        env = dict(BASE_ENV)
        if self.native:
            env["TMPDIR"] = env["SQLITE_TMPDIR"] = tmpdir
        return env


#: The files native's VFS can have beside a database while it is in use. Lock
#: files are how a WASI port must lock across processes (it has no fcntl()), and
#: they exist only while a lock is held, so a listing taken mid-run compares just
#: these names; the listing at the end compares everything (instruction.md: "a run
#: that ends normally leaves behind exactly the files native would").
NATIVE_NAMES = {cc.DB + suffix for suffix in ("", "-journal", "-wal", "-shm")}


def _listing(sandbox: str, midrun: bool = False) -> list[list]:
    out = []
    for name in sorted(os.listdir(sandbox)):
        if name == ".sync" or (midrun and name not in NATIVE_NAMES):
            continue
        p = os.path.join(sandbox, name)
        out.append([name, os.path.getsize(p) if os.path.isfile(p) else "dir"])
    return out


def _clean(text: str) -> str:
    return "\n".join(ln for ln in text.splitlines() if "sqliterc" not in ln)


def play(sc: cc.Scenario, impl: Impl, reference: str) -> dict:
    root = tempfile.mkdtemp(prefix="pf01-proc-")
    sandbox, tmpdir = os.path.join(root, "data"), os.path.join(root, "tmp")
    sync = os.path.join(sandbox, ".sync")
    os.makedirs(sync)
    os.makedirs(tmpdir)
    obs: dict = {"events": [], "procs": {}}
    procs: dict[str, subprocess.Popen] = {}
    outs: dict[str, tuple] = {}
    try:
        subprocess.run([reference, cc.DB], input=sc.setup.encode(), cwd=sandbox,
                       capture_output=True, timeout=60, env=BASE_ENV)
        for p in sc.procs:
            args = tuple(sc.argv.get(p, (cc.DB,)))
            so = open(os.path.join(root, f"{p}.out"), "wb")
            se = open(os.path.join(root, f"{p}.err"), "wb")
            procs[p] = subprocess.Popen(impl.argv(args, sandbox, tmpdir),
                                        stdin=subprocess.PIPE, stdout=so, stderr=se,
                                        cwd=sandbox, env=impl.env(tmpdir))
            outs[p] = (so, se)

        def wait_marker(k: int) -> bool:
            path = os.path.join(sync, f"d{k}")
            end = time.time() + STEP_TIMEOUT
            while time.time() < end:
                if os.path.exists(path):
                    return True
                time.sleep(0.01)
            return False

        for k, st in enumerate(sc.steps):
            if st.kind == "sql":
                pr = procs[st.proc]
                try:
                    pr.stdin.write(f"{st.text}\nselect writefile('.sync/d{k}','x');\n"
                                   .encode())
                    pr.stdin.flush()
                except (BrokenPipeError, ValueError):
                    obs["events"].append([k, f"process {st.proc} already ended"])
                    break
                if st.wait and not wait_marker(k):
                    obs["events"].append([k, "stuck"])
                    break
            elif st.kind == "join":
                if not wait_marker(st.ref):
                    obs["events"].append([k, "stuck"])
                    break
            elif st.kind == "pause":
                time.sleep(st.seconds)
            elif st.kind == "files":
                obs["events"].append([k, "files", _listing(sandbox, midrun=True)])
            elif st.kind == "close":
                pr = procs[st.proc]
                try:
                    pr.stdin.close()
                except BrokenPipeError:
                    pass
                try:
                    pr.wait(timeout=STEP_TIMEOUT)
                except subprocess.TimeoutExpired:
                    obs["events"].append([k, "stuck-at-exit"])
                    break
            elif st.kind == "kill":
                procs[st.proc].send_signal(signal.SIGKILL)
                procs[st.proc].wait()
    finally:
        for p, pr in procs.items():
            if pr.poll() is None:
                try:
                    if pr.stdin and not pr.stdin.closed:
                        pr.stdin.close()
                    pr.wait(timeout=10)
                except Exception:  # noqa: BLE001
                    pr.kill()
                    pr.wait()
        for p, (so, se) in outs.items():
            so.close()
            se.close()
            with open(os.path.join(root, f"{p}.out"), "rb") as f:
                out = f.read().decode("utf-8", "replace")
            with open(os.path.join(root, f"{p}.err"), "rb") as f:
                err = f.read().decode("utf-8", "replace")
            obs["procs"][p] = {"stdout": _clean(out), "stderr": _clean(err),
                               "exit": procs[p].returncode}
        obs["final_files"] = _listing(sandbox) if os.path.isdir(sandbox) else []
        dbp = os.path.join(sandbox, cc.DB)
        if os.path.exists(dbp):
            with open(dbp, "rb") as f:
                obs["db_sha256"] = hashlib.sha256(f.read()).hexdigest()
            read = subprocess.run([reference, cc.DB],
                                  input=b"pragma integrity_check;\n.dump\n",
                                  cwd=sandbox, capture_output=True, timeout=60,
                                  env=BASE_ENV)
            obs["native_read"] = read.stdout.decode("utf-8", "replace")
        shutil.rmtree(root, ignore_errors=True)
    return obs


def _diff(want: dict, got: dict) -> str:
    notes = []
    for p, w in want["procs"].items():
        g = got["procs"].get(p, {})
        for key in ("stdout", "stderr", "exit"):
            if w.get(key) != g.get(key):
                notes.append(f"process {p} {key}: native={w.get(key)!r} "
                             f"port={g.get(key)!r}"[:600])
    for key in ("events", "final_files", "db_sha256", "native_read"):
        if want.get(key) != got.get(key):
            notes.append(f"{key}: native={json.dumps(want.get(key))[:300]} "
                         f"port={json.dumps(got.get(key))[:300]}")
    return "; ".join(notes)


def run(scenarios, native: Impl, port: Impl, reference: str, workers: int):
    def one(sc):
        want = play(sc, native, reference)
        got = play(sc, port, reference)
        detail = _diff(want, got)
        return {"id": sc.key, "title": sc.operation, "ok": not detail,
                "weight": 1, "detail": detail or "agrees with native"}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(one, scenarios))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--native")
    ap.add_argument("--wasm")
    ap.add_argument("--wasmtime", default="/opt/wasmtime/wasmtime")
    ap.add_argument("--port-native", help="treat a second native binary as the port")
    ap.add_argument("-k", "--key", default="")
    ap.add_argument("-j", "--workers", type=int,
                    default=int(os.environ.get("SRB_PROC_WORKERS", "2")))
    ap.add_argument("--json", help="write results here")
    args = ap.parse_args()

    scenarios = [s for s in cc.build() if args.key in s.key]
    in_suite = bool(os.environ.get("SRB_RESULT")) and not args.native
    if in_suite:
        import builds
        import report
        ledger = builds.Ledger.load()
        reference = ledger.reference
        native = Impl("native", native=reference)
        port = (Impl("port", native=ledger.wasm) if ledger.is_native
                else Impl("port", wasm=ledger.wasm, wasmtime=ledger.wasmtime))
    else:
        reference = args.native
        native = Impl("native", native=reference)
        port = (Impl("port", native=args.port_native) if args.port_native
                else Impl("port", wasm=args.wasm, wasmtime=args.wasmtime))

    started = time.time()
    checks = run(scenarios, native, port, reference, args.workers)
    passed = sum(c["ok"] for c in checks)
    print(f"concurrency: {passed}/{len(checks)} scenarios agree with native "
          f"in {time.time() - started:.0f}s")
    for c in checks:
        if not c["ok"]:
            print(f"  FAIL {c['id']}: {c['detail'][:400]}")
    if in_suite:
        count_ok = len(checks) == cc.EXPECTED
        report.write({"checks": [{
            "id": "case-count", "title": f"the concurrency module ran all "
            f"{cc.EXPECTED} of its scenarios", "ok": count_ok, "required": True,
            "weight": 1, "detail": f"ran {len(checks)}, expected {cc.EXPECTED}"}]
            + checks, "metadata": {"module": "concurrency", "passed": passed,
                                   "cases": len(checks)}})
    if args.json:
        with open(args.json, "w") as f:
            json.dump(checks, f, indent=1)
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
