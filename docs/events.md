# Arena Event Detection — coverage

What **Stage 3** (`analyzer/events.py`) folds low-level combat-log lines into.
Each detector emits a plain dict with at least `type`, `t` (seconds since gate
open) and `clock` (`m:ss`). These feed the timeline, the mistake rules and the
LLM context.

> **Read this for coverage.** The bundled `logs/WoWCombatLog.txt` is a single
> **LD mirror** (SL Warlock / Resto Druid, both sides). Detectors that rely on
> stuns, melee cleave, PvP-trinket usage, hard-swap bursts, etc. are
> *implemented but unexercised* by that match — see the **Tested in sample**
> column and the gaps section.

## Detected events

| `type` | Trigger (current rule) | Key fields | Tested in sample |
|--------|------------------------|------------|------------------|
| `DEATH` | `UNIT_DIED` on a tracked player | `player`, `team` | ✅ 2 |
| `CC_CHAIN` | ≥2 CC auras applied to the **same player** with ≤`1.5s` gaps (`max_gap`) | `target`, `by[]`, `spells[]`, `duration`, `count` | ✅ 8 |
| `CC_INTO_DR` | A CC aura applied while that DR category is already ≥ half (`level≥1`) | `target`, `source`, `spell`, `category`, `drLevel` | ✅ 40 |
| `CC_INTO_IMMUNITY` | CC cast on a target holding a blocking immunity (Cyclone/Ice Block/Banish/Divine Shield/Cloak/BoP), or a CC logged as `SPELL_MISSED`/IMMUNE. School-aware (Cloak=magic only, BoP=physical only) | `target`, `source`, `team`, `spell`, `immunity` | ✅ 3 |
| `INTERRUPT` | `SPELL_INTERRUPT` | `source`, `target`, `spell`, `interrupted` | ✅ 14 |
| `DISPEL` | `SPELL_DISPEL` / `SPELL_STOLEN`, or a `SPELL_CAST_SUCCESS` of a known dispel on another unit | `source`, `target`, `spell`, `removed` | ✅ 328 |
| `KILL_WINDOW` | A player sits `hp ≤ 30%` (`hp_threshold`) while alive for ≥`1s` | `target`, `team`, `end`, `lowestHp`, `healerCCdAtStart` | ✅ 11 |
| `OUT_OF_MANA` | First snapshot where a living player hits `manaPct ≤ 5` | `player`, `team` | ✅ 4 |
| `COOLDOWN_USED` | `SPELL_CAST_SUCCESS` of a tracked cooldown (`spells.cooldown_info`) | `player`, `team`, `spell`, `category`, `readyAt`, `major` | ✅ many |
| `DRINK_START` / `DRINK_STOP` | `Drink` aura applied / removed | `player` | ❌ 0 (see note) |
| `TRINKET_USED` | `SPELL_CAST_SUCCESS`/`AURA_APPLIED` of a PvP trinket / WotF (`spells.is_trinket`/`TRINKET_SPELL_IDS`) | `player`, `team`, `spell` | ❌ 0 (see note) |
| `TOTEM` | Totem drop -> replacement (same elemental slot)/owner-death/match-end lifespan (`detect_totems`) | `player`, `team`, `totem`, `end`, `endReason` | ✅ 50 (Shaman corpus) |
| `TREMOR_CLEANSE` | A `ccKind=="fear"` debuff removed within `6s` (`_TREMOR_EARLY_REMOVAL_WINDOW`) of applying while the target's team had a `TOTEM` "Tremor Totem" up | `team`, `target`, `spell`, `shaman`, `removedAfter` | ✅ 1 (Intimidating Shout cleansed 1.8s after landing) |
| `TREMOR_MISSED` | A `ccKind=="fear"` debuff landed while that team's Shaman was alive, uncontrolled, and had **no** Tremor Totem up at all | `team`, `target`, `spell`, `shaman` | ✅ 3 |
| `LOS_BLOCKED` | `SPELL_CAST_FAILED` with reason `"Target not in line of sight"` (`detect_los_blocks`) - the log never carries a target for this event, only who got blocked | `player`, `team`, `spell` | ✅ 69 (single match) |

`DISPEL` also carries `removedCooldown` (true when the dispelled aura is a
cooldown buff per `spells.is_cooldown_buff`).

