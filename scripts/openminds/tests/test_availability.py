"""Tests for budgeted availability probes."""

from __future__ import annotations

import unittest

from scripts.openminds.availability import ProbeResult, round_robin, select_models, summarize


class AvailabilityTests(unittest.TestCase):
    def test_selection_priority_and_cap(self) -> None:
        selected = select_models(
            ["a", "b", "c", "d"], changed=["c"], previously_failing=["b"], max_calls=3
        )
        self.assertEqual(selected, ["c", "b", "a"])

    def test_selection_deduplicates_and_handles_zero(self) -> None:
        self.assertEqual(select_models(["a"], changed=["a"], max_calls=0), [])
        self.assertEqual(select_models(["a", "a"], max_calls=2), ["a"])

    def test_summary(self) -> None:
        summary = summarize(
            [
                ProbeResult("a", 200, True, 10),
                ProbeResult("b", 429, False, 20),
                ProbeResult("c", 402, False, 30),
            ]
        )
        self.assertEqual(summary["total"], 3)
        self.assertEqual(summary["ok"], 1)
        self.assertEqual(summary["failed"], ["b", "c"])
        self.assertEqual(summary["rate_limited"], ["b"])
        self.assertEqual(summary["quota_blocked"], ["c"])
        self.assertEqual(summary["average_latency_ms"], 20)

    def test_round_robin(self) -> None:
        self.assertEqual(round_robin(["a", "b", "c"], 1), ["b", "c", "a"])
        self.assertEqual(round_robin([], 1), [])


if __name__ == "__main__":
    unittest.main()
