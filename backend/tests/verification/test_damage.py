"""Exhaustive verification of ``compute_damage`` against an independent rule oracle.

The production ``compute_damage`` lives in :mod:`app.engine.damage_types`. Rather
than hand-picking a few examples, this module cross-checks it against a
from-scratch reimplementation of the PHB p.197 rules ("Damage Resistance and
Vulnerability") in separate sweeps covering:

* every subset of {resistance, immunity, vulnerability} for a damage type,
* every ordering of those modifiers — including duplicates (no stacking),
* every ``bypassed_by_magic`` / ``bypassed_by_silver`` flag combination
  against every ``(magical, silvered)`` attack context,
* odd and even (and non-positive) damage amounts.

The oracle below deliberately never calls ``DamageModifier.applies``,
``DamageModifier.covers``, or any ``DamageModifierSet`` constructor/helper. It
reads the raw dataclass fields and re-derives type matching and bypass from the
rule text, so a bug on either side surfaces as a mismatch.
"""

from itertools import combinations, product

from app.engine.damage_types import (
    DamageModifier,
    DamageModifierSet,
    compute_damage,
)

RESISTANCE = "resistance"
IMMUNITY = "immunity"
VULNERABILITY = "vulnerability"

# Odd and even small amounts, plus non-positive edge cases and a few larger ones.
AMOUNTS: list[int] = list(range(-2, 13)) + [25, 101, 1000]


# --------------------------------------------------------------------------- #
# Independent rule oracle
# --------------------------------------------------------------------------- #


def _norm(damage_type: str) -> str:
    """Independent case/whitespace normalization for type matching."""
    return (damage_type or "").strip().lower()


def _oracle_applies(
    mod: DamageModifier,
    damage_type: str,
    magical: bool,
    silvered: bool,
) -> bool:
    """Re-derive ``applies`` from the rule text, reading only raw fields.

    A qualified entry ("from nonmagical weapons that aren't silvered") is
    bypassed when the attack is magical **or** the weapon is silvered.
    """
    if _norm(damage_type) not in {_norm(t) for t in mod.types}:
        return False
    bypassed = (mod.bypassed_by_magic and magical) or (mod.bypassed_by_silver and silvered)
    return not bypassed


def oracle_compute_damage(
    amount: int,
    damage_type: str,
    modifiers,
    *,
    magical: bool = False,
    silvered: bool = False,
) -> int:
    """Reference implementation of the PHB p.197 damage-modifier rules.

    Resolution order: immunity negates outright; otherwise resistance halves
    (rounding down) and *then* vulnerability doubles. Multiple instances of the
    same kind against one type count once.
    """
    if amount <= 0:
        return 0

    mods = modifiers.modifiers if isinstance(modifiers, DamageModifierSet) else list(modifiers)

    active = {
        mod.kind for mod in mods
        if _oracle_applies(mod, damage_type, magical, silvered)
    }
    if IMMUNITY in active:
        return 0
    if RESISTANCE in active and VULNERABILITY in active:
        return amount - amount % 2
    if RESISTANCE in active:
        return amount // 2
    return amount * 2 if VULNERABILITY in active else amount


# --------------------------------------------------------------------------- #
# Comparison helpers
# --------------------------------------------------------------------------- #


def _describe(modifiers) -> str:
    mods = modifiers.modifiers if isinstance(modifiers, DamageModifierSet) else list(modifiers)
    parts: list[str] = []
    for m in mods:
        flags = []
        if m.bypassed_by_magic:
            flags.append("magic")
        if m.bypassed_by_silver:
            flags.append("silver")
        suffix = f"({','.join(flags)})" if flags else ""
        parts.append(f"{m.kind}:{','.join(m.types)}{suffix}")
    return "[" + " | ".join(parts) + "]"


def _diff(amount, damage_type, modifiers, *, magical=False, silvered=False):
    got = compute_damage(amount, damage_type, modifiers, magical=magical, silvered=silvered)
    want = oracle_compute_damage(amount, damage_type, modifiers, magical=magical, silvered=silvered)
    if got == want:
        return None
    return (
        f"amount={amount!r} type={damage_type!r} magical={magical} silvered={silvered}\n"
        f"  mods={_describe(modifiers)}\n"
        f"  compute_damage={got!r}  oracle={want!r}"
    )


# --------------------------------------------------------------------------- #
# Exhaustive checks
# --------------------------------------------------------------------------- #


def test_exhaustive_kind_combinations():
    """Every subset of {resist, immune, vuln} for one type, all amounts/types."""
    kinds = {
        RESISTANCE: DamageModifier(("fire",), RESISTANCE),
        IMMUNITY: DamageModifier(("fire",), IMMUNITY),
        VULNERABILITY: DamageModifier(("fire",), VULNERABILITY),
    }
    failures: list[str] = []
    for r in range(4):
        for combo in combinations(kinds, r):
            mods = DamageModifierSet.of(*(kinds[k] for k in combo))
            for amount in AMOUNTS:
                # Include case/whitespace variants and a non-matching type.
                for dtype in ("fire", "Fire", "  FIRE  ", "cold"):
                    d = _diff(amount, dtype, mods)
                    if d:
                        failures.append(d)
    assert not failures, "mismatches:\n" + "\n".join(failures)


