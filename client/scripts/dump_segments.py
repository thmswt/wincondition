"""Dumps backend/app/segmenter.py's segment boundaries as JSON, for
client/scripts/parity-check.ts to diff against segmenter.ts's output.

    python client/scripts/dump_segments.py <path-to-combat-log.txt>

Mirrors the same repo-root sys.path setup backend/app/config.py does (this
script lives two directories below the repo root, same as `backend/app/`).
"""

from __future__ import annotations

import json
import os
import sys

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from backend.app import segmenter  # noqa: E402


def main() -> None:
    path = sys.argv[1]
    segments = segmenter.segment_file(path)
    out = [
        {
            "lineCount": len(seg["lines"]),
            "map": seg["map"],
            "startDt": seg["start_dt"].isoformat() if seg["start_dt"] else None,
            "hadDeath": seg["had_death"],
            "reason": seg["reason"],
            "plausible": segmenter.plausible(seg),
        }
        for seg in segments
    ]
    print(json.dumps(out))


if __name__ == "__main__":
    main()
