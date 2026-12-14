# Agent environment: gopkg.in/yaml.v3 v3.0.1 (Go), to be ported to Zig.
#
# Derived from SWE Refactor Bench task lang05 (Apache-2.0): the same digest-pinned
# Debian base, Debian snapshot, Zig 0.14.1 and Go 1.23.4. Changes from upstream's
# image: the repository's probe package also answers two typed operations
# (`value`, `marshal`); the benchmark pointer README and grader-facing comments are
# gone; no contract file or baseline record under /opt; a neutral git baseline;
# root rather than a dedicated user; the Claude Code CLI.
FROM --platform=linux/amd64 debian@sha256:7b140f374b289a7c2befc338f42ebe6441b7ea838a042bbd5acbfca6ec875818

ARG DEBIAN_SNAPSHOT=20251020T000000Z
ARG GO_VERSION=1.23.4
ARG GO_SHA256=6924efde5de86fe277676e929dc9917d466efa02fb934197bc2eba35d5680971
ARG ZIG_VERSION=0.14.1
ARG ZIG_SHA256=24aeeec8af16c381934a6cd7d95c807a8cb2cf7df9fa40d359aa884195c4716c
ARG REPO_SHA256=9340bd820ff836ced123c57b6ff6f39e282877d6b0f2b8f5435aa3a3255dcbf1
ARG REPO_FILES=33

SHELL ["/bin/bash", "-euo", "pipefail", "-c"]
ENV DEBIAN_FRONTEND=noninteractive \
    TZ=UTC \
    LC_ALL=C.UTF-8 \
    LANG=C.UTF-8

RUN rm -f /etc/apt/sources.list.d/*; \
    printf '%s\n' \
      "deb http://snapshot.debian.org/archive/debian/${DEBIAN_SNAPSHOT} bookworm main" \
      "deb http://snapshot.debian.org/archive/debian-security/${DEBIAN_SNAPSHOT} bookworm-security main" \
      "deb http://snapshot.debian.org/archive/debian/${DEBIAN_SNAPSHOT} bookworm-updates main" \
      > /etc/apt/sources.list; \
    printf 'Acquire::Check-Valid-Until "false";\n' > /etc/apt/apt.conf.d/99no-check-valid-until; \
    printf 'Acquire::Retries "5";\n' > /etc/apt/apt.conf.d/99retries
RUN apt-get -qq update \
 && apt-get -qq install -y --no-install-recommends \
      ca-certificates=20230311+deb12u1 \
      curl=7.88.1-10+deb12u14 \
      xz-utils=5.4.1-1 \
      git=1:2.39.5-0+deb12u2 \
      make=4.3-4.1 \
      python3=3.11.2-1+b1 \
      file=1:5.44-3 \
 && rm -rf /var/lib/apt/lists/*

# Zig 0.14.1 and Go 1.23.4, digest-checked.
RUN cd /tmp \
 && curl -fsSLO "https://ziglang.org/download/${ZIG_VERSION}/zig-x86_64-linux-${ZIG_VERSION}.tar.xz" \
 && echo "${ZIG_SHA256}  zig-x86_64-linux-${ZIG_VERSION}.tar.xz" | sha256sum -c - \
 && install -d /opt/zig \
 && tar -xJf "zig-x86_64-linux-${ZIG_VERSION}.tar.xz" -C /opt/zig --strip-components=1 \
 && rm -f "zig-x86_64-linux-${ZIG_VERSION}.tar.xz" \
 && ln -s /opt/zig/zig /usr/local/bin/zig \
 && zig version | grep -Fx "${ZIG_VERSION}"
RUN cd /tmp \
 && curl -fsSLO "https://go.dev/dl/go${GO_VERSION}.linux-amd64.tar.gz" \
 && echo "${GO_SHA256}  go${GO_VERSION}.linux-amd64.tar.gz" | sha256sum -c - \
 && tar -xzf "go${GO_VERSION}.linux-amd64.tar.gz" -C /usr/local \
 && rm -f "go${GO_VERSION}.linux-amd64.tar.gz" \
 && ln -s /usr/local/go/bin/go /usr/local/bin/go \
 && ln -s /usr/local/go/bin/gofmt /usr/local/bin/gofmt \
 && go version | cut -d' ' -f3 | grep -Fx "go${GO_VERSION}"

ENV ZIG_GLOBAL_CACHE_DIR=/tmp/zig-cache-global \
    ZIG_LOCAL_CACHE_DIR=/tmp/zig-cache-local \
    GOPATH=/opt/gopath \
    GOMODCACHE=/opt/gopath/pkg/mod \
    GOCACHE=/tmp/go-build \
    CGO_ENABLED=0

# The repository: checksum-verified, 33 files, no VCS data.
COPY original.tar.gz /tmp/original.tar.gz
RUN echo "${REPO_SHA256}  /tmp/original.tar.gz" | sha256sum -c - \
 && install -d -m 0755 /workspace \
 && tar -xzf /tmp/original.tar.gz -C /workspace --no-same-owner \
 && rm -f /tmp/original.tar.gz \
 && test "$(find /workspace/repo -type f | wc -l)" = "${REPO_FILES}" \
 && test -z "$(find /workspace/repo -name '.*' ! -name . -print -quit)"

# Prime the module cache so `go build` / `go test` work offline, then prove the
# original builds and its tests pass, and the Zig stub builds -- leaving the tree
# exactly as it was.
RUN install -d -m 0777 /tmp/zig-cache-global /tmp/zig-cache-local /tmp/go-build \
 && cp -a /workspace/repo /tmp/prime \
 && cd /tmp/prime && GOFLAGS=-mod=mod go mod download all \
 && cmp /tmp/prime/go.sum /workspace/repo/go.sum && rm -rf /tmp/prime \
 && cd /workspace/repo \
 && before="$(find . -type f | sort | xargs sha256sum | sha256sum)" \
 && GOPROXY=off go build ./... \
 && GOPROXY=off go test ./... > /tmp/statea-tests.txt 2>&1 \
 && grep -qE '^ok\s' /tmp/statea-tests.txt && ! grep -qE '^(FAIL|--- FAIL)' /tmp/statea-tests.txt \
 && zig build && test -x zig-out/bin/yaml-probe \
 && { printf '{"id":1,"op":"hello"}\n' | ./zig-out/bin/yaml-probe; test "$?" = 70; } \
 && zig build test \
 && rm -rf zig-out .zig-cache zig-cache /tmp/statea-tests.txt \
 && test "$(find . -type f | sort | xargs sha256sum | sha256sum)" = "$before" \
 && rm -rf /tmp/go-build/* /tmp/zig-cache-global/* /tmp/zig-cache-local/* /root/.config/go

# One plain baseline commit, so `git diff` shows the agent's own changes.
RUN cd /workspace/repo \
 && git init -q -b main \
 && git add -A \
 && git -c user.name=dev -c user.email=dev@localhost -c commit.gpgsign=false \
        commit -q -m "initial import" \
 && test -z "$(ls -A /opt | grep -v -x -e zig -e gopath)"

# Claude Code CLI.
RUN curl -fsSL https://downloads.claude.ai/claude-code-releases/bootstrap.sh | bash -s -- 2.1.329

WORKDIR /workspace/repo
