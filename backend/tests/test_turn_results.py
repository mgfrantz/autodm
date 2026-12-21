"""Regression tests for the engine-to-narrator boundary."""
from app.api.game import _format_check_results
from app.engine.game_events import GameEvent


def test_resolved_rolls_reach_narrator_with_actual_outcomes():
    prompt = _format_check_results([
        GameEvent.dice_roll("Pick lock", [9], 3, 12, dc=12, success=True),
        GameEvent.dice_roll("Keep balance", [7], -1, 6, dc=10, success=False),
        GameEvent.dice_roll("Fire damage", [3, 4], 0, 7),
    ])
    assert "Pick lock: 12 vs DC 12 → SUCCESS" in prompt
    assert "Keep balance: 6 vs DC 10 → FAILURE" in prompt
    assert "Fire damage: 7" in prompt
    assert "d20" not in prompt


def test_pending_checks_have_no_fabricated_outcome():
    assert _format_check_results([GameEvent.check_prompt(skill="Stealth", dc=15)]) == ""


def test_planner_and_narrator_receive_distinct_context(client, db_session, character, world, monkeypatch):
    from app.api import game
    from app.models.models import GameSave

    save = GameSave(name="Vault", character_id=character.id, world_id=world.id)
    db_session.add(save)
    db_session.commit()
    prompts = {}

    async def plan(situation):
        prompts["plan"] = situation
        return [
            {"function": "roll_dice", "label": "Spot trap", "args": {"dc": 30}},
            {"function": "give_item", "label": "Key", "args": {"item_name": "Iron key"}},
        ]

    async def narrate(user_prompt):
        prompts["narrate"] = user_prompt
        yield "A key glints."

    monkeypatch.setattr(game, "_plan_game_actions", plan)
    monkeypatch.setattr(game, "stream_narration_dspy", narrate)
    response = client.post(f"/api/game/{save.id}/action/stream", json={"action": "Search the vault"})
    assert "done" in response.text
    assert "Search the vault" in prompts["plan"]
    assert "Narrate the outcome" not in prompts["plan"]
    assert "vs DC 30 → FAILURE" in prompts["narrate"]
    assert "Iron key" in prompts["narrate"]
    db_session.refresh(character)
    assert "Iron key" in character.inventory


def test_malformed_quest_data_cannot_close_an_unrelated_quest():
    from types import SimpleNamespace
    from app.api.game import _apply_quest_updates

    prediction = SimpleNamespace(
        quests_offered=[{"title": "Find the key"}, {"title": 42}],
        quests_completed=[""],
        quests_failed=["  "],
    )
    state, _ = _apply_quest_updates(prediction, {})
    quests = state["quest_log"]["quests"]
    assert [(q["title"], q["status"]) for q in quests] == [("Find the key", "active")]
