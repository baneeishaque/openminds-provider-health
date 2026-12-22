"""Tests for the optional launchd schedule generator."""

from __future__ import annotations

import os
import plistlib
import tempfile
import unittest
from pathlib import Path

from scripts.openminds.local_schedule import ScheduleConfig, render_plist, write_plist

BASE = Path(os.environ.get("TEST_ARTIFACT_DIR", ".")).resolve()


class LocalScheduleTests(unittest.TestCase):
    def test_plist_is_background_and_secret_free(self) -> None:
        config = ScheduleConfig(
            working_directory=Path("/repo"),
            log_directory=Path("/logs"),
            interval_seconds=3600,
            env_file=Path("/secrets/provider.env"),
        )
        payload = plistlib.loads(render_plist(config))
        self.assertEqual(payload["Label"], "com.baneeishaque.openminds-provider-health")
        self.assertEqual(payload["StartInterval"], 3600)
        self.assertFalse(payload["RunAtLoad"])
        self.assertEqual(payload["ProcessType"], "Background")
        self.assertEqual(payload["StandardOutPath"], "/logs/stdout.log")
        command = payload["ProgramArguments"][-1]
        self.assertIn('source "/secrets/provider.env"', command)
        self.assertNotIn("sk-", command)

    def test_interval_is_validated(self) -> None:
        with self.assertRaises(ValueError):
            render_plist(ScheduleConfig(interval_seconds=1))

    def test_write_is_atomic_and_refuses_overwrite(self) -> None:
        with tempfile.TemporaryDirectory(dir=BASE) as directory:
            path = Path(directory) / "agent.plist"
            config = ScheduleConfig(log_directory=Path(directory))
            write_plist(path, config)
            with self.assertRaises(FileExistsError):
                write_plist(path, config)
            write_plist(path, config, overwrite=True)
            self.assertIn(b"com.baneeishaque.openminds-provider-health", path.read_bytes())


if __name__ == "__main__":
    unittest.main()
