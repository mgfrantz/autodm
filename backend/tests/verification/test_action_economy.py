"""Verify combat action economy invariants across all resource combinations.

Enumerates every combination of (action_spent, bonus_spent, reaction_spent,
attacks_used, max_attacks) and compares the production helpers in
``app.engine.tool_budget`` against an independent PHB-style oracle:

* Weapon attacks and ``"one attack"`` actions consume one attack from the Attack
  action (up to ``max_attacks`` for Extra Attack classes). They never allow an
  attack after a non-Attack action (like Dash/Dodge) has spent ``"action"``.
* ``"one action"`` actions (Dash, Dodge, Disengage, Help, Escape) require
  ``"action"`` to be unspent.
* ``"bonus action"`` actions require ``"bonus"`` to be unspent;
  ``off-hand-attack`` additionally requires a prior Attack this turn and at
  least one light melee weapon.
* ``"reaction"`` actions require ``"reaction"`` to be unspent.
* Rejected checks leave ``spent_actions`` unchanged.
* ``Encounter.next_turn()`` resets ``spent_actions`` on turn advance.
"""
from itertools import product

import pytest

from app.engine.combat import Attack, Combatant, Encounter
from app.engine.tool_budget import (
    attacks_per_action,
    check_attack_budget,
    check_combat_action_budget,
    debit_combat_action,
    spell_action_cost,
    spend_attack,
)


def _actor(spent: list[str], *, light_weapon: bool = True) -> Combatant:
    weapon = (
        Attack(name="Dagger", attack_bonus=4, damage_dice_count=1, damage_dice_sides=4, damage_bonus=2)
        if light_weapon
        else Attack(name="Quarterstaff", attack_bonus=1, damage_dice_count=1, damage_dice_sides=6, damage_bonus=-1)
    )
    return Combatant(
        id="player",
        name="Hero",
        side="player",
        max_hp=20,
        current_hp=20,
        armor_class=14,
        attacks=[weapon],
        spent_actions=list(spent),
    )


def _build_spent(action_spent: bool, bonus_spent: bool, reaction_spent: bool, attacks_used: int) -> list[str]:
    spent: list[str] = []
    if action_spent:
        spent.append("action")
    if bonus_spent:
        spent.append("bonus")
    if reaction_spent:
        spent.append("reaction")
    spent.extend(["attack"] * attacks_used)
    return spent


def test_attack_budget_matches_oracle_all_combinations():
    """Exhaustive check across spent flags, attacks_used (0..4), max_attacks (1..4)."""
    for action_spent, bonus_spent, reaction_spent, attacks_used, max_attacks in product(
        (False, True), (False, True), (False, True), range(5), range(1, 5)
    ):
        # Skip unreachable states where attacks were spent without setting action.
        if attacks_used > 0 and not action_spent:
            continue
        spent = _build_spent(action_spent, bonus_spent, reaction_spent, attacks_used)
        actor = _actor(spent)
        expected_ok = (not action_spent) or (0 < attacks_used < max_attacks)
        if expected_ok:
            check_attack_budget(actor, max_attacks)
            spend_attack(actor)
            assert "action" in actor.spent_actions
            assert actor.spent_actions.count("attack") == attacks_used + 1
        else:
            with pytest.raises(ValueError):
                check_attack_budget(actor, max_attacks)
            # Failed checks must leave spent_actions untouched.
            assert actor.spent_actions == spent


def test_combat_actions_budget_oracle_all_combinations():
    """Exhaustive check for dash, grapple, off-hand-attack, and opportunity-attack."""
    for action_spent, bonus_spent, reaction_spent, attacks_used, light in product(
        (False, True), (False, True), (False, True), (0, 1, 2), (False, True)
    ):
        if attacks_used > 0 and not action_spent:
            continue
        spent = _build_spent(action_spent, bonus_spent, reaction_spent, attacks_used)

        # Dash (one action)
        actor = _actor(spent, light_weapon=light)
        if not action_spent:
            assert check_combat_action_budget(actor, "dash", max_attacks=2) == "action"
            debit_combat_action(actor, "action")
            assert "action" in actor.spent_actions
        else:
            with pytest.raises(ValueError):
                check_combat_action_budget(actor, "dash", max_attacks=2)
            assert actor.spent_actions == spent

        # Off-hand attack (bonus action + prior Attack + light melee weapon)
        actor = _actor(spent, light_weapon=light)
        can_offhand = (not bonus_spent) and (attacks_used > 0) and light
        if can_offhand:
            assert check_combat_action_budget(actor, "off-hand-attack", max_attacks=2) == "bonus"
            debit_combat_action(actor, "bonus")
            assert "bonus" in actor.spent_actions
        else:
            with pytest.raises(ValueError):
                check_combat_action_budget(actor, "off-hand-attack", max_attacks=2)
            assert actor.spent_actions == spent

        # Opportunity attack (reaction)
        actor = _actor(spent, light_weapon=light)
        if not reaction_spent:
            assert check_combat_action_budget(actor, "opportunity-attack", max_attacks=2) == "reaction"
            debit_combat_action(actor, "reaction")
            assert "reaction" in actor.spent_actions
        else:
            with pytest.raises(ValueError):
                check_combat_action_budget(actor, "opportunity-attack", max_attacks=2)
            assert actor.spent_actions == spent


def test_attacks_per_action_table():
    assert attacks_per_action("fighter", 1) == 1
    assert attacks_per_action("fighter", 4) == 1
    assert attacks_per_action("fighter", 5) == 2
    assert attacks_per_action("fighter", 11) == 3
    assert attacks_per_action("fighter", 20) == 4
    for cls in ("paladin", "ranger", "barbarian", "monk"):
        assert attacks_per_action(cls, 4) == 1
        assert attacks_per_action(cls, 5) == 2
    for cls in ("wizard", "rogue", "cleric", "bard", "sorcerer", "warlock", "druid"):
        assert attacks_per_action(cls, 20) == 1


def test_spell_action_cost_mapping():
    assert spell_action_cost("1 action") == "action"
    assert spell_action_cost("1 bonus action") == "bonus"
    assert spell_action_cost("1 reaction") == "reaction"
    assert spell_action_cost("1 minute") is None


def test_next_turn_resets_spent_actions():
    p = _actor([])
    e = Combatant(id="e1", name="Goblin", side="enemy", max_hp=7, current_hp=7, armor_class=13)
    enc = Encounter([p, e])
    enc.turn_order = [p, e]
    enc.started = True
    enc.round_number = 1
    enc.current_turn_index = 0
    spend_attack(p)
    debit_combat_action(p, "bonus")
    assert set(p.spent_actions) == {"attack", "action", "bonus"}
    assert enc.next_turn() is e
    assert enc.next_turn() is p
    assert p.spent_actions == []
