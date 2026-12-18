"""HackerRank practice: Compare the Triplets
URL: https://www.hackerrank.com/challenges/compare-the-triplets/problem
Verified locally on 2026-12-19 (IST) against 3 tests.
Time: O(1)  Space: O(1)
Submission status: NOT_SUBMITTED (a repository commit is not a HackerRank acceptance).
"""
import sys

def solve():
    lines = sys.stdin.read().split()
    if not lines:
        return
    a = [int(x) for x in lines[:3]]
    b = [int(x) for x in lines[3:6]]
    
    alice_score = 0
    bob_score = 0
    
    for x, y in zip(a, b):
        if x > y:
            alice_score += 1
        elif x < y:
            bob_score += 1
            
    print(f"{alice_score} {bob_score}")

if __name__ == '__main__':
    solve()
