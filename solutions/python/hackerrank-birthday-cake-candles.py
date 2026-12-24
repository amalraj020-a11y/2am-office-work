"""HackerRank practice: Birthday Cake Candles
URL: https://www.hackerrank.com/challenges/birthday-cake-candles/problem
Verified locally on 2026-12-25 (IST) against 3 tests.
Time: O(n)  Space: O(n)
Submission status: NOT_SUBMITTED (a repository commit is not a HackerRank acceptance).
"""
import sys

def main():
    data = sys.stdin.read().strip().split()
    if not data:
        return
    n = int(data[0])
    # Ensure we only consider the next n numbers
    heights = list(map(int, data[1:1 + n]))
    max_height = max(heights)
    count = heights.count(max_height)
    print(count)

if __name__ == "__main__":
    main()
