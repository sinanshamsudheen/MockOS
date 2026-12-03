"""Max Subarray.

Implement solve(values): return the maximum sum of a non-empty contiguous subarray.
"""

import sys


def solve(values: list[int]) -> int:
    # TODO: implement. Kadane's algorithm runs in O(n).
    return 0


if __name__ == "__main__":
    data = sys.stdin.read().split()
    n = int(data[0])
    values = [int(x) for x in data[1 : 1 + n]]
    print(solve(values))
