"""Stream completion must correspond to a committed turn."""
import json

import pytest

from app.api import game
from app.models.models import GameSave


@pytest.fixture
def turn_save(db_session, character, world):
    save = GameSave(name="Tower", character_id=character.id, world_id=world.id)
    db_session.add(save)
    db_session.commit()
    return save


def _play(client, save):
    response = client.post(f"/api/game/{save.id}/action/stream", json={"action": "Look"})
    return [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith("data:")]


def test_stale_turn_cannot_overwrite_newer_state(client, db_session, turn_save, monkeypatch):
    async def stream(user_prompt):
        yield "You look around."
        turn_save.game_state = '{"location":"New room"}'
        db_session.commit()

    monkeypatch.setattr(game, "stream_narration_dspy", stream)
    events = _play(client, turn_save)
    assert events[-1]["type"] == "error"
    db_session.refresh(turn_save)
    assert json.loads(turn_save.game_state) == {"location": "New room"}
    assert json.loads(turn_save.story_log) == []


def test_empty_narration_does_not_commit(client, db_session, turn_save, monkeypatch):
    async def stream(user_prompt):
        yield "  "

    monkeypatch.setattr(game, "stream_narration_dspy", stream)
    events = _play(client, turn_save)
    assert events[-1]["type"] == "error"
    db_session.refresh(turn_save)
    assert json.loads(turn_save.story_log) == []


def test_character_conflict_rolls_back_story(client, db_session, turn_save, character, monkeypatch):
    async def plan(situation):
        return [{"function": "give_item", "label": "Key", "args": {"item_name": "Iron key"}}]

    async def stream(user_prompt):
        yield "You find a key."
        character.inventory = '[{"name":"Newer item"}]'
        db_session.commit()

    monkeypatch.setattr(game, "_plan_game_actions", plan)
    monkeypatch.setattr(game, "stream_narration_dspy", stream)
    events = _play(client, turn_save)
    assert events[-1]["type"] == "error"
    db_session.refresh(turn_save)
    db_session.refresh(character)
    assert json.loads(turn_save.story_log) == []
    assert json.loads(character.inventory) == [{"name": "Newer item"}]


@pytest.mark.asyncio
async def test_done_precedes_analysis_and_next_request_can_recover(
    db_session, turn_save, monkeypatch,
):
    from sqlalchemy.orm import sessionmaker
    from unittest.mock import AsyncMock

    factory = sessionmaker(bind=db_session.get_bind())
    async def plan(situation):
        return [{"function": "damage", "args": {"target_id": "player", "amount": 4}}]

    async def analyze(narration, state):
        state["world_state"] = {"story_flags": {"found": True}}
        return state, ["Explore"]

    monkeypatch.setattr(game, "_plan_game_actions", plan)
    analysis = AsyncMock(side_effect=analyze)
    monkeypatch.setattr(game, "_apply_turn_updates", analysis)
    response = await game.player_action_stream(turn_save.id, game.PlayerAction(action="Look"), factory)
    events = [json.loads(chunk[5:]) async for chunk in response.body_iterator]
    turn = events[-1]["turn"]
    assert turn["character"] == {"hp": 41}
    assert turn["entries"][0]["content"] == "Look"
    analysis.assert_not_called()
    db_session.refresh(turn_save)
    assert json.loads(turn_save.game_state)["_turn"]["pending"]
    assert turn_save.character.current_hp == 41

    # Simulate an interrupted response. A later request can finish the work.
    result = await game.turn_updates(turn_save.id, turn["id"], factory)
    assert result["action_suggestions"] == ["Explore"]
    assert result["updates"]["world_state"]["story_flags"]["found"]
    await response.background()
    analysis.assert_awaited_once()
    db_session.refresh(turn_save)
    assert json.loads(turn_save.game_state)["_turn"]["id"] == turn["id"]


def test_superseded_turn_cannot_return_old_suggestions(client, turn_save):
    first = _play(client, turn_save)[-1]["turn"]
    second = _play(client, turn_save)[-1]["turn"]
    assert first["id"] != second["id"]
    result = client.post(f"/api/game/{turn_save.id}/turns/{first['id']}/updates")
    assert result.status_code == 409


@pytest.mark.parametrize("stream", [True, False])
def test_owned_potion_skips_planner_and_applies_once(client, db_session, turn_save, character, monkeypatch, stream):
    from unittest.mock import AsyncMock
    from app.engine.inventory import Inventory, create_potion

    inventory = Inventory()
    inventory.add_item(create_potion("Healing Potion", "Restores HP", uses=1))
    character.inventory = json.dumps(inventory.to_dict())
    character.current_hp = 10
    db_session.commit()
    planner = AsyncMock(side_effect=AssertionError("Unexpected planning call"))
    monkeypatch.setattr(game, "_plan_game_actions", planner)
    monkeypatch.setattr(game, "_dm_actionable_narrate", planner)
    path = f"/api/game/{turn_save.id}/action" + ("/stream" if stream else "")
    response = client.post(path, json={"action": "Drink a healing potion"})
    assert response.status_code == 200
    planner.assert_not_awaited()
    db_session.refresh(character)
    db_session.refresh(turn_save)
    assert 13 <= character.current_hp <= 20
    mechanics = json.loads(turn_save.story_log)[-1]["mechanics"]
    assert [a["function"] for a in mechanics["actions"]] == ["use_item"]
    assert len(mechanics["events"]) == 1
