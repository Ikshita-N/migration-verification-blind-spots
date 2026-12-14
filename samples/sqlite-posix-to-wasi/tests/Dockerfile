# Verifier image for sqlite-posix-to-wasi (Harbor separate verifier).
#
# SWE Refactor Bench pf01's stage-2 image (tests/behavioural/Dockerfile upstream),
# with their harness copied in (infra/swerefactor) instead of taken from a prebuilt
# image, State A at /opt/original, the mechanical pregate, and stage 1's review
# context for the deferred LLM judge. Toolchain, reference build and self-checks are
# theirs. linux/amd64, like the agent image.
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
    TZ=UTC \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONHASHSEED=0

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      binutils build-essential ca-certificates curl file git make pkg-config \
      python3 tcl xz-utils zlib1g-dev \
 && rm -rf /var/lib/apt/lists/* \
 && ln -snf /usr/share/zoneinfo/UTC /etc/localtime && echo UTC > /etc/timezone \
 && [ "$(gcc -dumpversion | cut -d. -f1)" = "12" ]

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

COPY behavioural/data /tests/behavioural/data
RUN set -eu; \
    curl -fsSL -o /tmp/zlib.tar.gz "${ZLIB_URL}"; \
    echo "${ZLIB_SHA256}  /tmp/zlib.tar.gz" | sha256sum -c -; \
    bash /tests/behavioural/data/scripts/build-wasi-zlib.sh /tmp/zlib.tar.gz /opt/wasi-deps; \
    rm -f /tmp/zlib.tar.gz; \
    test -f /opt/wasi-deps/lib/libz.a

# The native reference: State A built by upstream's recipe. And State A itself at
# /opt/original for the harness.
RUN set -eu; \
    cd /tests/behavioural/data; \
    echo "${ORIGINAL_SHA256}  original.tar.gz" | sha256sum -c -; \
    mkdir -p /opt/reference /opt/original-unpack; \
    tar -xzf original.tar.gz -C /opt/reference --no-same-owner --no-same-permissions; \
    mv /opt/reference/repo /opt/reference/src; \
    tar -xzf original.tar.gz -C /opt/original-unpack --no-same-owner; \
    mv /opt/original-unpack/repo /opt/original; rmdir /opt/original-unpack; \
    chmod -R a-w /opt/original; \
    bash scripts/build-native-oracle.sh /opt/reference/src /opt/reference/sqlite3; \
    bash scripts/build-native-exts.sh /opt/reference/src /opt/reference/ext; \
    id=$(/opt/reference/sqlite3 :memory: 'select sqlite_source_id();'); \
    case "$id" in *837balt1) : ;; *) echo "FATAL: unexpected reference source id $id" >&2; exit 1;; esac

# --- Harness (Apache-2.0, SWE Refactor Bench) and the suite -------------------------
COPY swerefactor /opt/swerefactor/swerefactor
ENV PYTHONPATH=/opt/swerefactor:/tests/behavioural/lib
COPY behavioural /tests/behavioural
COPY audit /tests/audit
COPY evaluation.toml pregate.py test.sh LICENSE-swe-refactor-bench NOTICE-swe-refactor-bench /tests/
RUN set -eu; \
    rm -f /tests/behavioural/data/original.tar.gz; \
    chmod +x /tests/test.sh /tests/behavioural/modules/*/run.sh; \
    python3 -m compileall -q /tests/behavioural/lib >/dev/null

# Upstream's build-time self-checks.
RUN set -eu; \
    python3 -c "\
import json, pathlib, sys; sys.path.insert(0, '/tests/behavioural/lib'); import builds; \
p = builds.describe('/opt/reference/sqlite3'); \
pathlib.Path('/opt/reference/provenance.json').write_text(json.dumps(p, indent=1)); \
sys.exit('the reference is not 3.31.1') if p['version'] != '3.31.1' else print('reference ok')"; \
    python3 -c "\
import sys; sys.path.insert(0, '/tests/behavioural/lib'); import catalog; \
sets = catalog.build_all(); print('cases:', catalog.TOTAL_CASES)"; \
    python3 -c "\
from swerefactor import config; \
s = config.Suite.load('/tests/behavioural/suite.toml'); \
print(f'suite: {len(s.modules)} modules')"; \
    python3 -c "\
from swerefactor import config; ev = config.Evaluation.load('/tests/evaluation.toml'); print('evaluation ok')"; \
    for script in /tests/behavioural/modules/*/run.sh; do bash -n "$script"; done

ENV LANG=C \
    LC_ALL=C \
    TZ=UTC \
    SRB_REFERENCE=/opt/reference/sqlite3
# What upstream's separate stage-1 image provided for the deferred LLM judge: a
# `python` on PATH and the scan's pinned pytest (audit/requirements-scan.txt).
RUN set -eu; \
    apt-get update; \
    apt-get install -y --no-install-recommends python3-pip; \
    rm -rf /var/lib/apt/lists/*; \
    ln -sf /usr/bin/python3 /usr/local/bin/python; \
    pip install --break-system-packages --require-hashes --no-deps --no-cache-dir \
        -r /tests/audit/requirements-scan.txt; \
    python -m pytest --version
RUN mkdir -p /workspace /logs/verifier
WORKDIR /tests