### Dedicated timelines (Stage 5, `context.py`)
To keep the narrative `importantEvents` readable on a 25-minute match, two
high-volume tracks are emitted separately in the coaching context:

- **`cooldownTimeline`** — chronological *notable* cooldown uses (both teams).
  "Notable" = `spells.is_major_cooldown`: offensive CDs, or CD ≥ 45s. This
  excludes recurring shorts (Shadow Ward 30s, Howl 40s, Spell Lock 24s,
  Swiftmend 15s) which would otherwise flood the timeline. *(46 in sample.)*
- **`purgeTimeline`** — dispels/purges that removed a **cooldown buff**
  (`DISPEL` with `removedCooldown`). Each entry includes `otherBuffs`: the other
  dispellable buffs active on the target at that instant (forms/tracking/stealth
  excluded via `spells.is_dispellable_buff`), so a coach can see whether the
  cooldown was naked (high purge risk) or buffered by other buffs that dilute
  the purge. *(3 in sample: felhunters eating Barkskin — still purged even with
  2-3 other buffs up.)*

Totems, Tremor interactions and LoS blocks are not given their own dedicated
timeline the way cooldowns/purges are - they're high-frequency in a
different way (a match can log dozens of totem drops or LoS-failed casts),
so they're aggregated straight into `statistics.totemUptime` (Stage 5,
`stats.py`) and `positivePlays`/`mistakes` (`context.py`/`mistakes.py`)
instead of surfacing as a raw per-event track. `context.py`'s
`_timeline_worthy` excludes all four types (`TOTEM`, `TREMOR_CLEANSE`,
`TREMOR_MISSED`, `LOS_BLOCKED`) from `importantEvents` for the same reason
`COOLDOWN_USED` is excluded.

## How the inputs are derived

- **CC categories & DR** come from `spells.cc_info` (backed by
  `reference/spells.json`'s `cc`/`ccKind`/`drCategory` fields: `fear`,
  `horror`, `cyclone`, `banish`, `incapacitate`, `root`, `stun`, `silence` -
  note `fear` and `horror` are separate DR categories in TBC and don't share
  DR, which matters for `TREMOR_CLEANSE`/`TREMOR_MISSED` below). DR level is
  tracked in the state engine: `full → half → quarter → immune`, window
  `18s` (`spells.DR_RESET_SECONDS`), counted per `(target, dr_category)`.
- **`healerCCdAtStart`** = at the window's first snapshot, that team's healer
  (class in DRUID/PRIEST/PALADIN/SHAMAN) has an active CC debuff.
