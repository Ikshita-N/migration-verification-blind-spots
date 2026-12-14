import jsonata = require('jsonata');

export function steps(n: jsonata.ExprNode) {
    // @expect-error
    return n.steps;
}
