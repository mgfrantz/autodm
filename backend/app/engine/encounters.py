"""
Encounter Difficulty / CR Balancing engine.

Implements DnD 5e encounter building rules:
- Challenge Rating (CR) to XP conversion
- XP budget thresholds per level (easy/medium/hard/deadly)
- Encounter difficulty calculation
- Multipliers for groups of enemies
- Recommendations for enemy counts based on party level

This engine is pure (no DB, no LLM) and fully unit-testable.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


# Import damage modifiers for enemy stat blocks
from app.engine import damage_types as dt_mod


# CR to XP mapping (DnD 5e DMG, page 274)
# Fractional CRs are represented as decimals
CR_TO_XP = {
    0: 10,
    1/8: 25,
    1/4: 50,
    1/2: 100,
    1: 200,
    2: 450,
    3: 700,
    4: 1100,
    5: 1800,
    6: 2300,
    7: 2900,
    8: 3900,
    9: 5000,
    10: 5900,
    11: 7200,
    12: 8400,
    13: 10000,
    14: 11500,
    15: 13000,
    16: 15000,
    17: 18000,
    18: 20000,
    19: 22000,
    20: 25000,
    21: 33000,
    22: 41000,
    23: 50000,
    24: 62000,
    25: 75000,
    26: 90000,
    27: 105000,
    28: 120000,
    29: 135000,
    30: 155000,
}


def cr_to_xp(cr: float) -> int:
    """Convert Challenge Rating to XP value."""
    # Normalize fractional CRs to match dictionary keys
    if cr in CR_TO_XP:
        return CR_TO_XP[cr]
    # For CRs not in our table (shouldn't happen with valid 5e monsters),
    # approximate using linear interpolation between known values
    sorted_crs = sorted(CR_TO_XP.keys())
    if cr <= sorted_crs[0]:
        return CR_TO_XP[sorted_crs[0]]
    if cr >= sorted_crs[-1]:
        return CR_TO_XP[sorted_crs[-1]]
    
    # Find the bracket and interpolate
    for i in range(len(sorted_crs) - 1):
        if sorted_crs[i] <= cr <= sorted_crs[i + 1]:
            lower_cr = sorted_crs[i]
            upper_cr = sorted_crs[i + 1]
            lower_xp = CR_TO_XP[lower_cr]
            upper_xp = CR_TO_XP[upper_cr]
            # Linear interpolation
            ratio = (cr - lower_cr) / (upper_cr - lower_cr) if upper_cr != lower_cr else 0
            return int(lower_xp + ratio * (upper_xp - lower_xp))
    
    return 0


# XP thresholds per character level (DnD 5e DMG, page 82)
# Columns: [Easy, Medium, Hard, Deadly]
XP_THRESHOLDS = {
    1: [25, 50, 75, 100],
    2: [50, 100, 150, 200],
    3: [75, 150, 225, 400],
    4: [125, 250, 375, 500],
    5: [250, 500, 750, 1100],
    6: [300, 600, 900, 1400],
    7: [350, 750, 1100, 1700],
    8: [450, 900, 1400, 2100],
    9: [550, 1100, 1600, 2400],
    10: [600, 1200, 1900, 2800],
    11: [800, 1600, 2400, 3600],
    12: [1000, 2000, 3000, 4500],
    13: [1100, 2200, 3400, 5100],
    14: [1250, 2500, 3800, 5700],
    15: [1400, 2800, 4300, 6400],
    16: [1600, 3200, 4800, 7200],
    17: [2000, 3900, 5900, 8800],
    18: [2100, 4200, 6300, 9500],
    19: [2400, 4900, 7300, 10900],
    20: [2800, 5700, 8500, 12700],
}


# Multipliers for groups of enemies (DnD 5e DMG, page 82)
# Adjusted XP = Sum of individual XP × Multiplier
GROUP_MULTIPLIERS = {
    1: 1.0,
    2: 1.5,
    3: 2.0,
    4: 2.0,
    5: 2.5,
    6: 2.5,
    7: 3.0,
    8: 3.0,
    9: 3.5,
    10: 3.5,
    11: 4.0,
    12: 4.0,
    13: 4.5,
    14: 4.5,
    15: 5.0,
}


def get_group_multiplier(num_enemies: int) -> float:
    """Get the XP multiplier for a group of enemies."""
    if num_enemies <= 0:
        return 1.0
    if num_enemies >= 15:
        return 5.0  # Cap at the highest multiplier
    return GROUP_MULTIPLIERS.get(num_enemies, 1.0)


def calculate_party_xp_budget(
    party_levels: list[int],
    difficulty: str = "medium"
) -> int:
    """Calculate the total XP budget for a party at a given difficulty.
    
    Args:
        party_levels: List of each party member's level
        difficulty: One of "easy", "medium", "hard", "deadly"
    
    Returns:
        Total XP budget for the encounter
    """
    difficulty = difficulty.lower()
    difficulty_index = {
        "easy": 0,
        "medium": 1,
        "hard": 2,
        "deadly": 3,
    }.get(difficulty, 1)
    
    total_budget = 0
    for level in party_levels:
        if level in XP_THRESHOLDS:
            total_budget += XP_THRESHOLDS[level][difficulty_index]
    
    return total_budget


@dataclass
class EnemyTemplate:
    """A monster or enemy template with its CR and basic stats."""
    name: str
    cr: float
    xp_value: int = field(init=False)
    armor_class: int = 10
    hp: int = 10
    attack_bonus: int = 0
    damage_dice: str = "1d6"
    # Damage-type modifiers (resistance/immunity/vulnerability). Expressed as
    # serialized DamageModifier dicts for compatibility with combat API.
    damage_modifiers: list[dict] = field(default_factory=list)

    def __post_init__(self):
        self.xp_value = cr_to_xp(self.cr)

    def to_dict(self) -> dict:
        """Convert to dictionary for combat API."""
        return {
            "name": self.name,
            "max_hp": self.hp,
            "armor_class": self.armor_class,
            "initiative_bonus": 0,
            "speed": 30,
            "damage_modifiers": list(self.damage_modifiers),
            "attacks": [
                {
                    "name": f"{self.name} Attack",
                    "attack_bonus": self.attack_bonus,
                    "damage_dice_count": 1,
                    "damage_dice_sides": 6,  # Simplified; would parse from damage_dice
                    "damage_bonus": 0,
                    "damage_type": "slashing",
                }
            ],
        }


@dataclass
class EncounterBudget:
    """The calculated XP budget and recommendations for an encounter."""
    total_budget: int
    easy_budget: int
    medium_budget: int
    hard_budget: int
    deadly_budget: int
    party_size: int
    party_level: int  # Average level
    recommended_enemies: dict[str, list[int]] = field(default_factory=dict)
    # Maps difficulty to list of (count, enemy_name) tuples
    
    def to_dict(self) -> dict:
        return {
            "total_budget": self.total_budget,
            "easy_budget": self.easy_budget,
            "medium_budget": self.medium_budget,
            "hard_budget": self.hard_budget,
            "deadly_budget": self.deadly_budget,
            "party_size": self.party_size,
            "party_level": self.party_level,
            "recommended_enemies": self.recommended_enemies,
        }


@dataclass
class EncounterDifficulty:
    """Analysis of an encounter's difficulty."""
    difficulty: str  # "easy", "medium", "hard", "deadly", "impossible"
    adjusted_xp: int
    raw_xp: int
    xp_budget: int
    party_size: int
    party_level: int
    multiplier: float
    description: str
    
    def to_dict(self) -> dict:
        return {
            "difficulty": self.difficulty,
            "adjusted_xp": self.adjusted_xp,
            "raw_xp": self.raw_xp,
            "xp_budget": self.xp_budget,
            "party_size": self.party_size,
            "party_level": self.party_level,
            "multiplier": self.multiplier,
            "description": self.description,
        }


