"""Tests for app.engine.action_router.route_action.

The router must only emit game_actions for exact, unambiguous, owned and
available commands; everything else is None (LLM fallback).
"""
import json

import pytest

from app.engine.action_router import route_action
from app.engine.combat import Attack, Combatant, Encounter
from app.engine.inventory import (
    ArmorType, Inventory, InventorySlot, Item, ItemType, Rarity,
    create_armor, create_potion, create_weapon,
)
from app.engine.spells import Spellbook
from app.models.models import Character


# ---------------------------------------------------------------------------
# Fixtures / builders (transient Character objects; no DB needed)
# ---------------------------------------------------------------------------

def _fighter(**overrides):
    kwargs = dict(
        name="Bjorn", race="Human", char_class="fighter", level=2,
        strength=16, dexterity=14, constitution=15, intelligence=10,
        wisdom=12, charisma=10, max_hp=24, current_hp=12, armor_class=11,
        inventory="[]", spells="{}",
    )
    kwargs.update(overrides)
    return Character(**kwargs)


def _fighter_with_inventory(equipped_weapon=False):
    potion = create_potion("Health Potion", "Restores 2d4+2 HP", uses=1)
    armor = create_armor("Leather Armor", ArmorType.LIGHT)
    weapon = create_weapon("Longsword", "1d8", "slashing")
    inv = Inventory(items=[
        InventorySlot(item=potion),
        InventorySlot(item=armor),
        InventorySlot(item=weapon, equipped=equipped_weapon),
    ])
    char = _fighter(inventory=json.dumps(inv.to_dict()))
    return char, potion.id, armor.id, weapon.id


def _wizard_spellbook(**overrides):
    kwargs = dict(
        char_class="wizard", level=3,
        known_spells=["fire_bolt"],
        prepared_spells=["magic_missile", "cure_wounds"],
        slots_used=[0] * 9,
    )
    kwargs.update(overrides)
    return json.dumps(Spellbook(**kwargs).to_dict())


def _wizard(**overrides):
    kwargs = dict(
        name="Lyra", race="Elf", char_class="wizard", level=3,
        strength=8, dexterity=14, constitution=12, intelligence=18,
        wisdom=15, charisma=10, max_hp=24, current_hp=24, armor_class=13,
        spells=_wizard_spellbook(),
    )
    kwargs.update(overrides)
    return Character(**kwargs)


def _combat_state(*extra_enemies, hero_attacks=True):
    hero = Combatant(
        id="hero", name="Lyra", side="player", max_hp=24, armor_class=13,
        attacks=[Attack(name="Quarterstaff", attack_bonus=5,
                        damage_dice_count=1, damage_dice_sides=6,
                        damage_bonus=3, damage_type="bludgeoning")]
        if hero_attacks else [],
    )
    hero.current_hp = 24
    goblin = Combatant(
        id="goblin", name="Goblin Warrior", side="enemy",
        max_hp=22, armor_class=12,
        attacks=[Attack(name="Scimitar", attack_bonus=4,
                        damage_dice_count=1, damage_dice_sides=6,
                        damage_bonus=2, damage_type="slashing")],
    )
    goblin.current_hp = 22
    encounter = Encounter(combatants=[hero, goblin, *extra_enemies])
    return {"location": "Dungeon", "conditions": [], "in_combat": True,
            "combat": encounter.to_dict()}


def _second_goblin():
    g = Combatant(id="goblin_archer", name="Goblin Archer", side="enemy",
                  max_hp=16, armor_class=13)
    g.current_hp = 16
    return g


# ---------------------------------------------------------------------------
# Inventory
# ---------------------------------------------------------------------------

