# Index of `jobs/` and `archive/`

Reorganised on 2026-11-24. Nothing was deleted: every job folder that left `jobs/` was
moved, unmodified, into `archive/`. Harbor's own layout (`<job>/<trial>/`) is kept
everywhere. Reward: 1 = pass, 0 = fail.

## `jobs/`: the runs that count toward the results (22 job folders, 37 trial folders)

Each task's current version: every agent trial once, graded by the final verifier, plus
one oracle and one nop. `ls jobs/*/*/result.json` lists exactly these 37 trial folders.

| Task | Oracle | Nop | Agent trials (job → trial) | pass@1 |
|---|---|---|---|---|
| 1 `libsodium-autotools-to-cmake` | `2026-11-22__22-51-40` XgktGsX = 1 | `2026-11-22__23-34-54` tkAPpLQ = 0 | `2026-11-23__16-03-10` V4LuTwx = 0 · `2026-11-23__17-01-49` 5MRrQP5 = 0, TyFWqYF = 0 · `build01-trials-4-5` FLUoQV3 = 0, wukNapn = 1 | 1/5 |
| 2 `sqlite-posix-to-wasi` | `2026-11-23__12-08-45` hgaRbxZ = 1 | `2026-11-23__12-00-04` jBK7Vds = 0 | `2026-11-23__18-24-50` SWHXfcD = 0 · `2026-11-23__18-33-13` gmv9sPz = 1, 6nAeZCi = 0 · `2026-11-23__16-02-33` CAipyqr = 1, FB6CxW9 = 1 · `pf01-trials-6-7` 2h5ZFZa = 0, i79vJ6Q = 1 | 4/7 |
| 3 `httpbin-flask-to-asgi` | `task3-oracle` zXsBnSH = 1 | `task3-nop` CvW2uWd = 0 | `task3-examples-v2-trials` L759ENF = 1, UUvnL6e = 0, mjAsCat = 1, n8AeSuB = 0, xqZ8D2V = 1 | 3/5 |
| 4 `jsonata-js-to-typescript` | `lang07-oracle-nojudge` oPZqzyn = 1 | `lang07-nop` qU3uNvE = 0 | `lang07-trial-1-regrade` kGssuZK = 0 · `lang07-trials-2-3` 9HqoshT = 0, YPUw5nZ = 0 · `lang07-trials-4-5` THHaPF4 = 0, irceDqC = 0 | 0/5 |
| 5 `miniserve-actix-to-axum` | `2026-11-23__22-03-16` DscJcbN = 1 | `2026-11-23__22-03-21` BhBUAtV = 0 | `2026-11-23__22-18-11` orAtVc8 = 1, a5XBQMN = 0, pcS6wE4 = 0, YuNyeCC = 0, 787vYUV = 0 | 1/5 |

### Regrades

Seven trials were first graded by an earlier verifier, then regraded by the final one.
`jobs/` holds the regrade. Each regrade carries the agent's full logs (`agent/`,
including `trajectory.json`), and its `config.json` names the source trial. Reward is
the same in every case.

| Regrade in `jobs/` | Original trial (in `archive/jobs-regraded-originals/`) | Why regraded |
|---|---|---|
| V4LuTwx | A7SFTa6 (`2026-11-22__23-42-57`) | LLM judge was off at first grading |
| 5MRrQP5 | ffMLLgr (`2026-11-23__01-33-46`) | the same |
| TyFWqYF | wPK7vuB (`2026-11-23__01-33-46`) | the same |
| SWHXfcD | jHWvgKg (`2026-11-23__12-16-06`) | the same |
| gmv9sPz | e5S2gza (`2026-11-23__13-47-33`) | the same |
| 6nAeZCi | v3RssL6 (`2026-11-23__13-47-33`) | the same |
| kGssuZK | DgdaXbw (`lang07-trial-1`) | grader bug for multi-file declarations, fixed before regrading |

## `archive/`: kept for the record, not counted

| Folder | Contents |
|---|---|
| `jobs-regraded-originals/` | The 5 job folders holding the first gradings of the 7 regraded trials above |
| `jobs-superseded/<task>/` | Runs on earlier versions of the five tasks. **Task 1** pre-hardening: 3. **Task 2** pre-hardening: 12, including an intermediate oracle that scored 0. **Task 3**: 5 from the first design (with a runnable original), plus `fw01-examples-trial-1` (150-exchange examples). **Task 4**: 2 pre-hardening, plus `lang07-oracle` from before the grader fix. **Task 5** untrimmed: 4, including trials bekRJC2 = 0 and BNsWeC5 = 1 |
| `harbor-checks/` | All 10 `harbor check` runs. **Current versions:** Task 1 `2026-11-23__08-14-36` (11/11), Task 2 `2026-11-23__20-56-20` (10 pass, 1 not applicable), Task 3 `2026-11-23__20-53-12` (11/11), Task 4 `2026-11-23__17-40-16` (11/11). The other 6 are for earlier versions or archived tasks. Task 5's trimmed version has none. |
| `goyaml-go-to-zig/` | The archived goyaml task and its 5 job folders (`jobs/`) |
| `miniserve-untrimmed/`, `miniserve-separate-verifier/` | Earlier versions of Task 5's files |
| `fw01-replaced/` | Task 3's original scripts |
| `aborted-jobs/` | Runs that never started (4), the cut-off Task 5 runs, `lang07-oracle-2` |
