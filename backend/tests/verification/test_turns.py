"""Verify ``Encounter.next_turn``: dead-skip, round advancement, termination.

Cross-checks the production turn-order logic against a from-scratch oracle over
every bounded "alive mask" (all 2**n alive/dead assignments for n combatants)
and every starting turn index. The oracle is pure arithmetic and never calls
an ``Encounter`` method, so a bug on either side surfaces as a mismatch.

Rules under test:

* a dead combatant is skipped (it cannot act),
* the next living, non-incapacitated combatant in initiative order acts,
* scanning wraps to a new round (``round_number += 1``) at most once per call,
* when no living combatant remains, ``next_turn`` returns ``None``.

Turn order is assigned directly (rather than via ``roll_initiative``) so the
ordering and every alive mask are fully deterministic.
"""
from itertools import product

from app.engine.combat import Combatant, Encounter


def oracle_next(can_act, start):
    """Reference single-step advance -> ``(next_index | None, round_delta)``."""
    n = len(can_act)
    for k in range(1, n + 1):
        idx = (start + k) % n
        if can_act[idx]:
            return idx, int(start + k >= n)
    return None, 1


def build_encounter(alive, start, *, stunned=()):
    """Build a started encounter whose turn order is c0..c(n-1)."""
    combatants = [
        Combatant(id=f"c{i}", name=f"C{i}", side="player", max_hp=10, armor_class=10)
        for i in range(len(alive))
    ]
    for c, ok in zip(combatants, alive):
        if not ok:
            c.current_hp = 0
    for i in stunned:
        combatants[i].add_condition("stunned")
    enc = Encounter(combatants)
    enc.turn_order = list(combatants)
    enc.started = True
    enc.round_number = 1
    enc.current_turn_index = start
    return enc, combatants


def test_next_turn_skips_dead_over_all_alive_masks():
    """Every alive mask and start index: returned combatant and round delta."""
    for n in range(1, 5):
        for alive in product((False, True), repeat=n):
            for start in range(n):
                enc, combatants = build_encounter(list(alive), start)
                want_idx, want_delta = oracle_next(list(alive), start)
                got = enc.next_turn()
                if want_idx is None:
                    assert got is None
                else:
                    assert got is combatants[want_idx]
                    assert enc.current_turn_index == want_idx
                assert enc.round_number == 1 + want_delta, (alive, start)


def test_next_turn_round_advancement_multistep():
    """Round number stays in lockstep with the oracle over several wraps."""
    for alive in ([True, True, True], [True, False, True, False], [False, True, True]):
        n = len(alive)
        for start in range(n):
            enc, _ = build_encounter(list(alive), start)
            want, round_num, i = [], 1, start
            for _ in range(4 * n):
                idx, delta = oracle_next(alive, i)
                round_num += delta
                want.append((round_num, idx))
                if idx is None:
                    break
                i = idx
            got = []
            for _ in range(len(want)):
                res = enc.next_turn()
                got.append((enc.round_number, None if res is None else enc.current_turn_index))
                if res is None:
                    break
            assert got == want, (alive, start)


def test_termination_when_all_dead():
    """All-dead combat ends after exactly one scan: None, one round advanced."""
    for n in range(1, 5):
        for start in range(n):
            enc, _ = build_encounter([False] * n, start)
            assert enc.next_turn() is None
            assert enc.round_number == 2, (n, start)  # a single wrap, not a loop


def test_next_turn_skips_incapacitated():
    """A living but stunned combatant is skipped like a dead one."""
    enc, combatants = build_encounter([True, True, True], 0, stunned=(1,))
    assert combatants[1].is_incapacitated
    got = enc.next_turn()
    assert got is combatants[2]  # C1 loses its turn, C2 acts next
    assert enc.round_number == 1


def test_termination_when_all_incapacitated():
    """All living but incapacitated -> no one can act, combat cannot continue."""
    enc, _ = build_encounter([True, True], 0, stunned=(0, 1))
    assert enc.next_turn() is None
