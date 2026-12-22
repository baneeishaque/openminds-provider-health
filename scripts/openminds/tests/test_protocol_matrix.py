"""Tests for protocol matrix classification."""

from __future__ import annotations

import unittest

from scripts.openminds.protocol_matrix import (
    AUTH_REQUIRED,
    MODEL_INCOMPATIBLE,
    QUOTA_BLOCKED,
    RATE_LIMITED,
    SUPPORTED,
    UNSUPPORTED_ENDPOINT,
    build_matrix,
    classify,
    matrix_diff,
    matrix_sha256,
)


class ProtocolMatrixTests(unittest.TestCase):
    def test_classification(self) -> None:
        self.assertEqual(classify(200, ""), SUPPORTED)
        self.assertEqual(classify(401, ""), AUTH_REQUIRED)
        self.assertEqual(classify(402, ""), QUOTA_BLOCKED)
        self.assertEqual(classify(429, ""), RATE_LIMITED)
        self.assertEqual(classify(400, ""), MODEL_INCOMPATIBLE)
        self.assertEqual(classify(404, "unsupported endpoint"), UNSUPPORTED_ENDPOINT)

    def test_matrix_and_diff(self) -> None:
        spec = type("Spec", (), {"name": "responses"})()
        matrix = build_matrix([spec], lambda _: (200, "ok"))
        self.assertEqual(matrix, {"responses": SUPPORTED})
        self.assertEqual(len(matrix_sha256(matrix)), 64)
        self.assertEqual(
            matrix_diff(matrix, {"responses": RATE_LIMITED}),
            {"responses": {"before": SUPPORTED, "after": RATE_LIMITED}},
        )


if __name__ == "__main__":
    unittest.main()
