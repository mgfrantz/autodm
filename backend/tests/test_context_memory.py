"""Rolling summaries, keyword retrieval and token budget for ContextManager."""
from unittest.mock import Mock, patch

import dspy
import pytest

from app.engine.context import ContextManager, StorySummary


def _summary(**overrides):
    base = dict(
        summary="Hero met Aldric in Grimhollow.",
        npcs_met=["Aldric - wizard", "Elena - blacksmith"],
        key_locations=["Grimhollow", "Dragon's Lair"],
        active_quests=["Find the amulet", "Slay the dragon"],
        completed_quests=["Defeat the goblins"],
        current_act=1,
        last_summarized_at="2025-01-01",
        entries_summarized=0,
        summary_created_at="2025-01-01",
    )
    base.update(overrides)
    return StorySummary(**base)


def _module(**prediction):
    mock = Mock()
    mock.forward = Mock(return_value=dspy.Prediction(**prediction))
    return mock


def _patch(module):
    return patch("app.engine.context.ensure_dspy_configured"), patch(
        "app.engine.context.get_story_summary_module", return_value=module
    )


class TestRollingSummaries:
    @pytest.mark.asyncio
    async def test_summarize_retains_raw_tail(self):
        cm = ContextManager(keep_raw_entries=10)
        module = _module(summary="Summarized.", npcs_met=[], key_locations=[],
                          active_quests=[], completed_quests=[], current_act=1)
        log = [{"role": "dm", "content": f"Entry {i}"} for i in range(30)]
        with _patch(module)[0], _patch(module)[1]:
            summary = await cm.summarize_story(log, None)
        assert summary.entries_summarized == 20  # last 10 stay raw
        seen = module.forward.call_args[1]["story_entries"]
        assert "Entry 19" in seen and "Entry 29" not in seen

        context = cm.build_context(log, summary)

        assert "Entry 19" not in context  # only summarized, not in tail
        assert "Entry 29" in context  # raw tail retained verbatim

    @pytest.mark.asyncio
    async def test_summarize_merges_structured_fields(self):
        cm = ContextManager(keep_raw_entries=2)
        existing = _summary(entries_summarized=3)
        module = _module(summary="Continued.", npcs_met=["Borin - guard"],
                         key_locations=[], active_quests=[],
                         completed_quests=["Find the amulet"], current_act=2)
        log = [{"role": "dm", "content": f"Entry {i}"} for i in range(8)]
        with _patch(module)[0], _patch(module)[1]:
            summary = await cm.summarize_story(log, existing)
        assert summary.npcs_met == ["Aldric - wizard", "Elena - blacksmith", "Borin - guard"]
        assert "Grimhollow" in summary.key_locations
        assert "Find the amulet" not in summary.active_quests
        assert "Slay the dragon" in summary.active_quests
        assert "Find the amulet" in summary.completed_quests

    @pytest.mark.asyncio
    async def test_failure_preserves_existing_summary(self):
        cm = ContextManager()
        existing = _summary(entries_summarized=12)
        module = Mock()
        module.forward = Mock(side_effect=RuntimeError("LM down"))
        with _patch(module)[0], _patch(module)[1]:
            result = await cm.summarize_story([{"role": "dm", "content": "x"}] * 30, existing)
        assert result is existing  # caller may safely persist it
        assert result.entries_summarized == 12

    @pytest.mark.asyncio
    async def test_empty_prediction_preserves_existing_summary(self):
        cm = ContextManager()
        existing = _summary(entries_summarized=12)
        module = _module(summary="", npcs_met=[], key_locations=[],
                         active_quests=[], completed_quests=[], current_act=1)
        with _patch(module)[0], _patch(module)[1]:
            assert await cm.summarize_story([{"role": "dm", "content": "x"}] * 30, existing) is existing

    @pytest.mark.asyncio
    async def test_failure_without_existing_summary_raises(self):
        cm = ContextManager()
        module = Mock()
        module.forward = Mock(side_effect=RuntimeError("LM down"))
        with _patch(module)[0], _patch(module)[1]:
            with pytest.raises(RuntimeError):
                await cm.summarize_story([{"role": "dm", "content": "x"}] * 30, None)

    def test_should_summarize_stale_summary_retries(self):
        cm = ContextManager(summary_threshold=5)
        assert cm.should_summarize([{"role": "dm", "content": "x"}] * 6, _summary(entries_summarized=99))

    def test_from_dict_tolerates_missing_and_extra_fields(self):
        restored = StorySummary.from_dict({"summary": "Hi", "entries_summarized": 3, "bogus": 1})
        assert restored.summary == "Hi" and restored.npcs_met == [] and restored.current_act == 1


class TestKeywordRetrieval:
    def _log(self):
        return [
            {"role": "dm", "content": "Aldric hid the amulet in the cellar."},
            {"role": "dm", "content": "The market stalls were busy."},
            {"role": "dm", "content": "You rest at the inn."},
            {"role": "player", "content": "I search the cellar."},
        ]

    def test_player_action_filters_structured_and_retrieves_past(self):
        cm = ContextManager(keep_raw_entries=2)
        context = cm.build_context(self._log(), _summary(entries_summarized=2), player_action="Ask Aldric about the amulet")
        assert "Aldric - wizard" in context
        assert "Elena - blacksmith" not in context
        assert "Find the amulet" in context
        assert "Slay the dragon" not in context
        assert "RELEVANT PAST EVENTS:" in context
        assert "Aldric hid the amulet in the cellar." in context  # pre-recent event
        assert "The market stalls were busy." not in context  # irrelevant past
        # Recent tail kept, and not duplicated as a relevant past event.
        assert context.count("I search the cellar.") == 1

    def test_no_player_action_keeps_all_structured(self):
        cm = ContextManager(keep_raw_entries=2)
        context = cm.build_context(self._log(), _summary())
        assert "Elena - blacksmith" in context and "Slay the dragon" in context
        assert "RELEVANT PAST EVENTS:" not in context

    def test_positional_max_recent_entries_still_works(self):
        cm = ContextManager(keep_raw_entries=10)
        context = cm.build_context(self._log(), None, 2)
        assert "The market stalls" not in context and "You rest at the inn." in context


class TestTokenBudget:
    def test_per_call_budget_drops_oldest_recent(self):
        cm = ContextManager(keep_raw_entries=10)
        log = [{"role": "dm", "content": f"Entry {i} with some filler text"} for i in range(10)]
        context = cm.build_context(log, None, max_context_tokens=30)
        assert cm.get_estimated_tokens(context) <= 30
        assert "Entry 9" in context and "Entry 0" not in context

    def test_constructor_token_budget(self):
        cm = ContextManager(keep_raw_entries=10, max_context_tokens=30)
        assert cm.max_context_tokens == 30
        log = [{"role": "dm", "content": f"Entry {i} with some filler text"} for i in range(10)]
        assert cm.get_estimated_tokens(cm.build_context(log, None)) <= 30

    def test_tiny_budget_truncates_summary(self):
        cm = ContextManager()
        context = cm.build_context([], _summary(summary="Word " * 100), max_context_tokens=10)
        assert cm.get_estimated_tokens(context) <= 10

    def test_budget_keeps_summary_over_recent(self):
        cm = ContextManager(keep_raw_entries=10)
        log = [{"role": "dm", "content": f"Entry {i} filler"} for i in range(10)]
        context = cm.build_context(log, _summary(), max_context_tokens=40)
        assert "STORY SO FAR:" in context
