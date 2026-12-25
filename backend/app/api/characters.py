"""
Character API — create, list, and manage player characters.
"""
import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator, ConfigDict
from sqlalchemy.orm import Session

from app.models.database import get_db
from app.models.models import Character
from app.llm.dspy_config import ensure_dspy_configured
from app.llm.dspy_modules import get_character_creation_module
from app.engine.dice import ability_modifier, proficiency_bonus
from app.engine.backgrounds import get_background
from app.engine.equipment import compute_equipment_combat_stats
from app.engine.spells import get_starting_spellbook
from app.engine.starter_characters import (
    CLASS_HIT_DICE,
    CLASS_STARTING_GOLD,
    RACE_SPEED,
    build_starter_inventory,
    get_starter_character,
    list_starter_characters,
)
from app.engine.multiclassing import (
    parse_classes,
    serialize_classes,
    check_multiclass_requirements,
    calculate_multiclass_hp,
    calculate_proficiency_bonus,
    build_multiclass_summary,
)

router = APIRouter()


class CharacterCreate(BaseModel):
    name: str
    race: str
    char_class: str
    level: int = 1
    background: str | None = None
    alignment: str | None = None
    strength: int = 10
    dexterity: int = 10
    constitution: int = 10
    intelligence: int = 10
    wisdom: int = 10
    charisma: int = 10
    backstory: str | None = None
    personality_traits: list[str] | None = None
    ideal: str | None = None
    bond: str | None = None
    flaw: str | None = None


class CharacterResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    race: str
    char_class: str
    level: int
    classes: dict[str, int]  # All classes with levels
    primary_class: str  # The class with the highest level
    subclass: dict[str, str] = {}  # Chosen subclasses {class_name: subclass_id}
    background: str | None
    alignment: str | None = None  # DnD 5e alignment id (e.g. "lawful_good")
    strength: int
    dexterity: int
    constitution: int
    intelligence: int
    wisdom: int
    charisma: int
    max_hp: int
    current_hp: int
    armor_class: int
    speed: int
    xp: int
    asi_used: int
    gold: int = 0  # Wealth in gold pieces
    feats: list[dict]  # Learned feats
    skill_proficiencies: list[str] = []  # Chosen skill proficiencies
    skill_expertise: list[str] = []  # Expertise skills
    tool_proficiencies: list[str] = []  # Chosen tool proficiencies
    languages: list[str] = []  # Known languages
    backstory: str | None
    personality_traits: list[str] = []
    ideal: str = ""
    bond: str = ""
    flaw: str = ""

    @field_validator('classes', mode='before')
    @classmethod
    def parse_classes_field(cls, v):
        """Parse JSON string to dict if needed."""
        if isinstance(v, str):
            return parse_classes(v)
        return v or {}

    @field_validator('subclass', mode='before')
    @classmethod
    def parse_subclass_field(cls, v):
        """Parse JSON string to dict if needed (handles raw column value)."""
        if isinstance(v, str):
            try:
                import json as _json
                data = _json.loads(v) if v else {}
                return data if isinstance(data, dict) else {}
            except (ValueError, TypeError):
                return {}
        if isinstance(v, dict):
            return {str(k).lower(): str(val) for k, val in v.items()}
        return {}

    @field_validator('feats', mode='before')
    @classmethod
    def parse_feats_field(cls, v):
        """Parse JSON string to list if needed."""
        if isinstance(v, str):
            return json.loads(v) if v else []
        return v or []

    @field_validator('skill_proficiencies', 'skill_expertise', 'tool_proficiencies', 'languages', mode='before')
    @classmethod
    def parse_list_field(cls, v):
        """Parse JSON string to list if needed."""
        if isinstance(v, str):
            return json.loads(v) if v else []
        return v or []

    @field_validator('primary_class', mode='before')
    @classmethod
    def lower_primary_class(cls, v):
        """Normalize primary_class to lowercase."""
        return v.lower() if isinstance(v, str) else v


class AddClassRequest(BaseModel):
    """Request to add a multiclass to an existing character."""
    new_class: str


class AddClassResponse(BaseModel):
    """Response when adding a multiclass."""
    success: bool
    message: str
    classes: dict[str, int]
    total_level: int
    proficiency_bonus: int
    hp_gained: int
    max_hp: int

