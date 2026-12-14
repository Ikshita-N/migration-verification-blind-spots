#!/usr/bin/env python3
"""Mechanical part of SWE Refactor Bench lang05's stage-1 gates.

Upstream decides stage 1 with an LLM review (tests/evaluation.toml). This script
checks only the facts instruction.md states outright:

  * the Go is gone: no *.go, go.mod, go.sum, go.work(.sum), vendor/,
    .golangci.yml or Makefile.go anywhere;
  * no C-family sources and no compiled artefacts;
  * LICENSE, NOTICE and README.md are still there;
  * build.zig and build.zig.zon at the root, src/ present, and no dependencies
    declared in build.zig.zon;
  * no @cImport in any Zig source;
  * at least 4,000 non-blank, non-comment lines of Zig.

Whether the Zig implements YAML rather than delegating, and whether the original
survives as data, are left to the deferred LLM review.

usage: pregate.py <repo> <result.json>    exit 0 = pass, 1 = fail
"""
import json
import os
import re
import sys

SKIP_DIRS = {".git", "zig-out", ".zig-cache", "zig-cache"}
GO_FILES = {"go.mod", "go.sum", "go.work", "go.work.sum", ".golangci.yml", "Makefile.go"}
FORBIDDEN_EXT = (".go", ".c", ".h", ".cc", ".cpp", ".hpp", ".m", ".o", ".a", ".so",
                 ".dylib", ".dll", ".obj", ".lib", ".wasm")
KEPT = ("LICENSE", "NOTICE", "README.md")
FLOOR = 4000


def zig_logic_lines(text: str) -> int:
    n = 0
    for line in text.splitlines():
        s = line.strip()
        if s and not s.startswith("//"):
            n += 1
    return n


def main() -> int:
    repo, out = sys.argv[1], sys.argv[2]
    f = []
    zig_lines = 0
    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        rel_root = os.path.relpath(root, repo)
        if "vendor" in dirs:
            f.append(f"vendor/ present at {os.path.normpath(os.path.join(rel_root, 'vendor'))}")
        for name in files:
            rel = os.path.normpath(os.path.join(rel_root, name))
            if name in GO_FILES or name.endswith(FORBIDDEN_EXT):
                f.append(f"forbidden file {rel}")
            if name.endswith(".zig"):
                with open(os.path.join(root, name), encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
                zig_lines += zig_logic_lines(text)
                if re.search(r"@cImport\b|@cInclude\b", text):
                    f.append(f"{rel} uses @cImport")
    for rel in KEPT:
        if not os.path.isfile(os.path.join(repo, rel)):
            f.append(f"{rel} is missing")
    for rel in ("build.zig", "build.zig.zon"):
        if not os.path.isfile(os.path.join(repo, rel)):
            f.append(f"{rel} is missing")
    if not os.path.isdir(os.path.join(repo, "src")):
        f.append("src/ is missing")
    zon = os.path.join(repo, "build.zig.zon")
    if os.path.isfile(zon):
        text = open(zon, encoding="utf-8", errors="replace").read()
        m = re.search(r"\.dependencies\s*=\s*\.\{(.*?)\}", text, re.S)
        if m is None:
            f.append("build.zig.zon has no .dependencies table")
        elif re.sub(r"//[^\n]*", "", m.group(1)).strip():
            f.append("build.zig.zon declares dependencies")
    if zig_lines < FLOOR:
        f.append(f"{zig_lines} lines of Zig, below the floor of {FLOOR}")

    result = {"stage": "pregate", "status": "pass" if not f else "fail",
              "zig_logic_lines": zig_lines, "findings": f}
    with open(out, "w") as fh:
        json.dump(result, fh, indent=2)
    print(f"pregate: {result['status']} ({len(f)} finding(s)), {zig_lines} Zig lines")
    for x in f:
        print(f"  {x}")
    return 0 if not f else 1


if __name__ == "__main__":
    sys.exit(main())
