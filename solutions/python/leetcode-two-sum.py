"""LeetCode: Two Sum (easy)
URL: https://leetcode.com/problems/two-sum/
Verified locally on 2026-12-18 (IST): 5/5 tests.
Time: O(n)  Space: O(n)
Submission status: NOT_SUBMITTED. LeetCode acceptance: UNVERIFIED (a repository commit is not an acceptance).
"""
class Solution:
    def twoSum(self, nums: List[int], target: int) -> List[int]:
        seen = {}
        for i, num in enumerate(nums):
            complement = target - num
            if complement in seen:
                return [seen[complement], i]
            seen[num] = i
        return []
