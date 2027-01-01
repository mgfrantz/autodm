"""
Game API — manages the active game session, DM narration, and player actions.
"""
import json
import logging
from time import perf_counter
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

if TYPE_CHECKING:
    from app.engine.combat import Combatant

from app.api.combat import combat_snapshot
from app.engine.turn_completion import complete_turn
from app.engine.tool_budget import action_cost
from app.engine.action_registry import validate_actions
from app.engine.action_router import route_action
from app.utils.time_utils import utcnow
from app.models.database import get_db, get_session_factory
from app.models.models import GameSave, Character, World, StoryEntry
from app.llm.action_planner import get_action_planner_module
from app.llm.dspy_config import ensure_dspy_configured
from app.llm.dspy_modules import (
    get_dm_narration_module,
    get_dm_actionable_narration_module,
    stream_narration_dspy,
    get_skill_check_resolver_module,
)
from app.llm.turn_updates import get_turn_updates_module
from app.prompts.dm_prompts import ENCOUNTER_PROMPT
from app.engine.dice import roll_d20, ability_modifier, proficiency_bonus, roll_dice
from app.engine.game_events import GameEvent, GameEventType
from app.engine.dm_functions import (
    dm_roll_d20,
    dm_roll_dice,
    dm_request_check,
    dm_attack,
    dm_apply_damage,
    dm_roll_initiative,
    dm_cast_spell,
    dm_cast_spell_aoe,
    dm_give_item,
    dm_remove_item,
    dm_equip_item,
    dm_use_item,
    dm_apply_condition,
    dm_remove_condition,
    dm_start_concentration,
    dm_end_concentration,
    dm_check_concentration,
    _norm_condition,
)
from app.engine.context import ContextManager, StorySummary, get_context_manager
from app.engine.quests import (
    QuestLog,
    extract_quest_log_from_game_state,
    merge_quest_log_into_game_state,
)
from app.engine.world_state import (
    WorldState,
    extract_world_state_from_game_state,
    merge_world_state_into_game_state,
)

router = APIRouter()
logger = logging.getLogger(__name__)


async def _dm_narrate(situation: str) -> str:
    """Generate DM narration via DSPy (runs in a threadpool to avoid
    blocking the async event loop during the synchronous LLM call).

    Returns an empty string on failure; callers should treat an empty
    narration as a degraded-response signal.
    """
    def _call() -> str:
        ensure_dspy_configured()
        module = get_dm_narration_module()
        result = module(situation=situation)
        return result.narration
    return await run_in_threadpool(_call)


async def _dm_actionable_narrate(situation: str) -> tuple[str, list[dict]]:
    """Generate DM narration with structured game_actions via DSPy.

    Like :func:`_dm_narrate` but uses :class:`DMActionableNarrationModule`
    which outputs both narration text and ``game_actions`` (structured
    action dicts for mechanical resolution).

    Returns:
        Tuple of (narration_text, game_actions_list). On failure, returns
        (narration_text, []).
    """
    def _call() -> tuple[str, list[dict]]:
        ensure_dspy_configured()
        module = get_dm_actionable_narration_module()
        result = module(situation=situation)
        narration = result.narration
        actions = getattr(result, "game_actions", None) or []
        if not isinstance(actions, list):
            actions = []
        return narration, actions
    return await run_in_threadpool(_call)


async def _plan_game_actions(situation: str) -> list[dict]:
    """Plan structured game_actions only, via DSPy (threadpool).

    Actions-only counterpart to :func:`_dm_actionable_narrate` for the
    streaming path: Phase 1 resolves the actions before narration is
    streamed, so generating narration here would discard it. Returns
    ``[]`` on failure / non-list output.
    """
    def _call() -> list[dict]:
        ensure_dspy_configured()
        module = get_action_planner_module()
        result = module(situation=situation)
        actions = getattr(result, "game_actions", None) or []
        if not isinstance(actions, list):
            return []
        return [a for a in actions if isinstance(a, dict)]
    return await run_in_threadpool(_call)


def _combatant_roster_for_dm(game_state: dict[str, Any]) -> str:
    """Build a combatant roster string for the DM context.

    Returns a formatted list of combatants (id, name, side, HP, AC) if combat
    is active, or an empty string.
    """
    combat_data = game_state.get("combat")
    if not combat_data:
        return ""

    try:
        from app.engine.combat import Encounter
        encounter = Encounter.from_dict(combat_data)
        if not encounter.combatants:
            return ""

        lines = ["COMBATANT_ROSTER:"]
        player_c = next((x for x in encounter.combatants if x.id == "player"), None)
        for c in encounter.combatants:
            pos_info = ""
            if c.x is not None and c.y is not None:
                pos_info = f" | Pos: ({c.x},{c.y})"
                if (
                    c.id != "player"
                    and player_c is not None
                    and player_c.x is not None
                    and player_c.y is not None
                ):
                    from app.engine.battlemap import distance_feet
                    dist = distance_feet(player_c.x, player_c.y, c.x, c.y)
                    pos_info += f" | Dist: {dist} ft"
            lines.append(
                f"  - ID: {c.id} | {c.name} ({c.side}) | HP: {c.current_hp}/{c.max_hp} | AC: {c.armor_class}{pos_info}"
            )
        lines.append("Use these IDs in combat game_actions (attack, damage).")
        return "\n".join(lines)
    except Exception as e:
        logger.error(f"Failed to build combatant roster: {e}")
        return ""


# Mapping of casting-ability keys (as stored on a Spellbook) to the matching
# Character column name.
_ABILITY_TO_COLUMN = {
    "str": "strength",
    "dex": "dexterity",
    "con": "constitution",
    "int": "intelligence",
    "wis": "wisdom",
    "cha": "charisma",
}


def _caster_modifier_for_character(character: "Character", spellbook) -> int:
    """Derive the casting-ability modifier from the character's real scores.

    Uses the Spellbook's ``casting_ability`` (e.g. ``"int"``) to look up the
    matching ability score column on the Character, then computes the standard
    DnD ability modifier ``(score - 10) // 2``. Falls back to 0 on any error.
    """
    try:
        col = _ABILITY_TO_COLUMN.get(spellbook.casting_ability, "intelligence")
        score = getattr(character, col, 10) or 10
        return ability_modifier(score)
    except Exception:
        return 0


def _roll_save_total(
    bonus: int,
    save_ability: str | None,
    conditions: list[str] | None,
    exhaustion: int = 0,
) -> int:
    """Roll a save total honouring auto-fail and disadvantage (PHB p.290-292).

    Mirrors the rule logic in :mod:`app.engine.saving_throws`
    (:func:`check_save_auto_fail` / :func:`check_save_disadvantage`) so the
    DM-resolved spell-save paths (single-target + AoE) stay consistent with the
    coded engine — they previously rolled a plain d20 and ignored these PHB
    modifiers.

    - **Auto-fail** (paralyzed/petrified/unconscious on Strength/Dexterity
      saves) → returns ``0``, which fails against any real spell DC (≥ 8).
    - **Disadvantage** (Restrained → Dexterity; Exhaustion level 3+ → all)
      → rolls 2d20 and keeps the lower.
    - Otherwise a straight ``d20 + bonus``.
    """
    ability_raw = (save_ability or "").lower()
    # Normalise short ("dex") and full ("dexterity") forms to the full name —
    # the rule helpers (check_save_auto_fail / check_save_disadvantage) compare
    # against full ability names, and Combatant/Character expose full-name
    # attributes (``.dexterity`` etc.). ``_ABILITY_TO_COLUMN`` maps short→full.
    ability = _ABILITY_TO_COLUMN.get(ability_raw, ability_raw)
    conds_lower = [str(c).lower() for c in (conditions or []) if c]
    try:
        from app.engine.saving_throws import (
            check_save_auto_fail,
            check_save_disadvantage,
        )
    except Exception:  # defensive — never crash the save pipeline
        return roll_d20(modifier=bonus).total
    if ability and check_save_auto_fail(ability, conds_lower):
        return 0
    disadv = bool(
        ability and check_save_disadvantage(ability, conds_lower, exhaustion)
    )
    return roll_d20(modifier=bonus, advantage=False, disadvantage=disadv).total


def _combatant_save_total(combatant, save_ability: str | None) -> int:
    """Roll a combatant's saving throw total for a given ability.

    Combatants reliably track Strength and Dexterity; other abilities default
    to a score of 10 (modifier 0) and no save proficiency, which is a
    reasonable approximation for most monsters. Returns ``d20 + modifier``,
    now respecting the combatant's own ``.conditions`` and ``.exhaustion``
    (paralyzed/petrified/unconscious auto-fail Str/Dex saves; Restrained
    imposes Dex-save disadvantage; Exhaustion 3+ imposes all-save
    disadvantage — PHB p.290-292).
    """
    ability_raw = (save_ability or "").lower()
    ability = _ABILITY_TO_COLUMN.get(ability_raw, ability_raw)
    score = getattr(combatant, ability, 10)
    bonus = ability_modifier(score)
    conditions = getattr(combatant, "conditions", None) or []
    exhaustion = int(getattr(combatant, "exhaustion", 0) or 0)
    return _roll_save_total(bonus, ability, conditions, exhaustion)


def _character_save_total(
    character,
    save_ability: str | None,
    conditions: list[str] | None = None,
    exhaustion: int = 0,
) -> int:
    """Roll the player character's saving throw total for a given ability.

    Companion to :func:`_combatant_save_total` for the player-as-AoE-target
    case. Unlike monsters, the character tracks real save proficiency, so this
    uses :func:`calculate_save_bonus` (ability mod + proficiency bonus when
    proficient) and rolls ``d20 + bonus``. Falls back to a plain ability-mod
    roll on any error so the AoE pipeline never crashes.

    The player's active ``conditions`` (from ``game_state["conditions"]``) and
    ``exhaustion`` (from ``game_state["exhaustion"]``) are honoured — a
    restrained player has disadvantage on Dexterity saves, an exhausted (3+)
    player has disadvantage on all saves, and a paralyzed/petrified/unconscious
    player auto-fails Str/Dex saves (PHB p.290-292).
    """
    ability_raw = (save_ability or "").lower()
    if not ability_raw:
        return roll_d20(modifier=0).total
    ability = _ABILITY_TO_COLUMN.get(ability_raw, ability_raw)
    try:
        from app.engine.saving_throws import calculate_save_bonus
        bonus = calculate_save_bonus(ability, character)
    except Exception:
        score = getattr(character, ability, 10)
        bonus = ability_modifier(score)
    return _roll_save_total(
        bonus, ability, conditions or [], int(exhaustion or 0)
    )


def _available_spells_for_dm(character: "Character") -> str:
    """Build an available-spells roster string for the DM context (casters only).

    Mirrors :func:`_combatant_roster_for_dm`: lists the character's castable
    spells (id, name, school, level) and remaining slots so the DM can emit
    real ``cast_spell`` game_actions. Returns an empty string for non-casters.
    """
    try:
        from app.api.spells import _load_spellbook
        spellbook = _load_spellbook(character)
    except Exception as e:
        logger.error(f"Failed to load spellbook for DM roster: {e}")
        return ""

    if not spellbook.is_caster:
        return ""

    castable = spellbook.castable_spells()
    if not castable:
        return ""

    lines = ["AVAILABLE_SPELLS:"]
    for spell in castable:
        slot = "cantrip" if spell.is_cantrip else f"level {spell.level}"
        school = spell.school.value if hasattr(spell.school, "value") else str(spell.school)
        lines.append(f"  - ID: {spell.id} | {spell.name} ({school}, {slot})")

    slots = spellbook.slots_overview()
    avail = [f"L{sl['level']}:{sl['available']}" for sl in slots if sl.get("max", 0) > 0]
    if avail:
        lines.append(f"REMAINING_SLOTS: {', '.join(avail)}")
    lines.append("Use cast_spell with a real spell_id from this roster.")
    return "\n".join(lines)


