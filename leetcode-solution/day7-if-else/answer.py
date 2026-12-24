"""LeetCode: Smallest Even Multiple (easy)
URL: https://leetcode.com/problems/smallest-even-multiple/
Verified locally on 2026-12-24 (IST): 4/4 tests.
Time: O(1)  Space: O(1)
Submission status: NOT_SUBMITTED. LeetCode acceptance: UNVERIFIED (a repository commit is not an acceptance).
"""
class Solution:
    def smallestEvenMultiple(self, n: int) -> int:
        return n if n % 2 == 0 else 2 * n
