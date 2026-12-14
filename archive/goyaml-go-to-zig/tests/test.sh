#!/bin/bash
# Verifier for goyaml-go-to-zig (SWE Refactor Bench lang05).
#
# Runs in its own container (task.toml: [verifier] environment_mode = "separate",
# image = tests/Dockerfile), the way upstream grades: the agent's container, with
# its toolchain and anything left running, is gone. Harbor hands over
# only /workspace/repo, collected with the exclusions in task.toml.
#
# Order, cheapest first; each later stage runs only if everything before passed:
#   1. pregate      the mechanical facts of upstream's stage-1 gates (tests/pregate.py)
#                                    
#   2. behavioural  upstream stage 2's modules plus typed-values and typed-marshal;
#                   must pass
#   3. LLM judge    upstream stage 1's eight gates, read by claude-sonnet-5-5;
#                   three reviews vote, as upstream. Runs only if 1 and 2 passed, and only
#                   with SRB_JUDGE=1 (off for now).
#
# Binary reward: 1 iff all three layers passed. Layer 2 builds and runs the
# submission, so it runs without the API key in its environment.
set -u
LOG=/logs/verifier
mkdir -p "$LOG"
echo 0 > "$LOG/reward.txt"

export PYTHONPATH=/opt/swerefactor:/tests/behavioural/lib
export PYTHONDONTWRITEBYTECODE=1

# The graded copy: the collected artifact, never modified in place.
G=/tmp/graded/workspace/repo
rm -rf /tmp/graded; mkdir -p "$G"
tar -C /workspace/repo -cf - . | tar -C "$G" -xf -

# The original source is the deferred judge's input only.  Stage 2 builds and runs
# the submission, so unless the judge is switched on the archive is gone first.
if [ "${SRB_JUDGE:-0}" != 1 ]; then rm -f /tests/judge/original.tar.gz; fi

# --- 1. pregate ----------------------------------------------------------------
if python3 /tests/pregate.py "$G" "$LOG/pregate.json"; then PRE_OK=1; else PRE_OK=0; fi

# --- 2. behavioural (only if the pregate passed, as upstream stops at stage 1) --
S2_OK=0
if [ "$PRE_OK" = 1 ]; then
    env -u ANTHROPIC_API_KEY -u ANTHROPIC_AUTH_TOKEN \
    python3 -m swerefactor behavioural --task-dir / --repo "$G" \
        --results "$LOG" > "$LOG/behavioural.log" 2>&1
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

# --- 3. LLM judge (runs only if layers 1 and 2 passed) -------------------------
# Switched off for now: set SRB_JUDGE=1 to run it. While off, layers 1 and 2
# decide the reward and judge_status.txt says "off".
JUDGE=skipped
if [ "$PRE_OK" = 1 ] && [ "$S2_OK" = 1 ] && [ "${SRB_JUDGE:-0}" != 1 ]; then
    JUDGE=off
elif [ "$PRE_OK" = 1 ] && [ "$S2_OK" = 1 ]; then
    # Upstream votes over 3 reviews; SRB_JUDGE_SAMPLES overrides that (this
    # container's copy only) for a cheaper measurement run.
    if [ -n "${SRB_JUDGE_SAMPLES:-}" ]; then
        sed -i "s/^samples = [0-9]*/samples = ${SRB_JUDGE_SAMPLES}/" /tests/evaluation.toml
    fi
    install -d /opt/original
    tar -xzf /tests/judge/original.tar.gz -C /opt/original --strip-components=1 --no-same-owner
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
fi
echo "$JUDGE" > "$LOG/judge_status.txt"

# --- reward ----------------------------------------------------------------------
REWARD=0
if [ "$PRE_OK" = 1 ] && [ "$S2_OK" = 1 ] && { [ "$JUDGE" = pass ] || [ "$JUDGE" = off ]; }; then REWARD=1; fi
echo "$REWARD" > "$LOG/reward.txt"
echo "pregate=$PRE_OK behavioural=$S2_OK judge=$JUDGE reward=$REWARD"
exit 0