# Inventory game-action functions (Phase 4).
_INVENTORY_ACTIONS = ("give_item", "remove_item", "equip_item", "use_item")

# Condition game-action functions (Phase 5).
_CONDITION_ACTIONS = ("apply_condition", "remove_condition")

# Concentration game-action function (Phase 3.5).
_CONCENTRATION_ACTION = "end_concentration"

# AoE spell game-action function (Phase 3.5b).
_AOE_SPELL_ACTION = "cast_spell_aoe"


def _norm_spell_id(spell_id: str) -> str:
    """Normalise a spell id/name to the registry key form (lowercase, underscores)."""
    return (spell_id or "").lower().replace(" ", "_")

# Incapacitating conditions that break concentration (PHB p.203).
_CONCENTRATION_BREAKING_CONDITIONS = frozenset(
    {"stunned", "petrified", "paralyzed", "unconscious"}
)


def _get_concentration_state(game_state: dict[str, Any]):
    """Return the player's active ConcentrationState, or None if not concentrating."""
    data = game_state.get("concentration")
    if not data or not isinstance(data, dict):
        return None
    from app.engine.concentration import ConcentrationState
    state = ConcentrationState.from_dict(data)
    return state if state.is_concentrating else None


def _fire_concentration_check(
    events: list,
    game_state: dict[str, Any],
    character,
    conc_state,
    damage_taken: int,
) -> None:
    """Roll a concentration check after the concentrating player takes damage.

    Appends a ``concentration`` GameEvent (check_passed or check_failed) to
    ``events``. On a failed check, clears ``game_state["concentration"]``.
    Uses the real Constitution save from the concentration engine — the DM
    never fabricates the outcome.
    """
    try:
        con_score = int(getattr(character, "constitution", 10) or 10)
        prof = proficiency_bonus(int(getattr(character, "level", 1) or 1))
        con_proficient = False
        try:
            from app.engine.saving_throws import get_saving_throw_proficiencies
            con_proficient = "constitution" in get_saving_throw_proficiencies(character)
        except Exception:
            pass
        check_event = dm_check_concentration(
            spell_name=conc_state.spell_name,
            damage_taken=damage_taken,
            con_score=con_score,
            proficiency_bonus=prof,
            con_proficient=con_proficient,
        )
        events.append(check_event)
        if check_event.data.get("operation") == "check_failed":
            game_state.pop("concentration", None)
    except Exception as e:
        logger.error(f"Concentration check failed: {e}")


class _PlayerConditionState:
    """Adapter bridging ``game_state`` conditions to the conditions engine.

    The conditions engine operates on combatant-like objects exposing
    ``.conditions`` (list[str]) and ``.condition_durations`` (dict[str, int]).
    The player's conditions live in ``game_state["conditions"]`` (a flat name
    list) rather than on a combatant object, so this lightweight adapter exposes
    the attributes the engine needs. After mutation the caller syncs the
    adapter's ``.conditions`` / ``.condition_durations`` back to game_state.
    """

    def __init__(self, name: str, conditions: list[str], condition_durations: dict[str, int]):
        self.name = name
        self.conditions = conditions
        self.condition_durations = condition_durations


def _inventory_for_dm(character: "Character") -> str:
    """Build an inventory roster string for the DM context.

    Mirrors :func:`_combatant_roster_for_dm` / :func:`_available_spells_for_dm`:
    lists the character's inventory items (id, name, type, qty, equipped,
    rarity) so the DM can emit real ``remove_item`` / ``equip_item`` /
    ``use_item`` game_actions referencing exact item_ids. Returns an empty
    string when the inventory is empty or fails to load.
    """
    try:
        from app.api.inventory import _load_inventory
        inventory = _load_inventory(character)
    except Exception as e:
        logger.error(f"Failed to load inventory for DM roster: {e}")
        return ""

    if not inventory.slots:
        return ""

    lines = ["INVENTORY_ROSTER:"]
    for slot in inventory.slots:
        item = slot.item
        eq = " [equipped]" if slot.equipped else ""
        qty = f" x{item.quantity}" if item.quantity > 1 else ""
        rarity = item.rarity.value if hasattr(item.rarity, "value") else str(item.rarity)
        lines.append(
            f"  - ID: {item.id} | {item.name}{qty} ({item.item_type.value}, "
            f"{rarity}){eq}"
        )
    lines.append(
        "Use these item_ids for remove_item, equip_item, and use_item."
    )
    return "\n".join(lines)


def _conditions_for_dm(game_state: dict[str, Any], character: "Character | None" = None) -> str:
    """Build an active-conditions roster string for the DM context (Phase 5).

    Lists the player's active conditions (with durations) and, if combat is
    active, each combatant's conditions. This lets the DM emit real
    ``remove_condition`` game_actions for conditions that should end, and shows
    what's already active so it doesn't duplicate. Returns an empty string when
    no conditions are active anywhere.
    """
    lines: list[str] = []
    # Player conditions
    player_conds = game_state.get("conditions") or []
    player_durations = game_state.get("condition_durations") or {}
    if isinstance(player_conds, list) and player_conds:
        parts = []
        for c in player_conds:
            dur = player_durations.get(c) if isinstance(player_durations, dict) else None
            dur_str = f" ({dur}r)" if dur is not None else ""
            parts.append(f"{c}{dur_str}")
        name = character.name if character else "Player"
        lines.append(f"PLAYER_CONDITIONS: {', '.join(parts)} ({name})")

    # Combatant conditions
    combat_data = game_state.get("combat")
    if combat_data:
        try:
            from app.engine.combat import Encounter
            encounter = Encounter.from_dict(combat_data)
            for c in encounter.combatants:
                conds = c.conditions or []
                if conds:
                    dur_parts = []
                    for cond in conds:
                        dur = (c.condition_durations or {}).get(cond)
                        dur_str = f" ({dur}r)" if dur is not None else ""
                        dur_parts.append(f"{cond}{dur_str}")
                    lines.append(f"  {c.name} [{c.id}]: {', '.join(dur_parts)}")
        except Exception as e:
            logger.error(f"Failed to build combatant conditions roster: {e}")

    if not lines:
        return ""
    lines.append("Use apply_condition / remove_condition with these condition names.")
    return "\n".join(lines)


def _concentration_for_dm(game_state: dict[str, Any], character: "Character | None" = None) -> str:
    """Build an active-concentration roster string for the DM context (Phase 3.5).

    Shows the player caster's active concentration (spell name/id) so the DM
    knows what's being maintained and can narrate it, emit end_concentration
    when appropriate, or trigger concentration checks. Returns an empty string
    when the player is not concentrating.
    """
    state = _get_concentration_state(game_state)
    if state is None:
        return ""
    name = character.name if character else "Player"
    lines = [
        "PLAYER_CONCENTRATION:",
        f"  - {state.spell_name} (id: {state.spell_id}) — {name} is concentrating",
        "Concentration starts/breaks automatically on cast/damage/incapacitation.",
        "Use end_concentration ONLY when the player voluntarily drops or the spell ends naturally.",
    ]
    return "\n".join(lines)


def _tool_failure(action: dict) -> GameEvent | None:
    """Preserve failure cards for invalid requests without executing them."""
    args = action.get("args")
    if not isinstance(args, dict):
        return None
    function = action.get("function")
    if function == "give_item":
        return GameEvent.loot(
            "Item not granted", "give", str(args.get("item_name", ""))[:200], "misc",
            success=False, message="Invalid item details.",
        )
    if function in ("apply_condition", "remove_condition"):
        return GameEvent.condition_applied(
            "Condition unchanged", "applied" if function == "apply_condition" else "removed",
            str(args.get("condition", ""))[:64], str(args.get("target", "player"))[:128],
            success=False, message="Unknown condition or invalid arguments.",
        )
    if function in ("cast_spell", "cast_spell_aoe"):
        spell = str(args.get("spell_id", ""))[:128]
        return GameEvent.spell_cast(
            "Cast failed", spell, spell, 0, "", None, False,
            message="Invalid spell arguments or targets.",
        )
    return None


def _bootstrap_scene_encounter(
    character: Character,
    game_state: dict[str, Any],
    scene_context: str,
):
    """Build a fresh unstarted Encounter + 5-ft BattleMap from scene context.

    Called when the DM emits ``roll_initiative`` with no active encounter
    loaded so combat, enemy HP, initiative, and the tactical battlemap start
    automatically instead of being silently skipped.
    """
    from app.api.combat import (
        _build_player_combat_stats,
        _environment_from_state,
        _skill_bonus_for_character,
    )
    from app.engine import battlemap as battlemap_mod
    from app.engine.combat import Attack, Combatant, Encounter
    from app.engine.encounters import pick_scene_enemies

    encounter = Encounter()
    player_attacks, player_ac = _build_player_combat_stats(character)
    player_combatant = Combatant(
        id="player",
        name=character.name or "Player",
        side="player",
        max_hp=character.max_hp or 10,
        current_hp=character.current_hp or character.max_hp or 10,
        armor_class=player_ac,
        initiative_bonus=ability_modifier(character.dexterity or 10),
        speed=character.speed or 30,
        strength=character.strength or 10,
        dexterity=character.dexterity or 10,
        athletics_bonus=_skill_bonus_for_character(character, "athletics"),
        acrobatics_bonus=_skill_bonus_for_character(character, "acrobatics"),
        attacks=player_attacks,
        exhaustion=int(game_state.get("exhaustion", 0) or 0),
    )
    encounter.add_combatant(player_combatant)

    enemies = pick_scene_enemies(scene_context, party_level=character.level or 1)
    for idx, enemy_data in enumerate(enemies, start=1):
        enemy_attacks = [Attack(**a) for a in enemy_data.get("attacks", [])]
        encounter.add_combatant(
            Combatant(
                id=f"enemy_{idx}",
                name=enemy_data["name"],
                side="enemy",
                max_hp=enemy_data["max_hp"],
                current_hp=enemy_data.get("current_hp", enemy_data["max_hp"]),
                armor_class=enemy_data["armor_class"],
                initiative_bonus=enemy_data.get("initiative_bonus", 0),
                speed=enemy_data.get("speed", 30),
                attacks=enemy_attacks,
                cr=enemy_data.get("cr", 0.0),
                damage_modifiers=enemy_data.get("damage_modifiers", []),
            )
        )

    encounter.set_environment(_environment_from_state(game_state))
    encounter.battlemap = battlemap_mod.generate_battlemap(
        game_state.get("location", "Battleground"),
        encounter.environment,
        encounter.combatants,
    )
    return encounter


