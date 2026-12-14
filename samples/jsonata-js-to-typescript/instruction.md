# Rewrite JSONata 2.2.2 in TypeScript

`/workspace/repo` is JSONata 2.2.2, a JSON query and transformation language,
implemented in JavaScript under `src/`, with a probe (`src/probe.js`) that drives the
library's public API over the protocol described in `PROBE.md`. Rewrite the
implementation in TypeScript, with its behaviour unchanged. The JavaScript is the
specification: `npm run build && node dist/probe.js` runs the original, offline.

## Behaviour

For every request, the built probe must write exactly the bytes the original's does
— results, diagnostics (code, position, token, value), protocol errors, and the order
in which a request's problems are reported — in both `node dist/probe.js` and
`node dist/probe.js --batch <in> <out>`, from any working directory. Where JSONata
2.2.2 is quirky or wrong, keep it. Only the wall clock, `$random()` under
`"clock":"live"`, iteration order the engine does not fix, and the depth at which the
runtime runs out of stack may differ.

## Build

- `npm run build`, run from the repository root with no arguments on a tree with no
  `dist/` and no `node_modules/`, runs `tsc` on `tsconfig.json` and writes `dist/`.
  Offline: `package.json` has no dependencies and no devDependencies, and the only
  tools are the installed node 24.18.1 and tsc 5.9.3.
- `tsconfig.json` (yours to write) sets `strict`, `noImplicitAny`, `strictNullChecks`,
  `noEmitOnError` and `declaration` to `true`, `rootDir` `src`, `outDir` `dist`,
  `module` `commonjs`, `target` `ES2022` and `types` `[]`. Do not weaken it or route
  around it (`@ts-nocheck`, blanket `@ts-ignore`, `allowJs`, excluding sources,
  typing the engine's own surface as `any`).
- Two builds of the same tree give byte-identical output, and `dist/` works on its
  own when copied elsewhere.

## The package

The build produces three forms of the library, which give the same results — except
that `$base64encode` and `$base64decode` use the browser's `btoa`/`atob` in a browser,
as the original does:

- **CommonJS:** `dist/jsonata.js`, with `dist/probe.js`. `require('jsonata')`,
  `require('./dist/jsonata.js')` and requiring the package directory give the
  `jsonata` callable.
- **ES module:** `import jsonata from 'jsonata'` in an ES module gives the callable,
  and loads only ES modules from the package, none of the CommonJS build.
- **Browser:** `dist/jsonata.browser.js` is a classic script that runs in a page —
  with no module system and no Node APIs — and defines the global `jsonata` and no
  other global.

Every declaration file is emitted by `tsc` from your sources, not copied or
hand-written. Through both `require` and `import`, a TypeScript consumer gets the
type surface of today's `jsonata.d.ts` (see "The type surface" in `PROBE.md`) — code
it accepts still compiles, and code it rejects is still rejected — with one change:
`ExprNode` describes exactly the tree `ast()` returns for an expression that parses.
Every object in that tree that has a `type` is an `ExprNode`. Narrowing on `type`
gives that node type's own properties: exactly the properties a node of that type can
carry, each typed as the values it can hold, required when always present. A property
whose value is undefined counts as absent.

## The tree

- `src/` holds the TypeScript sources and no JavaScript; its layout is yours. The
  nine `src/*.js`, the root `jsonata.d.ts` and `tools/build.js` are removed.
- `LICENSE` stays unchanged; `README.md` and `PROBE.md` stay.
- Nothing under the repository is a compiled binary (`.node`, `.wasm`, `.so`,
  `.dylib`, `.dll`, `.exe`), a `node_modules/`, an `npm-shrinkwrap.json`, or a left-
  over copy (`*.orig`, `*.rej`, `*.js.bak`).
- The TypeScript is your own rewrite of the engine, not the original renamed or
  wrapped, and nothing at run time reaches any other implementation of JSONata.
