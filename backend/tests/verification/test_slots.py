"""Verify spell-slot progression and spend/recover bounds against an
independent PHB oracle, plus rejection of invalid cast requests. ``slots_for_level``
is checked against a from-scratch transcription of the PHB full-caster table;
``Spellbook`` is driven so slot counts stay in [0, max] across casting, long rest,
and level changes, and invalid requests (downcast, out-of-range, non-caster) fail cleanly.
"""

from app.engine.spells import CasterType, Spellbook, slots_for_level

# Independent transcription of the PHB full-caster slots, index = level - 1.
_PHB_FULL = [
    [2, 0, 0, 0, 0, 0, 0, 0, 0],
    [3, 0, 0, 0, 0, 0, 0, 0, 0],
    [4, 2, 0, 0, 0, 0, 0, 0, 0],
    [4, 3, 0, 0, 0, 0, 0, 0, 0],
    [4, 3, 2, 0, 0, 0, 0, 0, 0],
    [4, 3, 3, 0, 0, 0, 0, 0, 0],
    [4, 3, 3, 1, 0, 0, 0, 0, 0],
    [4, 3, 3, 2, 0, 0, 0, 0, 0],
    [4, 3, 3, 3, 1, 0, 0, 0, 0],
    [4, 3, 3, 3, 2, 0, 0, 0, 0],
    [4, 3, 3, 3, 2, 1, 0, 0, 0],
    [4, 3, 3, 3, 2, 1, 0, 0, 0],
    [4, 3, 3, 3, 2, 1, 1, 0, 0],
    [4, 3, 3, 3, 2, 1, 1, 0, 0],
    [4, 3, 3, 3, 2, 1, 1, 1, 0],
    [4, 3, 3, 3, 2, 1, 1, 1, 0],
    [4, 3, 3, 3, 2, 1, 1, 1, 1],
    [4, 3, 3, 3, 3, 1, 1, 1, 1],
    [4, 3, 3, 3, 3, 2, 2, 1, 1],
    [4, 3, 3, 3, 3, 2, 2, 2, 1],
]

_DIV = {CasterType.FULL: 1, CasterType.HALF: 2, CasterType.THIRD: 3}
_FIRST = {CasterType.FULL: 1, CasterType.HALF: 2, CasterType.THIRD: 3}


def oracle_slots(level: int, ctype: CasterType) -> list[int]:
    """Reference slots: PHB table; half/third at ceil rate, none before start."""
    if ctype is CasterType.NONE:
        return [0] * 9
    if level < _FIRST[ctype]:
        return [0] * 9
    eff = (level + _DIV[ctype] - 1) // _DIV[ctype]  # ceil without math import
    return list(_PHB_FULL[max(1, min(20, eff)) - 1])


def _book(level: int = 5, used: list[int] | None = None) -> Spellbook:
    return Spellbook(
        char_class="wizard",
        level=level,
        prepared_spells=["magic_missile", "fireball"],
        slots_used=list(used) if used else [0] * 9,
    )


# --- Progression across levels -------------------------------------------

def test_full_caster_slots_match_phb():
    for level in range(1, 21):
        assert slots_for_level(level, CasterType.FULL) == _PHB_FULL[level - 1], f"level {level}"


def test_half_caster_slots_match_phb():
    for level in range(1, 21):
        assert slots_for_level(level, CasterType.HALF) == oracle_slots(level, CasterType.HALF), f"level {level}"


def test_third_caster_slots_match_phb():
    for level in range(1, 21):
        assert slots_for_level(level, CasterType.THIRD) == oracle_slots(level, CasterType.THIRD), f"level {level}"


def test_non_caster_and_level_clamps():
    for level in range(1, 21):
        assert slots_for_level(level, CasterType.NONE) == [0] * 9
    assert slots_for_level(0, CasterType.FULL) == _PHB_FULL[0]
    assert slots_for_level(-7, CasterType.FULL) == _PHB_FULL[0]
    assert slots_for_level(99, CasterType.FULL) == _PHB_FULL[-1]


def test_slot_index_bounds_are_zero():
    b = _book()
    for bad in (0, -1, -3, 10, 11, 100):
        assert b.max_slots(bad) == 0
        assert b.slots_used(bad) == 0
        assert b.available_slots(bad) == 0


# --- Spending / recovery bounds ------------------------------------------

def test_spend_recover_stays_within_bounds():
    b = _book()  # level-5 wizard: [4, 3, 2, 0, ...] == 9 total slots
    total = sum(b.max_slots(l) for l in range(1, 10))
    spent = 0
    while True:
        out = b.prepare_cast("magic_missile")
        if not out.success:
            break
        spent += 1
        assert sum(b.slots_used(l) for l in range(1, 10)) == spent
        for l in range(1, 10):
            assert 0 <= b.slots_used(l) <= b.max_slots(l)
    assert spent == total
    b.long_rest()
    assert all(b.slots_used(l) == 0 for l in range(1, 10))
    assert all(b.available_slots(l) == b.max_slots(l) for l in range(1, 10))


def test_upcast_consumes_requested_slot():
    b = _book()
    out = b.prepare_cast("magic_missile", slot_level=3)
    assert out.success and out.slot_level == 3
    assert b.slots_used(3) == 1 and b.slots_used(1) == 0


def test_auto_cast_uses_lowest_available_slot():
    b = _book()
    for _ in range(4):
        assert b.prepare_cast("magic_missile").success
    assert b.slots_used(1) == 4 and b.slots_used(2) == 0
    assert b.prepare_cast("magic_missile").slot_level == 2
    assert b.slots_used(2) == 1


def test_set_level_clamps_used_to_new_max():
    b = _book(level=5, used=[4, 3, 2, 0, 0, 0, 0, 0, 0])  # fully spent
    b.set_level(3)
    assert b.max_slots(2) == 2 and b.slots_used(2) == 2  # clamped 3 -> 2
    assert b.slots_used(3) == 0  # no level-3 slots at level 3
    assert all(b.slots_used(l) <= b.max_slots(l) for l in range(1, 10))


# --- Invalid requests -----------------------------------------------------

def test_downcast_is_rejected():
    b = _book()
    assert not b.cast("fireball", slot_level=1).success
    out = b.prepare_cast("fireball", slot_level=1)  # fireball is level 3
    assert out.success is False
    assert b.slots_used(1) == 0 and b.slots_used(3) == 0  # nothing consumed


def test_can_cast_rejects_downcast():
    assert _book().can_cast("fireball", slot_level=1) is False


def test_cast_out_of_range_slot_level_rejected():
    b = _book()
    assert b.prepare_cast("magic_missile", slot_level=10).success is False
    assert b.prepare_cast("magic_missile", slot_level=-1).success is False
    assert b.slots_used(1) == 0  # nothing consumed


def test_non_caster_cannot_cast():
    b = Spellbook(char_class="fighter", level=5, prepared_spells=["magic_missile"])
    assert b.prepare_cast("magic_missile").success is False
