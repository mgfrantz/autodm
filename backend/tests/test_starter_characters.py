"""
Tests for pre-bundled starter characters (engine registry + API endpoints).

Verifies D&D 5e rule invariants for every curated starter character, isolation
of STARTING_EQUIPMENT across repeated instantiations, API routes, downstream
subsystem compatibility (inventory, combat stats, spells, background, skills,
languages), and launching a game with a starter hero and starter adventure.
"""
from __future__ import annotations

import json

import pytest

from app.engine import (
    alignment as alignment_engine,
    backgrounds as bg_engine,
    equipment as equipment_engine,
    inventory as inventory_engine,
    languages as language_engine,
    skills as skills_engine,
    spells as spells_engine,
    tools as tools_engine,
)
from app.engine.dice import ability_modifier, proficiency_bonus
from app.engine.starter_characters import (
    CLASS_HIT_DICE,
    CLASS_STARTING_GOLD,
    RACE_SPEED,
    STARTER_CHARACTERS,
    build_starter_inventory,
    get_starter_character,
    list_starter_characters,
)
from app.models.models import Character

VALID_PORTRAITS = {"knight", "mage", "shadow", "devout", "archer", "wanderer"}
STANDARD_ARRAY = [8, 10, 12, 13, 14, 15]
SIGNATURE_WEAPONS = {
    "torin-ironshield": "Longsword",
    "lyra-starweaver": "Quarterstaff",
    "pip-quickfingers": "Rapier",
    "elara-dawnbringer": "Mace",
    "kael-thornstride": "Longbow",
    "vesper-ashveil": "Rapier",
}


