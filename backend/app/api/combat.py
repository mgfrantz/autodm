"""
Combat API — exposes the combat engine via REST endpoints.

Manages combat encounters, turn order, attacks, and combat state persistence.
"""
import json
from app.utils.time_utils import utcnow

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.models.database import get_db
from app.models.models import GameSave, Character
from app.engine.combat import Encounter, Combatant, Attack, AttackResult
from app.engine import battlemap as battlemap_mod
from app.engine import conditions as conditions_mod
from app.engine import environment as environment_mod
from app.engine.dice import ability_modifier, proficiency_bonus, roll_d20
from app.engine.leveling import apply_xp
from app.engine.skills import calculate_skill_modifier
from app.engine.spells import Spellbook, get_spell
from app.engine.tool_budget import (
    attacks_per_action,
    check_attack_budget,
    spend_attack,
    spell_action_cost,
)

router = APIRouter()


def _environment_from_state(game_state: dict) -> environment_mod.Environment | None:
    """Load the scene environment from ``game_state`` if one is recorded.

    Returns ``None`` when no environment is stored, which leaves the encounter's
    environment untouched (no modifiers applied) — fully backward compatible.
    """
    raw = game_state.get("environment")
    if not raw:
        return None
    try:
        return environment_mod.Environment.from_dict(raw)
    except Exception:
        return None


class StartCombatRequest(BaseModel):
    """Request to start a combat encounter."""
    enemies: list[dict]  # Each enemy has name, max_hp, armor_class, attacks, etc.


class AttackRequest(BaseModel):
    """Request to make an attack."""
    attacker_id: str  # Combatant ID (player or enemy)
    target_id: str    # Combatant ID to attack
    attack_name: str  # Name of the attack to use
    advantage: bool = False
    disadvantage: bool = False
    enforce_range: bool = False


class MoveRequest(BaseModel):
    """Request to move a combatant on the tactical battlemap."""
    combatant_id: str
    to_x: int
    to_y: int


class ConditionRequest(BaseModel):
    """Request to apply or remove a condition on a combatant."""
    condition: str
    duration: int | None = None


class CombatCastSpellRequest(BaseModel):
    """Request to cast a spell during active combat."""
    spell_id: str
    slot_level: int | None = None
    target_id: str | None = None
    duration: int | None = None  # rounds; None = permanent until removed


@router.post("/{game_id}/combat/start")
def start_combat(game_id: int, request: StartCombatRequest, db: Session = Depends(get_db)):
    """Start a new combat encounter for the given game."""
    save = db.query(GameSave).filter(GameSave.id == game_id).first()
    if not save:
        raise HTTPException(status_code=404, detail="Game not found")

    character = save.character
    game_state = json.loads(save.game_state)

    # Check if already in combat
    if game_state.get("in_combat", False):
        raise HTTPException(status_code=400, detail="Already in combat")

    # Build the encounter
    encounter = Encounter()

    # Derive the player's attacks and Armor Class from their equipped gear.
    # Falls back to class-based stats for characters with no equipment.
    player_attacks, player_ac = _build_player_combat_stats(character)

    # Add the player character
    player_combatant = Combatant(
        id="player",
        name=character.name,
        side="player",
        max_hp=character.max_hp,
        current_hp=character.current_hp,
        armor_class=player_ac,
        initiative_bonus=(character.dexterity - 10) // 2,  # Dex mod
        speed=character.speed,
        # Ability scores + skill bonuses power grapple/shove contests.
        strength=character.strength,
        dexterity=character.dexterity,
        athletics_bonus=_skill_bonus_for_character(character, "athletics"),
        acrobatics_bonus=_skill_bonus_for_character(character, "acrobatics"),
        # Attacks derived from the equipped weapon (equipment-driven combat),
        # or a class-based fallback when no weapon is equipped.
        attacks=player_attacks,
        # Carry the character's current exhaustion level into the encounter so
        # its combat effects (speed/attack/max-HP/death) apply from round 1.
        exhaustion=int(game_state.get("exhaustion", 0) or 0),
    )
    encounter.add_combatant(player_combatant)

    # Add enemies
    for i, enemy_data in enumerate(request.enemies, start=1):
        enemy_attacks = [Attack(**a) for a in enemy_data.get("attacks", [])]
        enemy = Combatant(
            id=f"enemy_{i}",
            name=enemy_data["name"],
            side="enemy",
            max_hp=enemy_data["max_hp"],
            armor_class=enemy_data["armor_class"],
            initiative_bonus=enemy_data.get("initiative_bonus", 0),
            speed=enemy_data.get("speed", 30),
            attacks=enemy_attacks,
            current_hp=enemy_data.get("current_hp", enemy_data["max_hp"]),
            size=enemy_data.get("size", "medium"),
            strength=enemy_data.get("strength", 10),
            dexterity=enemy_data.get("dexterity", 10),
            athletics_bonus=enemy_data.get("athletics_bonus"),
            acrobatics_bonus=enemy_data.get("acrobatics_bonus"),
            cr=enemy_data.get("cr", 0.0),
            damage_modifiers=enemy_data.get("damage_modifiers", []),
            # Legendary Actions / Lair Actions (Monster Manual p. 11). Optional and
            # default to off so non-legendary foes are unaffected.
            is_legendary=bool(enemy_data.get("is_legendary", False)),
            legendary_actions=list(enemy_data.get("legendary_actions", [])),
            legendary_budget_max=int(enemy_data.get("legendary_budget_max", 0) or 0),
            legendary_budget_used=0,
        )
        encounter.add_combatant(enemy)

    # Roll initiative and start
    turn_order = encounter.start()

    # Attach the current scene environment so combat respects weather/light.
    encounter.set_environment(_environment_from_state(game_state))

    # Generate a deterministic themed 5-ft tactical battlemap and place tokens.
    encounter.battlemap = battlemap_mod.generate_battlemap(
        game_state.get("location", "Battleground"),
        encounter.environment,
        encounter.combatants,
    )

    # Carry over any lair actions declared on the first enemy (a boss fighting
    # in its lair). Lair actions fire on initiative 20 each round.
    first_enemy = request.enemies[0] if request.enemies else {}
    if first_enemy.get("lair_actions"):
        encounter.lair_actions = list(first_enemy["lair_actions"])

    # Update game state
    game_state["in_combat"] = True
    game_state["combat"] = encounter.to_dict()

    save.game_state = json.dumps(game_state)
    save.updated_at = utcnow()
    db.commit()

    return {
        "message": "Combat started",
        "turn_order": turn_order,
        "current_turn": encounter.current_combatant.name if encounter.current_combatant else None,
        "round": encounter.round_number,
        "encounter": encounter.to_dict(),
    }


