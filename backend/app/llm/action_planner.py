"""Actions-only game-action planning for streaming turns.

Streaming turns resolve mechanical actions *before* narration so the
streamed prose can incorporate real dice results. The non-streaming path
generates narration + actions in one call (``DMActionableNarration``), but
on the streaming path that narration would be discarded once actions are
resolved and narration is re-generated. This module plans only the
structured ``game_actions`` — no narration output — so no generated
prose is thrown away.

Action schema mirrors ``DMActionableNarration`` / ``_resolve_game_actions``
in ``app.api.game``; keep the two in sync when adding a function.
"""
import logging

import dspy

logger = logging.getLogger(__name__)


class PlanGameActions(dspy.Signature):
    """You are the mechanical planner for a single-player DnD 5e game.

    Given the scene context and the player's action, decide ONLY which
    structured game_actions the backend must resolve mechanically.
    Do NOT write narration, prose, or outcome descriptions — narration
    is generated separately, after the backend resolves these actions.

    Rules:
    - Include a roll_dice action whenever the outcome is uncertain and
      warrants a check (attack, save, skill check, damage).
    - Use request_check when YOU (the DM) want the PLAYER to roll
      (e.g., "Roll a Perception check").
    - COMBAT (active encounter): attack ({"attacker_id", "target_id",
      "attack_index": 0}), damage ({"target_id", "amount",
      "damage_type"}), roll_initiative ({}). Reference combatants by the
      exact id from COMBATANT_ROSTER in the situation prompt.
    - SPELLS: cast_spell for any single-target cast ({"spell_id",
      "target_id" optional, "slot_level": null or int}); cast_spell_aoe
      for spells affecting multiple creatures ({"spell_id",
      "target_ids": [...], "slot_level": null or int}) — ONE cast, never
      multiple cast_spell actions for one AoE. Only use spell_ids from
      the AVAILABLE_SPELLS roster. Never fabricate spell outcomes.
    - INVENTORY: give_item ({"item_name", "item_type", "quantity",
      "rarity", "value", "description"}; item_type one of weapon, armor,
      potion, scroll, misc, quest), remove_item / equip_item / use_item
      ({"item_id", "quantity" optional}) referencing INVENTORY_ROSTER ids.
    - CONDITIONS: apply_condition / remove_condition ({"condition",
      "target", "duration" optional}); condition is one of the 14 core
      DnD 5e conditions; target is "player" or a COMBATANT_ROSTER id.
    - CONCENTRATION: use end_concentration ({"reason"}) ONLY when the
      player voluntarily drops concentration or a spell ends naturally.
      Starting/breaking concentration is handled automatically.
    - If an action has a certain outcome, emit no game_action.
    - Do NOT fabricate dice results, HP numbers, damage amounts, or
      initiative order — the backend resolves them from these actions.

    Each game_action is a dict with:
    - "function": "roll_dice" | "request_check" | "attack" | "damage" |
                  "roll_initiative" | "cast_spell" | "cast_spell_aoe" |
                  "give_item" | "remove_item" | "equip_item" | "use_item" |
                  "apply_condition" | "remove_condition" | "end_concentration"
    - "label": short description (e.g., "Perception Check", "Goblin strikes")
    - "args": function-specific arguments (roll_dice: {"sides": 20,
      "modifier": 3, "dc": 15, "advantage": false, "disadvantage": false};
      request_check: {"skill": "Perception", "dc": 15, "reason": "..."})
    """

    situation: str = dspy.InputField(desc="Full scene context: world, character state, recent events, player action. Includes COMBATANT_ROSTER with id/name/side/HP/AC for active encounters.")
    game_actions: list[dict] = dspy.OutputField(desc="Structured actions to resolve mechanically. Empty list if no mechanical resolution needed. No narration.")


class ActionPlannerModule(dspy.Module):
    """Plan structured game_actions only (no narration) for a situation."""

    def __init__(self):
        super().__init__()
        self.generate = dspy.Predict(PlanGameActions)

    def forward(self, *, situation):
        try:
            result = self.generate(situation=situation)
            actions = getattr(result, "game_actions", None) or []
            if not isinstance(actions, list):
                actions = []
            return dspy.Prediction(
                game_actions=[a for a in actions if isinstance(a, dict)]
            )
        except Exception as e:
            logger.error(f"Action planning failed: {e}")
            return dspy.Prediction(game_actions=[])


# Singleton
_action_planner: ActionPlannerModule | None = None


def get_action_planner_module() -> ActionPlannerModule:
    global _action_planner
    if _action_planner is None:
        _action_planner = ActionPlannerModule()
    return _action_planner
