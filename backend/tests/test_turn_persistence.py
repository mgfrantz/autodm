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
