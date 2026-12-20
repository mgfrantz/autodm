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
