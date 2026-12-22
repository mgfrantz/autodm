"""Translate a single unambiguous player command to engine actions.

Return None for a planner decision when ownership, availability or a
target cannot be established from the save.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.engine.combat import Encounter
from app.engine.inventory import Inventory, ItemType
from app.engine.spells import Spellbook, can_cast_with_conditions

__all__ = ["route_action"]

# Words that signal a compound / qualified / underspecified command.  A
# command containing any of these is left to the LLM planner.
_COMPLEX_WORDS = frozenset({
    "and", "or", "then", "after", "before", "while", "with", "using",
    "twice", "again", "also", "instead", "try", "attempt", "want", "need",
    "going", "gonna", "should", "could", "would", "if", "when", "all",
    "every", "everyone", "anyone", "something", "someone", "nearest",
    "closest", "first", "second", "random", "please", "then", "next",
    "firstly", "secondly", "just", "only",
})

# Pronouns never identify a unique combatant/item/spell.
_PRONOUNS = frozenset({
    "he", "she", "it", "him", "her", "them", "they", "his", "hers", "its",
    "their", "theirs", "himself", "herself", "themselves",
})

_ARTICLES = frozenset({"a", "an", "the", "my"})


def _norm(value: Any) -> str:
    """Normalise a name/id for comparison: lowercase, ``_``/``-`` -> space."""
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", value.lower().replace("_", " ").replace("-", " ").strip())


def _strip_leading_articles(phrase: str) -> str:
    words = _norm(phrase).split()
    while words and words[0] in _ARTICLES:
        words.pop(0)
    return " ".join(words)


def _is_dead(value: Any) -> bool:
    try:
        return value is not None and int(value) <= 0
    except (TypeError, ValueError):
        return False


def _load_inventory(character: Any) -> Inventory | None:
    """Parse ``character.inventory`` the same tolerant way the API does.

    Returns ``None`` only on malformed JSON / unexpected shape; a missing
    inventory is an empty inventory (every item lookup then fails closed).
    """
    raw = getattr(character, "inventory", None)
    if raw is None:
        return Inventory()
    if isinstance(raw, str):
        try:
            data = json.loads(raw) if raw.strip() else {"slots": []}
        except json.JSONDecodeError:
            return None
    else:
        data = raw
    if isinstance(data, list):
        data = {"slots": data}
    if not isinstance(data, dict):
        return None
    try:
        return Inventory.from_dict(data)
    except Exception:
        return None


def _load_spellbook(character: Any) -> Spellbook | None:
    raw = getattr(character, "spells", None)
    if raw is None:
        return None
    if isinstance(raw, str):
        try:
            data = json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError:
            return None
    else:
        data = raw
    if not isinstance(data, dict):
        return None
    # Mirror app.api.spells._load_spellbook, plus level (slot availability
    # depends on it and from_dict defaults to 1 when absent).
    data = dict(data)
    if not data.get("char_class"):
        data["char_class"] = getattr(character, "char_class", None) or "fighter"
    if data.get("level") is None:
        data["level"] = getattr(character, "level", None) or 1
    try:
        return Spellbook.from_dict(data)
    except Exception:
        return None


def _load_encounter(game_state: Any) -> Encounter | None:
    if not isinstance(game_state, dict) or not game_state.get("in_combat"):
        return None
    combat = game_state.get("combat")
    if not combat:
        return None
    if hasattr(combat, "combatants"):
        return combat  # type: ignore[return-value]
    if not isinstance(combat, dict):
        return None
    try:
        return Encounter.from_dict(combat)
    except Exception:
        return None


def _resolve_item(inventory: Inventory, phrase: str) -> tuple[Any, bool] | None:
    """Resolve an item phrase to ``(InventorySlot, equipped)`` or ``None``.

    Exact normalised name first; otherwise a unique word-boundary suffix
    (``potion`` -> the sole ``Health Potion``).  Ambiguity returns ``None``.
    """
    want = _strip_leading_articles(phrase)
    if not want or any(word in _PRONOUNS for word in want.split()):
        return None
    exact = [s for s in inventory.slots if _norm(s.item.name) == want]
    if len(exact) == 1:
        return exact[0], exact[0].equipped
    if len(exact) > 1:
        return None
    suffix = [
        s for s in inventory.slots
        if _norm(s.item.name).endswith(" " + want) or _norm(s.item.name) == want
    ]
    if len(suffix) == 1:
        return suffix[0], suffix[0].equipped
    return None


def _resolve_target(encounter: Encounter, phrase: str):
    """Prefer names over internal IDs, which may be generic (e.g. goblin)."""
    want = _strip_leading_articles(phrase)
    if not want or any(word in _PRONOUNS for word in want.split()):
        return None
    enemies = encounter.alive_combatants("enemy")
    for matches in (
        [c for c in enemies if _norm(c.name) == want],
        [c for c in enemies if f" {want} " in f" {_norm(c.name)} "],
        [c for c in enemies if _norm(c.id) == want],
    ):
        if matches:
            return matches[0] if len(matches) == 1 else None
    return None


def _player_combatant(encounter: Encounter, character: Any) -> Any | None:
    players = [c for c in encounter.combatants if getattr(c, "side", "") == "player"]
    if not players:
        return None
    name = _norm(getattr(character, "name", ""))
    if name:
        by_name = [c for c in players if _norm(c.name) == name]
        if len(by_name) == 1:
            return by_name[0]
        if len(by_name) > 1:
            return None
    return players[0] if len(players) == 1 else None


def _route_inventory(verb: str, phrase: str, character: Any) -> list[dict] | None:
    inventory = _load_inventory(character)
    if inventory is None:
        return None
    resolved = _resolve_item(inventory, phrase)
    if resolved is None:
        return None
    slot, equipped = resolved
    item = slot.item
    if verb in ("use", "drink", "quaff", "consume"):
        if verb in ("drink", "quaff") and item.item_type != ItemType.POTION:
            return None
        if not item.is_consumable or item.is_depleted or int(item.quantity or 0) <= 0:
            return None
        return [{
            "function": "use_item",
            "label": f"Use {item.name}",
            "args": {"item_id": item.id},
        }]
    # equip / wear / wield
    if verb == "wear" and item.item_type != ItemType.ARMOR:
        return None
    if verb == "wield" and item.item_type != ItemType.WEAPON:
        return None
    if not item.is_equippable or equipped:
        return None
    return [{
        "function": "equip_item",
        "label": f"Equip {item.name}",
        "args": {"item_id": item.id},
    }]


def _route_attack(phrase: str, game_state: Any, character: Any) -> list[dict] | None:
    encounter = _load_encounter(game_state)
    if encounter is None:
        return None
    attacker = _player_combatant(encounter, character)
    if attacker is None or not getattr(attacker, "is_alive", True):
        return None
    if attacker.is_incapacitated or (encounter.started and encounter.current_combatant is not attacker):
        return None
    if not getattr(attacker, "attacks", None):
        return None
    target = _resolve_target(encounter, phrase)
    if target is None:
        return None
    return [{
        "function": "attack",
        "label": f"{attacker.name} attacks {target.name}",
        "args": {
            "attacker_id": attacker.id,
            "target_id": target.id,
            "attack_index": 0,
        },
    }]


def _route_cast(rest: str, game_state: Any, character: Any) -> list[dict] | None:
    # Split on the first target preposition.  No preposition -> bare spell.
    match = re.match(r"^(.*?)\s+(at|on|to)\s+(.+)$", rest, re.IGNORECASE)
    if match:
        spell_phrase, _prep, target_phrase = match.groups()
    else:
        spell_phrase, target_phrase = rest, None
    spell_phrase = _strip_leading_articles(spell_phrase)
    if not spell_phrase:
        return None

    spellbook = _load_spellbook(character)
    if spellbook is None or not spellbook.is_caster:
        return None
    # Exact spell identity from the character's *castable* list only;
    # a registry spell that is not known/prepared is not owned.
    matches = [
        s for s in spellbook.castable_spells()
        if _norm(s.id) == _norm(spell_phrase) or _norm(s.name) == _norm(spell_phrase)
    ]
    if len(matches) != 1:
        return None
    spell = matches[0]
    if not spellbook.can_cast(spell.id):
        return None
    conditions = game_state.get("conditions") if isinstance(game_state, dict) else None
    if isinstance(conditions, list):
        try:
            ok, _reason = can_cast_with_conditions(
                spell.parsed_components, [str(c) for c in conditions]
            )
        except (ValueError, TypeError):
            return None
        if not ok:
            return None

    # Self-target: "on me/myself" or the character's own name.
    if target_phrase is not None and (
        _norm(target_phrase) in ("me", "myself", "self")
        or _norm(_strip_leading_articles(target_phrase)) == _norm(getattr(character, "name", ""))
    ):
        if spell.requires_attack_roll or spell.save_ability or spell.deals_damage:
            return None
        if not (spell.heals or _norm(spell.range) == "self"):
            return None
        return [{
            "function": "cast_spell",
            "label": f"Cast {spell.name} on self",
            "args": {"spell_id": spell.id},
        }]

    if target_phrase is None:
        # Bare cast: only target-free spells.  Healing defaults to self in
        # the resolver; attack/save/damage spells need an explicit target.
        if spell.requires_attack_roll or spell.save_ability or spell.deals_damage:
            return None
        if not (spell.heals or _norm(spell.range) == "self"):
            return None
        return [{
            "function": "cast_spell",
            "label": f"Cast {spell.name}",
            "args": {"spell_id": spell.id},
        }]

    # Explicit enemy target: only single-target damage/save/attack spells.
    if spell.heals or not (spell.requires_attack_roll or spell.save_ability or spell.deals_damage):
        return None
    encounter = _load_encounter(game_state)
    if encounter is None:
        return None
    target = _resolve_target(encounter, target_phrase)
    if target is None:
        return None
    return [{
        "function": "cast_spell",
        "label": f"Cast {spell.name} at {target.name}",
        "args": {"spell_id": spell.id, "target_id": target.id},
    }]


def route_action(
    text: str,
    game_state: dict | None,
    character: Any | None,
) -> list[dict] | None:
    """Route one exact player command to ``game_action`` dicts, or ``None``.

    See module docstring for the supported grammar and fail-closed policy.
    ``None`` means "not an exact, unambiguous, available command" — the
    caller should use the LLM planner/narration path instead.
    """
    if not isinstance(text, str) or character is None:
        return None
    if _is_dead(getattr(character, "current_hp", None)):
        return None

    stripped = text.strip().rstrip(".!?").strip()
    if not stripped or len(stripped) > 200:
        return None
    # Any remaining punctuation / digits make the command non-exact.
    if any(ch in stripped for ch in ",;()\"'") or any(ch.isdigit() for ch in stripped):
        return None
    words = stripped.lower().split()
    if not words or any(word in _COMPLEX_WORDS for word in words):
        return None

    if words[0] == "i" and len(words) > 1:
        stripped = stripped[1:].lstrip()
        words = words[1:]
    verb = words[0]
    rest = stripped[len(words[0]):].strip()
    if not rest:
        return None

    if verb in ("use", "drink", "quaff", "consume", "equip", "wear", "wield"):
        return _route_inventory(verb, rest, character)
    if verb == "attack":
        return _route_attack(rest, game_state, character)
    if verb == "cast":
        return _route_cast(rest, game_state, character)
    return None
