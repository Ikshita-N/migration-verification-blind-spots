#!/usr/bin/env python3
"""Record example exchanges with the original service.  Build time only.

    record.py <host> <port> <out dir>

Sends every request in REQUESTS to the running original (httpbin 0.10.2 on Flask,
served by gunicorn with a gevent worker, as its Procfile runs it) over a raw socket,
and writes each exchange exactly as it crossed the wire:

    <out>/NNN-<name>.request     the request bytes sent
    <out>/NNN-<name>.response    the response bytes received, status line first

`Connection: close` is sent with every request, so a response ends where the
connection does; a chunked response keeps its chunk framing.  Values that are
random or time-dependent in the original (dates, nonces, uuids, unseeded bytes)
are whatever they were when the image was built.
"""
import base64
import hashlib
import os
import re
import socket
import sys
import time

H = "\r\n"


def form(**kv):
    return "&".join(f"{k}={v}" for k, v in kv.items())


MULTIPART = (
    "--Ex4mpleB0undary\r\n"
    'Content-Disposition: form-data; name="title"\r\n\r\n'
    "tide tables\r\n"
    "--Ex4mpleB0undary\r\n"
    'Content-Disposition: form-data; name="title"\r\n\r\n'
    "moon phases\r\n"
    "--Ex4mpleB0undary\r\n"
    'Content-Disposition: form-data; name="chart"; filename="chart.txt"\r\n'
    "Content-Type: text/plain\r\n\r\n"
    "high 06:12\nlow 12:30\n\r\n"
    "--Ex4mpleB0undary--\r\n"
)

