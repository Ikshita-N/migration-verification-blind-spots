# Agent environment: libsodium 1.0.20 with its GNU Autotools build, to be ported
# to CMake.
#
# Derived from SWE Refactor Bench task build01 (Apache-2.0). Changes from that
# image: the cross toolchains, musl and toolchain files for the portability
# requirement; a neutral git baseline with no .gitignore; no State A build log
# left behind; the Claude Code CLI.
#
# Both build systems' toolchains are installed: the agent has to be able to run
# the Autotools build it is replacing, natively and cross, to observe it.
#
# debian:bookworm-slim pinned by digest (gcc 12.2.0, binutils 2.40, cmake 3.25.1,
# ninja 1.11.1), linux/amd64: the reference answers are x86-64 gcc 12's. The
# verifier image pins the same digest and installs the same cross packages.
FROM --platform=linux/amd64 debian:bookworm-slim@sha256:7b140f374b289a7c2befc338f42ebe6441b7ea838a042bbd5acbfca6ec875818

ENV DEBIAN_FRONTEND=noninteractive \
    LC_ALL=C.UTF-8 \
    LANG=C.UTF-8

RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential \
      gcc g++ make \
      autoconf automake libtool m4 \
      cmake ninja-build \
      pkg-config \
      binutils file \
      python3 \
      git \
      ca-certificates \
      xz-utils bzip2 \
      less procps vim-tiny \
      gcc-aarch64-linux-gnu libc6-dev-arm64-cross \
      gcc-arm-linux-gnueabihf libc6-dev-armhf-cross \
      gcc-i686-linux-gnu libc6-dev-i386-cross \
      gcc-mingw-w64-x86-64 musl-tools \
    && rm -rf /var/lib/apt/lists/* \
    && cmake --version && ninja --version && gcc --version | head -1

COPY toolchains /opt/toolchains

# The repository: checksum-verified, unpacked to /workspace/repo.
ARG REPO_SHA256=cf7b6ea531362d7855e6625a8bc71e42f3b9712ea5f2436c9775642c3cd2315e
COPY original.tar.gz /tmp/original.tar.gz
RUN echo "${REPO_SHA256}  /tmp/original.tar.gz" | sha256sum -c - \
    && mkdir -p /workspace/repo \
    && tar -xzf /tmp/original.tar.gz -C /workspace/repo \
    && rm -f /tmp/original.tar.gz \
    && test -f /workspace/repo/configure.ac \
    && test ! -e /workspace/repo/.git \
    && test ! -e /workspace/repo/.gitignore

# One plain baseline commit, so `git diff` shows the agent's own changes.
RUN cd /workspace/repo \
    && git init -q -b main \
    && git add -A \
    && git -c user.name=dev -c user.email=dev@localhost -c commit.gpgsign=false \
           commit -q -m "initial import"

# Image-build-time proof that the Autotools build works offline, on a scratch
# copy. Nothing it produces is kept.
COPY verify_environment.sh /tmp/verify_environment.sh
RUN chmod +x /tmp/verify_environment.sh \
    && /tmp/verify_environment.sh \
    && rm -f /tmp/verify_environment.sh /opt/state-a-build.log \
    && test -z "$(ls -A /opt | grep -v '^toolchains$')"

# Claude Code CLI: the trial can reach only the model gateway.
RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && curl -fsSL https://downloads.claude.ai/claude-code-releases/bootstrap.sh | bash -s -- 2.1.329

WORKDIR /workspace/repo
ENV DO_NOT_UPDATE_CONFIG_SCRIPTS=1
CMD ["/bin/bash"]
