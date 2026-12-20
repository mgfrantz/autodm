"""Actions-only game-action planning for streaming turns.

Streaming turns resolve mechanical actions *before* narration so the
streamed prose can incorporate real dice results. The non-streaming path
generates narration + actions in one call (``DMActionableNarration``), but
on the streaming path that narration would be discarded once actions are
resolved and narration is re-generated. This module plans only the
structured ``game_actions`` — no narration output — so no generated
prose is thrown away.

Action schema is the registry in ``app.engine.action_registry``; the
catalog below is generated from it (``describe_actions``), and
``forward`` validates model output through ``validate_actions``.
"""
import logging

import dspy

from app.engine.action_registry import describe_actions, validate_actions

logger = logging.getLogger(__name__)

_ACTION_CATALOG = describe_actions()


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
    - COMBAT: reference combatants by the exact id from COMBATANT_ROSTER
      in the situation prompt. Never fabricate dice results, HP numbers,
      damage amounts, or initiative order — the backend resolves them.
    - SPELLS: use only spell_ids from the AVAILABLE_SPELLS roster.
      cast_spell_aoe is ONE cast for multiple creatures, never several
      cast_spell actions for one AoE.
    - INVENTORY: use exact item_ids from INVENTORY_ROSTER for
      remove_item / equip_item / use_item.
    - CONDITIONS: target is "player" or a COMBATANT_ROSTER id.
    - CONCENTRATION: use end_concentration ONLY when the player
      voluntarily drops concentration or a spell ends naturally;
      starting/breaking is handled automatically.
    - If an action has a certain outcome, emit no game_action.

    Each game_action is {"function": <name>, "label": <short description>,
    "args": {...}}.
    """

    situation: str = dspy.InputField(desc="Scene, player action and available resources.")
    game_actions: list[dict] = dspy.OutputField(
        desc="Return [] when no mechanics apply. Available functions and arguments:\n" + _ACTION_CATALOG
    )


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
            return dspy.Prediction(game_actions=validate_actions(actions))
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
