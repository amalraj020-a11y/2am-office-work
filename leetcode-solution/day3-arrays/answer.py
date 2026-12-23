"""LeetCode: Best Time to Buy and Sell Stock (easy)
URL: https://leetcode.com/problems/best-time-to-buy-and-sell-stock/
Verified locally on 2026-12-20 (IST): 5/5 tests.
Time: O(n)  Space: O(1)
Submission status: NOT_SUBMITTED. LeetCode acceptance: UNVERIFIED (a repository commit is not an acceptance).
"""
from typing import List

class Solution:
    def maxProfit(self, prices: List[int]) -> int:
        if not prices:
            return 0
        
        min_price = prices[0]
        max_profit = 0
        
        for price in prices:
            if price < min_price:
                min_price = price
            elif price - min_price > max_profit:
                max_profit = price - min_price
                
        return max_profit
