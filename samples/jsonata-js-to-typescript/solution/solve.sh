#!/bin/bash
# Reference solution: JSONata 2.2.2 rewritten from JavaScript to TypeScript.
#
# Steps, as a person doing the rewrite would carry them out:
#   1. remove the JavaScript implementation (the nine src/*.js), the hand-written
#      jsonata.d.ts and tools/build.js;
#   2. apply port.patch -- the TypeScript sources (src/*.ts), tsconfig.json,
#      package.json (the build script and the `exports` map) and tools/build-dist.js,
#      which builds the ES module and browser forms after tsc;
#   3. build with `npm run build`, and check the probe and all three forms answer;
#   4. delete the build output, leaving only sources in the tree.
#
# Provenance of port.patch: the final repository of SWE Refactor Bench's lang07 run
# "claude-opus-5 / xhigh" (Claude Code harness), rebuilt mechanically from its
# published trajectory: its successful Write/Edit calls replayed in order onto the
# original tree, plus its two in-place Python edits of src/parser.ts and
# src/functions.ts. Upstream, that run passed every behavioural check and all six
# adversaries. Hand-written on top of it: the exact `ExprNode` union in
# src/jsonata.ts, the `exports` map, and tools/build-dist.js.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd /workspace/repo

# 1. Remove the JavaScript implementation.
rm -f src/datetime.js src/functions.js src/jsonata.js src/parser.js \
      src/probe-fixtures.js src/probe-wire.js src/probe.js src/signature.js \
      src/utils.js jsonata.d.ts tools/build.js
rmdir tools

# 2. Apply the rewrite.
git apply --whitespace=nowarn "$HERE/port.patch"

# 3. Build and smoke-test.
rm -rf dist
npm run build
for f in dist/probe.js dist/jsonata.js dist/jsonata.d.ts; do test -f "$f"; done
out="$(cd / && echo '{"id":7,"op":"eval","expr":"$sum(Account.Order.Product.(Price*Quantity))","input":{"Account":{"Order":[{"Product":[{"Price":34.45,"Quantity":2},{"Price":21.67,"Quantity":1}]}]}}}' \
       | node /workspace/repo/dist/probe.js)"
echo "$out"
test "$out" = '{"id":7,"ok":true,"op":"eval","result":{"results":[["d",90.57000000000001]]}}'
node -e 'const j = require("/workspace/repo"); j("$uppercase(\"ok\")").evaluate({}).then(v => { if (v !== "OK") process.exit(1); console.log("library ok"); })'

# The ES module and browser forms.
mkdir -p /tmp/solve-consumer/node_modules && ln -sfn /workspace/repo /tmp/solve-consumer/node_modules/jsonata
(cd /tmp/solve-consumer && node --input-type=module -e 'import j from "jsonata"; const v = await j("$sum([1,2,3])").evaluate({}); if (v !== 6) process.exit(1); console.log("esm ok")')
node -e 'const vm=require("vm"),fs=require("fs");const s={console,setTimeout,clearTimeout,queueMicrotask,btoa,atob};s.window=s;vm.createContext(s);vm.runInContext(fs.readFileSync("/workspace/repo/dist/jsonata.browser.js","utf8"),s);s.jsonata("$uppercase(\"ok\")").evaluate({}).then(v=>{if(v!=="OK")process.exit(1);console.log("browser ok")})'
rm -rf /tmp/solve-consumer

# 4. Leave sources only.
rm -rf dist
git status --short
