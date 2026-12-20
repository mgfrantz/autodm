"""Tests for the centralized Pydantic action registry.

validate_actions must keep valid existing payloads (defaults filled,
resolver semantics unchanged), drop malformed/out-of-bounds ones
without raising or mutating input, and deduplicate. Planner descriptions
must be generated from the registry models.
"""
import copy

import pytest

from app.engine.action_registry import (
    ACTION_FUNCTIONS,
    ACTION_MODELS,
    MAX_ACTIONS,
    action_json_schemas,
    describe_actions,
    get_action_args_model,
    validate_actions,
)

EXPECTED_FUNCTIONS = (
    "roll_dice", "request_check", "attack", "damage", "roll_initiative",
    "cast_spell", "cast_spell_aoe", "give_item", "remove_item",
    "equip_item", "use_item", "apply_condition", "remove_condition",
    "end_concentration",
)

# One representative, fully-valid payload per resolver branch.
VALID = [
    {"function": "roll_dice", "label": "Perception",
     "args": {"sides": 20, "modifier": 3, "dc": 15}},
    {"function": "roll_dice", "label": "Damage", "args": {"sides": 6, "count": 3, "modifier": 2}},
    {"function": "request_check", "label": "Stealth",
     "args": {"skill": "Stealth", "dc": 10, "reason": "Sneaking"}},
    {"function": "attack", "label": "Goblin strikes",
     "args": {"attacker_id": "goblin", "target_id": "hero", "attack_index": 0}},
    {"function": "damage", "label": "Fire", "args": {"target_id": "goblin", "amount": 5, "damage_type": "fire"}},
    {"function": "damage", "label": "Player hit", "args": {"target_id": "player", "amount": 3}},
    {"function": "roll_initiative", "label": "Init", "args": {}},
    {"function": "cast_spell", "label": "Fire Bolt", "args": {"spell_id": "fire_bolt", "target_id": "goblin"}},
    {"function": "cast_spell", "label": "Cure self", "args": {"spell_id": "cure_wounds", "slot_level": None}},
    {"function": "cast_spell_aoe", "label": "Fireball",
     "args": {"spell_id": "fireball", "target_ids": ["goblin_1", "goblin_2", "player"]}},
    {"function": "give_item", "label": "Potion",
     "args": {"item_name": "Health Potion", "item_type": "potion", "quantity": 2, "rarity": "common", "value": 50}},
    {"function": "give_item", "label": "Sword",
     "args": {"item_name": "Shortsword", "item_type": "weapon", "damage_dice": "1d6", "damage_type": "piercing", "value": 10}},
    {"function": "give_item", "label": "Armor",
     "args": {"item_name": "Chain", "item_type": "armor", "armor_type": "heavy", "armor_bonus": 0}},
    {"function": "remove_item", "label": "Remove", "args": {"item_id": "i1", "quantity": 2}},
    {"function": "equip_item", "label": "Equip", "args": {"item_id": "i1"}},
    {"function": "use_item", "label": "Use", "args": {"item_id": "i1"}},
    {"function": "apply_condition", "label": "Poisoned",
     "args": {"condition": "poisoned", "target": "player", "duration": 3}},
    {"function": "remove_condition", "label": "Recover", "args": {"condition": "frightened", "target": "goblin_1"}},
    {"function": "end_concentration", "label": "Drop", "args": {"reason": "Player drops the spell"}},
]


class TestRegistryCompleteness:
    def test_all_resolver_functions_registered(self):
        assert ACTION_FUNCTIONS == EXPECTED_FUNCTIONS
        assert set(ACTION_MODELS) == set(EXPECTED_FUNCTIONS)
        assert len(ACTION_MODELS) == 14

    def test_get_action_args_model(self):
        assert get_action_args_model("roll_dice").__name__ == "RollDiceArgs"
        assert get_action_args_model("nope") is None

    def test_describe_actions_generated_from_models(self):
        text = describe_actions()
        for function in EXPECTED_FUNCTIONS:
            assert f"- {function}(" in text
        # Required vs optional markers come from the models, not hand-written lists.
        assert "- attack(attacker_id, target_id" in text
        assert "attack_index?" in text
        assert "- roll_initiative()" in text

    def test_json_schemas_cover_all_functions(self):
        schemas = action_json_schemas()
        assert set(schemas) == set(EXPECTED_FUNCTIONS)
        assert "sides" in schemas["roll_dice"]["properties"]
        assert "target_ids" in schemas["cast_spell_aoe"]["properties"]