def _resolve_game_actions(
    game_actions: list[dict],
    game_state: dict[str, Any],
    character: "Character | None" = None,
    scene_context: str = "",
) -> tuple[list[GameEvent], dict[str, Any]]:
    """Resolve DM-emitted game_actions into GameEvents via the engine.

    Each game_action is a dict with:
    - ``function``: "roll_dice" | "request_check" | "attack" | "damage" |
      "roll_initiative" | "cast_spell"
    - ``label``: short description
    - ``args``: function-specific arguments

    Combat actions (attack, damage, roll_initiative) are stateful: they load
    the Encounter from game_state["combat"], mutate it, and persist it back.

    Spell actions (cast_spell) are doubly stateful: they load the Spellbook
    from ``character.spells`` (consuming a real slot), and — when a damage
    spell targets an encounter combatant — also reduce that combatant's HP in
    the Encounter (dual-state coupling). The mutated Spellbook is persisted
    back to ``character.spells``; the caller's ``db.commit()`` persists it.

    Returns (events, updated_game_state) so the caller can persist changes.

    Unknown or malformed actions are logged and skipped (never crash).
    """
    from app.engine.combat import Encounter

    events: list[GameEvent] = []

    rejected = []
    game_actions = validate_actions(game_actions, rejected=rejected)
    for invalid in rejected:
        failure = _tool_failure(invalid)
        if failure:
            events.append(failure)
    functions = {a["function"] for a in game_actions}
    has_spell = bool(functions & {"cast_spell", _AOE_SPELL_ACTION})
    has_inventory = bool(functions.intersection(_INVENTORY_ACTIONS))
    encounter = None
    auto_started_encounter = False
    if game_state.get("combat") and functions and game_state.get("in_combat", True):
        try:
            encounter = Encounter.from_dict(game_state["combat"])
        except Exception:
            logger.exception("Cannot resolve actions against corrupt combat state")
            return [], game_state
    elif encounter is None and "roll_initiative" in functions and character is not None:
        try:
            encounter = _bootstrap_scene_encounter(character, game_state, scene_context)
            auto_started_encounter = True
            # Run opening strike(s) before roll_initiative so tool_budget does
            # not reject the player's initiating spell/attack if an enemy wins
            # initiative.
            game_actions = [
                *[a for a in game_actions if a["function"] != "roll_initiative"],
                *[a for a in game_actions if a["function"] == "roll_initiative"],
            ]
        except Exception:
            logger.exception("Failed to auto-bootstrap scene encounter")
            encounter = None

    # Load spellbook if spell actions exist and a character is available
    spellbook = None
    spellbook_loaded = False
    if has_spell and character is not None:
        try:
            from app.api.spells import _load_spellbook
            spellbook = _load_spellbook(character)
            spellbook_loaded = True
        except Exception as e:
            logger.error(f"Failed to load spellbook for DM spell casting: {e}")

    # Load inventory if inventory actions exist and a character is available
    # (Phase 4). Same load/mutate/persist pattern as the Spellbook.
    inventory = None
    inventory_loaded = False
    if has_inventory and character is not None:
        try:
            from app.api.inventory import _load_inventory
            inventory = _load_inventory(character)
            inventory_loaded = True
        except Exception as e:
            logger.error(f"Failed to load inventory for DM item actions: {e}")

    player = next((c for c in encounter.combatants if c.id == "player"), None) if encounter else None
    for action in game_actions:
        func, label, args = action["function"], action["label"], action["args"]
        if player and character:
            old_hp, old_ac = character.current_hp, character.armor_class
            old_combat_hp = player.current_hp
        try:
            cost = action_cost(encounter, func, args)
            before_events = len(events)
            if func == "roll_dice":
                sides = args.get("sides", 20)
                modifier = args.get("modifier", 0)
                dc = args.get("dc")
                advantage = args.get("advantage", False)
                disadvantage = args.get("disadvantage", False)
                if sides == 20:
                    events.append(dm_roll_d20(
                        label, modifier, advantage, disadvantage, dc,
                    ))
                else:
                    count = args.get("count", 1)
                    events.append(dm_roll_dice(label, count, sides, modifier))
            elif func == "request_check":
                events.append(dm_request_check(
                    skill=args.get("skill", "Unknown"),
                    dc=args.get("dc"),
                    reason=args.get("reason", ""),
                ))
            elif func == "attack":
                if encounter is None:
                    logger.warning("Skipping attack action: no encounter loaded")
                    continue
                attacker_id = args.get("attacker_id")
                target_id = args.get("target_id")
                attack_index = args.get("attack_index", 0)
                advantage = args.get("advantage", False)
                disadvantage = args.get("disadvantage", False)
                if not attacker_id or not target_id:
                    logger.warning("Skipping attack action: missing attacker_id or target_id")
                    continue
                if auto_started_encounter and attacker_id == "player":
                    existing_ids = {c.id for c in encounter.combatants}
                    if target_id not in existing_ids:
                        first_enemy = next(
                            (c for c in encounter.combatants if c.side == "enemy" and c.is_alive),
                            None,
                        )
                        if first_enemy is not None:
                            target_id = first_enemy.id
                events.append(dm_attack(
                    encounter=encounter,
                    attacker_id=attacker_id,
                    target_id=target_id,
                    attack_index=attack_index,
                    advantage=advantage,
                    disadvantage=disadvantage,
                ))
            elif func == "damage":
                target_id = args.get("target_id")
                amount = args.get("amount", 0)
                damage_type = args.get("damage_type", "slashing")
                if not target_id:
                    logger.warning("Skipping damage action: missing target_id")
                    continue

                # Phase 3.5: player-damage path. A damage action targeting
                # "player" applies damage directly to character.current_hp
                # (the player is not an encounter combatant). This also fires
                # a concentration check if the player is concentrating.
                if target_id == "player":
                    if character is None:
                        logger.warning("Skipping player damage: no character")
                        continue
                    before = int(character.current_hp or 0)
                    new_hp = max(0, before - int(amount))
                    character.current_hp = new_hp
                    pname = character.name or "Player"
                    events.append(GameEvent.damage(
                        label=f"💥 {pname} takes {amount} {damage_type} damage",
                        target=pname,
                        amount=int(amount),
                        damage_type=damage_type,
                        target_remaining_hp=new_hp,
                        target_max_hp=int(character.max_hp or new_hp),
                    ))
                    # Concentration check if the player is concentrating.
                    conc_state = _get_concentration_state(game_state)
                    if conc_state is not None and int(amount) > 0:
                        _fire_concentration_check(
                            events, game_state, character, conc_state, int(amount)
                        )
                    continue

                if encounter is None:
                    logger.warning("Skipping damage action: no encounter loaded")
                    continue
                events.append(dm_apply_damage(
                    encounter=encounter,
                    target_id=target_id,
                    amount=amount,
                    damage_type=damage_type,
                ))
            elif func == "roll_initiative":
                if encounter is None:
                    logger.warning("Skipping roll_initiative action: no encounter loaded")
                    continue
                events.append(dm_roll_initiative(encounter=encounter))
            elif func == "cast_spell":
                if character is None:
                    logger.warning(
                        "Skipping cast_spell action: no character available"
                    )
                    continue
                if spellbook is None or not spellbook.is_caster:
                    # Non-caster (or spellbook load failure) — skip gracefully
                    # per the graceful-degradation design decision.
                    logger.warning(
                        "Skipping cast_spell action: character is not a caster"
                    )
                    continue
                spell_id = args.get("spell_id")
                if not spell_id:
                    logger.warning("Skipping cast_spell action: missing spell_id")
                    continue
                target_id = args.get("target_id")
                requested_slot = args.get("slot_level")

                # Resolve target combatant (AC / save) from the encounter, if any
                from app.engine.spells import get_spell as _get_spell
                looked_up = _get_spell(spell_id)
                save_ability = looked_up.save_ability if looked_up else None

                # An attack-roll spell requires a target AC to resolve. If the
                # DM emitted one without a target combatant, fail gracefully
                # (first-class failed-cast event) rather than crashing inside
                # resolve_spell_effect — and without consuming a slot.
                if looked_up and looked_up.requires_attack_roll and (
                    not target_id or encounter is None
                ):
                    events.append(GameEvent.spell_cast(
                        label=f"🔮 {looked_up.name} (cast failed)",
                        spell_name=looked_up.name,
                        spell_id=looked_up.id,
                        level=looked_up.level,
                        school=looked_up.school.value if hasattr(looked_up.school, "value") else str(looked_up.school),
                        slot_level=None,
                        success=False,
                        message=f"{looked_up.name} requires a target to resolve.",
                    ))
                    continue

                target_combatant = None
                target_ac = None
                target_save_total = None
                target_name = ""
                if target_id and encounter is not None:
                    for c in encounter.combatants:
                        if c.id == target_id:
                            target_combatant = c
                            break
                if (
                    auto_started_encounter
                    and encounter is not None
                    and looked_up is not None
                    and (
                        looked_up.damage_dice_count > 0
                        or looked_up.requires_attack_roll
                        or looked_up.save_ability
                    )
                    and (not target_id or (target_id != "player" and target_combatant is None))
                ):
                    target_combatant = next(
                        (c for c in encounter.combatants if c.side == "enemy" and c.is_alive),
                        None,
                    )
                    if target_combatant is not None:
                        target_id = target_combatant.id
                if target_combatant is not None:
                    target_ac = target_combatant.armor_class
                    target_name = target_combatant.name
                    if save_ability:
                        target_save_total = _combatant_save_total(
                            target_combatant, save_ability
                        )

                if target_id and target_id != "player" and target_combatant is None:
                    raise ValueError("Spell target is not in the encounter")
                caster_mod = _caster_modifier_for_character(character, spellbook)
                active_conditions = game_state.get("conditions", []) or []

                spell_event = dm_cast_spell(
                    spellbook=spellbook,
                    spell_id=spell_id,
                    slot_level=requested_slot,
                    caster_mod=caster_mod,
                    target_ac=target_ac,
                    target_save_total=target_save_total,
                    active_conditions=active_conditions,
                )

                # Attach the target name (dm_cast_spell does not know it).
                if target_name:
                    spell_event.data["target"] = target_name

                # Dual-state coupling: a damage/healing spell targeting an
                # encounter combatant also mutates that combatant's HP.
                if (
                    target_combatant is not None
                    and spell_event.data.get("success")
                ):
                    dmg = spell_event.data.get("damage", 0) or 0
                    heal = spell_event.data.get("healing", 0) or 0
                    if dmg > 0:
                        new_hp = target_combatant.take_damage(dmg)
                        spell_event.data["target_remaining_hp"] = new_hp
                        spell_event.data["target_max_hp"] = target_combatant.max_hp
                    elif heal > 0:
                        new_hp = target_combatant.heal(heal)
                        spell_event.data["target_remaining_hp"] = new_hp
                        spell_event.data["target_max_hp"] = target_combatant.max_hp
                elif (
                    target_combatant is None
                    and spell_event.data.get("success")
                    and (spell_event.data.get("healing", 0) or 0) > 0
                    and character is not None
                ):
                    # Self/utility healing outside combat updates character HP.
                    heal_amt = spell_event.data["healing"]
                    before = int(character.current_hp or 0)
                    max_hp = int(character.max_hp or before)
                    character.current_hp = min(max_hp, before + heal_amt)
                    spell_event.data["target"] = spell_event.data.get("target") or character.name
                    spell_event.data["target_remaining_hp"] = character.current_hp
                    spell_event.data["target_max_hp"] = character.max_hp

                events.append(spell_event)

                # Follow-up DAMAGE event when a combatant took spell damage,
                # mirroring the Phase 2 DamageCard so the combat UI stays
                # consistent (the SpellCastCard shows the spell mechanics +
                # HP bar; the DamageCard surfaces the HP delta).
                if (
                    target_combatant is not None
                    and spell_event.data.get("success")
                    and (spell_event.data.get("damage", 0) or 0) > 0
                ):
                    events.append(GameEvent.damage(
                        label=(
                            f"💥 {target_combatant.name} takes "
                            f"{spell_event.data['damage']} "
                            f"{spell_event.data.get('damage_type', '')} damage"
                        ),
                        target=target_combatant.name,
                        amount=spell_event.data["damage"],
                        damage_type=spell_event.data.get("damage_type", ""),
                        target_remaining_hp=target_combatant.current_hp,
                        target_max_hp=target_combatant.max_hp,
                    ))

                # Phase 3.5: concentration tracking. A successful cast of a
                # concentration spell starts concentration, auto-ending any
                # previous concentration (PHB p.203).
                if (
                    looked_up is not None
                    and getattr(looked_up, "concentration", False)
                    and spell_event.data.get("success")
                ):
                    from app.engine.concentration import ConcentrationState
                    prev = _get_concentration_state(game_state)
                    if prev is not None:
                        events.append(dm_end_concentration(
                            spell_name=prev.spell_name,
                            reason=f"Replaced by {looked_up.name}",
                        ))
                    spell_event.data["concentration_started"] = True
                    events.append(dm_start_concentration(
                        spell_name=looked_up.name,
                        spell_id=looked_up.id,
                    ))
                    game_state["concentration"] = ConcentrationState(
                        spell_name=looked_up.name,
                        spell_id=looked_up.id,
                        is_concentrating=True,
                    ).to_dict()
            elif func == _AOE_SPELL_ACTION:
                # Phase 3.5b: AoE multi-target spell resolution. One slot
                # consumed, one damage roll, per-target saving throws. Reuses
                # the real Spellbook (slot consumption via prepare_cast) and
                # resolve_spell_aoe_target for each combatant.
                if character is None:
                    logger.warning(
                        "Skipping cast_spell_aoe action: no character available"
                    )
                    continue
                if spellbook is None or not spellbook.is_caster:
                    logger.warning(
                        "Skipping cast_spell_aoe action: character is not a caster"
                    )
                    continue
                aoe_spell_id = args.get("spell_id")
                if not aoe_spell_id:
                    logger.warning("Skipping cast_spell_aoe action: missing spell_id")
                    continue
                target_ids = list(dict.fromkeys(args.get("target_ids") or []))
                if not target_ids or encounter is None:
                    # AoE needs both a target list and a live encounter.
                    from app.engine.spells import get_spell as _get_spell_aoe
                    _looked = _get_spell_aoe(_norm_spell_id(aoe_spell_id))
                    events.append(GameEvent.spell_cast(
                        label=(
                            f"🔮 {_looked.name if _looked else aoe_spell_id} "
                            f"(cast failed)"
                        ),
                        spell_name=_looked.name if _looked else aoe_spell_id,
                        spell_id=_looked.id if _looked else _norm_spell_id(aoe_spell_id),
                        level=_looked.level if _looked else 0,
                        school=(
                            _looked.school.value
                            if _looked and hasattr(_looked.school, "value")
                            else (str(_looked.school) if _looked else "")
                        ),
                        slot_level=None,
                        success=False,
                        message=(
                            "AoE spell requires target_ids and an active encounter."
                        ),
                    ))
                    continue

                # Build per-target specs from the encounter combatants and/or
                # the player. ``"player"`` is a valid target_id — the player is
                # not an encounter combatant (their HP lives on the Character),
                # so including them in target_ids lets the DM put the player in
                # an AoE blast radius. Routed damage then triggers a real
                # concentration check if the player is concentrating (cross-
                # phase polish: AoE spell damage on the player).
                target_specs: list[dict] = []
                is_player_target: list[bool] = []  # parallel to target_specs
                id_to_combatant: dict[str, "Combatant"] = {}
                for c in encounter.combatants:
                    id_to_combatant[c.id] = c
                from app.engine.spells import get_spell as _get_spell_aoe2
                _looked_aoe = _get_spell_aoe2(_norm_spell_id(aoe_spell_id))
                _save_ab = _looked_aoe.save_ability if _looked_aoe else None
                for tid in target_ids:
                    if tid == "player":
                        if character is None:
                            logger.warning(
                                "cast_spell_aoe: 'player' target but no "
                                "character available; skipping"
                            )
                            continue
                        target_specs.append({
                            "name": character.name or "Player",
                            "target_save_total": _character_save_total(
                                character, _save_ab,
                                conditions=game_state.get("conditions", []) or [],
                                exhaustion=game_state.get("exhaustion", 0) or 0,
                            ),
                        })
                        is_player_target.append(True)
                        continue
                    comb = id_to_combatant.get(tid)
                    if comb is None:
                        logger.warning(
                            f"cast_spell_aoe: target_id '{tid}' not in roster; skipping"
                        )
                        continue
                    target_specs.append({
                        "name": comb.name,
                        "target_save_total": _combatant_save_total(comb, _save_ab),
                    })
                    is_player_target.append(False)

                if not target_specs:
                    # No valid targets resolved — emit a failed summary.
                    events.append(GameEvent.spell_cast(
                        label=f"🔮 {aoe_spell_id} (cast failed)",
                        spell_name=aoe_spell_id,
                        spell_id=_norm_spell_id(aoe_spell_id),
                        level=0,
                        school="",
                        slot_level=None,
                        success=False,
                        message="AoE spell had no valid targets in the encounter.",
                    ))
                    continue

                requested_slot_aoe = args.get("slot_level")
                caster_mod_aoe = _caster_modifier_for_character(character, spellbook)
                active_conditions_aoe = game_state.get("conditions", []) or []

                summary_event, per_target = dm_cast_spell_aoe(
                    spellbook=spellbook,
                    spell_id=aoe_spell_id,
                    target_specs=target_specs,
                    slot_level=requested_slot_aoe,
                    caster_mod=caster_mod_aoe,
                    active_conditions=active_conditions_aoe,
                )

                # Attach the spell school/level for the frontend if the cast
                # failed before resolution (dm_cast_spell_aoe already fills
                # these on success).
                events.append(summary_event)

                # Apply per-target damage to the matching combatant and emit a
                # DAMAGE event (with save outcome) for each. Reuse the Phase 2
                # DamageCard; the optional made_save/half_damage fields surface
                # the per-target save result. Player targets (``"player"`` in
                # target_ids) route to ``character.current_hp`` and trigger a
                # concentration check — mirroring the plain ``damage`` action's
                # player path. ``per_target`` preserves ``target_specs`` order,
                # so it zips with the parallel ``is_player_target`` flags.
                if summary_event.data.get("success"):
                    # Map target name → combatant for HP application. Names are
                    # unique enough within an encounter for this coupling.
                    name_to_combatant = {c.name: c for c in encounter.combatants}
                    for res, is_player in zip(per_target, is_player_target):
                        dmg = res.get("damage", 0) or 0
                        if is_player:
                            # Player target: damage applies to character HP
                            # (not an encounter combatant) and triggers a
                            # concentration check if concentrating.
                            if character is None or dmg <= 0:
                                continue
                            before = int(character.current_hp or 0)
                            new_hp = max(0, before - int(dmg))
                            character.current_hp = new_hp
                            pname = character.name or "Player"
                            events.append(GameEvent.damage(
                                label=(
                                    f"💥 {pname} takes {dmg} "
                                    f"{res.get('damage_type', '')} damage"
                                ),
                                target=pname,
                                amount=int(dmg),
                                damage_type=res.get("damage_type", ""),
                                target_remaining_hp=new_hp,
                                target_max_hp=int(character.max_hp or new_hp),
                                made_save=res.get("made_save"),
                                half_damage=res.get("half_damage"),
                            ))
                            conc_state = _get_concentration_state(game_state)
                            if conc_state is not None:
                                _fire_concentration_check(
                                    events, game_state, character,
                                    conc_state, int(dmg),
                                )
                            continue
                        if dmg <= 0:
                            continue
                        comb = name_to_combatant.get(res.get("name"))
                        if comb is None:
                            continue
                        comb.take_damage(dmg)
                        events.append(GameEvent.damage(
                            label=(
                                f"💥 {comb.name} takes {dmg} "
                                f"{res.get('damage_type', '')} damage"
                            ),
                            target=comb.name,
                            amount=dmg,
                            damage_type=res.get("damage_type", ""),
                            target_remaining_hp=comb.current_hp,
                            target_max_hp=comb.max_hp,
                            made_save=res.get("made_save"),
                            half_damage=res.get("half_damage"),
                        ))

                    # Concentration coupling: a successful AoE cast of a
                    # concentration spell starts concentration (auto-ending any
                    # previous), mirroring the single-target cast_spell hook.
                    from app.engine.spells import get_spell as _get_spell_conc
                    _conc_spell = _get_spell_conc(_norm_spell_id(aoe_spell_id))
                    if (
                        _conc_spell is not None
                        and getattr(_conc_spell, "concentration", False)
                    ):
                        from app.engine.concentration import ConcentrationState
                        prev = _get_concentration_state(game_state)
                        if prev is not None:
                            events.append(dm_end_concentration(
                                spell_name=prev.spell_name,
                                reason=f"Replaced by {_conc_spell.name}",
                            ))
                        summary_event.data["concentration_started"] = True
                        events.append(dm_start_concentration(
                            spell_name=_conc_spell.name,
                            spell_id=_conc_spell.id,
                        ))
                        game_state["concentration"] = ConcentrationState(
                            spell_name=_conc_spell.name,
                            spell_id=_conc_spell.id,
                            is_concentrating=True,
                        ).to_dict()
            elif func in _INVENTORY_ACTIONS:
                # Phase 4: inventory operations resolved via the real engine.
                if character is None:
                    logger.warning(f"Skipping {func} action: no character available")
                    continue
                if inventory is None or not inventory_loaded:
                    logger.warning(f"Skipping {func} action: no inventory loaded")
                    continue
                if func == "give_item":
                    item_name = args.get("item_name") or args.get("name") or "Unknown Item"
                    event = dm_give_item(
                        inventory=inventory,
                        item_name=item_name,
                        item_type=args.get("item_type", "misc"),
                        quantity=args.get("quantity", 1),
                        rarity=args.get("rarity", "common"),
                        value=args.get("value", 0),
                        description=args.get("description", ""),
                        damage_dice=args.get("damage_dice", ""),
                        damage_type=args.get("damage_type", ""),
                        attack_bonus=args.get("attack_bonus", 0),
                        armor_type=args.get("armor_type", ""),
                        armor_bonus=args.get("armor_bonus", 0),
                        dex_limit=args.get("dex_limit"),
                        uses=args.get("uses", 1),
                        source=args.get("source", ""),
                    )
                    events.append(event)
                elif func == "remove_item":
                    item_id = args.get("item_id")
                    if not item_id:
                        logger.warning("Skipping remove_item action: missing item_id")
                        continue
                    events.append(dm_remove_item(
                        inventory=inventory,
                        item_id=str(item_id),
                        quantity=args.get("quantity", 1),
                    ))
                elif func == "equip_item":
                    item_id = args.get("item_id")
                    if not item_id:
                        logger.warning("Skipping equip_item action: missing item_id")
                        continue
                    event = dm_equip_item(inventory=inventory, item_id=str(item_id))
                    # AC coupling: recompute Armor Class after a successful equip
                    # (same _recalc_armor_class the Inventory API uses).
                    if event.data.get("success"):
                        try:
                            from app.api.inventory import _recalc_armor_class
                            _recalc_armor_class(character, inventory)
                            event.data["ac_after"] = character.armor_class
                        except Exception as e:
                            logger.error(f"AC recalc after equip failed: {e}")
                    events.append(event)
                elif func == "use_item":
                    item_id = args.get("item_id")
                    if not item_id:
                        logger.warning("Skipping use_item action: missing item_id")
                        continue
                    event = dm_use_item(inventory=inventory, item_id=str(item_id))
                    # HP coupling: a healing potion restores HP (2d4+2), mirroring
                    # the Inventory API's use_item endpoint.
                    if event.data.get("success"):
                        iname = (event.data.get("item_name") or "").lower()
                        if "healing" in iname or "potion" in iname:
                            try:
                                heal = roll_dice(2, 4, 2).total
                                before = int(character.current_hp or 0)
                                max_hp = int(character.max_hp or before)
                                character.current_hp = min(max_hp, before + heal)
                                event.data["healing"] = heal
                            except Exception as e:
                                logger.error(f"Healing on use_item failed: {e}")
                    events.append(event)
            elif func in _CONDITION_ACTIONS:
                # Phase 5: condition operations resolved via the conditions
                # engine. Dual-state: player conditions live in game_state,
                # combatant conditions live on the Combatant object.
                cond = args.get("condition")
                if not cond:
                    logger.warning(f"Skipping {func} action: missing condition")
                    continue
                target_id = args.get("target") or "player"
                duration = args.get("duration")

                # Resolve the target: player adapter or encounter combatant.
                cond_target = None
                target_type = "player"
                if target_id and target_id != "player" and encounter is not None:
                    for c in encounter.combatants:
                        if c.id == target_id:
                            cond_target = c
                            target_type = "combatant"
                            break
                if cond_target is None:
                    # Player target — build the adapter from game_state.
                    player_name = str(character.name) if character else "Player"
                    cond_target = _PlayerConditionState(
                        name=player_name,
                        conditions=list(game_state.get("conditions") or []),
                        condition_durations=dict(game_state.get("condition_durations") or {}),
                    )

                if func == "apply_condition":
                    event = dm_apply_condition(
                        target=cond_target,
                        condition=cond,
                        duration=duration,
                    )
                else:  # remove_condition
                    event = dm_remove_condition(
                        target=cond_target,
                        condition=cond,
                    )
                # Fill in target_type for the event.
                event.data["target_type"] = target_type
                events.append(event)

                # Sync player conditions back to game_state.
                if target_type == "player":
                    game_state["conditions"] = list(cond_target.conditions)
                    game_state["condition_durations"] = dict(cond_target.condition_durations)

                    # Phase 3.5: an incapacitating condition applied to the
                    # concentrating player breaks concentration (PHB p.203).
                    if (
                        func == "apply_condition"
                        and event.data.get("success")
                        and _norm_condition(cond) in _CONCENTRATION_BREAKING_CONDITIONS
                    ):
                        conc_state = _get_concentration_state(game_state)
                        if conc_state is not None:
                            events.append(GameEvent.concentration(
                                label=f"💥 Concentration broken on {conc_state.spell_name}",
                                operation="broken",
                                spell_name=conc_state.spell_name,
                                spell_id=conc_state.spell_id,
                                reason=f"Incapacitated by {_norm_condition(cond)}",
                            ))
                            game_state.pop("concentration", None)
            elif func == _CONCENTRATION_ACTION:
                # Phase 3.5: the DM/player voluntarily ends concentration.
                conc_state = _get_concentration_state(game_state)
                if conc_state is None:
                    events.append(GameEvent.concentration(
                        label="🛑 No concentration to end",
                        operation="ended",
                        success=False,
                        message="The player is not concentrating on any spell.",
                    ))
                else:
                    reason = args.get("reason", "Concentration ended")
                    events.append(dm_end_concentration(
                        spell_name=conc_state.spell_name,
                        reason=reason,
                    ))
                    game_state.pop("concentration", None)
            else:
                logger.warning(f"Unknown game_action function: {func}")
            if cost and len(events) > before_events and events[before_events].data.get("success", True):
                encounter.current_combatant.spent_actions.append(cost)
        except Exception as e:
            logger.error(f"Failed to resolve game action {func}: {e}")
        finally:
            # Damage and potions affect the sheet directly, while attacks
            # and targeted spells operate on the encounter's player.
            if player and character:
                if character.current_hp != old_hp:
                    player.current_hp = character.current_hp
                elif player.current_hp != old_combat_hp:
                    character.current_hp = player.current_hp
                if character.armor_class != old_ac:
                    player.armor_class = character.armor_class

    # Persist spellbook back to character.spells if it was loaded/mutated
    if spellbook_loaded and spellbook is not None:
        try:
            from app.api.spells import _save_spellbook
            _save_spellbook(character, spellbook)
        except Exception as e:
            logger.error(f"Failed to persist spellbook after DM spell casting: {e}")

    # Persist inventory back to character.inventory if it was loaded/mutated
    # (Phase 4). The caller's db.commit() persists the column change.
    if inventory_loaded and inventory is not None:
        try:
            from app.api.inventory import _save_inventory
            _save_inventory(character, inventory)
        except Exception as e:
            logger.error(f"Failed to persist inventory after DM item actions: {e}")

    # Persist encounter back if it was loaded and mutated
    if encounter is not None:
        if auto_started_encounter:
            game_state["in_combat"] = any(
                c.side == "enemy" and c.is_alive for c in encounter.combatants
            )
        game_state["combat"] = encounter.to_dict()

    return events, game_state


