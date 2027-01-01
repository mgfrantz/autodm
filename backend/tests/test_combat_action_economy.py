"""Tests for REST combat action economy, off-hand guards, and combat spellcasting."""
from __future__ import annotations

import json
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.engine.dice import RollResult
from app.engine.spells import get_spell, get_starting_spellbook
from app.models.models import Character, GameSave, World


def _setup_game(
    client: TestClient,
    db_session,
    *,
    char_class: str = "Wizard",
    level: int = 1,
    weapons: list[dict] | None = None,
    enemies: list[dict] | None = None,
    with_spellbook: bool = True,
) -> tuple[Character, GameSave]:
    sb = get_starting_spellbook(char_class.lower(), level) if with_spellbook else None
    char = Character(
        name="Test Hero",
        race="Elf",
        char_class=char_class,
        level=level,
        strength=12,
        dexterity=14,
        constitution=14,
        intelligence=16,
        wisdom=12,
        charisma=10,
        max_hp=12,
        current_hp=12,
        armor_class=12,
        speed=30,
        spells=json.dumps(sb.to_dict()) if sb else None,
    )
    db_session.add(char)
    db_session.flush()
    world = World(name="Test World", description="d", world_data="{}", tone="heroic")
    db_session.add(world)
    db_session.flush()
    save = GameSave(
        name="Test Game",
        character_id=char.id,
        world_id=world.id,
        game_state=json.dumps({"location": "Hall"}),
        story_log="[]",
        current_act=1,
        xp=0,
    )
    db_session.add(save)
    db_session.commit()

    start_res = client.post(
        f"/api/game/{save.id}/combat/start",
        json={
            "enemies": enemies or [
                {"name": "Goblin 1", "max_hp": 10, "armor_class": 12, "cr": 0.25, "attacks": []},
            ]
        },
    )
    assert start_res.status_code == 200

    # Ensure player's turn and optionally override weapon attacks.
    save = db_session.get(GameSave, save.id)
    gs = json.loads(save.game_state)
    combat = gs["combat"]
    combat["current_turn_index"] = combat["turn_order_ids"].index("player")
    if weapons is not None:
        player = next(c for c in combat["combatants"] if c["id"] == "player")
        player["attacks"] = weapons
    save.game_state = json.dumps(gs)
    db_session.commit()
    return char, save


def test_attack_action_economy_and_reset(client: TestClient, db_session):
    _, save = _setup_game(
        client,
        db_session,
        weapons=[{
            "name": "Quarterstaff",
            "attack_bonus": 4,
            "damage_dice_count": 1,
            "damage_dice_sides": 6,
            "damage_bonus": 0,
            "damage_type": "bludgeoning",
            "ranged": False,
        }],
    )
    first = client.post(
        f"/api/game/{save.id}/combat/attack",
        json={"attacker_id": "player", "target_id": "enemy_1", "attack_name": "Quarterstaff"},
    )
    assert first.status_code == 200
    player = next(c for c in first.json()["encounter"]["combatants"] if c["id"] == "player")
    assert "action" in player["spent_actions"]
    assert "attack" in player["spent_actions"]

    second = client.post(
        f"/api/game/{save.id}/combat/attack",
        json={"attacker_id": "player", "target_id": "enemy_1", "attack_name": "Quarterstaff"},
    )
    assert second.status_code == 400
    assert "already used your action" in second.json()["detail"].lower()

    # Advance through enemy back to player -> spent_actions resets.
    assert client.post(f"/api/game/{save.id}/combat/next-turn").status_code == 200
    assert client.post(f"/api/game/{save.id}/combat/next-turn").status_code == 200
    again = client.post(
        f"/api/game/{save.id}/combat/attack",
        json={"attacker_id": "player", "target_id": "enemy_1", "attack_name": "Quarterstaff"},
    )
    assert again.status_code == 200


def test_level_five_fighter_gets_extra_attack(client: TestClient, db_session):
    _, save = _setup_game(
        client,
        db_session,
        char_class="Fighter",
        level=5,
        with_spellbook=False,
        weapons=[{
            "name": "Longsword",
            "attack_bonus": 6,
            "damage_dice_count": 1,
            "damage_dice_sides": 8,
            "damage_bonus": 3,
            "damage_type": "slashing",
            "ranged": False,
        }],
        enemies=[{"name": "Ogre", "max_hp": 60, "armor_class": 11, "attacks": []}],
    )
    r1 = client.post(
        f"/api/game/{save.id}/combat/attack",
        json={"attacker_id": "player", "target_id": "enemy_1", "attack_name": "Longsword"},
    )
    r2 = client.post(
        f"/api/game/{save.id}/combat/attack",
        json={"attacker_id": "player", "target_id": "enemy_1", "attack_name": "Longsword"},
    )
    r3 = client.post(
        f"/api/game/{save.id}/combat/attack",
        json={"attacker_id": "player", "target_id": "enemy_1", "attack_name": "Longsword"},
    )
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r3.status_code == 400


