"""
Tests for scene-driven encounter bootstrapping when the DM emits roll_initiative
with no active encounter loaded.
"""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest

from app.api.game import _resolve_game_actions
from app.engine.encounters import pick_scene_enemies
from app.engine.spells import get_starting_spellbook
from app.models.models import Character, GameSave, World


def _make_wizard(db_session, *, level: int = 1) -> Character:
    sb = get_starting_spellbook("wizard", level)
    char = Character(
        name="Lyra Starweaver",
        race="Elf",
        char_class="Wizard",
        level=level,
        strength=8,
        dexterity=13,
        constitution=14,
        intelligence=15,
        wisdom=12,
        charisma=10,
        max_hp=8,
        current_hp=8,
        armor_class=11,
        speed=30,
        spells=json.dumps(sb.to_dict()),
    )
    db_session.add(char)
    db_session.commit()
    db_session.refresh(char)
    return char


class TestPickSceneEnemies:
    def test_matches_cultists_and_count(self):
        enemies = pick_scene_enemies("Two hooded figures chant beside the boundary stone.", party_level=1)
        assert len(enemies) == 2
        assert enemies[0]["name"] == "Cultist 1"
        assert enemies[1]["name"] == "Cultist 2"
        assert enemies[0]["max_hp"] == 9
        assert enemies[0]["armor_class"] == 12
        assert enemies[0]["attacks"][0]["damage_dice_sides"] == 6

    def test_respects_level_one_cr_cap_and_caps_group_size(self):
        # Dragon isn't matched; Guard (CR 2) exceeds L1 max_cr (0.5) so falls back
        guards = pick_scene_enemies("Three guards rush in!", party_level=1)
        assert len(guards) == 2
        assert all(e["cr"] <= 0.5 for e in guards)

    def test_matches_single_wolf_and_parses_2d4(self):
        wolves = pick_scene_enemies("A lone wolf snarls from the brush.", party_level=1)
        assert len(wolves) == 1
        assert wolves[0]["name"] == "Wolf"
        assert wolves[0]["attacks"][0]["damage_dice_count"] == 2
        assert wolves[0]["attacks"][0]["damage_dice_sides"] == 4

    def test_fallback_when_no_keyword_matches(self):
        enemies = pick_scene_enemies("Something shifts in the mist.", party_level=1)
        assert len(enemies) >= 1
        assert enemies[0]["max_hp"] > 1


class TestAutoBootstrapEncounter:
    def test_roll_initiative_without_encounter_creates_battlemap_and_starts_combat(self, db_session):
        char = _make_wizard(db_session)
        gs = {"location": "Pine Clearing", "in_combat": False}
        events, updated = _resolve_game_actions(
            [{"function": "roll_initiative", "label": "Roll initiative", "args": {}}],
            gs,
            character=char,
            scene_context="Two hooded figures stand beside a blackened stone.",
        )
        assert len(events) == 1
        assert events[0].type.value == "initiative"
        assert updated["in_combat"] is True
        combat = updated["combat"]
        assert combat["started"] is True
        assert combat["round_number"] == 1
        assert combat["current_turn_index"] == 0
        assert combat["battlemap"]["width"] > 0
        enemies = [c for c in combat["combatants"] if c["side"] == "enemy"]
        assert len(enemies) == 2
        assert all(e["name"].startswith("Cultist") for e in enemies)

    @pytest.mark.parametrize("init_first", [True, False])
    def test_opening_magic_missile_plus_initiative_hits_real_enemy(self, db_session, init_first):
        char = _make_wizard(db_session)
        gs = {"location": "Pine Clearing", "in_combat": False}
        cast_action = {
            "function": "cast_spell",
            "label": "Magic Missile",
            "args": {"spell_id": "magic_missile"},
        }
        init_action = {"function": "roll_initiative", "label": "Init", "args": {}}
        actions = [init_action, cast_action] if init_first else [cast_action, init_action]

        events, updated = _resolve_game_actions(
            actions,
            gs,
            character=char,
            scene_context="Two hooded figures hold a metal instrument.",
        )
        spell_ev = next(e for e in events if e.type.value == "spell_cast")
        init_ev = next(e for e in events if e.type.value == "initiative")
        assert init_ev.data["combatants"]
        assert spell_ev.data["success"] is True
        assert spell_ev.data["target"] == "Cultist 1"
        assert spell_ev.data["target_max_hp"] == 9
        assert 0 <= spell_ev.data["target_remaining_hp"] < 9
        assert updated["in_combat"] is True
        # Real level-1 spell slot spent (slots_used is 0-indexed: level 1 -> index 0)
        sb = json.loads(char.spells)
        assert sb["slots_used"][0] == 1

    def test_single_enemy_killed_by_opener_leaves_combat_inactive(self, db_session):
        char = _make_wizard(db_session)
        gs = {"location": "Pine Clearing", "in_combat": False}
        with patch("app.engine.spells.roll_dice") as mock_roll:
            from app.engine.dice import RollResult
            mock_roll.return_value = RollResult(rolls=[4, 4, 4], modifier=3, total=15, description="3d4+3")
            events, updated = _resolve_game_actions(
                [
                    {"function": "roll_initiative", "label": "Init", "args": {}},
                    {"function": "cast_spell", "label": "Magic Missile", "args": {"spell_id": "magic_missile"}},
                ],
                gs,
                character=char,
                scene_context="A single cultist blocks the path.",
            )
        spell_ev = next(e for e in events if e.type.value == "spell_cast")
        assert spell_ev.data["target_remaining_hp"] == 0
        assert updated["in_combat"] is False

    def test_streaming_turn_returns_combat_battlemap_on_roll_initiative(self, client, db_session):
        char = _make_wizard(db_session)
        world = World(name="Emberdeep", description="Mines", world_data="{}", tone="heroic")
        db_session.add(world)
        db_session.commit()
        db_session.refresh(world)
        save = GameSave(
            name="Test",
            character_id=char.id,
            world_id=world.id,
            game_state=json.dumps({"location": "Oakhollow North Gate", "in_combat": False}),
            story_log=json.dumps([
                {"role": "dm", "content": "Two hooded figures stand near a blackened stone.", "timestamp": "t0"},
            ]),
        )
        db_session.add(save)
        db_session.commit()
        db_session.refresh(save)

        async def _fake_stream(*_args, **_kwargs):
            yield "Combat begins!"

        planned = [
            {"function": "roll_initiative", "label": "Init", "args": {}},
            {"function": "cast_spell", "label": "Magic Missile", "args": {"spell_id": "magic_missile"}},
        ]
        with patch("app.api.game.stream_narration_dspy", new=_fake_stream), \
             patch("app.api.game._plan_game_actions", new=AsyncMock(return_value=planned)):
            res = client.post(
                f"/api/game/{save.id}/action/stream",
                json={"action": "I cast Magic Missile at the hooded figure! Roll initiative!"},
            )
        assert res.status_code == 200
        blocks = [b for b in res.text.split("\n\n") if b.strip()]
        payloads = [json.loads(line[6:]) for b in blocks for line in b.split("\n") if line.startswith("data: ")]
        done = next(p for p in payloads if p["type"] == "done")
        assert done["combat_active"] is True
        assert done["turn"]["combat"]["in_combat"] is True
        assert done["turn"]["combat"]["round"] == 1
        assert done["turn"]["combat"]["encounter"]["battlemap"] is not None
