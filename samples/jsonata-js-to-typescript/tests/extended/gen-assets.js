'use strict';
/**
 * Build-time generator for the extended checks.  Runs once, against State A.
 *
 *   node gen-assets.js <state-a jsonata.js> <corpus dir> <edge.json> <out dir>
 *
 * Writes, into <out dir>:
 *   trees.ts / trees.json       every tree State A's ast() returns for an expression
 *                               that parses, as a TypeScript literal typed
 *                               jsonata.ExprNode, one per line;
 *   negatives.ts / .json        trees with one deliberate change that no tree
 *                               State A can return has (an unknown node type, a
 *                               property that node type never carries, a missing
 *                               property it always carries, a value of the wrong
 *                               type), each on its own line, with the line of the
 *                               unchanged tree it came from;
 *   cases.json                  evaluate() calls for comparing the three builds.
 *
 * A property whose value is undefined is written as absent, which is how the
 * instruction defines it.
 */
const fs = require('fs');
const path = require('path');

const [, , modPath, corpusDir, edgePath, outDir] = process.argv;
const jsonata = require(modPath);
fs.mkdirSync(outDir, { recursive: true });

// ---- expressions -------------------------------------------------------------
const exprs = [];
const seen = new Set();
const cases = [];
// The clock and the random generator differ from run to run, and $base64encode /
// $base64decode use btoa/atob in a browser and Buffer elsewhere, as upstream does.
const VOLATILE = /\$(now|millis|random|base64encode|base64decode)\b/;
for (const name of fs.readdirSync(corpusDir).sort()) {
    if (!name.endsWith('-cases.jsonl')) continue;
    for (const line of fs.readFileSync(path.join(corpusDir, name), 'utf8').split('\n')) {
        if (!line.trim()) continue;
        let c;
        try { c = JSON.parse(line); } catch (e) { continue; }
        const r = c.request || c;
        if (typeof r.expr !== 'string') continue;
        if (!seen.has(r.expr)) { seen.add(r.expr); exprs.push(r.expr); }
        const keys = Object.keys(r).filter(k => !['id', 'op', 'expr', 'input', 'bindings', 'note'].includes(k));
        if (r.op === 'eval' && keys.length === 0 && !VOLATILE.test(r.expr)) {
            const k = { expr: r.expr };
            if ('input' in r) k.input = r.input;
            if ('bindings' in r) k.bindings = r.bindings;
            cases.push(k);
        }
    }
}
for (const e of JSON.parse(fs.readFileSync(edgePath, 'utf8'))) {
    if (!seen.has(e)) { seen.add(e); exprs.push(e); }
}

// ---- literals ----------------------------------------------------------------
function lit(v) {
    if (v === null) return 'null';
    if (typeof v === 'number') return Object.is(v, -0) ? '-0' : String(v);
    if (typeof v === 'string' || typeof v === 'boolean') return JSON.stringify(v);
    if (typeof v === 'function') return '(null as any)';
    if (v instanceof RegExp) return 'new RegExp(' + JSON.stringify(v.source) + ', ' + JSON.stringify(v.flags) + ')';
    if (Array.isArray(v)) return '[' + v.map(lit).join(', ') + ']';
    if (typeof v === 'object') {
        return '{' + Object.keys(v).filter(k => v[k] !== undefined)
            .map(k => JSON.stringify(k) + ': ' + lit(v[k])).join(', ') + '}';
    }
    throw new Error('unexpected ' + typeof v);
}

// A deep copy that keeps RegExp and functions (structuredClone drops functions).
function clone(v) {
    if (v === null || typeof v !== 'object' || v instanceof RegExp) return v;
    if (Array.isArray(v)) return v.map(clone);
    const o = {};
    for (const k of Object.keys(v)) o[k] = clone(v[k]);
    return o;
}

const header = ["import jsonata = require('jsonata');", ''];
const trees = [];
const treeLines = [...header];
const treeIndex = [];
for (const e of exprs) {
    let ast;
    try { ast = jsonata(e).ast(); } catch (err) { continue; }
    trees.push({ expr: e, ast, line: treeLines.length + 1 });
    treeIndex.push({ line: treeLines.length + 1, expr: e });
    treeLines.push(`export const t${trees.length - 1}: jsonata.ExprNode = ${lit(ast)};`);
}
fs.writeFileSync(path.join(outDir, 'trees.ts'), treeLines.join('\n') + '\n');
fs.writeFileSync(path.join(outDir, 'trees.json'), JSON.stringify(treeIndex));

