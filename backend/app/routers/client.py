"""Desktop client version-check endpoint (Phase C: remote_client_architecture.md §4).

No auto-update mechanism exists (v1 is a passive check + tray notification
linking to the download page — see the architecture doc's "Update strategy").
`_LATEST` is hand-maintained per client release, not derived from anything
at runtime.
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/client", tags=["client"])

# Bump alongside client/package.json's version on every client release.
_LATEST = {
    "version": "0.1.0",
    "downloadUrl": "https://github.com/wincondition/wincondition/releases/latest",
}


@router.get("/latest-version")
def latest_version() -> dict:
    return _LATEST