class TestStarterCharacterRegistry:
    """Validate every curated starter hero against the 5e engine rules."""

    def test_registry_has_six_unique_heroes(self):
        starters = list_starter_characters()
        assert len(starters) >= 6
        assert len({s.id for s in starters}) == len(starters)
        assert len({s.name for s in starters}) == len(starters)
        for s in starters:
            assert s.tagline.strip()
            assert s.blurb.strip()
            assert s.role.strip()
            assert s.backstory.strip()
            assert len(s.personality_traits) >= 1
            assert s.ideal.strip()
            assert s.bond.strip()
            assert s.flaw.strip()
            assert s.portrait_id in VALID_PORTRAITS
            assert get_starter_character(s.id) is s

    def test_get_unknown_starter_returns_none(self):
        assert get_starter_character("nonexistent-hero") is None

    @pytest.mark.parametrize("starter", STARTER_CHARACTERS, ids=lambda s: s.id)
    def test_starter_engine_invariants(self, starter):
        # Standard array ability scores (sum = 72)
        scores = [
            starter.strength,
            starter.dexterity,
            starter.constitution,
            starter.intelligence,
            starter.wisdom,
            starter.charisma,
        ]
        assert sorted(scores) == STANDARD_ARRAY
        assert sum(scores) == 72

        # Valid race, class, background, and canonical alignment id
        cls_lower = starter.char_class.lower()
        assert starter.race.lower() in RACE_SPEED
        assert cls_lower in CLASS_HIT_DICE
        assert cls_lower in CLASS_STARTING_GOLD

        bg = bg_engine.get_background(starter.background)
        assert bg is not None, f"Unknown background: {starter.background}"

        align = alignment_engine.get_alignment(starter.alignment)
        assert align is not None, f"Unknown alignment: {starter.alignment}"
        assert starter.alignment == align.id

        # Skills and expertise
        all_skills = set(skills_engine.ALL_SKILLS)
        for sk in starter.skill_proficiencies:
            assert sk in all_skills, f"Invalid skill {sk!r} on {starter.id}"
        assert set(starter.skill_expertise).issubset(set(starter.skill_proficiencies))
        expected_expertise = skills_engine.get_expertise_slot_count(cls_lower, starter.level)
        assert len(starter.skill_expertise) == expected_expertise

        # Tool proficiencies
        for tool_id in starter.tool_proficiencies:
            assert tool_id in tools_engine.ALL_TOOL_IDS, f"Invalid tool {tool_id!r}"

        # Languages validate cleanly against a Character-shaped object
        fake_char = Character(
            name=starter.name,
            race=starter.race,
            char_class=starter.char_class,
            level=starter.level,
            classes=json.dumps({cls_lower: starter.level}),
            background=bg.name,
            languages=json.dumps(list(starter.languages)),
        )
        ok, err = language_engine.validate_character_languages(fake_char, list(starter.languages))
        assert ok, f"Language validation failed for {starter.id}: {err}"

        # Preview stats match engine formulas
        data = starter.to_dict()
        expected_hp = max(1, CLASS_HIT_DICE[cls_lower] + ability_modifier(starter.constitution))
        assert data["max_hp"] == expected_hp
        assert data["speed"] == RACE_SPEED[starter.race.lower()]
        assert data["gold"] == CLASS_STARTING_GOLD[cls_lower] + bg.equipment_gold

        inv = build_starter_inventory(starter)
        assert inv.equipped_weapon is not None
        assert inv.equipped_weapon.name == SIGNATURE_WEAPONS[starter.id]
        assert data["starting_weapon"] == SIGNATURE_WEAPONS[starter.id]

        combat_stats = equipment_engine.compute_equipment_combat_stats(
            inv,
            strength=starter.strength,
            dexterity=starter.dexterity,
            constitution=starter.constitution,
            wisdom=starter.wisdom,
            proficiency=proficiency_bonus(starter.level),
            char_class=cls_lower,
            level=starter.level,
        )
        assert data["armor_class"] == combat_stats.armor_class

        sb = spells_engine.get_starting_spellbook(cls_lower, starter.level)
        assert data["spell_count"] == len(sb.known_spells)
        if cls_lower in ("wizard", "cleric", "bard"):
            l1 = next(s for s in sb.slots_overview() if s["level"] == 1)
            assert l1["available"] == 2
            assert len(sb.castable_spells()) > 0

    def test_fighter_has_chain_mail_shield_and_ac_18(self):
        torin = get_starter_character("torin-ironshield")
        assert torin is not None
        inv = build_starter_inventory(torin)
        assert inv.equipped_weapon.name == "Longsword"
        assert inv.equipped_armor.name == "Chain Mail"
        assert inv.equipped_shield.name == "Shield"
        assert torin.to_dict()["armor_class"] == 18

    def test_starting_equipment_not_mutated_across_builds(self):
        snapshot = {
            cls: [(item.name, item.quantity) for item in items]
            for cls, items in inventory_engine.STARTING_EQUIPMENT.items()
        }
        for starter in STARTER_CHARACTERS:
            build_starter_inventory(starter)
            build_starter_inventory(starter)
        after = {
            cls: [(item.name, item.quantity) for item in items]
            for cls, items in inventory_engine.STARTING_EQUIPMENT.items()
        }
        assert after == snapshot


