"""
Tests for the actions-only DSPy planner used by streaming turns.

Covers: signature has no narration output, module returns only
game_actions, non-dict / non-list results are filtered, failure
degrades to [], singleton caching, and the game.py wrapper.
"""
import asyncio
from unittest.mock import MagicMock, patch

import dspy

from app.llm.action_planner import (
    ActionPlannerModule,
    PlanGameActions,
    get_action_planner_module,
)


class TestPlanGameActionsSignature:
    def test_inputs_and_outputs(self):
        assert "situation" in PlanGameActions.input_fields
        assert "game_actions" in PlanGameActions.output_fields
        # Actions-only: no narration may be generated (and discarded).
        assert "narration" not in PlanGameActions.output_fields


class TestActionPlannerModule:
    def test_forward_returns_only_actions(self):
        mod = ActionPlannerModule()
        mock_result = dspy.Prediction(game_actions=[
            {"function": "roll_dice", "label": "Perception",
             "args": {"sides": 20, "modifier": 3, "dc": 15}},
        ])
        with patch.object(mod, "generate", return_value=mock_result):
            result = mod(situation="You search the room.")
        assert result.game_actions[0]["function"] == "roll_dice"
        assert not hasattr(result, "narration")

    def test_forward_empty_actions(self):
        mod = ActionPlannerModule()
        with patch.object(mod, "generate",
                          return_value=dspy.Prediction(game_actions=[])):
            assert mod(situation="Evening falls.").game_actions == []

    def test_forward_filters_non_dicts_and_non_list(self):
        mod = ActionPlannerModule()
        good = {"function": "roll_initiative", "label": "Init", "args": {}}
        with patch.object(mod, "generate",
                          return_value=dspy.Prediction(
                              game_actions=[good, "junk", None])):
            assert mod(situation="Combat!").game_actions == [good]
        with patch.object(mod, "generate",
                          return_value=dspy.Prediction(game_actions="junk")):
            assert mod(situation="Combat!").game_actions == []

    def test_forward_failure_returns_empty(self):
        mod = ActionPlannerModule()
        with patch.object(mod, "generate", side_effect=RuntimeError("boom")):
            assert mod(situation="A dragon approaches.").game_actions == []

    def test_singleton_is_cached(self):
        first = get_action_planner_module()
        assert get_action_planner_module() is first


class TestPlanGameActionsWrapper:
    def test_wrapper_returns_actions_only(self):
        from app.api import game as game_module

        mock_module = MagicMock(return_value=dspy.Prediction(game_actions=[
            {"function": "roll_dice", "label": "Check", "args": {"sides": 20}},
        ]))
        with patch.object(game_module, "get_action_planner_module",
                          return_value=mock_module), \
             patch.object(game_module, "ensure_dspy_configured"):
            actions = asyncio.run(game_module._plan_game_actions("Search."))
        assert [a["function"] for a in actions] == ["roll_dice"]
        mock_module.assert_called_once_with(situation="Search.")
