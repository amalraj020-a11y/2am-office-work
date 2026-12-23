"""LeetCode: Fizz Buzz (easy)
URL: https://leetcode.com/problems/fizz-buzz/
Verified locally on 2026-12-23 (IST): 4/4 tests.
Time: O(n)  Space: O(n)
Submission status: NOT_SUBMITTED. LeetCode acceptance: UNVERIFIED (a repository commit is not an acceptance).
"""
from typing import List

class Solution:
    def fizzBuzz(self, n: int) -> List[str]:
        """Return the FizzBuzz sequence from 1 to n.

        For each integer i in [1, n]:
        - If i is divisible by both 3 and 5, append "FizzBuzz".
        - Else if i is divisible by 3, append "Fizz".
        - Else if i is divisible by 5, append "Buzz".
        - Otherwise append the string representation of i.
        """
        result: List[str] = []
        for i in range(1, n + 1):
            if i % 15 == 0:
                result.append("FizzBuzz")
            elif i % 3 == 0:
                result.append("Fizz")
            elif i % 5 == 0:
                result.append("Buzz")
            else:
                result.append(str(i))
        return result
