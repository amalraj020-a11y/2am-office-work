"""Beginner LeetCode practice set (if-else first), solved before config/leetcode-catalog.json.

Summaries are in our own words. Expected outputs come from the reference functions here, never from the AI.
"""
import datetime as _dt

LI = "List[int]"
ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
# Topics for the problems in config/leetcode-catalog.json (used in folder names)
TOPICS = {"two-sum": "arrays", "valid-parentheses": "stack", "best-time-to-buy-and-sell-stock": "arrays",
          "contains-duplicate": "hashing", "valid-anagram": "strings", "maximum-subarray": "arrays",
          "climbing-stairs": "dynamic-programming", "product-of-array-except-self": "arrays",
          "longest-substring-without-repeating-characters": "sliding-window", "group-anagrams": "hashing",
          "merge-intervals": "intervals", "3sum": "two-pointers", "container-with-most-water": "two-pointers",
          "coin-change": "dynamic-programming", "house-robber": "dynamic-programming", "daily-temperatures": "stack",
          "binary-search": "binary-search"}


def _steps(n):
    count = 0
    while n:
        n = n - 1 if n % 2 else n // 2
        count += 1
    return count


def _digit_root(n):
    while n > 9:
        n = sum(map(int, str(n)))
    return n


def _prod(values):
    out = 1
    for v in values:
        out *= v
    return out


def _happy(n):
    for _ in range(200):
        n = sum(int(d) ** 2 for d in str(n))
    return n == 1


def _fib(n):
    return n if n < 2 else _fib(n - 1) + _fib(n - 2)


def _roman(s):
    v = [ROMAN[c] for c in s] + [0]
    return sum(-a if a < b else a for a, b in zip(v, v[1:]))


def _clean(s):
    return [c.lower() for c in s if c.isalnum()]