def calculate_encounter_difficulty(
    enemies: list[dict],
    party_levels: list[int],
    target_difficulty: str = "medium"
) -> EncounterDifficulty:
    """Calculate the difficulty of an encounter.
    
    Args:
        enemies: List of enemy dicts, each with 'cr' and optionally 'name'
        party_levels: List of party member levels
        target_difficulty: The difficulty we're comparing against ("medium" by default)
    
    Returns:
        EncounterDifficulty analysis
    """
    if not enemies:
        return EncounterDifficulty(
            difficulty="trivial",
            adjusted_xp=0,
            raw_xp=0,
            xp_budget=0,
            party_size=len(party_levels),
            party_level=sum(party_levels) // len(party_levels) if party_levels else 1,
            multiplier=1.0,
            description="No enemies - not an encounter.",
        )
    
    # Calculate raw XP sum
    raw_xp = 0
    for enemy in enemies:
        cr = enemy.get("cr", 0)
        raw_xp += cr_to_xp(cr)
    
    # Apply group multiplier
    multiplier = get_group_multiplier(len(enemies))
    adjusted_xp = int(raw_xp * multiplier)
    
    # Get party info
    party_size = len(party_levels)
    party_level = sum(party_levels) // party_size if party_levels else 1
    
    # Get XP budgets for each difficulty
    budgets = {
        "easy": calculate_party_xp_budget(party_levels, "easy"),
        "medium": calculate_party_xp_budget(party_levels, "medium"),
        "hard": calculate_party_xp_budget(party_levels, "hard"),
        "deadly": calculate_party_xp_budget(party_levels, "deadly"),
    }
    
    # Determine difficulty
    difficulty = "unknown"
    target_budget = budgets.get(target_difficulty, budgets["medium"])
    
    if adjusted_xp <= budgets["easy"]:
        difficulty = "easy"
    elif adjusted_xp <= budgets["medium"]:
        difficulty = "medium"
    elif adjusted_xp <= budgets["hard"]:
        difficulty = "hard"
    elif adjusted_xp <= budgets["deadly"]:
        difficulty = "deadly"
    else:
        difficulty = "impossible"
    
    # Build description
    enemy_names = [e.get("name", f"CR {e.get('cr', 0)}") for e in enemies]
    enemies_str = ", ".join(enemy_names[:3])
    if len(enemy_names) > 3:
        enemies_str += f" and {len(enemy_names) - 3} more"
    
    description = (
        f"A party of {party_size} level {party_level} adventurers "
        f"faces {enemies_str}. "
        f"Raw XP: {raw_xp}, Adjusted XP (×{multiplier}): {adjusted_xp}. "
        f"This is a {difficulty.upper()} encounter "
        f"(budget for {target_difficulty}: {target_budget} XP)."
    )
    
    return EncounterDifficulty(
        difficulty=difficulty,
        adjusted_xp=adjusted_xp,
        raw_xp=raw_xp,
        xp_budget=target_budget,
        party_size=party_size,
        party_level=party_level,
        multiplier=multiplier,
        description=description,
    )


def build_encounter_budget(
    party_levels: list[int],
    difficulty: str = "medium"
) -> EncounterBudget:
    """Build an encounter budget with recommendations for enemy counts.
    
    Args:
        party_levels: List of party member levels
        difficulty: The target difficulty ("easy", "medium", "hard", "deadly")
    
    Returns:
        EncounterBudget with recommendations
    """
    party_size = len(party_levels)
    party_level = sum(party_levels) // party_size if party_levels else 1
    
    # Calculate budgets for all difficulties
    easy_budget = calculate_party_xp_budget(party_levels, "easy")
    medium_budget = calculate_party_xp_budget(party_levels, "medium")
    hard_budget = calculate_party_xp_budget(party_levels, "hard")
    deadly_budget = calculate_party_xp_budget(party_levels, "deadly")
    
    total_budget = calculate_party_xp_budget(party_levels, difficulty)
    
    # Build recommendations
    recommendations = {
        "easy": _recommend_enemies(easy_budget, party_level),
        "medium": _recommend_enemies(medium_budget, party_level),
        "hard": _recommend_enemies(hard_budget, party_level),
        "deadly": _recommend_enemies(deadly_budget, party_level),
    }
    
    return EncounterBudget(
        total_budget=total_budget,
        easy_budget=easy_budget,
        medium_budget=medium_budget,
        hard_budget=hard_budget,
        deadly_budget=deadly_budget,
        party_size=party_size,
        party_level=party_level,
        recommended_enemies=recommendations,
    )


def _recommend_enemies(budget: int, party_level: int) -> list[int]:
    """Generate recommendations for enemy counts at various CRs.
    
    Returns a list where index i represents how many enemies of CR i can fit.
    CRs are: 0, 1/8, 1/4, 1/2, 1, 2, 3, 4, 5, 6, 7, 8+
    """
    # Simplified: recommend a mix of enemies at different CRs
    # For now, just recommend a single CR level that fits
    recommendations = []
    
    # CRs that are reasonable for this party level (±2 levels)
    min_cr = max(0, party_level - 3)
    max_cr = min(party_level + 2, 8)
    
    for cr in [0, 1/8, 1/4, 1/2, 1, 2, 3, 4, 5, 6, 7, 8]:
        if cr < min_cr or cr > max_cr:
            recommendations.append(0)
            continue
        
        xp_per_enemy = cr_to_xp(cr)
        if xp_per_enemy == 0:
            recommendations.append(0)
            continue
        
        # Try to fit 1-5 enemies, accounting for multiplier
        best_count = 0
        for count in range(1, 6):
            raw_xp = xp_per_enemy * count
            multiplier = get_group_multiplier(count)
            adjusted_xp = int(raw_xp * multiplier)
            
            if adjusted_xp <= budget:
                best_count = count
            else:
                break
        
        recommendations.append(best_count)
    
    return recommendations


