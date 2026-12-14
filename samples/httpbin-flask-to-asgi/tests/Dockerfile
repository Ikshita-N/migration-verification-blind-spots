# Verifier image for httpbin-flask-to-asgi (SWE Refactor Bench fw01, Apache-2.0).
#
# Upstream grades in three separate images driven over a Docker socket.  Here one
# image does both stages Harbor runs: their behavioural stage (built exactly as
# their tests/behavioural/Dockerfile builds it: the same pinned base, the same two
# wheelhouses, the same frozen State A data) and their stage-1 review, run by
# test.sh only after the behavioural stage has passed.  Upstream's adversarial
# stage is not run.  The harness is copied in (swerefactor/) instead of taken from
# their infra image; its Anthropic driver carries one fix (thinking-block
# signatures are kept for replay).
FROM python@sha256:b18992999dbe963a45a8a4da40ac2b1975be1a776d939d098c647482bcad5cba

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONHASHSEED=0 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    TZ=UTC

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl jq procps file git diffutils ripgrep tree \
        build-essential libffi-dev \
    && rm -rf /var/lib/apt/lists/*

# --- the two wheelhouses (upstream behavioural/Dockerfile) ---------------------
# /opt/wheelhouse-pruned is the agent's set (no Flask, Werkzeug, flasgger,
# gunicorn, gevent); the submission is installed from it.  /opt/wheelhouse adds
# State A's set.
COPY behavioural/requirements-target.txt /opt/pins/requirements-target.txt
COPY behavioural/requirements-baseline.txt /opt/pins/requirements-baseline.txt
RUN python -m pip install --upgrade "pip==24.3.1" \
 && mkdir -p /opt/wheelhouse \
 && pip wheel --wheel-dir /opt/wheelhouse \
        --require-hashes -r /opt/pins/requirements-target.txt \
 && cp -a /opt/wheelhouse /opt/wheelhouse-pruned \
 && pip wheel --wheel-dir /opt/wheelhouse \
        --require-hashes -r /opt/pins/requirements-baseline.txt \
 && test -z "$(find /opt/wheelhouse /opt/wheelhouse-pruned -type f ! -name '*.whl')" \
 && grep -oE '^[A-Za-z0-9._-]+==[^ ]+' /opt/pins/requirements-target.txt \
        > /opt/pins/pinned-target.txt \
 && grep -oE '^[A-Za-z0-9._-]+==[^ ]+' /opt/pins/requirements-baseline.txt \
        > /opt/pins/pinned-baseline.txt
RUN set -eu; \
    for d in flask werkzeug flasgger; do \
      ls /opt/wheelhouse/ | grep -qi "^${d}-" \
        || { echo "FATAL: no $d wheel in the complete wheelhouse" >&2; exit 1; }; \
      ls /opt/wheelhouse-pruned/ | grep -qi "^${d}-" \
        && { echo "FATAL: $d wheel in the pruned wheelhouse" >&2; exit 1; }; \
      echo "  $d: in complete, absent from pruned"; \
    done

# The runner's own environment (target set only), as upstream.
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir --upgrade "pip==24.3.1" \
 && /opt/venv/bin/pip install --no-cache-dir --no-index \
        --find-links /opt/wheelhouse -r /opt/pins/pinned-target.txt \
 && /opt/venv/bin/python -c "import httpx, pytest, pytest_timeout" \
 && ! /opt/venv/bin/python -c "import flask" 2>/dev/null \
 && ! /opt/venv/bin/python -c "import werkzeug" 2>/dev/null

ENV VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin \
    PIP_NO_INDEX=1 \
    PIP_FIND_LINKS=/opt/wheelhouse \
    SRB_WHEELHOUSE_PRUNED=/opt/wheelhouse-pruned

# The harness.
COPY swerefactor /opt/swerefactor/swerefactor
ENV PYTHONPATH=/opt/swerefactor

# --- the behavioural stage (upstream behavioural/, unchanged) ------------------
COPY behavioural /tests/behavioural
RUN chmod +x /tests/behavioural/lib/run-pytest.sh /tests/behavioural/modules/*/run.sh \
 && test -f /tests/behavioural/data/responses.json \
 && test -f /tests/behavioural/data/expected-openapi.json \
 && python -c "\
import sys; sys.path.insert(0, '/tests/behavioural/lib'); \
from harness import corpus; print(f'corpus: {len(corpus.CASES)} cases')" \
 && python -c "\
import sys; from swerefactor import config; \
s = config.Suite.load('/tests/behavioural/suite.toml'); \
missing = [m.id for m in s.modules if not (s.root / (m.dir or f'modules/{m.id}')).is_dir()]; \
sys.exit(f'suite.toml names missing module dir(s): {missing}') if missing else None; \
print(f'suite: {len(s.modules)} modules, weight {s.weight_total:g}')"

# --- the review (upstream audit/) ------------------------------------------------
# Its read-only scan runs pytest in the runner's environment; `python` is the name
# its scripts call (on PATH via /opt/venv).  The original source is its other
# input, unpacked by test.sh.
COPY audit /tests/audit
COPY judge/original.tar.gz /tests/judge/original.tar.gz
RUN true \
 && chmod +x /tests/audit/lib/*.sh /tests/audit/modules/*/run.sh \
 && python -c "\
import re, sys, pathlib; from swerefactor import audit; \
text = pathlib.Path('/tests/audit/prompt.txt').read_text(encoding='utf-8'); \
found = set(re.findall(r'{{\s*([a-z_]+)\s*}}', text)); \
unknown = sorted(found - set(audit.PLACEHOLDERS)); \
sys.exit(f'prompt.txt uses unknown placeholder(s): {unknown}') if unknown else None; \
print(f'prompt.txt ok: placeholders {sorted(found)}')"

COPY evaluation.toml /tests/evaluation.toml
COPY test.sh pregate.py /tests/
COPY LICENSE-swe-refactor-bench NOTICE-swe-refactor-bench /tests/
RUN chmod +x /tests/test.sh /tests/pregate.py \
 && mkdir -p /logs/verifier /workspace \
 && find /tests /opt/swerefactor -name __pycache__ -type d -prune -exec rm -rf {} + \
 && python -c "from swerefactor import config; e = config.Evaluation.load('/tests/evaluation.toml'); print('evaluation ok:', e.task, sorted(e.stages))"
WORKDIR /tests
