# Checking combat rules

Run `make verify` from the project root after setup. The checks also run in
the regular backend pytest suite. They need no model credentials.

## What a passing check means

**HP arithmetic** — For each exhaustion level from 0 through 6, pytest calls
the actual Combatant damage and healing methods with symbolic integers.
Think of these as blanks Z3 can fill with any whole numbers satisfying the
starting conditions. Base maximum HP is positive, current HP lies between
zero and the effective maximum, and the incoming amount is nonnegative.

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

## Where the guarantees end

These checks cover individual operations. They do not establish that every
caller validates its inputs, that saves restore valid state, or that the DM
chooses the right action. In particular, directly passing negative damage
can increase HP past the cap, and negative healing can push HP below zero.

For future checks, start with a rule in plain language and identify the
allowed starting states. Use enumeration for small choices like d20 rolls,
Z3 for integer arithmetic, and ordinary integration tests for persistence
and API behavior.
