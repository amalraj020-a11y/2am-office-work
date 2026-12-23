"""HackerRank practice: Time Conversion
URL: https://www.hackerrank.com/challenges/time-conversion/problem
Verified locally on 2026-12-24 (IST) against 3 tests.
Time: O(1) – constant time operations on a fixed‑length string.  Space: O(1) – only a few integer and string variables are stored.
Submission status: NOT_SUBMITTED (a repository commit is not a HackerRank acceptance).
"""
import sys

def convert_time(time_str: str) -> str:
    # Expected format: HH:MM:SSAM or HH:MM:SSPM
    hour = int(time_str[:2])
    minute = time_str[3:5]
    second = time_str[6:8]
    suffix = time_str[8:]
    if suffix == 'AM':
        if hour == 12:
            hour = 0
    else:  # PM
        if hour != 12:
            hour += 12
    return f"{hour:02d}:{minute}:{second}"

if __name__ == "__main__":
    input_line = sys.stdin.readline().strip()
    if input_line:
        print(convert_time(input_line))
