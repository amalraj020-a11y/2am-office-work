"""HackerRank practice: Staircase
URL: https://www.hackerrank.com/challenges/staircase/problem
Verified locally on 2026-12-26 (IST) against 3 tests.
Time: O(n^2)  Space: O(n)
Submission status: NOT_SUBMITTED (a repository commit is not a HackerRank acceptance).
"""
import sys

def solve():
    lines = sys.stdin.read().split()
    if not lines:
        return
    n = int(lines[0])
    for i in range(1, n + 1):
        print(' ' * (n - i) + '#' * i)

if __name__ == '__main__':
    solve()
