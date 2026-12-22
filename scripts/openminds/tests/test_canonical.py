"""Tests for canonical catalog snapshots and diffs."""

from __future__ import annotations

import unittest

from scripts.openminds.canonical import (
    CatalogDiff,
    catalog_sha256,
    canonical_json,
    canonical_models,
    diff_catalogs,
    model_stamp,
)


class CanonicalTests(unittest.TestCase):
    def test_sorting_and_order_independent_hash(self) -> None:
        models = [{"id": "b", "x": 2}, {"id": "a", "x": 1}]
        self.assertEqual([model["id"] for model in canonical_models(models)], ["a", "b"])
        self.assertEqual(catalog_sha256(models), catalog_sha256(list(reversed(models))))

    def test_model_stamp_changes_with_metadata(self) -> None:
        self.assertNotEqual(
            model_stamp({"id": "a", "limit": {"context": 1}}),
            model_stamp({"id": "a", "limit": {"context": 2}}),
        )

    def test_duplicate_ids_rejected(self) -> None:
        with self.assertRaises(ValueError):
            canonical_models([{"id": "a"}, {"id": "a"}])

    def test_diff_reports_add_remove_and_nested_change(self) -> None:
        result = diff_catalogs(
            [{"id": "a", "limit": {"context": 1}}, {"id": "b"}],
            [{"id": "a", "limit": {"context": 2}}, {"id": "c"}],
        )
        self.assertIsInstance(result, CatalogDiff)
        self.assertEqual([model["id"] for model in result.added], ["c"])
        self.assertEqual([model["id"] for model in result.removed], ["b"])
        self.assertEqual(len(result.changed), 1)
        self.assertEqual(result.changed[0].field, "limit.context")
        self.assertFalse(result.empty)

    def test_identical_catalogs_are_empty(self) -> None:
        self.assertTrue(diff_catalogs([{"id": "a"}], [{"id": "a"}]).empty)

    def test_canonical_json_is_stable(self) -> None:
        self.assertEqual(canonical_json({"b": 1, "a": [2]}), '{"a":[2],"b":1}')


if __name__ == "__main__":
    unittest.main()
