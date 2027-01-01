"""Unit and API tests for tactical combat battlemaps."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.engine.battlemap import (
    TILE_COVER,
    TILE_FLOOR,
    BattleMap,
    attack_range_ft,
    distance_feet,
    has_half_cover,
    move_combatant,
    push_combatant,
)
from app.engine.combat import Attack, Combatant, Encounter
from app.engine.combat_actions import attempt_shove
from app.models.models import Character, GameSave, World


def _seed_game(db_session, *, location: str = "Frostspire Stone Bridge", speed: int = 30) -> GameSave:
    char = Character(
        name="Kaelen",
        race="Human",
        char_class="Fighter",
        level=2,
        background="Soldier",
        strength=16,
        dexterity=14,
        constitution=14,
        intelligence=10,
        wisdom=12,
        charisma=10,
        max_hp=20,
        current_hp=20,
        armor_class=16,
        speed=speed,
    )
    db_session.add(char)
    db_session.flush()
    world = World(
        name="Frostspire",
        description="Cold peaks.",
        world_data='{"starting_settlement": {"name": "Oakhaven"}}',
        tone="heroic fantasy",
    )
    db_session.add(world)
    db_session.flush()
    save = GameSave(
        name="Battlemap Test",
        character_id=char.id,
        world_id=world.id,
        game_state=json.dumps({"location": location}),
        story_log="[]",
        current_act=1,
        xp=0,
    )
    db_session.add(save)
    db_session.commit()
    return save


def test_distance_cover_and_attack_range():
    assert distance_feet(2, 3, 2, 3) == 0
    assert distance_feet(2, 3, 5, 4) == 15
    assert distance_feet(0, 0, 1, 1) == 5

    assert attack_range_ft(Attack(name="Longsword")) == 5
    assert attack_range_ft(Attack(name="Halberd")) == 10
    assert attack_range_ft(Attack(name="Longbow", ranged=True)) == 60

    tiles = [
        [TILE_FLOOR, TILE_COVER, TILE_FLOOR],
        [TILE_FLOOR, TILE_FLOOR, TILE_FLOOR],
    ]
    bm = BattleMap(width=3, height=2, theme="bridge", label="Bridge", tiles=tiles)
    assert has_half_cover(bm, 0, 0) is True
    assert has_half_cover(bm, 2, 0) is True
    assert has_half_cover(bm, 1, 1) is True
    assert has_half_cover(bm, 0, 1) is False


def test_opportunity_attack_warning_and_disengage():
    player = Combatant(id="player", name="Hero", side="player", max_hp=20, armor_class=16, speed=30, x=2, y=2)
    goblin = Combatant(id="enemy_1", name="Goblin", side="enemy", max_hp=7, armor_class=13, x=3, y=2)
    enc = Encounter([player, goblin])
    enc.battlemap = BattleMap(width=6, height=6, theme="dungeon", label="Room")

    res = move_combatant(enc, player, 0, 2)
    assert res.provoked_opportunity_from == ["Goblin"]
    assert res.cost_ft == 10
    assert player.x == 0 and player.y == 2

    player.movement_used = 0
    player.disengaging = True
    move_combatant(enc, player, 2, 2)
    res2 = move_combatant(enc, player, 0, 2)
    assert res2.provoked_opportunity_from == []


def test_resolve_attack_enforce_range_and_half_cover(monkeypatch):
    tiles = [[TILE_FLOOR for _ in range(8)] for _ in range(4)]
    tiles[1][6] = TILE_COVER
    player = Combatant(
        id="player", name="Ranger", side="player", max_hp=20, armor_class=15, x=1, y=1,
        attacks=[Attack(name="Longsword", attack_bonus=5), Attack(name="Longbow", attack_bonus=5, ranged=True)],
    )
    goblin = Combatant(id="enemy_1", name="Goblin", side="enemy", max_hp=12, armor_class=13, x=5, y=1)
    enc = Encounter([player, goblin])
    enc.battlemap = BattleMap(width=8, height=4, theme="plains", label="Field", tiles=tiles)

    # Melee out of range raises ValueError when enforce_range=True, allowed when False.
    with pytest.raises(ValueError, match="range"):
        enc.resolve_attack(player, goblin, player.attacks[0], enforce_range=True)

    # Force a roll of 9 (+5 = 14): hits AC 13 normally, misses AC 15 with half cover.
    from app.engine import combat as combat_mod
    from app.engine.dice import RollResult

    monkeypatch.setattr(
        combat_mod,
        "roll_d20",
        lambda modifier=0, advantage=False, disadvantage=False: RollResult(
            rolls=[9], modifier=modifier, total=9 + modifier, description="1d20"
        ),
    )
    uncovered = enc.resolve_attack(player, goblin, player.attacks[1], enforce_range=True, apply_cover=False)
    assert uncovered.hit is True
    covered = enc.resolve_attack(player, goblin, player.attacks[1], enforce_range=True, apply_cover=True)
    assert covered.hit is False
    assert "half cover +2 AC" in covered.description


def test_shove_push_moves_target_on_grid(monkeypatch):
    player = Combatant(id="player", name="Fighter", side="player", max_hp=20, armor_class=16, strength=18, x=2, y=2)
    goblin = Combatant(id="enemy_1", name="Goblin", side="enemy", max_hp=7, armor_class=13, x=3, y=2)
    enc = Encounter([player, goblin])
    enc.battlemap = BattleMap(width=6, height=6, theme="dungeon", label="Room")

    assert push_combatant(enc, player, goblin, feet=5) == (4, 2)
    assert (goblin.x, goblin.y) == (4, 2)

    goblin.x, goblin.y = 3, 2
    from app.engine import combat_actions as ca_mod
    monkeypatch.setattr(
        ca_mod,
        "run_contest",
        lambda *a, **kw: ca_mod.ContestResult(
            attacker_skill="athletics", attacker_total=18, attacker_rolls=[14],
            defender_skill="athletics", defender_total=8, defender_rolls=[8],
            attacker_wins=True,
        ),
    )
    res = attempt_shove(enc, player, goblin, option="push")
    assert res.success is True
    assert res.details.get("pushed_to") == [4, 2]
    assert (goblin.x, goblin.y) == (4, 2)


def test_combat_api_battlemap_move_range_and_enemy_turn(client: TestClient, db_session):
    save = _seed_game(db_session)
    start_res = client.post(
        f"/api/game/{save.id}/combat/start",
        json={
            "enemies": [
                {
                    "name": "Frost Goblin",
                    "max_hp": 7,
                    "armor_class": 13,
                    "initiative_bonus": 1,
                    "speed": 30,
                    "attacks": [
                        {
                            "name": "Scimitar",
                            "attack_bonus": 4,
                            "damage_dice_count": 1,
                            "damage_dice_sides": 6,
                            "damage_bonus": 2,
                            "damage_type": "slashing",
                        }
                    ],
                }
            ]
        },
    )
    assert start_res.status_code == 200
    enc = start_res.json()["encounter"]
    bm = enc["battlemap"]
    assert bm["width"] == 12 and bm["height"] == 8
    assert bm["theme"] == "bridge"

    # Force player turn for deterministic move/range test.
    save = db_session.get(GameSave, save.id)
    gs = json.loads(save.game_state)
    player_idx = gs["combat"]["turn_order_ids"].index("player")
    gs["combat"]["current_turn_index"] = player_idx
    save.game_state = json.dumps(gs)
    db_session.commit()

    # Player starts at west flank (2, 4), goblin at east flank (8, 4) -> 30 ft away.
    oor = client.post(
        f"/api/game/{save.id}/combat/attack",
        json={
            "attacker_id": "player",
            "target_id": "enemy_1",
            "attack_name": "Longsword",
            "enforce_range": True,
        },
    )
    assert oor.status_code == 400

    # Default legacy attack without enforce_range still succeeds unchanged.
    legacy = client.post(
        f"/api/game/{save.id}/combat/attack",
        json={
            "attacker_id": "player",
            "target_id": "enemy_1",
            "attack_name": "Longsword",
        },
    )
    assert legacy.status_code == 200

    # If goblin survived, test move + enemy turn.
    if legacy.json()["combat_active"]:
        move_res = client.post(
            f"/api/game/{save.id}/combat/move",
            json={"combatant_id": "player", "to_x": 4, "to_y": 4},
        )
        assert move_res.status_code == 200
        assert move_res.json()["result"]["to_pos"] == [4, 4]

        # Advance to enemy turn and execute it.
        nt = client.post(f"/api/game/{save.id}/combat/next-turn")
        assert nt.status_code == 200
        assert nt.json()["current_turn_id"] == "enemy_1"

        et = client.post(f"/api/game/{save.id}/combat/enemy-turn")
        assert et.status_code == 200
        assert et.json()["actor"] == "Frost Goblin"
        assert et.json()["moved"] is not None or et.json()["attack"] is not None
