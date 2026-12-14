# =============================================================================
# miniserve-actix-to-axum -- agent environment image (the verifier runs in it too).
#
# Adapted from SWE Refactor Bench task fw05-miniserve-actix-to-axum
# (https://github.com/Einsia/SWE-Refactor-Bench, Apache-2.0). Nothing of the grader
# is installed here: tests/test.sh brings its own packages from /tests.
#
# Their agent image, unchanged in substance:
#   1. Unpack the frozen State A repo (miniserve 0.27.1 on actix-web 4) and
#      commit it as the only commit of a fresh git repo.
#   2. Fetch the crates.io closure at build time against pinned digests, then
#      derive the DELIVERY registry by deleting the 18 retired actix crates.
#   3. Build the read-only State A oracle binary, then delete every actix byte.
#   4. Warm the release build cache for the target (axum) stack.
#   5. Assert that actix cannot be resolved and that the baseline cannot build.
#
# The trial itself has no network except the model gateway.
# =============================================================================

FROM rust@sha256:83101f6985c93e1e6501b3375de188ee3d2cbb89968bcc91611591f9f447bd42
# = rust:1.77.2-bookworm (multi-arch: amd64 and arm64)

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    TZ=UTC \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    CARGO_TERM_COLOR=never \
    RUST_BACKTRACE=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl jq file procps binutils python3 git tzdata \
    && rm -rf /var/lib/apt/lists/*

RUN printf 'export PATH="%s"\n' \
      '/usr/local/cargo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin' \
      > /etc/profile.d/10-rust.sh \
 && chmod 0644 /etc/profile.d/10-rust.sh \
 && bash -lc 'command -v cargo && cargo --version && command -v rustc'

COPY scripts/srb-registry-tool  /usr/local/bin/srb-registry-tool
COPY scripts/srb-sample-tree    /usr/local/bin/srb-sample-tree
COPY scripts/miniserve-oracle   /usr/local/bin/miniserve-oracle
RUN chmod +x /usr/local/bin/srb-registry-tool /usr/local/bin/srb-sample-tree \
             /usr/local/bin/miniserve-oracle

# --- 1. Repo snapshot ----------------------------------------------------------
WORKDIR /workspace
COPY original.tar.gz /tmp/original.tar.gz
COPY original.sha256 /tmp/original.sha256

RUN set -eu; \
    cd /tmp && sha256sum -c original.sha256; \
    tar xzf /tmp/original.tar.gz -C /workspace; \
    test -f /workspace/repo/Cargo.toml; \
    test -f /workspace/repo/src/main.rs; \
    grep -q '^actix-web' /workspace/repo/Cargo.toml; \
    test ! -e /workspace/repo/.git; \
    rm -f /tmp/original.tar.gz /tmp/original.sha256

RUN set -eu; \
    cd /workspace/repo; \
    git init -q -b main; \
    git config user.email "task@example.invalid"; \
    git config user.name  "baseline"; \
    git config commit.gpgsign false; \
    git add -A; \
    git commit -q -m "baseline: miniserve 0.27.1 on actix-web 4"; \
    test "$(git rev-list --count HEAD)" = "1"

# --- 2. Registries ---------------------------------------------------------------
COPY warmup /tmp/srb-warmup

RUN set -eu; \
    python3 /tmp/srb-warmup/build-registry.py \
        --lock /tmp/srb-warmup/lock-baseline.lock \
        --lock /tmp/srb-warmup/lock-target.lock \
        --pin  /tmp/srb-warmup/registry-manifest-baseline.json \
        --out  /opt/srb/registry-full; \
    cp /tmp/srb-warmup/retired-crates.txt     /opt/srb/retired-crates.txt; \
    cp /tmp/srb-warmup/registry-manifest.json /opt/srb/registry-manifest.json

COPY manifest-target.toml    /opt/srb/manifest-target.toml
COPY tree-spec.json          /opt/srb/tree-spec.json
COPY tls                     /opt/srb/tls
COPY auth                    /opt/srb/auth

RUN set -eu; \
    cp -a /opt/srb/registry-full /opt/srb/registry; \
    srb-registry-tool retire --registry /opt/srb/registry \
                             --retired  /opt/srb/retired-crates.txt; \
    srb-registry-tool verify --registry /opt/srb/registry \
                             --manifest /opt/srb/registry-manifest.json

RUN printf '%s\n' \
    '# The only crate source in this image.' \
    '[source.crates-io]' \
    'replace-with = "srb-mirror"' \
    '' \
    '[source.srb-mirror]' \
    'local-registry = "/opt/srb/registry"' \
    '' \
    '[net]' \
    'offline = true' \
    '' \
    '[term]' \
    'color = "never"' \
    > "${CARGO_HOME}/config.toml"

# --- 3. The State A oracle (deleted again by the verifier before grading) -------
RUN set -eu; \
    cp -a /workspace/repo /opt/oracle-build; \
    cd /opt/oracle-build; \
    rm -rf .git; \
    printf '[source.crates-io]\nreplace-with = "full"\n\n[source.full]\nlocal-registry = "/opt/srb/registry-full"\n\n[net]\noffline = true\n' \
        >> .cargo/config.toml; \
    CARGO_HOME=/opt/oracle-cargo cargo build --locked --offline --release --bin miniserve; \
    mkdir -p /opt/oracle; \
    install -m 0555 target/release/miniserve /opt/oracle/miniserve; \
    cd /; \
    rm -rf /opt/oracle-build /opt/oracle-cargo; \
    /opt/oracle/miniserve --version

RUN set -eu; \
    srb-sample-tree --root /opt/oracle-root --spec /opt/srb/tree-spec.json > /dev/null; \
    /opt/oracle/miniserve /opt/oracle-root --index index.html --interfaces 127.0.0.1 \
        --port 8899 --enable-tar --enable-zip --readme > /tmp/oracle-boot.log 2>&1 & \
    ok=0; \
    for _ in $(seq 1 60); do \
        curl -sf http://127.0.0.1:8899/ > /dev/null 2>&1 && { ok=1; break; }; \
        sleep 0.5; \
    done; \
    [ "$ok" = 1 ] || cat /tmp/oracle-boot.log >&2; \
    pkill -f '/opt/oracle/miniserve' 2>/dev/null || true; \
    rm -f /tmp/oracle-boot.log; \
    test "$ok" = 1

RUN set -eu; \
    rm -rf /opt/srb/registry-full /tmp/srb-warmup; \
    leaks="$(find / -xdev \( -name 'actix-*' -o -name 'actix_*' \) \
             -not -path '/proc/*' -not -path '/sys/*' 2>/dev/null || true)"; \
    if [ -n "$leaks" ]; then \
        echo "FATAL: actix artefacts survive in the image:" >&2; \
        printf '%s\n' "$leaks" | head -20 >&2; \
        exit 1; \
    fi

# --- 4. Warm the release cache for the target stack --------------------------------
RUN set -eu; \
    srb-registry-tool closuretoml --deps     /opt/srb/manifest-target.toml \
                                  --baseline /workspace/repo/Cargo.toml \
                                  --retired  /opt/srb/retired-crates.txt \
                                  --out      /opt/closure/Cargo.toml; \
    cd /opt/closure; \
    if ! CARGO_TARGET_DIR=/tmp/closure-dbg cargo build --offline > /tmp/closure.log 2>&1; then \
        echo 'FATAL: the delivery registry cannot build its own closure (debug)' >&2; \
        tail -40 /tmp/closure.log >&2; exit 1; \
    fi; \
    rm -rf /tmp/closure-dbg; \
    if ! CARGO_TARGET_DIR=/workspace/repo/target cargo build --offline --release \
            > /tmp/closure-rel.log 2>&1; then \
        echo 'FATAL: the delivery registry cannot build its own closure (release)' >&2; \
        tail -40 /tmp/closure-rel.log >&2; exit 1; \
    fi; \
    cd /; rm -rf /opt/closure /tmp/closure.log /tmp/closure-rel.log; \
    rm -f /workspace/repo/target/release/srb-closure; \
    du -sh /workspace/repo/target | sed 's/^/warm cache: /'

COPY probe /opt/probe
RUN set -eu; \
    cd /opt/probe; \
    if ! CARGO_TARGET_DIR=/opt/probe-target cargo build --offline > /tmp/probe.log 2>&1; then \
        echo 'FATAL: the axum probe does not compile against the delivery registry' >&2; \
        tail -40 /tmp/probe.log >&2; exit 1; \
    fi; \
    /opt/probe-target/debug/srb-probe; \
    cd /; rm -rf /opt/probe /opt/probe-target /tmp/probe.log

# --- 5. The delivery registry refuses actix, so the baseline cannot build -----
RUN set -eu; \
    mkdir -p /opt/assert/src && cd /opt/assert; \
    printf 'fn main() {}\n' > src/main.rs; \
    for crate_name in actix-web actix-files actix-multipart actix-web-httpauth; do \
        printf '[package]\nname = "a"\nversion = "0.0.0"\nedition = "2021"\npublish = false\n\n[dependencies]\n%s = "4"\n' \
            "$crate_name" > Cargo.toml; \
        rm -f Cargo.lock; \
        if CARGO_TARGET_DIR=/opt/assert-target cargo build --offline > /tmp/a.log 2>&1; then \
            echo "FATAL: $crate_name is obtainable from the delivery registry" >&2; exit 1; \
        fi; \
        grep -qi 'no matching package named' /tmp/a.log \
            || { echo "FATAL: $crate_name failed for an unexpected reason" >&2; tail -10 /tmp/a.log >&2; exit 1; }; \
    done; \
    cd /; rm -rf /opt/assert /opt/assert-target /tmp/a.log

RUN set -eu; \
    cp -a /workspace/repo /tmp/baseline-check; \
    cd /tmp/baseline-check; \
    if CARGO_TARGET_DIR=/tmp/baseline-target cargo build --offline --bin miniserve \
            > /tmp/baseline.log 2>&1; then \
        echo 'FATAL: the baseline builds without actix -- the gate is inert' >&2; exit 1; \
    fi; \
    cd /; rm -rf /tmp/baseline-check /tmp/baseline-target /tmp/baseline.log

RUN set -eu; cd /workspace/repo; test -z "$(git status --porcelain)"

# --- Only what the agent needs stays ----------------------------------------------
# The build-time helpers, the registry's bookkeeping, the target manifest and the
# notes beside the TLS and auth material are removed. The verifier restores what
# it needs from /tests (tests/test.sh step 1).
RUN set -eu; \
    rm -f /usr/local/bin/srb-registry-tool /usr/local/bin/srb-sample-tree \
          /opt/srb/manifest-target.toml /opt/srb/retired-crates.txt \
          /opt/srb/registry-manifest.json /opt/srb/tree-spec.json \
          /opt/srb/tls/README.txt /opt/srb/auth/README.txt; \
    test "$(ls /opt/srb | sort | tr '\n' ' ')" = "auth registry tls "; \
    test ! -e /opt/srb-grader

# --- Claude Code (REQUIRED for closed internet) ----------------------------------
RUN curl -fsSL https://downloads.claude.ai/claude-code-releases/bootstrap.sh | bash -s -- 2.1.329

ENV SRB_TLS_DIR=/opt/srb/tls \
    SRB_AUTH_FILE=/opt/srb/auth/auth-file.txt

WORKDIR /workspace/repo
