import json
import sys
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation" / "scheduler"))
import run_session


class SessionCoreTests(unittest.TestCase):
    def test_track_rotation_changes_each_slot(self):
        now = datetime.fromisoformat("2026-12-10T02:00:00+05:30")
        morning = run_session.selected_track(now, "morning")
        afternoon = run_session.selected_track(now, "afternoon")
        self.assertNotEqual(morning[0], afternoon[0])
        self.assertIn(morning[1], run_session.LANGUAGES)
        self.assertIn(afternoon[2], run_session.DIFFICULTIES)

    def test_parse_json_from_fence(self):
        self.assertEqual(run_session.parse_json_object('```json\n{"ok":true}\n```'), {"ok": True})

    def test_rejects_duplicate_problem(self):
        prior = [{"title": "Pair sum", "statement": "Find two values that add to target"}]
        self.assertTrue(run_session._is_duplicate("Pair sum", "Find two values that add to target", prior))

    def test_accepts_valid_python_bundle_shape(self):
        data = {
            "problem": {"title": "Reverse words", "category": "arrays and strings", "difficulty": "easy", "language": "python", "statement": "Reverse the word order.", "input_format": "one line", "output_format": "one line"},
            "solution": {"code": "print('ok')", "approach": "split and reverse", "time_complexity": "O(n)", "space_complexity": "O(n)"},
            "tests": [{"input": "a b\n", "expected": "b a\n"}] * 4,
        }
        run_session._validate_generated(data, ("arrays and strings", "python", "easy"))

    def test_rejects_wrong_rotation(self):
        data = {
            "problem": {"title": "x", "category": "arrays and strings", "difficulty": "easy", "language": "java", "statement": "x", "input_format": "x", "output_format": "x"},
            "solution": {"code": "x", "approach": "x", "time_complexity": "O(1)", "space_complexity": "O(1)"},
            "tests": [{"input": "", "expected": ""}] * 4,
        }
        with self.assertRaises(ValueError):
            run_session._validate_generated(data, ("arrays and strings", "python", "easy"))


if __name__ == "__main__":
    unittest.main()
