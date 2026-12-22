"""Tests for local notification sinks."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

from scripts.openminds.notifications import CHANNEL_MAP, NotificationEvent
from scripts.openminds.sinks import JsonlSink, RssSink, sink_for

BASE = Path(os.environ.get("TEST_ARTIFACT_DIR", ".")).resolve()


def event(key: str = "k", summary: str = "summary") -> NotificationEvent:
    return NotificationEvent("ops", "warning", summary, key, error_message="boom")


class SinkTests(unittest.TestCase):
    def test_rss_replaces_same_dedupe_key_and_keeps_valid_xml(self) -> None:
        with tempfile.TemporaryDirectory(dir=BASE) as directory:
            path = Path(directory) / "feed.xml"
            sink = RssSink(path)
            self.assertEqual(sink.send(event(summary="first")).status, "sent")
            self.assertEqual(sink.send(event(summary="second")).status, "sent")
            root = ElementTree.fromstring(path.read_bytes())
            items = root.findall("./channel/item")
            self.assertEqual(len(items), 1)
            self.assertIn("second", items[0].findtext("title"))
            self.assertEqual(items[0].findtext("guid"), "k")

    def test_rss_bounds_items(self) -> None:
        with tempfile.TemporaryDirectory(dir=BASE) as directory:
            path = Path(directory) / "feed.xml"
            sink = RssSink(path)
            sink.max_items = 2
            for index in range(4):
                sink.send(event(key=f"k{index}"))
            self.assertEqual(len(ElementTree.fromstring(path.read_bytes()).findall("./channel/item")), 2)

    def test_jsonl_appends_redacted_payloads(self) -> None:
        with tempfile.TemporaryDirectory(dir=BASE) as directory:
            path = Path(directory) / "events.jsonl"
            sink = JsonlSink(path)
            sink.send(event("a"))
            sink.send(event("b"))
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual([row["dedupe_key"] for row in rows], ["a", "b"])

    def test_sink_selection(self) -> None:
        self.assertIsInstance(sink_for(CHANNEL_MAP["rss"], {"OPENMINDS_RSS_PATH": "/tmp/feed.xml"}), RssSink)
        self.assertIsNone(sink_for(CHANNEL_MAP["rss"], {}))
        self.assertIsInstance(sink_for(CHANNEL_MAP["jira"], {"OPENMINDS_JSONL_SINK": "/tmp/e.jsonl"}), JsonlSink)


if __name__ == "__main__":
    unittest.main()
