"""HackerRank practice: Plus Minus
URL: https://www.hackerrank.com/challenges/plus-minus/problem
Verified locally on 2026-12-27 (IST) against 3 tests.
Time: O(N) where N is the number of elements in the array.  Space: O(N) to store the input elements.
Submission status: NOT_SUBMITTED (a repository commit is not a HackerRank acceptance).
"""
import sys

def solve():
    input_data = sys.stdin.read().split()
    if not input_data:
        return
    n = int(input_data[0])
    arr = [int(x) for x in input_data[1:]]
    
    pos = 0
    neg = 0
    zero = 0
    
    for x in arr:
        if x > 0:
            pos += 1
        elif x < 0:
            neg += 1
        else:
            zero += 1
            
    print(f"{pos / n:.6f}")
    print(f"{neg / n:.6f}")
    print(f"{zero / n:.6f}")

if __name__ == '__main__':
    solve()
