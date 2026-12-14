# Migrate httpbin from Flask/WSGI to Starlette/ASGI

`/workspace/repo` is httpbin 0.10.2: a Flask 2.2 / Werkzeug application whose
Swagger document and UI come from flasgger, served by gunicorn with gevent workers.
Migrate the whole repository to a native ASGI 3 application on Starlette 0.41.3,
served by uvicorn 0.32.1, without changing what the service does.

## The new stack

- `httpbin:app` is an ASGI 3 application (`await app(scope, receive, send)`) that
  serves every request itself through `async` handlers — not a WSGI application
  behind an adapter, and not a wrapper around the old code. Importing `httpbin`
  loads none of the retired libraries.
- Retired: `flask`, `werkzeug`, `flasgger`, `quart`, `six`, `decorator`,
  `gunicorn`, `gevent`, `eventlet`, `greenlet`, `asgiref`, `a2wsgi`. They are not
  declared, imported or vendored, their modules are not copied into the tree under
  other names, and they are not named in `pyproject.toml`, `requirements.txt`,
  `Dockerfile` or `Procfile`. Prose files and `httpbin/templates/` and
  `httpbin/static/` may mention them.
- There is no network. The only installable packages are the wheels in
  `/opt/wheelhouse`: `starlette` 0.41.3, `uvicorn` 0.32.1, `jinja2`,
  `python-multipart`, `brotlicffi` and `pyyaml` with their dependencies, `setuptools`
  and `wheel` to build, and `httpx`, `pytest` and `pytest-timeout` for testing. The
  project declares nothing outside them;
  `pip install --no-index --find-links /opt/wheelhouse /workspace/repo` into an
  empty virtualenv must succeed.

## Behaviour

For every request, the migrated service answers as the original httpbin 0.10.2
does: the same status, the same body bytes, and the same headers, except for
`Server`, `Date`, `Connection`,
`Keep-Alive`, reason phrases, the case and order of header names, the value of
`X-Runtime`, and the client address in `origin`. Whether a response is sent with
`Content-Length` or chunked is not compared, except that `/stream/<n>` and
`/stream-bytes/<n>` stream and declare no length, and `/drip` streams with the
length the original declares.

The original cannot be run here. `/opt/examples/` holds requests made to it and its
responses, each exactly as it crossed the wire (`NNN-name.request`,
`NNN-name.response`), and `/opt/swagger-ui/` holds the Swagger UI assets it served.

- Streaming responses (`/stream`, `/stream-bytes`, `/drip`) are sent as they are
  produced, over the time the request asks for.
- Nothing blocks the event loop: one uvicorn worker serves concurrent requests,
  including `/delay` and the streams, concurrently, and never mixes one request's
  data into another's.
- `/spec.json` is the same Swagger 2.0 document. `/` is the Swagger UI page; every
  asset it loads is served by the application itself, from paths not named after
  flasgger.
- Responses are computed for each request, and the service behaves the same
  whether or not it is being tested.

## The repository

- The service is started through what the repository publishes, the first that
  works of: `httpbin.bash`, a console script the package installs, the
  `Procfile`'s `web:` line. It takes its address from `HTTPBIN_HOST` and
  `HTTPBIN_PORT` or `HOST` and `PORT`, defaulting to `0.0.0.0:8080`.
- `pyproject.toml` keeps the name `httpbin`, the version `0.10.2` and setuptools
  as the build backend; its `mainapp` extra describes the new server, and the
  package ships its templates, static files and the Swagger UI assets.
- `requirements.txt` is the pinned, hashed lockfile of the new runtime closure;
  the `Dockerfile` installs it with `--require-hashes` and starts the service
  through a published entry point.
- `tests/` is ported to the new stack, and `tox.ini` and `.github/workflows/`
  refer to it.
- Leave the work as source in `/workspace/repo`: build output, virtualenvs and
  `*.egg-info` are discarded, and the project is reinstalled from source.
