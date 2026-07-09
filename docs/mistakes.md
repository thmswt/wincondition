# Mistake Detection — coverage

What **Stage 4** (`analyzer/mistakes.py`) flags, deterministically. Mistakes are
never produced by the LLM. Each rule emits a mistake with `category`,
`severity` (`low`/`medium`/`high`), `confidence` (0–1), `t`/`clock`, optional
`player`, a human `reason`, and `evidence` (the arena events / facts behind it).

By default rules judge the **friendly** team (the player being coached); enemy
state is only read for context (e.g. a missed kill window).

> **Read this for coverage.** `db/files/mistakes/mistakes.md` is the canonical
> mistake *taxonomy* (54 named mistake types across 12 categories, also served
> to the UI at Brain > Common Mistakes / `GET /brain/mistakes`) — the reference
> this file measures the actual rule-based *detector* against. 29 rules are
> implemented, covering 20 taxonomy entries exactly plus 5 partially; the rest
> are documented below with why they aren't (yet) a clean deterministic rule.
> `COVERAGE_GAPS.md` (repo root) tracks the original ask and per-item research
> that produced the 9 newest rules below.

## Implemented rules

| Rule (fn) | Category | Trigger | Severity / Conf | Taxonomy entry | Tested in sample |
|-----------|----------|---------|-----------------|----------------|------------------|
| `rule_cc_into_immunity` | Mechanical | Friendly CC cast on a target **immune** to it (Cyclone/Ice Block/Banish/Divine Shield/Cloak/BoP, or logged IMMUNE); school-aware; aggregated per `(player, immunity)` | high / `0.85` | — (beyond the taxonomy; a stronger mechanical check than "Low Value CC") | ✅ (Fear into Cyclone, +1 immune) |
| `rule_cc_into_dr` | Mechanical | Friendly CC applied at **quarter/immune** DR; aggregated per `(player, dr_category)` | high if any immune else medium / `0.80` | DR Mismanagement | ✅ (fear ×5, cyclone ×2) |
| `rule_broke_own_cc` | Mechanical | Friendly `SPELL_AURA_BROKEN(_SPELL)` where the broken aura is a CC | medium / `0.70` | Broken Crowd Control | ⚠️ active, didn't fire (2 break events weren't friendly-CC) |
| `rule_wasted_trinket` | Defensive | Friendly `TRINKET_USED` at `hp ≥ 70%` with no CC, **or** while the active CC was already DR-reduced (half/quarter) | medium / `0.4-0.45` | Wasted PvP Trinket | ❌ no trinket popped |
| `rule_late_trinket` | Defensive | Friendly `TRINKET_USED` within 3s of that player's own death | high / `0.55` | Late PvP Trinket | ❌ no trinket popped |
| `rule_missed_trinket` | Defensive | Friendly death while under CC with trinket available (off the 120s CD) and never used | high / `0.6` | Missed Trinket | ✅ (Ålfa died feared, trinket never used) |
| `rule_defensive_cooldown_overlap` | Defensive | 2+ defensive-category cooldowns (trinket included) by the same player within 4s | high / `0.55` | Defensive Cooldown Overlap | ❌ no overlap this match |
| `rule_wasted_defensive_cooldown` | Defensive | Defensive-category cooldown used at `hp ≥ 80%` with no active CC; aggregated per player | medium / `0.45` | Wasted Defensive Cooldown | ✅ (Bravo Shadow Ward ×4, Ålfa Nature's Grasp ×1) |
| `rule_late_defensive_cooldown` | Defensive | Defensive-category cooldown used within 2s of that player's death | high / `0.55` | Late Defensive Cooldown | ❌ no death that close to a defensive |
| `rule_unused_defensive_cooldown` | Defensive | Died having never used any defensive-category spell from their class kit | high / `0.5` | Unused Defensive Cooldown | ❌ (Ålfa did use Barkskin) |
| `rule_missed_kill_window` | Offensive | Enemy `KILL_WINDOW` with `healerCCdAtStart` **and** `lowestHp ≤ 25%`, and no enemy death within `[t, end+3s]` | high / `0.50` | Missed Kill Window | ❌ no qualifying window |
| `rule_offensive_into_defensives` | Offensive | Friendly major offensive cooldown while any enemy has an active immunity/cooldown-buff (team-wide proxy — cooldown events carry no exact cast target); aggregated per player | medium / `0.4` | Offensive Cooldown Into Defensives | ❌ no qualifying overlap |
| `rule_missed_offensive_cooldown` | Offensive | `KILL_WINDOW` (`healerCCdAtStart`, `lowestHp ≤ 30`) with no friendly offensive cooldown used during it | medium / `0.45` | Missed Offensive Cooldown | ❌ no qualifying window |
| `rule_missed_cross_cc` | Offensive | `KILL_WINDOW` (`lowestHp ≤ 30`) where the target's teammate(s) had zero active CC | medium / `0.4` | Missed Cross CC | ❌ no qualifying window |
| `rule_missed_interrupt` | Mechanical | Enemy cast of an `important`-flagged spell with real cast time completed while a friendly's interrupt was off CD; **excludes Warlock** (Spell Lock is pet-cast, not attributable to the player); aggregated per player | medium / `0.4` | Missed Interrupt | ❌ (Druid has no interrupt in TBC; Warlock excluded) |
| `rule_stacked_positioning` | Positioning | An **enemy**-sourced AoE debuff landed on 2+ friendly targets in the same second (exact log match, not a distance heuristic) | medium / `0.55` | Stacked Positioning | ✅ (Howl of Terror hit both friendlies) |
| `rule_missed_debuff_awareness` | Defensive | A Magic-dispellable debuff sat on a friendly ≥8s before being removed, given the team has dispel access; aggregated per player | medium / `0.35` | Missed Debuff Awareness | ❌ no qualifying long-held debuff |
| `rule_wrong_defensive_priority` | Defensive | A school-specific defensive (immunity scope magic/physical) used while all damage in the next 3s was the *other* school; aggregated per player | medium / `0.4` | Wrong Defensive Priority | ❌ no qualifying mismatch |
| `rule_energy_capping` | Resource | Rogue energy ≥95% for ≥4s continuous stretches; aggregated per player across the match | low / `0.4` | Energy Capping | ❌ no Rogue in sample |
| `rule_mana_war` | Resource | We lost (`winner==Enemy`) **and** friendly avg `manaPct` over the 120s before the first death is `>12` points below the enemy's | high / `0.60` | Poor Mana Conservation (🟡 team-wide, not per-player) | ⚠️ active, didn't fire (mana was even — true mirror) |
| `rule_low_mana_casting` | Resource | Non-Warlock friendly spent ≥20% of their alive time below 10% mana (aggregate %, not per-cast — Warlocks excluded, see note below) | low / `0.35` | Poor Mana Conservation (🟡 adds the per-player half) | ❌ no qualifying player |
| `rule_missed_drink_opportunity` | Resource | Sustained (≥6s) low mana (`<30%`) in a genuine out-of-combat lull (no damage dealt/taken, via shared `_combat_buckets`) with no drink started | low / `0.35` | Missed Drink Opportunity | ✅ (Shaman corpus) |
| `rule_off_target_during_kill_window` | Offensive | Enemy `KILL_WINDOW` (`lowestHp ≤ 35`) where friendly damage in `[t, end]` puts `<50%` on the endangered target | medium / `0.35` | Wrong Kill Target / Failed Target Swap (🟡 damage-split proxy, not continuous target-tracking) | ✅ (Shaman corpus, ×2) |
| `rule_no_defensive_response` | Defensive | Friendly took a major enemy offensive/CC cooldown (aimed, `target` field) with no defensive/trinket use on that player within 4s; aggregated per player | medium / `0.35` | Failed Cooldown Trade | ✅ (all 3 sample logs) |
| `rule_unanswered_danger_window` | Defensive | Friendly `KILL_WINDOW` (`lowestHp ≤ 25`) with no defensive/trinket used during it and no death soon after (death cases are covered by the existing defensive-cooldown rules) | medium/high / `0.4` | — (friendly-side complement of Missed Kill Window; beyond the taxonomy) | ✅ (2 of 3 sample logs) |
| `rule_missed_tremor_totem` | Defensive | Friendly took a true `ccKind=="fear"` CC (never Death Coil - see `events.md`) while the friendly Shaman was alive/uncontrolled and no Tremor Totem was up; aggregated per shaman, needs ≥2 | low / `0.3` | Failed Totem Priority (🟡 Tremor only, not Grounding) | ✅ (`TREMOR_MISSED` verified on the Shaman corpus, though as `team=="enemy"` in the two available matches — the friendly-side filter is symmetric code, unverified end-to-end on a friendly-Shaman log) |
| `rule_missed_restealth_opportunity` | Mechanical | Friendly Rogue stayed revealed ≥8s in a genuine out-of-combat lull without restealthing | low / `0.3` | — (no restealth entry in the taxonomy; beyond it) | ❌ no Rogue in any sample log |
| `rule_stationary_during_enemy_burst` | Positioning | Friendly moved `<6` yards over a `≥6s` enemy `spells.is_burst` window, not rooted; excludes the friendly healer (by effective-healing share) since holding a chokepoint is often correct | low / `0.25` | — (beyond the taxonomy; adjacent to Overextended/Poor Offensive Position) | ❌ no qualifying window fired on any sample log |
| `rule_frequently_los_blocked` | Positioning | Friendly had ≥8 `SPELL_CAST_FAILED("Target not in line of sight")` casts; aggregated per player, names the most-blocked spell | low / `0.3` | Out of Line of Sight (🟡 reactive-cast proxy, not "unreachable by healer") | ✅ (69x on the LD mirror, 14x on one Shaman match) |

Sorting: by descending severity, then confidence, then time.

### Design rule: no spam
Half-DR re-applications are *normal* CC chaining (you re-fear as DR decays), so
`rule_cc_into_dr` **ignores half DR** and **aggregates** repeats into a single
finding. This deliberately avoids the failure mode of the reference
`ArenaReplay.lua` analysis (dozens of trivial lines). Hold this bar for new
rules: prefer one well-evidenced finding over many shallow ones.

This bar caught a real bug during development: the first cut of
`rule_wasted_defensive_cooldown` emitted one finding *per use*, and against
the sample log that meant 4 separate "Wasted Defensive Cooldown" lines for the
same player using the same spell. Fixed by aggregating per player (matching
`rule_cc_into_dr`'s pattern) — the same fix was applied to
`rule_offensive_into_defensives`, `rule_wrong_defensive_priority` and
`rule_missed_debuff_awareness` before they ever shipped.

A related trap: a first cut of a "Wasted Interrupt" rule (low-value cast
interrupted) used spells.json's `important` flag to decide "low-value" — but
that flag is curated for a different purpose (general coaching relevance, not
"is this worth interrupting") and flagged a real interrupt (Drain Life,
`important: false`) as wasted, directly contradicting `context.py`'s
`build_positive_plays`, which already logs every successful friendly
interrupt as a good play. Rather than ship a rule two parts of the same
coaching report disagree on, it was dropped - see the taxonomy coverage table
below (Wasted Interrupt).

A third trap, caught during the `rule_low_mana_casting` build: the first cut
flagged *every* cast made below 10% mana, one finding per cast. Against a
real Warlock log that produced 140 near-duplicate findings — because the
single biggest offender was **Life Tap**, cast repeatedly at 3-7% mana. That's
backwards: Life Tap is the *fix* for low mana (burns health to restore it),
and TBC Warlocks intentionally run near-empty mana between taps as their
normal PvP rotation, not a mistake. The lesson generalizes: a per-cast
resource-threshold rule needs to know whether the very spell being cast is
the player's own mana-return tool before flagging it, and a class whose kit
runs that way by design (Warlock/Life Tap) may need excluding outright rather
than special-cased per spell. Fixed by aggregating to one
%-of-time-critical finding per player and excluding Warlocks entirely.

## Coverage vs the Common Mistakes taxonomy (`db/files/mistakes/mistakes.md`)

Legend: ✅ implemented · 🟡 partial · ❌ not yet, with why.

**1. Cooldown Management**
- ✅ Wasted PvP Trinket, Late PvP Trinket, Missed Trinket
- ✅ Defensive Cooldown Overlap, Wasted Defensive Cooldown, Late Defensive
  Cooldown, Unused Defensive Cooldown
- ✅ Offensive Cooldown Into Defensives, Missed Offensive Cooldown

**2. Kill Window Mistakes**
- ✅ Missed Kill Window
- 🟡 Failed Target Swap, Wrong Kill Target — `rule_off_target_during_kill_window`
  covers the damage-attribution version (a real kill window open, but most
  friendly damage went elsewhere) without a continuous target-focus model.
  It can say "damage was split" but not *why* (a legitimate forced swap onto
  a healer vs. genuinely uncoordinated targeting look identical from damage
  alone).
- ❌ Tunnel Vision — still needs a "who is being targeted right now" model
  sustained *outside* kill windows too. The log gives per-cast targets but
  nothing tracks a continuous target-focus timeline yet; building one is a
  Stage 2/3 feature in its own right, not a Stage 4 rule.

**3. Crowd Control**
- ✅ Broken Crowd Control, DR Mismanagement, Missed Cross CC
- ❌ CC Overlap — redundant with `rule_cc_into_dr`'s signal in most real
  cases (two friendly CCs landing close together on the same target already
  shows up there); a separate rule risks double-reporting the same evidence.
- ❌ Low Value CC — "strategic value" has no deterministic signal without a
  pressure/kill-window correlation model precise enough to avoid false
  positives; deferred rather than guessed at.

**4. Interrupts**
- ✅ Missed Interrupt
- ❌ Wasted Interrupt — attempted and reverted; see the design-rule note
  above. Needs a spells.json field purpose-built for "interrupt value"
  (distinct from `important`), which is a curation task, not a rule bug.
- ❌ Interrupt Overlap — a second interrupt on an already-interrupted cast
  rarely produces its own log line (there's nothing left to interrupt), so
  the signal is too unreliable to build on.

**5. Positioning**
- ✅ Stacked Positioning
- 🟡 Out of Line of Sight — `rule_frequently_los_blocked` +
  `positivePlays`' "Held line of sight against X" credit are both real,
  log-native signals now (`SPELL_CAST_FAILED("Target not in line of sight")`),
  but the log never carries a target for that event, so this reports "X's
  casts kept failing to LoS," not "X became unreachable by their healer"
  specifically - the taxonomy's exact framing needs a target, which isn't
  available.
- ❌ Poor Pillar Usage — the positive half exists (holding LoS is credited),
  but detecting a *missed* opportunity to break LoS still needs real
  map/pillar geometry; x/y are logged but there's no terrain model to test
  proactive positioning against.
- ❌ Overextended, Poor Offensive Position — x/y exist, but without a
  calibrated per-map scale a "too far apart" threshold is a guess; flagged as
  a future data need rather than shipped as a noisy heuristic.
  `rule_stationary_during_enemy_burst` is adjacent (it does use x/y over
  time) but answers a different question ("did you move at all") and is
  itself beyond the taxonomy, not a Poor Offensive Position detector.

**6. Healer Mistakes**
- 🟡 Poor Mana Conservation — `rule_mana_war` covers the team-wide version
  (decisive attrition loss); `rule_low_mana_casting` adds a per-player
  chronic-shortfall signal (%-of-time below 10% mana, Warlock-excluded - see
  the "no spam" lesson above), but neither is a full per-player conservation
  model (no mana-spent-per-cast accounting yet).
- ✅ Missed Drink Opportunity — `rule_missed_drink_opportunity`, gated on a
  genuine out-of-combat lull (shared `_combat_buckets` helper, also used by
  the restealth rule).
- ❌ Unsafe Drink Attempt — the inverse case (drinking *into* danger); no
  rule built, `DRINK_START` timing vs. incoming-danger correlation not done.
- ❌ Excessive Mana Usage — no baseline of "normal" mana burn rate to compare
  against without calibrating across many matches first.
- ❌ Healer Crowd Controlled Too Easily — still overlaps with
  `rule_missed_trinket`'s evidence; `stats.py`'s new `healerPressure`
  (`ccUptimePct`, `timeBelow50HpPct`, `interruptsTaken`,
  `healingPerSecUnderCc` vs. `healingPerSecFree`) now gives this a
  quantitative basis, but a dedicated threshold-based rule hasn't been built
  on top of it yet.

**7. Damage**
- ❌ Low Pressure, Poor Target Uptime, Chasing Too Long — all need either a
  DPS-uptime baseline (calibration across many matches) or a target-tracking
  model (see Kill Window Mistakes above); neither exists yet.
- ❌ Burst Without Setup — deferred; a precise version needs the same
  target-aware CC correlation the target-tracking gap blocks elsewhere.

**8. Resource Management**
- ✅ Energy Capping
- ❌ Rage Starvation — rage naturally sits near zero out of combat, so a
  "starved" threshold would false-positive constantly without a
  combat-activity gate more precise than what's modeled today.
- ❌ Mana Burned Excessively — Mana Burn's mana-loss isn't tracked as its own
  event distinct from ordinary damage/resource ticks.
- ❌ Poor Cooldown Economy — too abstract for one deterministic rule; this is
  closer to a Stage 6 coaching narrative synthesized from several other
  findings than a single detectable pattern.

**9. Matchup Knowledge**
- ✅ Wrong Defensive Priority
- ❌ Ignored Win Condition, Ignored Lose Condition — these need the comp's
  matchup knowledge (win/lose condition text) cross-referenced with how the
  match played out; that's exactly what `coachingContext.matchupKnowledge` +
  Stage 6's LLM layer is for, not a Stage 4 rule re-deriving strategy.
- ✅ Failed Cooldown Trade — `rule_no_defensive_response` (the miss) +
  `build_positive_plays`' defensive-trade credit (the hit), pairing a major
  enemy offensive/CC cooldown aimed at a friendly against that player's
  defensive/trinket use within 4s. Aimed-cooldown proxy only: it confirms
  *some* defensive answered, not that it was the objectively correct one for
  that specific threat.

**10. Awareness**
- ✅ Missed Debuff Awareness
- 🟡 Failed Totem Priority — `rule_missed_tremor_totem` covers "Ignored
  Tremor Totem" specifically (the taxonomy's own example); "Ignored
  Grounding Totem" isn't correlated to anything yet, though
  `statistics.totemUptime` now tracks Grounding Totem's raw uptime as a
  building block.
- ❌ Failed Pet Management — pets (as opposed to totems, which now have
  their own `TOTEM` lifecycle via `detect_totems`) still aren't modeled as
  their own tracked units beyond `replay.pet_owner`'s ownership mapping;
  needs real pet-state instrumentation before this rule is possible.
- ❌ Missed Buff Awareness — "ignored" implies a specific expected
  counter-play per buff (Power Infusion vs. Bloodlust want different
  responses); no clean generic signal without that per-buff knowledge.

**11. Team Coordination**
- 🟡 Poor Defensive Coordination — `rule_defensive_cooldown_overlap` covers
  the same-player case; a cross-player "uncoordinated between two people"
  version needs target-awareness to say whether the overlap was actually
  unnecessary.
- ❌ Poor Offensive Coordination — needs the target-tracking model (see Kill
  Window Mistakes).
- ❌ Missed Follow-up — overlaps with `rule_missed_cross_cc`'s evidence in
  practice (a kill window with an uncontrolled support player *is* a missed
  follow-up); kept as one rule rather than two reporting the same thing.
- ❌ Communication Breakdown — no deterministic signal for this at all; it's
  an inference about intent, which Stage 4 explicitly doesn't do.

**12. Tempo**
- ❌ Lost Tempo, Failed Reset, Passive Play — all three are meta-level
  judgments ("should have disengaged", "let them recover") that need either a
  DPS-pressure baseline or synthesizing several other findings together —
  Stage 6 coaching-narrative territory, not a single Stage 4 rule.

## Blind spots specific to the sample

- **No stuns/poly/sap** in an LD mirror ⇒ stun/incapacitate DR-misuse and the
  classic "trinket the stun" defensive logic are untested.
- **No trinket fired** ⇒ `rule_wasted_trinket`/`rule_late_trinket` never ran
  end-to-end; only `rule_missed_trinket` (which needs an *unused* trinket)
  had a qualifying case.
- **No Rogue in the comp** ⇒ `rule_energy_capping` untested.
- **Druid has no interrupt in TBC, Warlock's is pet-cast (excluded)** ⇒
  `rule_missed_interrupt` had no eligible interrupter this match.
- **Mirror match** ⇒ `rule_mana_war` correctly stayed silent (mana was even);
  needs a lopsided drain game to confirm the firing path.
- Confidence values for every heuristic rule are estimates pending more
  matches to calibrate — this now includes all 27 rules added since the
  original two (29 total).
- **No Rogue in any sample log** (bundled or corpus) ⇒
  `rule_missed_restealth_opportunity` has never fired end-to-end; only
  `rule_energy_capping`'s existing "no Rogue" gap is shared.
- **No friendly Shaman in either Shaman-corpus match** (both have the Shaman
  on the enemy side) ⇒ `rule_missed_tremor_totem` is implemented and its
  underlying `TREMOR_MISSED`/`TREMOR_CLEANSE` events verified correct on
  real data (see `docs/events.md`), but the friendly-team mistake path
  itself is unexercised — the filtering code is identical either way, just
  unobserved on a friendly-Shaman log.
- **`rule_stationary_during_enemy_burst` never fired** on any of the 3
  sample logs — either no qualifying ≥6s enemy-burst window existed, players
  moved enough, or the healer-exclusion correctly suppressed it. Deliberately
  conservative by design (see its docstring), so a quiet result here isn't
  itself a red flag, but it also means the rule's true positive rate is
  still unverified.

## Adding a rule (checklist)
1. Derive only from `arena_events` / `engine` state — never re-walk intent.
2. Set a real `category`, `severity`, `confidence`, and attach `evidence`.
3. Aggregate repeats; don't emit one mistake per tick or per identical use —
   see the "no spam" note above for a real example of this catching a bug.
4. Lower confidence for heuristics so the coaching layer can weight honestly.
5. Check `db/files/mistakes/mistakes.md` first — if the mistake you're adding
   already has a name and definition there, use it verbatim (title, category)
   so the rule-based detector and the reference taxonomy stay one vocabulary.
6. Before trusting a spells.json flag for a new purpose (e.g. reusing
   `important` for "worth interrupting"), check what it was actually curated
   for — see the Wasted Interrupt note above for what happens when a flag's
   real meaning doesn't match the new use.