class CharacterFlavorRequest(BaseModel):
    """Request to generate character flavor via DSPy."""
    race: str
    char_class: str
    background: str | None = None
    alignment: str | None = None
    level: int = 1
    strength: int = 10
    dexterity: int = 10
    constitution: int = 10
    intelligence: int = 10
    wisdom: int = 10
    charisma: int = 10

class CharacterFlavorResponse(BaseModel):
    """Generated character flavor from DSPy."""
    name: str
    backstory: str
    personality_traits: list[str]
    ideal: str
    bond: str
    flaw: str


class StarterCharacterResponse(BaseModel):
    """Full starter hero preset with derived combat/resource preview stats."""
    id: str
    name: str
    tagline: str
    blurb: str
    role: str
    portrait_id: str
    tags: list[str]
    race: str
    char_class: str
    level: int
    background: str
    alignment: str
    strength: int
    dexterity: int
    constitution: int
    intelligence: int
    wisdom: int
    charisma: int
    skill_proficiencies: list[str]
    skill_expertise: list[str]
    tool_proficiencies: list[str]
    languages: list[str]
    backstory: str
    personality_traits: list[str]
    ideal: str
    bond: str
    flaw: str
    max_hp: int
    armor_class: int
    speed: int
    gold: int
    starting_weapon: str
    spell_count: int


class CreateFromStarterRequest(BaseModel):
    """Instantiate a database Character from a pre-bundled starter hero."""
    starter_id: str
    name: str | None = None


# Starting AC by class (base armor assumption)
CLASS_BASE_AC = {
    "barbarian": 12,  # Unarmored defense
    "monk": 12,  # Unarmored defense
    "fighter": 16,  # Chain mail
    "paladin": 16,
    "ranger": 14,  # Leather + DEX
    "bard": 12,
    "cleric": 14,
    "druid": 13,
    "rogue": 13,
    "warlock": 12,
    "sorcerer": 11,
    "wizard": 11,
}


def _get_character_classes(character: Character) -> dict[str, int]:
    """Get a character's classes from the JSON column, with fallback for single-class."""
    classes = parse_classes(character.classes or "{}")
    if not classes:
        # Backward compatibility: use char_class and level
        classes = {character.char_class.lower(): character.level or 1}
    return classes


def _set_character_classes(character: Character, classes: dict[str, int]):
    """Set a character's classes JSON and update denormalized fields."""
    character.classes = serialize_classes(classes)

    # Update denormalized fields
    character.level = sum(classes.values())
    character.char_class = max(classes.items(), key=lambda x: x[1])[0]


def _calculate_hp_for_classes(classes: dict[str, int], con_mod: int) -> int:
    """Calculate max HP for a set of classes."""
    total_hp, _ = calculate_multiclass_hp(classes, con_mod)
    return total_hp


@router.post("/", response_model=CharacterResponse)
def create_character(char_data: CharacterCreate, db: Session = Depends(get_db)):
    """Create a new player character with auto-calculated combat stats."""
    char_class_lower = char_data.char_class.lower()
    hit_die = CLASS_HIT_DICE.get(char_class_lower, 8)
    con_mod = ability_modifier(char_data.constitution)

    # Starting HP = max hit die + CON mod
    starting_hp = hit_die + con_mod
    if starting_hp < 1:
        starting_hp = 1

    base_ac = CLASS_BASE_AC.get(char_class_lower, 11)
    speed = RACE_SPEED.get(char_data.race.lower(), 30)
    starting_gold = CLASS_STARTING_GOLD.get(char_class_lower, 25)

    # Normalize alignment to its canonical id if provided (store the id form).
    from app.engine.alignment import get_alignment
    alignment_id: str | None = None
    if char_data.alignment:
        resolved = get_alignment(char_data.alignment)
        if resolved:
            alignment_id = resolved.id

    # Initialize classes dict
    classes = {char_class_lower: char_data.level}

    # Serialize personality fields into the JSON column
    personality_data = {}
    if char_data.personality_traits:
        personality_data["traits"] = char_data.personality_traits
    if char_data.ideal:
        personality_data["ideal"] = char_data.ideal
    if char_data.bond:
        personality_data["bond"] = char_data.bond
    if char_data.flaw:
        personality_data["flaw"] = char_data.flaw

    character = Character(
        name=char_data.name,
        race=char_data.race,
        char_class=char_data.char_class,
        level=char_data.level,
        classes=serialize_classes(classes),
        background=char_data.background,
        alignment=alignment_id,
        strength=char_data.strength,
        dexterity=char_data.dexterity,
        constitution=char_data.constitution,
        intelligence=char_data.intelligence,
        wisdom=char_data.wisdom,
        charisma=char_data.charisma,
        max_hp=starting_hp,
        current_hp=starting_hp,
        armor_class=base_ac,
        speed=speed,
        gold=starting_gold,
        backstory=char_data.backstory,
        personality=json.dumps(personality_data),
    )

    db.add(character)
    db.commit()
    db.refresh(character)
    return character


