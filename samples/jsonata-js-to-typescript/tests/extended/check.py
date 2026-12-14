#!/usr/bin/env python3
"""The extended checks: the exact syntax-tree type, and the ES module and browser builds.

usage: check.py <repo> <assets dir> <work dir> <result.json>    exit 0 = all pass

Builds a copy of the submission with `npm run build`, installs it as
node_modules/jsonata of a consumer directory, and then:

  types   every tree State A's ast() returns (trees.ts) type-checks as
          jsonata.ExprNode; every deliberately wrong tree (negatives.ts) is rejected
          on its own line; narrowing on `type` reaches each node type's properties
          and the node types are exactly those of the trees; an un-narrowed
          property access is rejected; an ES module and a nodenext CommonJS
          consumer compile, and misuse through the ES import is rejected.
  esm     `import jsonata from 'jsonata'` gives the callable and loads only ES
          modules from the package.
  browser dist/jsonata.browser.js, run as a classic script with a browser's
          globals and no module system, defines `jsonata` and no other global.
  same    10,000-odd evaluate() calls give identical results through require(),
          import and the browser script.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIAG = re.compile(r"^(?P<file>[^(\n]+)\((?P<line>\d+),(?P<col>\d+)\):\s+error\s+TS(?P<code>\d+):\s*(?P<text>.*)$")
MARK = "@expect-error"

checks = []


def add(cid, ok, detail=""):
    checks.append({"id": cid, "verdict": "pass" if ok else "fail", "detail": detail[:2000]})


def run(argv, cwd, timeout, env=None):
    try:
        p = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as exc:
        return -1, exc.stdout or "", f"timed out after {timeout}s"


def diagnostics(out):
    found = []
    for line in out.splitlines():
        m = DIAG.match(line.strip())
        if m:
            found.append((os.path.basename(m.group("file")), int(m.group("line")), m.group("code"), m.group("text")))
    return found


def marked_line(path):
    lines = path.read_text().splitlines()
    return [i + 2 for i, l in enumerate(lines) if MARK in l][0]


def main():
    repo, assets, work, out = (Path(a) for a in sys.argv[1:5])
    if work.exists():
        shutil.rmtree(work)
    built = work / "jsonata"
    shutil.copytree(repo, built, ignore=shutil.ignore_patterns("dist", "node_modules", ".git"))
    env = dict(os.environ, npm_config_offline="true", npm_config_update_notifier="false")
    code, so, se = run(["npm", "run", "build"], built, 2400, env)
    if code != 0:
        add("build", False, f"npm run build exited {code}\n{(so + se)[-1500:]}")
        return finish(out)
    add("build", True)

    consumer = work / "consumer"
    (consumer / "node_modules").mkdir(parents=True)
    os.symlink(built, consumer / "node_modules" / "jsonata")
    (consumer / "package.json").write_text('{"name": "consumer", "private": true}\n')
    for name in ("trees.ts", "negatives.ts"):
        shutil.copy2(assets / name, consumer / name)
    for f in (HERE / "consumers").iterdir():
        shutil.copy2(f, consumer / f.name)

    # -- the syntax-tree type, through the CommonJS declarations ---------------------
    base = {"strict": True, "noEmit": True, "target": "ES2022", "lib": ["ES2022"],
            "types": [], "skipLibCheck": False}
    (consumer / "tsconfig.json").write_text(json.dumps({
        "compilerOptions": dict(base, module="commonjs", moduleResolution="node10"),
        "files": ["trees.ts", "negatives.ts", "narrowing.ts", "unnarrowed.ts"]}))
    code, so, se = run(["tsc", "-p", "tsconfig.json", "--pretty", "false"], consumer, 1800)
    d = diagnostics(so + se)
    if code == -1:
        add("types/compile", False, se)
        return finish(out)
    by = {}
    for f, ln, c, t in d:
        by.setdefault(f, {}).setdefault(ln, []).append(f"TS{c}: {t}")

    trees = json.loads((assets / "trees.json").read_text())
    bad = [t for t in trees if t["line"] in by.get("trees.ts", {})]
    for t in bad[:25]:
        add(f"types/tree {t['expr'][:80]!r}", False, "; ".join(by["trees.ts"][t["line"]])[:600])
    add("types/trees", not bad, f"{len(trees) - len(bad)}/{len(trees)} trees type-check as ExprNode")

    for n in json.loads((assets / "negatives.json").read_text()):
        rejected = n["line"] in by.get("negatives.ts", {})
        base_ok = n["base_line"] not in by.get("trees.ts", {})
        add(f"types/rejects {n['note']}", rejected and base_ok,
            ("" if base_ok else "the unchanged tree it came from is itself rejected; ")
            + ("" if rejected else "accepted as an ExprNode"))

    narrow = by.get("narrowing.ts", {})
    add("types/narrowing", not narrow, "; ".join(x for v in narrow.values() for x in v)[:1500])
    want = marked_line(consumer / "unnarrowed.ts")
    got = by.get("unnarrowed.ts", {})
    add("types/unnarrowed-access-rejected", want in got and len(got) == 1,
        f"expected an error on line {want}, got {got}")

    # -- the ES module and nodenext CommonJS declarations ---------------------------
    (consumer / "tsconfig.json").write_text(json.dumps({
        "compilerOptions": dict(base, module="nodenext", moduleResolution="nodenext"),
        "files": ["esm-use.mts", "esm-misuse.mts", "cjs-use.cts"]}))
    code, so, se = run(["tsc", "-p", "tsconfig.json", "--pretty", "false"], consumer, 600)
    by = {}
    for f, ln, c, t in diagnostics(so + se):
        by.setdefault(f, {}).setdefault(ln, []).append(f"TS{c}: {t}")
    add("types/esm-consumer", "esm-use.mts" not in by, json.dumps(by.get("esm-use.mts", {}))[:800])
    want = marked_line(consumer / "esm-misuse.mts")
    got = by.get("esm-misuse.mts", {})
    add("types/esm-misuse-rejected", want in got and len(got) == 1, f"expected an error on line {want}, got {got}")
    add("types/cjs-nodenext-consumer", "cjs-use.cts" not in by, json.dumps(by.get("cjs-use.cts", {}))[:800])

    # -- the ES module build ----------------------------------------------------------
    shutil.copy2(HERE / "esm-native.mjs", consumer / "esm-native.mjs")
    code, so, se = run(["node", "esm-native.mjs"], consumer, 300)
    try:
        info = json.loads(so.strip().splitlines()[-1])
    except (ValueError, IndexError):
        info = None
    if not info:
        add("esm/import", False, (so + se)[-1500:])
    else:
        add("esm/import", info["default_type"] == "function" and info["value"] == "6-X",
            json.dumps({k: info[k] for k in ("default_type", "value", "error")}))
        cjs = [f for f, fmt in info["loaded"] if fmt != "module"]
        add("esm/native", bool(info["loaded"]) and not cjs,
            f"{len(info['loaded'])} file(s) loaded; not ES modules: {cjs[:10]}")

    # -- the browser script ---------------------------------------------------------------
    browser = built / "dist" / "jsonata.browser.js"
    if not browser.is_file():
        add("browser/script", False, "dist/jsonata.browser.js is missing")
    else:
        probe = (
            "const vm=require('vm'),fs=require('fs');"
            "const s={console,setTimeout,clearTimeout,setInterval,clearInterval,queueMicrotask,"
            "btoa,atob,TextEncoder,TextDecoder};s.window=s;s.self=s;vm.createContext(s);"
            "const before=new Set(Object.getOwnPropertyNames(vm.runInContext('globalThis',s)));"
            "vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),s,{filename:'jsonata.browser.js'});"
            "const added=Object.getOwnPropertyNames(vm.runInContext('globalThis',s)).filter(k=>!before.has(k));"
            "Promise.resolve(typeof s.jsonata==='function'?s.jsonata('$join([\"a\",\"b\"],\"-\")').evaluate({}):null)"
            ".then(v=>console.log(JSON.stringify({added,type:typeof s.jsonata,value:v})),"
            "e=>console.log(JSON.stringify({added,type:typeof s.jsonata,error:String(e)})));"
        )
        code, so, se = run(["node", "-e", probe, str(browser)], consumer, 300)
        try:
            info = json.loads(so.strip().splitlines()[-1])
        except (ValueError, IndexError):
            info = None
        add("browser/script", bool(info) and info.get("type") == "function" and info.get("value") == "a-b",
            (so + se)[-1500:])
        add("browser/one-global", bool(info) and info.get("added") == ["jsonata"],
            f"globals added: {info and info.get('added')}")

    # -- the same answers from all three ------------------------------------------------
    if browser.is_file():
        code, so, se = run(["node", str(HERE / "equivalence.js"), str(assets / "cases.json"),
                            str(consumer), str(browser)], consumer, 3600)
        try:
            info = json.loads(so.strip().splitlines()[-1])
        except (ValueError, IndexError):
            info = {"fatal": (so + se)[-1500:]}
        if "fatal" in info:
            add("same/results", False, info["fatal"])
        else:
            add("same/results", info["differing"] == 0,
                f"{info['cases'] - info['differing']}/{info['cases']} evaluate() calls agree; "
                + json.dumps(info["examples"])[:1500])
    return finish(out)


def finish(out):
    failed = [c for c in checks if c["verdict"] != "pass"]
    result = {"stage": "extended", "status": "pass" if not failed else "fail",
              "passed": len(checks) - len(failed), "total": len(checks), "checks": checks}
    out.write_text(json.dumps(result, indent=1))
    print(f"extended: {result['status']} ({result['passed']}/{result['total']} checks)")
    for c in failed[:30]:
        print(f"  FAIL {c['id']}: {c['detail'][:300]}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
