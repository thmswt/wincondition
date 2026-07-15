"""Dashboard aggregate endpoint.

Separate from `matches.py`'s list endpoint on purpose: the Dashboard needs a
handful of aggregate numbers (match count, win rate, avg mistakes/game) plus
a short "recent matches" list — not the full match history. Pulling every
match's summary into the browser just to reduce four numbers in JS was the
old approach; this pushes the aggregation down to `store.stats()` instead
(a live SQL aggregate on Postgres, see store_pg.py's docstring for why that
beats a materialized/rollup table at this data volume).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from .. import auth, store

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("")
def dashboard_stats(user: auth.User = Depends(auth.get_current_user)) -> dict:
    """Match count, win/loss/unknown, win rate, avg mistakes/game — this user's own."""
    return store.stats(user.id)