# Common enemy templates for quick reference
COMMON_ENEMIES = {
    # CR 0 (10 XP)
    "Crate": EnemyTemplate(name="Crate", cr=0, armor_class=10, hp=5, attack_bonus=0),
    "Rat": EnemyTemplate(name="Rat", cr=0, armor_class=10, hp=1, attack_bonus=0),
    "Commoner": EnemyTemplate(name="Commoner", cr=0, armor_class=10, hp=4, attack_bonus=2),

    # CR 1/8 (25 XP)
    "Goblin": EnemyTemplate(name="Goblin", cr=1/8, armor_class=15, hp=7, attack_bonus=4),
    "Skeleton": EnemyTemplate(
        name="Skeleton",
        cr=1/8,
        armor_class=13,
        hp=13,
        attack_bonus=4,
        damage_modifiers=[dt_mod.immune("poison").to_dict()],
    ),
    "Bat": EnemyTemplate(name="Bat", cr=1/8, armor_class=12, hp=1, attack_bonus=0),
    "Cat": EnemyTemplate(name="Cat", cr=1/8, armor_class=12, hp=2, attack_bonus=0),
    "Crawling Claw": EnemyTemplate(name="Crawling Claw", cr=1/8, armor_class=12, hp=3, attack_bonus=4),

    # CR 1/4 (50 XP)
    "Giant Rat": EnemyTemplate(name="Giant Rat", cr=1/4, armor_class=12, hp=7, attack_bonus=4),
    "Kobold": EnemyTemplate(name="Kobold", cr=1/4, armor_class=12, hp=5, attack_bonus=4),
    "Giant Centipede": EnemyTemplate(name="Giant Centipede", cr=1/4, armor_class=13, hp=2, attack_bonus=2),
    "Flying Snake": EnemyTemplate(name="Flying Snake", cr=1/4, armor_class=14, hp=5, attack_bonus=4),
    "Stirge": EnemyTemplate(name="Stirge", cr=1/4, armor_class=14, hp=2, attack_bonus=5),

    # CR 1/2 (100 XP)
    "Bandit": EnemyTemplate(name="Bandit", cr=1/2, armor_class=12, hp=11, attack_bonus=3),
    "Giant Wolf Spider": EnemyTemplate(name="Giant Wolf Spider", cr=1/2, armor_class=13, hp=26, attack_bonus=4),
    "Giant Poisonous Snake": EnemyTemplate(name="Giant Poisonous Snake", cr=1/2, armor_class=14, hp=11, attack_bonus=6),
    "Skeleton Warrior": EnemyTemplate(name="Skeleton Warrior", cr=1/2, armor_class=13, hp=20, attack_bonus=4),
    "Swarm of Bats": EnemyTemplate(name="Swarm of Bats", cr=1/2, armor_class=12, hp=22, attack_bonus=4),
    "Swarm of Rats": EnemyTemplate(name="Swarm of Rats", cr=1/2, armor_class=12, hp=18, attack_bonus=4),
    # Orc (MM p.246) & Gnoll (MM p.163) — iconic humanoid staples; were glaring registry gaps.
    "Orc": EnemyTemplate(name="Orc", cr=1/2, armor_class=13, hp=15, attack_bonus=5),
    "Gnoll": EnemyTemplate(name="Gnoll", cr=1/2, armor_class=15, hp=22, attack_bonus=4),

    # CR 1 (200 XP)
    "Bugbear": EnemyTemplate(name="Bugbear", cr=1, armor_class=16, hp=27, attack_bonus=4),
    "Dire Wolf": EnemyTemplate(name="Dire Wolf", cr=1, armor_class=14, hp=37, attack_bonus=5),
    "Giant Boar": EnemyTemplate(name="Giant Boar", cr=1, armor_class=12, hp=42, attack_bonus=6),
    "Giant Spider": EnemyTemplate(name="Giant Spider", cr=1, armor_class=14, hp=26, attack_bonus=5),
    "Goblin Boss": EnemyTemplate(name="Goblin Boss", cr=1, armor_class=17, hp=21, attack_bonus=4),
    "Hobgoblin": EnemyTemplate(name="Hobgoblin", cr=1, armor_class=18, hp=11, attack_bonus=3),
    "Pteranodon": EnemyTemplate(name="Pteranodon", cr=1, armor_class=13, hp=13, attack_bonus=3),
    "Zombie": EnemyTemplate(
        name="Zombie",
        cr=1,
        armor_class=8,
        hp=22,
        attack_bonus=3,
        damage_modifiers=[dt_mod.immune("poison").to_dict()],
    ),
    # Ghoul (MM p.148) & Specter (MM p.279) — iconic undead staples.
    "Ghoul": EnemyTemplate(
        name="Ghoul",
        cr=1,
        armor_class=12,
        hp=12,
        attack_bonus=2,
        damage_modifiers=[dt_mod.immune("poison").to_dict()],
    ),
    "Specter": EnemyTemplate(
        name="Specter",
        cr=1,
        armor_class=12,
        hp=22,
        attack_bonus=4,
        damage_modifiers=[
            dt_mod.immune("poison").to_dict(),
            dt_mod.resist_nonmagical_bps().to_dict(),
        ],
    ),

    # CR 2 (450 XP)
    "Ogre": EnemyTemplate(name="Ogre", cr=2, armor_class=11, hp=59, attack_bonus=7),
    "Gelatinous Cube": EnemyTemplate(
        name="Gelatinous Cube",
        cr=2,
        armor_class=6,
        hp=84,
        attack_bonus=4,
        damage_modifiers=[
            dt_mod.immune("poison").to_dict(),
            dt_mod.resist("acid").to_dict(),
        ],
    ),
    "Giant Ape": EnemyTemplate(name="Giant Ape", cr=2, armor_class=12, hp=76, attack_bonus=7),
    "Giant Constrictor Snake": EnemyTemplate(name="Giant Constrictor Snake", cr=2, armor_class=12, hp=60, attack_bonus=6),
    "Guard": EnemyTemplate(name="Guard", cr=2, armor_class=16, hp=11, attack_bonus=3),
    "Knight": EnemyTemplate(name="Knight", cr=2, armor_class=18, hp=52, attack_bonus=5),
    "Minotaur Skeleton": EnemyTemplate(
        name="Minotaur Skeleton",
        cr=2,
        armor_class=15,
        hp=67,
        attack_bonus=6,
        damage_modifiers=[dt_mod.immune("poison").to_dict()],
    ),
    "Pegasus": EnemyTemplate(name="Pegasus", cr=2, armor_class=12, hp=59, attack_bonus=5),
    "Phase Spider": EnemyTemplate(name="Phase Spider", cr=2, armor_class=15, hp=32, attack_bonus=4),
    "Saber-Toothed Tiger": EnemyTemplate(name="Saber-Toothed Tiger", cr=2, armor_class=12, hp=52, attack_bonus=6),
    # Mimic (MM p.220) — iconic trap-monster; immune to acid. Griffon (MM p.174).
    "Mimic": EnemyTemplate(
        name="Mimic",
        cr=2,
        armor_class=12,
        hp=58,
        attack_bonus=5,
        damage_modifiers=[dt_mod.immune("acid").to_dict()],
    ),
    "Griffon": EnemyTemplate(name="Griffon", cr=2, armor_class=12, hp=59, attack_bonus=5),

    # CR 3 (700 XP)
    "Werewolf": EnemyTemplate(
        name="Werewolf",
        cr=3,
        armor_class=12,
        hp=58,
        attack_bonus=4,
        damage_modifiers=[
            dt_mod.immune_nonmagical_bps(silver_bypasses=True).to_dict(),
        ],
    ),
    "Owlbear": EnemyTemplate(name="Owlbear", cr=3, armor_class=13, hp=59, attack_bonus=7),
    "Minotaur": EnemyTemplate(name="Minotaur", cr=3, armor_class=14, hp=76, attack_bonus=6),
    "Ankheg": EnemyTemplate(name="Ankheg", cr=3, armor_class=14, hp=39, attack_bonus=5),
    "Bugbear Chief": EnemyTemplate(name="Bugbear Chief", cr=3, armor_class=16, hp=65, attack_bonus=5),
    "Centaur": EnemyTemplate(name="Centaur", cr=3, armor_class=14, hp=49, attack_bonus=5),
    "Druid": EnemyTemplate(name="Druid", cr=3, armor_class=13, hp=27, attack_bonus=5),
    "Giant Scorpion": EnemyTemplate(name="Giant Scorpion", cr=3, armor_class=15, hp=52, attack_bonus=6),
    "Gargoyle": EnemyTemplate(name="Gargoyle", cr=3, armor_class=15, hp=52, attack_bonus=4),
    "Grick": EnemyTemplate(name="Grick", cr=3, armor_class=14, hp=27, attack_bonus=4),
    "Giant Vulture": EnemyTemplate(name="Giant Vulture", cr=3, armor_class=10, hp=30, attack_bonus=5),
    # Iconic CR 3 gap-fill: Displacer Beast (MM p.81), Manticore (MM p.213),
    # Hell Hound (MM p.182, immune fire), Doppelganger (MM p.82).
    "Displacer Beast": EnemyTemplate(name="Displacer Beast", cr=3, armor_class=13, hp=85, attack_bonus=6),
    "Manticore": EnemyTemplate(name="Manticore", cr=3, armor_class=14, hp=68, attack_bonus=5),
    "Hell Hound": EnemyTemplate(
        name="Hell Hound",
        cr=3,
        armor_class=15,
        hp=45,
        attack_bonus=5,
        damage_modifiers=[dt_mod.immune("fire").to_dict()],
    ),
    "Doppelganger": EnemyTemplate(name="Doppelganger", cr=3, armor_class=14, hp=52, attack_bonus=6),

    # CR 4 (1100 XP)
    "Young Red Dragon": EnemyTemplate(
        name="Young Red Dragon",
        cr=4,
        armor_class=18,
        hp=75,
        attack_bonus=7,
        damage_modifiers=[
            dt_mod.resist("fire").to_dict(),
        ],
    ),
    "Wight": EnemyTemplate(
        name="Wight",
        cr=4,
        armor_class=14,
        hp=45,
        attack_bonus=4,
        damage_modifiers=[
            dt_mod.immune("poison").to_dict(),
            dt_mod.resist_nonmagical_bps().to_dict(),
        ],
    ),
    "Basilisk": EnemyTemplate(name="Basilisk", cr=4, armor_class=15, hp=52, attack_bonus=5),
    "Blackguard": EnemyTemplate(name="Blackguard", cr=4, armor_class=18, hp=60, attack_bonus=7),
    "Bulette": EnemyTemplate(name="Bulette", cr=4, armor_class=17, hp=94, attack_bonus=7),
    "Carrion Crawler": EnemyTemplate(name="Carrion Crawler", cr=4, armor_class=13, hp=51, attack_bonus=4),
    "Chimera": EnemyTemplate(name="Chimera", cr=4, armor_class=14, hp=81, attack_bonus=6),
    "Gorgon": EnemyTemplate(name="Gorgon", cr=4, armor_class=19, hp=76, attack_bonus=7),
    "Hook Horror": EnemyTemplate(name="Hook Horror", cr=4, armor_class=15, hp=75, attack_bonus=6),
    "Ogre Zombie": EnemyTemplate(
        name="Ogre Zombie",
        cr=4,
        armor_class=8,
        hp=85,
        attack_bonus=7,
        damage_modifiers=[dt_mod.immune("poison").to_dict()],
    ),
    # Banshee (MM p.23, undead) & Ettin (MM p.132, two-headed giant).
    "Banshee": EnemyTemplate(
        name="Banshee",
        cr=4,
        armor_class=12,
        hp=58,
        attack_bonus=6,
        damage_modifiers=[
            dt_mod.immune("necrotic").to_dict(),
            dt_mod.immune("poison").to_dict(),
            dt_mod.resist_nonmagical_bps().to_dict(),
        ],
    ),
    "Ettin": EnemyTemplate(name="Ettin", cr=4, armor_class=13, hp=85, attack_bonus=7),

    # CR 5 (1800 XP)
    "Hill Giant": EnemyTemplate(name="Hill Giant", cr=5, armor_class=13, hp=105, attack_bonus=8),
    "Troll": EnemyTemplate(name="Troll", cr=5, armor_class=15, hp=84, attack_bonus=7),
    "Bandit Captain": EnemyTemplate(name="Bandit Captain", cr=5, armor_class=15, hp=65, attack_bonus=4),
    "Berbalang": EnemyTemplate(name="Berbalang", cr=5, armor_class=13, hp=75, attack_bonus=5),
    "Berserker": EnemyTemplate(name="Berserker", cr=5, armor_class=13, hp=67, attack_bonus=5),
    "Brown Bear": EnemyTemplate(name="Brown Bear", cr=5, armor_class=11, hp=34, attack_bonus=6),
    "Frost Giant": EnemyTemplate(name="Frost Giant", cr=5, armor_class=15, hp=126, attack_bonus=9),
    "Gladiator": EnemyTemplate(name="Gladiator", cr=5, armor_class=16, hp=112, attack_bonus=7),
    "Giant Hydra": EnemyTemplate(name="Giant Hydra", cr=5, armor_class=15, hp=76, attack_bonus=6),
    "Revenant": EnemyTemplate(
        name="Revenant",
        cr=5,
        armor_class=13,
        hp=82,
        attack_bonus=7,
        damage_modifiers=[
            dt_mod.immune("poison").to_dict(),
            dt_mod.resist_nonmagical_bps().to_dict(),
        ],
    ),
    # Iconic CR 5 gap-fill: Wraith (MM p.302, undead), Unicorn (MM p.293),
    # Water Elemental (MM p.125, immune poison / resist acid), Flesh Golem (MM p.169).
    "Wraith": EnemyTemplate(
        name="Wraith",
        cr=5,
        armor_class=13,
        hp=67,
        attack_bonus=6,
        damage_modifiers=[
            dt_mod.immune("cold").to_dict(),
            dt_mod.immune("necrotic").to_dict(),
            dt_mod.immune("poison").to_dict(),
            dt_mod.resist_nonmagical_bps().to_dict(),
        ],
    ),
    "Unicorn": EnemyTemplate(name="Unicorn", cr=5, armor_class=12, hp=67, attack_bonus=7),
    "Water Elemental": EnemyTemplate(
        name="Water Elemental",
        cr=5,
        armor_class=14,
        hp=114,
        attack_bonus=7,
        damage_modifiers=[
            dt_mod.immune("poison").to_dict(),
            dt_mod.resist("acid").to_dict(),
        ],
    ),
    "Flesh Golem": EnemyTemplate(
        name="Flesh Golem",
        cr=5,
        armor_class=9,
        hp=93,
        attack_bonus=7,
        damage_modifiers=[
            dt_mod.immune_nonmagical_bps().to_dict(),
            dt_mod.immune("lightning").to_dict(),
            dt_mod.immune("poison").to_dict(),
        ],
    ),

    # CR 6 (2300 XP)
    "Young Blue Dragon": EnemyTemplate(name="Young Blue Dragon", cr=6, armor_class=18, hp=110, attack_bonus=9),
    "Air Elemental": EnemyTemplate(name="Air Elemental", cr=6, armor_class=15, hp=90, attack_bonus=8),
    "Baby White Dragon": EnemyTemplate(
        name="Baby White Dragon",
        cr=6,
        armor_class=17,
        hp=99,
        attack_bonus=9,
        damage_modifiers=[
            dt_mod.immune("cold").to_dict(),
            dt_mod.vuln("fire").to_dict(),
        ],
    ),
    "Bearded Devil": EnemyTemplate(
        name="Bearded Devil",
        cr=6,
        armor_class=13,
        hp=52,
        attack_bonus=5,
        damage_modifiers=[
            dt_mod.immune("poison").to_dict(),
            dt_mod.resist_nonmagical_bps().to_dict(),
            dt_mod.resist("fire").to_dict(),
        ],
    ),
    "Dire Troll": EnemyTemplate(name="Dire Troll", cr=6, armor_class=15, hp=84, attack_bonus=7),
    "Drider": EnemyTemplate(name="Drider", cr=6, armor_class=16, hp=71, attack_bonus=7),
    "Earth Elemental": EnemyTemplate(name="Earth Elemental", cr=6, armor_class=17, hp=126, attack_bonus=8),
    "Fire Elemental": EnemyTemplate(
        name="Fire Elemental",
        cr=6,
        armor_class=13,
        hp=102,
        attack_bonus=7,
        damage_modifiers=[
            dt_mod.immune("fire").to_dict(),
            dt_mod.immune("poison").to_dict(),
            dt_mod.vuln("bludgeoning").to_dict(),
        ],
    ),
    "Gargoyle Protector": EnemyTemplate(name="Gargoyle Protector", cr=6, armor_class=15, hp=110, attack_bonus=6),
    # Wyvern (MM p.303) — iconic dragon-kin; venomous stinger. No damage immunities.
    "Wyvern": EnemyTemplate(name="Wyvern", cr=6, armor_class=13, hp=110, attack_bonus=7),

    # CR 7 (2900 XP)
    "Bodak": EnemyTemplate(name="Bodak", cr=7, armor_class=16, hp=72, attack_bonus=8),
    "Bone Devil": EnemyTemplate(name="Bone Devil", cr=7, armor_class=19, hp=100, attack_bonus=8),
    "Couatl": EnemyTemplate(name="Couatl", cr=7, armor_class=19, hp=97, attack_bonus=8),
    "Derro Savant": EnemyTemplate(name="Derro Savant", cr=7, armor_class=15, hp=70, attack_bonus=7),
    "Fire Giant": EnemyTemplate(name="Fire Giant", cr=7, armor_class=21, hp=162, attack_bonus=10),
    "Formorian": EnemyTemplate(name="Formorian", cr=7, armor_class=17, hp=170, attack_bonus=9),
    "Gargoyle Sentinel": EnemyTemplate(name="Gargoyle Sentinel", cr=7, armor_class=17, hp=137, attack_bonus=7),
    "Ghost": EnemyTemplate(
        name="Ghost",
        cr=7,
        armor_class=11,
        hp=45,
        attack_bonus=6,
        damage_modifiers=[
            dt_mod.immune("poison").to_dict(),
            dt_mod.immune("necrotic").to_dict(),
            dt_mod.resist("acid").to_dict(),
            dt_mod.resist("cold").to_dict(),
            dt_mod.resist("fire").to_dict(),
            dt_mod.resist("lightning").to_dict(),
            dt_mod.resist("thunder").to_dict(),
        ],
    ),
    "Giant Octopus": EnemyTemplate(name="Giant Octopus", cr=7, armor_class=11, hp=52, attack_bonus=6),
    # Mind Flayer / Illithid (MM p.221) — iconic aberration; was a glaring registry gap.
    "Mind Flayer": EnemyTemplate(name="Mind Flayer", cr=7, armor_class=15, hp=71, attack_bonus=7),

    # CR 8 (3900 XP)
    "Adult Brass Dragon": EnemyTemplate(name="Adult Brass Dragon", cr=8, armor_class=19, hp=172, attack_bonus=10),
    "Devourer": EnemyTemplate(name="Devourer", cr=8, armor_class=16, hp=141, attack_bonus=10),
    "Glabrezu": EnemyTemplate(name="Glabrezu", cr=8, armor_class=16, hp=157, attack_bonus=9),
    "Hezrou": EnemyTemplate(name="Hezrou", cr=8, armor_class=19, hp=136, attack_bonus=7),
    "Medusa": EnemyTemplate(name="Medusa", cr=8, armor_class=15, hp=127, attack_bonus=5),
    "Minotaur King": EnemyTemplate(name="Minotaur King", cr=8, armor_class=18, hp=161, attack_bonus=9),
    "Shadow Demon": EnemyTemplate(name="Shadow Demon", cr=8, armor_class=16, hp=66, attack_bonus=7),
    "Veteran Knight": EnemyTemplate(name="Veteran Knight", cr=8, armor_class=18, hp=112, attack_bonus=9),
    "Young Copper Dragon": EnemyTemplate(name="Young Copper Dragon", cr=8, armor_class=16, hp=119, attack_bonus=8),

    # CR 9 (5000 XP)
    "Adult Green Dragon": EnemyTemplate(name="Adult Green Dragon", cr=9, armor_class=19, hp=178, attack_bonus=11),
    "Ancient Bronze Dragon": EnemyTemplate(name="Ancient Bronze Dragon", cr=9, armor_class=22, hp=212, attack_bonus=12),
    "Bone Devil Commander": EnemyTemplate(name="Bone Devil Commander", cr=9, armor_class=20, hp=130, attack_bonus=9),
    "Cloud Giant": EnemyTemplate(name="Cloud Giant", cr=9, armor_class=14, hp=200, attack_bonus=11),
    "Djinni": EnemyTemplate(name="Djinni", cr=9, armor_class=17, hp=161, attack_bonus=10),
    "Efreeti": EnemyTemplate(name="Efreeti", cr=9, armor_class=15, hp=200, attack_bonus=11),
    "Frost Giant King": EnemyTemplate(name="Frost Giant King", cr=9, armor_class=18, hp=189, attack_bonus=11),
    "Giant Skeleton Lord": EnemyTemplate(name="Giant Skeleton Lord", cr=9, armor_class=15, hp=135, attack_bonus=9),
    "Hydra": EnemyTemplate(name="Hydra", cr=9, armor_class=15, hp=119, attack_bonus=8),
    "Stone Giant": EnemyTemplate(name="Stone Giant", cr=9, armor_class=17, hp=126, attack_bonus=10),
    # Clay Golem (MM p.168, construct) & Treant (MM p.289, plant) — iconic CR 9 gap-fill.
    "Clay Golem": EnemyTemplate(
        name="Clay Golem",
        cr=9,
        armor_class=14,
        hp=133,
        attack_bonus=9,
        damage_modifiers=[
            dt_mod.immune_nonmagical_bps().to_dict(),
            dt_mod.immune("acid").to_dict(),
            dt_mod.immune("poison").to_dict(),
        ],
    ),
    "Treant": EnemyTemplate(name="Treant", cr=9, armor_class=13, hp=138, attack_bonus=10),

    # CR 10 (5900 XP)
    "Young Gold Dragon": EnemyTemplate(name="Young Gold Dragon", cr=10, armor_class=19, hp=178, attack_bonus=10),
    "Adult Copper Dragon": EnemyTemplate(name="Adult Copper Dragon", cr=10, armor_class=17, hp=212, attack_bonus=11),
    "Babau": EnemyTemplate(name="Babau", cr=10, armor_class=16, hp=82, attack_bonus=7),
    "Barbed Devil": EnemyTemplate(name="Barbed Devil", cr=10, armor_class=15, hp=110, attack_bonus=6),
    "Copper Dragon Wyrmling": EnemyTemplate(name="Copper Dragon Wyrmling", cr=10, armor_class=17, hp=135, attack_bonus=9),
    "Kraken Spawn": EnemyTemplate(name="Kraken Spawn", cr=10, armor_class=18, hp=157, attack_bonus=10),
    "Marilith": EnemyTemplate(name="Marilith", cr=10, armor_class=18, hp=189, attack_bonus=9),
    # Aboleth (MM p.13, iconic aberration) & Stone Golem (MM p.170, construct).
    "Aboleth": EnemyTemplate(name="Aboleth", cr=10, armor_class=17, hp=135, attack_bonus=9),
    "Stone Golem": EnemyTemplate(
        name="Stone Golem",
        cr=10,
        armor_class=17,
        hp=178,
        attack_bonus=10,
        damage_modifiers=[
            dt_mod.immune_nonmagical_bps().to_dict(),
            dt_mod.immune("poison").to_dict(),
            dt_mod.immune("psychic").to_dict(),
        ],
    ),

    # CR 11-30 (7200 XP and up — high-tier solo threats for parties 15-20).
    # Fills the registry's previously empty CR 11-30 band. CRs follow the
    # Monster Manual for the iconic entries; HP/AC/attack_bonus are
    # tier-appropriate defensive/offensive baselines (cf. DMG p.274 CR table).
    # CR 11 (7200 XP)
    "Dao": EnemyTemplate(name="Dao", cr=11, armor_class=18, hp=120, attack_bonus=9),
    "Gynosphinx": EnemyTemplate(name="Gynosphinx", cr=11, armor_class=17, hp=136, attack_bonus=8),
    # Behir previously misfiled at cr=6 (MM p.25 canonical CR 11). Its AC (17)
    # and HP (168) were already MM-canonical; only the CR was wrong, so the CR 11
    # band was missing an iconic monster while CR 6 was over-populated. Same
    # correction pattern as the 5 CR-corrections already shipped (canonical AC +
    # canonical HP, only CR wrong). No damage immunities in MM.
    "Behir": EnemyTemplate(name="Behir", cr=11, armor_class=17, hp=168, attack_bonus=7),
    # Remorhaz (MM p.249) — arctic monstrosity; immune to cold (its body heat
    # melts ice, but its hide is cold-resistant). Canonical CR 11.
    "Remorhaz": EnemyTemplate(
        name="Remorhaz",
        cr=11,
        armor_class=19,
        hp=162,
        attack_bonus=7,
        damage_modifiers=[dt_mod.immune("cold").to_dict()],
    ),
    # Roc (MM p.247) — Gargantuan bird of prey. Canonical CR 11, no damage
    # immunities. The largest mundane flier in the Monster Manual.
    "Roc": EnemyTemplate(name="Roc", cr=11, armor_class=16, hp=149, attack_bonus=7),

    # CR 12 (8400 XP)
    "Erinyes": EnemyTemplate(
        name="Erinyes",
        cr=12,
        armor_class=18,
        hp=153,
        attack_bonus=9,
        damage_modifiers=[dt_mod.resist_nonmagical_bps().to_dict()],
    ),
    # Arcanaloth (Yugoloth, MM p.308) — fiendish sorcerer-scholar. Canonical
    # CR 12. Yugoloths resist nonmagical BPS (MM "Invulnerable" trait group).
    "Arcanaloth": EnemyTemplate(
        name="Arcanaloth",
        cr=12,
        armor_class=19,
        hp=104,
        attack_bonus=7,
        damage_modifiers=[dt_mod.resist_nonmagical_bps().to_dict()],
    ),

    # CR 13 (10000 XP)
    "Beholder": EnemyTemplate(name="Beholder", cr=13, armor_class=18, hp=180, attack_bonus=5),
    "Storm Giant": EnemyTemplate(name="Storm Giant", cr=13, armor_class=16, hp=230, attack_bonus=12),
    "Rakshasa": EnemyTemplate(
        name="Rakshasa",
        cr=13,
        armor_class=16,
        hp=84,
        attack_bonus=6,
        damage_modifiers=[dt_mod.immune_nonmagical_bps().to_dict()],
    ),
    "Vampire": EnemyTemplate(
        name="Vampire",
        cr=13,
        armor_class=16,
        hp=144,
        attack_bonus=7,
        damage_modifiers=[
            dt_mod.immune("necrotic").to_dict(),
            dt_mod.immune("poison").to_dict(),
            dt_mod.resist_nonmagical_bps().to_dict(),
        ],
    ),
    # Adult White Dragon (MM p.101) — canonical CR 13. The chromatic dragon of
    # cold regions; immune to cold (its breath element), matching the existing
    # Adult Black/Blue/Red/Gold/Silver convention (single breath-element immunity).
    "Adult White Dragon": EnemyTemplate(
        name="Adult White Dragon",
        cr=13,
        armor_class=18,
        hp=184,
        attack_bonus=7,
        damage_modifiers=[dt_mod.immune("cold").to_dict()],
    ),

    # CR 14 (11500 XP) — iconic canonical monsters that were previously misfiled
    # at lower CRs (Adult Black Dragon cr=7, Ice Devil cr=8, Nalfeshnee cr=10).
    # Their AC already matched MM canonical; the CR (and HP for Adult Black
    # Dragon / Nalfeshnee) was wrong, so xp_value, get_enemies_by_cr(14), and
    # encounter-difficulty math were all off and the CR 14 band was empty.
    # Corrected to MM canonical CR 14 (MM p.88 / p.80 / p.56). Canonical
    # damage immunities added (each chromatic dragon is immune to its breath
    # element; devils/demons to fire/cold/poison per MM).
    "Adult Black Dragon": EnemyTemplate(
        name="Adult Black Dragon",
        cr=14,
        armor_class=19,
        hp=195,
        attack_bonus=10,
        damage_modifiers=[dt_mod.immune("acid").to_dict()],
    ),
    "Ice Devil": EnemyTemplate(
        name="Ice Devil",
        cr=14,
        armor_class=18,
        hp=180,
        attack_bonus=8,
        damage_modifiers=[
            dt_mod.immune("cold").to_dict(),
            dt_mod.immune("poison").to_dict(),
        ],
    ),
    "Nalfeshnee": EnemyTemplate(
        name="Nalfeshnee",
        cr=14,
        armor_class=18,
        hp=184,
        attack_bonus=10,
        damage_modifiers=[
            dt_mod.immune("fire").to_dict(),
            dt_mod.immune("poison").to_dict(),
        ],
    ),

    # CR 15 (13000 XP) — Mummy Lord previously misfiled at cr=10. AC/HP were
    # already MM-canonical; CR corrected to 15 (MM p.227). Canonical undead
    # immunities (necrotic + poison) added for consistency.
    "Mummy Lord": EnemyTemplate(
        name="Mummy Lord",
        cr=15,
        armor_class=17,
        hp=97,
        attack_bonus=7,
        damage_modifiers=[
            dt_mod.immune("necrotic").to_dict(),
            dt_mod.immune("poison").to_dict(),
        ],
    ),
    # Adult Bronze Dragon (MM p.108) — canonical CR 15. Metallic dragon of
    # coastal waters; immune to lightning (breath weapon). Bronze and Green are
    # the two canonical CR 15 dragons; both now present.
    "Adult Bronze Dragon": EnemyTemplate(
        name="Adult Bronze Dragon",
        cr=15,
        armor_class=19,
        hp=212,
        attack_bonus=8,
        damage_modifiers=[dt_mod.immune("lightning").to_dict()],
    ),
    # Purple Worm (MM p.255) — iconic Gargantuan monstrosity; fills a notable CR 15 gap.
    "Purple Worm": EnemyTemplate(name="Purple Worm", cr=15, armor_class=18, hp=247, attack_bonus=14),

    # CR 16 (15000 XP)
    "Adult Blue Dragon": EnemyTemplate(
        name="Adult Blue Dragon",
        cr=16,
        armor_class=19,
        hp=243,
        attack_bonus=12,
        damage_modifiers=[dt_mod.immune("lightning").to_dict()],
    ),
    "Adult Silver Dragon": EnemyTemplate(
        name="Adult Silver Dragon",
        cr=16,
        armor_class=19,
        hp=290,
        attack_bonus=12,
        damage_modifiers=[dt_mod.immune("cold").to_dict()],
    ),
    # Iron Golem (MM p.170) — apex construct; completes the golem family (Flesh/Clay/Stone/Iron).
    "Iron Golem": EnemyTemplate(
        name="Iron Golem",
        cr=16,
        armor_class=19,
        hp=210,
        attack_bonus=12,
        damage_modifiers=[
            dt_mod.immune_nonmagical_bps().to_dict(),
            dt_mod.immune("fire").to_dict(),
            dt_mod.immune("poison").to_dict(),
        ],
    ),

    # CR 17 (18000 XP)
    "Adult Red Dragon": EnemyTemplate(
        name="Adult Red Dragon",
        cr=17,
        armor_class=19,
        hp=297,
        attack_bonus=14,
        damage_modifiers=[dt_mod.immune("fire").to_dict()],
    ),
    "Adult Gold Dragon": EnemyTemplate(
        name="Adult Gold Dragon",
        cr=17,
        armor_class=19,
        hp=297,
        attack_bonus=14,
        damage_modifiers=[dt_mod.immune("fire").to_dict()],
    ),

    # CR 19 (22000 XP)
    "Balor": EnemyTemplate(
        name="Balor",
        cr=19,
        armor_class=19,
        hp=262,
        attack_bonus=14,
        damage_modifiers=[
            dt_mod.immune("fire").to_dict(),
            dt_mod.immune("poison").to_dict(),
        ],
    ),

    # CR 20 (25000 XP)
    "Pit Fiend": EnemyTemplate(
        name="Pit Fiend",
        cr=20,
        armor_class=19,
        hp=300,
        attack_bonus=14,
        damage_modifiers=[
            dt_mod.immune("fire").to_dict(),
            dt_mod.immune("poison").to_dict(),
            dt_mod.resist_nonmagical_bps().to_dict(),
        ],
    ),
    "Ancient White Dragon": EnemyTemplate(
        name="Ancient White Dragon",
        cr=20,
        armor_class=20,
        hp=333,
        attack_bonus=14,
        damage_modifiers=[dt_mod.immune("cold").to_dict()],
    ),

    # CR 21 (33000 XP) — Lich previously misfiled at cr=10. AC (17) and HP
    # (135) were already MM-canonical; only the CR was wrong. This also
    # resolves an inconsistency with engine/legendary.py, whose Lich boss
    # entry ("master necromancer") is already CR 21 — both registries now
    # agree. Canonical undead immunities (necrotic + poison) added (MM p.202).
    "Lich": EnemyTemplate(
        name="Lich",
        cr=21,
        armor_class=17,
        hp=135,
        attack_bonus=10,
        damage_modifiers=[
            dt_mod.immune("necrotic").to_dict(),
            dt_mod.immune("poison").to_dict(),
        ],
    ),
    # Solar (MM p.18) — canonical CR 21. The mightiest angel; low HP for the tier
    # (142) is canonical (defensive offsets: 150 ft fly, legendary resistances,
    # innate Healing Word, Slaying Longbow). Immune to radiant + poison per the
    # Angel trait (MM p.6). Mirrors the Lich's "canonical AC/HP at CR 21" shape.
    "Solar": EnemyTemplate(
        name="Solar",
        cr=21,
        armor_class=21,
        hp=142,
        attack_bonus=13,
        damage_modifiers=[
            dt_mod.immune("radiant").to_dict(),
            dt_mod.immune("poison").to_dict(),
        ],
    ),

    # CR 22 (41000 XP)
    "Ancient Red Dragon": EnemyTemplate(
        name="Ancient Red Dragon",
        cr=22,
        armor_class=22,
        hp=546,
        attack_bonus=17,
        damage_modifiers=[dt_mod.immune("fire").to_dict()],
    ),
    # Ancient Green Dragon (MM p.93) — canonical CR 22. The chromatic dragon of
    # forests & poison; immune to poison (its breath element). Joins Ancient Red
    # at CR 22; both canonical metallic & chromatic ancient variants now present
    # at every tier 13+.
    "Ancient Green Dragon": EnemyTemplate(
        name="Ancient Green Dragon",
        cr=22,
        armor_class=21,
        hp=385,
        attack_bonus=14,
        damage_modifiers=[dt_mod.immune("poison").to_dict()],
    ),

    # CR 23 (50000 XP) — previously the largest empty band between Ancient Red
    # (CR 22) and Ancient Gold (CR 24). Now populated with four canonical MM
    # titans: the two remaining ancient chromatic/metallic top-tier dragons, an
    # Empyrean, and (implicitly) the Kraken (left for a future content pass —
    # its stat block has unusual multi-attack resolution not yet modelled).
    # Ancient Blue Dragon (MM p.86) — immune to lightning (breath element).
    "Ancient Blue Dragon": EnemyTemplate(
        name="Ancient Blue Dragon",
        cr=23,
        armor_class=22,
        hp=367,
        attack_bonus=14,
        damage_modifiers=[dt_mod.immune("lightning").to_dict()],
    ),
    # Ancient Silver Dragon (MM p.117) — immune to cold (breath element). The
    # highest-HP metallic ancient dragon in the MM (487).
    "Ancient Silver Dragon": EnemyTemplate(
        name="Ancient Silver Dragon",
        cr=23,
        armor_class=23,
        hp=487,
        attack_bonus=15,
        damage_modifiers=[dt_mod.immune("cold").to_dict()],
    ),
    # Empyrean (MM p.130) — canonical CR 23 titan. Low HP for the tier (188) is
    # canonical — defensive offsets are Magic Resistance + legendary resistances
    # + innate spellcasting (Heal, Greater Restoration). Resistant to nonmagical
    # BPS per MM. Children of the gods.
    "Empyrean": EnemyTemplate(
        name="Empyrean",
        cr=23,
        armor_class=22,
        hp=188,
        attack_bonus=14,
        damage_modifiers=[dt_mod.resist_nonmagical_bps().to_dict()],
    ),

    # CR 24 (62000 XP)
    "Ancient Gold Dragon": EnemyTemplate(
        name="Ancient Gold Dragon",
        cr=24,
        armor_class=22,
        hp=546,
        attack_bonus=17,
        damage_modifiers=[dt_mod.immune("fire").to_dict()],
    ),

    # CR 30 (155000 XP)
    "Tarrasque": EnemyTemplate(
        name="Tarrasque",
        cr=30,
        armor_class=25,
        hp=676,
        attack_bonus=19,
        damage_modifiers=[
            dt_mod.immune("fire").to_dict(),
            dt_mod.immune("poison").to_dict(),
        ],
    ),
}


