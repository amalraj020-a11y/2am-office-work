"""LeetCode: Valid Parentheses (easy)
URL: https://leetcode.com/problems/valid-parentheses/
Verified locally on 2026-12-19 (IST): 8/8 tests.
Time: O(n) where n is the length of the input string.  Space: O(n) for the stack in the worst case.
Submission status: NOT_SUBMITTED. LeetCode acceptance: UNVERIFIED (a repository commit is not an acceptance).
"""
class Solution:
    def isValid(self, s: str) -> bool:
        stack = []
        mapping = {')': '(', ']': '[', '}': '{'}
        for ch in s:
            if ch in mapping:
                if not stack or stack[-1] != mapping[ch]:
                    return False
                stack.pop()
            else:
                stack.append(ch)
        return not stack
