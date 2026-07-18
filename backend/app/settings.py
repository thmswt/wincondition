"""Runtime-editable app settings — persisted to a small JSON file.

Distinct from `config.py`'s env-var-only configuration (set once, read at
process start): this is for the handful of values a user reasonably wants
to change from the Settings UI without hand-editing `.env` and restarting
the backend. Currently just the ArenaAnalytics SavedVariables path — see
`arena_analytics_path()`. A saved setting always wins over the matching env
var when both are present, so flipping it in the UI takes effect on the
very next ingest.

No existing settings-persistence mechanism exists elsewhere in this app
(everything else is env-var config or match-data storage via `store.py`),
so this intentionally stays tiny — a flat JSON dict, not a new subsystem.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from . import config

_PATH = config.OUT_DIR / "settings.json"
_LOCK = threading.Lock()


def _read() -> dict[str, Any]:
    try:
        return json.loads(_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(data: dict[str, Any]) -> None:
    _PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


def get(key: str, default: Any = None) -> Any:
    with _LOCK:
        return _read().get(key, default)


def set(key: str, value: Any) -> None:
    """`value=None` clears the setting (falls back to the env var, if any)."""
    with _LOCK:
        data = _read()
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
        _write(data)


def all() -> dict[str, Any]:
    with _LOCK:
        return _read()


def arena_analytics_path() -> Path | None:
    """The configured ArenaAnalytics SavedVariables path, resolved fresh on
    every call (cheap — a JSON read) so a Settings-UI change is picked up by
    the very next ingest without a backend restart. A saved setting wins
    over `WINCONDITION_ARENA_ANALYTICS_PATH` (`config.ARENA_ANALYTICS_PATH`)
    when both are set."""
    raw = get("arenaAnalyticsPath")
    if raw:
        return Path(raw)
    return config.ARENA_ANALYTICS_PATH
