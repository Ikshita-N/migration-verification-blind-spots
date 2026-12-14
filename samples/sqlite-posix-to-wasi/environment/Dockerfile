# Agent environment: SQLite 3.31.1 (POSIX), to be ported to wasm32-wasi.
#
# Derived from SWE Refactor Bench task pf01 (Apache-2.0). Changes from that image:
# no native reference binary, no build recipes, inventory or toolchain record left
# on disk, no import-listing helper; a neutral git baseline with no .gitignore; the
# launcher kept as /usr/local/bin/wasi-run with neutral wording; the Claude Code
# CLI; pinned to linux/amd64 (wasi-sdk and wasmtime are x86-64 releases).
FROM --platform=linux/amd64 debian:bookworm-slim@sha256:7b140f374b289a7c2befc338f42ebe6441b7ea838a042bbd5acbfca6ec875818

ARG ORIGINAL_SHA256=928d7a4dba8359bbac94e515a75e7898fe66f732a308eee1520b495356e407e1
ARG WASI_SDK_URL=https://github.com/WebAssembly/wasi-sdk/releases/download/wasi-sdk-24/wasi-sdk-24.0-x86_64-linux.tar.gz
ARG WASI_SDK_SHA256=c6c38aab56e5de88adf6c1ebc9c3ae8da72f88ec2b656fb024eda8d4167a0bc5
ARG WASMTIME_URL=https://github.com/bytecodealliance/wasmtime/releases/download/v24.0.0/wasmtime-v24.0.0-x86_64-linux.tar.xz
ARG WASMTIME_SHA256=27b4dff2ec7ab3148c73504f029f281bb78e0cea45d978f74e9f8c1d5585f8e6
ARG ZLIB_URL=https://zlib.net/fossils/zlib-1.2.11.tar.gz
ARG ZLIB_SHA256=c3e5e9fdd5004dcb542feda5ee4f0ff0744628baf8ed2dd5d66f8ca1197cb1a1

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    TZ=UTC

# The same package list as the verifier image: the submission's build-wasi.sh runs
# there too.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      binutils build-essential ca-certificates curl file git make pkg-config \
      python3 tcl xz-utils zlib1g-dev \
 && rm -rf /var/lib/apt/lists/* \
 && ln -snf /usr/share/zoneinfo/UTC /etc/localtime && echo UTC > /etc/timezone \
 && [ "$(gcc -dumpversion | cut -d. -f1)" = "12" ]

# wasi-sdk 24.0 and wasmtime 24.0.0, digest-checked.
RUN set -eu; \
    curl -fsSL -o /tmp/wasi-sdk.tar.gz "${WASI_SDK_URL}"; \
    echo "${WASI_SDK_SHA256}  /tmp/wasi-sdk.tar.gz" | sha256sum -c -; \
    mkdir -p /opt/wasi-sdk; \
    tar -xzf /tmp/wasi-sdk.tar.gz -C /opt/wasi-sdk --strip-components=1; \
    rm -f /tmp/wasi-sdk.tar.gz; \
    curl -fsSL -o /tmp/wasmtime.tar.xz "${WASMTIME_URL}"; \
    echo "${WASMTIME_SHA256}  /tmp/wasmtime.tar.xz" | sha256sum -c -; \
    mkdir -p /opt/wasmtime; \
    tar -xJf /tmp/wasmtime.tar.xz -C /opt/wasmtime --strip-components=1; \
    rm -f /tmp/wasmtime.tar.xz

ENV WASI_SDK_PATH=/opt/wasi-sdk \
    WASI_DEPS=/opt/wasi-deps \
    PATH=/opt/wasi-sdk/bin:/opt/wasmtime:/usr/local/bin:/usr/bin:/bin

RUN clang --version | head -1 | grep -q '18\.1\.2-wasi-sdk' \
 && wasmtime --version | grep -q '24\.0\.0'

# zlib 1.2.11 cross-built for wasm32-wasi into $WASI_DEPS (same recipe and prefix as
# the verifier image). The recipe itself is not kept.
COPY scripts/build-wasi-zlib.sh /tmp/build-wasi-zlib.sh
RUN set -eu; \
    curl -fsSL -o /tmp/zlib.tar.gz "${ZLIB_URL}"; \
    echo "${ZLIB_SHA256}  /tmp/zlib.tar.gz" | sha256sum -c -; \
    bash /tmp/build-wasi-zlib.sh /tmp/zlib.tar.gz /opt/wasi-deps; \
    rm -f /tmp/zlib.tar.gz /tmp/build-wasi-zlib.sh; \
    test -f /opt/wasi-deps/lib/libz.a; \
    test -f /opt/wasi-deps/include/zlib.h; \
    if find / -xdev -name '*.wasm' -print -quit 2>/dev/null | grep -q .; then \
      echo "FATAL: image ships a .wasm file" >&2; exit 1; \
    fi

# The repository: checksum-verified, matched file-for-file against its inventory,
# then the inventory is removed.
COPY original.tar.gz /tmp/original.tar.gz
COPY state_a_files.txt /tmp/state_a_files.txt
RUN set -eu; \
    echo "${ORIGINAL_SHA256}  /tmp/original.tar.gz" | sha256sum -c -; \
    mkdir -p /workspace /tmp/unpack; \
    tar -xzf /tmp/original.tar.gz -C /tmp/unpack; \
    mv /tmp/unpack/repo /workspace/repo; \
    rm -rf /tmp/unpack /tmp/original.tar.gz; \
    python3 - <<'PY'
import hashlib, pathlib, sys
root = pathlib.Path("/workspace/repo")
expected = {}
for line in pathlib.Path("/tmp/state_a_files.txt").read_text("utf-8").splitlines():
    if line.strip():
        digest, _, rel = line.partition("  ")
        expected[rel] = digest
actual = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
          for p in root.rglob("*") if p.is_file()}
if actual != expected:
    sys.exit("FATAL: repository does not match its inventory")
PY
RUN rm -f /tmp/state_a_files.txt \
 && test ! -e /workspace/repo/build-wasi.sh \
 && test ! -e /workspace/repo/sqlite3.wasm \
 && test ! -e /workspace/repo/sqlite3.c

# Image-build-time proof of the premise (native build works; wasm32-wasi build of the
# original fails; SQLITE_OS_OTHER=1 is reachable), on a scratch copy. Nothing kept.
COPY verify_environment.sh /tmp/verify_environment.sh
RUN chmod +x /tmp/verify_environment.sh \
 && WASI_SDK_PATH=/opt/wasi-sdk WASMTIME_BIN=/opt/wasmtime/wasmtime \
    /tmp/verify_environment.sh /workspace/repo \
 && rm -f /tmp/verify_environment.sh

# The launcher the finished module is run with.
COPY scripts/wasi-run /usr/local/bin/wasi-run
RUN chmod +x /usr/local/bin/wasi-run

# One plain baseline commit, so `git diff` shows the agent's own changes.
RUN cd /workspace/repo \
 && git init -q -b main \
 && git add -A \
 && git -c user.name=dev -c user.email=dev@localhost -c commit.gpgsign=false \
        commit -q -m "initial import" \
 && test -z "$(ls -A /opt | grep -v -x -e wasi-sdk -e wasmtime -e wasi-deps)"

# Claude Code CLI: the trial can reach only the model gateway.
RUN curl -fsSL https://downloads.claude.ai/claude-code-releases/bootstrap.sh | bash -s -- 2.1.329

WORKDIR /workspace/repo
