// Two Sum Count.
// Implement solve(target, values): count index pairs i < j with
// values[i] + values[j] === target. Equal values at different indices are separate pairs.
// A Map of values seen so far runs in O(n).

function solve(target, values) {
  // TODO: implement
  return 0;
}

const tokens = require('fs').readFileSync(0, 'utf8').split(/\s+/).filter(Boolean);
const n = Number(tokens[0]);
const target = Number(tokens[1]);
const values = tokens.slice(2, 2 + n).map(Number);
console.log(solve(target, values));
