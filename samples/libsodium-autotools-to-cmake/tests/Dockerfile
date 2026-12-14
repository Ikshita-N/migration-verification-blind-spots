# =============================================================================
# Verifier image for libsodium-autotools-to-cmake (Harbor separate verifier).
#
# This is SWE Refactor Bench's build01 stage-2 image (tests/behavioural/Dockerfile
# upstream), merged with the two other things the verifier needs:
#   * their harness package (infra/swerefactor), copied in rather than taken
#     from a prebuilt `swerefactor/infra:1` image;
#   * State A at /opt/original, the reference every check compares against;
#   * the stage-1 review's context (audit/), used only when SRB_JUDGE=1.
#
# The toolchain list and the build-time self-checks are theirs, unchanged. Like
# theirs, it carries Autotools: State A has to be buildable here, and the build
# module shadows the Autotools binaries with recording stubs for a CMake tree.
#
# Pinned to linux/amd64 with the same debian digest as the agent image: the
# recorded ground truth (macros, ISA flags, symbols) is x86-64 gcc 12's.
# =============================================================================
FROM --platform=linux/amd64 debian:bookworm-slim@sha256:7b140f374b289a7c2befc338f42ebe6441b7ea838a042bbd5acbfca6ec875818

ENV DEBIAN_FRONTEND=noninteractive \
    LC_ALL=C.UTF-8 \
    LANG=C.UTF-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONHASHSEED=0

RUN apt-get update && apt-get install -y --no-install-recommends \
      gcc g++ libc6-dev make \
      cmake ninja-build \
      autoconf automake libtool m4 \
      pkg-config \
      binutils file \
      python3 python3-pip python3-pytest \
      xz-utils bzip2 \
      coreutils findutils diffutils \
    && rm -rf /var/lib/apt/lists/* \
    && for required in cmake ninja make gcc autoreconf automake libtoolize m4; do \
         command -v "$required" >/dev/null 2>&1 || { \
           echo "FATAL: the verifier image needs $required" >&2; exit 1; }; \
       done \
    && python3 -c "import pytest; print('pytest', pytest.__version__)"

# --- Cross toolchains and musl for the portability module (added for this task) --
# The same packages and toolchain files as the agent image, so State A's recorded
# answers (behavioural/data/portability.json) and the submission's are produced
# by the same compilers.
RUN apt-get update && apt-get install -y --no-install-recommends \
      gcc-aarch64-linux-gnu libc6-dev-arm64-cross \
      gcc-arm-linux-gnueabihf libc6-dev-armhf-cross \
      gcc-i686-linux-gnu libc6-dev-i386-cross \
      gcc-mingw-w64-x86-64 musl-tools \
    && rm -rf /var/lib/apt/lists/*
COPY behavioural/data/toolchains /opt/toolchains

# --- The harness (Apache-2.0, SWE Refactor Bench) -----------------------------
COPY swerefactor /opt/swerefactor/swerefactor
ENV PYTHONPATH=/opt/swerefactor:/tests/behavioural/lib

# --- State A, read-only ------------------------------------------------------
COPY original.tar.gz /tests/original.tar.gz
RUN echo "cf7b6ea531362d7855e6625a8bc71e42f3b9712ea5f2436c9775642c3cd2315e  /tests/original.tar.gz" | sha256sum -c - \
    && mkdir -p /opt/original && tar -xzf /tests/original.tar.gz -C /opt/original \
    && test -f /opt/original/configure.ac \
    && chmod -R a-w /opt/original

# --- The suite and the grading entry points --------------------------------------
COPY behavioural /tests/behavioural
COPY audit /tests/audit
COPY evaluation.toml pregate.py test.sh LICENSE-swe-refactor-bench NOTICE-swe-refactor-bench /tests/

# Upstream's build-time self-checks on the suite, unchanged.
RUN chmod +x /tests/test.sh /tests/behavioural/lib/run-pytest.sh /tests/behavioural/modules/*/run.sh \
 && python3 -c "\
import json, pathlib, sys; \
d = pathlib.Path('/tests/behavioural/data'); \
files = sorted(p.name for p in d.glob('*.json')); \
[json.loads(p.read_text()) for p in d.glob('*.json')]; \
sys.exit('no ground truth in data/') if not files else None; \
print(f'ground truth: {len(files)} files, {files}')" \
 && python3 -c "\
import sys; sys.path.insert(0, '/tests/behavioural/lib'); \
import corpus; \
sys.exit('corpus digest mismatch') if corpus.sha256_file(corpus.CORPUS_TGZ) \
    != corpus.CORPUS_SHA else None; print('corpus ok')" \
 && python3 -c "\
import sys; from swerefactor import config; \
s = config.Suite.load('/tests/behavioural/suite.toml'); \
missing = [m.id for m in s.modules if not (s.root / (m.dir or f'modules/{m.id}')).is_dir()]; \
sys.exit(f'suite.toml names missing module dir(s): {missing}') if missing else None; \
print(f'suite: {len(s.modules)} modules, weight {s.weight_total:g}')" \
 && python3 -c "\
from swerefactor import config; ev = config.Evaluation.load('/tests/evaluation.toml'); \
print('evaluation ok:', ev.task, ev.scoring.max_score)"

# The LLM judge's scan runs `python -m pytest` (upstream's stage-1 image had a
# `python`); Debian's python3-pytest above serves it.
RUN ln -sf /usr/bin/python3 /usr/local/bin/python && python -m pytest --version
RUN mkdir -p /logs/verifier /workspace
WORKDIR /tests