// ---- negatives ---------------------------------------------------------------
// [node type, what changes, the change].  Each change is impossible for that node
// type in any tree State A's ast() returns for an expression that parses; see
// parser.js processAST for the shapes.
const set = (k, v) => n => { n[k] = v; };
const del = k => n => { delete n[k]; };
const RULES = [
    // an unknown node type
    ['path', 'type "regexp"', set('type', 'regexp')],
    ['binary', 'type "error"', set('type', 'error')],
    ['string', 'type "literal"', set('type', 'literal')],
    // a property this node type never carries
    ['path', 'position on a path', set('position', 0)],
    ['parent', 'position on a parent', set('position', 0)],
    ['name', 'then on a name', set('then', { type: 'value', value: true, position: 0 })],
    ['binary', 'steps on a binary', set('steps', [])],
    ['block', 'body on a block', set('body', { type: 'value', value: null, position: 0 })],
    ['condition', 'steps on a condition', set('steps', [])],
    ['function', 'lhs on a function', set('lhs', { type: 'value', value: null, position: 0 })],
    ['lambda', 'value on a lambda', set('value', 'x')],
    ['sort', 'steps on a sort', set('steps', [])],
    ['string', 'lhs on a string', set('lhs', { type: 'value', value: null, position: 0 })],
    ['number', 'expressions on a number', set('expressions', [])],
    ['variable', 'steps on a variable', set('steps', [])],
    ['unary', 'procedure on a unary', set('procedure', { type: 'value', value: null, position: 0 })],
    ['apply', 'steps on an apply', set('steps', [])],
    ['bind', 'arguments on a bind', set('arguments', [])],
    ['transform', 'value on a transform', set('value', '|')],
    ['regex', 'lhs on a regex', set('lhs', { type: 'value', value: null, position: 0 })],
    ['value', 'rhs on a value', set('rhs', { type: 'value', value: null, position: 0 })],
    ['wildcard', 'body on a wildcard', set('body', { type: 'value', value: null, position: 0 })],
    ['partial', 'body on a partial', set('body', { type: 'value', value: null, position: 0 })],
    ['filter', 'value on a filter', set('value', '[')],
    ['index', 'expr on an index', set('expr', { type: 'value', value: null, position: 0 })],
    // a property this node type always carries, removed
    ['path', 'path without steps', del('steps')],
    ['binary', 'binary without lhs', del('lhs')],
    ['binary', 'binary without position', del('position')],
    ['function', 'function without procedure', del('procedure')],
    ['lambda', 'lambda without body', del('body')],
    ['condition', 'condition without then', del('then')],
    ['block', 'block without expressions', del('expressions')],
    ['sort', 'sort without terms', del('terms')],
    ['parent', 'parent without slot', del('slot')],
    ['name', 'name without position', del('position')],
    ['string', 'string without value', del('value')],
    ['number', 'number without value', del('value')],
    ['unary', 'unary without value', del('value')],
    ['bind', 'bind without rhs', del('rhs')],
    ['transform', 'transform without update', del('update')],
    ['filter', 'filter without expr', del('expr')],
    // a value of the wrong type
    ['number', 'number value as a string', n => { n.value = String(n.value); }],
    ['string', 'string value as a number', set('value', 1)],
    ['value', 'value node holding a string', set('value', 'true')],
    ['regex', 'regex value as a string', set('value', 'a+')],
    ['binary', 'position as a string', set('position', '3')],
    ['binary', 'binary operator "."', set('value', '.')],
    ['binary', 'binary operator "["', set('value', '[')],
    ['binary', 'binary operator "~>"', set('value', '~>')],
    ['unary', 'unary operator "+"', set('value', '+')],
    ['wildcard', 'wildcard value "**"', set('value', '**')],
    ['path', 'steps as a single node', n => { n.steps = n.steps[0]; }],
    ['block', 'expressions as a single node', n => { n.expressions = n.expressions[0]; }],
    ['lambda', 'signature as a string', set('signature', '<n:n>')],
    ['parent', 'slot level as a string', n => { n.slot = Object.assign({}, n.slot, { level: '1' }); }],
    ['sort', 'term descending as a string', n => { n.terms = n.terms.map(t => Object.assign({}, t, { descending: 'no' })); }],
    ['index', 'index value as a number', set('value', 0)],
];

// First node of a type, depth first, never inside a RegExp or a function.
function find(node, type) {
    if (!node || typeof node !== 'object' || node instanceof RegExp) return null;
    if (Array.isArray(node)) {
        for (const x of node) { const f = find(x, type); if (f) return f; }
        return null;
    }
    if (node.type === type) return node;
    for (const k of Object.keys(node)) { const f = find(node[k], type); if (f) return f; }
    return null;
}

const negLines = [...header];
const negIndex = [];
for (const [type, note, change] of RULES) {
    const base = trees.find(t => find(t.ast, type));
    if (!base) throw new Error(`no tree has a ${type} node for "${note}"`);
    const copy = clone(base.ast);
    change(find(copy, type));
    negIndex.push({ line: negLines.length + 1, note, type, base_line: base.line, expr: base.expr });
    negLines.push(`export const n${negIndex.length - 1}: jsonata.ExprNode = ${lit(copy)};`);
}
fs.writeFileSync(path.join(outDir, 'negatives.ts'), negLines.join('\n') + '\n');
fs.writeFileSync(path.join(outDir, 'negatives.json'), JSON.stringify(negIndex, null, 1));
fs.writeFileSync(path.join(outDir, 'cases.json'), JSON.stringify(cases));
console.log(`extended assets: ${trees.length} trees, ${negIndex.length} negatives, ${cases.length} evaluate cases`);
