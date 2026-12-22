"""Centralized typed registry for DM ``game_actions``.

Single source of truth for the payloads ``_resolve_game_actions`` in
``app.api.game`` consumes. Each function maps to a Pydantic args model;
the 14 action envelopes form a discriminated union on ``function``.

``validate_actions`` is the only entry point callers need: it parses each
raw dict against the union, drops anything malformed or out of bounds,
fills resolver defaults, and deduplicates identical actions. It never
raises, never mutates its input, and does no state checks (spell known,
combatant/item id exists, slot available, ... stay in ``game.py``).
Vocabularies are imported from the engines that own them (skills,
conditions, damage types, inventory enums) so they cannot drift.

Planner tool descriptions are generated from these models
(``describe_actions`` / ``action_json_schemas``) instead of being
hand-written in the DSPy signature.
"""
from __future__ import annotations
import json
import logging
import re
from typing import Annotated, Any, Literal, Union, get_args

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)

from app.engine.conditions import CONDITIONS
from app.engine.damage_types import DAMAGE_TYPES
from app.engine.inventory import ArmorType, ItemType, Rarity
from app.engine.skills import SKILL_ABILITIES

logger = logging.getLogger(__name__)

MAX_ACTIONS = 20
_MAX_ID_LEN = 128
_MAX_TEXT_LEN = 1000
_DAMAGE_DICE_RE = re.compile(r"^(?P<count>\d*)d(?P<sides>\d+)(?:[+-]\d+)?$", re.IGNORECASE)
_DAMAGE_TYPES = frozenset(DAMAGE_TYPES)
_CONDITIONS = frozenset(CONDITIONS)
_SKILLS = frozenset(SKILL_ABILITIES)


