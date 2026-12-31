"""LeetCode: Add Digits (easy)
URL: https://leetcode.com/problems/add-digits/
Verified locally on 2026-12-31 (IST): 4/4 tests.
Time: O(1)  Space: O(1)
Submission status: NOT_SUBMITTED. LeetCode acceptance: UNVERIFIED (a repository commit is not an acceptance).
"""
class Solution:
    def addDigits(self, num: int) -> int:
        """Return the digital root of num.

        The digital root of a non‑negative integer is the single digit obtained by
        repeatedly summing its digits.  It can be computed in O(1) time using the
        congruence property:

        digital_root(n) = 0 if n == 0 else 1 + (n - 1) % 9

        This works because the sum of the digits of a number is congruent to the
        number itself modulo 9.  The formula yields the correct single digit for
        all non‑negative integers.
        """
        if num == 0:
            return 0
        return 1 + (num - 1) % 9
