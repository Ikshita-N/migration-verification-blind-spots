# Agent environment: httpbin 0.10.2 on Flask/WSGI, to be migrated to Starlette/ASGI.
#
# Derived from SWE Refactor Bench task fw01 (Apache-2.0): the same digest-pinned
# Python base and the same two hash-checked wheel sets.  Changes from upstream's
# image: the original application is not installed and cannot run here.  A first,
# throw-away stage installs it, records example exchanges with it
# (examples/record.py) and takes the Swagger UI assets out of the flasgger wheel; the
# agent's image keeps only those files, the target wheel set and the repository.
# A neutral git baseline; the Claude Code CLI.  The trial can reach only the model
# gateway.
FROM python@sha256:b18992999dbe963a45a8a4da40ac2b1975be1a776d939d098c647482bcad5cba AS original

ENV DEBIAN_FRONTEND=noninteractive PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1 \
    LANG=C.UTF-8 LC_ALL=C.UTF-8 TZ=UTC
RUN apt-get update && apt-get install -y --no-install-recommends build-essential libffi-dev \
    && rm -rf /var/lib/apt/lists/*
COPY requirements-baseline.txt /tmp/pins/requirements-baseline.txt
COPY original.tar.gz original.sha256 /tmp/snapshot/
RUN python -m pip install --upgrade "pip==24.3.1" \
 && pip wheel --wheel-dir /tmp/wheelhouse-baseline \
        --require-hashes -r /tmp/pins/requirements-baseline.txt \
 && grep -oE '^[A-Za-z0-9._-]+==[^ ]+' /tmp/pins/requirements-baseline.txt > /tmp/pins/pinned-baseline.txt \
 && cd /tmp/snapshot && sha256sum -c original.sha256 && tar xzf original.tar.gz \
 && python -m venv /opt/original \
 && /opt/original/bin/pip install --upgrade "pip==24.3.1" \
 && /opt/original/bin/pip install --no-index --find-links /tmp/wheelhouse-baseline \
        -r /tmp/pins/pinned-baseline.txt \
 && /opt/original/bin/pip install --no-index --no-deps --find-links /tmp/wheelhouse-baseline \
        /tmp/snapshot/repo

# Example exchanges, recorded from the original exactly as they crossed the wire, with
# the server run the way the repository's Procfile runs it.
COPY examples/record.py /tmp/record.py
RUN set -eu; \
    cd /tmp && /opt/original/bin/gunicorn --bind 127.0.0.1:8899 --worker-class gevent \
        --workers 1 --worker-connections 100 --timeout 120 --access-logfile /dev/null \
        --log-level warning httpbin:app & \
    for i in $(seq 1 100); do python -c "import socket; socket.create_connection(('127.0.0.1', 8899), 1)" 2>/dev/null && break; sleep 0.2; done; \
    python /tmp/record.py 127.0.0.1 8899 /opt/examples; \
    test "$(ls /opt/examples | wc -l)" -ge 304

# The Swagger UI assets the original serves, as plain files.
RUN set -eu; \
    src="$(/opt/original/bin/python -c 'import flasgger, os; print(os.path.join(os.path.dirname(flasgger.__file__), "ui3", "static"))')"; \
    mkdir -p /opt/swagger-ui; cp -a "$src"/. /opt/swagger-ui/; \
    test -f /opt/swagger-ui/swagger-ui-bundle.js

# --------------------------------------------------------------------------- #
# The agent's image
# --------------------------------------------------------------------------- #
FROM python@sha256:b18992999dbe963a45a8a4da40ac2b1975be1a776d939d098c647482bcad5cba

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    TZ=UTC

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl git jq procps less vim-tiny file xxd \
        build-essential libffi-dev \
    && rm -rf /var/lib/apt/lists/*

# The target wheel set, hash-checked against the upstream artifacts: the only
# packages that can be installed here.
COPY requirements-target.txt /tmp/pins/requirements-target.txt
RUN python -m pip install --upgrade "pip==24.3.1" \
 && mkdir -p /opt/wheelhouse \
 && pip wheel --wheel-dir /opt/wheelhouse \
        --require-hashes -r /tmp/pins/requirements-target.txt \
 && test -z "$(find /opt/wheelhouse -type f ! -name '*.whl')" \
 && grep -oE '^[A-Za-z0-9._-]+==[^ ]+' /tmp/pins/requirements-target.txt > /tmp/pins/pinned-target.txt

# The repository, checksum-verified.
COPY original.tar.gz original.sha256 /tmp/snapshot/
RUN cd /tmp/snapshot \
 && sha256sum -c original.sha256 \
 && mkdir -p /workspace \
 && tar xzf original.tar.gz -C /workspace \
 && test -f /workspace/repo/pyproject.toml \
 && ! find /workspace/repo -name '.git' -o -name '.hg' -o -name '.svn' | grep -q . \
 && rm -rf /tmp/snapshot

# One plain baseline commit, so `git diff` shows the agent's own changes.
RUN cd /workspace/repo \
 && git init -q -b main \
 && git -c user.name=dev -c user.email=dev@localhost -c commit.gpgsign=false add -A \
 && git -c user.name=dev -c user.email=dev@localhost -c commit.gpgsign=false \
        commit -q -m "initial import"

# The default environment: the target wheel set only.
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir --upgrade "pip==24.3.1" \
 && /opt/venv/bin/pip install --no-cache-dir --no-index \
        --find-links /opt/wheelhouse -r /tmp/pins/pinned-target.txt \
 && /opt/venv/bin/python -c "import starlette, uvicorn, jinja2, httpx, pytest" \
 && ! /opt/venv/bin/python -c "import flask" 2>/dev/null \
 && rm -rf /tmp/pins

ENV VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin \
    PIP_NO_INDEX=1 \
    PIP_FIND_LINKS=/opt/wheelhouse

# Recorded exchanges with the original service, and the Swagger UI assets it served.
COPY --from=original /opt/examples /opt/examples
COPY --from=original /opt/swagger-ui /opt/swagger-ui
RUN set -eu; chmod -R a-w /opt/examples /opt/swagger-ui; \
    extra="$(ls -A /opt | grep -v -x -e wheelhouse -e venv -e examples -e swagger-ui || true)"; \
    test -z "$extra" || { echo "unexpected in /opt: $extra" >&2; exit 1; }; \
    ! python -c "import flask" 2>/dev/null; \
    found="$(find / -xdev -path /workspace -prune -o \( -name flask -o -name werkzeug -o -name flasgger -o -name gunicorn -o -name gevent \) -type d -print 2>/dev/null || true)"; \
    test -z "$found" || { echo "retired library left in the image: $found" >&2; exit 1; }

# Claude Code CLI.
RUN curl -fsSL https://downloads.claude.ai/claude-code-releases/bootstrap.sh | bash -s -- 2.1.329

WORKDIR /workspace/repo
