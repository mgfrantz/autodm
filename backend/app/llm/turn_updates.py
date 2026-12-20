"""Single post-narration analysis for one player turn.

Replaces four separate DSPy calls (quest detection, NPC mood detection,
game-flag detection, action suggestions) with one prediction over the
same narration. The backend still applies every field deterministically
in ``app.api.game`` (quest log, world state, suggestions); this module
only produces the structured analysis.
"""
import logging

import dspy

logger = logging.getLogger(__name__)


class AnalyzeTurn(dspy.Signature):
    """You are analyzing a Dungeon Master's narration to extract all
    state changes for the turn and suggest what the player might do next.
    Given the DM's narration text and a list of currently active quest
    titles, identify quest events, NPC mood shifts, game flags, important
    information revealed, and scene-aware action suggestions.

    Quest detection:
    - A quest is OFFERED when the DM presents a task or objective to the
      player (e.g., "I need you to retrieve the stolen amulet").
    - A quest is COMPLETED when the DM confirms the player has fulfilled
      a quest's objectives (e.g., "You have successfully rescued the
      villagers").
    - A quest is FAILED when the DM confirms the player has failed to
      complete a quest (e.g., "The portal closes, and the artifact is
      lost forever").
    For quests offered, include title (concise, memorable), description,
    giver (NPC name offering the quest, if any), and objective.
    For quests completed/failed, match to the closest active quest title
    (case-insensitive partial match).

    Mood detection:
    - POSITIVE: an NPC shows approval, gratitude, respect, trust, or
      warmth toward the player. NEGATIVE: disapproval, anger, suspicion,
      distrust, or hostility. NEUTRAL: minor interactions that don't
      significantly shift the relationship.
    For each NPC with a meaningful mood change, include npc_name (exactly
    as mentioned), mood_change ('positive', 'negative', or 'neutral'),
    trust_change (-20 to +20; negative for negative, positive for
    positive, near-zero for neutral), and a brief reason. Only include
    NPCs whose mood meaningfully shifts.

    Flag detection:
    - SET a flag when the DM confirms the player has accomplished
      something (e.g., "You have finally met King Aldric" -> "met_king").
    - CLEAR a flag when the DM confirms the player has undone something
      or circumstances have changed (e.g., "The village has been
      destroyed" -> clear "saved_village").
    Use descriptive snake_case, lowercase flag names. Only detect flags
    meaningful for branching narrative state; don't include trivial
    details (e.g., "looked_at_wall").

    Action suggestions: 4-6 brief, scene-specific suggestions covering
    different approaches (social, combat, exploration, investigation),
    3-8 words each, verb-first. Avoid repeating the DM's explicit
    choices if they're already clear, and don't suggest capabilities
    the character likely lacks."""

    narration: str = dspy.InputField(desc="The DM's narration text to analyze")
    existing_quests: list[str] = dspy.InputField(desc="List of currently active quest titles for matching completion/failure", default=[])
    quests_offered: list[dict] = dspy.OutputField(desc="Quests offered in this narration; each a dict with keys: title, description, giver (optional), objective (optional)")
    quests_completed: list[str] = dspy.OutputField(desc="Titles of quests completed in this narration (partial matches allowed)")
    quests_failed: list[str] = dspy.OutputField(desc="Titles of quests failed in this narration (partial matches allowed)")
    information_revealed: list[str] = dspy.OutputField(desc="Important information revealed about the world, NPCs, or lore")
    npc_mood_changes: list[dict] = dspy.OutputField(desc="NPC mood changes; each a dict with keys: npc_name, mood_change (positive/negative/neutral), trust_change (-20 to +20), reason (brief explanation)")
    flags_to_set: list[str] = dspy.OutputField(desc="Flag names to set to True (e.g., ['met_king', 'found_secret_passage'])")
    flags_to_clear: list[str] = dspy.OutputField(desc="Flag names to clear/set to False (e.g., ['village_safe', 'prisoner_alive'])")
    action_suggestions: list[str] = dspy.OutputField(desc="4-6 brief, scene-specific action suggestions (verb-first, 3-8 words each)")


_EMPTY_TURN_UPDATES = dict(
    quests_offered=[],
    quests_completed=[],
    quests_failed=[],
    information_revealed=[],
    npc_mood_changes=[],
    flags_to_set=[],
    flags_to_clear=[],
    action_suggestions=[],
)


class TurnUpdatesModule(dspy.Module):
    """Analyze one narration for quest, mood, flag, and suggestion updates."""

    def __init__(self):
        super().__init__()
        self.predict = dspy.Predict(AnalyzeTurn)

    def forward(self, *, narration: str, existing_quests: list[str] | None = None):
        try:
            return self.predict(
                narration=narration,
                existing_quests=existing_quests or [],
            )
        except Exception as e:
            logger.error(f"Turn updates analysis failed: {e}")
            return dspy.Prediction(**_EMPTY_TURN_UPDATES)


# Singleton
_turn_updates: TurnUpdatesModule | None = None


def get_turn_updates_module() -> TurnUpdatesModule:
    global _turn_updates
    if _turn_updates is None:
        _turn_updates = TurnUpdatesModule()
    return _turn_updates
