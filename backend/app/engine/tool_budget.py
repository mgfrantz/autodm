"""Check the active combatant's resources before executing a proposed tool."""
from app.engine.combat import Combatant, Encounter
from app.engine.equipment import get_weapon_profile
from app.engine.spells import get_spell


def attacks_per_action(char_class: str | None, level: int = 1) -> int:
    """Return how many weapon attacks the Attack action grants (5e Extra Attack)."""
    cls = (char_class or "").lower()
    lvl = level or 1
    if cls == "fighter":
        if lvl >= 20:
            return 4
        if lvl >= 11:
            return 3
        if lvl >= 5:
            return 2
        return 1
    if cls in ("paladin", "ranger", "barbarian", "monk") and lvl >= 5:
        return 2
    return 1


def spell_action_cost(casting_time: str) -> str | None:
    """Map a spell's casting time string to its turn-economy bucket."""
    return {
        "1 action": "action",
        "1 bonus action": "bonus",
        "1 reaction": "reaction",
    }.get((casting_time or "").lower())


def has_light_melee_weapon(actor: Combatant) -> bool:
    """True when the combatant carries at least one light melee weapon."""
    return any(
        not atk.ranged and get_weapon_profile(atk.name).light
        for atk in actor.attacks
    )


def check_attack_budget(actor: Combatant, max_attacks: int = 1) -> None:
    """Validate that *actor* can make a weapon attack (or Extra Attack)."""
    if "action" in actor.spent_actions:
        used = actor.spent_actions.count("attack")
        if not (0 < used < max(1, max_attacks)):
            raise ValueError("You have already used your action this turn.")


def spend_attack(actor: Combatant) -> None:
    """Record a weapon attack against *actor*'s turn economy."""
    actor.spent_actions.append("attack")
    if "action" not in actor.spent_actions:
        actor.spent_actions.append("action")


def check_combat_action_budget(
    actor: Combatant,
    action_key: str,
    *,
    max_attacks: int = 1,
) -> str:
    """Validate a PHB combat action against *actor*'s turn economy.

    Returns the resource token to pass to :func:`debit_combat_action` once
    the action completes.
    """
    from app.engine.combat_actions import ACTIONS

    meta = ACTIONS.get(action_key)
    if meta is None:
        raise ValueError(f"Unknown combat action: {action_key!r}")
    cost = meta["cost"]
    if cost == "one attack":
        check_attack_budget(actor, max_attacks)
        return "attack"
    if cost == "one action":
        if "action" in actor.spent_actions:
            raise ValueError("You have already used your action this turn.")
        return "action"
    if cost == "bonus action":
        if "bonus" in actor.spent_actions:
            raise ValueError("You have already used your bonus action this turn.")
        if action_key == "off-hand-attack":
            if "attack" not in actor.spent_actions:
                raise ValueError(
                    "Off-hand attack requires taking the Attack action first this turn."
                )
            if not has_light_melee_weapon(actor):
                raise ValueError(
                    "Off-hand attack requires wielding a light melee weapon."
                )
        return "bonus"
    if cost == "reaction":
        if "reaction" in actor.spent_actions:
            raise ValueError("You have already used your reaction this turn.")
        return "reaction"
    raise ValueError(f"Unsupported action cost: {cost!r}")


def debit_combat_action(actor: Combatant, token: str) -> None:
    """Debit a previously validated combat action token from *actor*."""
    if token == "attack":
        spend_attack(actor)
    elif token not in actor.spent_actions:
        actor.spent_actions.append(token)


def action_cost(encounter: Encounter | None, function: str, args: dict) -> str | None:
    """Return the resource to debit on success, or raise for an illegal move."""
    if not encounter or not encounter.started:
        return None
    if function == "roll_initiative":
        raise ValueError("Initiative has already been rolled")
    if function not in ("attack", "cast_spell", "cast_spell_aoe", "use_item"):
        return None
    actor = encounter.current_combatant
    if not actor or not actor.is_alive or actor.is_incapacitated:
        raise ValueError("No active combatant can act")
    cost = "action"
    if function == "attack":
        if actor.id != args["attacker_id"]:
            raise ValueError("Attacker is out of turn")
        target = next((c for c in encounter.combatants if c.id == args["target_id"]), None)
        if not target or target is actor or not target.is_alive:
            raise ValueError("Invalid attack target")
    else:
        if actor.side != "player":
            raise ValueError("It is not the player's turn")
        if function.startswith("cast_spell"):
            spell = get_spell(args["spell_id"])
            if spell:
                cost = spell_action_cost(spell.casting_time)
                if not cost:
                    raise ValueError("Spell cannot be cast in one turn")
    if cost in actor.spent_actions:
        raise ValueError(f"Already spent {cost}")
    return cost
