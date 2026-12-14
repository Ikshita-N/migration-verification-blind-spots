// Narrowing on `type` gives each node type's own properties, and the node types are
// exactly these: a switch over them is exhaustive, and every case label is one of
// them.
import jsonata = require('jsonata');
type N = jsonata.ExprNode;

export function size(n: N): number {
    switch (n.type) {
        case 'path': return n.steps.reduce((s, x) => s + size(x), 0);
        case 'binary': return size(n.lhs) + size(n.rhs);
        case 'apply': return size(n.lhs) + size(n.rhs);
        case 'bind': return size(n.lhs) + size(n.rhs);
        case 'function': return size(n.procedure) + n.arguments.length;
        case 'partial': return size(n.procedure) + n.arguments.length;
        case 'lambda': return size(n.body) + n.arguments.length;
        case 'condition': return size(n.condition) + size(n.then) + (n.else ? size(n.else) : 0);
        case 'transform': return size(n.pattern) + size(n.update);
        case 'block': return n.expressions.length;
        case 'sort': return n.terms.reduce((s, t) => s + size(t.expression) + (t.descending ? 1 : 0), 0);
        case 'parent': return n.slot.level + n.slot.index + n.slot.label.length;
        case 'filter': return size(n.expr) + n.position;
        case 'index': return n.value.length + n.position;
        case 'unary': return n.value.length;
        case 'name': return n.value.length;
        case 'string': return n.value.length;
        case 'variable': return n.value.length;
        case 'number': return n.value;
        case 'value': return n.value === null ? 0 : 1;
        case 'regex': return 1;
        case 'wildcard': return n.value.length;
        case 'descendant': return n.value.length;
        case 'operator': return n.value.length;
        default: {
            const unreachable: never = n;
            return unreachable;
        }
    }
}

export const fromAst: N = jsonata('a.b[0]').ast();