@router.get("/{game_id}/combat/state")
def get_combat_state(game_id: int, db: Session = Depends(get_db)):
    """Get the current combat state for the game."""
    save = db.query(GameSave).filter(GameSave.id == game_id).first()
    if not save:
        raise HTTPException(status_code=404, detail="Game not found")

    game_state = json.loads(save.game_state)

    return combat_snapshot(game_state)


def combat_snapshot(game_state: dict) -> dict:
    """Shared representation for the combat endpoint and streamed turns."""
    if not game_state.get("in_combat", False):
        return {"in_combat": False}

    encounter_data = game_state.get("combat", {})
    encounter = Encounter.from_dict(encounter_data)

    return {
        "in_combat": True,
        "is_active": encounter.is_active,
        "winner": encounter.winner,
        "round": encounter.round_number,
        "current_turn": encounter.current_combatant.name if encounter.current_combatant else None,
        "current_turn_id": encounter.current_combatant.id if encounter.current_combatant else None,
        "encounter": encounter.to_dict(),
    }


@router.post("/{game_id}/combat/next-turn")
def next_turn(game_id: int, db: Session = Depends(get_db)):
    """Advance to the next combatant's turn."""
    save = db.query(GameSave).filter(GameSave.id == game_id).first()
    if not save:
        raise HTTPException(status_code=404, detail="Game not found")

    game_state = json.loads(save.game_state)

    if not game_state.get("in_combat", False):
        raise HTTPException(status_code=400, detail="Not in combat")

    encounter = Encounter.from_dict(game_state.get("combat", {}))
    next_combatant = encounter.next_turn()

    # Save updated encounter
    game_state["combat"] = encounter.to_dict()

    # Update character HP if player changed
    player_combatant = next(c for c in encounter.combatants if c.id == "player")
    save.character.current_hp = player_combatant.current_hp

    save.game_state = json.dumps(game_state)
    save.updated_at = utcnow()
    db.commit()

    # Check if combat ended
    if not encounter.is_active:
        game_state["in_combat"] = False
        save.game_state = json.dumps(game_state)
        db.commit()

        return {
            "message": "Combat ended",
            "winner": encounter.winner,
            "combat_over": True,
        }

    return {
        "message": f"Next turn: {next_combatant.name}" if next_combatant else "No more combatants",
        "current_turn": next_combatant.name if next_combatant else None,
        "current_turn_id": next_combatant.id if next_combatant else None,
        "round": encounter.round_number,
        "encounter": encounter.to_dict(),
    }