# --------------------------------------------------------------------------- #
# Shared field validators
# --------------------------------------------------------------------------- #
def _clean_id(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("id must be a non-empty string")
    return value.strip()


def _clean_text(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("value must be a non-empty string")
    return value.strip()


def _normalize_token(value: str) -> str:
    return value.strip().lower().replace(" ", "_").replace("-", "_")


def _skill(value: str) -> str:
    # Preserves the caller's casing (resolvers lowercase); only validity is checked.
    if _normalize_token(value) not in _SKILLS:
        raise ValueError(f"unknown skill: {value!r}")
    return value.strip()


def _condition(value: str) -> str:
    normalized = _normalize_token(value)
    if normalized not in _CONDITIONS:
        raise ValueError(f"unknown condition: {value!r}")
    return normalized


def _damage_type(value: str) -> str:
    normalized = _normalize_token(value)
    if normalized not in _DAMAGE_TYPES:
        raise ValueError(f"unknown damage_type: {value!r}")
    return normalized


def _enum_token(value: Any, enum_cls: type, *, allow_empty: bool = False) -> Any:
    if value is None or (allow_empty and isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, str):
        raise ValueError(f"must be a string, got {type(value).__name__}")
    try:
        return enum_cls(_normalize_token(value))
    except ValueError:
        raise ValueError(f"unknown {enum_cls.__name__}: {value!r}") from None


class _Args(BaseModel):
    """Base for per-function args: strict types, unknown keys rejected."""

    model_config = ConfigDict(strict=True, populate_by_name=True, extra="forbid")


# --------------------------------------------------------------------------- #
# Args models — one per resolver branch, mirroring _resolve_game_actions
# --------------------------------------------------------------------------- #
class RollDiceArgs(_Args):
    """Arbitrary dice roll; sides=20 is a d20 check (count must be 1)."""

    sides: int = Field(default=20, ge=2, le=100, description="Die sides (20 = d20 check).")
    count: int = Field(default=1, ge=1, le=20, description="Number of dice (ignored/1 for d20).")
    modifier: int = Field(default=0, ge=-30, le=30, description="Flat modifier.")
    dc: int | None = Field(default=None, ge=1, le=30, description="Difficulty class, if a check.")
    advantage: bool = Field(default=False, description="Roll two d20, take higher.")
    disadvantage: bool = Field(default=False, description="Roll two d20, take lower.")

    @model_validator(mode="after")
    def _d20_single_die(self):
        if self.sides == 20 and self.count != 1:
            raise ValueError("d20 rolls take count=1")
        return self


class RequestCheckArgs(_Args):
    """Ask the player to roll a skill check (no roll by the backend)."""

    skill: str = Field(description="Skill from the 18 PHB skills, e.g. Perception.")
    dc: int | None = Field(default=None, ge=1, le=30, description="Difficulty class.")
    reason: str = Field(default="", max_length=_MAX_TEXT_LEN, description="Why the check is called for.")

    @field_validator("skill")
    @classmethod
    def _check_skill(cls, value: str) -> str:
        return _skill(value)


class AttackArgs(_Args):
    """Weapon/spell attack between encounter combatants."""

    attacker_id: str = Field(max_length=_MAX_ID_LEN, description="Attacker combatant id.")
    target_id: str = Field(max_length=_MAX_ID_LEN, description="Target combatant id.")
    attack_index: int = Field(default=0, ge=0, le=10, description="Index into attacker's attacks.")
    advantage: bool = Field(default=False, description="Roll two d20, take higher.")
    disadvantage: bool = Field(default=False, description="Roll two d20, take lower.")

    @field_validator("attacker_id", "target_id")
    @classmethod
    def _clean(cls, value: str) -> str:
        return _clean_id(value)

    @model_validator(mode="after")
    def _distinct_parties(self):
        if self.attacker_id == self.target_id:
            raise ValueError("attacker_id and target_id must differ")
        return self


class DamageArgs(_Args):
    """Direct damage to a combatant, or to 'player'."""

    target_id: str = Field(max_length=_MAX_ID_LEN, description="Combatant id, or 'player'.")
    amount: int = Field(ge=0, le=9999, description="Damage amount (never negative).")
    damage_type: str = Field(default="slashing", description="One of the 13 PHB damage types.")

    @field_validator("target_id")
    @classmethod
    def _clean(cls, value: str) -> str:
        return _clean_id(value)

    @field_validator("damage_type")
    @classmethod
    def _check_damage_type(cls, value: str) -> str:
        return _damage_type(value)


class RollInitiativeArgs(_Args):
    """Roll initiative for the active encounter. No args."""


class CastSpellArgs(_Args):
    """Single-target spell cast (cantrip or leveled)."""

    spell_id: str = Field(max_length=_MAX_ID_LEN, description="Spell id from AVAILABLE_SPELLS.")
    target_id: str | None = Field(default=None, max_length=_MAX_ID_LEN, description="Target combatant id, or null for self/utility.")
    slot_level: int | None = Field(default=None, ge=1, le=9, description="Slot level for upcasting, or null for auto/lowest.")

    @field_validator("spell_id")
    @classmethod
    def _clean(cls, value: str) -> str:
        return _clean_id(value)

    @field_validator("target_id")
    @classmethod
    def _clean_target(cls, value: str | None) -> str | None:
        return None if value is None else _clean_id(value)


class CastSpellAoEArgs(_Args):
    """One AoE cast against multiple targets (ONE slot, one damage roll)."""

    spell_id: str = Field(max_length=_MAX_ID_LEN, description="Spell id from AVAILABLE_SPELLS.")
    target_ids: list[str] = Field(min_length=1, max_length=20, description="Combatant ids and/or 'player'.")
    slot_level: int | None = Field(default=None, ge=1, le=9, description="Slot level for upcasting, or null for auto/lowest.")

    @field_validator("spell_id")
    @classmethod
    def _clean(cls, value: str) -> str:
        return _clean_id(value)

    @field_validator("target_ids")
    @classmethod
    def _clean_targets(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for tid in value:
            tid = _clean_id(tid)
            if tid not in cleaned:  # dedup, keep first occurrence
                cleaned.append(tid)
        if not cleaned:
            raise ValueError("target_ids must not be empty")
        return cleaned


class GiveItemArgs(_Args):
    """Create and grant a new item."""

    item_name: str = Field(
        validation_alias=AliasChoices("item_name", "name"),
        serialization_alias="item_name",
        max_length=200,
        description="Display name of the item.",
    )
    item_type: ItemType = Field(default=ItemType.MISC, description="weapon, armor, potion, scroll, misc, quest.")
    quantity: int = Field(default=1, ge=1, le=99, description="How many to grant.")
    rarity: Rarity = Field(default=Rarity.COMMON, description="common, uncommon, rare, very_rare, legendary.")
    value: int = Field(default=0, ge=0, le=1_000_000, description="Value in gold pieces.")
    description: str = Field(default="", max_length=2000, description="Flavour/effect text.")
    damage_dice: str = Field(default="", max_length=20, description="Weapon dice, e.g. '1d8'.")
    damage_type: str = Field(default="", max_length=32, description="Weapon damage type, if any.")
    attack_bonus: int = Field(default=0, ge=-10, le=10, description="Magic/quality attack bonus.")
    armor_type: ArmorType | None = Field(default=None, description="light, medium, heavy, or shield.")
    armor_bonus: int = Field(default=0, ge=-10, le=10, description="AC bonus (shields/magic armor).")
    dex_limit: int | None = Field(default=None, ge=0, le=20, description="Max Dex bonus for medium/heavy armor.")
    uses: int = Field(default=1, ge=1, le=99, description="Charges for consumables.")
    weight: float | None = Field(default=None, gt=0, le=1000, strict=False, description="Weight, if known.")
    source: str = Field(default="", max_length=200, description="Provenance label, e.g. 'Goblin loot'.")

    @field_validator("item_name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        return _clean_text(value)

    @field_validator("item_type", mode="before")
    @classmethod
    def _norm_item_type(cls, value: ItemType) -> ItemType:
        return _enum_token(value, ItemType)

    @field_validator("rarity", mode="before")
    @classmethod
    def _norm_rarity(cls, value: Rarity) -> Rarity:
        return _enum_token(value, Rarity)

    @field_validator("armor_type", mode="before")
    @classmethod
    def _norm_armor_type(cls, value: ArmorType | None) -> ArmorType | None:
        return _enum_token(value, ArmorType, allow_empty=True)

    @field_validator("damage_dice")
    @classmethod
    def _check_damage_dice(cls, value: str) -> str:
        if not value:
            return value
        match = _DAMAGE_DICE_RE.match(value.strip())
        if not match:
            raise ValueError(f"invalid damage_dice: {value!r}")
        count = int(match.group("count") or 1)
        if not 1 <= count <= 20 or not 2 <= int(match.group("sides")) <= 100:
            raise ValueError(f"damage_dice out of bounds: {value!r}")
        return value.strip().lower()

    @field_validator("damage_type")
    @classmethod
    def _check_damage_type(cls, value: str) -> str:
        return _damage_type(value) if value.strip() else value


class RemoveItemArgs(_Args):
    """Remove an existing item from inventory."""

    item_id: str = Field(max_length=_MAX_ID_LEN, description="Item id from INVENTORY_ROSTER.")
    quantity: int = Field(default=1, ge=1, le=99, description="How many to remove.")

    @field_validator("item_id")
    @classmethod
    def _clean(cls, value: str) -> str:
        return _clean_id(value)


class EquipItemArgs(_Args):
    """Equip an existing inventory item."""

    item_id: str = Field(max_length=_MAX_ID_LEN, description="Item id from INVENTORY_ROSTER.")

    @field_validator("item_id")
    @classmethod
    def _clean(cls, value: str) -> str:
        return _clean_id(value)


class UseItemArgs(_Args):
    """Use a consumable inventory item."""

    item_id: str = Field(max_length=_MAX_ID_LEN, description="Item id from INVENTORY_ROSTER.")

    @field_validator("item_id")
    @classmethod
    def _clean(cls, value: str) -> str:
        return _clean_id(value)


class ApplyConditionArgs(_Args):
    """Apply one of the 14 core conditions."""

    condition: str = Field(description="One of the 14 core DnD 5e conditions.")
    target: str = Field(
        default="player",
        validation_alias=AliasChoices("target", "target_id"),
        serialization_alias="target",
        max_length=_MAX_ID_LEN,
        description="'player' or a combatant id.",
    )
    duration: int | None = Field(default=None, ge=1, le=100, description="Rounds; null = permanent.")

    @field_validator("condition")
    @classmethod
    def _check_condition(cls, value: str) -> str:
        return _condition(value)

    @field_validator("target")
    @classmethod
    def _clean(cls, value: str) -> str:
        return _clean_id(value)


class RemoveConditionArgs(_Args):
    """Remove one of the 14 core conditions."""

    condition: str = Field(description="One of the 14 core DnD 5e conditions.")
    target: str = Field(
        default="player",
        validation_alias=AliasChoices("target", "target_id"),
        serialization_alias="target",
        max_length=_MAX_ID_LEN,
        description="'player' or a combatant id.",
    )

    @field_validator("condition")
    @classmethod
    def _check_condition(cls, value: str) -> str:
        return _condition(value)

    @field_validator("target")
    @classmethod
    def _clean(cls, value: str) -> str:
        return _clean_id(value)


class EndConcentrationArgs(_Args):
    """Voluntarily end the player's concentration."""

    reason: str = Field(default="Concentration ended", max_length=500, description="Why concentration ends.")


# --------------------------------------------------------------------------- #
# Action envelopes — discriminated union on ``function``
# --------------------------------------------------------------------------- #
class _BaseAction(BaseModel):
    model_config = ConfigDict(strict=True, populate_by_name=True, extra="ignore")

    function: str
    label: str = Field(max_length=200, description="Short human-readable label.")

    @field_validator("label")
    @classmethod
    def _clean_label(cls, value: str) -> str:
        return _clean_text(value)


class RollDiceAction(_BaseAction):
    function: Literal["roll_dice"]
    args: RollDiceArgs = Field(default_factory=RollDiceArgs)


class RequestCheckAction(_BaseAction):
    function: Literal["request_check"]
    args: RequestCheckArgs


class AttackAction(_BaseAction):
    function: Literal["attack"]
    args: AttackArgs


class DamageAction(_BaseAction):
    function: Literal["damage"]
    args: DamageArgs


class RollInitiativeAction(_BaseAction):
    function: Literal["roll_initiative"]
    args: RollInitiativeArgs = Field(default_factory=RollInitiativeArgs)


class CastSpellAction(_BaseAction):
    function: Literal["cast_spell"]
    args: CastSpellArgs


class CastSpellAoEAction(_BaseAction):
    function: Literal["cast_spell_aoe"]
    args: CastSpellAoEArgs


class GiveItemAction(_BaseAction):
    function: Literal["give_item"]
    args: GiveItemArgs


class RemoveItemAction(_BaseAction):
    function: Literal["remove_item"]
    args: RemoveItemArgs


class EquipItemAction(_BaseAction):
    function: Literal["equip_item"]
    args: EquipItemArgs


class UseItemAction(_BaseAction):
    function: Literal["use_item"]
    args: UseItemArgs


class ApplyConditionAction(_BaseAction):
    function: Literal["apply_condition"]
    args: ApplyConditionArgs


class RemoveConditionAction(_BaseAction):
    function: Literal["remove_condition"]
    args: RemoveConditionArgs


class EndConcentrationAction(_BaseAction):
    function: Literal["end_concentration"]
    args: EndConcentrationArgs = Field(default_factory=EndConcentrationArgs)


GameAction = Annotated[
    Union[
        RollDiceAction,
        RequestCheckAction,
        AttackAction,
        DamageAction,
        RollInitiativeAction,
        CastSpellAction,
        CastSpellAoEAction,
        GiveItemAction,
        RemoveItemAction,
        EquipItemAction,
        UseItemAction,
        ApplyConditionAction,
        RemoveConditionAction,
        EndConcentrationAction,
    ],
    Field(discriminator="function"),
]

_ACTION_ADAPTER: TypeAdapter = TypeAdapter(GameAction)

# Derive the planner catalog from the same tagged union used at runtime.
ACTION_MODELS = {
    get_args(model.model_fields["function"].annotation)[0]: model.model_fields["args"].annotation
    for model in get_args(get_args(GameAction)[0])
}
ACTION_FUNCTIONS = tuple(ACTION_MODELS)


def get_action_args_model(function: str) -> type[BaseModel] | None:
    """Return the args model for *function*, or None if unknown."""
    return ACTION_MODELS.get(function)


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
def validate_actions(actions: list[dict], *, rejected: list[dict] | None = None) -> list[dict]:
    """Validate raw ``game_actions``; return only safe, deduplicated dicts.

    Drops (never raises on): non-list input, non-dicts, unknown/missing
    ``function``, missing/non-dict ``args``, blank/non-string ``label``,
    unknown args keys, bad types, and out-of-bounds values. Fills the
    resolver's defaults for omitted optional args, normalizes enum-like
    values (item/rarity/armor, condition, damage_type), collapses
    duplicate ``target_ids`` in AoE casts, and drops duplicate actions
    (same function + args, label ignored) keeping the first occurrence.
    Caps the result at ``MAX_ACTIONS``. Input is never mutated.
    """
    if not isinstance(actions, list):
        return []
    validated: list[dict] = []
    seen: set[str] = set()
    for raw in actions:
        if not isinstance(raw, dict):
            continue
        candidate = dict(raw)
        if candidate.get("args") is None:
            candidate["args"] = {}
        if candidate.get("label") is None:
            candidate["label"] = "Unknown"
        try:
            action = _ACTION_ADAPTER.validate_python(candidate)
        except ValidationError as exc:
            if rejected is not None and len(rejected) < MAX_ACTIONS:
                rejected.append(raw)
            logger.warning("Rejected %s (%d validation errors)", raw.get("function"), exc.error_count())
            continue
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Dropping game_action %r: %s", raw, exc)
            continue
        dumped = action.model_dump(by_alias=True, mode="json")
        key = json.dumps(
            {"function": dumped["function"], "args": dumped["args"]},
            sort_keys=True,
        )
        if key in seen:
            continue
        seen.add(key)
        validated.append(dumped)
        if len(validated) >= MAX_ACTIONS:
            break
    return validated


# --------------------------------------------------------------------------- #
def describe_actions() -> str:
    """Compact parameter lists for the planner, derived from Pydantic."""
    lines = ["Required arguments are listed first. Optional arguments end in ?."]
    for function, model in ACTION_MODELS.items():
        fields = model.model_fields
        names = sorted(fields, key=lambda name: not fields[name].is_required())
        args = ", ".join(name + ("" if fields[name].is_required() else "?") for name in names)
        lines.append(f"- {function}({args}): {model.__doc__ or ''}")
    return "\n".join(lines)


def action_json_schemas() -> dict[str, dict]:
    return {name: model.model_json_schema() for name, model in ACTION_MODELS.items()}
