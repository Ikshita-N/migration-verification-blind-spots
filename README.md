# Verification Blind Spots in Long-Horizon Code Migrations

When a coding agent can compare its work against a reference implementation, it uses that
comparison as its main check. This repository shows what happens to requirements that
comparison **cannot** reveal, such as an explicit instruction to differ from the reference.

It contains five long-horizon migration tasks in [Harbor](https://harborframework.com)
format, every agent run on them, and a report on the failures.

**📄 [Read the full report (PDF)](report/REPORT.pdf)**

## Headline result

**Model under test:** `claude-sonnet-5-5` (Claude Code agent)
**27 trials, 9 passes; mean pass@1 across tasks 31.4%.** Median trajectory: 114 steps.

- **17 of 18 failing trials** broke a requirement that the agent's own comparisons against the
  reference could not reveal. The remaining one was a connection reset during grading.
- In **Tasks 1 and 2, all 7 failing trials** reproduced the reference *against an explicit
  sentence in the instruction*. The agent made that decision 14–37% of the way into the run
  and never revisited it. Its own checks confirmed the mistake, because they compared against
  the very behaviour the instruction had ruled out.

| # | Task | Migration | Trials | Pass | pass@1 |
|---|---|---|---|---|---|
| 1 | `libsodium-autotools-to-cmake` | libsodium: Autotools → CMake | 5 | 1 | 20% |
| 2 | `sqlite-posix-to-wasi` | SQLite: POSIX → WASI | 7 | 4 | 57% |
| 3 | `httpbin-flask-to-asgi` | httpbin: Flask → Starlette | 5 | 3 | 60% |
| 4 | `jsonata-js-to-typescript` | JSONata: JavaScript → TypeScript | 5 | 0 | 0% |
| 5 | `miniserve-actix-to-axum` | miniserve: actix-web → axum | 5 | 1 | 20% |

The full write-up, with method, trajectory analysis and limitations, is in
[`report/REPORT.pdf`](report/REPORT.pdf).

## Why it matters for RL

Behaviour-preserving migrations are attractive RL environments: the reward can be computed
by running the old and new systems side by side. But an agent that learns "match the
reference" as its overriding objective will be right everywhere except where the task needs
it to deviate: a security fix, a platform restriction, a convention that no longer applies.
These tasks isolate exactly that failure.

## Repository layout

```
samples/   the five tasks (instruction.md, task.toml, environment/, tests/, solution/)
jobs/      Harbor run output for the retained tasks: agent trials, oracle and nop runs
archive/   earlier task versions, superseded and regraded runs, harbor check runs,
           and an archived Go → Zig task
logs/      console logs from oracle, nop and check runs
report/    the full report (PDF)
RUNS_INDEX.md   maps every job and trial folder to its task and outcome
```

[`RUNS_INDEX.md`](RUNS_INDEX.md) maps every job and
trial folder to its task and outcome. Each trial keeps `result.json`,
`agent/trajectory.json` and `verifier/`. The agent's final workspace snapshots
(`artifacts/`) are left out to keep the repository small.

## Task design

- **Source:** each task is adapted from
  [SWE Refactor Bench](https://github.com/Einsia/SWE-Refactor-Bench) (Apache-2.0). Upstream's
  frozen repositories, offline environments and behavioural suites are kept.
- **Verifier:** binary reward. It runs in a separate container and scores 1 only if every
  layer passes: the behavioural suite recorded from the original program, plus an LLM review
  stage.
- **Validation:** for each task the oracle (`solution/solve.sh`) scores 1 and a no-op agent
  scores 0. Everything the verifier checks is stated in `instruction.md`.
- **Offline:** trials run with no internet access. The only allowed host is the model API.

## Running a task

Requires Docker (8 GB+ memory) and Harbor:

```bash
uv tool install harbor==0.26.0
export ANTHROPIC_API_KEY=<your key>
harbor run -p samples/httpbin-flask-to-asgi -a oracle      # expect reward 1
harbor run -p samples/httpbin-flask-to-asgi -a nop         # expect reward 0
harbor run -p samples/httpbin-flask-to-asgi -a claude-code -m claude-sonnet-5-5 -k 3
harbor view jobs
```

Runs are long (agent timeout up to 9 hours) and use many tokens.

## License and attribution

The tasks derive from SWE Refactor Bench (Apache-2.0). Its `LICENSE` and `NOTICE` are kept
in each task's `tests/` folder. The migrated projects keep their own licenses: libsodium
(ISC), SQLite (public domain), httpbin (ISC), JSONata (MIT) and miniserve (MIT).

**Author:** Ikshita Nukavarapu
