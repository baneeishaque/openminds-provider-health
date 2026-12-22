"""Generate an optional macOS launchd schedule for local diagnostics."""

from __future__ import annotations

import argparse
import os
import plistlib
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ScheduleConfig:
    """Inputs for one launchd agent."""

    label: str = "com.baneeishaque.openminds-provider-health"
    working_directory: Path = Path("/Users/dk/lab-data/openminds-provider-health")
    log_directory: Path = Path.home() / "Library/Logs/openminds-provider-health"
    interval_seconds: int = 21600
    env_file: Path | None = None
    python_command: str = "mise x python -- python -m scripts.openminds.run_health_check --mode live --confirm-live --format json"


def render_plist(config: ScheduleConfig) -> bytes:
    """Render a launchd plist without embedding secrets."""
    if config.interval_seconds < 60:
        raise ValueError("interval must be at least 60 seconds")
    command = "exec " + config.python_command
    if config.env_file:
        command = f'source "{config.env_file}"\n{command}'
    payload = {
        "Label": config.label,
        "ProgramArguments": ["/bin/zsh", "-lc", command],
        "WorkingDirectory": str(config.working_directory),
        "RunAtLoad": False,
        "StartInterval": config.interval_seconds,
        "StandardOutPath": str(config.log_directory / "stdout.log"),
        "StandardErrorPath": str(config.log_directory / "stderr.log"),
        "ProcessType": "Background",
    }
    return plistlib.dumps(payload, fmt=plistlib.FMT_XML, sort_keys=True)


def write_plist(path: Path, config: ScheduleConfig, overwrite: bool = False) -> None:
    """Atomically write the plist."""
    if path.exists() and not overwrite:
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = render_plist(config)
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interval-hours", type=float, default=6)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    config = ScheduleConfig(
        interval_seconds=int(args.interval_hours * 3600),
        env_file=args.env_file,
    )
    data = render_plist(config)
    if args.output:
        try:
            write_plist(args.output, config, overwrite=args.overwrite)
        except FileExistsError:
            print(f"ERROR: output exists: {args.output}", file=sys.stderr)
            return 2
        print(args.output)
    else:
        sys.stdout.buffer.write(data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