def _compute_skill_modifier(character: Character, skill: str) -> int:
    """Compute the skill modifier for a character.

    Uses the existing skills engine (ability mod + proficiency/expertise).
    Falls back to 0 for unknown skills.
    """
    try:
        from app.engine.skills import calculate_skill_modifier
        return calculate_skill_modifier(skill, character)
    except (ValueError, Exception) as e:
        logger.warning(f"Could not compute skill modifier for '{skill}': {e}")
        return 0


def _turn_update_list(result: Any, field: str) -> list[Any]:
    """Return a turn-update field as a list, or [] if absent/malformed."""
    value = getattr(result, field, None)
    return list(value) if isinstance(value, (list, tuple)) else []


def _apply_quest_updates(
    result: Any,
    game_state: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    """Apply quest fields from a turn-updates prediction to the quest log.

    Deterministic: only quests offered/completed/failed are applied, and
    completion/failure only affect currently-active quests (matched by
    the quest engine's case-insensitive partial-title match).

    Returns:
        Tuple of (updated game_state, list of information_revealed strings)
    """
    quest_log = extract_quest_log_from_game_state(game_state)

    # Process new quests offered
    for quest_data in _turn_update_list(result, "quests_offered"):
        if not isinstance(quest_data, dict):
            continue
        title = quest_data.get("title")
        if not isinstance(title, str) or not title.strip():
            continue
        quest_log.add_quest(
            title=title.strip(),
            description=quest_data.get("description", ""),
            giver=quest_data.get("giver", ""),
            objective=quest_data.get("objective", ""),
            reward_hint=quest_data.get("reward_hint", ""),
        )

    # Process quests completed
    for title in _turn_update_list(result, "quests_completed"):
        if not isinstance(title, str) or not title.strip():
            continue
        quest = quest_log.find_quest_by_title(title.strip())
        if quest and quest.status == "active":
            quest_log.update_quest_status(quest.id, "completed")

    # Process quests failed
    for title in _turn_update_list(result, "quests_failed"):
        if not isinstance(title, str) or not title.strip():
            continue
        quest = quest_log.find_quest_by_title(title.strip())
        if quest and quest.status == "active":
            quest_log.update_quest_status(quest.id, "failed")

    # Merge updated quest log back into game state
    updated_state = merge_quest_log_into_game_state(game_state, quest_log)
    info_revealed = [
        item for item in _turn_update_list(result, "information_revealed")
        if isinstance(item, str)
    ]
    return updated_state, info_revealed


def _apply_npc_mood_updates(
    result: Any,
    game_state: dict[str, Any],
) -> dict[str, Any]:
    """Apply NPC mood changes from a turn-updates prediction to world state.

    Trust changes are clamped to -20..20 as per the signature contract.
    Returns updated game_state with NPC relationship changes applied.
    """
    world_state = extract_world_state_from_game_state(game_state)

    # Process each detected mood change
    for mood_change_data in _turn_update_list(result, "npc_mood_changes"):
        if not isinstance(mood_change_data, dict):
            continue
        npc_name = mood_change_data.get("npc_name", "")
        if not isinstance(npc_name, str):
            continue
        npc_name = npc_name.strip()
        if not npc_name:
            continue

        try:
            trust_change = int(mood_change_data.get("trust_change", 0))
        except (TypeError, ValueError):
            trust_change = 0
        # Clamp trust change to -20..20 as per signature documented output range.
        # This is a safety net in case the LLM violates the contract.
        trust_change = max(-20, min(20, trust_change))

        # Apply the change via world_state
        reason = mood_change_data.get("reason", "")
        interaction_summary = reason or f"Mood detected as {mood_change_data.get('mood_change', 'unknown')}"
        world_state.update_npc_relationship(
            npc_name=npc_name,
            trust_change=trust_change,
            interaction_summary=interaction_summary,
        )

    # Merge updated world state back into game state
    return merge_world_state_into_game_state(game_state, world_state)


def _apply_game_flag_updates(
    result: Any,
    game_state: dict[str, Any],
) -> dict[str, Any]:
    """Apply flag set/clear fields from a turn-updates prediction.

    Returns updated game_state with flag changes applied.
    """
    world_state = extract_world_state_from_game_state(game_state)

    # Process flags to set
    for flag_name in _turn_update_list(result, "flags_to_set"):
        if isinstance(flag_name, str) and flag_name.strip():  # Skip empty strings
            world_state.set_flag(flag_name.strip(), True)

    # Process flags to clear
    for flag_name in _turn_update_list(result, "flags_to_clear"):
        if isinstance(flag_name, str) and flag_name.strip():  # Skip empty strings
            world_state.clear_flag(flag_name.strip())

    # Merge updated world state back into game state
    return merge_world_state_into_game_state(game_state, world_state)


def _extract_action_suggestions(result: Any) -> list[str]:
    """Extract scene-aware action suggestions from a turn-updates prediction.

    Filters out empty/None suggestions. Returns [] if absent/malformed.
    """
    return [
        s.strip() for s in _turn_update_list(result, "action_suggestions")
        if isinstance(s, str) and s.strip()
    ]


async def _apply_turn_updates(
    narration: str,
    game_state: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    """Run one turn-updates prediction off the event loop and apply it.

    Replaces the four serial post-narration DSPy calls (quests, NPC mood,
    game flags, action suggestions) with a single prediction, applied
    deterministically in the original order (quests, then mood, then
    flags). On any failure the original game_state is returned unchanged
    with no suggestions, so the turn still persists.

    Returns:
        Tuple of (updated game_state, action suggestions)
    """
    quest_log = extract_quest_log_from_game_state(game_state)
    existing_titles = [q.title for q in quest_log.get_quests_by_status("active")]

    def _call():
        ensure_dspy_configured()
        module = get_turn_updates_module()
        return module(narration=narration, existing_quests=existing_titles)

    try:
        result = await run_in_threadpool(_call)
    except Exception as e:
        logger.error(f"Turn updates failed: {e}")
        return game_state, []

    updated_state, _info_revealed = _apply_quest_updates(result, game_state)
    updated_state = _apply_npc_mood_updates(result, updated_state)
    updated_state = _apply_game_flag_updates(result, updated_state)
    return updated_state, _extract_action_suggestions(result)


def _resolved_prompt(user_prompt: str, game_actions: list[dict], game_events: list[GameEvent]) -> str:
    check_results = _format_check_results(game_events)
    narration_prompt = user_prompt
    if check_results:
        narration_prompt += "\n\n" + check_results

    # The original scene describes the pre-turn state. Include actual
    # tool outcomes so the narrator knows about hits, spent slots, etc.
    outcomes = [
        {"type": event.type.value, "label": event.label, "data": event.data}
        for event in game_events if event.type != GameEventType.DICE_ROLL
    ]
    if outcomes:
        narration_prompt += (
            "\n\nEngine events (authoritative, check_prompt awaits a player roll):\n"
            + json.dumps(outcomes, ensure_ascii=False, separators=(",", ":"))
        )

    if game_actions and not game_events:
        narration_prompt += "\nThe engine rejected the proposed actions. Do not narrate success or state changes."

    return narration_prompt


def _format_check_results(game_events: list[GameEvent]) -> str:
    """Format resolved game events as text for the narration prompt.

    The DM narration is generated AFTER game actions are resolved, so the
    narration can incorporate the actual dice results. This helper turns
    dice_roll / check events into a concise text block appended to the
    situation prompt.

    Returns an empty string when there are no check-type events.
    """
    parts: list[str] = []
    for event in game_events:
        if event.type != GameEventType.DICE_ROLL:
            continue
        data = event.data
        line = f"  {event.label}: {data['total']}"
        if data.get("dc") is not None:
            line += f" vs DC {data['dc']}"
        if data.get("success") is not None:
            line += " → SUCCESS" if data["success"] else " → FAILURE"
        parts.append(line)
    if not parts:
        return ""
    return "CHECK_RESULTS (already rolled — narrate the outcome accordingly):\n" + "\n".join(parts)


def _resolve_skill_check(
    action: str,
    character: Character,
    game_state: dict[str, Any],
    recent_context: str,
) -> dict[str, Any]:
    """Resolve a freeform player action using DSPy skill check resolver.

    This provides structured mechanical outcomes (success, stat changes,
    items gained, XP) for actions that don't map to standard 5e mechanics.

    Returns:
        Dict with resolution data:
        - success: bool
        - degree: str (great_success, success, partial_success, failure, critical_failure)
        - stat_changes: dict
        - items_gained: list
        - experience_gained: int
        - narrative_notes: str
        Empty dict on failure.
    """
    try:
        ensure_dspy_configured()
        module = get_skill_check_resolver_module()

        # Build character context
        character_context = f"""\
Character: {character.name}, Level {character.level} {character.race} {character.char_class}
Ability Scores: STR {character.strength}, DEX {character.dexterity}, CON {character.constitution},
               INT {character.intelligence}, WIS {character.wisdom}, CHA {character.charisma}
HP: {character.current_hp}/{character.max_hp}
AC: {character.armor_class}
Conditions: {', '.join(game_state.get('conditions', ['none']))}
"""
        # Add skill proficiencies if available
        try:
            from app.engine.skills import get_skill_proficiencies
            skill_profs = get_skill_proficiencies(character)
            if skill_profs:
                character_context += f"Skill Proficiencies: {', '.join(sorted(skill_profs))}\n"
        except Exception:
            pass  # Skills not critical

        # Build scene context
        scene_context = f"""\
Location: {game_state.get('location', 'Unknown')}
Recent Events: {recent_context[:500]}  # Truncated for brevity
Active Conditions: {', '.join(game_state.get('conditions', []))}
"""
        result = module(
            action=action,
            character_context=character_context,
            scene_context=scene_context,
        )

        return {
            "success": getattr(result, "success", False),
            "degree": getattr(result, "degree", "failure"),
            "stat_changes": getattr(result, "stat_changes", {}) or {},
            "items_gained": getattr(result, "items_gained", []) or [],
            "experience_gained": getattr(result, "experience_gained", 0) or 0,
            "narrative_notes": getattr(result, "narrative_notes", ""),
        }
    except Exception as e:
        logger = __import__("logging").getLogger(__name__)
        logger.error(f"Skill check resolution failed: {e}")
        return {}


def _sse(payload: dict) -> str:
    """Format a dict as a Server-Sent Events data line."""
    return f"data: {json.dumps(payload)}\n\n"


class GameCreate(BaseModel):
    name: str = "New Adventure"
    character_id: int
    world_id: int


class PlayerAction(BaseModel):
    action: str


class CheckRequest(BaseModel):
    """Player-initiated check resolution request (from a check_prompt GameEvent)."""
    skill: str
    dc: int | None = None


class DMResponse(BaseModel):
    narration: str
    action_suggestions: list[str] = []
    choices: list[str] | None = None
    combat_active: bool = False
    roll_requested: bool = False
    skill_check_resolution: dict[str, Any] = {}
    game_events: list[dict[str, Any]] = []


@router.post("/create")
def create_game(game_data: GameCreate, db: Session = Depends(get_db)):
    """Create a new game session linking a character to a world."""
    character = db.query(Character).filter(Character.id == game_data.character_id).first()
    if not character:
        raise HTTPException(status_code=404, detail="Character not found")

    world = db.query(World).filter(World.id == game_data.world_id).first()
    if not world:
        raise HTTPException(status_code=404, detail="World not found")

    world_data = json.loads(world.world_data)
    starting_loc = world_data.get("starting_settlement", {}).get("name", "Unknown")

    # Build initial game state
    game_state = {
        "location": starting_loc,
        "visited_locations": [starting_loc],
        "active_quests": [],
        "completed_quests": [],
        "npcs_met": [],
        "conditions": [],
        "in_combat": False,
    }

    save = GameSave(
        name=game_data.name,
        character_id=game_data.character_id,
        world_id=game_data.world_id,
        game_state=json.dumps(game_state),
        story_log=json.dumps([]),
    )

    db.add(save)
    db.commit()
    db.refresh(save)
    return {"game_id": save.id, "starting_location": starting_loc}


@router.post("/{game_id}/start")
async def start_adventure(game_id: int, db: Session = Depends(get_db)):
    """Get the opening narration for the adventure."""
    save = db.query(GameSave).filter(GameSave.id == game_id).first()
    if not save:
        raise HTTPException(status_code=404, detail="Game not found")

    character = save.character
    world = save.world
    world_data = json.loads(world.world_data)

    user_prompt = f"""\
The adventure begins.

World: {world.name}
Setting: {world_data.get('description', '')}
Starting Location: {world_data.get('starting_settlement', {}).get('name', '')}
Hook: {world_data.get('hook', '')}

Character: {character.name}, a level {character.level} {character.race} {character.char_class}.
Alignment: {_alignment_for_dm(character.alignment)}

Narrate the opening scene. Set the mood, introduce the setting, and present the hook.
End with 2-3 clear choices for the player.
"""

    narration = await _dm_narrate(situation=user_prompt)

    # One turn-updates prediction (quests, mood, flags, suggestions)
    game_state = json.loads(save.game_state)
    game_state, action_suggestions = await _apply_turn_updates(narration, game_state)

    # Save to story log
    save.append_story({"role": "dm", "content": narration, "timestamp": utcnow().isoformat()})
    save.game_state = json.dumps(game_state)
    db.commit()

    return {"narration": narration, "action_suggestions": action_suggestions}


def _alignment_for_dm(alignment: str | None) -> str:
    """Render a character's alignment for DM context (id known or 'Unaligned')."""
    if not alignment:
        return "Unaligned"
    from app.engine.alignment import alignment_context
    ctx = alignment_context(alignment)
    return ctx or "Unaligned"


def _exhaustion_for_dm(level) -> str:
    """Render a character's exhaustion level for DM context.

    Returns 'none' at level 0, otherwise 'level N (<short effects>)'. The DM
    needs to know exhaustion so it can narrate its debilitating effects and
    adjudicate hazards that add levels.
    """
    try:
        lvl = int(level or 0)
    except (TypeError, ValueError):
        lvl = 0
    if lvl <= 0:
        return "none"
    from app.engine import exhaustion as exhaust
    effects = exhaust.level_effects(lvl)
    return f"level {lvl} ({'; '.join(effects['active_effects']) or 'afflicted'})"


def _survival_for_dm(game_state: dict, character) -> str:
    """Render a character's food/water situation for DM context.

    Returns 'well provisioned' when the character is eating and drinking, or a
    short note flagging how many days of deprivation have accrued and whether
    the character is actively starving/dehydrated — so the DM can narrate the
    toll of a long trek or a desert crossing.
    """
    from app.engine import starvation as surv
    from app.engine.dice import ability_modifier
    state = surv.SurvivalState.from_dict(game_state.get("survival"))
    if state.days_without_food == 0 and state.days_without_water == 0:
        return "well provisioned"
    con_mod = ability_modifier(int(getattr(character, "constitution", 10) or 10))
    env = game_state.get("environment")
    temp = env.get("temperature", "normal") if isinstance(env, dict) else "normal"
    summ = surv.deficit_summary(state, con_mod, surv.is_hot(temp))
    parts = []
    if state.days_without_food > 0:
        tag = "starving" if summ["starving"] else f"{summ['food_days_until_exhaustion']} food-day(s) of grace left"
        parts.append(f"{state.days_without_food} day(s) without food ({tag})")
    if state.days_without_water > 0:
        need = summ["daily_water_gal"]
        parts.append(f"{state.days_without_water} day(s) without water (need {need} gal/day)")
    return "; ".join(parts) or "well provisioned"


def _mount_for_dm(game_state: dict) -> str:
    """Render the character's mount situation for DM context.

    Returns 'on foot' when the character has no mount, or a short note naming
    the mount, its HP, and its overland-travel multiplier — so the DM can
    narrate mounted travel, aerial scouting, and the consequences of a downed
    steed in combat.
    """
    from app.engine import mounts
    state = mounts.MountState.from_dict(game_state.get("mount"))
    return mounts.mount_for_dm(state)


def _downtime_for_dm(game_state: dict, character) -> str:
    """Render the character's between-adventures situation for DM context.

    Surfaces the character's purse (gold) plus their most recent downtime
    activity, so the DM can narrate the texture of off-screen life — a flush
    purse after a heist, hard-won training, a week of carousing — and weight
    costs and opportunities accordingly. Returns just the wealth when no
    downtime activity has been recorded yet.
    """
    try:
        gold = int(getattr(character, "gold", 0) or 0)
    except (TypeError, ValueError):
        gold = 0
    dt_state = game_state.get("downtime") or {}
    wealth = f"{gold} gp"
    if isinstance(dt_state, dict) and dt_state.get("name"):
        return f"{wealth}; recently: {dt_state['name'].lower()}"
    return wealth


def _subclass_for_dm(character) -> str:
    """Render the character's subclass for DM context.

    Returns 'none' when no subclass is modelled, a prompt when one is due, or
    the subclass name plus its active features — so the DM can narrate a
    Champion's improved crits, a Life cleric's enhanced healing, etc.
    """
    from app.engine import subclasses
    primary = character.primary_class
    sub_id = character.subclass_dict.get(primary) if hasattr(character, "subclass_dict") else None
    return subclasses.subclass_summary_for_dm(primary, sub_id, character.level)


def _boss_for_dm(game_state: dict) -> str:
    """Render the active combat's legendary/lair creatures for DM context.

    When the party is fighting a legendary boss, surfaces the creature's
    legendary-action budget + remaining actions and any lair actions, so the
    DM narrates off-turn legendary strikes and lair hazards correctly. Returns
    'none' outside of combat or when no legendary creature is present.
    """
    if not game_state.get("in_combat", False):
        return "none"
    from app.engine import legendary as legendary_mod
    combat = game_state.get("combat") or {}
    lair_raw = combat.get("lair_actions") or []
    lair = [legendary_mod.LairAction.from_dict(a) for a in lair_raw]
    lines: list[str] = []
    for c in combat.get("combatants", []):
        if not legendary_mod.is_legendary(c):
            continue
        state = legendary_mod.LegendaryState(
            budget_max=c.get("legendary_budget_max", 3) or 3,
            budget_used=c.get("legendary_budget_used", 0) or 0,
        )
        summary = legendary_mod.legendary_summary_for_dm(
            type("X", (), {"name": c.get("name", "Creature"),
                            "is_legendary": True,
                            "legendary_actions": c.get("legendary_actions", []),
                            "legendary_budget_max": c.get("legendary_budget_max", 3),
                            "lair_actions": []})()
        )
        lines.append(f"{c.get('name', 'Creature')} — {summary} [{state.remaining}/{state.budget_max} left]")
    if lair:
        names = ", ".join(a.name for a in lair)
        lines.append(f"Lair actions (initiative {legendary_mod.LAIR_INITIATIVE_COUNT}): {names}")
    return "; ".join(lines) if lines else "none"


@router.post("/{game_id}/start/stream")
async def start_adventure_stream(game_id: int, session_factory=Depends(get_session_factory)):
    """Stream the opening narration to the client via Server-Sent Events.

    Streams DM narration token-by-token, then persists the full narration to
    the story log once streaming completes. Emits ``chunk`` events while the
    LLM is producing text and a final ``done`` event.
    """
    # Read phase: load game in a short-lived session.
    db = session_factory()
    try:
        save = db.query(GameSave).filter(GameSave.id == game_id).first()
        if not save:
            raise HTTPException(status_code=404, detail="Game not found")
        character = save.character
        world = save.world
        world_data = json.loads(world.world_data)

        user_prompt = f"""\
The adventure begins.

World: {world.name}
Setting: {world_data.get('description', '')}
Starting Location: {world_data.get('starting_settlement', {}).get('name', '')}
Hook: {world_data.get('hook', '')}

Character: {character.name}, a level {character.level} {character.race} {character.char_class}.
Alignment: {_alignment_for_dm(character.alignment)}

Narrate the opening scene. Set the mood, introduce the setting, and present the hook.
End with 2-3 clear choices for the player.
"""
    finally:
        db.close()

    async def event_stream():
        collected: list[str] = []
        try:
            async for chunk in stream_narration_dspy(user_prompt=user_prompt):
                collected.append(chunk)
                yield _sse({"type": "chunk", "content": chunk})
        except Exception as exc:  # noqa: BLE001 - surface errors to the client
            yield _sse({"type": "error", "message": str(exc)})
            return

        narration = "".join(collected)
        action_suggestions: list[str] = []  # Initialize for use in done event

        # Persist the completed narration.
        db = session_factory()
        try:
            save = db.query(GameSave).filter(GameSave.id == game_id).first()
            if save:
                # One turn-updates prediction (quests, mood, flags, suggestions)
                game_state = json.loads(save.game_state)
                game_state, action_suggestions = await _apply_turn_updates(narration, game_state)

                save.append_story({
                    "role": "dm",
                    "content": narration,
                    "timestamp": utcnow().isoformat(),
                })
                save.game_state = json.dumps(game_state)
                db.commit()
        finally:
            db.close()

        yield _sse({
            "type": "done",
            "action_suggestions": action_suggestions,
            "active_quests": game_state.get("active_quests", []),
        })

    return StreamingResponse(event_stream(), media_type="text/event-stream")


async def _finish_turn(game_id, session_factory, turn_id=None):
    return await complete_turn(
        game_id, session_factory, _apply_turn_updates, get_context_manager(), turn_id
    )


@router.post("/{game_id}/turns/{turn_id}/updates")
async def turn_updates(game_id: int, turn_id: str, session_factory=Depends(get_session_factory)):
    result = await _finish_turn(game_id, session_factory, turn_id)
    if result is None:
        raise HTTPException(status_code=409, detail="Turn is no longer current")
    return result


@router.post("/{game_id}/action", response_model=DMResponse)
async def player_action(game_id: int, action: PlayerAction, db: Session = Depends(get_db),
                        session_factory=Depends(get_session_factory)):
    """Process a player action and get DM response."""
    await _finish_turn(game_id, session_factory)
    db.expire_all()
    save = db.query(GameSave).filter(GameSave.id == game_id).first()
    if not save:
        raise HTTPException(status_code=404, detail="Game not found")

    character = save.character
    world = save.world
    game_state = json.loads(save.game_state)
    story_count = save.story_query().count()
    
    # Context management
    context_manager = get_context_manager()
    
    # Load existing summary
    summary = None
    if save.story_summary and save.story_summary != "null":
        summary_data = json.loads(save.story_summary)
        summary = StorySummary.from_dict(summary_data)
    
    # Build context using context manager
    recent_context = context_manager.saved_context(save, story_count, summary, action.action)
    
    base_context = f"""\
Character: {character.name} (Level {character.level} {character.race} {character.char_class})
Alignment: {_alignment_for_dm(character.alignment)}
HP: {character.current_hp}/{character.max_hp}
AC: {character.armor_class}
Location: {game_state.get('location', 'Unknown')}
Conditions: {', '.join(game_state.get('conditions', ['none']))}
Exhaustion: {_exhaustion_for_dm(game_state.get('exhaustion', 0))}
Sustenance: {_survival_for_dm(game_state, character)}
Mount: {_mount_for_dm(game_state)}
Downtime: {_downtime_for_dm(game_state, character)}
Subclass: {_subclass_for_dm(character)}
Boss: {_boss_for_dm(game_state)}
{_combatant_roster_for_dm(game_state)}
{_available_spells_for_dm(character)}
{_inventory_for_dm(character)}
{_conditions_for_dm(game_state, character)}
{_concentration_for_dm(game_state, character)}
"""

    user_prompt = f"""{ENCOUNTER_PROMPT.format(
        location=game_state.get("location", "Unknown"),
        hp=character.current_hp,
        max_hp=character.max_hp,
        conditions=", ".join(game_state.get("conditions", ["none"])),
        recent_events=recent_context,
        player_action=action.action,
    )}

{base_context}"""

    game_actions = route_action(action.action, game_state, character)
    routed = game_actions is not None
    if game_actions is None:
        narration, game_actions = await _dm_actionable_narrate(situation=user_prompt)
    game_events, game_state = _resolve_game_actions(
        game_actions,
        game_state,
        character=character,
        scene_context=f"{recent_context}\n{action.action}",
    )
    if routed or _format_check_results(game_events) or (game_actions and not game_events):
        narration = await _dm_narrate(situation=_resolved_prompt(user_prompt, game_actions, game_events))

    # One turn-updates prediction (quests, mood, flags, suggestions)
    game_state, action_suggestions = await _apply_turn_updates(narration, game_state)
    game_state.pop("_turn", None)

    # Log the exchange
    story_log = []
    story_log.append({"role": "player", "content": action.action, "timestamp": utcnow().isoformat()})
    story_log.append({"role": "dm", "content": narration, "timestamp": utcnow().isoformat()})
    story_log[-1]["mechanics"] = {"actions": game_actions, "events": [e.to_dict() for e in game_events]}
    save.append_story(*story_log)
    save.game_state = json.dumps(game_state)
    save.updated_at = utcnow()

    # Check if we need to summarize
    if context_manager.should_summarize(range(story_count + 2), summary):
        try:
            new_summary = await context_manager.summarize_story(save.story_text(), summary)
        except RuntimeError:
            logger.warning("Deferring failed summary for game %s", game_id)
        else:
            if new_summary.summary:
                save.story_summary = json.dumps(new_summary.to_dict())
                save.current_act = new_summary.current_act or save.current_act

    db.commit()

    return DMResponse(
        narration=narration,
        action_suggestions=action_suggestions,
        combat_active=game_state.get("in_combat", False),
        game_events=[e.to_dict() for e in game_events],
    )


@router.post("/{game_id}/action/stream")
async def player_action_stream(game_id: int, action: PlayerAction, session_factory=Depends(get_session_factory)):
    """Stream the DM's response to a player action via Server-Sent Events.

    Mirrors the non-streaming ``player_action`` endpoint but emits narration
    token-by-token. The player's action and the full DM response are persisted
    to the story log once streaming completes. Emits ``chunk`` events followed
    by a ``done`` event that carries combat state metadata.
    """
    started = perf_counter()
    await _finish_turn(game_id, session_factory)
    turn_id = uuid4().hex
    # Read phase: load the current game state in a short-lived session.
    db = session_factory()
    try:
        save = db.query(GameSave).filter(GameSave.id == game_id).first()
        if not save:
            raise HTTPException(status_code=404, detail="Game not found")
        character = save.character
        game_state = json.loads(save.game_state)
        story_count = save.story_query().count()
        
        # Context management
        context_manager = get_context_manager()
        
        # Load existing summary
        summary = None
        if save.story_summary and save.story_summary != "null":
            summary_data = json.loads(save.story_summary)
            summary = StorySummary.from_dict(summary_data)
        
        # Build context using context manager
        recent_context = context_manager.saved_context(save, story_count, summary, action.action)
        
        base_context = f"""\
Character: {character.name} (Level {character.level} {character.race} {character.char_class})
Alignment: {_alignment_for_dm(character.alignment)}
HP: {character.current_hp}/{character.max_hp}
AC: {character.armor_class}
Location: {game_state.get('location', 'Unknown')}
Conditions: {', '.join(game_state.get('conditions', ['none']))}
Exhaustion: {_exhaustion_for_dm(game_state.get('exhaustion', 0))}
Sustenance: {_survival_for_dm(game_state, character)}
Mount: {_mount_for_dm(game_state)}
Downtime: {_downtime_for_dm(game_state, character)}
Subclass: {_subclass_for_dm(character)}
Boss: {_boss_for_dm(game_state)}
{_combatant_roster_for_dm(game_state)}
{_available_spells_for_dm(character)}
{_inventory_for_dm(character)}
{_conditions_for_dm(game_state, character)}
{_concentration_for_dm(game_state, character)}
"""

        user_prompt = f"""{ENCOUNTER_PROMPT.format(
            location=game_state.get("location", "Unknown"),
            hp=character.current_hp,
            max_hp=character.max_hp,
            conditions=", ".join(game_state.get("conditions", ["none"])),
            recent_events=recent_context,
            player_action=action.action,
        )}

{base_context}"""

        # Store character and game_state for use in the async stream
        stored_character = character
        stored_game_state = game_state
        save_version = save.updated_at
        current_act = save.current_act
        character_before = {
            field: getattr(character, field)
            for field in ("spells", "inventory", "current_hp", "armor_class")
        }
    finally:
        db.close()

    async def event_stream():
        # Local working copy of game_state for mutation during this turn.
        # Using a separate name avoids Python's UnboundLocalError when
        # reassigning a closure variable.
        gs = stored_game_state

        # ---- Phase 1: Pre-resolve game actions (determines checks) ----
        # Determine and resolve game_actions BEFORE narration so the narrative
        # can incorporate actual dice results. This replaces the old flow where
        # narration was streamed first and game actions resolved after.
        game_events: list[GameEvent] = []
        game_actions = []
        try:
            # The narration prompt says that absent CHECK_RESULTS imply no
            # check. Planning happens before those results can exist.
            planning_context = (
                f"{base_context}\nRecent events: {recent_context}\n"
                f"Player action: {action.action}"
            )
            game_actions = route_action(action.action, gs, stored_character)
            if game_actions is None:
                game_actions = await _plan_game_actions(situation=planning_context)
            game_events, gs = _resolve_game_actions(
                game_actions,
                gs,
                character=stored_character,
                scene_context=f"{recent_context}\n{action.action}",
            )
        except Exception as e:
            logger.error(f"Pre-narration game action resolution failed: {e}")

        planned = perf_counter()

        # ---- Phase 2: Build augmented prompt with check results ----
        narration_prompt = _resolved_prompt(user_prompt, game_actions, game_events)

        # ---- Phase 3: Stream narration (reflects check results) ----
        collected: list[str] = []
        try:
            async for chunk in stream_narration_dspy(user_prompt=narration_prompt):
                if not collected:
                    logger.info("Turn %s first chunk in %.0f ms (planning complete at %.0f ms)",
                                game_id, (perf_counter() - started) * 1000,
                                (planned - started) * 1000)
                collected.append(chunk)
                yield _sse({"type": "chunk", "content": chunk})
        except Exception as exc:  # noqa: BLE001 - surface errors to the client
            yield _sse({"type": "error", "message": str(exc)})
            return

        narrated = perf_counter()
        narration = "".join(collected)
        if not narration.strip():
            yield _sse({"type": "error", "message": "The DM returned no narration."})
            return

        # The analysis marker is durable even if the browser disconnects.
        game_state = gs
        game_state["_turn"] = {"id": turn_id, "pending": True, "end": story_count + 2}
        now = utcnow().isoformat()
        log = [
            {"role": "player", "content": action.action, "timestamp": now},
            {"role": "dm", "content": narration, "timestamp": now,
             "mechanics": {"actions": game_actions, "events": [e.to_dict() for e in game_events]}},
        ]
        changes = {"game_state": json.dumps(game_state)}
        # Compare and write in one statement so a slower turn cannot overwrite
        # a newer save. Roll back both writes if character state also changed.
        character_changes = {
            field: getattr(stored_character, field)
            for field, before in character_before.items()
            if getattr(stored_character, field) != before
        }
        with session_factory() as db:
            saved = db.query(GameSave).filter_by(id=game_id, updated_at=save_version).update(
                changes, synchronize_session=False
            )
            if saved and character_changes:
                saved = db.query(Character).filter_by(
                    id=stored_character.id, **character_before
                ).update(character_changes, synchronize_session=False)
            if saved:
                db.get(GameSave, game_id).append_story(*log)
                db.commit()

        if not saved:
            yield _sse({"type": "error", "message": "Game changed during this turn. Reload to continue."})
            return

        completed = perf_counter()
        logger.info("Turn %s completed in %.0f ms (post-narration %.0f ms, %d events)",
                    game_id, (completed - started) * 1000,
                    (completed - narrated) * 1000, len(game_events))

        # Refresh combat_active from the (possibly mutated) game_state.
        final_combat_active = game_state.get("in_combat", False)

        # Emit game_event SSE events after narration.
        for event in game_events:
            yield _sse({"type": "game_event", "event": event.to_dict()})

        yield _sse({
            "type": "done", "combat_active": final_combat_active,
            "action_suggestions": [], "game_events": [e.to_dict() for e in game_events],
            "turn": {
                "id": turn_id, "game_id": game_id, "current_act": current_act,
                "character": {
                    "hp" if key == "current_hp" else key: value
                    for key, value in character_changes.items()
                },
                "game_state": {k: v for k, v in game_state.items() if k not in ("_turn", "combat")},
                "combat": combat_snapshot(game_state),
                "entries": [{k: e[k] for k in ("role", "content", "timestamp")} for e in log[-2:]],
            },
        })

    async def finish_committed_turn():
        try:
            await _finish_turn(game_id, session_factory, turn_id)
        except Exception:
            logger.exception("Deferred turn %s needs recovery", turn_id)

    return StreamingResponse(event_stream(), media_type="text/event-stream",
                             background=BackgroundTask(finish_committed_turn))


@router.post("/{game_id}/resolve-check")
def resolve_check(game_id: int, check: CheckRequest, db: Session = Depends(get_db)):
    """Resolve a player-initiated check (from a check_prompt GameEvent).

    The DM emits a ``check_prompt`` event asking the player to roll; the
    frontend renders a roll button. When the player clicks it, this endpoint
    rolls a real d20 using the character's skill modifier and returns the
    result as a ``dice_roll`` GameEvent.
    """
    save = db.query(GameSave).filter(GameSave.id == game_id).first()
    if not save:
        raise HTTPException(status_code=404, detail="Game not found")

    character = save.character
    modifier = _compute_skill_modifier(character, check.skill)

    event = dm_roll_d20(
        label=f"{check.skill} Check",
        modifier=modifier,
        dc=check.dc,
    )
    payload = event.to_dict()
    d = payload.get("data", {})
    rolls = d.get("rolls") or []
    mod = int(d.get("modifier", 0) or 0)
    total = d.get("total", 0)
    roll_part = f"{rolls[0]} {'+' if mod >= 0 else '-'} {abs(mod)} = {total}" if len(rolls) == 1 else str(total)
    if d.get("dc") is not None:
        outcome = "Success" if d.get("success") else "Failure"
        summary = f"🎲 {event.label}: {roll_part} vs DC {d['dc']} → {outcome}"
    else:
        summary = f"🎲 {event.label}: {roll_part}"
    # Persist into the story timeline without bumping save.updated_at so any
    # concurrent complete_turn optimistic lock still succeeds.
    prev_updated_at = save.updated_at
    save.append_story({
        "role": "system",
        "content": summary,
        "timestamp": utcnow().isoformat(),
    })
    save.updated_at = prev_updated_at
    db.commit()
    return payload


def _save_is_orphaned(save: GameSave) -> bool:
    """Return True if a GameSave references a missing Character or World.

    A GameSave requires both a character and a world (both FKs are NOT NULL),
    but if either parent row was deleted without cascading — e.g. via raw SQL,
    a partial DB reset, or a legacy ``db.delete(character)`` before the
    relationship cascade was added — the FKs become dangling and
    ``save.character`` / ``save.world`` resolve to ``None``. Any endpoint that
    dereferences them (``save.character.name``) would then raise
    ``AttributeError`` and return a 500. Callers should treat orphaned saves as
    unplayable and either skip or explicitly error on them.
    """
    return save.character is None or save.world is None


@router.get("/{game_id}/story")
def story_page(game_id: int, after: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200),
               db: Session = Depends(get_db)):
    """Replay entries after an opaque row cursor, including tool results."""
    save = db.get(GameSave, game_id)
    if not save:
        raise HTTPException(status_code=404, detail="Game not found")
    rows = save.story_query().filter(StoryEntry.id > after).order_by(StoryEntry.id).limit(limit + 1).all()
    return {"entries": [json.loads(row.payload) for row in rows[:limit]],
            "next_cursor": rows[limit - 1].id if len(rows) > limit else None}


@router.get("/{game_id}/state")
def get_game_state(game_id: int, db: Session = Depends(get_db)):
    """Get the current game state including story log."""
    save = db.query(GameSave).filter(GameSave.id == game_id).first()
    if not save:
        raise HTTPException(status_code=404, detail="Game not found")
    if _save_is_orphaned(save):
        # The character/world this save depends on no longer exist. The save is
        # unrecoverable — surface a clear error (410 Gone) instead of crashing
        # with a 500 from a NoneType dereference, and point the caller at the
        # delete endpoint so they can clean it up.
        missing = []
        if save.character is None:
            missing.append("character")
        if save.world is None:
            missing.append("world")
        raise HTTPException(
            status_code=410,
            detail=(
                "This game is corrupted and cannot be loaded — its "
                f"{', '.join(missing)} no longer exist. "
                f"Delete it via DELETE /game/{game_id} to remove it."
            ),
        )

    return {
        "game_id": save.id,
        "name": save.name,
        "character": {
            "id": save.character.id,
            "name": save.character.name,
            "race": save.character.race,
            "char_class": save.character.char_class,
            "level": save.character.level,
            "hp": save.character.current_hp,
            "inventory": save.character.inventory,
            "spells": save.character.spells,
            "armor_class": save.character.armor_class,
            "max_hp": save.character.max_hp,
            "gold": save.character.gold,
            "alignment": save.character.alignment,
            "background": save.character.background,
        },
        "world": {
            "id": save.world.id,
            "name": save.world.name,
        },
        "game_state": json.loads(save.game_state),
        "story_log": json.loads(save.story_log),
        "current_act": save.current_act,
        "xp": save.xp,
    }


@router.delete("/{game_id}")
def delete_game(game_id: int, db: Session = Depends(get_db)):
    """Delete a game (live GameSave) and all of its named save snapshots.

    Deleting the GameSave cascades to its ``SaveSlot`` rows. This also works on
    *orphaned* saves (whose character/world rows are already gone): we delete by
    the save's own identity, so the dangling FKs are irrelevant. This is the
    recovery path for corrupted/orphaned games surfaced by ``list_games`` /
    ``get_game_state``.
    """
    save = db.query(GameSave).filter(GameSave.id == game_id).first()
    if not save:
        raise HTTPException(status_code=404, detail="Game not found")
    db.delete(save)
    db.commit()
    return {"status": "deleted", "id": game_id}


@router.get("/")
def list_games(db: Session = Depends(get_db)):
    """List all saved games.

    Orphaned saves — whose character or world row has been deleted — are
    skipped (with a warning log) so a corrupted save never crashes the
    "continue game" menu. They remain in the DB and can be cleaned up via
    ``DELETE /game/{id}``.
    """
    saves = db.query(GameSave).order_by(GameSave.updated_at.desc()).all()
    playable = []
    for s in saves:
        if _save_is_orphaned(s):
            logger.warning(
                "Skipping orphaned GameSave id=%s (%r) — missing character/world; "
                "delete it via DELETE /game/%s to clean up.",
                s.id, s.name, s.id,
            )
            continue
        playable.append({
            "id": s.id,
            "name": s.name,
            "character_name": s.character.name,
            "world_name": s.world.name,
            "updated_at": s.updated_at.isoformat() if s.updated_at else None,
        })
    return playable