# name, method, target, headers, body (str, bytes or None)
REQUESTS = [
    # --- request inspection ------------------------------------------------------
    ("get-plain", "GET", "/get?colour=teal", [], None),
    ("get-repeated-keys", "GET", "/get?colour=teal&colour=navy&size=9", [], None),
    ("get-empty-and-flag", "GET", "/get?note=&flag", [], None),
    ("get-encoded", "GET", "/get?city=K%C3%B8benhavn&phrase=sea+breeze&sym=%26%3D", [], None),
    ("get-custom-headers", "GET", "/get?page=4", [("X-Example-Token", "abc123"), ("Accept-Language", "fr-CA")], None),
    ("headers-custom", "GET", "/headers", [("X-Trace-Id", "t-77"), ("X-Trace-Id", "t-78")], None),
    ("headers-show-env", "GET", "/headers?show_env=1", [("X-Forwarded-For", "203.0.113.9"), ("X-Forwarded-Proto", "https")], None),
    ("headers-proxy-hidden", "GET", "/headers", [("X-Forwarded-For", "203.0.113.9"), ("Via", "1.1 cache")], None),
    ("ip", "GET", "/ip", [("X-Forwarded-For", "198.51.100.4")], None),
    ("user-agent", "GET", "/user-agent", [("User-Agent", "example-client/3.1")], None),
    ("uuid", "GET", "/uuid", [], None),
    # --- methods and bodies --------------------------------------------------------
    ("post-form-repeated", "POST", "/post", [("Content-Type", "application/x-www-form-urlencoded")],
     form(fruit="plum", fruit2="kiwi") + "&fruit=fig"),
    ("post-json", "POST", "/post?src=app", [("Content-Type", "application/json")], '{"name": "Mo", "tags": ["x", "y"], "n": 3.5}'),
    ("post-json-invalid", "POST", "/post", [("Content-Type", "application/json")], '{"name": '),
    ("post-text", "POST", "/post", [("Content-Type", "text/plain; charset=utf-8")], "plain words, sent as text"),
    ("post-non-utf8", "POST", "/post", [("Content-Type", "application/octet-stream")], bytes([0x00, 0xFF, 0x10, 0x80, 0x7F, 0xC3])),
    ("post-multipart", "POST", "/post", [("Content-Type", "multipart/form-data; boundary=Ex4mpleB0undary")], MULTIPART),
    ("post-no-content-type", "POST", "/post", [], "loose=1"),
    ("anything-multipart-no-boundary", "POST", "/anything", [("Content-Type", "multipart/form-data")],
     "--Ex4mpleB0undary\r\nContent-Disposition: form-data; name=\"note\"\r\n\r\nhello\r\n--Ex4mpleB0undary--\r\n"),
    ("put-json", "PUT", "/put", [("Content-Type", "application/json")], '{"op": "replace"}'),
    ("patch-form", "PATCH", "/patch", [("Content-Type", "application/x-www-form-urlencoded")], "k=v&k=w"),
    ("delete-with-query", "DELETE", "/delete?id=42", [], None),
    ("anything-path", "GET", "/anything/orders/17?expand=items", [], None),
    ("anything-post-json", "POST", "/anything", [("Content-Type", "application/json")], '[1, 2, 3]'),
    ("anything-trace", "TRACE", "/anything/trace-me", [], None),
    ("get-wrong-method", "DELETE", "/get", [], None),
    ("head-headers", "HEAD", "/headers", [], None),
    ("options-preflight", "OPTIONS", "/anything/pre",
     [("Origin", "https://app.example.org"), ("Access-Control-Request-Method", "PUT"),
      ("Access-Control-Request-Headers", "X-One, X-Two")], None),
    ("cors-origin-echo", "GET", "/headers", [("Origin", "https://app.example.org")], None),
    # --- status codes ----------------------------------------------------------------
    ("status-202", "GET", "/status/202", [], None),
    ("status-301", "GET", "/status/301", [], None),
    ("status-302", "GET", "/status/302", [], None),
    ("status-303", "GET", "/status/303", [], None),
    ("status-305", "GET", "/status/305", [], None),
    ("status-307", "GET", "/status/307", [], None),
    ("status-308", "GET", "/status/308", [], None),
    ("status-304-put", "PUT", "/status/304", [], None),
    ("status-401-post", "POST", "/status/401", [], None),
    ("status-402-delete", "DELETE", "/status/402", [], None),
    ("status-406-patch", "PATCH", "/status/406", [], None),
    ("status-407-put", "PUT", "/status/407", [], None),
    ("status-418-delete", "DELETE", "/status/418", [], None),
    ("status-209", "GET", "/status/209", [], None),
    ("status-499", "GET", "/status/499", [], None),
    ("status-weighted-single", "GET", "/status/203:5", [], None),
    ("status-invalid", "GET", "/status/twelve", [], None),
    ("status-invalid-list", "GET", "/status/200,x", [], None),
    # --- redirects -------------------------------------------------------------------------
    ("redirect-4", "GET", "/redirect/4", [], None),
    ("redirect-6", "GET", "/redirect/6", [], None),
    ("redirect-absolute-query", "GET", "/redirect/2?absolute=true", [], None),
    ("relative-redirect-4", "GET", "/relative-redirect/4", [], None),
    ("relative-redirect-6", "GET", "/relative-redirect/6", [], None),
    ("absolute-redirect-4", "GET", "/absolute-redirect/4", [], None),
    ("absolute-redirect-6", "GET", "/absolute-redirect/6", [], None),
    ("redirect-to-path", "GET", "/redirect-to?url=/anything/landing", [], None),
    ("redirect-to-absolute-307", "GET", "/redirect-to?url=https://example.net/next&status_code=307", [], None),
    ("redirect-to-relative-dot", "GET", "/redirect-to?url=../up", [], None),
    ("redirect-to-post", "POST", "/redirect-to", [("Content-Type", "application/x-www-form-urlencoded")],
     "url=%2Fget%3Fvia%3Dform&status_code=303"),
    ("redirect-to-missing", "GET", "/redirect-to", [], None),
    ("redirect-to-non-ascii", "GET", "/redirect-to?url=https%3A%2F%2Fexample.org%2Fcaf%C3%A9%3Fs%3D%C3%BC", [], None),
    # --- cookies -----------------------------------------------------------------------------
    ("cookies-echo", "GET", "/cookies", [("Cookie", "flavour=lemon; size=large")], None),
    ("cookies-set-query", "GET", "/cookies/set?flavour=lemon&size=large", [], None),
    ("cookies-set-path", "GET", "/cookies/set/theme/dark", [], None),
    ("cookies-delete", "GET", "/cookies/delete?flavour", [("Cookie", "flavour=lemon; size=large")], None),
    # --- authentication ----------------------------------------------------------------------
    ("basic-ok", "GET", "/basic-auth/alice/s3cret", [("Authorization", "Basic " + base64.b64encode(b"alice:s3cret").decode())], None),
    ("basic-wrong", "GET", "/basic-auth/alice/s3cret", [("Authorization", "Basic " + base64.b64encode(b"alice:nope").decode())], None),
    ("basic-missing", "GET", "/basic-auth/alice/s3cret", [], None),
    ("hidden-basic-missing", "GET", "/hidden-basic-auth/alice/s3cret", [], None),
    ("hidden-basic-ok", "GET", "/hidden-basic-auth/alice/s3cret", [("Authorization", "Basic " + base64.b64encode(b"alice:s3cret").decode())], None),
    ("bearer-ok", "GET", "/bearer", [("Authorization", "Bearer tok-9f2")], None),
    ("bearer-missing", "GET", "/bearer", [], None),
    ("bearer-wrong-scheme", "GET", "/bearer", [("Authorization", "Token tok-9f2")], None),
    ("digest-challenge-auth", "GET", "/digest-auth/auth/alice/s3cret", [], None),
    ("digest-challenge-auth-int-sha256", "GET", "/digest-auth/auth-int/alice/s3cret/SHA-256", [], None),
    ("digest-challenge-sha512-never", "GET", "/digest-auth/auth/alice/s3cret/SHA-512/never", [], None),
    ("digest-challenge-stale-after", "GET", "/digest-auth/auth/alice/s3cret/MD5/2", [], None),
    ("digest-challenge-bad-qop", "GET", "/digest-auth/both/alice/s3cret", [], None),
    ("digest-require-cookie", "GET", "/digest-auth/auth/alice/s3cret/MD5/never?require-cookie=1", [], None),
    # --- response shaping ----------------------------------------------------------------------
    ("response-headers-repeated", "GET", "/response-headers?X-Example=one&X-Example=two&Server=custom", [], None),
    ("response-headers-content-type", "GET", "/response-headers?Content-Type=text/plain%3B+charset%3Dlatin1", [], None),
    ("response-headers-post", "POST", "/response-headers?freeform=yes", [], None),
    ("etag-plain", "GET", "/etag/v7", [], None),
    ("etag-if-none-match", "GET", "/etag/v7", [("If-None-Match", '"v7"')], None),
    ("etag-if-none-match-star", "GET", "/etag/v7", [("If-None-Match", "*")], None),
    ("etag-if-match-mismatch", "GET", "/etag/v7", [("If-Match", '"v8"')], None),
    ("cache-conditional", "GET", "/cache", [("If-Modified-Since", "Mon, 01 Jan 2024 00:00:00 GMT")], None),
    ("cache-etag-conditional", "GET", "/cache", [("If-None-Match", '"any"')], None),
    ("cache-seconds", "GET", "/cache/90", [], None),
    ("links-3", "GET", "/links/3", [], None),
    ("links-4-2", "GET", "/links/4/2", [], None),
    ("base64-text", "GET", "/base64/c2VhIGJyZWV6ZQ==", [], None),
    ("base64-urlsafe", "GET", "/base64/Pz8-Pw==", [], None),
    ("base64-invalid", "GET", "/base64/%25%25", [], None),
    # --- generated data ------------------------------------------------------------------------
    ("bytes-seeded", "GET", "/bytes/12?seed=7", [], None),
    ("bytes-zero", "GET", "/bytes/0?seed=11", [], None),
    ("stream-bytes-seeded", "GET", "/stream-bytes/20?seed=5&chunk_size=6", [], None),
    ("stream-3", "GET", "/stream/3", [], None),
    ("drip-small", "GET", "/drip?numbytes=4&duration=0&delay=0&code=201", [], None),
    ("drip-bad", "GET", "/drip?numbytes=0&duration=0", [], None),
    ("delay-small", "GET", "/delay/0.1?d=1", [], None),
    ("range-whole", "GET", "/range/30", [], None),
    ("range-slice", "GET", "/range/30", [("Range", "bytes=5-9")], None),
    ("range-suffix", "GET", "/range/30", [("Range", "bytes=-4")], None),
    ("range-open", "GET", "/range/30", [("Range", "bytes=25-")], None),
    ("range-unsatisfiable", "GET", "/range/30", [("Range", "bytes=40-50")], None),
    ("range-chunked-duration", "GET", "/range/30?duration=0&chunk_size=7", [], None),
    # --- formats and pages ---------------------------------------------------------------------
    ("json", "GET", "/json", [("Accept-Language", "fr")], None),
    ("xml", "GET", "/xml", [("Accept-Language", "fr")], None),
    ("html", "GET", "/html", [("Accept-Language", "fr")], None),
    ("forms-post", "GET", "/forms/post", [("Accept-Language", "fr")], None),
    ("legacy", "GET", "/legacy", [("Accept-Language", "fr")], None),
    ("encoding-utf8", "GET", "/encoding/utf8", [("Accept-Language", "fr")], None),
    ("robots", "GET", "/robots.txt", [("Accept-Language", "fr")], None),
    ("deny", "GET", "/deny", [("Accept-Language", "fr")], None),
    ("image-accept-webp-first", "GET", "/image", [("Accept", "image/webp,image/png;q=0.9")], None),
    ("image-accept-unsupported", "GET", "/image", [("Accept", "application/pdf")], None),
    ("image-svg", "GET", "/image/svg", [("Accept-Language", "fr")], None),
    ("favicon", "GET", "/static/favicon.ico", [("Accept-Language", "fr")], None),
    ("gzip", "GET", "/gzip", [("Accept-Encoding", "br")], None),
    ("deflate", "GET", "/deflate", [("Accept-Encoding", "br")], None),
    ("brotli", "GET", "/brotli", [("Accept-Encoding", "gzip")], None),
    ("spec", "GET", "/spec.json", [("Accept-Language", "fr")], None),
    ("index", "GET", "/", [("Accept-Language", "fr")], None),
    # --- edges ---------------------------------------------------------------------------------
    ("not-found", "GET", "/no/such/route?x=1", [], None),
    ("trailing-slash", "GET", "/headers/", [], None),
    ("double-slash", "GET", "//anything", [], None),
    ("case-sensitive", "GET", "/Headers", [], None),
    # --- the remaining method/route combinations --------------------------------------------------
    ("anything-get", "GET", "/anything?view=compact", [], None),
    ("anything-put-form", "PUT", "/anything/items/9", [("Content-Type", "application/x-www-form-urlencoded")], "qty=2&qty=3"),
    ("anything-patch-text", "PATCH", "/anything", [("Content-Type", "text/plain")], "partial"),
    ("anything-delete", "DELETE", "/anything/items/9?hard=1", [], None),
    ("anything-options", "OPTIONS", "/anything/items", [], None),
    ("options-get", "OPTIONS", "/get?probe=1", [], None),
    ("options-post", "OPTIONS", "/post?probe=1", [("Origin", "https://tools.example.org")], None),
    ("post-on-get-route", "GET", "/post?x=1", [], None),
    ("delete-on-patch-route", "DELETE", "/patch", [], None),
    ("patch-on-put-route", "PATCH", "/put?x=1", [], None),
    ("put-on-delete-route", "PUT", "/delete?x=1", [], None),
    ("head-get", "HEAD", "/get?x=1", [], None),
    ("head-json", "HEAD", "/json", [], None),
    ("head-image-png", "HEAD", "/image/png", [], None),
    ("head-not-found", "HEAD", "/missing/page", [], None),
    ("image-png", "GET", "/image/png", [], None),
    ("image-jpeg", "GET", "/image/jpeg", [], None),
    ("image-webp", "GET", "/image/webp", [], None),
    ("delay-post", "POST", "/delay/0.1", [("Content-Type", "application/json")], '{"wait": true}'),
    ("anything-root-put", "PUT", "/anything?v=2", [("Content-Type", "application/json")], '{"swap": 1}'),
    ("anything-root-delete", "DELETE", "/anything?purge=yes", [], None),
    ("anything-root-options", "OPTIONS", "/anything?probe=1", [], None),
    ("post-on-get-route-query", "POST", "/get?x=1", [], None),
]


