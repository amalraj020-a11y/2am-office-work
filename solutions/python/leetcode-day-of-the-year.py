"""LeetCode: Day of the Year (easy)
URL: https://leetcode.com/problems/day-of-the-year/
Verified locally on 2026-12-28 (IST): 4/4 tests.
Time: O(1)  Space: O(1)
Submission status: NOT_SUBMITTED. LeetCode acceptance: UNVERIFIED (a repository commit is not an acceptance).
"""
class Solution:
    def dayOfYear(self, date: str) -> int:
        year, month, day = map(int, date.split('-'))
        days_in_months = [0, 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
        
        # Check for leap year
        if (year % 4 == 0 and year % 100 != 0) or (year % 400 == 0):
            days_in_months[2] = 29
            
        return sum(days_in_months[:month]) + day