class TestInventoryRouting:
    def test_use_exact_name(self):
        char, potion_id, _, _ = _fighter_with_inventory()
        result = route_action("Use Health Potion", {}, char)
        assert result == [{"function": "use_item", "label": "Use Health Potion",
                           "args": {"item_id": potion_id}}]

    def test_drink_unique_suffix_and_case(self):
        char, potion_id, _, _ = _fighter_with_inventory()
        result = route_action("drink the POTION!", {}, char)
        assert result[0]["function"] == "use_item"
        assert result[0]["args"]["item_id"] == potion_id

    def test_use_unowned(self):
        char, _, _, _ = _fighter_with_inventory()
        assert route_action("Use Potion of Greater Healing", {}, char) is None

    def test_use_non_consumable(self):
        char, _, _, weapon_id = _fighter_with_inventory()
        assert route_action("Use Longsword", {}, char) is None

    def test_use_depleted(self):
        item = Item(id="dead-potion", name="Health Potion",
                    item_type=ItemType.POTION, uses=0, max_uses=1)
        char = _fighter(inventory=json.dumps(
            Inventory(items=[InventorySlot(item=item)]).to_dict()))
        assert route_action("Use Health Potion", {}, char) is None

    def test_use_ambiguous_duplicate_names(self):
        items = [InventorySlot(item=Item(id=f"p{i}", name="Health Potion",
                                         item_type=ItemType.POTION, uses=1))
                 for i in (1, 2)]
        char = _fighter(inventory=json.dumps(Inventory(items=items).to_dict()))
        assert route_action("Use Health Potion", {}, char) is None

    def test_equip_weapon_and_wear_armor(self):
        char, _, armor_id, weapon_id = _fighter_with_inventory()
        assert route_action("Equip Longsword", {}, char) == [
            {"function": "equip_item", "label": "Equip Longsword",
             "args": {"item_id": weapon_id}}]
        assert route_action("wear leather armor", {}, char) == [
            {"function": "equip_item", "label": "Equip Leather Armor",
             "args": {"item_id": armor_id}}]
        assert route_action("Wield Longsword", {}, char)[0]["args"] == {"item_id": weapon_id}

    def test_equip_wrong_kind_for_verb(self):
        char, _, _, weapon_id = _fighter_with_inventory()
        assert route_action("Wear Longsword", {}, char) is None
        assert route_action("Wield Leather Armor", {}, char) is None
        assert route_action("Equip Health Potion", {}, char) is None
        assert route_action("Drink Longsword", {}, char) is None

    def test_equip_already_equipped(self):
        char, _, _, _ = _fighter_with_inventory(equipped_weapon=True)
        assert route_action("Equip Longsword", {}, char) is None

    def test_compound_inventory_command(self):
        char, _, _, _ = _fighter_with_inventory()
        assert route_action("Use Health Potion and equip Longsword", {}, char) is None


# ---------------------------------------------------------------------------
# Attack
# ---------------------------------------------------------------------------

class TestAttackRouting:
    def test_attack_exact_name(self):
        result = route_action("Attack Goblin Warrior", _combat_state(), _wizard())
        assert result == [{"function": "attack",
                           "label": "Lyra attacks Goblin Warrior",
                           "args": {"attacker_id": "hero", "target_id": "goblin",
                                    "attack_index": 0}}]

    def test_attack_unique_prefix_and_id(self):
        assert route_action("attack the goblin", _combat_state(), _wizard())[0]["args"]["target_id"] == "goblin"
        assert route_action("Attack goblin", _combat_state(), _wizard())[0]["args"]["target_id"] == "goblin"

    def test_attack_ambiguous_goblins(self):
        state = _combat_state(_second_goblin())
        assert route_action("Attack goblin", state, _wizard()) is None
        assert route_action("Attack Goblin Warrior", state, _wizard())[0]["args"]["target_id"] == "goblin"

    @pytest.mark.parametrize("text", [
        "Attack it", "Attack the nearest goblin", "Attack goblin with Quarterstaff",
        "Attack goblin twice", "Attack", "Attack Lyra", "Hit Goblin Warrior",
    ])
    def test_attack_non_exact(self, text):
        assert route_action(text, _combat_state(), _wizard()) is None

    def test_attack_no_combat_and_dead_target(self):
        assert route_action("Attack Goblin Warrior", {}, _wizard()) is None
        state = _combat_state()
        state["combat"]["combatants"][1]["exhaustion"] = 6  # is_alive False
        assert route_action("Attack Goblin Warrior", state, _wizard()) is None

    def test_attack_no_attacks(self):
        assert route_action("Attack Goblin Warrior", _combat_state(hero_attacks=False), _wizard()) is None