def raw_request(method, target, headers, body, host):
    if isinstance(body, str):
        body = body.encode("utf-8")
    lines = [f"{method} {target} HTTP/1.1", f"Host: {host}"]
    if not any(k.lower() == "user-agent" for k, _ in headers):
        lines.append("User-Agent: example-recorder/1.0")
    lines += [f"{k}: {v}" for k, v in headers]
    lines.append("X-Example: 1")
    if body is not None:
        lines.append(f"Content-Length: {len(body)}")
    lines.append("Connection: close")
    return (H.join(lines) + H + H).encode("latin-1") + (body or b"")


def exchange(host, port, data):
    s = socket.create_connection((host, port), timeout=30)
    s.sendall(data)
    chunks = []
    while True:
        b = s.recv(65536)
        if not b:
            break
        chunks.append(b)
    s.close()
    return b"".join(chunks)


def digest_handshake(host, port, out, n):
    """A full Digest exchange: the challenge, then an answer computed from it."""
    target = "/digest-auth/auth/alice/s3cret/MD5/never"
    first = exchange(host, port, raw_request("GET", target, [], None, f"{host}:{port}"))
    head = first.split(b"\r\n\r\n", 1)[0].decode("latin-1")
    challenge = re.search(r"(?im)^WWW-Authenticate:\s*Digest (.*)$", head).group(1)
    params = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
    cookie = "; ".join(m.split(";", 1)[0] for m in re.findall(r"(?im)^Set-Cookie:\s*(.*)$", head))
    ha1 = hashlib.md5(b"alice:" + params["realm"].encode() + b":s3cret").hexdigest()
    ha2 = hashlib.md5(("GET:" + target).encode()).hexdigest()
    cnonce, nc = "0a4f113b", "00000001"
    resp = hashlib.md5(f"{ha1}:{params['nonce']}:{nc}:{cnonce}:auth:{ha2}".encode()).hexdigest()
    auth = (f'Digest username="alice", realm="{params["realm"]}", nonce="{params["nonce"]}", '
            f'uri="{target}", algorithm=MD5, qop=auth, nc={nc}, cnonce="{cnonce}", '
            f'response="{resp}", opaque="{params["opaque"]}"')
    headers = [("Authorization", auth)] + ([("Cookie", cookie)] if cookie else [])
    req = raw_request("GET", target, headers, None, f"{host}:{port}")
    write(out, n, "digest-handshake-challenge", raw_request("GET", target, [], None, f"{host}:{port}"), first)
    write(out, n + 1, "digest-handshake-answer", req, exchange(host, port, req))


def write(out, n, name, req, resp):
    base = os.path.join(out, f"{n:03d}-{name}")
    with open(base + ".request", "wb") as fh:
        fh.write(req)
    with open(base + ".response", "wb") as fh:
        fh.write(resp)


def main():
    host, port, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    os.makedirs(out, exist_ok=True)
    n = 1
    for name, method, target, headers, body in REQUESTS:
        req = raw_request(method, target, headers, body, f"{host}:{port}")
        resp = exchange(host, port, req)
        if not resp.startswith(b"HTTP/1."):
            raise SystemExit(f"{name}: no HTTP response")
        write(out, n, name, req, resp)
        n += 1
    digest_handshake(host, port, out, n)
    print(f"recorded {n + 1} exchanges into {out}")


if __name__ == "__main__":
    main()
