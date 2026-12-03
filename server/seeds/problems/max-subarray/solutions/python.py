"""Reference solution: Kadane's algorithm."""

import sys


def max_subarray(values: list[int]) -> int:
    best = cur = values[0]
    for value in values[1:]:
        cur = max(value, cur + value)
        best = max(best, cur)
    return best


def main() -> None:
    data = sys.stdin.read().split()
    n = int(data[0])
    values = [int(x) for x in data[1 : 1 + n]]
    print(max_subarray(values))


if __name__ == "__main__":
    main()