class TestStarterCharacterAPI:
    """Test starter character HTTP endpoints and downstream integration."""

    def test_list_starters_endpoint(self, client):
        res = client.get("/api/characters/starters")
        assert res.status_code == 200
        items = res.json()
        assert len(items) == len(STARTER_CHARACTERS)
        ids = {item["id"] for item in items}
        assert "torin-ironshield" in ids
        assert "lyra-starweaver" in ids
        assert "pip-quickfingers" in ids
        for item in items:
            assert item["max_hp"] > 0
            assert item["armor_class"] >= 10
            assert item["starting_weapon"]
            assert item["portrait_id"] in VALID_PORTRAITS

    def test_get_starter_detail_and_404(self, client):
        ok = client.get("/api/characters/starters/lyra-starweaver")
        assert ok.status_code == 200
        data = ok.json()
        assert data["name"] == "Lyra Starweaver"
        assert data["char_class"] == "Wizard"
        assert data["spell_count"] > 0

        missing = client.get("/api/characters/starters/does-not-exist")
        assert missing.status_code == 404

    def test_create_from_starter_default_and_custom_name(self, client):
        first = client.post(
            "/api/characters/starters/create",
            json={"starter_id": "pip-quickfingers"},
        )
        assert first.status_code == 200
        c1 = first.json()
        assert c1["name"] == "Pip Quickfingers"
        assert c1["char_class"] == "Rogue"
        assert c1["alignment"] == "chaotic_neutral"
        assert c1["max_hp"] == c1["current_hp"] == 9
        assert c1["armor_class"] == 13
        assert c1["gold"] == 75
        assert "stealth" in c1["skill_expertise"]
        assert "thieves_cant" in c1["languages"]

        second = client.post(
            "/api/characters/starters/create",
            json={"starter_id": "pip-quickfingers", "name": "  Vex Shadowstep  "},
        )
        assert second.status_code == 200
        c2 = second.json()
        assert c2["id"] != c1["id"]
        assert c2["name"] == "Vex Shadowstep"

        # Inventory quantities are identical across repeated instantiations
        inv1 = client.get(f"/api/characters/{c1['id']}/inventory").json()
        inv2 = client.get(f"/api/characters/{c2['id']}/inventory").json()
        slots1 = [(s["item"]["name"], s["item"]["quantity"], s["equipped"]) for s in inv1["slots"]]
        slots2 = [(s["item"]["name"], s["item"]["quantity"], s["equipped"]) for s in inv2["slots"]]
        assert slots1 == slots2

        # Unknown starter_id returns 404
        missing = client.post(
            "/api/characters/starters/create",
            json={"starter_id": "not-a-hero"},
        )
        assert missing.status_code == 404

    def test_created_starter_works_across_character_endpoints(self, client):
        created = client.post(
            "/api/characters/starters/create",
            json={"starter_id": "elara-dawnbringer"},
        ).json()
        cid = created["id"]

        assert client.get(f"/api/characters/{cid}").status_code == 200

        inv_res = client.get(f"/api/characters/{cid}/inventory")
        assert inv_res.status_code == 200
        assert len(inv_res.json()["slots"]) > 0

        combat_res = client.get(f"/api/characters/{cid}/combat-stats")
        assert combat_res.status_code == 200
        combat_data = combat_res.json()
        assert combat_data["armor_class"] == created["armor_class"]
        assert any(a["name"] == "Mace" for a in combat_data["attacks"])

        spell_res = client.get(f"/api/characters/{cid}/spells")
        assert spell_res.status_code == 200
        spell_data = spell_res.json()
        assert len(spell_data["castable_spells"]) > 0
        l1 = next(s for s in spell_data["slots"] if s["level"] == 1)
        assert l1["available"] == 2

        bg_res = client.get(f"/api/characters/{cid}/background")
        assert bg_res.status_code == 200
        assert bg_res.json()["background_known"] is True

        skills_res = client.get(f"/api/characters/{cid}/skills")
        assert skills_res.status_code == 200

        lang_res = client.get(f"/api/characters/{cid}/languages/choices")
        assert lang_res.status_code == 200
        assert "common" in lang_res.json()["known_languages"]

    def test_end_to_end_launch_with_starter_adventure(self, client):
        char = client.post(
            "/api/characters/starters/create",
            json={"starter_id": "torin-ironshield"},
        ).json()
        world = client.post(
            "/api/adventures/start",
            json={"adventure_id": "cursed-mines"},
        ).json()
        game = client.post(
            "/api/game/create",
            json={
                "name": "The Cursed Mines of Emberdeep",
                "character_id": char["id"],
                "world_id": world["world_id"],
            },
        )
        assert game.status_code == 200
        assert game.json()["game_id"] > 0