# ---------------------------------------------------------------------------
# Cast spell
# ---------------------------------------------------------------------------

class TestCastRouting:
    def test_cast_at_target(self):
        result = route_action("Cast Fire Bolt at Goblin Warrior", _combat_state(), _wizard())
        assert result == [{"function": "cast_spell",
                           "label": "Cast Fire Bolt at Goblin Warrior",
                           "args": {"spell_id": "fire_bolt", "target_id": "goblin"}}]

    def test_cast_id_and_preposition_variants(self):
        assert route_action("cast fire_bolt on goblin", _combat_state(), _wizard())[0]["args"] == {
            "spell_id": "fire_bolt", "target_id": "goblin"}
        assert route_action("Cast Magic Missile to Goblin Warrior", _combat_state(), _wizard())[0]["args"]["spell_id"] == "magic_missile"

    def test_cast_healing_bare_and_self(self):
        bare = route_action("Cast Cure Wounds", _combat_state(), _wizard())
        assert bare[0]["args"] == {"spell_id": "cure_wounds"}
        self_cast = route_action("Cast Cure Wounds on myself", _combat_state(), _wizard())
        assert self_cast[0]["args"] == {"spell_id": "cure_wounds"}

    @pytest.mark.parametrize("text", [
        "Cast Fire Bolt",                    # attack-roll spell, no target
        "Cast Fire Bolt at me",              # damaging self
        "Cast Fire Bolt at Lyra",            # player-side target
        "Cast Fireball at Goblin Warrior",   # in registry, not known/prepared
        "Cast Fire Bolt at Goblin Warrior Goblin",  # garbage target
        "Cast Not A Spell at Goblin Warrior",
        "Cast Cure Wounds at Goblin Warrior",  # healing an enemy
    ])
    def test_cast_invalid(self, text):
        assert route_action(text, _combat_state(), _wizard()) is None

    def test_cast_requires_combat_for_target(self):
        assert route_action("Cast Fire Bolt at Goblin Warrior", {}, _wizard()) is None

    def test_cast_ambiguous_target(self):
        state = _combat_state(_second_goblin())
        assert route_action("Cast Fire Bolt at goblin", state, _wizard()) is None

    def test_cast_no_slots(self):
        char = _wizard(spells=_wizard_spellbook(slots_used=[4, 2, 0, 0, 0, 0, 0, 0, 0]))
        assert route_action("Cast Magic Missile at Goblin Warrior", _combat_state(), char) is None

    def test_cast_unprepared_prepared_caster(self):
        char = _wizard(spells=_wizard_spellbook(
            known_spells=["magic_missile"], prepared_spells=[]))
        assert route_action("Cast Magic Missile at Goblin Warrior", _combat_state(), char) is None

    def test_cast_non_caster(self):
        char = _fighter(spells=_wizard_spellbook(char_class="fighter"))
        assert route_action("Cast Fire Bolt at Goblin Warrior", _combat_state(), char) is None

    def test_cast_blocked_by_condition(self):
        state = _combat_state()
        state["conditions"] = ["paralyzed"]
        assert route_action("Cast Fire Bolt at Goblin Warrior", state, _wizard()) is None

    def test_router_is_read_only(self):
        char = _wizard()
        state = _combat_state()
        before = (char.spells, char.inventory, json.dumps(state, sort_keys=True))
        route_action("Cast Fire Bolt at Goblin Warrior", state, char)
        assert (char.spells, char.inventory, json.dumps(state, sort_keys=True)) == before


# ---------------------------------------------------------------------------
# Global guards
# ---------------------------------------------------------------------------

class TestGuards:
    @pytest.mark.parametrize("text", ["", "   ", None, 42, "I want to attack the goblin",
                                      "Attack goblin, then run", "Search the room",
                                      "Use Health Potion twice", "Go north"])
    def test_rejected(self, text):
        char, _, _, _ = _fighter_with_inventory()
        assert route_action(text, _combat_state(), char) is None

    def test_no_character(self):
        assert route_action("Attack Goblin Warrior", _combat_state(), None) is None

    def test_dead_character(self):
        char = _wizard(current_hp=0)
        assert route_action("Cast Cure Wounds", _combat_state(), char) is None
