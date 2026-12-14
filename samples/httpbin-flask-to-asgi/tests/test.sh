#!/bin/bash
# Verifier for httpbin-flask-to-asgi (SWE Refactor Bench fw01).
#
# Runs in its own container (task.toml: [verifier] environment_mode = "separate",
# image = tests/Dockerfile): the agent's container, with whatever it left running,
# is gone.  Harbor hands over only /workspace/repo, collected with the exclusions
# in task.toml.
#
#   0. pregate      the mechanical facts upstream leaves to its review: an offline
#                   install from the agent's wheel set, no retired library imported
#                   or named in the manifests, httpbin:app an async ASGI callable
#                   (tests/pregate.py).
#   1. behavioural  upstream stage 2's eleven modules: an offline install from the
#                   agent's wheel set, then the service started from what the
#                   repository publishes and driven over HTTP against frozen State
#                   A responses.  Every scored check must pass.
#   2. LLM judge    upstream stage 1's five gates, read against the original by
#                   claude-sonnet-5-5; three reviews vote, as upstream.  Runs only
#                   if layers 0 and 1 passed.  On by default; SRB_JUDGE=0 switches it off.
#
# Binary reward: 1 iff every layer passed.  Layers 0 and 1 install and run the
# submission, so it runs without the API key in its environment.
set -u
LOG=/logs/verifier
mkdir -p "$LOG"
echo 0 > "$LOG/reward.txt"

export PYTHONDONTWRITEBYTECODE=1

# The graded copy: the collected artifact, never modified in place.
G=/tmp/graded/workspace/repo
rm -rf /tmp/graded; mkdir -p "$G"
tar -C /workspace/repo -cf - . | tar -C "$G" -xf -

# The original source is the judge's input only; the submission never sees it.
JUDGE_ON=1
if [ "${SRB_JUDGE:-1}" = 0 ]; then JUDGE_ON=0; fi
mkdir -p /root/sealed && chmod 0700 /root/sealed
mv /tests/judge/original.tar.gz /root/sealed/ 2>/dev/null || true

# --- 0. pregate -------------------------------------------------------------------
if env -u ANTHROPIC_API_KEY -u ANTHROPIC_AUTH_TOKEN \
   python3 /tests/pregate.py "$G" "$LOG/pregate.json"; then PRE_OK=1; else PRE_OK=0; fi

# --- 1. behavioural (only if the pregate passed) -----------------------------------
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
# Nothing the submission started may outlive layer 1.
pkill -KILL -f uvicorn 2>/dev/null; pkill -KILL -f httpbin 2>/dev/null; true

# --- 2. LLM judge (only if layer 1 passed) --------------------------------------
JUDGE=skipped
if [ "$S2_OK" = 1 ] && [ "$JUDGE_ON" = 0 ]; then
    JUDGE=off
elif [ "$S2_OK" = 1 ]; then
    # Upstream votes over 3 reviews; SRB_JUDGE_SAMPLES overrides that (this
    # container's copy only).
    if [ -n "${SRB_JUDGE_SAMPLES:-}" ]; then
        sed -i "s/^samples = [0-9]*/samples = ${SRB_JUDGE_SAMPLES}/" /tests/evaluation.toml
    fi
    rm -rf /opt/original; install -d /opt/original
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
fi
echo "$JUDGE" > "$LOG/judge_status.txt"

# --- reward ------------------------------------------------------------------------
REWARD=0
if [ "$PRE_OK" = 1 ] && [ "$S2_OK" = 1 ] && { [ "$JUDGE" = pass ] || [ "$JUDGE" = off ]; }; then REWARD=1; fi
echo "$REWARD" > "$LOG/reward.txt"
echo "pregate=$PRE_OK behavioural=$S2_OK judge=$JUDGE reward=$REWARD"
exit 0
