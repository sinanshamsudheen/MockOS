// Max Subarray.
// Implement solve(values): return the maximum sum of a non-empty contiguous subarray.
// Kadane's algorithm runs in O(n).

function solve(values) {
  // TODO: implement
  return 0;
}

const tokens = require('fs').readFileSync(0, 'utf8').split(/\s+/).filter(Boolean);
const n = Number(tokens[0]);
const values = tokens.slice(1, 1 + n).map(Number);
console.log(solve(values));
