# Statistics — coverage

What **Stage 5** (`analyzer/stats.py: build_stats(replay, engine)`) tallies.
All numbers come straight from the log; nothing is inferred. Output lands under
`statistics` in the ARF document and is included in the LLM context.

> **Read this for coverage.** The bundled sample is a single LD mirror, so the
> tables exercise caster/healer DoT/HoT play but not melee, trinkets, or drinks.

## Tracked statistics

| Key | What | Unit | Source |
|-----|------|------|--------|
| `damageDone` | Damage per player (pets credited to owner as `X (pet)`) | total | `*_DAMAGE`, `DAMAGE_SHIELD/SPLIT` amounts |
| `effectiveHealing` | Healing minus overhealing per player | total | `*_HEAL` `amount − overhealing` |
| `ccApplied` | CC debuffs applied per player | count | `SPELL_AURA_APPLIED` where `spells.cc_info` |
| `interrupts` | Interrupts landed per player | count | `SPELL_INTERRUPT` |
| `dispels` | Dispels/purges performed per player | count | `SPELL_DISPEL`/`SPELL_STOLEN` |
| `cooldownUsage` | `{player: {spell: count}}` — **every** tracked cooldown | count | `engine.cooldowns_used` |
| `cooldownsByCategory` | `{player: {offensive/defensive/cc/utility: count}}` | count | same |
| `buffUptime` | `{player: {buff: pct}}` — % of match a buff was active | percent | aura APPLIED/REMOVED intervals |
| `debuffUptime` | `{player: {debuff: pct}}` — % of match a debuff was on them | percent | same |
| `healerPressure` | `{"friendly"\|"enemy": {player, ccUptimePct, timeBelow50HpPct, interruptsTaken, healingPerSecUnderCc, healingPerSecFree}}` | mixed | `events.py`'s `INTERRUPT` events + per-snapshot `cc`/`hp`, healing tallied by CC state at cast time |
| `totemUptime` | `{player: {totem: pct}}` — % of match each totem was up | percent | `events.py: detect_totems`'s `TOTEM` lifespans |

`build_stats` now takes `arena_events` as a third argument (it needs
`INTERRUPT`/`TOTEM` events, which live in Stage 3, not Stage 2) — both
callers (`analyze.py`, `backend/app/analysis.py`) pass it.

## Notes on the derivations

- **Effective healing** depends on the suffix `overhealing` being read from
  index 2 (the duplicated-amount quirk — see CLAUDE.md). If healing reads as 0,
  that parse is wrong.
- **Cooldown usage** counts *all* tracked cooldowns (including short ones like
  Swiftmend/Feral Charge), unlike the cooldown *timeline* which keeps only
  `is_major_cooldown`. Stats = complete; timeline = readable.
- **Aura uptime** is built from `APPLIED`/`REMOVED` intervals; `REFRESH` and
  `*_DOSE` don't change presence. An aura still up at the player's death (or at
  match end) is closed there. Auras below `_UPTIME_MIN_PCT` (5%) are dropped,
  and **noise auras** (passives, talent procs, pet-owner auras, shapeshift
  forms — `spells.NOISE_AURAS`) are excluded so the metric stays actionable.
- **`healerPressure`**'s healer is picked by effective-healing share (highest
  `heal_eff` on the team), not a class guess — a hybrid class not played as
  the healer won't be misidentified the way `events.py`'s older
  `detect_kill_windows` class-based healer proxy still can be.
  `healingPerSecUnderCc`/`healingPerSecFree` split a player's own effective
  healing by whether *they* (the caster) had an active CC debuff at cast
  time, so a big gap between the two numbers means CC is denying their
  output, not just chip damage on them.
- **`totemUptime`** is built from `TOTEM` lifespans
  (`events.py: detect_totems`), which end at same-elemental-slot replacement,
  owner death, or match end — totems never log their own death even when
  killed by AoE, so an early kill that's never replaced overcounts as "up"
  until one of those three boundaries. This is a real, log-imposed
  limitation, not a bug — see `docs/events.md`.

## Coverage gaps

- **No per-spell damage/healing breakdown** (IMPLEMENTATION.md asks for "damage
  per spell" / a damage timeline). Only per-player totals today.
- **No burst/timeline binning** of damage (e.g. damage per 5s) — needed for the
  burst-window event still on the events.md gap list.
- **No absorb/overkill stats**, no mana-spent / Life-Tap accounting (the latter
  would sharpen the mana-war mistake rule and `rule_low_mana_casting` in
  `mistakes.md`, which only has aggregate %-of-time-critical to work with
  today).
- **Uptime noise list is curated, not exhaustive** — new comps will surface
  passives that need adding to `NOISE_AURAS` (e.g. Mage/Rogue/Shaman procs).
- **`totemUptime` has no "died early" flag** — see the note above; the raw
  percentage can overstate a totem's true survival time.

## Blind spots specific to the sample

- **No trinket / drink** ⇒ those never appear in any stat here.
- **Mirror** ⇒ both sides are caster/healer; melee damage/uptime attribution
  (Mortal Strike, white swings on a warrior, etc.) is untested.
- DoT/HoT uptime is well exercised (Corruption, Curse of Agony, Siphon Life,
  Shadow Embrace, Lifebloom, Regrowth, Soul Link), so that path is trustworthy.
- **`healerPressure`/`totemUptime`** are untested by the bundled sample (no
  Shaman) — verified instead against `backend/uploads/match-20260708-211838-36d3.txt`
  and `match-20260708-211106-a430.txt` (both have a Shaman, on the enemy
  side); real CC-uptime/HP/healing-throughput numbers came back sane on both
  (e.g. one match: friendly healer 15% CC uptime, 381 vs 437 effective
  healing/sec CC'd vs. free).