def get_enemy_template(name: str) -> Optional[EnemyTemplate]:
    """Get an enemy template by name."""
    return COMMON_ENEMIES.get(name)


def list_enemy_templates() -> list[str]:
    """List all available enemy template names."""
    return sorted(COMMON_ENEMIES.keys())


def get_enemies_by_cr(cr: float) -> list[EnemyTemplate]:
    """Get all enemies of a specific CR."""
    return [e for e in COMMON_ENEMIES.values() if e.cr == cr]


# ---------------------------------------------------------------------------
# Scene-driven encounter bootstrapping (when the DM emits roll_initiative
# outside an active encounter). Kept separate from COMMON_ENEMIES so the
# template registry size/contents stay untouched.
# ---------------------------------------------------------------------------

def _parse_damage_dice(spec: str) -> tuple[int, int]:
    """Parse a dice string like '1d6' or '2d4' into (count, sides)."""
    raw = (spec or "1d6").strip().lower()
    if "d" in raw:
        left, _, right = raw.partition("d")
        right_digits = ""
        for ch in right:
            if ch.isdigit():
                right_digits += ch
            else:
                break
        try:
            count = int(left) if left else 1
            sides = int(right_digits) if right_digits else 6
            return max(1, count), max(2, sides)
        except ValueError:
            pass
    return 1, 6


