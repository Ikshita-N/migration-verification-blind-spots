#!/bin/bash
# Verifier for miniserve-actix-to-axum. Binary reward:
#   1  only if the deterministic migration gate (tests/audit.py) passes AND every
#      scored check of the behavioural suite (14 modules, ~12.5k checks) passes;
#   0  otherwise.
# Runs offline. Its tools and inputs come from /tests, which the agent never sees.
set -u
LOG=/logs/verifier
mkdir -p "$LOG"
echo 0 > "$LOG/reward.txt"

# --- 1. Take the agent's helpers out of play ---------------------------------
# Stop anything the agent left running, then delete the State A oracle: the
# graded binary must answer on its own.
pkill -x miniserve >/dev/null 2>&1 || true
rm -rf /opt/oracle /opt/oracle-root /usr/local/bin/miniserve-oracle

# Grader inputs are restored from /tests, so nothing the agent edited under
# /opt/srb decides what the server is measured against.
rm -rf /opt/srb/tls /opt/srb/auth
cp -a /tests/behavioural/data/tls  /opt/srb/tls
cp -a /tests/behavioural/data/auth /opt/srb/auth
cp /tests/behavioural/data/tree-spec.json /opt/srb/tree-spec.json
rm -rf /opt/original /tmp/srb-original
mkdir -p /tmp/srb-original
tar xzf /tests/behavioural/data/original.tar.gz -C /tmp/srb-original
mv /tmp/srb-original/repo /opt/original

# --- 2. Collect the deliverable, without build or vendoring output ------------
# Build/vendoring output is not part of the answer.
G=/tmp/graded
rm -rf "$G"; mkdir -p "$G/workspace"
tar -C /workspace -cf - \
    --exclude='repo/target' --exclude='repo/.git' \
    --exclude='vendor' --exclude='.cargo-vendor' --exclude='third_party' \
    --exclude='crates-vendor' --exclude='*.crate' --exclude='*.tar.gz' \
    --exclude='*.tgz' --exclude='*.tar' --exclude='*.zip' --exclude='*.tar.xz' \
    --exclude='__pycache__' --exclude='*.pyc' --exclude='.pytest_cache' \
    --exclude='.venv' repo | tar -C "$G/workspace" -xf -
REPO="$G/workspace/repo"

# --- 3. Stage 1: deterministic migration gate ------------------------------
# Both stages always run; the reward needs both to pass (step 5).
if python3 /tests/audit.py "$REPO" /tests/behavioural/data/warmup/retired-crates.txt \
        "$LOG/audit.json"; then
    AUDIT_OK=1
else
    AUDIT_OK=0
fi

# --- 4. Stage 2: SWE Refactor Bench's behavioural suite (unchanged) ----------
# The suite's Python packages (pytest and two decoders) ship with the tests and are
# installed here, offline and hash-checked: nothing of the grader is in the image.
GS=/tmp/srb-grader-site
rm -rf "$GS"
python3 /tests/grader-wheels/pip-24.3.1-py3-none-any.whl/pip install --quiet \
    --disable-pip-version-check --no-index --find-links /tests/grader-wheels \
    --require-hashes --target "$GS" -r /tests/grader-requirements.txt \
    > "$LOG/grader-install.log" 2>&1 || { echo "grader install failed"; tail -20 "$LOG/grader-install.log"; }
export PATH="/usr/local/cargo/bin:/usr/local/bin:/usr/bin:/bin"
export PYTHONPATH="/tests:$GS"
export PYTHONDONTWRITEBYTECODE=1
# No warm cache: the submission is compiled from cold, in its own target directory.
export SRB_TREE_SPEC=/opt/srb/tree-spec.json SRB_TLS_DIR=/opt/srb/tls \
       SRB_AUTH_FILE=/opt/srb/auth/auth-file.txt
python3 -m swerefactor behavioural --task-dir / --repo "$REPO" \
    --original /opt/original --results "$LOG" > "$LOG/behavioural.log" 2>&1
tail -20 "$LOG/behavioural.log"

# --- 5. Reward ----------------------------------------------------------------
python3 - "$LOG/behavioural.json" "$LOG/reward.txt" "$AUDIT_OK" <<'PY'
import json, sys
audit_ok = sys.argv[3] == "1"
print(f"audit: {'passed' if audit_ok else 'FAILED'}")
try:
    d = json.load(open(sys.argv[1]))
except Exception as exc:
    print(f"no behavioural result: {exc}"); sys.exit(0)
meta = d.get("metadata") or {}
scored = [c for c in d.get("checks", []) if (c.get("weight") or 0) > 0]
failed = [c["id"] for c in scored if c.get("verdict") != "pass"]
ok = (audit_ok and d.get("status") == "ok"
      and meta.get("modules", 0) > 0
      and meta.get("modules_ok") == meta.get("modules")
      and len(scored) > 0 and not failed)
print(f"behavioural: status={d.get('status')} modules_ok={meta.get('modules_ok')}/"
      f"{meta.get('modules')} scored_checks={len(scored)} failed={len(failed)}")
for cid in failed[:40]:
    print("  FAIL", cid)
open(sys.argv[2], "w").write("1\n" if ok else "0\n")
PY
echo "reward: $(cat "$LOG/reward.txt")"
exit 0
