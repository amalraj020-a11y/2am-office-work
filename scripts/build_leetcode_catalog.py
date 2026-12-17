#!/usr/bin/env python3
"""Builds config/leetcode-catalog.json.

Problem summaries are written in our own words (LeetCode statements are not copied). Expected outputs come from the
independent brute-force reference implementations below, never from the AI, so a model cannot grade its own homework.
Run:  python scripts/build_leetcode_catalog.py
"""
from __future__ import annotations

import itertools
import json
import random
from pathlib import Path

R = random.Random(20261218)


def two_sum(nums, target):
    for i, j in itertools.combinations(range(len(nums)), 2):
        if nums[i] + nums[j] == target:
            return [i, j]


def is_valid(s):
    pairs, stack = {")": "(", "]": "[", "}": "{"}, []
    for ch in s:
        if ch in "([{": stack.append(ch)
        elif not stack or stack.pop() != pairs[ch]: return False
    return not stack


def max_profit(p):
    return max([0] + [p[j] - p[i] for i in range(len(p)) for j in range(i + 1, len(p))])


def max_sub(nums):
    return max(sum(nums[i:j]) for i in range(len(nums)) for j in range(i + 1, len(nums) + 1))


def stairs(n):
    a, b = 1, 1
    for _ in range(n): a, b = b, a + b
    return a


def product_except(nums):
    out = []
    for i in range(len(nums)):
        v = 1
        for j, x in enumerate(nums):
            if j != i: v *= x
        out.append(v)
    return out


def longest_unique(s):
    best = 0
    for i in range(len(s)):
        for j in range(i, len(s)):
            if len(set(s[i:j + 1])) == j - i + 1: best = max(best, j - i + 1)
    return best


def group_anagrams(strs):
    groups = {}
    for w in strs: groups.setdefault("".join(sorted(w)), []).append(w)
    return list(groups.values())


def merge_intervals(iv):
    out = []
    for a, b in sorted(iv):
        if out and a <= out[-1][1]: out[-1][1] = max(out[-1][1], b)
        else: out.append([a, b])
    return out


def three_sum(nums):
    return sorted(list(t) for t in {tuple(sorted(c)) for c in itertools.combinations(nums, 3) if sum(c) == 0})


def max_area(h):
    return max(min(h[i], h[j]) * (j - i) for i in range(len(h)) for j in range(i + 1, len(h)))


def coin_change(coins, amount):
    best = [0] + [float("inf")] * amount
    for a in range(1, amount + 1):
        for c in coins:
            if c <= a: best[a] = min(best[a], best[a - c] + 1)
    return -1 if best[amount] == float("inf") else best[amount]


def rob(nums):
    def go(i):  # exhaustive include/exclude, small inputs only
        if i >= len(nums): return 0
        return max(nums[i] + go(i + 2), go(i + 1))
    return go(0)


def daily_temps(t):
    return [next((j - i for j in range(i + 1, len(t)) if t[j] > t[i]), 0) for i in range(len(t))]


def bsearch(nums, target):
    return nums.index(target) if target in nums else -1


def rnd(n, lo, hi): return [R.randint(lo, hi) for _ in range(n)]


P = []
def add(slug, title, difficulty, method, signature, summary, ref, cases, compare="exact"):
    P.append({"slug": slug, "title": title, "url": f"https://leetcode.com/problems/{slug}/", "difficulty": difficulty,
              "method": method, "signature": signature, "summary": summary, "compare": compare,
              "tests": [{"args": a, "expected": ref(*a)} for a in cases]})


add("two-sum", "Two Sum", "easy", "twoSum", "def twoSum(self, nums: List[int], target: int) -> List[int]:",
    "Given integers and a target, return the positions of the two different entries that add up to the target. Exactly one such pair exists.",
    two_sum, [[[2, 7, 11, 15], 9], [[3, 2, 4], 6], [[3, 3], 6], [[-1, -2, -3, -4, -5], -8], [[0, 4, 3, 0], 0]], "sorted_flat")
add("valid-parentheses", "Valid Parentheses", "easy", "isValid", "def isValid(self, s: str) -> bool:",
    "A string holds only the bracket characters ()[]{}. Decide whether every bracket is closed by the right kind, in the right order.",
    is_valid, [["()"], ["()[]{}"], ["(]"], ["([)]"], ["{[]}"], [""], ["(("], ["]"]])
add("best-time-to-buy-and-sell-stock", "Best Time to Buy and Sell Stock", "easy", "maxProfit", "def maxProfit(self, prices: List[int]) -> int:",
    "Daily prices are given. Buy on one day and sell on a later day for the largest possible gain; answer 0 if no gain is possible.",
    max_profit, [[[7, 1, 5, 3, 6, 4]], [[7, 6, 4, 3, 1]], [[1]], [[2, 4, 1]], [rnd(300, 1, 1000)]])
add("contains-duplicate", "Contains Duplicate", "easy", "containsDuplicate", "def containsDuplicate(self, nums: List[int]) -> bool:",
    "Return true if any value occurs more than once in the list.",
    lambda n: len(set(n)) != len(n), [[[1, 2, 3, 1]], [[1, 2, 3, 4]], [[1, 1, 1, 3, 3, 4, 3, 2, 4, 2]], [[]], [list(range(5000))]])
add("valid-anagram", "Valid Anagram", "easy", "isAnagram", "def isAnagram(self, s: str, t: str) -> bool:",
    "Decide whether the second string is a rearrangement of the letters of the first.",
    lambda s, t: sorted(s) == sorted(t), [["anagram", "nagaram"], ["rat", "car"], ["a", "ab"], ["", ""], ["aacc", "ccac"]])
