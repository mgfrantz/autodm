"""Check the active combatant's resources before executing a proposed tool."""
from app.engine.combat import Encounter
from app.engine.spells import get_spell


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
                cost = {"1 action": "action", "1 bonus action": "bonus", "1 reaction": "reaction"}.get(
                    spell.casting_time.lower()
                )
                if not cost:
                    raise ValueError("Spell cannot be cast in one turn")
    if cost in actor.spent_actions:
        raise ValueError(f"Already spent {cost}")
    return cost
