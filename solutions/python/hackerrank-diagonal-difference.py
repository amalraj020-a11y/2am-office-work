"""HackerRank practice: Diagonal Difference
URL: https://www.hackerrank.com/challenges/diagonal-difference/problem
Verified locally on 2026-12-22 (IST) against 3 tests.
Time: O(n^2) where n is the dimension of the matrix, since we iterate through the elements to parse the matrix and then O(n) to compute the diagonals.  Space: O(n^2) to store the matrix in memory.
Submission status: NOT_SUBMITTED (a repository commit is not a HackerRank acceptance).
"""
import sys

def main():
    lines = sys.stdin.read().split()
    if not lines:
        return
    n = int(lines[0])
    matrix = []
    idx = 1
    for i in range(n):
        row = [int(lines[idx + j]) for j in range(n)]
        matrix.append(row)
        idx += n

    primary_diagonal_sum = 0
    secondary_diagonal_sum = 0

    for i in range(n):
        primary_diagonal_sum += matrix[i][i]
        secondary_diagonal_sum += matrix[i][n - 1 - i]

    print(abs(primary_diagonal_sum - secondary_diagonal_sum))

if __name__ == '__main__':
    main()
