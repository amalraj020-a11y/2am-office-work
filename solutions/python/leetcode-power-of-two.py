"""LeetCode: Power of Two (easy)
URL: https://leetcode.com/problems/power-of-two/
Verified locally on 2026-12-27 (IST): 5/5 tests.
Time: O(1)  Space: O(1)
Submission status: NOT_SUBMITTED. LeetCode acceptance: UNVERIFIED (a repository commit is not an acceptance).
"""
class Solution:
    def isPowerOfTwo(self, n: int) -> bool:
        return n > 0 and (n & (n - 1)) == 0
