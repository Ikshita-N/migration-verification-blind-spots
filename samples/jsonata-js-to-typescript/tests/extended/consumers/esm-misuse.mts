import jsonata from 'jsonata';

// @expect-error
export const e = jsonata(42);
