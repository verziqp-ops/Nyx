import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "nyx"))
from task_reliability import TaskAttempts, completion_caption


class TaskReliabilityTests(unittest.TestCase):
    def test_failure_across_tools(self):
        a = TaskAttempts()
        for tool in ("act", "open_app", "target_window", "act", "open_app", "act"):
            a.record(tool, {"ok": False, "status": "no_evidence"})
            a.record("find", {"ok": True})
        self.assertTrue(a.exhausted)

    def test_success_without_change_is_not_progress(self):
        a = TaskAttempts()
        for _ in range(6):
            a.record("act", {"ok": True, "status": "advanced"}, changed=False)
        self.assertTrue(a.exhausted)

    def test_verified_change_resets_attempts(self):
        a = TaskAttempts()
        a.record("act", {"ok": False})
        a.record("act", {"ok": True}, changed=True)
        self.assertEqual(a.failures, 0)

    def test_unverified_cannot_show_success_claim(self):
        self.assertEqual(completion_caption("unverified", "Opened Telegram"), "Completion not verified")
        self.assertEqual(completion_caption("done", "Opened Telegram"), "Opened Telegram")
