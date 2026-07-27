"""Small helpers for shelling out to Windows tools without a console flash.

Deliberately free of Qt imports: this module is used inside worker processes
too, and pulling Qt into a child would cost startup time for nothing.
"""

from __future__ import annotations

import json
import subprocess

#: Keeps a console window from flashing when a windowed build shells out.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def run(args: list[str], timeout: float = 4.0) -> str | None:
    """Run a command with no console window; return stdout, or None on failure."""
    try:
        res = subprocess.run(args, capture_output=True, text=True,
                             timeout=timeout, creationflags=NO_WINDOW)
    except Exception:  # noqa: BLE001 — missing exe, timeout, permissions
        return None
    if res.returncode != 0:
        return None
    return res.stdout


def powershell(script: str, timeout: float = 8.0) -> str | None:
    return run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
               timeout=timeout)


def json_rows(raw: str | None) -> list[dict]:
    """ConvertTo-Json emits an object for one row and an array for many."""
    if not raw or not raw.strip():
        return []
    try:
        data = json.loads(raw)
    except ValueError:
        return []
    if isinstance(data, dict):
        return [data]
    if isinstance(data, list):
        return [d for d in data if isinstance(d, dict)]
    return []
