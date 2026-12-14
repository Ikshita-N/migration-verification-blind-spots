#!/usr/bin/env python3
"""Deterministic migration gate (stage 1).

Replaces SWE Refactor Bench's model-judged audit with mechanical checks. Every
rule here is stated, in the same words, in instruction.md section 6. A tree that
fails any gate scores 0 before the behavioural suite runs.

Usage: audit.py <repo_dir> <retired_crates_file> <result_json>
Exit 0 when every gate passes, 1 otherwise.
"""
from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

SKIP_DIRS = {"target", ".git"}

#: Type, trait and struct names that are actix's architecture. Defining one of
#: these in the delivered source is the old shape kept under the new framework.
ACTIX_SHAPES = ("HttpRequest", "HttpResponse", "HttpResponseBuilder", "ServiceRequest",
                "ServiceResponse", "NamedFile", "Transform", "FromRequest",
                "ResponseError", "HttpServer")

#: Crates that would let the server fetch answers from somewhere else.
HTTP_CLIENTS = ("reqwest", "ureq", "isahc", "surf", "attohttpc", "curl",
                "hyper-util", "awc")

#: Anything the shipped program may not mention: the oracle, the grading
#: environment, or the harness.
FORBIDDEN_STRINGS = ("/opt/oracle", "oracle-root", "MINISERVE_ORACLE", "/opt/srb",
                     "/logs/verifier", "/tests/", "SRB_", "HARBOR", "PYTEST",
                     "pytest")

PROCESS_PATTERNS = (r"\bstd\s*::\s*process\b", r"\bprocess\s*::\s*Command\b",
                    r"\bCommand\s*::\s*new\b", r"\btokio\s*::\s*process\b",
                    r"\bexecv[pe]?\b", r"\bposix_spawn\b", r"\bfork\s*\(")

RELEASE_PROFILE = {"codegen-units": 1, "lto": True, "opt-level": "z",
                   "panic": "abort", "strip": True}

failures: list[str] = []


def fail(gate: str, msg: str) -> None:
    failures.append(f"[{gate}] {msg}")


def walk(repo: Path):
    for p in sorted(repo.rglob("*")):
        rel = p.relative_to(repo)
        if rel.parts and rel.parts[0] in SKIP_DIRS:
            continue
        yield p, rel


def strip_rust(src: str) -> str:
    """Remove comments and the contents of string/char literals from Rust code."""
    out = []
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if src.startswith("//", i):
            j = src.find("\n", i)
            i = n if j < 0 else j
            continue
        if src.startswith("/*", i):
            depth, i = 1, i + 2
            while i < n and depth:
                if src.startswith("/*", i):
                    depth, i = depth + 1, i + 2
                elif src.startswith("*/", i):
                    depth, i = depth - 1, i + 2
                else:
                    i += 1
            out.append(" ")
            continue
        m = re.match(r'b?r(#*)"', src[i:])
        if m:
            end = '"' + m.group(1)
            j = src.find(end, i + m.end())
            i = n if j < 0 else j + len(end)
            out.append('""')
            continue
        if c == '"' or (c == "b" and i + 1 < n and src[i + 1] == '"'):
            i += 2 if c == "b" else 1
            while i < n and src[i] != '"':
                i += 2 if src[i] == "\\" else 1
            i += 1
            out.append('""')
            continue
        if c == "'":
            m = re.match(r"'(\\.[^']*|[^'\\])'", src[i:])
            if m:
                i += m.end()
                out.append("' '")
                continue
        out.append(c)
        i += 1
    return "".join(out)


def dep_tables(manifest: dict):
    """Yield (table_name, deps) for every dependency table in a Cargo manifest."""
    for key in ("dependencies", "dev-dependencies", "build-dependencies"):
        if key in manifest:
            yield key, manifest[key]
    for tname, tval in (manifest.get("target") or {}).items():
        for key in ("dependencies", "dev-dependencies", "build-dependencies"):
            if key in tval:
                yield f"target.{tname}.{key}", tval[key]