@router.post("/{game_id}/combat/attack")
def make_attack(game_id: int, request: AttackRequest, db: Session = Depends(get_db)):
    """Make an attack from one combatant to another."""
    save = db.query(GameSave).filter(GameSave.id == game_id).first()
    if not save:
        raise HTTPException(status_code=404, detail="Game not found")

    game_state = json.loads(save.game_state)

    if not game_state.get("in_combat", False):
        raise HTTPException(status_code=400, detail="Not in combat")

    encounter = Encounter.from_dict(game_state.get("combat", {}))
    # Refresh the scene environment so DM weather/light changes apply this turn.
    encounter.set_environment(_environment_from_state(game_state))

    # Find combatants
    attacker = next((c for c in encounter.combatants if c.id == request.attacker_id), None)
    target = next((c for c in encounter.combatants if c.id == request.target_id), None)

    if not attacker:
        raise HTTPException(status_code=404, detail=f"Attacker {request.attacker_id} not found")
    if not target:
        raise HTTPException(status_code=404, detail=f"Target {request.target_id} not found")

    # Find the attack
    attack = next((a for a in attacker.attacks if a.name == request.attack_name), None)
    if not attack:
        raise HTTPException(status_code=400, detail=f"Attack '{request.attack_name}' not found")

    # Enforce per-turn action economy (respecting 5e Extra Attack for players).
    max_attacks = (
        attacks_per_action(save.character.char_class, save.character.level)
        if attacker.id == "player"
        else 1
    )
    try:
        check_attack_budget(attacker, max_attacks)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    # Resolve the attack (enforce range + half cover when requested by the map UI)
    try:
        result = encounter.resolve_attack(
            attacker=attacker,
            target=target,
            attack=attack,
            advantage=request.advantage,
            disadvantage=request.disadvantage,
            enforce_range=request.enforce_range,
            apply_cover=request.enforce_range,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    # Debit the attack only after range/target checks succeeded.
    spend_attack(attacker)

    # Save updated encounter
    game_state["combat"] = encounter.to_dict()

    # Update character HP if player was damaged
    loot_drop = None
    if target.id == "player":
        save.character.current_hp = target.current_hp
    elif attacker.id == "player" and not target.is_alive:
        loot_drop = _handle_enemy_killed(save, game_state, attacker, target)

    save.game_state = json.dumps(game_state)
    save.updated_at = utcnow()
    db.commit()

    response = {
        "result": {
            "attacker": attacker.name,
            "target": target.name,
            "attack": request.attack_name,
            "hit": result.hit,
            "critical": result.critical,
            "critical_miss": result.critical_miss,
            "damage": result.damage,
            "target_remaining_hp": result.target_remaining_hp,
            "description": result.description,
        },
        "encounter": encounter.to_dict(),
        "combat_active": encounter.is_active,
        "winner": encounter.winner if not encounter.is_active else None,
    }
    # Surface any loot dropped by the kill so the UI can celebrate it.
    if loot_drop is not None and not loot_drop.is_empty:
        response["loot"] = loot_drop.to_dict()
    return response


_ABILITY_FIELD = {
    "str": "strength",
    "dex": "dexterity",
    "con": "constitution",
    "int": "intelligence",
    "wis": "wisdom",
    "cha": "charisma",
}


def _handle_enemy_killed(save: GameSave, game_state: dict, attacker: Combatant, target: Combatant):
    """Award kill XP, apply auto-leveling, and stage CR-based loot."""
    xp_award = 50
    char = save.character
    con_mod = ability_modifier(char.constitution)
    levelup = apply_xp(
        char_class=char.char_class,
        level=char.level,
        xp_before=char.xp or 0,
        xp_after=(char.xp or 0) + xp_award,
        con_mod=con_mod,
        asi_used=char.asi_used or 0,
    )
    char.xp = levelup.xp
    save.xp = (save.xp or 0) + xp_award
    if levelup.leveled_up:
        char.level = levelup.to_level
        if levelup.hp_gained:
            char.max_hp = (char.max_hp or 0) + levelup.hp_gained
            char.current_hp = (char.current_hp or 0) + levelup.hp_gained
            attacker.max_hp = char.max_hp
            attacker.current_hp = char.current_hp
    loot_drop = _roll_kill_loot(target)
    if loot_drop is not None:
        _stage_pending_loot(game_state, loot_drop)
    return loot_drop


@router.post("/{game_id}/combat/cast-spell")
def cast_spell_in_combat(
    game_id: int,
    request: CombatCastSpellRequest,
    db: Session = Depends(get_db),
):
    """Cast a spell against the active combat encounter and log the result."""
    save = db.query(GameSave).filter(GameSave.id == game_id).first()
    if not save:
        raise HTTPException(status_code=404, detail="Game not found")

    game_state, encounter = _load_active_encounter(save)
    encounter.set_environment(_environment_from_state(game_state))

    player = next((c for c in encounter.combatants if c.id == "player"), None)
    if player is None or not player.is_alive:
        raise HTTPException(status_code=400, detail="No living player combatant in encounter")

    spell = get_spell(request.spell_id)
    if spell is None:
        raise HTTPException(status_code=400, detail=f"Unknown spell: {request.spell_id}")

    cost = spell_action_cost(spell.casting_time)
    if not cost:
        raise HTTPException(status_code=400, detail=f"{spell.name} cannot be cast in one turn.")
    if cost in player.spent_actions:
        label = {"action": "action", "bonus": "bonus action", "reaction": "reaction"}[cost]
        raise HTTPException(status_code=400, detail=f"You have already used your {label} this turn.")

    # Resolve target before consuming slots so bad targets never waste resources.
    target: Combatant | None = None
    if spell.deals_damage:
        if request.target_id:
            target = next((c for c in encounter.combatants if c.id == request.target_id), None)
            if target is None:
                raise HTTPException(status_code=404, detail=f"Target {request.target_id} not found")
            if not target.is_alive:
                raise HTTPException(status_code=400, detail=f"{target.name} is already defeated.")
        else:
            target = next((c for c in encounter.combatants if c.side == "enemy" and c.is_alive), None)
            if target is None:
                raise HTTPException(status_code=400, detail="No living enemy target remains.")
    else:
        if request.target_id:
            target = next((c for c in encounter.combatants if c.id == request.target_id), None)
            if target is None:
                raise HTTPException(status_code=404, detail=f"Target {request.target_id} not found")
        else:
            target = player

    char = save.character
    try:
        raw_sb = json.loads(char.spells) if char.spells else {}
    except (json.JSONDecodeError, TypeError):
        raw_sb = {}
    if not raw_sb.get("char_class"):
        raw_sb["char_class"] = char.char_class
    spellbook = Spellbook.from_dict(raw_sb)

    ability_field = _ABILITY_FIELD.get(spellbook.casting_ability or "", "intelligence")
    casting_mod = ability_modifier(getattr(char, ability_field, 10) or 10)

    target_ac = None
    if spell.requires_attack_roll and target is not None:
        target_ac = target.armor_class
        if (
            encounter.battlemap is not None
            and target.x is not None
            and target.y is not None
            and battlemap_mod.has_half_cover(encounter.battlemap, target.x, target.y)
        ):
            target_ac += 2

    target_save_total = None
    if spell.save_ability and target is not None:
        save_attr = _ABILITY_FIELD.get(spell.save_ability.lower(), "")
        save_score = getattr(target, save_attr, 10) if save_attr else 10
        target_save_total = roll_d20(ability_modifier(save_score)).total

    outcome = spellbook.cast(
        spell_id=spell.id,
        slot_level=request.slot_level,
        caster_mod=casting_mod,
        target_ac=target_ac,
        target_save_total=target_save_total,
        active_conditions=player.conditions,
    )
    if not outcome.success:
        raise HTTPException(status_code=400, detail=outcome.message)

    effect = outcome.effect
    loot_drop = None
    dmg = effect.damage if effect else 0
    heal = effect.healing if effect else 0
    dmg_type = effect.damage_type if effect else ""

    if dmg > 0 and target is not None:
        target.take_damage(dmg)
        if target.side == "enemy" and not target.is_alive:
            loot_drop = _handle_enemy_killed(save, game_state, player, target)
        elif target.id == "player":
            char.current_hp = player.current_hp
    elif heal > 0 and target is not None:
        target.heal(heal)
        if target.id == "player":
            char.current_hp = player.current_hp

    if spell.concentration:
        player.concentrating = True
        player.concentration_spell_name = spell.name
        player.concentration_spell_id = spell.id

    if cost not in player.spent_actions:
        player.spent_actions.append(cost)

    if spell.deals_damage and target is not None:
        if effect and effect.hit is False:
            story_entry = (
                f"✨ {player.name} casts {spell.name} at {target.name} "
                f"— misses (rolled {effect.rolled_attack} vs AC {target_ac})."
            )
        else:
            save_note = ""
            if effect and effect.made_save is not None:
                save_note = " (save made, half damage)" if effect.made_save else " (failed save)"
            hp_note = (
                f" ({target.name} defeated!)"
                if not target.is_alive
                else f" ({target.current_hp}/{target.max_hp} HP left)"
            )
            story_entry = (
                f"✨ {player.name} casts {spell.name} at {target.name} "
                f"— deals {dmg} {dmg_type} damage{save_note}.{hp_note}"
            )
    elif heal > 0 and target is not None:
        story_entry = (
            f"✨ {player.name} casts {spell.name} on {target.name} "
            f"— restores {heal} HP ({target.current_hp}/{target.max_hp} HP)."
        )
    else:
        story_entry = f"✨ {player.name} casts {spell.name}."

    encounter.log.append(story_entry)
    char.spells = json.dumps(spellbook.to_dict())

    try:
        story_log = json.loads(save.story_log) if save.story_log else []
    except (json.JSONDecodeError, TypeError):
        story_log = []
    story_log.append({
        "role": "system",
        "content": story_entry,
        "timestamp": utcnow().isoformat(),
    })
    save.story_log = json.dumps(story_log)

    if not encounter.is_active:
        game_state["in_combat"] = False

    game_state["combat"] = encounter.to_dict()
    save.game_state = json.dumps(game_state)
    save.updated_at = utcnow()
    db.commit()

    from app.api.spells import _spell_to_response

    response = {
        "result": {
            "success": outcome.success,
            "message": outcome.message,
            "slot_level": outcome.slot_level,
            "spell": _spell_to_response(outcome.spell).model_dump() if outcome.spell else None,
            "damage": dmg,
            "healing": heal,
            "hit": effect.hit if effect else None,
            "made_save": effect.made_save if effect else None,
            "rolled_attack": effect.rolled_attack if effect else None,
            "damage_type": dmg_type,
            "target_id": target.id if target else None,
            "target_name": target.name if target else None,
            "target_remaining_hp": target.current_hp if target else None,
            "target_max_hp": target.max_hp if target else None,
            "story_entry": story_entry,
        },
        "encounter": encounter.to_dict(),
        "combat_active": encounter.is_active,
        "winner": encounter.winner if not encounter.is_active else None,
    }
    if loot_drop is not None and not loot_drop.is_empty:
        response["loot"] = loot_drop.to_dict()
    return response


@router.post("/{game_id}/combat/move")
def move_on_battlemap(game_id: int, request: MoveRequest, db: Session = Depends(get_db)):
    """Move a combatant on the active encounter's tactical battlemap."""
    save = db.query(GameSave).filter(GameSave.id == game_id).first()
    if not save:
        raise HTTPException(status_code=404, detail="Game not found")

    game_state, encounter = _load_active_encounter(save)
    encounter.set_environment(_environment_from_state(game_state))

    actor = next((c for c in encounter.combatants if c.id == request.combatant_id), None)
    if not actor:
        raise HTTPException(status_code=404, detail=f"Combatant {request.combatant_id} not found")

    if encounter.started and encounter.current_combatant and encounter.current_combatant.id != actor.id:
        raise HTTPException(status_code=400, detail="It is not this combatant's turn")

    try:
        move_res = battlemap_mod.move_combatant(encounter, actor, request.to_x, request.to_y)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    _persist_encounter(save, game_state, encounter, db)

    return {
        "result": move_res.to_dict(),
        "encounter": encounter.to_dict(),
        "combat_active": encounter.is_active,
        "current_turn_id": encounter.current_combatant.id if encounter.current_combatant else None,
        "round": encounter.round_number,
    }


@router.post("/{game_id}/combat/enemy-turn")
def resolve_enemy_turn(game_id: int, db: Session = Depends(get_db)):
    """Execute the active enemy's tactical move/attack and advance the turn."""
    save = db.query(GameSave).filter(GameSave.id == game_id).first()
    if not save:
        raise HTTPException(status_code=404, detail="Game not found")

    game_state, encounter = _load_active_encounter(save)
    encounter.set_environment(_environment_from_state(game_state))

    actor = encounter.current_combatant
    if actor is None or actor.side != "enemy" or not actor.is_alive:
        raise HTTPException(status_code=400, detail="Not an enemy's turn")

    player = next((c for c in encounter.combatants if c.side == "player" and c.is_alive), None)
    if player is None:
        game_state["in_combat"] = False
        _persist_encounter(save, game_state, encounter, db)
        return {
            "actor": actor.name,
            "moved": None,
            "attack": None,
            "description": "No living player target remains.",
            "encounter": encounter.to_dict(),
            "combat_active": False,
            "winner": encounter.winner,
            "current_turn": None,
            "current_turn_id": None,
            "round": encounter.round_number,
        }

    chosen_attack = actor.attacks[0] if actor.attacks else Attack(
        name="Unarmed Strike",
        attack_bonus=ability_modifier(actor.strength),
        damage_dice_count=1,
        damage_dice_sides=4,
        damage_bonus=max(0, ability_modifier(actor.strength)),
        damage_type="bludgeoning",
    )

    move_res = None
    descriptions: list[str] = []
    has_positions = (
        encounter.battlemap is not None
        and actor.x is not None
        and actor.y is not None
        and player.x is not None
        and player.y is not None
    )
    if has_positions:
        dist = battlemap_mod.distance_feet(actor.x, actor.y, player.x, player.y)
        max_range = battlemap_mod.attack_range_ft(chosen_attack)
        if dist > max_range:
            step = battlemap_mod.choose_enemy_step(encounter, actor, player)
            if step is not None:
                move_res = battlemap_mod.move_combatant(encounter, actor, step[0], step[1])
                descriptions.append(move_res.description)

    attack_summary = None
    can_attack = True
    if has_positions:
        dist_after = battlemap_mod.distance_feet(actor.x, actor.y, player.x, player.y)
        can_attack = dist_after <= battlemap_mod.attack_range_ft(chosen_attack)

    if can_attack:
        attack_res = encounter.resolve_attack(
            attacker=actor,
            target=player,
            attack=chosen_attack,
            apply_cover=bool(encounter.battlemap),
        )
        descriptions.append(attack_res.description)
        attack_summary = {
            "attacker": actor.name,
            "target": player.name,
            "attack": chosen_attack.name,
            "hit": attack_res.hit,
            "critical": attack_res.critical,
            "critical_miss": attack_res.critical_miss,
            "damage": attack_res.damage,
            "target_remaining_hp": attack_res.target_remaining_hp,
            "description": attack_res.description,
        }
    elif not descriptions:
        descriptions.append(f"{actor.name} cannot reach {player.name} and holds position.")

    if encounter.is_active:
        encounter.next_turn()
    else:
        game_state["in_combat"] = False

    _persist_encounter(save, game_state, encounter, db)

    return {
        "actor": actor.name,
        "moved": move_res.to_dict() if move_res else None,
        "attack": attack_summary,
        "description": " ".join(descriptions),
        "encounter": encounter.to_dict(),
        "combat_active": encounter.is_active,
        "winner": encounter.winner if not encounter.is_active else None,
        "current_turn": encounter.current_combatant.name if encounter.current_combatant else None,
        "current_turn_id": encounter.current_combatant.id if encounter.current_combatant else None,
        "round": encounter.round_number,
    }


@router.post("/{game_id}/combat/end")
def end_combat(game_id: int, db: Session = Depends(get_db)):
    """Manually end the current combat encounter."""
    save = db.query(GameSave).filter(GameSave.id == game_id).first()
    if not save:
        raise HTTPException(status_code=404, detail="Game not found")

    game_state = json.loads(save.game_state)

    if not game_state.get("in_combat", False):
        raise HTTPException(status_code=400, detail="Not in combat")

    game_state["in_combat"] = False
    game_state["combat"] = None
    save.game_state = json.dumps(game_state)
    save.updated_at = utcnow()
    db.commit()

    return {"message": "Combat ended manually"}


@router.get("/{game_id}/combat/conditions")
def list_conditions(game_id: int, db: Session = Depends(get_db)):
    """List all known DnD 5e conditions with their mechanical effects."""
    save = db.query(GameSave).filter(GameSave.id == game_id).first()
    if not save:
        raise HTTPException(status_code=404, detail="Game not found")
    return {"conditions": [conditions_mod.get_condition_info(name) for name in conditions_mod.list_conditions()]}


def _load_active_encounter(save: GameSave) -> tuple[dict, Encounter]:
    """Parse a game save's combat state into the raw dict and Encounter."""
    game_state = json.loads(save.game_state)
    if not game_state.get("in_combat", False):
        raise HTTPException(status_code=400, detail="Not in combat")
    encounter = Encounter.from_dict(game_state.get("combat", {}))
    return game_state, encounter


def _persist_encounter(save: GameSave, game_state: dict, encounter: Encounter, db: Session) -> None:
    """Write the encounter back to the save and mirror player HP to the character."""
    game_state["combat"] = encounter.to_dict()
    player_combatant = next((c for c in encounter.combatants if c.id == "player"), None)
    if player_combatant is not None:
        save.character.current_hp = player_combatant.current_hp
    save.game_state = json.dumps(game_state)
    save.updated_at = utcnow()
    db.commit()


@router.post("/{game_id}/combat/conditions/{combatant_id}")
def apply_condition(
    game_id: int,
    combatant_id: str,
    request: ConditionRequest,
    db: Session = Depends(get_db),
):
    """Apply a condition to a combatant in the active encounter.

    An optional ``duration`` (in rounds) makes the condition expire; omit it for
    a permanent condition that lasts until removed or the encounter ends.
    """
    save = db.query(GameSave).filter(GameSave.id == game_id).first()
    if not save:
        raise HTTPException(status_code=404, detail="Game not found")

    if not conditions_mod.is_valid_condition(request.condition):
        raise HTTPException(status_code=400, detail=f"Unknown condition: {request.condition}")

    game_state, encounter = _load_active_encounter(save)
    combatant = next((c for c in encounter.combatants if c.id == combatant_id), None)
    if not combatant:
        raise HTTPException(status_code=404, detail=f"Combatant {combatant_id} not found")

    added = conditions_mod.apply_condition(combatant, request.condition, duration=request.duration)
    _persist_encounter(save, game_state, encounter, db)

    return {
        "message": (
            f"{combatant.name} is now {request.condition}"
            if added
            else f"{combatant.name} remains {request.condition} (duration refreshed)"
        ),
        "combatant": combatant.to_dict(),
    }


@router.delete("/{game_id}/combat/conditions/{combatant_id}")
def remove_condition(
    game_id: int,
    combatant_id: str,
    request: ConditionRequest,
    db: Session = Depends(get_db),
):
    """Remove a condition from a combatant in the active encounter."""
    save = db.query(GameSave).filter(GameSave.id == game_id).first()
    if not save:
        raise HTTPException(status_code=404, detail="Game not found")

    game_state, encounter = _load_active_encounter(save)
    combatant = next((c for c in encounter.combatants if c.id == combatant_id), None)
    if not combatant:
        raise HTTPException(status_code=404, detail=f"Combatant {combatant_id} not found")

    removed = conditions_mod.remove_condition(combatant, request.condition)
    _persist_encounter(save, game_state, encounter, db)

    return {
        "message": (
            f"{combatant.name} is no longer {request.condition}"
            if removed
            else f"{combatant.name} did not have {request.condition}"
        ),
        "combatant": combatant.to_dict(),
    }


def _skill_bonus_for_character(character: Character, skill: str) -> int:
    """Compute a skill check bonus (athletics/acrobatics) for a character.

    Delegates to the skills engine so proficiency + expertise are respected,
    with a safe fallback to the plain ability modifier.
    """
    try:
        return calculate_skill_modifier(skill, character)
    except Exception:
        ability = "strength" if skill == "athletics" else "dexterity"
        score = getattr(character, ability, 10) or 10
        return ability_modifier(score)


def _load_character_inventory(character: Character):
    """Load a character's inventory, tolerating missing/corrupt JSON."""
    try:
        data = json.loads(character.inventory)
    except (json.JSONDecodeError, TypeError):
        return None
    if not data:
        return None
    from app.engine.inventory import Inventory
    return Inventory.from_dict(data)


def _roll_kill_loot(target):
    """Roll individual treasure for a slain enemy, keyed by its CR.

    Returns a ``LootResult`` (possibly empty) or ``None`` when the enemy has no
    CR recorded (preserving legacy "no loot" behaviour for CR-less encounters).
    """
    cr = getattr(target, "cr", 0.0) or 0.0
    if cr <= 0:
        return None
    from app.engine.loot import roll_individual_loot
    return roll_individual_loot(cr)


def _stage_pending_loot(game_state: dict, loot_result) -> None:
    """Accumulate a loot drop into the game's ``pending_loot`` ledger.

    The player collects the staged coins/items via the loot API after combat.
    Empty results are ignored so the ledger stays clean.
    """
    if loot_result.is_empty:
        return
    pending = game_state.get("pending_loot")
    if not isinstance(pending, dict):
        pending = {
            "coins": {"cp": 0, "sp": 0, "ep": 0, "gp": 0, "pp": 0},
            "items": [],
        }
    coins = loot_result.coins
    pc = pending["coins"]
    pc["cp"] = pc.get("cp", 0) + coins.cp
    pc["sp"] = pc.get("sp", 0) + coins.sp
    pc["ep"] = pc.get("ep", 0) + coins.ep
    pc["gp"] = pc.get("gp", 0) + coins.gp
    pc["pp"] = pc.get("pp", 0) + coins.pp
    for item in loot_result.items:
        pending["items"].append(item.to_dict())
    game_state["pending_loot"] = pending


def _build_player_combat_stats(character: Character) -> tuple[list[Attack], int]:
    """Derive the player's combat attacks and Armor Class from equipped gear.

    When the character has an equipped weapon, the equipment engine produces
    attacks whose damage dice, attack/damage bonuses, and ranged flag come from
    the actual weapon (plus ability + proficiency + magic enhancement), and the
    Armor Class reflects worn body armor + shield + unarmored defense.

    Characters with no equipped gear fall back to the legacy class-based attack
    list and the character's stored ``armor_class``, preserving the behaviour
    every existing combat test relies on.
    """
    fallback_attacks = _build_attacks_for_class(character.char_class, character.level)
    inventory = _load_character_inventory(character)
    if inventory is None or not inventory.equipped_items:
        # No equipment at all → use the legacy hardcoded stats.
        return fallback_attacks, character.armor_class

    try:
        from app.engine.equipment import compute_equipment_combat_stats

        cls = character.primary_class or character.char_class or "commoner"
        stats = compute_equipment_combat_stats(
            inventory,
            strength=character.strength or 10,
            dexterity=character.dexterity or 10,
            constitution=character.constitution or 10,
            wisdom=character.wisdom or 10,
            proficiency=proficiency_bonus(character.level or 1),
            char_class=cls,
            level=character.level or 1,
        )
        # If a weapon is equipped, use the equipment-derived attacks; otherwise
        # keep the class-based list but still honour the gear-derived AC.
        attacks = stats.attacks if stats.weapon is not None else fallback_attacks
        return attacks, stats.armor_class
    except Exception:
        return fallback_attacks, character.armor_class


def _build_attacks_for_class(char_class: str, level: int) -> list[Attack]:
    """Build a simple attack list based on character class (MVP)."""
    # Simplified attack calculations for MVP
    # In a full implementation, this would use proper DnD mechanics
    proficiency = proficiency_bonus(level)

    attacks: list[Attack] = []

    if char_class.lower() in ["fighter", "paladin", "ranger"]:
        attacks.append(
            Attack(
                name="Longsword",
                attack_bonus=proficiency + 2,  # Str mod approx
                damage_dice_count=1,
                damage_dice_sides=8,
                damage_bonus=2,
                damage_type="slashing",
            )
        )
        if level >= 5:
            # Extra attack
            attacks.append(attacks[0])

    elif char_class.lower() in ["rogue"]:
        attacks.append(
            Attack(
                name="Dagger",
                attack_bonus=proficiency + 3,  # Dex mod approx
                damage_dice_count=1,
                damage_dice_sides=4,
                damage_bonus=3,
                damage_type="piercing",
            )
        )

    elif char_class.lower() in ["wizard", "sorcerer", "warlock"]:
        attacks.append(
            Attack(
                name="Fire Bolt",
                attack_bonus=proficiency + 0,  # No stat mod for cantrip usually
                damage_dice_count=1,
                damage_dice_sides=10,
                damage_bonus=0,
                damage_type="fire",
            )
        )

    elif char_class.lower() in ["cleric", "druid"]:
        attacks.append(
            Attack(
                name="Spiritual Weapon",
                attack_bonus=proficiency + 2,  # Wis mod approx
                damage_dice_count=1,
                damage_dice_sides=8,
                damage_bonus=2,
                damage_type="force",
            )
        )

    elif char_class.lower() in ["barbarian"]:
        attacks.append(
            Attack(
                name="Greataxe",
                attack_bonus=proficiency + 3,  # Str mod approx
                damage_dice_count=1,
                damage_dice_sides=12,
                damage_bonus=3,
                damage_type="slashing",
            )
        )

    elif char_class.lower() in ["monk"]:
        attacks.append(
            Attack(
                name="Unarmed Strike",
                attack_bonus=proficiency + 2,  # Dex mod approx
                damage_dice_count=1,
                damage_dice_sides=6,
                damage_bonus=0,
                damage_type="bludgeoning",
            )
        )

    elif char_class.lower() in ["bard"]:
        attacks.append(
            Attack(
                name="Rapier",
                attack_bonus=proficiency + 2,  # Dex mod approx
                damage_dice_count=1,
                damage_dice_sides=8,
                damage_bonus=2,
                damage_type="piercing",
            )
        )

    else:  # Fallback
        attacks.append(
            Attack(
                name="Club",
                attack_bonus=proficiency + 0,
                damage_dice_count=1,
                damage_dice_sides=4,
                damage_bonus=0,
                damage_type="bludgeoning",
            )
        )

    return attacks