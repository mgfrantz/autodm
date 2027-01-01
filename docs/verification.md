# Checking game rules

Run `make verify` from the project root after setup. The checks also run in
the regular backend pytest suite. They need no model credentials.

## What a passing check means

**HP arithmetic** — For each exhaustion level from 0 through 6, pytest calls
the actual Combatant damage and healing methods with symbolic integers.
Think of these as blanks Z3 can fill with any whole numbers satisfying the
starting conditions. Base maximum HP is positive, current HP lies between
zero and the effective maximum, and the incoming amount can be any integer.
Negative damage and negative healing count as zero.

The check asks whether any choice of those numbers can produce a wrong
result. Damage must stop at zero. Healing must stop at the maximum, which
is halved and rounded down at levels 4–6 with a minimum of one. The returned
HP must match the stored HP. Only an answer of "no such input" passes.
A counterexample gives concrete numbers to reproduce in an ordinary test.

The proof depends on the test adapters for two-argument min/max and integer
division by a positive constant. Review those adapters if the implementation
changes. Keep the specification independent of the production calculation.

**Damage modifiers** — A separate test enumerates combinations and compares
the engine to a rule written independently. Immunity wins. Resistance rounds
down before vulnerability doubles the result. For example, 5 damage with both
resistance and vulnerability should deal 4. Coverage is limited to the cases
listed in the test.

**Turn order** — For one to four combatants, the checks cover every
combination of living and dead participants and every starting index.
Separate examples check stunned participants and repeated rounds.

**Spell slots** — The checks compare slot counts at levels 1–20 against a
separate table and exercise spending, invalid casts, level changes and rest.

**Trading** — Selected quantities and balances across merchant types and
settlement tiers check that gold is conserved, item counts change correctly,
failed trades preserve state and purchased weapons have unique IDs.

**Progression** — The engine is checked at every integer XP total from 0
through 355,000. Z3 checks the mathematical model built from the engine's
thresholds for all nonnegative XP, including monotonicity and the level cap.
Proficiency and fallback attack bonuses are checked across levels 1–20.

**Save and load** — A temporary SQLite database exercises a save, mutations
and a reload with nested character and story data (including tactical battlemap
tiles and combatant grid coordinates). Older snapshots missing
classes, alignment or spent hit dice retain the live values for missing fields.

**Battlemap movement & grid** — Z3 proves the Chebyshev 5-ft distance axioms
(non-negativity, symmetry, identity of indiscernibles, triangle inequality, and
multiples of 5) and the movement-budget invariant (`0 <= available_after <=
speed + bonus`). On two bounded 4×4 grids with obstacles, cover, difficult
terrain, allies, and enemies, `find_reachable_tiles` is compared against an
independent iterative relaxation oracle across budgets 0–30 ft (including global
difficult terrain and no diagonal corner-cutting). Separate checks confirm that
rejected moves leave `(x, y)` and `movement_used` untouched, and that
`generate_battlemap` places unique, passable, connected positions across all 8
themes and 1–6 enemies.

**Action economy** — Exhaustive checks in `test_action_economy.py` enumerate
every reachable combination of `(action_spent, bonus_spent, reaction_spent,
attacks_used, max_attacks)` against an independent oracle for weapon attacks
(including Extra Attack levels 1–20), PHB combat actions (`dash`,
`off-hand-attack` requiring a prior Attack and a light melee weapon, and
`opportunity-attack`), and spell casting-time buckets. Rejected checks leave
`spent_actions` unchanged, and `Encounter.next_turn()` clears `spent_actions`
when the turn cycles back to the combatant.

## Where the guarantees end

These checks cover individual operations. They do not establish that every
caller validates its inputs, that saves restore valid state, or that the DM
chooses the right action.

For future checks, start with a rule in plain language and identify the
allowed starting states. Use enumeration for small choices like d20 rolls,
Z3 for integer arithmetic, and ordinary integration tests for persistence
and API behavior.