def _enemy_spec_dict(
    name: str,
    *,
    cr: float,
    hp: int,
    armor_class: int,
    attack_name: str,
    attack_bonus: int,
    damage_dice: str,
    damage_bonus: int = 0,
    damage_type: str = "slashing",
    speed: int = 30,
    initiative_bonus: int = 0,
    damage_modifiers: list[dict] | None = None,
) -> dict:
    dice_count, dice_sides = _parse_damage_dice(damage_dice)
    return {
        "name": name,
        "max_hp": hp,
        "current_hp": hp,
        "armor_class": armor_class,
        "initiative_bonus": initiative_bonus,
        "speed": speed,
        "cr": cr,
        "damage_modifiers": list(damage_modifiers or []),
        "attacks": [
            {
                "name": attack_name,
                "attack_bonus": attack_bonus,
                "damage_dice_count": dice_count,
                "damage_dice_sides": dice_sides,
                "damage_bonus": damage_bonus,
                "damage_type": damage_type,
            }
        ],
    }


def _template_to_spec(template: EnemyTemplate, *, damage_type: str = "slashing") -> dict:
    return _enemy_spec_dict(
        template.name,
        cr=template.cr,
        hp=template.hp,
        armor_class=template.armor_class,
        attack_name=f"{template.name} Attack",
        attack_bonus=template.attack_bonus,
        damage_dice=template.damage_dice,
        damage_bonus=0,
        damage_type=damage_type,
        damage_modifiers=template.damage_modifiers,
    )


