"""HackerRank practice: A Very Big Sum
URL: https://www.hackerrank.com/challenges/a-very-big-sum/problem
Verified locally on 2026-12-18 (IST) against 3 tests.
Time: O(n)  Space: O(n)
Submission status: NOT_SUBMITTED (a repository commit is not a HackerRank acceptance).
"""
import sys

def main():
    input_data = sys.stdin.read().split()
    if not input_data:
        return
    n = int(input_data[0])
    total = sum(int(x) for x in input_data[1:n+1])
    print(total)

if __name__ == '__main__':
    main()
