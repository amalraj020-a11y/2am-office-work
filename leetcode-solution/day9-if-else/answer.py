"""LeetCode: Palindrome Number (easy)
URL: https://leetcode.com/problems/palindrome-number/
Verified locally on 2026-12-26 (IST): 5/5 tests.
Time: O(log10(n))  Space: O(1)
Submission status: NOT_SUBMITTED. LeetCode acceptance: UNVERIFIED (a repository commit is not an acceptance).
"""
class Solution:
    def isPalindrome(self, x: int) -> bool:
        # Negative numbers are not palindrome because of the minus sign
        if x < 0:
            return False
        # Numbers ending with 0 are not palindrome unless the number is 0
        if x % 10 == 0 and x != 0:
            return False
        rev = 0
        while x > rev:
            rev = rev * 10 + x % 10
            x //= 10
        # For odd number of digits, discard the middle digit by rev//10
        return x == rev or x == rev // 10