_EXTRA_SCENE_ENEMIES: dict[str, dict] = {
    "Cultist": _enemy_spec_dict(
        "Cultist",
        cr=0.125,
        hp=9,
        armor_class=12,
        attack_name="Scimitar",
        attack_bonus=3,
        damage_dice="1d6",
        damage_bonus=1,
        damage_type="slashing",
        initiative_bonus=1,
    ),
    "Wolf": _enemy_spec_dict(
        "Wolf",
        cr=0.25,
        hp=11,
        armor_class=13,
        attack_name="Bite",
        attack_bonus=4,
        damage_dice="2d4",
        damage_bonus=2,
        damage_type="piercing",
        speed=40,
        initiative_bonus=2,
    ),
}

# Ordered longest/most specific first so "hooded figure" matches before generic terms.
_SCENE_ENEMY_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("hooded figure", "Cultist"),
    ("hooded cultist", "Cultist"),
    ("skeleton warrior", "Skeleton Warrior"),
    ("goblin boss", "Goblin Boss"),
    ("dire wolf", "Dire Wolf"),
    ("giant spider", "Giant Spider"),
    ("giant rat", "Giant Rat"),
    ("cultist", "Cultist"),
    ("acolyte", "Cultist"),
    ("robed figure", "Cultist"),
    ("hobgoblin", "Hobgoblin"),
    ("bugbear", "Bugbear"),
    ("goblin", "Goblin"),
    ("skeleton", "Skeleton"),
    ("zombie", "Zombie"),
    ("bandit", "Bandit"),
    ("kobold", "Kobold"),
    ("spider", "Giant Spider"),
    ("wolf", "Wolf"),
    ("wolves", "Wolf"),
    ("gnoll", "Gnoll"),
    ("ghoul", "Ghoul"),
    ("orc", "Orc"),
    ("rat", "Rat"),
    ("guard", "Guard"),
)


