"""Comps — reference tier lists, personalized once a player is "logged in".

Login is mocked entirely client-side (a toggle + a player name pulled from
match history); this route just takes that name as a query param and derives
what a real login would give us: the player's class (from their own analyzed
matches) and their own win/loss record per comp.
"""

from __future__ import annotations

from fastapi import APIRouter

from .. import comps

router = APIRouter(prefix="/comps", tags=["comps"])


@router.get("")
def list_comps(bracket: str = "2v2", player: str | None = None) -> dict:
    """Tier list for `bracket`. Without `player`, the default list with no
    records. With `player`, uses their class-specific list (if one exists) and
    attaches rollups from their own friendly-side matches - only if that player
    is actually found in analyzed match history."""
    player_found = False
    player_class = None
    rollups: dict[str, dict] = {}
    if player:
        player_found, player_class = comps.player_profile(player)
        if player_found:
            rollups = comps.player_rollups(player, bracket)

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
