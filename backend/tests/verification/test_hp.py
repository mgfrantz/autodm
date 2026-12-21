"""Symbolically execute the engine's integer HP updates and seek counterexamples."""

import pytest
import z3

from app.engine import combat, exhaustion


class SymbolicMaximum(z3.ArithRef):
    def __floordiv__(self, divisor):
        # Z3 integer division agrees with Python // for positive divisors.
        assert isinstance(divisor, int) and divisor > 0
        return self / divisor


@pytest.mark.parametrize("level", range(7))
@pytest.mark.parametrize("action", ["take_damage", "heal"])
def test_hp_transition(monkeypatch, level, action):
    # Python min/max would try to decide symbolic comparisons immediately.
    def minimum(a, b):
        return z3.If(a <= b, a, b)

    def maximum(a, b):
        return z3.If(a >= b, a, b)

    monkeypatch.setattr(combat, "min", minimum, raising=False)
    monkeypatch.setattr(combat, "max", maximum, raising=False)
    monkeypatch.setattr(exhaustion, "max", maximum, raising=False)

    base, hp, amount = z3.Ints("base hp amount")
    cap = base if level < 4 else z3.If(base < 2, 1, base / 2)
    actor = combat.Combatant("p", "Hero", "player", 1, 10)
    actor.exhaustion = level
    actor.max_hp = SymbolicMaximum(base.as_ast(), base.ctx)
    actor.current_hp = hp
    returned = getattr(actor, action)(amount)
    after = actor.current_hp

    if action == "take_damage":
        expected = z3.If(amount >= hp, 0, hp - amount)
    else:
        expected = z3.If(amount >= cap - hp, cap, hp + amount)

    expected = z3.If(amount < 0, hp, expected)
    solver = z3.Solver()
    solver.add(base >= 1, hp >= 0, hp <= cap)
    solver.add(z3.Or(actor.effective_max_hp != cap, returned != after,
                     after < 0, after > cap, after != expected))
    result = solver.check()
    if result == z3.sat:
        pytest.fail(f"HP counterexample: {solver.model()}")
    assert result == z3.unsat, solver.reason_unknown()
