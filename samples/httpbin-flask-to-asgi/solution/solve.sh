#!/bin/bash
# Reference solution: httpbin 0.10.2 migrated from Flask/WSGI to Starlette/ASGI.
#
# Steps, as a person doing the migration would carry them out:
#   1. apply port.patch -- the Starlette application (core.py rewritten onto
#      app.py's router, routing/wrappers/httpcompat helpers in place of the
#      Werkzeug calls, a first-party Swagger 2.0 generator in spec.py), the
#      packaging (pyproject.toml, hashed requirements.txt, Dockerfile, Procfile,
#      httpbin.bash, tox.ini, CI), and the ported tests;
#   2. bring the Swagger UI assets into the package: copied from /opt/swagger-ui
#      (the original's flasgger assets), with their sourceMappingURL comments removed
#      (the .map files are not shipped);
#   3. install from the offline wheel set into a fresh virtualenv, start the
#      service through httpbin.bash and check that it answers;
#   4. remove the build debris, leaving only sources.
#
# Provenance of port.patch: the final repository of SWE Refactor Bench's fw01 run
# "claude-opus-5 / max" (Claude Code harness), rebuilt mechanically from its
# published trajectory: its successful Write/Edit calls in order, plus the shell
# commands that changed the repository (the template move, the core.py tail, the
# lockfile generator, and edits to the Dockerfile, runtime.txt, tests and
# httpbin.bash's mode). Upstream that run passed all but a few behavioural checks.
# Hand-written on top of it: /drip declares Content-Length, as the original does.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd /workspace/repo

# 1. The migration.
git apply --whitespace=nowarn "$HERE/port.patch"
chmod +x httpbin.bash

# 2. Swagger UI assets, served from httpbin/static/swagger-ui.
SRC=/opt/swagger-ui
DST=httpbin/static/swagger-ui
mkdir -p "$DST/lib"
cp "$SRC/swagger-ui.css" "$SRC/swagger-ui-bundle.js" "$SRC/swagger-ui-standalone-preset.js" "$DST/"
cp "$SRC/lib/jquery.min.js" "$DST/lib/"
chmod -R u+w "$DST"
python3 - <<'PY'
import os, re
d = "httpbin/static/swagger-ui"
for name in ("swagger-ui.css", "swagger-ui-bundle.js", "swagger-ui-standalone-preset.js", "lib/jquery.min.js"):
    p = os.path.join(d, name)
    raw = open(p, "rb").read()
    new = re.sub(rb"(?:/\*# sourceMappingURL=[^*]*\*/|//# sourceMappingURL=[^\n]*)\s*$", b"", raw)
    if new != raw:
        open(p, "wb").write(new)
PY

# 3. Install offline into a fresh venv and smoke-test the published entry point.
rm -rf /tmp/solve-venv
python3 -m venv /tmp/solve-venv
/tmp/solve-venv/bin/pip install -q --no-index --find-links /opt/wheelhouse /workspace/repo
PATH=/tmp/solve-venv/bin:$PATH HTTPBIN_HOST=127.0.0.1 HTTPBIN_PORT=8199 ./httpbin.bash > /tmp/solve-server.log 2>&1 &
pid=$!
for _ in $(seq 1 50); do curl -sf -o /dev/null http://127.0.0.1:8199/get && break; sleep 0.2; done
body="$(curl -sf 'http://127.0.0.1:8199/get?a=1&a=2')"
kill "$pid" 2>/dev/null || true
echo "$body"
grep -q '"a": \[' <<<"$body"
/tmp/solve-venv/bin/python -c "import httpbin, inspect; assert inspect.iscoroutinefunction(type(httpbin.app).__call__)"

# 4. Sources only.
rm -rf /tmp/solve-venv build *.egg-info .pytest_cache
find . -name __pycache__ -type d -prune -exec rm -rf {} +
echo "solve.sh: done"
