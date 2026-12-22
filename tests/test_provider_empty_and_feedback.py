"""Groq-style empty replies are retried once, then the chain moves on; failed checks carry expected/got."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from amala.departments import hackerrank
from amala.providers import Chain, Provider, ProvidersExhausted


def openai_reply(text):
    return {"choices": [{"message": {"content": text}}]}


class EmptyResponseTests(unittest.TestCase):
    def test_empty_once_then_text_is_retried_on_same_provider(self):
        replies = iter([openai_reply(""), openai_reply("ANSWER")])
        chain = Chain([Provider("groq", "k", "m")], transport=lambda *a, **k: next(replies), sleep=lambda s: None)
        self.assertEqual(chain.complete([{"role": "user", "content": "q"}]), "ANSWER")
        self.assertEqual(chain.used, {"provider": "groq", "model": "m"})

    def test_repeated_empty_moves_to_next_provider(self):
        calls = []

        def transport(url, payload, headers, timeout=60):
            calls.append(url)
            return openai_reply("" if "groq" in url else "FROM_DEEPSEEK")

        provs = [Provider("groq", "k", "m"), Provider("deepseek", "k", "d")]
        chain = Chain(provs, transport=transport, sleep=lambda s: None)
        self.assertEqual(chain.complete([{"role": "user", "content": "q"}]), "FROM_DEEPSEEK")
        self.assertEqual(sum("groq" in u for u in calls), 2)

    def test_all_empty_is_exhausted(self):
        chain = Chain([Provider("groq", "k", "m")], transport=lambda *a, **k: openai_reply("  "), sleep=lambda s: None)
        with self.assertRaises(ProvidersExhausted):
            chain.complete([{"role": "user", "content": "q"}])


class VerifyFeedbackTests(unittest.TestCase):
    def test_failed_test_reports_expected_and_got(self):
        report = hackerrank.verify("print(2)", [{"input": "x\n", "output": "0\n"}])
        self.assertFalse(report[0]["passed"])
        self.assertEqual(report[0]["expected"], "0\n")
        self.assertEqual(report[0]["got"].strip(), "2")

    def test_passed_test_stays_small(self):
        report = hackerrank.verify("print(0)", [{"input": "", "output": "0\n"}])
        self.assertTrue(report[0]["passed"])
        self.assertNotIn("expected", report[0])


if __name__ == "__main__":
    unittest.main()