class TestValidateValidPayloads:
    @pytest.mark.parametrize("action", VALID)
    def test_valid_payloads_preserved(self, action):
        original = copy.deepcopy(action)
        result = validate_actions([action])
        assert len(result) == 1
        assert result[0]["function"] == action["function"]
        assert result[0]["label"] == action["label"]
        for key, value in action["args"].items():
            assert result[0]["args"][key] == value
        # Input never mutated.
        assert action == original

    def test_missing_optional_args_filled_with_resolver_defaults(self):
        (result,) = validate_actions([
            {"function": "roll_dice", "label": "Check", "args": {"sides": 20}},
        ])
        assert result["args"] == {"sides": 20, "count": 1, "modifier": 0,
                                  "dc": None, "advantage": False, "disadvantage": False}
        out = validate_actions([
            {"function": "cast_spell", "label": "Cure", "args": {"spell_id": "cure_wounds"}},
            {"function": "damage", "label": "Hit", "args": {"target_id": "g1", "amount": 1}},
            {"function": "apply_condition", "label": "Poison", "args": {"condition": "poisoned"}},
            {"function": "end_concentration", "label": "Drop", "args": {}},
        ])
        assert out[0]["args"] == {"spell_id": "cure_wounds", "target_id": None, "slot_level": None}
        assert out[1]["args"]["damage_type"] == "slashing"
        assert out[2]["args"]["target"] == "player" and out[2]["args"]["duration"] is None
        assert out[3]["args"]["reason"] == "Concentration ended"

    def test_enum_like_values_normalized(self):
        (result,) = validate_actions([{
            "function": "give_item", "label": "Potion",
            "args": {"item_name": "Potion", "item_type": "POTION", "rarity": "Rare"},
        }])
        assert result["args"]["item_type"] == "potion"
        assert result["args"]["rarity"] == "rare"
        (cond,) = validate_actions([{
            "function": "apply_condition", "label": "P",
            "args": {"condition": "Poisoned", "target": "player"},
        }])
        assert cond["args"]["condition"] == "poisoned"

    def test_give_item_name_alias(self):
        (result,) = validate_actions([{
            "function": "give_item", "label": "Key", "args": {"name": "Iron key"},
        }])
        assert result["args"]["item_name"] == "Iron key"
        assert "name" not in result["args"]

    def test_condition_target_id_alias(self):
        (result,) = validate_actions([{
            "function": "apply_condition", "label": "P",
            "args": {"condition": "stunned", "target_id": "goblin_1"},
        }])
        assert result["args"]["target"] == "goblin_1"


