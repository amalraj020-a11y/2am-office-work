"""LeetCode: Sign of the Product of an Array (easy)
URL: https://leetcode.com/problems/sign-of-the-product-of-an-array/
Verified locally on 2026-12-25 (IST): 4/4 tests.
Time: O(n)  Space: O(1)
Submission status: NOT_SUBMITTED. LeetCode acceptance: UNVERIFIED (a repository commit is not an acceptance).
"""
from typing import List

class Solution:
    def arraySign(self, nums: List[int]) -> int:
        sign = 1
        for num in nums:
            if num == 0:
                return 0
            if num < 0:
                sign = -sign
        return sign