def test_off_hand_attack_requires_prior_attack_and_light_weapon(client: TestClient, db_session):
    # Wizard with Quarterstaff (not light)
    _, save = _setup_game(
        client,
        db_session,
        weapons=[{
            "name": "Quarterstaff",
            "attack_bonus": 4,
            "damage_dice_count": 1,
            "damage_dice_sides": 6,
            "damage_bonus": 0,
            "damage_type": "bludgeoning",
            "ranged": False,
        }],
    )
    no_atk = client.post(
        f"/api/game/{save.id}/combat/action",
        json={"combatant_id": "player", "action": "off-hand-attack", "target_id": "enemy_1"},
    )
    assert no_atk.status_code == 400
    assert "attack action" in no_atk.json()["detail"].lower()

    assert client.post(
        f"/api/game/{save.id}/combat/attack",
        json={"attacker_id": "player", "target_id": "enemy_1", "attack_name": "Quarterstaff"},
    ).status_code == 200
    not_light = client.post(
        f"/api/game/{save.id}/combat/action",
        json={"combatant_id": "player", "action": "off-hand-attack", "target_id": "enemy_1"},
    )
    assert not_light.status_code == 400
    assert "light melee weapon" in not_light.json()["detail"].lower()

    # Rogue with Dagger (light) can take one off-hand attack after Attack.
    _, rogue_save = _setup_game(
        client,
        db_session,
        char_class="Rogue",
        with_spellbook=False,
        weapons=[{
            "name": "Dagger",
            "attack_bonus": 5,
            "damage_dice_count": 1,
            "damage_dice_sides": 4,
            "damage_bonus": 2,
            "damage_type": "piercing",
            "ranged": False,
        }],
        enemies=[{"name": "Ogre", "max_hp": 40, "armor_class": 11, "attacks": []}],
    )
    assert client.post(
        f"/api/game/{rogue_save.id}/combat/attack",
        json={"attacker_id": "player", "target_id": "enemy_1", "attack_name": "Dagger"},
    ).status_code == 200
    oh1 = client.post(
        f"/api/game/{rogue_save.id}/combat/action",
        json={"combatant_id": "player", "action": "off-hand-attack", "target_id": "enemy_1"},
    )
    assert oh1.status_code == 200
    oh2 = client.post(
        f"/api/game/{rogue_save.id}/combat/action",
        json={"combatant_id": "player", "action": "off-hand-attack", "target_id": "enemy_1"},
    )
    assert oh2.status_code == 400
    assert "bonus action" in oh2.json()["detail"].lower()


def test_combat_cast_spell_damages_enemy_spends_slot_logs_and_blocks_second_action(
    client: TestClient,
    db_session,
):
    char, save = _setup_game(
        client,
        db_session,
        enemies=[{"name": "Goblin 1", "max_hp": 7, "armor_class": 15, "cr": 0.25, "attacks": []}],
    )
    with patch("app.engine.spells.roll_dice") as mock_roll:
        mock_roll.return_value = RollResult(rolls=[3, 3, 2], modifier=3, total=11, description="3d4+3")
        res = client.post(
            f"/api/game/{save.id}/combat/cast-spell",
            json={"spell_id": "magic_missile", "slot_level": 1, "target_id": "enemy_1"},
        )
    assert res.status_code == 200
    data = res.json()
    assert data["result"]["damage"] == 11
    assert data["result"]["target_id"] == "enemy_1"
    assert data["result"]["target_remaining_hp"] == 0
    assert data["combat_active"] is False
    assert data["winner"] == "player"

    db_session.refresh(char)
    sb = json.loads(char.spells)
    assert sb["slots_used"][0] == 1

    state = client.get(f"/api/game/{save.id}/state").json()
    assert any("Magic Missile" in entry["content"] and "Goblin 1" in entry["content"] for entry in state["story_log"])

    # Verify action economy blocks casting a second 1-action spell when still in combat.
    _, save2 = _setup_game(
        client,
        db_session,
        enemies=[{"name": "Ogre", "max_hp": 40, "armor_class": 11, "attacks": []}],
    )
    assert client.post(
        f"/api/game/{save2.id}/combat/cast-spell",
        json={"spell_id": "magic_missile", "slot_level": 1, "target_id": "enemy_1"},
    ).status_code == 200
    second_spell = client.post(
        f"/api/game/{save2.id}/combat/cast-spell",
        json={"spell_id": "fire_bolt", "target_id": "enemy_1"},
    )
    assert second_spell.status_code == 400
    second_attack = client.post(
        f"/api/game/{save2.id}/combat/attack",
        json={"attacker_id": "player", "target_id": "enemy_1", "attack_name": "Fire Bolt"},
    )
    assert second_attack.status_code == 400


def test_magic_missile_damage_bonus_and_wizard_starting_spells():
    mm = get_spell("magic_missile")
    assert mm is not None
    assert mm.damage_dice_count == 3
    assert mm.damage_dice_sides == 4
    assert mm.damage_bonus == 3
    for _ in range(25):
        dmg = mm.roll_damage(1, 1)
        assert 6 <= dmg <= 15

    wiz = get_starting_spellbook("wizard", 1)
    assert "shield_of_faith" not in wiz.known_spells
    assert "sleep" in wiz.known_spells
