"""LeetCode: Valid Anagram (easy)
URL: https://leetcode.com/problems/valid-anagram/
Verified locally on 2026-12-22 (IST): 5/5 tests.
Time: O(n) where n is the length of the strings (they are equal).  Space: O(1) – a fixed array of size 26.
Submission status: NOT_SUBMITTED. LeetCode acceptance: UNVERIFIED (a repository commit is not an acceptance).
"""
class Solution:
    def isAnagram(self, s: str, t: str) -> bool:
        """Return True if t is an anagram of s.

        The implementation assumes that the strings consist of lowercase
        English letters only, which is the standard constraint for this
        LeetCode problem.  It uses a fixed‑size array of length 26 to
        count character frequencies, giving O(n) time and O(1) extra
        space.
        """
        if len(s) != len(t):
            return False
        # Count characters in s
        freq = [0] * 26
        for ch in s:
            freq[ord(ch) - 97] += 1
        # Decrease counts using t and check for negative values
        for ch in t:
            idx = ord(ch) - 97
            freq[idx] -= 1
            if freq[idx] < 0:
                return False
        return True
