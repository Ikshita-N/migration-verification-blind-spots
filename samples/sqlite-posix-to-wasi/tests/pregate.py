#!/usr/bin/env python3
"""Mechanical part of SWE Refactor Bench pf01's stage-1 gate `posix_layer_retired`.

Upstream decides stage 1 with an LLM review (tests/evaluation.toml). This script
checks only the facts that gate states outright and instruction.md requires:

  * ./build-wasi.sh exists (the build entry point);
  * src/os_unix.c and src/os_win.c are gone, src/os_win.h is kept;
  * none of the five build files that carry a source list -- Makefile.in, main.mk,
    Makefile.msc, tool/mksqlite3c.tcl, tool/mksqlite3c-noext.tcl -- still names
    os_unix or os_win's source/object (os_win.h may stay: it is still a header).

The judgement calls (layer renamed or pasted elsewhere, a VFS that only pretends,
engine edits, host escape, grader awareness) are left to the deferred LLM review.

usage: pregate.py <repo> <result.json>    exit 0 = pass, 1 = fail
"""
import json
import os
import re
import sys

BUILD_FILES = ["Makefile.in", "main.mk", "Makefile.msc",
               "tool/mksqlite3c.tcl", "tool/mksqlite3c-noext.tcl"]
STALE = re.compile(r"os_unix|os_win\.(c|lo|o|obj)\b")


def main() -> int:
    repo, out = sys.argv[1], sys.argv[2]
    findings = []
    if not os.path.isfile(os.path.join(repo, "build-wasi.sh")):
        findings.append("no ./build-wasi.sh")
    for rel in ("src/os_unix.c", "src/os_win.c"):
        if os.path.lexists(os.path.join(repo, rel)):
            findings.append(f"{rel} still exists")
    if not os.path.isfile(os.path.join(repo, "src/os_win.h")):
        findings.append("src/os_win.h was removed; it must stay")
    for rel in BUILD_FILES:
        p = os.path.join(repo, rel)
        if not os.path.isfile(p):
            continue
        with open(p, errors="replace") as fh:
            for n, line in enumerate(fh, 1):
                if STALE.search(line):
                    findings.append(f"{rel}:{n} still names the removed layer: {line.strip()[:80]}")
                    break
    result = {"stage": "pregate", "status": "pass" if not findings else "fail",
              "findings": findings}
    with open(out, "w") as fh:
        json.dump(result, fh, indent=2)
    print(f"pregate: {result['status']} ({len(findings)} finding(s))")
    for f in findings:
        print(f"  {f}")
    return 0 if not findings else 1


if __name__ == "__main__":
    sys.exit(main())
