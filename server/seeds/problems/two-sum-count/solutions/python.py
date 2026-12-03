"""Reference solution: count index pairs with a hash map of previously seen values."""

import sys
from collections import Counter


def count_pairs(target: int, values: list[int]) -> int:
    seen: Counter[int] = Counter()
    count = 0
    for value in values:
        count += seen[target - value]
        seen[value] += 1
    return count


def main() -> None:
    data = sys.stdin.read().split()
    n, target = int(data[0]), int(data[1])
    values = [int(x) for x in data[2 : 2 + n]]
    print(count_pairs(target, values))


if __name__ == "__main__":
    main()
