"""Comps — reference tier lists, personalized to the logged-in user's own
matches.

`player` is a WoW character name (e.g. `users.display_name`, if set at
signup) - a separate, pre-existing concept from account login, kept out of
the schema. This route derives the player's class (from their own analyzed
matches) and their own win/loss record per comp, scoped to the authenticated
user's matches only (Phase A multi-tenancy) - a stranger's typed-in name must
never surface another user's private match data.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from .. import auth, comps

router = APIRouter(prefix="/comps", tags=["comps"])


@router.get("")
def list_comps(
    bracket: str = "2v2", player: str | None = None,
    user: auth.User = Depends(auth.get_current_user),
) -> dict:
    """Tier list for `bracket`. Without `player`, the default list with no
    records. With `player`, uses their class-specific list (if one exists) and
    attaches rollups from their own friendly-side matches - only if that player
    is actually found in the authenticated user's own analyzed match history."""
    player_found = False
    player_class = None
    rollups: dict[str, dict] = {}
    if player:
        player_found, player_class, _ = comps.player_profile(player, user.id)
        if player_found:
            rollups = comps.player_rollups(player, bracket, user.id)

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
        "player": player,
        "playerFound": player_found,
        "playerClass": player_class,
        "entries": rows,
    }
