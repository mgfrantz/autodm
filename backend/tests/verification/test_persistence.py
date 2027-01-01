"""Verifier: save/load round-trip through the real persistence code.

Exercises ``app.api.saves`` (``create_save`` / ``load_save``) against a
fully-populated game — nested inventory, spellbook, feats, subclass, game
state, story log — in an isolated temporary SQLite database. A save → mutate →
load cycle must restore the pre-save state.
"""
import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.saves import CreateSaveRequest, create_save, load_save
from app.models.models import Base, Character, GameSave, World


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'save.db'}")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


INV = [
    {"item": {"id": "sword_1", "name": "Longsword", "item_type": "weapon",
              "rarity": "common", "value": 15, "weight": 2.5, "damage_dice_count": 1,
              "damage_dice_sides": 8, "damage_type": "slashing", "quantity": 1},
     "equipped": True},
    {"item": {"id": "potion_1", "name": "Potion of Healing", "item_type": "potion",
              "rarity": "common", "uses": 1, "quantity": 3}, "equipped": False},
]
SPELLS = {"char_class": "wizard", "level": 4, "caster_type": "full",
          "casting_style": "prepared", "casting_ability": "int",
          "known_spells": ["fire_bolt", "magic_missile", "shield"],
          "prepared_spells": ["magic_missile", "shield"],
          "slots_used": [0, 1, 0, 0, 0, 0, 0, 0, 0],
          "max_slots": [0, 4, 3, 0, 0, 0, 0, 0, 0]}
GAME_STATE = {"location": "Neverwinter", "in_combat": True,
              "flags": {"met_king": True, "dragon_alive": False},
              "combat": {"combatants": [
                  {"id": "goblin_1", "name": "Goblin", "side": "enemy",
                   "current_hp": 7, "max_hp": 7, "armor_class": 15,
                   "conditions": ["prone"], "x": 8, "y": 4}],
                  "battlemap": {"width": 4, "height": 2, "theme": "dungeon",
                                "label": "Neverwinter",
                                "tiles": [["floor", "cover", "floor", "floor"],
                                          ["floor", "difficult", "obstacle", "floor"]]}}}

_JSON_FIELDS = ("feats", "subclass", "inventory", "spells", "skill_proficiencies",
                "skill_expertise", "tool_proficiencies", "languages")
_SCALAR_FIELDS = ("level", "xp", "asi_used", "gold", "max_hp", "current_hp",
                  "armor_class", "speed")


def _build_game(db):
    char = Character(
        name="Verifier Hero", race="Half-Elf", char_class="wizard", level=4,
        classes=json.dumps({"wizard": 3, "fighter": 1}),
        subclass=json.dumps({"wizard": "school_of_evocation"}), alignment="chaotic_good",
        strength=8, dexterity=14, constitution=12,
        intelligence=18, wisdom=10, charisma=13,
        max_hp=26, current_hp=19, armor_class=13, speed=30,
        xp=2700, asi_used=1, gold=342, hit_dice_used=2,
        feats=json.dumps([{"id": "war_caster", "name": "War Caster", "source": "phb"}]),
        skill_proficiencies=json.dumps(["arcana", "history"]),
        skill_expertise=json.dumps(["arcana"]),
        tool_proficiencies=json.dumps(["herbalism_kit"]),
        languages=json.dumps(["common", "elvish", "draconic"]),
        inventory=json.dumps(INV), spells=json.dumps(SPELLS),
    )
    world = World(name="Verifier World", description="Round-trip.",
                  world_data=json.dumps({"regions": [{"name": "Moonshae"}]}),
                  tone="heroic fantasy")
    db.add_all([char, world])
    db.flush()
    game = GameSave(name="Verifier Game", character_id=char.id, world_id=world.id,
                    game_state=json.dumps(GAME_STATE),
                    story_log=json.dumps([{"role": "dm", "content": "You enter the cave."},
                                          {"role": "player", "content": "I draw my sword."}]),
                    story_summary=json.dumps({"summary": "Party explores a goblin cave.",
                                              "key_facts": ["King is missing"]}),
                    current_act=2, xp=2700)
    db.add(game)
    db.commit()
    return game.id


def _state(db, game_id):
    """Everything save/load promises to restore, as comparable data."""
    game = db.get(GameSave, game_id)
    c = game.character
    state = {f: getattr(c, f) for f in _SCALAR_FIELDS}
    state.update({f: json.loads(getattr(c, f)) for f in _JSON_FIELDS})
    state["scores"] = [c.strength, c.dexterity, c.constitution,
                       c.intelligence, c.wisdom, c.charisma]
    state.update(game_state=json.loads(game.game_state),
                 story_log=json.loads(game.story_log),
                 story_summary=json.loads(game.story_summary),
                 current_act=game.current_act, save_xp=game.xp)
    return state


def _mutate(db, game_id):
    game = db.get(GameSave, game_id)
    c = game.character
    c.level, c.xp, c.asi_used, c.gold = 5, 6500, 2, 0
    c.feats, c.subclass = "[]", "{}"
    c.strength, c.dexterity, c.constitution = 20, 18, 16
    c.intelligence, c.wisdom, c.charisma = 8, 6, 4
    c.max_hp, c.current_hp, c.armor_class, c.speed = 40, 1, 18, 25
    c.inventory = "[]"
    c.spells = json.dumps({"char_class": "wizard", "level": 5, "known_spells": []})
    c.skill_proficiencies = c.skill_expertise = "[]"
    c.tool_proficiencies = c.languages = "[]"
    game.game_state = json.dumps({"location": "Dark Cave"})
    game.story_log = json.dumps([{"role": "dm", "content": "Everything changed."}])
    game.story_summary = "null"
    game.current_act, game.xp = 3, 9999
    db.commit()


def test_save_load_roundtrip_restores_nested_state(db):
    game_id = _build_game(db)
    before = _state(db, game_id)
    slot_id = create_save(game_id, CreateSaveRequest(slot_name="checkpoint"), db)["id"]

    _mutate(db, game_id)

    load_save(game_id, slot_id, db)
    db.expire_all()
    assert _state(db, game_id) == before



@pytest.mark.parametrize("field, original, mutated", [
    ("classes", '{"wizard": 3, "fighter": 1}', '{"wizard": 3, "fighter": 2}'),
    ("alignment", "chaotic_good", "neutral_evil"),
    ("hit_dice_used", 2, 4),
])
def test_mutable_field_restored(db, field, original, mutated):
    game_id = _build_game(db)
    slot_id = create_save(game_id, CreateSaveRequest(slot_name="s"), db)["id"]

    setattr(db.get(GameSave, game_id).character, field, mutated)
    db.commit()

    load_save(game_id, slot_id, db)
    db.expire_all()
    assert getattr(db.get(GameSave, game_id).character, field) == original
