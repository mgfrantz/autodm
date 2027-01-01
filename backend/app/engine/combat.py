"""
Combat engine — initiative tracking, turn order, and attack resolution.

Implements the core DnD 5e combat loop:
1. Roll initiative for every combatant and build a turn order.
2. Cycle through turns (skipping dead combatants).
3. Resolve attacks: d20 + attack bonus vs target AC, with crits/fumbles.
4. Track HP, conditions, and whether combat is still active.

The engine is pure (no DB, no LLM) so it is trivially unit-testable. Game
state code can serialize an Encounter to JSON via ``Encounter.to_dict`` and
reconstruct it with ``Encounter.from_dict`` for persistence.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

from app.engine import battlemap as battlemap_mod
from app.engine import conditions as conditions_mod
from app.engine import damage_types as damage_types_mod
from app.engine import environment as environment_mod
from app.engine import exhaustion as exhaustion_mod
from app.engine.dice import roll_d20, roll_dice
from app.engine.concentration import (
    check_concentration,
    should_break_concentration,
    end_concentration,
    ConcentrationCheckResult,
)

if TYPE_CHECKING:
    # Forward reference only — avoids a runtime import cycle. The lair-action
    # machinery imports this module's engine lazily at call time.
    from app.engine.legendary import LairActionResult


@dataclass
class Attack:
    """A weapon or attack a combatant can make."""

    name: str
    attack_bonus: int = 0
    damage_dice_count: int = 1
    damage_dice_sides: int = 6
    damage_bonus: int = 0
    damage_type: str = "slashing"
    ranged: bool = False  # distinguishes melee vs ranged for prone/cover rules
    # Whether the weapon/attack counts as magical. Bypasses "resistant/immune
    # to bludgeoning/piercing/slashing from nonmagical weapons" monster traits.
    magical: bool = False
    # Whether the weapon is silvered. Bypasses lycanthrope-style "that aren't
    # silvered" immunity qualifiers.
    silvered: bool = False

    def roll_damage(self, critical: bool = False) -> int:
        """Roll damage. On a critical hit the damage dice are doubled (5e rule)."""
        multiplier = 2 if critical else 1
        result = roll_dice(
            self.damage_dice_count * multiplier,
            self.damage_dice_sides,
            self.damage_bonus,  # bonus is NOT doubled per 5e rules
        )
        return result.total


@dataclass
class AttackResult:
    """The outcome of a single attack roll against a target."""

    attack_total: int
    hit: bool
    critical: bool
    critical_miss: bool
    damage: int
    target_remaining_hp: int
    description: str
    concentration_check: Optional[ConcentrationCheckResult] = None


@dataclass
class Combatant:
    """A participant in combat — player character or enemy/NPC."""

    id: str
    name: str
    side: str  # "player" or "enemy"
    max_hp: int
    armor_class: int
    initiative_bonus: int = 0  # typically the Dexterity modifier
    speed: int = 30
    attacks: list[Attack] = field(default_factory=list)
    current_hp: int = 0
    initiative: int = 0
    conditions: list[str] = field(default_factory=list)
    condition_durations: dict[str, int] = field(default_factory=dict)
    # --- Extended combat-action fields (all default for backward compat) ---
    size: str = "medium"  # tiny/small/medium/large/huge/gargantuan
    strength: int = 10
    dexterity: int = 10
    # Optional pre-computed skill bonuses (Str Athletics / Dex Acrobatics).
    # When None, the action engine derives them from the ability score.
    athletics_bonus: Optional[int] = None
    acrobatics_bonus: Optional[int] = None
    # Ephemeral turn-scoped action state (serialized so mid-round saves persist).
    spent_actions: list[str] = field(default_factory=list)
    dodging: bool = False
    disengaging: bool = False
    bonus_movement: int = 0   # extra movement granted by Dash this turn
    movement_used: int = 0    # movement spent this turn
    grappled_by: Optional[str] = None  # id of the combatant grappling this one
    # Challenge Rating (for enemies) — drives loot generation on death.
    cr: float = 0.0
    # --- Stealth / hiding fields ---
    hidden: bool = False
    stealth_roll: int = 0
    stealth_dc: int = 0
    # --- Concentration tracking ---
    concentrating: bool = False
    concentration_spell_name: str = ""
    concentration_spell_id: str = ""
    # --- Exhaustion (DnD 5e Special State) ---
    # 0–6 stacking levels (6 = death). Driven by hazards (extreme heat/cold,
    # starvation) and reduced by 1 per long rest. Applied in resolve_attack
    # (attack disadvantage at 3+), effective_speed (halved at 2, zero at 5),
    # effective_max_hp (halved at 4), and is_alive (dead at 6).
    exhaustion: int = 0
    # --- Damage-type modifiers (Monster Manual) ---
    # Serialized list of DamageModifier dicts (resistance/immunity/vulnerability),
    # e.g. [{"types": ["poison"], "kind": "immunity"}]. Empty by default for
    # backward compatibility. ``apply_damage_modifiers`` resolves them in
    # resolve_attack before damage is applied. See engine/damage_types.py.
    damage_modifiers: list[dict] = field(default_factory=list)
    # --- Legendary Actions / Lair Actions (Monster Manual p. 11) ---
    # Boss monsters act off-turn. ``legendary_actions`` is a serialized list
    # of LegendaryAction dicts (engine/legendary.py). ``legendary_budget_max``
    # is the per-round point pool (typically 3); ``legendary_budget_used``
    # tracks spending and resets at the start of the creature's turn. All
    # default to empty/zero for backward compatibility (non-legendary foes).
    is_legendary: bool = False
    legendary_actions: list[dict] = field(default_factory=list)
    legendary_budget_max: int = 0
    legendary_budget_used: int = 0
    # --- Tactical Battlemap grid coordinates (5-ft squares; None = off-grid) ---
    x: Optional[int] = None
    y: Optional[int] = None

    def __post_init__(self) -> None:
        # Default current HP to max when not explicitly set.
        # Default current HP to max when not explicitly set.
        if self.current_hp == 0:
            self.current_hp = self.max_hp

    @property
    def is_alive(self) -> bool:
        # Exhaustion level 6 is death, regardless of remaining HP.
        if exhaustion_mod.is_dead(self):
            return False
        return self.current_hp > 0

    @property
    def is_incapacitated(self) -> bool:
        """True if the combatant cannot act due to a condition (e.g. stunned)."""
        return conditions_mod.is_incapacitated(self)

    @property
    def effective_speed(self) -> int:
        """Speed, reduced by conditions (grappled/restrained → 0) and exhaustion.

        Exhaustion halves speed at level 2 and zeroes it at level 5+, applied
        on top of any condition-driven reduction.
        """
        cond_speed = conditions_mod.effective_speed(self)
        return exhaustion_mod.effective_speed(cond_speed, self.exhaustion)

    @property
    def effective_max_hp(self) -> int:
        """Hit-point maximum, halved at exhaustion level 4+ (rounded down, min 1)."""
        return exhaustion_mod.effective_max_hp(self.max_hp, self.exhaustion)

    @property
    def available_movement(self) -> int:
        """Movement the combatant may still spend this turn.

        Equals effective speed + any Dash bonus, minus movement already spent.
        A grappled/restrained creature has speed 0 and cannot move.
        """
        return max(0, self.effective_speed + self.bonus_movement - self.movement_used)

    def start_turn(self) -> None:
        """Called when this combatant's turn begins.

        Dodge lasts *until the start of your next turn*, so it is cleared here.
        Legendary creatures also regain all spent legendary actions at the
        start of their turn (Monster Manual p. 11).
        """
        self.spent_actions.clear()
        self.dodging = False
        if self.legendary_budget_max > 0:
            self.legendary_budget_used = 0

    def end_turn(self) -> None:
        """Called when this combatant's turn ends.

        Disengage only lasts for the rest of *your* turn, and Dash's extra
        movement does not carry over, so both are reset here.
        """
        self.disengaging = False
        self.bonus_movement = 0
        self.movement_used = 0

    def take_damage(self, amount: int) -> int:
        """Apply damage (negative amounts count as zero). Returns the new current HP."""
        self.current_hp = max(0, self.current_hp - max(0, amount))
        return self.current_hp

    def heal(self, amount: int) -> int:
        """Restore HP (negative amounts count as zero). Returns the new HP.

        The cap respects exhaustion's max-HP halving (level 4+), so healing a
        deeply exhausted combatant cannot push them past their reduced ceiling.
        """
        self.current_hp = min(self.effective_max_hp, self.current_hp + max(0, amount))
        return self.current_hp

    def apply_damage_modifiers(
        self,
        amount: int,
        damage_type: str,
        *,
        magical: bool = False,
        silvered: bool = False,
    ) -> int:
        """Apply this combatant's damage-type resistances/immunities/vulnerabilities.

        Models the Monster Manual "Damage Resistances and Immunities" trait:
        immunity negates, resistance halves (round down), vulnerability doubles,
        applied in PHB order (immunity → resistance → vulnerability). Qualified
        modifiers ("from nonmagical weapons that aren't silvered") are bypassed
        when the attack is magical or the weapon is silvered.

        Returns the modified damage (never negative). See engine/damage_types.py.
        """
        return damage_types_mod.compute_damage(
            amount,
            damage_type,
            self.damage_modifiers,
            magical=magical,
            silvered=silvered,
        )

    def roll_initiative(self) -> int:
        """Roll this combatant's initiative (d20 + initiative bonus)."""
        result = roll_d20(self.initiative_bonus)
        self.initiative = result.total
        return self.initiative

    def add_condition(self, condition: str, duration: Optional[int] = None) -> None:
        """Add a condition (e.g. 'poisoned') if not already present.

        An optional *duration* (in rounds) makes the condition expire at the end
        of future rounds.
        """
        conditions_mod.apply_condition(self, condition, duration=duration)

    def remove_condition(self, condition: str) -> bool:
        """Remove a condition if present. Returns whether it was removed."""
        return conditions_mod.remove_condition(self, condition)

    def has_condition(self, condition: str) -> bool:
        """True if the combatant currently suffers from *condition*."""
        return conditions_mod.has_condition(self, condition)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "side": self.side,
            "max_hp": self.max_hp,
            "current_hp": self.current_hp,
            "armor_class": self.armor_class,
            "initiative_bonus": self.initiative_bonus,
            "initiative": self.initiative,
            "speed": self.speed,
            "conditions": list(self.conditions),
            "condition_durations": dict(self.condition_durations),
            "size": self.size,
            "strength": self.strength,
            "dexterity": self.dexterity,
            "athletics_bonus": self.athletics_bonus,
            "acrobatics_bonus": self.acrobatics_bonus,
            "spent_actions": list(self.spent_actions),
            "dodging": self.dodging,
            "disengaging": self.disengaging,
            "bonus_movement": self.bonus_movement,
            "movement_used": self.movement_used,
            "grappled_by": self.grappled_by,
            "cr": self.cr,
            "hidden": self.hidden,
            "stealth_roll": self.stealth_roll,
            "stealth_dc": self.stealth_dc,
            "concentrating": self.concentrating,
            "concentration_spell_name": self.concentration_spell_name,
            "concentration_spell_id": self.concentration_spell_id,
            "exhaustion": self.exhaustion,
            "damage_modifiers": list(self.damage_modifiers),
            "is_legendary": self.is_legendary,
            "legendary_actions": [dict(a) for a in self.legendary_actions],
            "legendary_budget_max": self.legendary_budget_max,
            "legendary_budget_used": self.legendary_budget_used,
            "x": self.x,
            "y": self.y,
            "attacks": [
                {
                    "name": a.name,
                    "attack_bonus": a.attack_bonus,
                    "damage_dice_count": a.damage_dice_count,
                    "damage_dice_sides": a.damage_dice_sides,
                    "damage_bonus": a.damage_bonus,
                    "damage_type": a.damage_type,
                    "ranged": a.ranged,
                    "magical": a.magical,
                    "silvered": a.silvered,
                }
                for a in self.attacks
            ],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Combatant":
        attacks = [Attack(**a) for a in data.get("attacks", [])]
        return cls(
            id=data["id"],
            name=data["name"],
            side=data["side"],
            max_hp=data["max_hp"],
            armor_class=data["armor_class"],
            initiative_bonus=data.get("initiative_bonus", 0),
            initiative=data.get("initiative", 0),
            speed=data.get("speed", 30),
            conditions=list(data.get("conditions", [])),
            condition_durations=dict(data.get("condition_durations", {})),
            size=data.get("size", "medium"),
            strength=data.get("strength", 10),
            dexterity=data.get("dexterity", 10),
            athletics_bonus=data.get("athletics_bonus"),
            acrobatics_bonus=data.get("acrobatics_bonus"),
            spent_actions=list(data.get("spent_actions", [])),
            dodging=data.get("dodging", False),
            disengaging=data.get("disengaging", False),
            bonus_movement=data.get("bonus_movement", 0),
            movement_used=data.get("movement_used", 0),
            grappled_by=data.get("grappled_by"),
            cr=data.get("cr", 0.0),
            hidden=data.get("hidden", False),
            stealth_roll=data.get("stealth_roll", 0),
            stealth_dc=data.get("stealth_dc", 0),
            concentrating=data.get("concentrating", False),
            concentration_spell_name=data.get("concentration_spell_name", ""),
            concentration_spell_id=data.get("concentration_spell_id", ""),
            exhaustion=data.get("exhaustion", 0),
            damage_modifiers=list(data.get("damage_modifiers", [])),
            is_legendary=data.get("is_legendary", False),
            legendary_actions=list(data.get("legendary_actions", [])),
            legendary_budget_max=data.get("legendary_budget_max", 0),
            legendary_budget_used=data.get("legendary_budget_used", 0),
            x=data.get("x"),
            y=data.get("y"),
            attacks=attacks,
            current_hp=data.get("current_hp", data["max_hp"]),
        )


