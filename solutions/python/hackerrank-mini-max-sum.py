"""HackerRank practice: Mini-Max Sum
URL: https://www.hackerrank.com/challenges/mini-max-sum/problem
Verified locally on 2026-12-23 (IST) against 3 tests.
Time: O(1)  Space: O(1)
Submission status: NOT_SUBMITTED (a repository commit is not a HackerRank acceptance).
"""
import sys

def main():
    input_data = sys.stdin.read().split()
    if not input_data:
        return
    arr = [int(x) for x in input_data]
    total_sum = sum(arr)
    min_val = min(arr)
    max_val = max(arr)
    print(f"{total_sum - max_val} {total_sum - min_val}")

if __name__ == '__main__':
    main()