@router.post("/generate-flavor", response_model=CharacterFlavorResponse)
def generate_character_flavor(req: CharacterFlavorRequest):
    """Generate character flavor (backstory, traits, ideal, bond, flaw) via DSPy.

    Returns 503 if the LLM is unavailable or generation fails.
    """
    try:
        ensure_dspy_configured()
        module = get_character_creation_module()
        result = module(
            race=req.race, char_class=req.char_class,
            background=req.background, alignment=req.alignment, level=req.level,
            strength=req.strength, dexterity=req.dexterity,
            constitution=req.constitution, intelligence=req.intelligence,
            wisdom=req.wisdom, charisma=req.charisma,
        )
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Character flavor generation unavailable: {e}")

    if not result.name:
        raise HTTPException(status_code=503, detail="Character flavor generation returned empty results.")

    return CharacterFlavorResponse(
        name=result.name,
        backstory=result.backstory,
        personality_traits=result.personality_traits,
        ideal=result.ideal,
        bond=result.bond,
        flaw=result.flaw,
    )


@router.get("/", response_model=list[CharacterResponse])
def list_characters(db: Session = Depends(get_db)):
    """List all characters."""
    return db.query(Character).order_by(Character.created_at.desc()).all()


@router.get("/starters", response_model=list[StarterCharacterResponse])
def list_starters():
    """List all curated, ready-to-play starter characters."""
    return [StarterCharacterResponse(**s.to_dict()) for s in list_starter_characters()]


@router.get("/starters/{starter_id}", response_model=StarterCharacterResponse)
def get_starter(starter_id: str):
    """Get full details for a single starter character preset."""
    starter = get_starter_character(starter_id)
    if starter is None:
        raise HTTPException(status_code=404, detail="Starter character not found")
    return StarterCharacterResponse(**starter.to_dict())


@router.post("/starters/create", response_model=CharacterResponse)
def create_from_starter(request: CreateFromStarterRequest, db: Session = Depends(get_db)):
    """Create a database Character from a pre-bundled starter hero.

    Populates starting inventory (with signature weapon and background gear),
    equipped armor class, gold pouch, skills, expertise, tools, languages, and
    starting spellbook so the hero is immediately ready to play.
    """
    starter = get_starter_character(request.starter_id)
    if starter is None:
        raise HTTPException(status_code=404, detail="Starter character not found")

    cls_lower = starter.char_class.lower()
    hit_die = CLASS_HIT_DICE.get(cls_lower, 8)
    con_mod = ability_modifier(starter.constitution)
    starting_hp = max(1, hit_die + con_mod)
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
    starting_gold = CLASS_STARTING_GOLD.get(cls_lower, 25) + bg_gold

    spellbook = get_starting_spellbook(cls_lower, starter.level)

    name_override = request.name.strip() if request.name else ""
    final_name = name_override or starter.name

    personality_data = {
        "traits": list(starter.personality_traits),
        "ideal": starter.ideal,
        "bond": starter.bond,
        "flaw": starter.flaw,
    }

    character = Character(
        name=final_name,
        race=starter.race,
        char_class=starter.char_class,
        level=starter.level,
        classes=serialize_classes({cls_lower: starter.level}),
        background=bg.name if bg is not None else starter.background,
        alignment=starter.alignment,
        strength=starter.strength,
        dexterity=starter.dexterity,
        constitution=starter.constitution,
        intelligence=starter.intelligence,
        wisdom=starter.wisdom,
        charisma=starter.charisma,
        max_hp=starting_hp,
        current_hp=starting_hp,
        armor_class=stats.armor_class,
        speed=speed,
        gold=starting_gold,
        skill_proficiencies=json.dumps(list(starter.skill_proficiencies)),
        skill_expertise=json.dumps(list(starter.skill_expertise)),
        tool_proficiencies=json.dumps(list(starter.tool_proficiencies)),
        languages=json.dumps(list(starter.languages)),
        backstory=starter.backstory,
        personality=json.dumps(personality_data),
        inventory=json.dumps(inv.to_dict()),
        spells=json.dumps(spellbook.to_dict()),
    )

    db.add(character)
    db.commit()
    db.refresh(character)
    return character


