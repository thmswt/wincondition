"""Desktop client version-check + download endpoints (Phase C: remote_client_architecture.md §4).

No auto-update mechanism exists (v1 is a passive check + tray notification
linking to the download page — see the architecture doc's "Update strategy").
`GET /latest-version` reflects the actual latest tagged GitHub Release
(published by `.github/workflows/release-client.yml`) rather than a
hand-maintained constant, so it can never drift from `client/package.json`'s
version the way a manually-edited dict could.

**The repo is private**, which changes both endpoints here:

- Fetching release metadata needs a token — GitHub's API 404s an
  unauthenticated request to a private repo's releases exactly as if it
  didn't exist, not a 403.
- A release asset's `browser_download_url` isn't a plain public link for a
  private repo either — downloading it for real needs the same
  Authorization header plus `Accept: application/octet-stream` on the
  asset's API URL. An anonymous browser can't do that dance itself, so
  `GET /download` does it server-side with `GITHUB_TOKEN` and streams the
  bytes back — `downloadUrl` in `/latest-version` always points at this
  backend's own `/download`, never at a raw github.com URL, so it works
  the same way whether the repo is private or ever made public later.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

router = APIRouter(prefix="/client", tags=["client"])

_GITHUB_REPO = "thmswt/wincondition"
_RELEASES_URL = f"https://api.github.com/repos/{_GITHUB_REPO}/releases/latest"

# Comfortably under GitHub's authenticated 5,000 req/hour rate limit even
# with a steady trickle of landing-page visits.
_CACHE_TTL_SECONDS = 300.0

# Used before the first tagged release exists, or if GitHub is briefly
# unreachable — a network hiccup here shouldn't break the landing page's
# download button or the client's own update check.
_FALLBACK_VERSION = "0.1.0"

_cache: dict | None = None
_cache_at = 0.0


def _github_token() -> str | None:
    return os.environ.get("GITHUB_TOKEN")


def _github_headers(*, accept: str = "application/vnd.github+json") -> dict:
    headers = {"Accept": accept}
    token = _github_token()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _fetch_latest_release() -> dict:
    """Raw GitHub release payload (tag_name, assets[], ...). Requires
    GITHUB_TOKEN against this private repo — unauthenticated 404s."""
    req = urllib.request.Request(_RELEASES_URL, headers=_github_headers())
    with urllib.request.urlopen(req, timeout=5.0) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _windows_asset(release: dict) -> dict | None:
    for asset in release.get("assets") or []:
        if (asset.get("name") or "").lower().endswith(".exe"):
            return asset
    return None


def _latest_version() -> dict:
    global _cache, _cache_at
    now = time.monotonic()
    if _cache is not None and now - _cache_at < _CACHE_TTL_SECONDS:
        return _cache

    try:
        release = _fetch_latest_release()
        version = (release.get("tag_name") or "").lstrip("v") or _FALLBACK_VERSION
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError):
        # No release yet, GitHub/token unreachable, or an unexpected
        # payload shape — degrade to the fallback version string; the
        # download link is always /download regardless (see module docstring).
        version = _FALLBACK_VERSION

    result = {"version": version, "downloadUrl": "/client/download"}
    _cache = result
    _cache_at = now
    return result


@router.get("/latest-version")
def latest_version() -> dict:
    """`{"version", "downloadUrl"}` for the landing page's download button
    and the client's own passive update check. Cached in-process (see
    `_CACHE_TTL_SECONDS`) rather than hitting GitHub on every request."""
    return _latest_version()


@router.get("/download")
def download() -> Response:
    """Streams the latest release's Windows installer through this backend
    (see the module docstring for why a private repo needs this instead of
    a direct GitHub link)."""
    try:
        release = _fetch_latest_release()
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=f"GitHub unreachable: {exc}") from exc

    asset = _windows_asset(release)
    if asset is None:
        raise HTTPException(status_code=404, detail="no Windows installer published yet")

    # asset["url"] is the asset's API URL (needs auth + this Accept header
    # to get bytes back) — not asset["browser_download_url"], which 404s
    # for an anonymous request against a private repo.
    req = urllib.request.Request(
        asset["url"], headers=_github_headers(accept="application/octet-stream"))
    try:
        with urllib.request.urlopen(req, timeout=60.0) as resp:
            data = resp.read()
    except urllib.error.HTTPError as exc:
        raise HTTPException(
            status_code=502, detail=f"GitHub asset download failed: {exc.code}") from exc

    return Response(
        content=data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{asset["name"]}"'},
    )
