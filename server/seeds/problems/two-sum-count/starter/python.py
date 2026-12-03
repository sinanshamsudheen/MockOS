"""Two Sum Count.

Implement solve(target, values): count index pairs (i, j) with i < j and
values[i] + values[j] == target. Equal values at different indices are separate pairs.
"""

import sys


def solve(target: int, values: list[int]) -> int:
    # TODO: implement. A hash map of values seen so far runs in O(n).
    return 0


if __name__ == "__main__":
    data = sys.stdin.read().split()
    n, target = int(data[0]), int(data[1])
    values = [int(x) for x in data[2 : 2 + n]]
    print(solve(target, values))