def _max_cr_for_level(party_level: int) -> float:
    level = max(1, int(party_level or 1))
    if level == 1:
        return 0.5
    if level == 2:
        return 1.0
    if level <= 4:
        return 2.0
    return float(level)


def _lookup_scene_enemy(name: str) -> dict | None:
    if name in _EXTRA_SCENE_ENEMIES:
        return dict(_EXTRA_SCENE_ENEMIES[name])
    tmpl = COMMON_ENEMIES.get(name)
    if tmpl is not None:
        return _template_to_spec(tmpl)
    return None


def _detect_enemy_count(text_lower: str, enemy_cr: float, party_level: int) -> int:
    import re

    if re.search(r"\b(three|3|several|pack|trio|group)\b", text_lower):
        return 2 if party_level <= 1 else 3
    if re.search(r"\b(two|2|pair|couple|both)\b", text_lower):
        return 2
    if re.search(r"\b(a single|one|lone|1)\b", text_lower):
        return 1
    return 2 if enemy_cr <= 0.25 else 1


def _fallback_enemy_for_level(party_level: int) -> dict:
    level = max(1, int(party_level or 1))
    if level == 1:
        return _lookup_scene_enemy("Goblin") or dict(_EXTRA_SCENE_ENEMIES["Cultist"])
    if level == 2:
        return _lookup_scene_enemy("Hobgoblin") or _lookup_scene_enemy("Bandit") or dict(_EXTRA_SCENE_ENEMIES["Cultist"])
    max_cr = _max_cr_for_level(level)
    candidates = [e for e in COMMON_ENEMIES.values() if 0.5 <= e.cr <= max_cr]
    if candidates:
        best = max(candidates, key=lambda e: e.cr)
        return _template_to_spec(best)
    return _lookup_scene_enemy("Bandit") or dict(_EXTRA_SCENE_ENEMIES["Cultist"])


