# Agent environment: JSONata 2.2.2 (JavaScript), to be rewritten in TypeScript.
#
# Derived from SWE Refactor Bench task lang07 (Apache-2.0); same digest-pinned
# Debian base, Debian snapshot, node 24.18.1 and tsc 5.9.3 as the verifier image.
# Changes from upstream's image: State A's comments no longer describe the grader
# and its protocol document is named PROBE.md; no contract file or baseline record
# under /opt; a neutral git baseline; root rather than a dedicated user; curl and
# the Claude Code CLI. The trial can reach only the model gateway.

ARG DEBIAN_FRONTEND=noninteractive
ARG DEBIAN_SNAPSHOT=20251020T000000Z

FROM --platform=linux/amd64 debian@sha256:26f2a7cab45014541c65f9d140ccfa6aaefbb49686c6759bea9c6f7f5bb3d72f AS fetch
ARG DEBIAN_FRONTEND
ARG DEBIAN_SNAPSHOT
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
RUN set -eux; \
    rm -f /etc/apt/sources.list /etc/apt/sources.list.d/*; \
    printf '%s\n' \
      'Types: deb' \
      "URIs: http://snapshot.debian.org/archive/debian/${DEBIAN_SNAPSHOT}" \
      'Suites: bookworm bookworm-updates' \
      'Components: main' \
      'Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg' \
      '' \
      'Types: deb' \
      "URIs: http://snapshot.debian.org/archive/debian-security/${DEBIAN_SNAPSHOT}" \
      'Suites: bookworm-security' \
      'Components: main' \
      'Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg' \
      > /etc/apt/sources.list.d/debian.sources; \
    echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99snapshot; \
    apt-get -o Acquire::Retries=8 update; \
    apt-get install -y --no-install-recommends \
      ca-certificates=20230311+deb12u1 \
      curl=7.88.1-10+deb12u14 \
    ; \
    rm -rf /var/lib/apt/lists/*
WORKDIR /dl
RUN set -eux; \
    curl -fsSL --retry 5 --retry-connrefused -o node.tar.xz \
      https://nodejs.org/dist/v24.18.1/node-v24.18.1-linux-x64.tar.xz; \
    echo 'd6c664df3f3f61458e8c277585571328522d705166723a7c7823a9253a4d15a0  node.tar.xz' \
      | sha256sum -c -; \
    curl -fsSL --retry 5 --retry-connrefused -o typescript.tgz \
      https://registry.npmjs.org/typescript/-/typescript-5.9.3.tgz; \
    echo '10e108c9cf7d5f2879053dff18515fb405abf2ccef63eaaf017d9c571687a1d3  typescript.tgz' \
      | sha256sum -c -

FROM --platform=linux/amd64 debian@sha256:26f2a7cab45014541c65f9d140ccfa6aaefbb49686c6759bea9c6f7f5bb3d72f
ARG DEBIAN_FRONTEND
ARG DEBIAN_SNAPSHOT
ARG ORIGINAL_SHA256=839f8c7315fb6acb5bcfbe07a003eff78a7ea7dbc7408ffdda45b806dc34ab19
SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# The verifier's package list, plus git (for the baseline commit) and curl (for the
# Claude Code installer).
RUN set -eux; \
    rm -f /etc/apt/sources.list /etc/apt/sources.list.d/*; \
    printf '%s\n' \
      'Types: deb' \
      "URIs: http://snapshot.debian.org/archive/debian/${DEBIAN_SNAPSHOT}" \
      'Suites: bookworm bookworm-updates' \
      'Components: main' \
      'Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg' \
      '' \
      'Types: deb' \
      "URIs: http://snapshot.debian.org/archive/debian-security/${DEBIAN_SNAPSHOT}" \
      'Suites: bookworm-security' \
      'Components: main' \
      'Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg' \
      > /etc/apt/sources.list.d/debian.sources; \
    echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99snapshot; \
    apt-get -o Acquire::Retries=8 update; \
    apt-get install -y --no-install-recommends \
      ca-certificates=20230311+deb12u1 \
      curl=7.88.1-10+deb12u14 \
      git=1:2.39.5-0+deb12u2 \
      git-man=1:2.39.5-0+deb12u2 \
      python3=3.11.2-1+b1 \
      tzdata=2025b-0+deb12u2 \
      xz-utils=5.4.1-1 \
    ; \
    rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/*.deb /var/cache/apt/*.bin

# node, and tsc as a global (there is no registry at run time).
COPY --from=fetch /dl/node.tar.xz /dl/typescript.tgz /tmp/
RUN set -eux; \
    install -d /usr/local/lib/nodejs; \
    tar -xJf /tmp/node.tar.xz -C /usr/local/lib/nodejs --strip-components=1; \
    ln -s /usr/local/lib/nodejs/bin/node /usr/local/bin/node; \
    ln -s /usr/local/lib/nodejs/bin/npm /usr/local/bin/npm; \
    ln -s /usr/local/lib/nodejs/bin/npx /usr/local/bin/npx; \
    npm install -g --no-audit --no-fund /tmp/typescript.tgz; \
    ln -sf /usr/local/lib/nodejs/bin/tsc /usr/local/bin/tsc; \
    npm cache clean --force; \
    rm -rf /root/.npm /tmp/node.tar.xz /tmp/typescript.tgz; \
    test "$(node --version)" = "v24.18.1"; \
    test "$(tsc --version)" = "Version 5.9.3"

# The repository: checksum-verified, 15 files, no tsconfig, no VCS data.
COPY original.tar.gz /tmp/original.tar.gz
RUN set -eux; \
    echo "${ORIGINAL_SHA256}  /tmp/original.tar.gz" | sha256sum -c -; \
    install -d -m 0755 /workspace/repo; \
    tar -xzf /tmp/original.tar.gz -C /workspace/repo --strip-components=1 --no-same-owner; \
    rm -f /tmp/original.tar.gz; \
    cd /workspace/repo; \
    test "$(find . -type f | wc -l)" = 15; \
    test ! -e tsconfig.json; \
    test -z "$(find . -name '.*' ! -name . -print -quit)"

# Proof that the original builds and answers, on the workspace; then its output is
# removed so the workspace is the source snapshot again.
RUN set -eux; \
    cd /workspace/repo; \
    npm run build > /tmp/build.log 2>&1 || { tail -40 /tmp/build.log; exit 1; }; \
    npm run selfcheck > /tmp/selfcheck.log 2>&1 || { tail -40 /tmp/selfcheck.log; exit 1; }; \
    got="$(echo '{"id":7,"op":"eval","expr":"$sum(Account.Order.Product.(Price*Quantity))","input":{"Account":{"Order":[{"Product":[{"Price":34.45,"Quantity":2},{"Price":21.67,"Quantity":1}]}]}}}' | node dist/probe.js)"; \
    test "$got" = '{"id":7,"ok":true,"op":"eval","result":{"results":[["d",90.57000000000001]]}}'; \
    rm -rf dist /tmp/build.log /tmp/selfcheck.log /root/.npm /tmp/node-compile-cache; \
    test "$(find . -type f | wc -l)" = 15

# One plain baseline commit, so `git diff` shows the agent's own changes.
RUN cd /workspace/repo \
 && git init -q -b main \
 && git add -A \
 && git -c user.name=dev -c user.email=dev@localhost -c commit.gpgsign=false \
        commit -q -m "initial import" \
 && test -z "$(ls -A /opt)"

# Claude Code CLI.
RUN curl -fsSL https://downloads.claude.ai/claude-code-releases/bootstrap.sh | bash -s -- 2.1.329

ENV NODE_OPTIONS=--max-old-space-size=2048 \
    npm_config_offline=true \
    npm_config_update_notifier=false \
    npm_config_fund=false \
    npm_config_audit=false \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=UTC \
    LC_ALL=C.UTF-8 \
    LANG=C.UTF-8
WORKDIR /workspace/repo
