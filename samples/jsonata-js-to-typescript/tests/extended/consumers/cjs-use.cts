import jsonata = require('jsonata');

const e: jsonata.Expression = jsonata('a');
export const tree: jsonata.ExprNode = e.ast();
