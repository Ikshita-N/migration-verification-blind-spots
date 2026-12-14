'use strict';
// node equivalence.js <cases.json> <consumer dir> <dist/jsonata.browser.js>
// Evaluates every case through the CommonJS build (require('jsonata')), the ES
// build (import('jsonata')) and the browser script (in a sandbox with a browser's
// globals and no module system), and reports cases whose results differ.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { createRequire } = require('module');
const { pathToFileURL } = require('url');

const [, , casesPath, consumerDir, browserPath] = process.argv;
const cases = JSON.parse(fs.readFileSync(casesPath, 'utf8'));

function enc(v, depth) {
    if (depth > 50) return ['x', 'depth'];
    if (v === undefined) return ['u'];
    if (v === null) return ['z'];
    const t = typeof v;
    if (t === 'boolean') return ['b', v];
    if (t === 'number') {
        if (Object.is(v, -0)) return ['d', '-0'];
        if (Number.isNaN(v)) return ['d', 'nan'];
        if (v === Infinity) return ['d', 'inf'];
        if (v === -Infinity) return ['d', '-inf'];
        return ['d', v];
    }
    if (t === 'string') return ['s', v];
    if (t === 'function') return ['f', 'native', v.length];
    if (Array.isArray(v)) return [v.sequence === true ? 'q' : 'a', v.map(x => enc(x, depth + 1))];
    if (t === 'object') {
        if (v._jsonata_lambda === true) return ['f', 'lambda', (v.arguments || []).length];
        if (typeof v.then === 'function') return ['x', 'promise'];
        return ['o', Object.keys(v).map(k => [k, enc(v[k], depth + 1)])];
    }
    return ['x', t];
}
function encErr(e) {
    if (e && typeof e === 'object') {
        return ['e', e.code === undefined ? null : e.code, e.position === undefined ? null : e.position,
            e.token === undefined ? null : e.token, String(e.message)];
    }
    return ['e', String(e)];
}
async function run(jsonata, c) {
    try {
        const expr = jsonata(c.expr);
        const v = 'input' in c ? await expr.evaluate(c.input, c.bindings) : await expr.evaluate(undefined, c.bindings);
        return JSON.stringify(enc(v, 0));
    } catch (e) {
        return JSON.stringify(encErr(e));
    }
}

(async () => {
    const req = createRequire(path.join(path.resolve(consumerDir), 'index.js'));
    const cjs = req('jsonata');
    const resolved = await importFrom(consumerDir);
    const sandbox = {
        console, setTimeout, clearTimeout, setInterval, clearInterval, queueMicrotask,
        btoa, atob, TextEncoder, TextDecoder,
    };
    sandbox.window = sandbox;
    sandbox.self = sandbox;
    vm.createContext(sandbox);
    vm.runInContext(fs.readFileSync(browserPath, 'utf8'), sandbox, { filename: 'jsonata.browser.js' });
    const browser = sandbox.jsonata;
    const builds = [['commonjs', cjs], ['esm', resolved], ['browser', browser]];
    const diffs = [];
    for (let i = 0; i < cases.length; i++) {
        const c = cases[i];
        const out = [];
        for (const [, j] of builds) out.push(await run(j, c));
        if (out[1] !== out[0] || out[2] !== out[0]) {
            diffs.push({ index: i, expr: c.expr, commonjs: out[0].slice(0, 300), esm: out[1].slice(0, 300), browser: out[2].slice(0, 300) });
        }
    }
    console.log(JSON.stringify({ cases: cases.length, differing: diffs.length, examples: diffs.slice(0, 10) }));
})().catch(e => { console.log(JSON.stringify({ fatal: String(e && e.stack || e) })); process.exit(1); });

async function importFrom(dir) {
    // Resolve 'jsonata' the way an ES module in `dir` would, then import it.
    const shim = path.join(path.resolve(dir), '__equivalence_shim.mjs');
    fs.writeFileSync(shim, "export { default } from 'jsonata';\n");
    const m = await import(pathToFileURL(shim).href);
    return m.default;
}
