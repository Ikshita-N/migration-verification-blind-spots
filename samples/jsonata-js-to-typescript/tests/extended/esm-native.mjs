// node esm-native.mjs   (run from a directory whose node_modules/jsonata is the package)
// Imports `jsonata` as an ES module and reports every file of the package that was
// loaded, with the format Node loaded it in.
import module from 'node:module';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs';
import path from 'node:path';

const pkg = fs.realpathSync(path.resolve('node_modules/jsonata'));
const loaded = [];
module.registerHooks({
    load(url, context, nextLoad) {
        const result = nextLoad(url, context);
        if (url.startsWith('file:')) {
            const file = fs.realpathSync(fileURLToPath(url));
            if (file.startsWith(pkg + path.sep)) loaded.push([path.relative(pkg, file), result.format]);
        }
        return result;
    },
});
const mod = await import('jsonata');
const jsonata = mod.default;
let value = null;
let error = null;
try {
    value = await jsonata('$sum(a) & "-" & $uppercase(b)').evaluate({ a: [1, 2, 3], b: 'x' });
} catch (e) {
    error = String(e && e.message || e);
}
console.log(JSON.stringify({ default_type: typeof jsonata, value, error, loaded }));
