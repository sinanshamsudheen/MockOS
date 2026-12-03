// Valid Parentheses.
// Implement solve(s): return true if the brackets in s are balanced and properly nested,
// otherwise false. The empty string is valid. A stack of open brackets runs in O(n).

function solve(s) {
  // TODO: implement
  return false;
}

const s = (require('fs').readFileSync(0, 'utf8').split('\n')[0] || '').replace(/\r$/, '');
console.log(solve(s) ? 'true' : 'false');
