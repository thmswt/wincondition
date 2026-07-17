"""Comps — reference tier lists, personalized to the logged-in user's own
matches.

Personalization is driven by the authenticated user's *claimed* characters
(`comps.player_profile`/`player_rollups`, backed by `claimed_characters` -
see db/init/12_character_claims.sql) - not a free-text name, so there's
nothing a caller can spoof to see another user's data.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from .. import auth, comps

router = APIRouter(prefix="/comps", tags=["comps"])


@router.get("")
def list_comps(
    bracket: str = "2v2",
    user: auth.User = Depends(auth.get_current_user),
) -> dict:
    """Tier list for `bracket`. If the user has no claimed characters (or
    none appear in their own analyzed matches), the default list with no
    records. Otherwise uses the active claimed character's class-specific
    list (if one exists) and attaches rollups aggregated across every
    claimed character."""
    player_found, player_class, _ = comps.player_profile(user.id)
    rollups: dict[str, dict] = {}
    if player_found:
        rollups = comps.player_rollups(bracket, user.id)

    scope, entries = comps.list_tiers(bracket, player_class if player_found else None)

    rows = []
    for e in entries:
        row = dict(e)
        if player_found:
            rec = rollups.get(e["comp"], {"wins": 0, "losses": 0})
            row["wins"] = rec["wins"]
            row["losses"] = rec["losses"]
        rows.append(row)

    return {
        "bracket": bracket,
        "scope": scope,
        "playerFound": player_found,
        "playerClass": player_class,
        "entries": rows,
    }
