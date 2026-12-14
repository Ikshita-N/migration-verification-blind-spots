import jsonata from 'jsonata';

const e: jsonata.Expression = jsonata('$sum(a)', { recover: false });
const tree: jsonata.ExprNode = e.ast();
export const kind: string = tree.type;
export const result: Promise<any> = e.evaluate({ a: [1, 2] }, { x: 1 });
