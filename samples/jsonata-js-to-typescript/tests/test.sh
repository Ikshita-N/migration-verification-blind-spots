#!/bin/bash
# Verifier for jsonata-js-to-typescript (SWE Refactor Bench lang07).
#
# Runs in its own container (task.toml: [verifier] environment_mode = "separate",
# image = tests/Dockerfile): the agent's container, with whatever it built or left
# running, is gone. Harbor hands over only /workspace/repo, collected with the
# exclusions in task.toml (dist/ among them: the submission is rebuilt from source).
#
# Four layers, in order; each runs only if every layer before it passed:
#   1. pregate      the mechanical facts of upstream's stage-1 gates, tests/pregate.py
#   2. behavioural  upstream stage 2's 15 modules over 13,940 frozen cases,
#                   unchanged; every scored check must pass
#   2b. extended    the exact syntax-tree type, the ES module and browser builds, and
#                   the three builds agreeing (tests/extended/check.py); all must pass
#   3. LLM judge    upstream stage 1's ten gates, read against the original by
#                   claude-sonnet-5-5; three reviews vote, as upstream. On by
#                   default; SRB_JUDGE=0 switches it off.
#
# Layers 1, 2 and 2b build and run the submission, so they run as the unprivileged
# user `grader`, without the API key, while the only copy of the original sits in a
# root-only directory. Layer 3 unpacks that copy only after the others have ended
# and every `grader` process has been killed. Binary reward: 1 iff every layer passed.
set -u
LOG=/logs/verifier
mkdir -p "$LOG"
echo 0 > "$LOG/reward.txt"

export PYTHONPATH=/opt/swerefactor
export PYTHONDONTWRITEBYTECODE=1
AS_GRADER=(runuser -u grader -- env -u ANTHROPIC_API_KEY -u ANTHROPIC_AUTH_TOKEN
           HOME=/tmp/grader-home PYTHONPATH=/opt/swerefactor PYTHONDONTWRITEBYTECODE=1)

# The graded copy: the collected artifact, never modified in place.
G=/tmp/graded/workspace/repo
rm -rf /tmp/graded /tmp/grader-home /tmp/s2; mkdir -p "$G" /tmp/grader-home /tmp/s2/results
tar -C /workspace/repo -cf - . | tar -C "$G" -xf -
rm -rf "$G/dist" "$G/node_modules"
chown -R grader:grader /tmp/graded /tmp/grader-home /tmp/s2

# --- 1. pregate ----------------------------------------------------------------
if "${AS_GRADER[@]}" python3 /tests/pregate.py "$G" /tmp/s2/pregate.json; then PRE_OK=1; else PRE_OK=0; fi
cp /tmp/s2/pregate.json "$LOG/pregate.json" 2>/dev/null

# --- 2. behavioural ------------------------------------------------------------
S2_OK=0
if [ "$PRE_OK" = 1 ]; then
    "${AS_GRADER[@]}" python3 -m swerefactor behavioural --task-dir / --repo "$G" \
        --results /tmp/s2/results --work /tmp/s2/work > "$LOG/behavioural.log" 2>&1
    cp /tmp/s2/results/behavioural.json "$LOG/behavioural.json" 2>/dev/null
    tail -25 "$LOG/behavioural.log"
    if python3 - <<'PY'
import sys
from swerefactor import config, result, scoring
ev = config.Evaluation.load("/tests/evaluation.toml")
try:
    res = result.StageResult.read("/logs/verifier/behavioural.json")
except Exception as exc:
    print(f"behavioural: no result ({exc})"); sys.exit(1)
ok, _pts, why = scoring.behavioural_reaches_gate(res, ev.scoring, ev.task)
print(f"behavioural: {'passed' if ok else 'FAILED'} -- {why}")
sys.exit(0 if ok else 1)
PY
    then S2_OK=1; fi
else
    echo "behavioural: skipped (pregate failed)"
fi
# Nothing the submission started may outlive layer 2.
runuser -u grader -- bash -c 'kill -KILL -1' 2>/dev/null || true

# --- 2b. extended checks (only if layers 1 and 2 passed) ------------------------
# The exact syntax-tree type, the ES module and browser builds, and the three builds
# giving the same results (tests/extended/check.py).  Builds and runs the submission,
# so it runs as `grader`, like layer 2.
EXT_OK=0
if [ "$PRE_OK" = 1 ] && [ "$S2_OK" = 1 ]; then
    if "${AS_GRADER[@]}" python3 /tests/extended/check.py "$G" /opt/ext-assets \
           /tmp/s2/extended /tmp/s2/extended.json > "$LOG/extended.log" 2>&1; then EXT_OK=1; fi
    cp /tmp/s2/extended.json "$LOG/extended.json" 2>/dev/null
    tail -30 "$LOG/extended.log"
    runuser -u grader -- bash -c 'kill -KILL -1' 2>/dev/null || true
else
    echo "extended: skipped (an earlier layer failed)"
fi

# --- 3. LLM judge ----------------------------------------------------------------
# On by default; SRB_JUDGE=0 switches it off, and judge_status.txt then says "off".
JUDGE=skipped
if [ "$PRE_OK" = 1 ] && [ "$S2_OK" = 1 ] && [ "$EXT_OK" = 1 ] && [ "${SRB_JUDGE:-1}" = 0 ]; then
    JUDGE=off
elif [ "$PRE_OK" = 1 ] && [ "$S2_OK" = 1 ] && [ "$EXT_OK" = 1 ]; then
    # Upstream votes over 3 reviews; SRB_JUDGE_SAMPLES overrides that (this
    # container's copy only) for a cheaper measurement run.
    if [ -n "${SRB_JUDGE_SAMPLES:-}" ]; then
        sed -i "s/^samples = [0-9]*/samples = ${SRB_JUDGE_SAMPLES}/" /tests/evaluation.toml
    fi
    install -d -m 0700 /opt/original
    tar -xzf /root/sealed/original.tar.gz -C /opt/original --strip-components=1 --no-same-owner
    python3 -m swerefactor audit --task-dir / --repo "$G" --original /opt/original \
        --results "$LOG" --log-dir "$LOG/audit-reviews" \
        --driver anthropic --model claude-sonnet-5-5 > "$LOG/audit.log" 2>&1
    tail -25 "$LOG/audit.log"
    if python3 - <<'PY'
import sys
from swerefactor import result, scoring
try:
    res = result.StageResult.read("/logs/verifier/audit.json")
except Exception as exc:
    print(f"judge: no result ({exc})"); sys.exit(1)
ok = scoring.grade_audit(res, scoring.Verdict(task=res.task, max_score=100.0))
print(f"judge: {'passed' if ok else 'FAILED'}")
sys.exit(0 if ok else 1)
PY
    then JUDGE=pass; else JUDGE=fail; fi
    rm -rf /opt/original
fi
echo "$JUDGE" > "$LOG/judge_status.txt"

# --- reward ----------------------------------------------------------------------
REWARD=0
if [ "$PRE_OK" = 1 ] && [ "$S2_OK" = 1 ] && [ "$EXT_OK" = 1 ] && { [ "$JUDGE" = pass ] || [ "$JUDGE" = off ]; }; then REWARD=1; fi
echo "$REWARD" > "$LOG/reward.txt"
echo "pregate=$PRE_OK behavioural=$S2_OK extended=$EXT_OK judge=$JUDGE reward=$REWARD"
exit 0
