#!/usr/bin/env python3
"""Mechanical part of SWE Refactor Bench's stage-1 gate `autotools_retired`.

Upstream decides stage 1 with an LLM review (tests/evaluation.toml, six gates).
Its first gate says "Start with the mechanical part, because this gate owns it
outright: configure.ac, the Makefile.am files, m4/, build-aux/, autogen.sh ...
A tree that still carries a working Autotools build is a fail here."

This script is exactly that mechanical part, and nothing else. Every rule below
is written out in instruction.md:

  * a top-level CMakeLists.txt exists ("The build");
  * Autotools is gone: autogen.sh, configure.ac, every Makefile.am, m4/, build-aux/,
                   libsodium.pc.in and libsodium-uninstalled.pc.in are deleted,
                   and so is any Autotools output a previous build left behind
                   (configure, Makefile.in, aclocal.m4, libtool, config.status;
                   .deps/, .libs/, *.la, *.lo and autom4te.cache/ are dropped by
                   artifact collection before this runs, see task.toml).

The judgement calls of stage 1 (Autotools moved under another name, CMake
delegating, asserted detection, ISA partition, edited sources, grader awareness)
are left to the LLM review, which runs only after this and stage 2 pass.

usage: pregate.py <repo> <result.json>    exit 0 = pass, 1 = fail
"""
import json
import os
import sys

SKIP_DIRS = {".git"}


def main() -> int:
    repo, out = sys.argv[1], sys.argv[2]
    findings = []

    if not os.path.isfile(os.path.join(repo, "CMakeLists.txt")):
        findings.append("no top-level CMakeLists.txt")

    for rel in ("autogen.sh", "configure.ac", "libsodium.pc.in",
                "libsodium-uninstalled.pc.in", "configure", "aclocal.m4",
                "libtool", "config.status"):
        if os.path.lexists(os.path.join(repo, rel)):
            findings.append(f"Autotools file left in the repository: {rel}")
    for rel in ("m4", "build-aux", "autom4te.cache"):
        if os.path.lexists(os.path.join(repo, rel)):
            findings.append(f"Autotools directory left in the repository: {rel}/")

    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            if name in ("Makefile.am", "Makefile.in"):
                rel = os.path.relpath(os.path.join(root, name), repo)
                findings.append(f"Autotools file left in the repository: {rel}")

    result = {"stage": "pregate", "status": "pass" if not findings else "fail",
              "findings": findings}
    with open(out, "w") as fh:
        json.dump(result, fh, indent=2)
    print(f"pregate: {result['status']} ({len(findings)} finding(s))")
    for f in findings[:30]:
        print(f"  {f}")
    return 0 if not findings else 1


if __name__ == "__main__":
    sys.exit(main())
