"""Local sink adapters for notification events."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime
from email.utils import format_datetime
from pathlib import Path
from typing import Mapping
from xml.etree import ElementTree

from .notifications import Channel, Delivery, NotificationEvent, render_full
from .redaction import redact_string


class RssSink:
    """Maintain a bounded RSS feed with one item per dedupe key."""

    max_items = 100

    def __init__(self, path: Path) -> None:
        self.path = path

    def _load(self) -> ElementTree.Element:
        if self.path.exists():
            root = ElementTree.fromstring(self.path.read_bytes())
            channel = root.find("channel")
            if root.tag == "rss" and channel is not None:
                return root
        root = ElementTree.Element("rss", {"version": "2.0"})
        channel = ElementTree.SubElement(root, "channel")
        ElementTree.SubElement(channel, "title").text = "OpenMinds Provider Health"
        ElementTree.SubElement(channel, "description").text = "Provider health and balance notifications"
        return root

    def send(self, event: NotificationEvent) -> Delivery:
        try:
            root = self._load()
            channel = root.find("channel")
            assert channel is not None
            for item in list(channel.findall("item")):
                if item.findtext("guid") == event.dedupe_key:
                    channel.remove(item)
            item = ElementTree.SubElement(channel, "item")
            ElementTree.SubElement(item, "title").text = f"[{event.severity.upper()}] {event.summary}"
            ElementTree.SubElement(item, "guid", {"isPermaLink": "false"}).text = event.dedupe_key
            ElementTree.SubElement(item, "pubDate").text = format_datetime(datetime.now().astimezone())
            link = event.artifact_url or event.workflow_url or event.docs_url
            if link:
                ElementTree.SubElement(item, "link").text = link
            ElementTree.SubElement(item, "description").text = render_full(event)
            items = channel.findall("item")
            for stale in items[: max(0, len(items) - self.max_items)]:
                channel.remove(stale)
            ElementTree.indent(root)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            mode = (self.path.stat().st_mode & 0o777) if self.path.exists() else 0o644
            descriptor, temporary = tempfile.mkstemp(prefix=self.path.name + ".", dir=self.path.parent)
            try:
                with os.fdopen(descriptor, "wb") as stream:
                    stream.write(b'<?xml version="1.0" encoding="UTF-8"?>\n')
                    stream.write(ElementTree.tostring(root, encoding="utf-8"))
                    stream.write(b"\n")
                os.chmod(temporary, mode)
                os.replace(temporary, self.path)
            except Exception:
                try:
                    os.unlink(temporary)
                except FileNotFoundError:
                    pass
                raise
            return Delivery("rss", "sent", str(self.path))
        except Exception as error:
            return Delivery("rss", "failed", redact_string(str(error)))


class JsonlSink:
    """Append one canonical redacted event per line."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def send(self, event: NotificationEvent) -> Delivery:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            line = json.dumps(event.payload(), ensure_ascii=False, sort_keys=True)
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(line + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            return Delivery("jsonl", "sent", str(self.path))
        except Exception as error:
            return Delivery("jsonl", "failed", redact_string(str(error)))


def sink_for(channel: Channel, env: Mapping[str, str]) -> RssSink | JsonlSink | None:
    """Build an available local sink for a channel."""
    if channel.name == "rss" and env.get("OPENMINDS_RSS_PATH"):
        return RssSink(Path(env["OPENMINDS_RSS_PATH"]))
    if channel.name in {"google-sheets", "jira", "linear", "notion"} and env.get(
        "OPENMINDS_JSONL_SINK"
    ):
        return JsonlSink(Path(env["OPENMINDS_JSONL_SINK"]))
    return None