class TestValidateDropsInvalid:
    @pytest.mark.parametrize("bad", [
        "junk", None, 42, [],
        {"label": "x", "args": {}},
        {"function": "teleport", "label": "x", "args": {}},
        {"function": "damage", "label": "x", "args": {"target_id": "g", "amount": -1}},
        {"function": "damage", "label": "x", "args": {"target_id": "g", "amount": True}},
        {"function": "damage", "label": "x", "args": {"target_id": "g", "amount": 5.0}},
        {"function": "damage", "label": "x", "args": {"target_id": "g", "amount": 10000}},
        {"function": "damage", "label": "x", "args": {"target_id": "g", "amount": 5, "damage_type": "magic"}},
        {"function": "roll_dice", "label": "x", "args": {"sides": 1}},
        {"function": "roll_dice", "label": "x", "args": {"sides": 101}},
        {"function": "roll_dice", "label": "x", "args": {"sides": 20, "count": 2}},
        {"function": "roll_dice", "label": "x", "args": {"sides": 6, "count": 0}},
        {"function": "roll_dice", "label": "x", "args": {"sides": 20, "dc": 0}},
        {"function": "roll_dice", "label": "x", "args": {"sides": 20, "dc": 31}},
        {"function": "request_check", "label": "x", "args": {"skill": "cooking"}},
        {"function": "request_check", "label": "x", "args": {"skill": ""}},
        {"function": "cast_spell", "label": "x", "args": {"spell_id": ""}},
        {"function": "cast_spell", "label": "x", "args": {"spell_id": "fire_bolt", "slot_level": 0}},
        {"function": "cast_spell", "label": "x", "args": {"spell_id": "fire_bolt", "slot_level": 10}},
        {"function": "cast_spell_aoe", "label": "x", "args": {"spell_id": "fireball", "target_ids": []}},
        {"function": "cast_spell_aoe", "label": "x", "args": {"spell_id": "fireball", "target_ids": ["", "g1"]}},
        {"function": "give_item", "label": "x", "args": {"item_name": "X", "item_type": "bogus"}},
        {"function": "give_item", "label": "x", "args": {"item_name": "X", "rarity": "mythic"}},
        {"function": "give_item", "label": "x", "args": {"item_name": "X", "quantity": 0}},
        {"function": "give_item", "label": "x", "args": {"item_name": "X", "value": -1}},
        {"function": "give_item", "label": "x", "args": {"item_name": "X", "damage_dice": "lots"}},
        {"function": "give_item", "label": "x", "args": {"item_name": "X", "armor_type": "exotic"}},
        {"function": "apply_condition", "label": "x", "args": {"condition": "on_fire"}},
        {"function": "apply_condition", "label": "x", "args": {"condition": "poisoned", "duration": 0}},
        {"function": "remove_item", "label": "x", "args": {"quantity": 1}},
        {"function": "remove_item", "label": "x", "args": {"item_id": "i1", "quantity": 0}},
        {"function": "roll_dice", "label": "x", "args": {"sides": 20, "unexpected": 1}},
        {"function": "roll_dice", "label": "", "args": {"sides": 20}},
        {"function": "roll_dice", "label": 42, "args": {"sides": 20}},
    ])
    def test_invalid_actions_dropped(self, bad):
        assert validate_actions([bad]) == []

    def test_non_list_input_returns_empty(self):
        assert validate_actions("junk") == []  # type: ignore[arg-type]
        assert validate_actions(None) == []  # type: ignore[arg-type]

    def test_mixed_input_keeps_only_valid(self):
        result = validate_actions([
            {"function": "roll_initiative", "label": "Init", "args": {}},
            {"function": "nope", "label": "x", "args": {}},
            "junk",
            {"function": "damage", "label": "Hit", "args": {"target_id": "g", "amount": 2}},
        ])
        assert [a["function"] for a in result] == ["roll_initiative", "damage"]

    def test_rejected_collects_raw_dicts_only(self):
        rejected = []
        validate_actions([
            {"function": "give_item", "label": "x", "args": {"item_name": "X", "item_type": "bogus"}},
            "junk",
            {"function": "roll_initiative", "label": "Init", "args": {}},
        ], rejected=rejected)
        assert len(rejected) == 1 and rejected[0]["args"]["item_type"] == "bogus"


class TestValidateDedup:
    def test_exact_duplicates_removed_keeping_first(self):
        result = validate_actions([
            {"function": "roll_dice", "label": "First", "args": {"sides": 20}},
            {"function": "roll_dice", "label": "Second", "args": {"sides": 20}},
        ])
        assert len(result) == 1 and result[0]["label"] == "First"

    def test_same_function_different_args_kept(self):
        result = validate_actions([
            {"function": "roll_dice", "label": "A", "args": {"sides": 20, "modifier": 1}},
            {"function": "roll_dice", "label": "B", "args": {"sides": 20, "modifier": 2}},
        ])
        assert len(result) == 2

    def test_aoe_duplicate_target_ids_collapsed(self):
        (result,) = validate_actions([{
            "function": "cast_spell_aoe", "label": "FB",
            "args": {"spell_id": "fireball", "target_ids": ["g1", "g1", "g2"]},
        }])
        assert result["args"]["target_ids"] == ["g1", "g2"]

    def test_capped_at_max_actions(self):
        actions = [
            {"function": "roll_dice", "label": f"Roll {i}",
             "args": {"sides": 20, "modifier": i}}
            for i in range(MAX_ACTIONS + 5)
        ]
        assert len(validate_actions(actions)) == MAX_ACTIONS


class TestPlannerUsesRegistry:
    def test_planner_output_desc_contains_generated_catalog(self):
        from app.llm.action_planner import PlanGameActions
        desc = PlanGameActions.output_fields["game_actions"].json_schema_extra["desc"]
        for function in EXPECTED_FUNCTIONS:
            assert f"- {function}(" in desc

    def test_planner_forward_validates_output(self):
        import dspy
        from unittest.mock import patch
        from app.llm.action_planner import ActionPlannerModule
        mod = ActionPlannerModule()
        with patch.object(mod, "generate", return_value=dspy.Prediction(game_actions=[
            {"function": "roll_dice", "label": "Check", "args": {"sides": 20}},
            {"function": "damage", "label": "Bad", "args": {"target_id": "g", "amount": -1}},
            "junk",
        ])):
            result = mod(situation="Search.")
        assert [a["function"] for a in result.game_actions] == ["roll_dice"]


def test_missing_label_and_argument_defaults_for_initiative():
    assert validate_actions([{"function": "roll_initiative"}]) == [
        {"function": "roll_initiative", "label": "Unknown", "args": {}}
    ]
