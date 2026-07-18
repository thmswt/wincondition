"""WinCondition analyzer — the deterministic offline pipeline.

Converts a raw WoW (TBC Classic, advanced logging) combat log into the
versioned Arena Replay Format (ARF). The pipeline mirrors IMPLEMENTATION.md:

    Combat Log
      -> Stage 1  parser.py    raw replay events (nothing inferred)
      -> Stage 2  state.py     Arena State Engine + 1s snapshots
      -> Stage 3  events.py    meaningful arena events (CC chains, bursts, ...)
      -> Stage 4  mistakes.py  rule-based mistake detection
      -> Stage 5  context.py   coaching context + LLM prompt
      -> Stage 6  (LLM)        prompt is built here; the call is left to a caller

The raw combat log is the immutable source of truth. Every later stage only
*derives* from it. The LLM never sees the raw log — only the structured
context built in Stage 5.
"""

# 1.1 — added metadata.date / metadata.time (backwards compatible additions).
# 1.2 — added castTimeline (full per-player SPELL_CAST_SUCCESS timeline).
# 1.3 — added snapshot.powerType (mana/rage/energy, follows druid form).
# 1.4 — added snapshot.stacks (aura stack counts) and castTimeline[].target.
# 1.5 — added roster player.leftAt (voluntary arena departure: /afk or the
#        minimap "Leave Battleground" button, detected as go-silent-without-
#        dying); winner determination now also accounts for concessions.
# 1.6 — added metadata.matchKey (stable identity key from gate-open timestamp
#        + roster GUIDs), used to detect an already-imported match on
#        re-upload or live-watcher restart.
# 1.7 — added roster player.server (realm, parsed off the "Name-Realm[-Region]"
#        the log carries for cross-realm arenas; null when the log has no
#        realm suffix).
# 1.8 — added roster player.spec (best-effort spec inference from
#        spec-signature casts/auras, first-hit-wins, mirrors class
#        inference); mistakes.py's cooldown-kit rules now narrow by spec
#        when known.
# 1.9 — added roster player.faction/.race and metadata.matchType/mmr/
#        enemyMmr/rating/ratingDelta, from the optional ArenaAnalytics addon
#        SavedVariables data source (analyzer/arena_analytics.py) - none of
#        this is derivable from the combat log itself. Null unless the
#        ArenaAnalytics path is configured and this match correlates
#        confidently against a recorded entry.
ARF_VERSION = "1.9"
