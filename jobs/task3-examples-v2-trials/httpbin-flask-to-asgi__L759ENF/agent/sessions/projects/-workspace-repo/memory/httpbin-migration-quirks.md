---
name: httpbin-migration-quirks
description: Non-obvious original-httpbin (Flask2.2.5/Werkzeug2.2.3/gunicorn21.2) behaviours that the Starlette port must reproduce
metadata:
  node_type: memory
  type: project
  originSessionId: ce7a6abf-621f-47ec-a5e3-23f26ba29549
  modified: 2026-11-23T15:29:26.264Z
---

Ground truth = /opt/examples (request/response pairs). Original ran under gunicorn 21.2 + werkzeug 2.2.3.

- gunicorn drops hop-by-hop response headers (proxy-authenticate, keep-alive, te, trailers, transfer-encoding, upgrade, connection) -> /status/407 has NO Proxy-Authenticate.
- Werkzeug `Response` (imported late in core.py) default CT is text/plain; flask make_response/str returns are text/html; charset=utf-8.
- status_code() replaces headers wholesale (no Content-Type for 301/401/402/418...), CL added at wsgi stage; 304 strips entity headers.
- form content types => `data` is "" (body consumed); multipart w/o boundary also "".
- Leading slashes collapsed (//anything -> /anything); /x/ trailing slash -> 404; inner // -> 308 merge redirect.
- digest-auth with query string + creds => TypeError (str + bytes) => 500 in original; port keeps it.
- Allow header order is set-order; copy from examples.
- /spec.json has flasgger quirks (redirect-to patch op has no parameters); verify against example 122.
- Wheelhouse is cp311 aarch64 only; lockfile hashes come from those wheels.

**Why:** hidden tests compare against original responses. **How to apply:** check against /opt/examples before changing handler semantics.
