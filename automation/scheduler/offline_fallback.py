"""Small, deterministic practice challenge used only when free AI APIs are unavailable."""
from __future__ import annotations

import datetime as dt
import json


def _java(divisor: int) -> tuple[str, str]:
    candidate = f"""import java.io.*;
public class Main {{
    static class FastScanner {{
        private final InputStream in = System.in;
        private final byte[] buffer = new byte[1 << 16];
        private int ptr = 0, len = 0;
        int nextInt() throws IOException {{
            int c;
            do {{ c = in.read(); }} while (c <= 32 && c != -1);
            int sign = 1;
            if (c == '-') {{ sign = -1; c = in.read(); }}
            int value = 0;
            while (c > 32 && c != -1) {{ value = value * 10 + c - '0'; c = in.read(); }}
            return value * sign;
        }}
    }}
    public static void main(String[] args) throws Exception {{
        FastScanner fs = new FastScanner();
        int n = fs.nextInt();
        int count = 0;
        for (int i = 0; i < n; i++) if (fs.nextInt() % {divisor} == 0) count++;
        System.out.println(count);
    }}
}}"""
    candidate = f"""import java.util.*;
public class Main {{
    public static void main(String[] args) {{
        Scanner scanner = new Scanner(System.in);
        int n = scanner.nextInt();
        int count = 0;
        for (int i = 0; i < n; i++) if (scanner.nextInt() % {divisor} == 0) count++;
        System.out.println(count);
    }}
}}"""
    independent = f"""import java.util.*;
import java.util.stream.*;
public class Main {{
    public static void main(String[] args) {{
        Scanner scanner = new Scanner(System.in);
        int n = scanner.nextInt();
        int[] values = new int[n];
        for (int i = 0; i < n; i++) values[i] = scanner.nextInt();
        long count = IntStream.range(0, n)
            .filter(i -> values[i] % {divisor} == 0).count();
        System.out.println(count);
    }}
}}"""
    return candidate, independent


def build_offline_challenge(session_id: str, track: tuple[str, str, str]) -> dict:
    """Build a known, tiny-input challenge and two distinct reference implementations."""
    day = dt.date.fromisoformat(session_id[:10]).toordinal()
    slot = 0 if session_id.endswith("morning") else 1
    divisor = 2 + ((day * 2 + slot) % 997)
    cases = [
        [0, divisor, -divisor, divisor + 1, 2 * divisor],
        [],
        [-(divisor + 1), -2 * divisor, -1, 1],
        [divisor - 1, divisor, 2 * divisor - 1, 2 * divisor, 3 * divisor - 1],
    ]
    expected = [sum(value % divisor == 0 for value in values) for values in cases]
    tests = []
    for index, (values, answer) in enumerate(zip(cases, expected), start=1):
        tests.append({
            "name": ["zero-and-signs", "empty-array", "negative-values", "near-multiples"][index - 1],
            "input": str(len(values)) + (" " + " ".join(map(str, values)) if values else "") + "\n",
            "expected": str(answer),
        })

    language = track[1]
    if language == "python":
        candidate = f"""import sys
data = list(map(int, sys.stdin.buffer.read().split()))
n = data[0]
count = 0
for value in data[1:1+n]:
    if value % {divisor} == 0:
        count += 1
print(count)
"""
        independent = f"""import sys
data = list(map(int, sys.stdin.buffer.read().split()))
n = data[0]
print(sum(value % {divisor} == 0 for value in data[1:1+n]))
"""
    elif language == "java":
        candidate, independent = _java(divisor)
    elif language == "cpp":
        candidate = f"""#include <iostream>
using namespace std;
int main() {{
    ios::sync_with_stdio(false); cin.tie(nullptr);
    int n; if (!(cin >> n)) return 0;
    long long count = 0, value;
    for (int i = 0; i < n; ++i) {{ cin >> value; if (value % {divisor} == 0) ++count; }}
    cout << count << '\\n';
}}
"""
        independent = f"""#include <algorithm>
#include <iostream>
#include <vector>
using namespace std;
int main() {{
    ios::sync_with_stdio(false); cin.tie(nullptr);
    int n; if (!(cin >> n)) return 0;
    vector<long long> values(n);
    for (auto &value : values) cin >> value;
    cout << count_if(values.begin(), values.end(), [](long long value) {{ return value % {divisor} == 0; }}) << '\\n';
}}
"""
    elif language == "javascript":
        candidate = f"""const data = require('fs').readFileSync(0, 'utf8').trim().split(' ').map(Number);
const n = data[0];
let count = 0;
for (const value of data.slice(1, n + 1)) if (value % {divisor} === 0) count++;
console.log(count);
"""
        independent = f"""const data = require('fs').readFileSync(0, 'utf8').trim().split(' ').map(Number);
const n = data[0];
console.log(data.slice(1, n + 1).filter(value => value % {divisor} === 0).length);
"""
    elif language == "sql":
        tests = []
        for index, (values, answer) in enumerate(zip(cases, expected), start=1):
            statements = [
                "CREATE TABLE numbers (value INTEGER);",
                "CREATE TABLE divisor (value INTEGER);",
                f"INSERT INTO divisor (value) VALUES ({divisor});",
            ]
            if values:
                statements.append("INSERT INTO numbers (value) VALUES " + ", ".join(f"({v})" for v in values) + ";")
            tests.append({
                "name": ["zero-and-signs", "empty-table", "negative-values", "near-multiples"][index - 1],
                "setup_sql": "\n".join(statements),
                "expected_rows": [[answer]],
            })
        candidate = "SELECT COUNT(*) FROM numbers CROSS JOIN divisor WHERE numbers.value % divisor.value = 0;"
        independent = "SELECT COALESCE(SUM(CASE WHEN n.value % d.value = 0 THEN 1 ELSE 0 END), 0) FROM numbers AS n CROSS JOIN divisor AS d;"
        for test in tests:
            test.pop("input", None)
            test.pop("expected", None)
    else:
        raise ValueError(f"Offline fallback does not support language: {language}")

    problem = {
        "title": f"Count multiples of {divisor}",
        "category": "mathematics and number theory",
        "difficulty": "easy",
        "language": language,
        "statement": (
            f"Given an integer array, count values divisible by the fixed positive divisor {divisor}. "
            "Zero and negative values are included when they are divisible by the divisor."
            if language != "sql" else
            f"Given SQLite tables numbers(value) and divisor(value), where divisor contains {divisor}, return the number of values divisible by the divisor. Return one row containing the count."
        ),
        "input_format": (
            "For programming languages: the first integer is n, followed by n integers."
            if language != "sql" else
            "The test setup creates numbers(value) and divisor(value) tables."
        ),
        "output_format": (
            "Print one integer: the number of divisible values."
            if language != "sql" else
            "Return one row with one integer column containing the count."
        ),
        "constraints": "0 <= n <= 100000; -1000000000 <= each value <= 1000000000.",
    }
    solution = {
        "code": candidate,
        "approach": f"Scan each value once and count values whose remainder by {divisor} is zero.",
        "time_complexity": "O(n)",
        "space_complexity": "O(1) auxiliary space",
    }
    review = {
        "verdict": "approve",
        "issues": [],
        "edge_cases_checked": [test["name"] for test in tests],
        "independent_solution_code": independent,
        "independent_approach": "Independent reference implementation using a distinct iteration/counting construct.",
        "review_note": "Curated deterministic fallback; no AI review was available. Candidate and reference are still required to pass the Docker test suite.",
    }
    return {
        "generated": {"problem": problem, "solution": solution, "tests": tests},
        "review": review,
    }
