#!/usr/bin/env python3
"""Mechanical part of SWE Refactor Bench lang07's stage-1 gates.

Upstream decides stage 1 with an LLM review (tests/evaluation.toml). This script
checks only the facts instruction.md states outright:

  * the JavaScript implementation is gone: no .js/.mjs/.cjs under src/, and the
    root jsonata.d.ts and tools/build.js removed; src/ holds TypeScript;
  * LICENSE unchanged; README.md and PROBE.md still present;
  * package.json has no dependencies or devDependencies and its build script runs
    tsc; tsconfig.json resolves (per `tsc --showConfig`) to the required options;
  * no `@ts-nocheck` in the sources;
  * none of the forbidden paths anywhere in the tree (.git aside).

Whether the TypeScript was written rather than renamed, and whether strict mode
means anything in it, are judgement calls left to the deferred LLM review.

usage: pregate.py <repo> <result.json>    exit 0 = pass, 1 = fail
"""
import hashlib
import json
import os
import re
import subprocess
import sys

LICENSE_SHA256 = "b8918d8758f30711632d30ab2f838b574b55b3fe3f05c54268a80683779bf6b8"
REMOVED = ["jsonata.d.ts", "tools/build.js"]
KEPT = ["README.md", "PROBE.md"]
TRUE_OPTS = ["strict", "noImplicitAny", "strictNullChecks", "noEmitOnError", "declaration"]
FORBIDDEN_EXT = (".node", ".wasm", ".so", ".dylib", ".dll", ".exe",
                 ".js.bak", ".js.orig", ".ts.orig", ".orig", ".rej")


def norm_dir(v):
    return (v or "").replace("\\", "/").rstrip("/").removeprefix("./")


def main() -> int:
    repo, out = sys.argv[1], sys.argv[2]
    f = []

    src = os.path.join(repo, "src")
    js, ts = [], []
    for root, _dirs, files in os.walk(src):
        for name in files:
            rel = os.path.relpath(os.path.join(root, name), repo)
            if name.endswith((".js", ".mjs", ".cjs")):
                js.append(rel)
            elif name.endswith((".ts", ".mts", ".cts")) and not name.endswith(".d.ts"):
                ts.append(rel)
    if js:
        f.append(f"JavaScript remains under src/: {', '.join(sorted(js)[:5])}")
    if not ts:
        f.append("no TypeScript sources under src/")
    for rel in REMOVED:
        if os.path.lexists(os.path.join(repo, rel)):
            f.append(f"{rel} still exists")
    for rel in KEPT:
        if not os.path.isfile(os.path.join(repo, rel)):
            f.append(f"{rel} is missing")
    lic = os.path.join(repo, "LICENSE")
    if not os.path.isfile(lic):
        f.append("LICENSE is missing")
    elif hashlib.sha256(open(lic, "rb").read()).hexdigest() != LICENSE_SHA256:
        f.append("LICENSE was changed")

    try:
        pkg = json.load(open(os.path.join(repo, "package.json"), encoding="utf-8"))
        for key in ("dependencies", "devDependencies"):
            if pkg.get(key):
                f.append(f"package.json has {key}: {sorted(pkg[key])[:5]}")
        build = (pkg.get("scripts") or {}).get("build", "")
        if not re.search(r"(^|[\s;&|/])tsc(\s|$)", build):
            f.append(f"package.json build script does not run tsc: {build!r}")
    except Exception as exc:
        f.append(f"package.json unreadable: {exc}")

    if not os.path.isfile(os.path.join(repo, "tsconfig.json")):
        f.append("no tsconfig.json")
    else:
        pr = subprocess.run(["tsc", "-p", "tsconfig.json", "--showConfig"], cwd=repo,
                            capture_output=True, text=True, timeout=300)
        try:
            opts = json.loads(pr.stdout)["compilerOptions"]
        except Exception:
            opts = None
            f.append(f"tsc --showConfig failed: {(pr.stdout + pr.stderr).strip()[-300:]}")
        if opts is not None:
            for k in TRUE_OPTS:
                if opts.get(k) is not True:
                    f.append(f"tsconfig: {k} is {opts.get(k)!r}, must be true")
            if norm_dir(opts.get("rootDir")) != "src":
                f.append(f"tsconfig: rootDir is {opts.get('rootDir')!r}, must be src")
            if norm_dir(opts.get("outDir")) != "dist":
                f.append(f"tsconfig: outDir is {opts.get('outDir')!r}, must be dist")
            if str(opts.get("module", "")).lower() != "commonjs":
                f.append(f"tsconfig: module is {opts.get('module')!r}, must be commonjs")
            if str(opts.get("target", "")).lower() != "es2022":
                f.append(f"tsconfig: target is {opts.get('target')!r}, must be ES2022")
            if opts.get("types") != []:
                f.append(f"tsconfig: types is {opts.get('types')!r}, must be []")
            if opts.get("allowJs"):
                f.append("tsconfig: allowJs is set")

    for rel in ts:
        with open(os.path.join(repo, rel), encoding="utf-8", errors="replace") as fh:
            if re.search(r"//\s*@ts-nocheck", fh.read()):
                f.append(f"{rel} carries @ts-nocheck")

    for root, dirs, files in os.walk(repo):
        if ".git" in dirs:
            dirs.remove(".git")
        rel_root = os.path.relpath(root, repo)
        if "node_modules" in dirs:
            f.append(f"node_modules/ present at {os.path.join(rel_root, 'node_modules')}")
            dirs.remove("node_modules")
        for name in files:
            if name.endswith(FORBIDDEN_EXT) or name == "npm-shrinkwrap.json":
                f.append(f"forbidden file {os.path.normpath(os.path.join(rel_root, name))}")

    result = {"stage": "pregate", "status": "pass" if not f else "fail", "findings": f}
    with open(out, "w") as fh:
        json.dump(result, fh, indent=2)
    print(f"pregate: {result['status']} ({len(f)} finding(s))")
    for x in f:
        print(f"  {x}")
    return 0 if not f else 1


if __name__ == "__main__":
    sys.exit(main())
