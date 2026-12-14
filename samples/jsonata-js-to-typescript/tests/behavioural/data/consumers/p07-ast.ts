import jsonata = require('jsonata');
const node: jsonata.ExprNode = jsonata('a.b[0]').ast();
void node.type;
if (node.type === 'binary') { void node.value; void node.position; void node.lhs; void node.rhs; }
if (node.type === 'function') { void node.procedure; void node.arguments; }
if (node.type === 'block') { void node.expressions; }