class Encounter:
    """A single combat encounter with initiative order and turn tracking."""

    def __init__(self, combatants: Optional[list[Combatant]] = None) -> None:
        self.combatants: list[Combatant] = list(combatants) if combatants else []
        self.turn_order: list[Combatant] = []
        self.current_turn_index: int = 0
        self.round_number: int = 0
        self.started: bool = False
        self.log: list[str] = []
        # Target ids that currently grant advantage on the *next* attack roll
        # against them (set by the Help action; consumed on first attack).
        self.help_advantage_targets: list[str] = []
        # Scene environment (weather/light/terrain). When set, ``resolve_attack``
        # folds the environment's situational modifiers into every attack roll.
        # ``None`` means "no environmental effect" (backward compatible).
        self.environment: Optional[environment_mod.Environment] = None
        # --- Lair Actions (Monster Manual p. 11) ---
        # A creature fighting in its lair acts on initiative count 20 each
        # round. ``lair_actions`` holds serialized LairAction dicts
        # (engine/legendary.py); ``lair_last_fired_round`` guards against
        # double-firing within a round. Empty by default (backward compatible).
        self.lair_actions: list[dict] = []
        self.lair_last_fired_round: Optional[int] = None
        # Optional 5-ft square tactical battlemap (None for legacy off-grid encounters).
        self.battlemap: Optional[battlemap_mod.BattleMap] = None

    def trigger_lair_action(self) -> Optional["LairActionResult"]:
        """Fire the lair action due this round (Monster Manual p. 11).

        Lair actions trigger once per round on initiative count 20. This
        picks the rotating lair action for the current round, records it
        as fired (preventing a repeat this round), and returns a
        :class:`LairActionResult`. Returns ``None`` when there are no lair
        actions configured.

        The mechanical resolution of any attack/save payload is the API
        layer's job; this method produces the scheduling decision and the
        narrative description.
        """
        from app.engine import legendary as legendary_mod

        lair = [legendary_mod.LairAction.from_dict(a) if isinstance(a, dict) else a
                for a in self.lair_actions]
        if not lair:
            return None
        if not legendary_mod.should_fire_lair_action(
            self.round_number, lair, last_fired_round=self.lair_last_fired_round
        ):
            return None
        action = legendary_mod.choose_lair_action(lair, self.round_number)
        if action is None:
            return None
        self.lair_last_fired_round = self.round_number
        result = legendary_mod.fire_lair_action(action, self.round_number)
        self.log.append(f"Lair action: {action.name}. {action.description}")
        return result

    def set_environment(self, environment: Optional[environment_mod.Environment]) -> None:
        """Attach (or clear) the scene environment for this encounter.

        The environment drives situational modifiers inside ``resolve_attack``
        (e.g. strong wind disadvantages ranged attacks, darkness blinds both
        sides). The combat API refreshes this from ``game_state`` on every
        request so DM weather changes take effect immediately mid-combat.
        """
        self.environment = environment

    def add_combatant(self, combatant: Combatant) -> None:
        """Add a combatant before initiative is rolled."""
        if self.started:
            raise RuntimeError("Cannot add combatants after initiative is rolled")
        self.combatants.append(combatant)

    def roll_initiative(self) -> list[tuple[str, int]]:
        """Roll initiative for all combatants and build the turn order.

        Returns the ordered (name, initiative) list. Ties are broken by
        initiative bonus, then a random die roll for fairness.
        """
        for c in self.combatants:
            c.roll_initiative()

        # Highest initiative first. Ties are broken by initiative bonus, then
        # by original insertion order (Python's sort is stable), which keeps
        # the ordering deterministic and testable.
        self.turn_order = sorted(
            self.combatants,
            key=lambda c: (c.initiative, c.initiative_bonus),
            reverse=True,
        )
        return [(c.name, c.initiative) for c in self.turn_order]

    def start(self) -> list[tuple[str, int]]:
        """Roll initiative and begin combat. Returns the turn order."""
        order = self.roll_initiative()
        self.started = True
        self.current_turn_index = 0
        self.round_number = 1
        self.log.append(f"Combat begins! Round {self.round_number}.")
        return order

    @property
    def current_combatant(self) -> Optional[Combatant]:
        """The combatant whose turn it currently is, or None."""
        if not self.turn_order:
            return None
        return self.turn_order[self.current_turn_index % len(self.turn_order)]

    def next_turn(self) -> Optional[Combatant]:
        """Advance to the next combatant's turn.

        Dead combatants and incapacitated combatants (e.g. stunned, paralyzed)
        are skipped — they cannot take actions. When the turn order wraps around
        to a new round, timed conditions on every combatant tick down and any
        that expire are removed.

        Returns the combatant whose turn is now active, or None if no living,
        non-incapacitated combatant remains.
        """
        if not self.started:
            raise RuntimeError("Combat has not started")

        # The combatant whose turn is ending winds down turn-scoped effects
        # (Disengage, Dash movement) before the spotlight moves on.
        prev = self.current_combatant
        if prev is not None:
            prev.end_turn()

        # Skip dead or incapacitated combatants while advancing.
        for _ in range(len(self.turn_order)):
            self.current_turn_index += 1
            if self.current_turn_index >= len(self.turn_order):
                # Wrapped around — new round: tick timed conditions first.
                self.current_turn_index = 0
                self.round_number += 1
                self._tick_round()
                self.log.append(f"--- Round {self.round_number} ---")
            candidate = self.current_combatant
            if candidate and candidate.is_alive and not candidate.is_incapacitated:
                # The new combatant's turn begins: their Dodge from last round
                # (which lasted "until the start of your next turn") now ends.
                candidate.start_turn()
                return candidate
            if candidate and candidate.is_alive and candidate.is_incapacitated:
                self.log.append(
                    f"{candidate.name} is incapacitated and loses their turn."
                )

        # Everyone is dead or incapacitated — combat cannot continue normally.
        return None

    def _tick_round(self) -> None:
        """Advance timed conditions by one round for every combatant."""
        for combatant in self.combatants:
            if not combatant.is_alive:
                continue
            expired = conditions_mod.tick_conditions(combatant)
            for name in expired:
                self.log.append(
                    f"{combatant.name} is no longer {name}."
                )
            # Check if concentration should break due to conditions
            if combatant.concentrating and should_break_concentration(combatant.conditions):
                spell_name = combatant.concentration_spell_name
                combatant.concentrating = False
                combatant.concentration_spell_name = ""
                combatant.concentration_spell_id = ""
                self.log.append(
                    f"{combatant.name} loses concentration on {spell_name} "
                    f"due to {', '.join(combatant.conditions)}."
                )

    def alive_combatants(self, side: Optional[str] = None) -> list[Combatant]:
        """Return living combatants, optionally filtered by side."""
        return [
            c for c in self.combatants
            if c.is_alive and (side is None or c.side == side)
        ]

    def start_concentration(self, combatant_id: str, spell_name: str, spell_id: str) -> bool:
        """Start concentrating on a spell. Returns True if successful."""
        for combatant in self.combatants:
            if combatant.id == combatant_id:
                if combatant.concentrating:
                    # Already concentrating - must stop first
                    return False
                combatant.concentrating = True
                combatant.concentration_spell_name = spell_name
                combatant.concentration_spell_id = spell_id
                self.log.append(f"{combatant.name} starts concentrating on {spell_name}.")
                return True
        return False

    def end_concentration(self, combatant_id: str) -> bool:
        """Stop concentrating. Returns True if was concentrating."""
        for combatant in self.combatants:
            if combatant.id == combatant_id and combatant.concentrating:
                spell_name = combatant.concentration_spell_name
                combatant.concentrating = False
                combatant.concentration_spell_name = ""
                combatant.concentration_spell_id = ""
                self.log.append(f"{combatant.name} stops concentrating on {spell_name}.")
                return True
        return False

    @property
    def is_active(self) -> bool:
        """True if both sides still have living combatants."""
        return (
            self.started
            and bool(self.alive_combatants("player"))
            and bool(self.alive_combatants("enemy"))
        )

    @property
    def winner(self) -> Optional[str]:
        """The winning side ('player'/'enemy'), or None if combat is ongoing."""
        if not self.started:
            return None
        players_alive = bool(self.alive_combatants("player"))
        enemies_alive = bool(self.alive_combatants("enemy"))
        if players_alive and not enemies_alive:
            return "player"
        if enemies_alive and not players_alive:
            return "enemy"
        return None

    def resolve_attack(
        self,
        attacker: Combatant,
        target: Combatant,
        attack: Attack,
        advantage: bool = False,
        disadvantage: bool = False,
        # Scene environment — when provided, overrides ``self.environment`` for
        # this attack (useful for tests / one-off resolution).
        environment: Optional[environment_mod.Environment] = None,
        # Concentration check parameters (for the target)
        con_score: int = 10,
        proficiency_bonus: int = 2,
        con_proficient: bool = False,
        enforce_range: bool = False,
        apply_cover: bool = False,
    ) -> AttackResult:
        """Resolve an attack: roll to hit against AC, then roll damage.

        Implements the full DnD 5e to-hit and damage loop, including
        condition-driven modifiers and stealth mechanics:

        - The attacker's own conditions may grant advantage/disadvantage
          (e.g. poisoned → disadvantage, invisible → advantage).
        - Hidden attackers gain advantage and are revealed on attack.
        - The target's conditions may make it easier or harder to hit
          (e.g. stunned → attacks against have advantage; prone melee vs ranged).
        - Hidden targets (undetected) impose disadvantage on attacks against them.
        - Natural 20 = critical hit (double damage dice).
        - Natural 1 = critical miss (automatic miss).
        - A paralyzed/petrified/unconscious target hit by a melee attack within
          5 ft takes a critical hit.
        - A petrified target has resistance to all damage (halved).
        - Concentration checks: if target is concentrating, make a Con save
          when damage is taken (DC = 10 or half damage, whichever is higher).

        Advantage and disadvantage cancel out per 5e rules: if a creature would
        have both, it rolls a single d20.
        """
        ranged = bool(getattr(attack, "ranged", False))

        # --- Tactical battlemap range & half-cover checks ---
        effective_ac = target.armor_class
        cover_note = ""
        if (
            self.battlemap is not None
            and attacker.x is not None
            and attacker.y is not None
            and target.x is not None
            and target.y is not None
        ):
            if enforce_range:
                dist = battlemap_mod.distance_feet(attacker.x, attacker.y, target.x, target.y)
                max_range = battlemap_mod.attack_range_ft(attack)
                if dist > max_range:
                    raise ValueError(
                        f"{target.name} is {dist} ft away ({attack.name} range: {max_range} ft)."
                    )
            if apply_cover and ranged and battlemap_mod.has_half_cover(self.battlemap, target.x, target.y):
                effective_ac += 2
                cover_note = " (half cover +2 AC)"

        # --- Stealth: hidden attacker gains advantage ---
        # Attacker reveals when making an attack
        attacker_hidden = getattr(attacker, "hidden", False)
        if attacker_hidden:
            advantage = True
            # Attacker reveals themselves on attack (PHB: "If you are hidden...")
            # Note: We clear hidden state AFTER the attack completes
            # for proper logging

        # --- Stealth: hidden target imposes disadvantage ---
        # A target is effectively hidden if they have the hidden flag AND
        # the attacker doesn't have a way to detect them (e.g. blind sight)
        # For now, we just check the hidden flag
        target_hidden = getattr(target, "hidden", False)
        if target_hidden:
            disadvantage = True

        # --- Assemble net advantage / disadvantage from conditions + request ---
        att_adv = advantage or conditions_mod.attack_roll_advantage(attacker)
        att_dis = (
            disadvantage
            or conditions_mod.attack_roll_disadvantage(attacker)
            or exhaustion_mod.disadvantage_attack_rolls(attacker)  # exhaustion 3+
        )
        tgt_adv = conditions_mod.attacks_against_have_advantage(target, ranged=ranged)
        tgt_dis = conditions_mod.attacks_against_have_disadvantage(target, ranged=ranged)

        # --- Environmental situational modifiers (weather/light/terrain) ---
        # The scene-wide environment (if any) adds its own advantage/disadvantage
        # sources on top of conditions, per the PHB "Unseen Attackers and
        # Targets" rules. A provided ``environment`` argument overrides the
        # encounter's stored scene so tests can resolve a single attack in any
        # conditions without mutating the encounter.
        active_env = environment if environment is not None else self.environment
        env_note = ""
        if active_env is not None:
            env_mods = environment_mod.combat_modifiers(active_env, attack_is_ranged=ranged)
            # The attacker can't see the target → disadvantage (melee or ranged).
            if env_mods.attacker_cannot_see_target:
                att_dis = True
            # Strong wind / storm / blizzard → ranged weapon disadvantage only.
            if ranged and env_mods.attacker_ranged_disadvantage:
                att_dis = True
            # The attacker is itself unseen by the target → advantage. In a
            # scene-wide heavily obscured area this cancels the disadvantage
            # above (a straight roll), which is the correct 5e outcome.
            if env_mods.attacker_unseen_advantage:
                att_adv = True
            # Build a short narrative note when the environment actually bites.
            # Only mention it when it produces a *net* effect, not when adv+dis
            # cancel to nothing (avoid spamming the log).
            net_env_adv = env_mods.attacker_unseen_advantage
            net_env_dis = (
                env_mods.attacker_cannot_see_target
                or (ranged and env_mods.attacker_ranged_disadvantage)
            )
            if net_env_dis and not net_env_adv:
                if env_mods.attacker_cannot_see_target:
                    env_note = " (poor visibility hampers the strike)"
                elif ranged and env_mods.attacker_ranged_disadvantage:
                    env_note = " (wind disrupts the shot)"
            elif net_env_adv and not net_env_dis:
                env_note = " (unseen attacker strikes from the gloom)"

        # Help action: the *next* attack roll against this target has advantage.
        # Consume the help regardless of other advantage sources.
        if target.id in self.help_advantage_targets:
            tgt_adv = True
            self.help_advantage_targets.remove(target.id)

        # Dodge action: attacks against the dodger have disadvantage — but the
        # dodger loses this benefit while incapacitated or unable to move.
        if getattr(target, "dodging", False):
            if not target.is_incapacitated and target.effective_speed > 0:
                tgt_dis = True

        net_adv = att_adv or tgt_adv
        net_dis = att_dis or tgt_dis
        # roll_d20 already cancels simultaneous advantage+disadvantage.
        roll = roll_d20(attack.attack_bonus, advantage=net_adv, disadvantage=net_dis)

        # Determine the "used" die for natural-20/natural-1 detection. With
        # advantage we keep the higher die; with disadvantage the lower; a
        # straight (or cancelled) roll uses the single die.
        if net_adv and not net_dis:
            used_die = max(roll.rolls)
        elif net_dis and not net_adv:
            used_die = min(roll.rolls)
        else:
            used_die = roll.rolls[0]

        attack_total = roll.total

        critical = used_die == 20
        critical_miss = used_die == 1
        hit = (not critical_miss) and (critical or attack_total >= effective_ac)

        if not hit:
            # Attacker reveals themselves even on a miss
            if attacker_hidden:
                attacker.hidden = False
                attacker.stealth_roll = 0
                attacker.stealth_dc = 0

            description = (
                f"{attacker.name} attacks {target.name} with {attack.name} "
                f"but misses (rolled {attack_total} vs AC {effective_ac})."
                f"{cover_note}{env_note}"
            )
            return AttackResult(
                attack_total=attack_total,
                hit=False,
                critical=False,
                critical_miss=critical_miss,
                damage=0,
                target_remaining_hp=target.current_hp,
                description=description,
            )

        # A melee hit within 5 ft against a paralyzed/petrified/unconscious
        # target is always a critical hit.
        if not critical and conditions_mod.melee_auto_crit(target) and not ranged:
            critical = True

        damage = attack.roll_damage(critical=critical)
        # Condition "resistance to all damage" (e.g. petrified) halves the total,
        # rounding down. This is a separate effect from damage-type resistances.
        if conditions_mod.has_damage_resistance(target):
            damage = damage // 2
        # Apply damage-type resistances/immunities/vulnerabilities (Monster Manual).
        # Pass magical/silvered flags so qualified modifiers are bypassed correctly.
        damage = target.apply_damage_modifiers(
            damage,
            attack.damage_type,
            magical=attack.magical,
            silvered=attack.silvered,
        )
        remaining = target.take_damage(damage)

        # Attacker reveals themselves on hit
        if attacker_hidden:
            attacker.hidden = False
            attacker.stealth_roll = 0
            attacker.stealth_dc = 0

        # --- Concentration check ---
        concentration_check_result = None
        if target.concentrating:
            from app.engine.concentration import ConcentrationState
            conc_state = ConcentrationState(
                spell_name=target.concentration_spell_name,
                spell_id=target.concentration_spell_id,
                is_concentrating=True,
            )
            concentration_check_result = check_concentration(
                conc_state,
                damage,
                con_score,
                proficiency_bonus,
                con_proficient,
            )
            if concentration_check_result.concentration_lost:
                target.concentrating = False
                target.concentration_spell_name = ""
                target.concentration_spell_id = ""
                self.log.append(
                    f"{target.name} loses concentration on {conc_state.spell_name}!"
                )
                self.log.append(
                    f"  Concentration check: {concentration_check_result.reason}"
                )

        crit_label = "CRITICAL HIT! " if critical else ""
        description = (
            f"{crit_label}{attacker.name} hits {target.name} with {attack.name} "
            f"for {damage} {attack.damage_type} damage "
            f"(rolled {attack_total} vs AC {effective_ac}). "
            f"{target.name} has {remaining} HP remaining.{cover_note}{env_note}"
        )

        # Add concentration info to description
        if concentration_check_result and concentration_check_result.concentration_lost:
            description += f" {target.name} lost concentration!"

        if not target.is_alive:
            description += f" {target.name} is defeated!"
            self.log.append(description)

        return AttackResult(
            attack_total=attack_total,
            hit=True,
            critical=critical,
            critical_miss=False,
            damage=damage,
            target_remaining_hp=remaining,
            description=description,
            concentration_check=concentration_check_result,
        )

    def to_dict(self) -> dict:
        return {
            "combatants": [c.to_dict() for c in self.combatants],
            "turn_order_ids": [c.id for c in self.turn_order],
            "current_turn_index": self.current_turn_index,
            "round_number": self.round_number,
            "started": self.started,
            "log": list(self.log),
            "help_advantage_targets": list(self.help_advantage_targets),
            "lair_actions": [dict(a) for a in self.lair_actions],
            "lair_last_fired_round": self.lair_last_fired_round,
            "environment": self.environment.to_dict() if self.environment else None,
            "battlemap": self.battlemap.to_dict() if self.battlemap else None,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Encounter":
        combatants = [Combatant.from_dict(c) for c in data.get("combatants", [])]
        encounter = cls(combatants=combatants)
        # Rebuild turn order using stored ids to preserve initiative order.
        order_ids = data.get("turn_order_ids", [])
        by_id = {c.id: c for c in combatants}
        encounter.turn_order = [by_id[i] for i in order_ids if i in by_id]
        encounter.current_turn_index = data.get("current_turn_index", 0)
        encounter.round_number = data.get("round_number", 0)
        encounter.started = data.get("started", False)
        encounter.log = list(data.get("log", []))
        encounter.help_advantage_targets = list(data.get("help_advantage_targets", []))
        encounter.lair_actions = list(data.get("lair_actions", []))
        encounter.lair_last_fired_round = data.get("lair_last_fired_round")
        env_data = data.get("environment")
        if env_data:
            encounter.environment = environment_mod.Environment.from_dict(env_data)
        bm_data = data.get("battlemap")
        if isinstance(bm_data, dict):
            encounter.battlemap = battlemap_mod.BattleMap.from_dict(bm_data)
        return encounter
