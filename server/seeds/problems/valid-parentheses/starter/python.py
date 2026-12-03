"""Valid Parentheses.

Implement solve(s): return True if the brackets in s are balanced and properly nested,
otherwise False. The empty string is valid.
"""

import sys


def solve(s: str) -> bool:
    # TODO: implement. A stack of open brackets runs in O(n).
    return False


if __name__ == "__main__":
    s = sys.stdin.readline().strip()
    print("true" if solve(s) else "false")
