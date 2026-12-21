"""Check actual progression and prove properties of the XP threshold model."""
from bisect import bisect_right

import z3

from app.api import combat
from app.engine import dice, leveling, multiclassing

# Independent copy of the PHB advancement table: cumulative XP to *reach* level.
PHB_XP = [
    0, 300, 900, 2_700, 6_500, 14_000, 23_000, 34_000, 48_000, 64_000,
    85_000, 100_000, 120_000, 140_000, 165_000, 195_000, 225_000, 265_000,
    305_000, 355_000,
]


def ref_proficiency(level: int) -> int:
    """Independent proficiency reference: 1 + ceil(level/4) (+2 .. +6)."""
    return 1 + (level + 3) // 4


def test_xp_thresholds_match_phb_and_clamp():
    for lvl in range(1, 21):
        assert leveling.xp_for_level(lvl) == PHB_XP[lvl - 1]
    assert leveling.xp_for_level(0) == 0
    assert leveling.xp_for_level(-5) == 0
    assert leveling.xp_for_level(21) == PHB_XP[-1]
    assert leveling.xp_for_level(100) == PHB_XP[-1]


def test_level_for_xp_inverse_and_caps():
    for lvl in range(1, 21):
        assert leveling.level_for_xp(PHB_XP[lvl - 1]) == lvl
        if lvl >= 2:
            assert leveling.level_for_xp(PHB_XP[lvl - 1] - 1) == lvl - 1
    assert leveling.level_for_xp(0) == 1
    assert leveling.level_for_xp(-1_000) == 1
    assert leveling.level_for_xp(10**9) == 20


def test_xp_to_next_level():
    for lvl in range(1, 20):
        assert leveling.xp_to_next_level(lvl) == PHB_XP[lvl] - PHB_XP[lvl - 1]
    assert leveling.xp_to_next_level(20) is None
    assert leveling.xp_to_next_level(50) is None


def test_level_progress_bounded_and_capped():
    for lvl in range(1, 21):
        p = leveling.level_progress(PHB_XP[lvl - 1])
        assert p["level"] == lvl
        assert 0.0 <= p["progress"] <= 1.0
    assert leveling.level_progress(10**9)["level"] == 20


def test_proficiency_bonus_matches_reference():
    for lvl in range(1, 21):
        assert dice.proficiency_bonus(lvl) == ref_proficiency(lvl)


def test_multiclass_proficiency_uses_total_level():
    classes = {"fighter": 3, "wizard": 2}
    assert multiclassing.calculate_proficiency_bonus(classes) == ref_proficiency(5)


def _level_piecewise(xp: z3.ArithRef, thresholds: list[int]) -> z3.ArithRef:
    """Encode ``level_for_xp``: the highest level whose threshold is <= xp."""
    lvl = z3.IntVal(1)
    for i in range(1, 20):  # levels 2..20
        lvl = z3.If(xp >= z3.IntVal(thresholds[i]), z3.IntVal(i + 1), lvl)
    return lvl


def test_z3_level_function_agrees_with_phb_and_is_capped():
    prod = [leveling.xp_for_level(i) for i in range(1, 21)]
    xp = z3.Int("xp")

    # Production thresholds must equal the independent PHB table everywhere.
    s = z3.Solver()
    s.add(xp >= 0)
    s.add(_level_piecewise(xp, prod) != _level_piecewise(xp, PHB_XP))
    assert s.check() == z3.unsat, f"counterexample: {s.model()}"

    # The level function must be monotonic non-decreasing.
    x1, x2 = z3.Ints("x1 x2")
    s = z3.Solver()
    s.add(x1 >= 0, x2 >= 0, x1 < x2)
    s.add(_level_piecewise(x1, prod) > _level_piecewise(x2, prod))
    assert s.check() == z3.unsat, f"non-monotonic: {s.model()}"

    # The level function must never leave the [1, 20] cap.
    s = z3.Solver()
    s.add(xp >= 0)
    s.add(z3.Or(_level_piecewise(xp, prod) < 1, _level_piecewise(xp, prod) > 20))
    assert s.check() == z3.unsat, f"cap violation: {s.model()}"


def test_all_xp_totals_through_level_cap():
    for xp in range(PHB_XP[-1] + 1):
        assert leveling.level_for_xp(xp) == bisect_right(PHB_XP, xp), xp


def test_combat_fallback_proficiency_is_correct():
    # The wizard fallback has no additional stat modifier.
    for lvl in range(1, 21):
        attack = combat._build_attacks_for_class("wizard", lvl)[0]
        assert attack.attack_bonus == dice.proficiency_bonus(lvl)