add("maximum-subarray", "Maximum Subarray", "medium", "maxSubArray", "def maxSubArray(self, nums: List[int]) -> int:",
    "Find the largest possible sum of a non-empty run of consecutive entries.",
    max_sub, [[[-2, 1, -3, 4, -1, 2, 1, -5, 4]], [[1]], [[5, 4, -1, 7, 8]], [[-3, -1, -2]], [rnd(200, -50, 50)]])
add("climbing-stairs", "Climbing Stairs", "easy", "climbStairs", "def climbStairs(self, n: int) -> int:",
    "You climb n steps taking 1 or 2 at a time. Count the distinct ways to reach the top.",
    stairs, [[1], [2], [3], [5], [10], [45]])
add("product-of-array-except-self", "Product of Array Except Self", "medium", "productExceptSelf", "def productExceptSelf(self, nums: List[int]) -> List[int]:",
    "For each position, return the product of all other entries, without using division.",
    product_except, [[[1, 2, 3, 4]], [[-1, 1, 0, -3, 3]], [[2, 0, 0]], [[5, 6]], [rnd(30, -3, 3)]])
add("longest-substring-without-repeating-characters", "Longest Substring Without Repeating Characters", "medium", "lengthOfLongestSubstring",
    "def lengthOfLongestSubstring(self, s: str) -> int:", "Return the length of the longest stretch of consecutive characters in which no character repeats.",
    longest_unique, [["abcabcbb"], ["bbbbb"], ["pwwkew"], [""], ["dvdf"], ["".join(R.choice("abcdefg") for _ in range(120))]])
add("group-anagrams", "Group Anagrams", "medium", "groupAnagrams", "def groupAnagrams(self, strs: List[str]) -> List[List[str]]:",
    "Group the words so that words made of the same letters end up together. Group order and order inside a group do not matter.",
    group_anagrams, [[["eat", "tea", "tan", "ate", "nat", "bat"]], [[""]], [["a"]], [["abc", "bca", "cab", "xyz", "zyx", "q"]]], "unordered")
add("merge-intervals", "Merge Intervals", "medium", "merge", "def merge(self, intervals: List[List[int]]) -> List[List[int]]:",
    "Combine all overlapping closed intervals (touching endpoints count as overlapping) and return the resulting disjoint intervals in ascending order.",
    merge_intervals, [[[[1, 3], [2, 6], [8, 10], [15, 18]]], [[[1, 4], [4, 5]]], [[[1, 4], [0, 4]]], [[[1, 10], [2, 3], [4, 5]]],
                      [[[3, 5], [1, 2], [9, 12], [10, 11], [6, 8]]]])
add("3sum", "3Sum", "medium", "threeSum", "def threeSum(self, nums: List[int]) -> List[List[int]]:",
    "Return every distinct triple of entries (different positions) whose values add up to zero, with no repeated triples. Order does not matter.",
    three_sum, [[[-1, 0, 1, 2, -1, -4]], [[0, 1, 1]], [[0, 0, 0]], [[0, 0, 0, 0]], [rnd(40, -10, 10)]], "unordered")
add("container-with-most-water", "Container With Most Water", "medium", "maxArea", "def maxArea(self, height: List[int]) -> int:",
    "Vertical lines of the given heights stand at consecutive positions. Choose two lines that, with the axis, hold the most water.",
    max_area, [[[1, 8, 6, 2, 5, 4, 8, 3, 7]], [[1, 1]], [[4, 3, 2, 1, 4]], [rnd(400, 0, 1000)]])
add("coin-change", "Coin Change", "medium", "coinChange", "def coinChange(self, coins: List[int], amount: int) -> int:",
    "With unlimited coins of the given denominations, return the fewest coins needed to make the amount, or -1 if it cannot be made.",
    coin_change, [[[1, 2, 5], 11], [[2], 3], [[1], 0], [[186, 419, 83, 408], 6249], [[3, 7], 11], [[2, 5, 10, 1], 27]])
add("house-robber", "House Robber", "medium", "rob", "def rob(self, nums: List[int]) -> int:",
    "Houses in a row hold cash. You cannot take from two neighbouring houses. Return the most you can collect.",
    rob, [[[1, 2, 3, 1]], [[2, 7, 9, 3, 1]], [[2, 1, 1, 2]], [[5]], [rnd(18, 0, 30)]])
add("daily-temperatures", "Daily Temperatures", "medium", "dailyTemperatures", "def dailyTemperatures(self, temperatures: List[int]) -> List[int]:",
    "For each day, report how many days must pass until a warmer temperature; 0 if there never is one.",
    daily_temps, [[[73, 74, 75, 71, 69, 72, 76, 73]], [[30, 40, 50, 60]], [[30, 60, 90]], [[90, 80, 70]], [rnd(500, 30, 100)]])
add("binary-search", "Binary Search", "easy", "search", "def search(self, nums: List[int], target: int) -> int:",
    "The list is sorted ascending with distinct values. Return the index of the target, or -1 if it is absent. It must run in logarithmic time.",
    bsearch, [[[-1, 0, 3, 5, 9, 12], 9], [[-1, 0, 3, 5, 9, 12], 2], [[5], 5], [[5], -5], [sorted(set(rnd(3000, -9999, 9999))), 0]])

out = Path(__file__).resolve().parents[1] / "config" / "leetcode-catalog.json"
out.write_text(json.dumps(P, indent=1) + "\n", encoding="utf-8")
print(f"wrote {len(P)} problems, {sum(len(p['tests']) for p in P)} tests -> {out}")
