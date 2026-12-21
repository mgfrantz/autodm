from app.engine.game_events import GameEvent
from app.engine.turn_metrics import score_turn

ROLL = {
    "function": "roll_dice",
    "label": "Perception",
    "args": {"sides": 20, "modifier": 3, "dc": 15},
}
DAMAGE = {
    "function": "damage",
    "label": "Hit",
    "args": {"target_id": "goblin", "amount": 5},
}


def score(actions=None, events=None, narration="Borin smiles.", **overrides):
    kwargs = {
        "expected_functions": [],
        "continuity_terms": [],
        "expected_state": {},
        "actual_state": {},
    }
    kwargs.update(overrides)
    return score_turn(
        [ROLL, DAMAGE] if actions is None else actions,
        [] if events is None else events,
        narration,
        **kwargs,
    )


def test_perfect_turn_scores_one_and_counts_no_failures():
    result = score_turn(
        [ROLL, DAMAGE],
        [
            GameEvent.dice_roll(
                label="Perception",
                rolls=[14],
                modifier=3,
                total=17,
                dc=15,
                success=True,
            ).to_dict()
        ],
        "Borin the blacksmith hands over the key.",
        expected_functions=["roll_dice", "damage"],
        continuity_terms=["Borin", "key"],
        expected_state={"hp": 10},
        actual_state={"hp": 10, "extra": True},
    )
    assert result["tool_selection_accuracy"] == 1.0
    assert result["tool_selection_exact_match"] is True
    assert result["invalid_tool_count"] == 0
    assert result["valid_tool_count"] == 2
    assert result["event_count"] == 1
    assert result["failed_event_count"] == 0
    assert result["state_consistency"] == 1.0
    assert result["state_mismatches"] == []
    assert result["continuity_term_recall"] == 1.0


def test_tool_selection_is_positional_and_penalises_missing_or_swapped():
    missing = score(expected_functions=["roll_dice", "damage", "attack"])
    assert missing["tool_selection_accuracy"] == 2 / 3
    assert missing["tool_selection_exact_match"] is False

    swapped = score(expected_functions=["damage", "roll_dice"])
    assert swapped["tool_selection_accuracy"] == 0.0
    assert swapped["tool_selection_exact_match"] is False


def test_invalid_tool_count_uses_validate_actions():
    result = score_turn(
        [
            ROLL,
            {"function": "teleport", "label": "x", "args": {}},
            {
                "function": "damage",
                "label": "x",
                "args": {"target_id": "g", "amount": -1},
            },
        ],
        [],
        "",
        expected_functions=["roll_dice"],
        continuity_terms=[],
        expected_state={},
        actual_state={},
    )
    assert result["invalid_tool_count"] == 2
    assert result["valid_tool_count"] == 1


def test_failed_event_count_counts_success_false_in_data():
    events = [
        GameEvent.spell_cast(
            label="Fireball",
            spell_name="Fireball",
            spell_id="fireball",
            level=3,
            school="Evocation",
            slot_level=3,
            success=False,
        ).to_dict(),
        GameEvent.loot(
            label="Loot",
            operation="gained",
            item_name="Key",
            item_type="treasure",
            success=False,
        ).to_dict(),
        GameEvent.dice_roll(
            label="Perception", rolls=[14], modifier=3, total=17, success=True
        ).to_dict(),
    ]
    result = score(events=events)
    assert result["event_count"] == 3
    assert result["failed_event_count"] == 2


def test_state_consistency_is_subset_match_with_mismatch_keys():
    result = score(
        expected_state={"hp": 10, "in_combat": True, "location": "tavern"},
        actual_state={"hp": 10, "in_combat": False},
    )
    assert result["state_consistency"] == 1 / 3
    assert result["state_mismatches"] == ["in_combat", "location"]


def test_continuity_term_recall_is_case_insensitive_substring():
    result = score(continuity_terms=["borin", "smiles", "dragon"])
    assert result["continuity_term_recall"] == 2 / 3
    assert result["matched_continuity_terms"] == ["borin", "smiles"]
    assert result["missing_continuity_terms"] == ["dragon"]


def test_empty_inputs_score_perfectly_by_vacuity():
    result = score_turn(
        [],
        [],
        "",
        expected_functions=[],
        continuity_terms=[],
        expected_state={},
        actual_state={},
    )
    assert result["tool_selection_accuracy"] == 1.0
    assert result["tool_selection_exact_match"] is True
    assert result["state_consistency"] == 1.0
    assert result["continuity_term_recall"] == 1.0
    assert result["invalid_tool_count"] == 0
    assert result["failed_event_count"] == 0