# topic, slug, title, method, parameters, return type, summary, reference, test arguments
_ROWS = [
    ("if-else", "fizz-buzz", "Fizz Buzz", "fizzBuzz", "n: int", "List[str]",
     "For each number 1..n give 'FizzBuzz' if divisible by 3 and 5, 'Fizz' if by 3, 'Buzz' if by 5, otherwise the number as text.",
     lambda n: ["Fizz" * (i % 3 == 0) + "Buzz" * (i % 5 == 0) or str(i) for i in range(1, n + 1)], [[3], [5], [15], [1]]),
    ("if-else", "smallest-even-multiple", "Smallest Even Multiple", "smallestEvenMultiple", "n: int", "int",
     "Return the smallest positive number that is a multiple of both 2 and n.",
     lambda n: next(k for k in range(n, 2 * n + 1, n) if k % 2 == 0), [[5], [6], [1], [150]]),
    ("if-else", "sign-of-the-product-of-an-array", "Sign of the Product of an Array", "arraySign", f"nums: {LI}", "int",
     "Return 1, -1 or 0 depending on whether the product of all entries is positive, negative or zero.",
     lambda a: (_prod(a) > 0) - (_prod(a) < 0), [[[-1, -2, -3, -4, 3, 2, 1]], [[1, 5, 0, 2, -3]], [[-1, 1, -1, 1, -1]], [[7]]]),
    ("if-else", "palindrome-number", "Palindrome Number", "isPalindrome", "x: int", "bool",
     "Decide whether an integer reads the same in both directions. A minus sign counts as a character.",
     lambda x: str(x) == str(x)[::-1], [[121], [-121], [10], [0], [12321]]),
    ("if-else", "power-of-two", "Power of Two", "isPowerOfTwo", "n: int", "bool",
     "Decide whether n equals 2 raised to some non-negative whole power.",
     lambda n: n in {2 ** k for k in range(40)}, [[1], [16], [3], [0], [-8]]),
    ("if-else", "day-of-the-year", "Day of the Year", "dayOfYear", "date: str", "int",
     "A date is given as YYYY-MM-DD. Return which day of that year it is (1 January is 1), respecting leap years.",
     lambda s: _dt.date.fromisoformat(s).timetuple().tm_yday, [["2019-01-09"], ["2019-02-10"], ["2004-03-01"], ["1900-12-31"]]),
    ("if-else", "number-of-steps-to-reduce-a-number-to-zero", "Number of Steps to Reduce a Number to Zero", "numberOfSteps", "num: int", "int",
     "Halve the number when even, subtract 1 when odd. Count the steps until it is 0.", _steps, [[14], [8], [123], [0]]),
    ("math", "add-two-integers", "Add Two Integers", "sum", "num1: int, num2: int", "int",
     "Return the total of the two integers.", lambda a, b: a + b, [[12, 5], [-10, 4], [0, 0], [-7, -8]]),
    ("loops", "add-digits", "Add Digits", "addDigits", "num: int", "int",
     "Keep replacing the number by the sum of its digits until one digit is left; return it.", _digit_root, [[38], [0], [99], [123456]]),
    ("loops", "subtract-the-product-and-sum-of-digits-of-an-integer", "Subtract the Product and Sum of Digits of an Integer",
     "subtractProductAndSum", "n: int", "int", "Return the product of the digits minus the sum of the digits.",
     lambda n: _prod(map(int, str(n))) - sum(map(int, str(n))), [[234], [4421], [1], [705]]),
    ("loops", "happy-number", "Happy Number", "isHappy", "n: int", "bool",
     "Repeatedly replace n by the sum of the squares of its digits. Return true if this ever reaches 1.", _happy, [[19], [2], [1], [7], [20]]),
    ("recursion", "fibonacci-number", "Fibonacci Number", "fib", "n: int", "int",
     "The sequence starts 0, 1 and each later value is the sum of the previous two. Return the value at position n (from 0).",
     _fib, [[2], [3], [4], [0], [20]]),
    ("arrays", "running-sum-of-1d-array", "Running Sum of 1d Array", "runningSum", f"nums: {LI}", LI,
     "Return a list where each position holds the total of all entries up to and including it.",
     lambda a: [sum(a[:i + 1]) for i in range(len(a))], [[[1, 2, 3, 4]], [[1, 1, 1]], [[3, -1, 2]], [[5]]]),
    ("arrays", "richest-customer-wealth", "Richest Customer Wealth", "maximumWealth", "accounts: List[List[int]]", "int",
     "Each row lists one customer's bank balances. Return the largest row total.",
     lambda a: max(map(sum, a)), [[[[1, 2, 3], [3, 2, 1]]], [[[1, 5], [7, 3], [3, 5]]], [[[4]]], [[[2, 8, 7], [7, 1, 3], [1, 9, 5]]]]),
    ("arrays", "concatenation-of-array", "Concatenation of Array", "getConcatenation", f"nums: {LI}", LI,
     "Return the list followed by a second copy of itself.", lambda a: a * 2, [[[1, 2, 1]], [[1, 3, 2, 1]], [[9]], [[4, 4]]]),
    ("arrays", "build-array-from-permutation", "Build Array from Permutation", "buildArray", f"nums: {LI}", LI,
     "nums is a permutation of 0..n-1. Return the list whose entry i is nums[nums[i]].",
     lambda a: [a[x] for x in a], [[[0, 2, 1, 5, 3, 4]], [[5, 0, 1, 2, 3, 4]], [[0]], [[1, 0]]]),
    ("arrays", "shuffle-the-array", "Shuffle the Array", "shuffle", f"nums: {LI}, n: int", LI,
     "The list has 2n entries. Interleave the first half with the second half: x1, y1, x2, y2 and so on.",
     lambda a, n: [v for p in zip(a[:n], a[n:]) for v in p], [[[2, 5, 1, 3, 4, 7], 3], [[1, 2, 3, 4, 4, 3, 2, 1], 4], [[1, 1, 2, 2], 2], [[8, 9], 1]]),
    ("arrays", "kids-with-the-greatest-number-of-candies", "Kids With the Greatest Number of Candies", "kidsWithCandies",
     f"candies: {LI}, extraCandies: int", "List[bool]",
     "For each kid, say whether giving that kid all the extra candies would make their count at least as large as everyone else's.",
     lambda c, e: [x + e >= max(c) for x in c], [[[2, 3, 5, 1, 3], 3], [[4, 2, 1, 1, 2], 1], [[12, 1, 12], 10], [[1, 1], 1]]),
    ("arrays", "find-numbers-with-even-number-of-digits", "Find Numbers with Even Number of Digits", "findNumbers", f"nums: {LI}", "int",
     "Count the entries that are written with an even number of digits.",
     lambda a: sum(len(str(x)) % 2 == 0 for x in a), [[[12, 345, 2, 6, 7896]], [[555, 901, 482, 1771]], [[1]], [[10, 100000]]]),
    ("arrays", "max-consecutive-ones", "Max Consecutive Ones", "findMaxConsecutiveOnes", f"nums: {LI}", "int",
     "In a list of 0s and 1s, return the length of the longest unbroken run of 1s.",
     lambda a: max(map(len, "".join(map(str, a)).split("0"))), [[[1, 1, 0, 1, 1, 1]], [[1, 0, 1, 1, 0, 1]], [[0]], [[1, 1]]]),
    ("arrays", "plus-one", "Plus One", "plusOne", f"digits: {LI}", LI,
     "The list holds the digits of a large number, most significant first. Add one and return the new digits.",
     lambda d: [int(c) for c in str(int("".join(map(str, d))) + 1)], [[[1, 2, 3]], [[4, 3, 2, 1]], [[9]], [[9, 9, 9]]]),
    ("arrays", "missing-number", "Missing Number", "missingNumber", f"nums: {LI}", "int",
     "The list has n distinct values from 0..n. Return the one value of that range that is absent.",
     lambda a: (set(range(len(a) + 1)) - set(a)).pop(), [[[3, 0, 1]], [[0, 1]], [[9, 6, 4, 2, 3, 5, 7, 0, 1]], [[1]]]),
    ("arrays", "single-number", "Single Number", "singleNumber", f"nums: {LI}", "int",
     "Every value appears twice except one. Return that one, in linear time and constant extra space.",
     lambda a: next(x for x in a if a.count(x) == 1), [[[2, 2, 1]], [[4, 1, 2, 1, 2]], [[1]], [[-3, 5, 5]]]),
    ("arrays", "majority-element", "Majority Element", "majorityElement", f"nums: {LI}", "int",
     "One value fills more than half of the list. Return it.",
     lambda a: next(x for x in a if a.count(x) > len(a) / 2), [[[3, 2, 3]], [[2, 2, 1, 1, 1, 2, 2]], [[6]], [[-1, -1, 4]]]),
    ("arrays", "squares-of-a-sorted-array", "Squares of a Sorted Array", "sortedSquares", f"nums: {LI}", LI,
     "The list is in ascending order and may hold negatives. Return the squares of all entries in ascending order.",
     lambda a: sorted(x * x for x in a), [[[-4, -1, 0, 3, 10]], [[-7, -3, 2, 3, 11]], [[-5]], [[-3, -2, -1]]]),
    ("strings", "to-lower-case", "To Lower Case", "toLowerCase", "s: str", "str",
     "Return the text with every uppercase letter changed to lowercase.", str.lower, [["Hello"], ["here"], ["LOVELY"], ["A1&b"]]),
    ("strings", "length-of-last-word", "Length of Last Word", "lengthOfLastWord", "s: str", "int",
     "Words are separated by spaces, and there may be extra spaces. Return the length of the final word.",
     lambda s: len(s.split()[-1]), [["Hello World"], ["   fly me   to   the moon  "], ["a"], ["luffy is still joyboy"]]),
    ("strings", "valid-palindrome", "Valid Palindrome", "isPalindrome", "s: str", "bool",
     "Ignoring case and everything except letters and digits, decide whether the text reads the same in both directions.",
     lambda s: _clean(s) == _clean(s)[::-1], [["A man, a plan, a canal: Panama"], ["race a car"], [" "], ["0P"]]),
    ("strings", "jewels-and-stones", "Jewels and Stones", "numJewelsInStones", "jewels: str, stones: str", "int",
     "Each character of jewels is a kind of jewel. Count how many characters of stones are jewels; case matters.",
     lambda j, s: sum(c in j for c in s), [["aA", "aAAbbbb"], ["z", "ZZ"], ["abc", "cab"], ["q", "q"]]),
    ("strings", "roman-to-integer", "Roman to Integer", "romanToInt", "s: str", "int",
     "Convert a valid Roman numeral to its integer value, including subtractive pairs such as IV and CM.",
     _roman, [["III"], ["LVIII"], ["MCMXCIV"], ["IX"], ["CDXLIV"]]),
]

PROBLEMS = [{"slug": slug, "title": title, "url": f"https://leetcode.com/problems/{slug}/", "difficulty": "easy", "topic": topic,
             "method": method, "signature": f"def {method}(self, {params}) -> {ret}:", "summary": summary, "compare": "exact",
             "tests": [{"args": a, "expected": ref(*a)} for a in cases]}
            for topic, slug, title, method, params, ret, summary, ref, cases in _ROWS]
TOPICS.update({p["slug"]: p["topic"] for p in PROBLEMS})
