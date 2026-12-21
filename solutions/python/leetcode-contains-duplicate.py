"""LeetCode: Contains Duplicate (easy)
URL: https://leetcode.com/problems/contains-duplicate/
Verified locally on 2026-12-21 (IST): 5/5 tests.
Time: O(N), where N is the number of elements in the list, since set lookups and insertions take O(1) average time.  Space: O(N) to store the elements in the hash set in the worst-case scenario where there are no duplicates.
Submission status: NOT_SUBMITTED. LeetCode acceptance: UNVERIFIED (a repository commit is not an acceptance).
"""
from typing import List

class Solution:
    def containsDuplicate(self, nums: List[int]) -> bool:
        seen = set()
        for num in nums:
            if num in seen:
                return True
            seen.add(num)
        return False