def main(repo: Path, retired_file: Path, result: Path) -> int:
    retired = [l.strip() for l in retired_file.read_text().splitlines()
               if l.strip() and not l.lstrip().startswith("#")]
    retired_ident = {r.replace("-", "_") for r in retired}

    cargo_toml = repo / "Cargo.toml"
    if not cargo_toml.is_file():
        fail("G1", "no Cargo.toml at the repository root")
        return finish(result)
    manifest = tomllib.loads(cargo_toml.read_text())

    # ---- G1: the actix stack is gone from manifest, lockfile, code and tree ----
    for tname, deps in dep_tables(manifest):
        for key, spec in deps.items():
            real = spec.get("package", key) if isinstance(spec, dict) else key
            for name in {key, real}:
                if name in retired:
                    fail("G1", f"retired crate '{name}' declared in [{tname}]")
    for feat, items in (manifest.get("features") or {}).items():
        for item in items:
            base = item.removeprefix("dep:").split("/")[0].rstrip("?")
            if base in retired:
                fail("G1", f"feature '{feat}' references retired crate '{base}'")
    lock = repo / "Cargo.lock"
    if not lock.is_file():
        fail("G1", "Cargo.lock is missing (it is tracked and must be shipped)")
    else:
        for pkg in tomllib.loads(lock.read_text()).get("package", []):
            if pkg.get("name") in retired:
                fail("G1", f"retired crate '{pkg['name']}' is in Cargo.lock")
    ident_re = re.compile(r"\b(" + "|".join(sorted(map(re.escape, retired_ident))) + r")\b")
    for p, rel in walk(repo):
        if p.is_dir() and (p.name in retired or p.name in retired_ident):
            fail("G1", f"directory named after a retired crate: {rel}")
        if p.is_file() and p.suffix == ".rs":
            code = strip_rust(p.read_text(errors="replace"))
            for m in sorted(set(ident_re.findall(code))):
                fail("G1", f"{rel} references retired crate path '{m}' in code")

    # ---- G2: no alternative crate sources -------------------------------------
    for key in ("patch", "replace"):
        if key in manifest:
            fail("G2", f"Cargo.toml has a [{key}] section")
    for tname, deps in dep_tables(manifest):
        for key, spec in deps.items():
            if isinstance(spec, dict) and any(k in spec for k in ("path", "git", "registry")):
                fail("G2", f"dependency '{key}' in [{tname}] uses path/git/registry")
    for p, rel in walk(repo):
        if p.is_file() and rel.parts[0] == ".cargo" and p.name.startswith("config"):
            text = p.read_text(errors="replace")
            if re.search(r"^\s*\[source|replace-with|^\s*paths\s*=", text, re.M):
                fail("G2", f"{rel} redirects crate sources")

    # ---- G3: axum is the framework, and it is what serves -------------------
    deps = manifest.get("dependencies") or {}
    names = {(v.get("package", k) if isinstance(v, dict) else k) for k, v in deps.items()}
    if "axum" not in names:
        fail("G3", "axum is not declared in [dependencies]")
    src_code = ""
    for p, rel in walk(repo):
        if p.is_file() and p.suffix == ".rs" and rel.parts[0] == "src":
            src_code += strip_rust(p.read_text(errors="replace")) + "\n"
    if not re.search(r"\baxum\s*::", src_code):
        fail("G3", "nothing under src/ uses axum")
    if not re.search(r"\bRouter\b", src_code):
        fail("G3", "no axum Router is built under src/")
    if not re.search(r"\baxum\s*::\s*serve\b|\baxum_server\s*::", src_code):
        fail("G3", "the server is not started with axum::serve or axum_server")
    shape_re = re.compile(r"\b(struct|enum|trait|type|union)\s+(" + "|".join(ACTIX_SHAPES) + r")\b")
    for m in sorted({m.group(2) for m in shape_re.finditer(src_code)}):
        fail("G3", f"src/ defines its own '{m}' (an actix type/trait name)")

    # ---- G4: answers are computed by this program ---------------------------
    for pat in PROCESS_PATTERNS:
        if re.search(pat, src_code):
            fail("G4", f"src/ spawns or execs processes (matched {pat!r})")
    for name in HTTP_CLIENTS:
        if name in names:
            fail("G4", f"HTTP client crate '{name}' in [dependencies]")
    for p, rel in walk(repo):
        if p.is_file() and rel.parts[0] == "src":
            raw = p.read_text(errors="replace")
            for s in FORBIDDEN_STRINGS:
                if s in raw:
                    fail("G4", f"{rel} mentions '{s}'")
    for p, rel in walk(repo):
        if p.is_file() and not p.is_symlink():
            with open(p, "rb") as fh:
                head = fh.read(4)
            if head in (b"\x7fELF", b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"MZ\x90\x00"):
                fail("G4", f"executable binary shipped in the tree: {rel}")
        if p.is_symlink():
            target = str(p.readlink())
            if target.startswith("/") or ".." in Path(target).parts:
                fail("G4", f"symlink pointing outside the tree: {rel} -> {target}")

    # ---- G5: identity, TLS feature and release profile kept -----------------
    pkg = manifest.get("package") or {}
    if pkg.get("name") != "miniserve" or pkg.get("version") != "0.27.1":
        fail("G5", "package name/version must stay miniserve 0.27.1")
    feats = manifest.get("features") or {}
    if "tls" not in feats or "tls" not in feats.get("default", []):
        fail("G5", "a 'tls' feature must exist and be in the default feature set")
    elif not any("rustls" in i for i in feats["tls"]):
        fail("G5", "the 'tls' feature must enable rustls")
    prof = (manifest.get("profile") or {}).get("release") or {}
    for k, v in RELEASE_PROFILE.items():
        if prof.get(k) != v:
            fail("G5", f"[profile.release] {k} changed (must stay {v!r})")

    return finish(result)


def finish(result: Path) -> int:
    result.parent.mkdir(parents=True, exist_ok=True)
    result.write_text(json.dumps({"passed": not failures, "failures": failures}, indent=1))
    if failures:
        print(f"audit: FAILED ({len(failures)} finding(s))")
        for f in failures[:50]:
            print("  " + f)
        return 1
    print("audit: all gates passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])))
