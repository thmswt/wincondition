# Positive Play Detection — coverage

What **Stage 5** (`analyzer/context.py: build_positive_plays`) credits as good
play by the **friendly** team. Positives are the mirror of mistakes: deterministic,
derived only from already-detected arena events, and fed to the LLM as
`positivePlays`. Each is `{t, clock, text}`.

> **Read this for coverage.** Positives were originally a thin layer over four
> arena-event types; three more sources were added since (defensive trades,
> Tremor cleanses, held LoS). The bundled sample is an LD mirror, so only
> CC-chain, interrupt and held-LoS positives actually appear in it — the rest
> were verified against the Shaman corpus (see below).

## Detected positives

| Source | Condition | Output text | Tested in sample |
|--------|-----------|-------------|------------------|
| `TRINKET_USED` (enemy) | enemy popped a PvP trinket / WotF | `Forced <enemy>'s <spell>` | ❌ (no enemy trinket) |
| `CC_CHAIN` | chain whose `by[]` includes a friendly player and `count ≥ 2` | `Cross CC on <target>: <spell> -> <spell>` | ✅ |
| `INTERRUPT` | interrupt whose `source` is friendly | `<src> interrupted <cast> on <target>` | ✅ |
| `DRINK_STOP` (enemy) | an enemy's `Drink` aura ended (pressured off drink) | `Stopped <enemy>'s drink` | ❌ (no drink seen) |
| `COOLDOWN_USED` (enemy, major, offensive/cc, aimed) + friendly response | a friendly defensive/trinket answered a major enemy cooldown aimed at them within 4s | `<friendly> traded a defensive for <enemy>'s <spell>` | ✅ (`Ålfa traded a defensive for Uniform's Bash`, Shaman-corpus match) |
| `TREMOR_CLEANSE` (friendly) | a true Fear-mechanic CC was cleansed by a friendly Tremor Totem | `<shaman>'s Tremor Totem cleansed <spell> off <target>` | ❌ not yet observed friendly-side (verified on the enemy side of a Shaman-corpus match — see `docs/events.md`) |
| `LOS_BLOCKED` (enemy, aggregated ≥5) | an enemy caster's spells repeatedly failed to line of sight | `Held line of sight against <enemy> (<n> blocked casts)` | ❌ not yet observed (LoS blocks did fire in all 3 samples, but never ≥5 on the enemy side specifically) |

Positives are sorted by time. The last three sources are pre-aggregated
before being added to `positives` (one line per player/pairing, not one per
underlying event) since `LOS_BLOCKED`/`TRINKET_USED`/`COOLDOWN_USED` can be
high-frequency — see `mistakes.md`'s "no spam" design rule, which applies
here too even though this file is about positives, not mistakes.

## Rationale

These four were chosen because each is a clean, unambiguous signal that the
friendly team did something the matchup rewards:

- **Forcing the enemy trinket** is the canonical win-condition step in most TBC
  matchups (it's literally the RAG example in IMPLEMENTATION.md).
- **Cross CC** (two different controllers chaining one target) is the core
  coordination skill.
- **Interrupts** stop heals / key casts.
- **Stopping a drink** denies the mana the drain game is fought over.

## Not yet credited (gaps)

`build_positive_plays` does **not** yet recognise:

- **Good defensive trades by us** — ✅ shipped (see table above): pairs a
  friendly defensive/trinket against a same-target major enemy
  offensive/CC cooldown within 4s. Proxy only — confirms *a* defensive
  answered, not that it was the objectively correct one for that threat.
- **Successful kill** / converting a kill window (only the *missed* case is a
  mistake; the *made* case isn't surfaced as a positive).
- **Clean dispels of key debuffs** — `DISPEL` events exist (328 in the sample!)
  but aren't filtered to "removed a kill-enabling debuff" (e.g. dispelling a
  fear/poly off a teammate). High-value, low-effort next addition.
- **Efficient mana play / out-droughting the enemy** — the inverse of
  `rule_mana_war`.
- **Landing CC into *fresh* DR** (the opposite of the CC-into-DR mistake) —
  rewarding well-timed full-duration CC.
- **Forced defensives beyond the aimed-cooldown-response proxy** — the new
  defensive-trade credit only fires when the enemy cooldown had an explicit
  aimed target (`state.py: _record_cooldown` skips self-casts/untargeted
  casts); a defensive forced by AoE pressure with no single aimed target
  still isn't credited.

## Blind spots specific to the sample

- **No enemy trinket and no drink events** ⇒ two of the four original
  detectors produced nothing. Verify them on a log with real trinket/drink
  usage.
- **Mirror match** ⇒ "forced defensive" gaps are especially visible: in a
  drain mirror there are few hard defensives to force, so the richer positives
  above need non-mirror logs (RMP, cleaves) to design and test against.
- Dispels are abundant here but uncredited — a good first extension to validate
  on this very match.
- **The three newest positives** (defensive trades, Tremor cleanses, held
  LoS) are untested by the bundled sample (no Shaman, and this match's
  comps don't produce a qualifying aimed-cooldown trade either — Nature's
  Swiftness/Death Wish never landed on a friendly with a response window).
  Verified instead against the Shaman corpus: defensive-trade credit fired
  for real (`Ålfa traded a defensive for Uniform's Bash`); Tremor-cleanse
  and held-LoS credit logic is implemented and their underlying events
  verified correct (`docs/events.md`), but neither has fired *as a
  friendly-side positive play* on any log available yet — both matches have
  the Shaman on the enemy side, and no enemy caster hit the ≥5 LoS-block
  threshold in either.
