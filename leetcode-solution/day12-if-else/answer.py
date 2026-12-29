"""LeetCode: Number of Steps to Reduce a Number to Zero (easy)
URL: https://leetcode.com/problems/number-of-steps-to-reduce-a-number-to-zero/
Verified locally on 2026-12-29 (IST): 4/4 tests.
Time: O(log num)  Space: O(1)
Submission status: NOT_SUBMITTED. LeetCode acceptance: UNVERIFIED (a repository commit is not an acceptance).
"""
class Solution:
    def numberOfSteps(self, num: int) -> int:
        if num == 0:
            return 0
        steps = 0
        while num > 0:
            if num % 2 == 0:
                num //= 2
            else:
                num -= 1
            steps += 1
        return steps
