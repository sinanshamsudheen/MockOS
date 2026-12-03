# Two Sum Count

## Description
Given `n` integers and a `target`, count the pairs of positions `(i, j)` with `i < j` whose values add up to `target`. Pairs are counted by position, so equal values at different positions form separate pairs.

## Input
Line 1: `n` and `target`. Line 2: `n` integers separated by spaces.

## Output
A single integer: the number of pairs `(i, j)` with `i < j` and `values[i] + values[j] == target`.

## Examples
**Example 1**

Input:
```
5 6
1 5 3 3 2
```
Output: `2`

**Example 2**

Input:
```
6 10
4 6 5 5 9 1
```
Output: `3`

## Constraints
- 1 <= n <= 10^5
- -10^9 <= values[i] <= 10^9; `target` may be negative
- The answer fits in a 64-bit integer