def test_exhaustive_qualified_bypass():
    """Every magic/silver flag combo for qualified resist & immune, all contexts."""
    flag_combos = [(m, s) for m in (False, True) for s in (False, True)]
    contexts = [(mag, sil) for mag in (False, True) for sil in (False, True)]
    failures: list[str] = []
    for kind in (RESISTANCE, IMMUNITY):
        for bypassed_by_magic, bypassed_by_silver in flag_combos:
            for with_vuln in (False, True):
                mods = DamageModifierSet.of(
                    DamageModifier(
                        ("slashing",),
                        kind,
                        bypassed_by_magic=bypassed_by_magic,
                        bypassed_by_silver=bypassed_by_silver,
                    ),
                    *([DamageModifier(("slashing",), VULNERABILITY)] if with_vuln else []),
                )
                for amount in AMOUNTS:
                    for magical, silvered in contexts:
                        for dtype in ("slashing", "fire"):
                            d = _diff(amount, dtype, mods, magical=magical, silvered=silvered)
                            if d:
                                failures.append(d)
    assert not failures, "mismatches:\n" + "\n".join(failures)


def test_exhaustive_order_and_duplicates():
    """All multisets (size 1-3) of a spec pool, in every order, all contexts.

    Exercises modifier ordering invariance, duplicate non-stacking, and the
    interplay of qualified bypass flags with vulnerability/immunity.
    """
    specs = [
        DamageModifier(("fire",), RESISTANCE),
        DamageModifier(("fire",), IMMUNITY),
        DamageModifier(("fire",), VULNERABILITY),
        DamageModifier(("fire",), RESISTANCE, bypassed_by_magic=True),
        DamageModifier(("fire",), IMMUNITY, bypassed_by_silver=True),
    ]
    failures: list[str] = []
    for size in (1, 2, 3):
        for ordering in product(specs, repeat=size):
            for amount, magical, silvered in product(range(9), (False, True), (False, True)):
                d = _diff(amount, "fire", list(ordering), magical=magical, silvered=silvered)
                if d:
                    failures.append(d)
    assert not failures, "mismatches:\n" + "\n".join(failures)


# --------------------------------------------------------------------------- #
# Explicit odd/even rounding tables (readable failures)
# --------------------------------------------------------------------------- #


def test_resistance_rounding_table():
    mods = DamageModifierSet.of(DamageModifier(("fire",), RESISTANCE))
    expected = {0: 0, 1: 0, 2: 1, 3: 1, 4: 2, 5: 2, 6: 3, 7: 3, 8: 4, 9: 4}
    for amount, want in expected.items():
        assert compute_damage(amount, "fire", mods) == want, f"resist {amount}"
        assert oracle_compute_damage(amount, "fire", mods) == want, f"oracle resist {amount}"


def test_resist_then_vulnerable_rounding_table():
    mods = DamageModifierSet.of(
        DamageModifier(("fire",), RESISTANCE),
        DamageModifier(("fire",), VULNERABILITY),
    )
    # Halve (round down) then double: even → unchanged, odd → amount - 1.
    expected = {0: 0, 1: 0, 2: 2, 3: 2, 4: 4, 5: 4, 6: 6, 7: 6, 8: 8, 9: 8}
    for amount, want in expected.items():
        assert compute_damage(amount, "fire", mods) == want, f"resist+vuln {amount}"
        assert oracle_compute_damage(amount, "fire", mods) == want, f"oracle resist+vuln {amount}"


# --------------------------------------------------------------------------- #
# Argument-form normalization (hand-written expectations, not the oracle)
# --------------------------------------------------------------------------- #


def test_argument_forms_unchanged():
    assert compute_damage(20, "fire", None) == 20
    assert compute_damage(20, "fire", DamageModifierSet()) == 20


def test_argument_forms_list_of_modifiers():
    assert compute_damage(20, "fire", [DamageModifier(("fire",), RESISTANCE)]) == 10


def test_argument_forms_list_of_dicts_with_bypass_flags():
    res = [{"types": ["slashing"], "kind": "resistance", "bypassed_by_magic": True}]
    assert compute_damage(20, "slashing", res) == 10
    assert compute_damage(20, "slashing", res, magical=True) == 20


def test_argument_forms_bare_strings_are_resistance():
    assert compute_damage(20, "fire", ["fire"]) == 10


def test_argument_forms_grouped_dict():
    grouped = {"resistances": ["fire"], "vulnerabilities": ["fire"]}
    assert compute_damage(21, "fire", grouped) == 20  # odd: halve 10 → double 20
    assert compute_damage(20, "fire", grouped) == 20  # even: unchanged
