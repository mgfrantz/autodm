"""
Pre-bundled starter characters — curated, ready-to-play level-1 heroes.

Mirrors the curated starter adventures pattern in ``app.engine.adventures``:
each :class:`StarterCharacter` is hand-authored with valid D&D 5e standard-array
ability scores, background, alignment, skills, tools, languages, equipped gear,
and starting spellbook. Instantiating one through the API writes a standard
``Character`` database row so the rest of the game pipeline works identically
to wizard-created heroes.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass

from app.engine.backgrounds import get_background, get_background_equipment
from app.engine.dice import ability_modifier, proficiency_bonus
from app.engine.equipment import compute_equipment_combat_stats
from app.engine.inventory import Inventory, ItemType, get_starting_inventory
from app.engine.spells import get_starting_spellbook

# Shared character creation constants (re-exported by app.api.characters).
CLASS_HIT_DICE: dict[str, int] = {
    "barbarian": 12,
    "fighter": 10,
    "paladin": 10,
    "ranger": 10,
    "bard": 8,
    "cleric": 8,
    "druid": 8,
    "monk": 8,
    "rogue": 8,
    "warlock": 8,
    "sorcerer": 6,
    "wizard": 6,
}

CLASS_STARTING_GOLD: dict[str, int] = {
    "barbarian": 40,
    "fighter": 60,
    "paladin": 60,
    "ranger": 50,
    "bard": 50,
    "cleric": 50,
    "druid": 40,
    "monk": 15,
    "rogue": 60,
    "warlock": 50,
    "sorcerer": 40,
    "wizard": 40,
}

RACE_SPEED: dict[str, int] = {
    "human": 30,
    "elf": 30,
    "dwarf": 25,
    "halfling": 25,
    "gnome": 25,
    "half-elf": 30,
    "half-orc": 30,
    "tiefling": 30,
    "dragonborn": 30,
}


@dataclass(frozen=True)
class StarterCharacter:
    """Immutable definition for a pre-bundled starter hero."""

    id: str
    name: str
    tagline: str
    blurb: str
    role: str
    portrait_id: str
    tags: tuple[str, ...]

    # Core mechanics
    race: str
    char_class: str
    level: int
    background: str
    alignment: str

    # Ability scores (5e standard array [15, 14, 13, 12, 10, 8], sum = 72)
    strength: int
    dexterity: int
    constitution: int
    intelligence: int
    wisdom: int
    charisma: int

    # Proficiencies & languages
    skill_proficiencies: tuple[str, ...]
    skill_expertise: tuple[str, ...]
    tool_proficiencies: tuple[str, ...]
    languages: tuple[str, ...]

    # Story & roleplay flavor
    backstory: str
    personality_traits: tuple[str, ...]
    ideal: str
    bond: str
    flaw: str

    def to_dict(self) -> dict:
        """Serialize metadata, mechanics, flavor, and derived preview stats."""
        preview = compute_starter_preview(self)
        return {
            "id": self.id,
            "name": self.name,
            "tagline": self.tagline,
            "blurb": self.blurb,
            "role": self.role,
            "portrait_id": self.portrait_id,
            "tags": list(self.tags),
            "race": self.race,
            "char_class": self.char_class,
            "level": self.level,
            "background": self.background,
            "alignment": self.alignment,
            "strength": self.strength,
            "dexterity": self.dexterity,
            "constitution": self.constitution,
            "intelligence": self.intelligence,
            "wisdom": self.wisdom,
            "charisma": self.charisma,
            "skill_proficiencies": list(self.skill_proficiencies),
            "skill_expertise": list(self.skill_expertise),
            "tool_proficiencies": list(self.tool_proficiencies),
            "languages": list(self.languages),
            "backstory": self.backstory,
            "personality_traits": list(self.personality_traits),
            "ideal": self.ideal,
            "bond": self.bond,
            "flaw": self.flaw,
            **preview,
        }


def build_starter_inventory(starter: StarterCharacter) -> Inventory:
    """Build an isolated starting inventory with signature weapon & background gear.

    Deep-copies class and background items so repeated instantiations never
    mutate the module-level templates in ``STARTING_EQUIPMENT`` or backgrounds.
    """
    inv = copy.deepcopy(get_starting_inventory(starter.char_class.lower()))

    # Ensure the character's primary/signature (first) weapon is equipped
    # (get_starting_inventory loops through all weapons and ends on the last one).
    for slot in inv.slots:
        if slot.item.item_type == ItemType.WEAPON:
            inv.equip_item(slot.item.id)
            break

    bg = get_background(starter.background)
    if bg is not None:
        for item in get_background_equipment(bg.id):
            inv.add_item(copy.deepcopy(item))

    return inv


def compute_starter_preview(starter: StarterCharacter) -> dict:
    """Compute deterministic derived combat and resource stats for a starter hero."""
    cls_lower = starter.char_class.lower()
    hit_die = CLASS_HIT_DICE.get(cls_lower, 8)
    con_mod = ability_modifier(starter.constitution)
    max_hp = max(1, hit_die + con_mod)
    speed = RACE_SPEED.get(starter.race.lower(), 30)

    inv = build_starter_inventory(starter)
    stats = compute_equipment_combat_stats(
        inv,
        strength=starter.strength,
        dexterity=starter.dexterity,
        constitution=starter.constitution,
        wisdom=starter.wisdom,
        proficiency=proficiency_bonus(starter.level),
        char_class=cls_lower,
        level=starter.level,
    )

    bg = get_background(starter.background)
    bg_gold = bg.equipment_gold if bg is not None else 0
    gold = CLASS_STARTING_GOLD.get(cls_lower, 25) + bg_gold

    equipped_weapon = inv.equipped_weapon
    starting_weapon = equipped_weapon.name if equipped_weapon else "Unarmed Strike"

    spellbook = get_starting_spellbook(cls_lower, starter.level)

    return {
        "max_hp": max_hp,
        "armor_class": stats.armor_class,
        "speed": speed,
        "gold": gold,
        "starting_weapon": starting_weapon,
        "spell_count": len(spellbook.known_spells),
    }


STARTER_CHARACTERS: tuple[StarterCharacter, ...] = (
    StarterCharacter(
        id="torin-ironshield",
        name="Torin Ironshield",
        tagline="Stalwart dwarf shield-bearer holding the line against the dark.",
        blurb=(
            "Hardened in the mountain garrisons of the eastern holds, Torin fights with "
            "disciplined steel and unbreakable resolve."
        ),
        role="Frontline Tank",
        portrait_id="knight",
        tags=("melee", "tank", "beginner-friendly"),
        race="Dwarf",
        char_class="Fighter",
        level=1,
        background="Soldier",
        alignment="lawful_good",
        strength=15,
        dexterity=12,
        constitution=14,
        intelligence=8,
        wisdom=13,
        charisma=10,
        skill_proficiencies=("athletics", "intimidation", "perception", "survival"),
        skill_expertise=(),
        tool_proficiencies=("land_vehicle", "dice_set"),
        languages=("common", "dwarvish"),
        backstory=(
            "For twelve winters Torin held the western causeway of Cragspire Citadel "
            "against tunnel raiders and frost beasts. When his captain retired and peace "
            "settled too heavily on his shoulders, he strapped on his notched chain mail "
            "and marched down the mountain to shield folks who had no garrison of their own."
        ),
        personality_traits=(
            "I always face danger squarely and never step back from a challenge.",
            "I keep my blade oiled, my boots laced, and my camp rations neatly counted.",
        ),
        ideal="Duty. A promise made in steel is never broken.",
        bond="The battered iron insignia of the 4th Causeway Watch keeps my fallen comrades close.",
        flaw="I am slow to trust plans that rely on stealth or clever tricks over a sturdy wall.",
    ),
    StarterCharacter(
        id="lyra-starweaver",
        name="Lyra Starweaver",
        tagline="Keen-eyed elven scholar wielding elemental fire and ancient wards.",
        blurb=(
            "A former archivist who turned forbidden marginalia into living spellcraft, "
            "excelling at battlefield control and arcane mysteries."
        ),
        role="Arcane Controller",
        portrait_id="mage",
        tags=("spellcaster", "ranged", "arcane"),
        race="Elf",
        char_class="Wizard",
        level=1,
        background="Sage",
        alignment="neutral_good",
        strength=8,
        dexterity=13,
        constitution=14,
        intelligence=15,
        wisdom=12,
        charisma=10,
        skill_proficiencies=("arcana", "history", "investigation", "insight"),
        skill_expertise=(),
        tool_proficiencies=(),
        languages=("common", "elvish", "draconic"),
        backstory=(
            "Lyra spent a decade cataloging star charts and ruined grimoires inside the "
            "Silver Vault before uncovering half a prophecy written in soot and draconic "
            "shorthand. Refusing to let the missing pages moulder in a locked cabinet, she "
            "packed her traveling spellbook and set out to read the world firsthand."
        ),
        personality_traits=(
            "I jot down observations about every strange rune, monster, or tavern rumor.",
            "I speak gently, except when correcting a wildly inaccurate piece of history.",
        ),
        ideal="Knowledge. Understanding a threat is the surest way to disarm it.",
        bond="My mentor's unfinished codex is tucked inside my satchel, waiting for its final chapter.",
        flaw="My curiosity occasionally overrides caution when an ancient seal begs to be examined.",
    ),
    StarterCharacter(
        id="pip-quickfingers",
        name="Pip Quickfingers",
        tagline="Nimble halfling scoundrel who strikes fast and slips every snare.",
        blurb=(
            "Raised in bustling harbor alleys, Pip brings sharp wit, nimble lockpicks, "
            "and devastating opportunism to every ambush."
        ),
        role="Stealth Striker",
        portrait_id="shadow",
        tags=("stealth", "finesse", "skill-monkey"),
        race="Halfling",
        char_class="Rogue",
        level=1,
        background="Criminal",
        alignment="chaotic_neutral",
        strength=8,
        dexterity=15,
        constitution=13,
        intelligence=12,
        wisdom=10,
        charisma=14,
        skill_proficiencies=(
            "stealth",
            "deception",
            "acrobatics",
            "perception",
            "sleight_of_hand",
            "investigation",
        ),
        skill_expertise=("stealth", "sleight_of_hand"),
        tool_proficiencies=("thieves_tools", "playing_card_set"),
        languages=("common", "halfling", "thieves_cant"),
        backstory=(
            "Orphaned along the lantern-lit docks of Saltmarket, Pip learned early that "
            "heavy purses rarely belonged to kind people. After borrowing a guildmaster's "
            "ledger by sheer bad luck, Pip decided the open road offered much healthier "
            "air—and far more interesting vaults to inspect."
        ),
        personality_traits=(
            "I can always find a back door, a loose floorboard, or a friendly card game.",
            "I grin widest when the odds look completely unreasonable.",
        ),
        ideal="Freedom. No lord, lock, or ledger decides where I walk next.",
        bond="I still send coin home to the dockside bakery that never turned me away hungry.",
        flaw="If something glints in the candlelight, I have a dreadful habit of pocketing it first.",
    ),
    StarterCharacter(
        id="elara-dawnbringer",
        name="Elara Dawnbringer",
        tagline="Steadfast temple healer channeling radiant light and protective grace.",
        blurb=(
            "Equally ready with a soothing prayer or a guiding bolt, Elara keeps her party "
            "standing when the dungeon turns grim."
        ),
        role="Divine Healer",
        portrait_id="devout",
        tags=("healer", "support", "divine"),
        race="Human",
        char_class="Cleric",
        level=1,
        background="Acolyte",
        alignment="lawful_good",
        strength=13,
        dexterity=10,
        constitution=14,
        intelligence=8,
        wisdom=15,
        charisma=12,
        skill_proficiencies=("insight", "religion", "medicine", "persuasion"),
        skill_expertise=(),
        tool_proficiencies=(),
        languages=("common", "elvish"),
        backstory=(
            "Elara grew up tending fevered travelers and shattered pilgrims in the sunlit "
            "infirmary of Saint Alira's Abbey. When strange blights crept down the trade "
            "roads and the abbey council merely lit more candles, she took up her mace and "
            "vowed to bring mercy where the road was darkest."
        ),
        personality_traits=(
            "I listen patiently before offering judgment, even to sharp-tongued strangers.",
            "I light a small taper each dusk to remember those we could not save.",
        ),
        ideal="Compassion. Strength exists to mend what fear and cruelty have broken.",
        bond="A brass sunburst pendant from my abbey glows faintly when I whisper my morning vow.",
        flaw="I blame myself whenever an ally takes a wound I could have prevented.",
    ),
    StarterCharacter(
        id="kael-thornstride",
        name="Kael Thornstride",
        tagline="Keen half-elf marksman who reads every trail before drawing steel.",
        blurb=(
            "At home in howling pinewoods and sunken bogs alike, Kael pairs longbow "
            "precision with ruthless frontier survival instincts."
        ),
        role="Wilderness Scout",
        portrait_id="archer",
        tags=("ranged", "tracker", "wilderness"),
        race="Half-Elf",
        char_class="Ranger",
        level=1,
        background="Outlander",
        alignment="chaotic_good",
        strength=12,
        dexterity=15,
        constitution=13,
        intelligence=10,
        wisdom=14,
        charisma=8,
        skill_proficiencies=("athletics", "survival", "perception", "stealth", "nature"),
        skill_expertise=(),
        tool_proficiencies=("flute",),
        languages=("common", "elvish", "goblin"),
        backstory=(
            "Raised between border hamlets and the deep evergreen marches, Kael earned "
            "a living guiding merchant caravans past goblin ambushes and sinkhole fens. "
            "Now strange hoofprints and silent birds herald a worse danger stirring in "
            "the wilds, and Kael refuses to let the frontier burn unwarned."
        ),
        personality_traits=(
            "I quietly note every exit, wind shift, and snapping twig around me.",
            "I prefer the crackle of a campfire under stars to the noise of crowded inns.",
        ),
        ideal="Stewardship. Those who respect the wilds are the only ones who survive them.",
        bond="I carry a carved yew flute gifted by the village elder who taught me to track.",
        flaw="Courtly manners and polished nobles wear thin on my patience in minutes.",
    ),
    StarterCharacter(
        id="vesper-ashveil",
        name="Vesper Ashveil",
        tagline="Silver-tongued tiefling troubadour turning wit and song into magic.",
        blurb=(
            "A sharp-dressed chronicler equally adept at disarming guards with a smile "
            "or tipping a skirmish with enchanted verses."
        ),
        role="Charismatic Support",
        portrait_id="wanderer",
        tags=("face", "spellcaster", "versatile"),
        race="Tiefling",
        char_class="Bard",
        level=1,
        background="Entertainer",
        alignment="chaotic_good",
        strength=8,
        dexterity=14,
        constitution=12,
        intelligence=10,
        wisdom=13,
        charisma=15,
        skill_proficiencies=("acrobatics", "performance", "persuasion", "deception", "insight"),
        skill_expertise=(),
        tool_proficiencies=("disguise_kit", "lute"),
        languages=("common", "infernal"),
        backstory=(
            "Vesper learned early that a room full of suspicious stares softens quickly "
            "when someone strikes a lively chord and tells a sharper joke. Traveling from "
            "market square to nobleman's feast, Vesper collects half-forgotten ballads—"
            "and quietly rescues anyone trapped under a tyrant's thumb."
        ),
        personality_traits=(
            "Every setback deserves a clever quip and a memorable chorus later.",
            "I mirror a stranger's accent and posture without even meaning to.",
        ),
        ideal="Inspiration. Stories keep hope alive long after torches gutter out.",
        bond="My rosewood lute holds secret verses scribbled by a vanished troupe mate.",
        flaw="I can rarely resist a dramatic entrance, even when quiet prudence would serve better.",
    ),
)

_STARTER_BY_ID: dict[str, StarterCharacter] = {s.id: s for s in STARTER_CHARACTERS}


def list_starter_characters() -> list[StarterCharacter]:
    """Return all pre-bundled starter characters in curated display order."""
    return list(STARTER_CHARACTERS)


def get_starter_character(starter_id: str) -> StarterCharacter | None:
    """Look up a starter character by id, or return ``None``."""
    return _STARTER_BY_ID.get(starter_id)
