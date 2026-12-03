"""Reference solution: stack-based bracket matching."""

import sys

OPENERS = {"(", "[", "{"}
MATCH = {")": "(", "]": "[", "}": "{"}


def is_valid(s: str) -> bool:
    stack: list[str] = []
    for ch in s:
        if ch in OPENERS:
            stack.append(ch)
        elif not stack or stack.pop() != MATCH[ch]:
            return False
    return not stack


def main() -> None:
    s = sys.stdin.read().strip()
    print("true" if is_valid(s) else "false")


if __name__ == "__main__":
    main()