@router.get("/{character_id}", response_model=CharacterResponse)
def get_character(character_id: int, db: Session = Depends(get_db)):
    """Get a specific character."""
    character = db.query(Character).filter(Character.id == character_id).first()
    if not character:
        raise HTTPException(status_code=404, detail="Character not found")
    return character


@router.delete("/{character_id}")
def delete_character(character_id: int, db: Session = Depends(get_db)):
    """Delete a character."""
    character = db.query(Character).filter(Character.id == character_id).first()
    if not character:
        raise HTTPException(status_code=404, detail="Character not found")
    db.delete(character)
    db.commit()
    return {"status": "deleted", "id": character_id}


@router.post("/{character_id}/classes", response_model=AddClassResponse)
def add_class(
    character_id: int,
    request: AddClassRequest,
    db: Session = Depends(get_db),
):
    """Add a new class to an existing character (multiclassing).

    Checks ability score prerequisites and prevents duplicate classes.
    Raises the character to total level 2 (1 + 1) when adding first multiclass.
    """
    character = db.query(Character).filter(Character.id == character_id).first()
    if not character:
        raise HTTPException(status_code=404, detail="Character not found")

    new_class_lower = request.new_class.lower()
    classes = _get_character_classes(character)

    # Limit to two classes total
    if len(classes) >= 2:
        current_classes_str = ", ".join(classes.keys())
        raise HTTPException(
            status_code=400,
            detail=f"Character already has two classes: {current_classes_str}. Cannot add more."
        )

    # Check if character already has this class
    if new_class_lower in classes:
        raise HTTPException(
            status_code=400,
            detail=f"Character already has levels in {new_class_lower}"
        )

    # Check ability score prerequisites
    abilities = {
        "strength": character.strength or 10,
        "dexterity": character.dexterity or 10,
        "constitution": character.constitution or 10,
        "intelligence": character.intelligence or 10,
        "wisdom": character.wisdom or 10,
        "charisma": character.charisma or 10,
    }

    check = check_multiclass_requirements(new_class_lower, abilities)
    if not check.can_multiclass:
        raise HTTPException(
            status_code=400,
            detail=check.message
        )

    # Add the class at level 1
    classes[new_class_lower] = 1
    _set_character_classes(character, classes)

    # Recalculate HP with new class
    con_mod = ability_modifier(character.constitution or 10)
    new_max_hp = _calculate_hp_for_classes(classes, con_mod)
    hp_gained = new_max_hp - (character.max_hp or 1)
    character.max_hp = new_max_hp
    character.current_hp = (character.current_hp or 1) + hp_gained

    # Update proficiency bonus based on new total level
    character.armor_class = CLASS_BASE_AC.get(new_class_lower, 11)  # Simplified AC recalc

    db.commit()
    db.refresh(character)

    summary = build_multiclass_summary(classes, con_mod, character.asi_used or 0)

    # Keep the stored ``level`` column in sync with the new total level so that
    # every reader (UI, DM context, other endpoints) sees a consistent value
    # without having to re-sum the ``classes`` JSON themselves.
    if character.level != summary.total_level:
        character.level = summary.total_level
        db.commit()
        db.refresh(character)

    return AddClassResponse(
        success=True,
        message=f"Added {new_class_lower} as a second class at level 1",
        classes=classes,
        total_level=summary.total_level,
        proficiency_bonus=summary.proficiency_bonus,
        hp_gained=hp_gained,
        max_hp=character.max_hp,
    )