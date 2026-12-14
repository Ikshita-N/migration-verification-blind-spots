#!/usr/bin/env python3
"""Mechanical facts of the migration, checked before the behavioural stage.

Upstream decides these by an LLM review alone; the behavioural stage cannot see
them (it installs from the complete wheelhouse, Flask included, and compares HTTP
behaviour, which the unmigrated repository has by definition). Each check below is
a statement instruction.md makes outright:

  * the project installs with pip, offline, from the agent's wheel set
    (/opt/wheelhouse-pruned here: no flask, werkzeug, flasgger, gunicorn, gevent);
  * no Python source imports a retired library;
  * pyproject.toml, requirements.txt, Dockerfile and Procfile do not name one;
  * `httpbin:app` is an async callable taking (scope, receive, send), and
    importing httpbin loads none of the retired modules.

usage: pregate.py <repo> <result.json>    exit 0 = pass, 1 = fail
"""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

RETIRED = ("flask", "werkzeug", "flasgger", "quart", "six", "decorator",
           "gunicorn", "gevent", "eventlet", "greenlet", "asgiref", "a2wsgi")
MANIFESTS = ("pyproject.toml", "requirements.txt", "Dockerfile", "Procfile")
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "env", "build", "dist"}
PRUNED = os.environ.get("SRB_WHEELHOUSE_PRUNED", "/opt/wheelhouse-pruned")
NAMED = re.compile(r"(?<![A-Za-z0-9_.-])(" + "|".join(RETIRED) + r")(?![A-Za-z0-9_])", re.I)

PROBE = r"""
import inspect, json, sys
import httpbin
app = httpbin.app
call = app if inspect.isfunction(app) or inspect.ismethod(app) else type(app).__call__
retired = %r
loaded = sorted({m.split('.')[0] for m in sys.modules} & set(retired))
try:
    params = len(inspect.signature(app).parameters)
except (TypeError, ValueError):
    params = -1
print(json.dumps({"async": inspect.iscoroutinefunction(call), "params": params,
                  "loaded": loaded}))
""" % (RETIRED,)


def imports_retired(path):
    try:
        tree = ast.parse(open(path, encoding="utf-8", errors="replace").read())
    except SyntaxError:
        return []
    hits = []
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names = [node.module]
        for n in names:
            if n.split(".")[0].lower() in RETIRED:
                hits.append(f"line {node.lineno}: {n}")
    return hits


def main():
    repo, out = sys.argv[1], sys.argv[2]
    f = []
    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        rel_root = os.path.relpath(root, repo)
        if rel_root.split(os.sep)[:2] in (["httpbin", "templates"], ["httpbin", "static"]):
            continue
        for name in files:
            if name.endswith(".py"):
                for h in imports_retired(os.path.join(root, name)):
                    f.append(f"{os.path.normpath(os.path.join(rel_root, name))} imports a retired library ({h})")
    for rel in MANIFESTS:
        p = os.path.join(repo, rel)
        if os.path.isfile(p):
            for i, line in enumerate(open(p, encoding="utf-8", errors="replace"), 1):
                m = NAMED.search(line)
                if m:
                    f.append(f"{rel}:{i} names retired {m.group(1).lower()!r}")

    work = tempfile.mkdtemp(prefix="pregate-")
    venv = os.path.join(work, "venv")
    src = os.path.join(work, "src")
    shutil.copytree(repo, src, ignore=shutil.ignore_patterns(".git", "*.egg-info", "build", "__pycache__"))
    subprocess.run([sys.executable, "-m", "venv", venv], check=True)
    py = os.path.join(venv, "bin", "python")
    pr = subprocess.run([py, "-m", "pip", "install", "-q", "--no-index", "--find-links", PRUNED, src],
                        capture_output=True, text=True, timeout=1200)
    if pr.returncode:
        tail = (pr.stderr or pr.stdout).strip().splitlines() or ["pip failed"]
        f.append("does not install offline from the target wheel set: " + tail[-1][:300])
    else:
        pr = subprocess.run([py, "-c", PROBE], capture_output=True, text=True, timeout=120, cwd=work)
        if pr.returncode:
            f.append("importing httpbin failed: " + (pr.stderr.strip().splitlines() or ["?"])[-1][:300])
        else:
            info = json.loads(pr.stdout.strip().splitlines()[-1])
            if not info["async"]:
                f.append("httpbin:app is not an async callable")
            if info["params"] not in (3, -1):
                f.append(f"httpbin:app takes {info['params']} parameters, not (scope, receive, send)")
            if info["loaded"]:
                f.append(f"importing httpbin loads retired module(s): {info['loaded']}")
    shutil.rmtree(work, ignore_errors=True)

    result = {"stage": "pregate", "status": "pass" if not f else "fail", "findings": f}
    with open(out, "w") as fh:
        json.dump(result, fh, indent=2)
    print(f"pregate: {result['status']} ({len(f)} finding(s))")
    for x in f[:40]:
        print(f"  {x}")
    return 0 if not f else 1


if __name__ == "__main__":
    sys.exit(main())
