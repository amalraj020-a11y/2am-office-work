"""LeetCode: Subtract the Product and Sum of Digits of an Integer (easy)
URL: https://leetcode.com/problems/subtract-the-product-and-sum-of-digits-of-an-integer/
Verified locally on 2027-01-01 (IST): 4/4 tests.
Time: O(log10(n))  Space: O(1)
Submission status: NOT_SUBMITTED. LeetCode acceptance: UNVERIFIED (a repository commit is not an acceptance).
"""
class Solution:
    def subtractProductAndSum(self, n: int) -> int:
        prod = 1
        total_sum = 0
        while n > 0:
            digit = n % 10
            prod *= digit
            total_sum += digit
            n //= 10
        return prod - total_sum