def pick_scene_enemies(context_text: str, party_level: int = 1) -> list[dict]:
    """Select balanced enemy stat blocks inferred from the current scene text."""
    text_lower = (context_text or "").lower()
    level = max(1, int(party_level or 1))
    max_cr = _max_cr_for_level(level)

    matched_spec: dict | None = None
    for keyword, enemy_name in _SCENE_ENEMY_KEYWORDS:
        if keyword in text_lower:
            candidate = _lookup_scene_enemy(enemy_name)
            if candidate is not None and candidate["cr"] <= max_cr:
                matched_spec = candidate
                break
            if candidate is not None and candidate["cr"] > max_cr:
                matched_spec = _lookup_scene_enemy("Bandit") if level == 1 else _fallback_enemy_for_level(level)
                break

    if matched_spec is None:
        matched_spec = _fallback_enemy_for_level(level)

    count = _detect_enemy_count(text_lower, matched_spec["cr"], level)
    base_name = matched_spec["name"]

    result: list[dict] = []
    for idx in range(1, count + 1):
        spec = dict(matched_spec)
        spec["attacks"] = [dict(a) for a in matched_spec["attacks"]]
        spec["damage_modifiers"] = list(matched_spec["damage_modifiers"])
        spec["name"] = f"{base_name} {idx}" if count > 1 else base_name
        result.append(spec)
    return result