- **Cooldown tracking** comes from `spells.cooldown_info` (also backed by
  `reference/spells.json`'s `cooldownCategory`/`cooldown` fields), not a
  hardcoded table.
- **Totem lifespans** (`detect_totems`) are bounded by same-elemental-slot
  replacement (`spells.TOTEM_SLOTS` - a fixed TBC mechanic, not curated
  classification data), owner death, or match end, since totems never log
  their own death (`UNIT_DIED` never fires for a `Creature-*` totem GUID,
  confirmed empty across every sample log) even when killed by cleave/AoE. A
  totem killed early and never replaced therefore reports as "up" until the
  owner dies or the match ends - a real overcount the log gives no way to
  correct.
- **Tremor cleanse/miss** (`detect_tremor_interactions`) is inferred, not
  logged directly: a `ccKind=="fear"` debuff removed within `6s` of applying
  while a same-team Tremor Totem was up is credited as a cleanse. `Death
  Coil` is a `ccKind=="horror"` Horrify effect in this DB, not `fear`, and is
  deliberately excluded - verified against live TBC Tremor Totem mechanics
  (cleanses Fear/Charm/Sleep only, not Horrify) via Wowhead/Warcraft Tavern.
- **LoS blocks** (`detect_los_blocks`) match `SPELL_CAST_FAILED` reason
  `"Target not in line of sight"` exactly - the actual string in this
  client, confirmed by a full frequency count of every `SPELL_CAST_FAILED`
  reason across every sample log (3495 hits); an earlier research pass had
  guessed `"Line of sight"`, which never appears anywhere.
- **Mana / HP / position** read from the advanced block; HP is a percentage.
- Events are sorted by `(t, type)` before `clock` is attached.

## Not yet detected (gaps vs IMPLEMENTATION.md)

These are named in `IMPLEMENTATION.md` Stage 3 but **not implemented yet**:

- **Burst Windows** — a *generic* overlap-of-offensive-cooldowns event still
  doesn't exist. `rule_stationary_during_enemy_burst` (`mistakes.py`) builds
  a narrower version scoped to `spells.is_burst` raid-wide cooldowns
  (Bloodlust/Heroism-type) directly inside the rule rather than as its own
  Stage 3 event - no windowing/binning of raw damage exists in `stats.py`.
- **Defensive trades as a sequence** — partially addressed, but *not* as a
  Stage 3 event: `mistakes.py: rule_no_defensive_response` and
  `context.py: build_positive_plays` each independently pair a friendly
  `TRINKET_USED`/defensive-category `COOLDOWN_USED` against a same-target
  major enemy offensive/CC cooldown within 4s (miss vs. credit). This is a
  Stage 4/5 correlation over existing events, not a new arena-event type -
  a real `DEFENSIVE_RESPONSE` event (as `IMPLEMENTATION.md` originally
  specified) would let both consumers share one pass instead of duplicating
  the pairing logic.
- **Crowd-control opportunities** — e.g. "enemy trinket down + fear DR fresh +
  no defensive ⇒ go". We track the ingredients (DR, trinket, defensives) but
  don't synthesise the opportunity event.
- **Positioning events** — partially addressed: `LOS_BLOCKED` is now a real,
  log-native reactive signal (a cast literally failed to LoS). Overextension,
  "stacked for Nova"-style proactive pillar usage, and double-fear setups
  still have no positional/geometry model - raw x/y *are* captured in
  snapshots, but there's no per-map terrain data to test them against, and
  `SPELL_CAST_FAILED` never carries a target GUID so LoS can't be resolved
  to a specific victim either.

## Coverage blind spots specific to the sample match

Because it's an LD mirror, the following code paths got **no real data** from
the single bundled sample log. Cross-checked against the wider corpus under
`backend/uploads/` (30+ matches, varied comps) since:

- **Stuns / roots / incapacitates** (`stun`, `root`, `incapacitate` DR groups) —
  no Cheap Shot/Kidney/Bash-stun/Poly/Sap in the *sample*, but these do appear
  in the wider corpus (e.g. warrior/rogue comps); not re-audited row-by-row.
- **PvP trinket / WotF detection** — `detect_trinkets` does fire on "Will of
  the Forsaken" in the wider corpus (9 hits), but that's only one of several
  cases `is_trinket` needs to cover; no item-based trinket (Insignia/Medallion/
  etc.) has appeared in any log yet. Keep gathering data before calling this
  one verified.
- **Drink detection** — every `"Drink"` occurrence across every log so far
  (sample + corpus) is a `SPELL_CAST_FAILED`, never a successful
  `SPELL_AURA_APPLIED`. Keep gathering data to figure out the right way to
  actually exercise this detector.
- **Cross-team asymmetry** — both comps identical in the sample, so detector
  behaviour on melee vs caster, healer vs DPS targeting, etc. is untested by
  that log alone (the wider corpus does have asymmetric comps).

Get logs from RMP / WoW-cleave / hunter / paladin comps to exercise these
further, and an item-based PvP trinket pop to close the last `is_trinket` gap.

## Totem / Tremor / LoS — verified separately against Shaman matches

`logs/WoWCombatLog.txt` (the LD mirror) has no Shaman, so `TOTEM`/
`TREMOR_CLEANSE`/`TREMOR_MISSED` were verified against
`backend/uploads/match-20260708-211838-36d3.txt` and
`match-20260708-211106-a430.txt` instead (both have a Shaman on the enemy
side). Confirmed: totem lifespans correctly track up to 4 concurrent
elemental slots with same-slot replacement (e.g. Grounding Totem replaced by
Earthbind Totem on the Earth slot), and one real `TREMOR_CLEANSE` fired
correctly (an Intimidating Shout fear removed 1.8s after landing while a
Tremor Totem was up). `LOS_BLOCKED` fired on all three sample logs (69 hits
on the LD mirror alone) with no false crashes.

Not yet verified on any available log: `TREMOR_CLEANSE`/`TREMOR_MISSED` with
the Shaman on the **friendly** side (the consumer filtering in
`mistakes.py`/`context.py` is symmetric code, so this should work
identically, but hasn't been observed end-to-end on real friendly-Shaman
data).
