"""Tests for the single post-narration turn-updates prediction.

Covers: signature fields, module makes one prediction and degrades to
empty fields on failure, singleton caching, deterministic application
(quests/mood/flags/suggestions) in game.py, single call off the event
loop, and failure returning the original game_state.
"""
import asyncio
import threading
from unittest.mock import MagicMock, patch

import dspy

from app.api import game as game_module
from app.engine.quests import extract_quest_log_from_game_state
from app.engine.world_state import extract_world_state_from_game_state
from app.llm.turn_updates import (
    AnalyzeTurn,
    TurnUpdatesModule,
    get_turn_updates_module,
)

_EMPTY = dict(
    quests_offered=[], quests_completed=[], quests_failed=[],
    information_revealed=[], npc_mood_changes=[],
    flags_to_set=[], flags_to_clear=[], action_suggestions=[],
)


def _full_prediction(**overrides):
    return dspy.Prediction(**{**_EMPTY, **overrides})


class TestAnalyzeTurnSignature:
    def test_inputs_and_outputs(self):
        assert set(AnalyzeTurn.input_fields) == {"narration", "existing_quests"}
        assert set(AnalyzeTurn.output_fields) == {
            "quests_offered", "quests_completed", "quests_failed",
            "information_revealed", "npc_mood_changes",
            "flags_to_set", "flags_to_clear", "action_suggestions",
        }


class TestTurnUpdatesModule:
    def test_forward_makes_one_prediction(self):
        mod = TurnUpdatesModule()
        with patch.object(mod, "predict", return_value=_full_prediction()) as predict:
            result = mod(narration="Eldrin offers a task.", existing_quests=["Old Quest"])
        predict.assert_called_once_with(narration="Eldrin offers a task.", existing_quests=["Old Quest"])
        assert result.action_suggestions == []

    def test_forward_defaults_existing_quests_to_empty(self):
        mod = TurnUpdatesModule()
        with patch.object(mod, "predict", return_value=_full_prediction()) as predict:
            mod(narration="Narration.")
        assert predict.call_args.kwargs["existing_quests"] == []

    def test_forward_failure_returns_empty_fields(self):
        mod = TurnUpdatesModule()
        with patch.object(mod, "predict", side_effect=RuntimeError("boom")):
            result = mod(narration="Narration.")
        for field, value in _EMPTY.items():
            assert getattr(result, field) == value

    def test_singleton_is_cached(self):
        assert get_turn_updates_module() is get_turn_updates_module()


class TestApplyQuestUpdates:
    def test_offered_completed_failed_and_info(self):
        state, info = game_module._apply_quest_updates(
            _full_prediction(
                quests_offered=[{
                    "title": "Find the Amulet", "description": "d",
                    "giver": "Eldrin", "objective": "o",
                }],
                information_revealed=["The amulet is cursed."],
            ),
            {},
        )
        quests = extract_quest_log_from_game_state(state).quests
        assert [q.title for q in quests] == ["Find the Amulet"]
        assert quests[0].status == "active"
        assert info == ["The amulet is cursed."]

    def test_completion_only_affects_active_quests(self):
        state, _ = game_module._apply_quest_updates(
            _full_prediction(quests_offered=[{"title": "A"}]), {},
        )
        state, _ = game_module._apply_quest_updates(
            _full_prediction(quests_completed=["a"]), state,
        )
        assert extract_quest_log_from_game_state(state).quests[0].status == "completed"
        # Already-completed quest must not be flipped to failed.
        state, _ = game_module._apply_quest_updates(
            _full_prediction(quests_failed=["A"]), state,
        )
        assert extract_quest_log_from_game_state(state).quests[0].status == "completed"


class TestApplyGameFlagUpdates:
    def test_set_and_clear_strips_and_skips_blanks(self):
        state = game_module._apply_game_flag_updates(
            _full_prediction(flags_to_set=[" met_king ", "", "  "],
                             flags_to_clear=["village_safe"]),
            {},
        )
        ws = extract_world_state_from_game_state(state)
        assert ws.story_flags == {"met_king": True, "village_safe": False}


class TestApplyTurnUpdates:
    def test_single_call_off_loop_applies_all_fields(self):
        seen_threads = []

        def fake_module(**kwargs):
            seen_threads.append(threading.current_thread().name)
            return _full_prediction(
                quests_offered=[{"title": "Find the Amulet"}],
                npc_mood_changes=[{
                    "npc_name": "Eldrin", "mood_change": "positive",
                    "trust_change": 10, "reason": "Helped",
                }],
                flags_to_set=["met_eldrin"],
                action_suggestions=["  Ask Eldrin for clues  ", ""],
            )

        mock_module = MagicMock(side_effect=fake_module)
        game_state = {"location": "Town"}
        with patch.object(game_module, "get_turn_updates_module", return_value=mock_module), \
             patch.object(game_module, "ensure_dspy_configured"):
            updated, suggestions = asyncio.run(
                game_module._apply_turn_updates("Eldrin smiles.", game_state))

        mock_module.assert_called_once_with(narration="Eldrin smiles.", existing_quests=[])
        assert seen_threads and seen_threads[0] != threading.current_thread().name
        assert suggestions == ["Ask Eldrin for clues"]
        assert [q.title for q in extract_quest_log_from_game_state(updated).quests] == ["Find the Amulet"]
        ws = extract_world_state_from_game_state(updated)
        assert ws.npc_relationships["Eldrin"].trust == 10
        assert ws.story_flags == {"met_eldrin": True}
        assert updated["location"] == "Town"

    def test_existing_active_titles_passed_to_prediction(self):
        state, _ = game_module._apply_quest_updates(
            _full_prediction(quests_offered=[{"title": "Old Quest"}]), {},
        )
        mock_module = MagicMock(return_value=_full_prediction())
        with patch.object(game_module, "get_turn_updates_module", return_value=mock_module), \
             patch.object(game_module, "ensure_dspy_configured"):
            asyncio.run(game_module._apply_turn_updates("Narration.", state))
        assert mock_module.call_args.kwargs["existing_quests"] == ["Old Quest"]

    def test_failure_returns_original_state_and_no_suggestions(self):
        game_state = {"location": "Town"}
        with patch.object(game_module, "get_turn_updates_module",
                          side_effect=RuntimeError("LLM down")):
            updated, suggestions = asyncio.run(
                game_module._apply_turn_updates("Narration.", game_state))
        assert updated is game_state
        assert suggestions == []

    def test_turn_completion_result_includes_active_quests(self):
        from app.engine.turn_completion import _result
        state = {
            "_turn": {"id": "t1", "suggestions": ["Explore"]},
            "quest_log": {"quests": [], "next_id": 2},
            "active_quests": ["End the Curse"],
            "world_state": {},
        }
        res = _result(state, 1)
        assert res["updates"]["active_quests"] == ["End the Curse"]
