#!/bin/bash
# Reference solution: libsodium 1.0.20 ported from GNU Autotools to CMake.
#
# Provenance.
#   Base: the final repository of SWE Refactor Bench's build01 run "kimi-k3 /
#   max" (Claude Code harness), rebuilt mechanically from the published
#   trajectory -- its successful Write/Edit calls replayed in order onto the
#   original tree, plus its repo-changing shell commands (two `git rm` of the
#   Autotools build, a chmod, two `sed -i` comment rewordings). That base passed
#   every one of upstream's 4,720 behavioural checks.
#
#   Hand-written additions for this task's "other targets" and option
#   requirements, each ported from configure.ac / Makefile.am:
#     * options: SODIUM_SSP/ASM/PIE renamed SODIUM_ENABLE_*; added
#       SODIUM_ENABLE_RETPOLINE, _BLOCKING_RANDOM, _OPT, SODIUM_WITH_PTHREADS,
#       SODIUM_SONAME_VERSIONS with their configure switches' effects;
#     * the two run-time probes are skipped when cross-compiling (configure
#       records "unknown" and defines neither macro);
#     * fortification only for a host_os of exactly linux-gnu, decided by a
#       compile probe on the C library / ABI macros the way config.guess does;
#     * the pthread mutex test links without the thread flags, as configure's
#       does; PTHREAD_PRIO_INHERIT is probed inside the pthread check;
#     * AC_CHECK_FUNCS probes are link-only tests, as autoconf's are;
#     * Windows: libsodium-26.dll beside libsodium.dll.a, and the
#       libsodium-26.def export list written and installed when the linker
#       supports --output-def.
#
# overlay/ holds every file that is new or changed versus the original tree;
# deleted.txt lists every original path the migration removes.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd /workspace/repo
while IFS= read -r p; do
    [ -n "$p" ] && rm -rf -- "./$p"
done < "$HERE/deleted.txt"
cp -a "$HERE/overlay/." /workspace/repo/
chmod +x test/check-version-consistency.sh
