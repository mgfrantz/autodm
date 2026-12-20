from app.api.game import _resolve_game_actions
from app.engine.combat import Attack, Combatant, Encounter


def test_attacks_respect_initiative_and_spent_actions_across_saves():
    hero = Combatant("hero", "Hero", "player", 100, 12, attacks=[Attack("Bow")])
    foe = Combatant("foe", "Foe", "enemy", 100, 12, attacks=[Attack("Sword")])
    encounter = Encounter([hero, foe])
    encounter.started = True
    encounter.turn_order = [hero, foe]
    state = {"combat": encounter.to_dict(), "in_combat": True}
    attack = {"function": "attack", "args": {"attacker_id": "hero", "target_id": "foe"}}
    invalid = {"function": "attack", "args": {"attacker_id": "foe", "target_id": "hero"}}
    events, state = _resolve_game_actions([invalid, attack], state)
    assert len(events) == 1
    assert events[0].data["attacker"] == "Hero"
    assert not _resolve_game_actions([attack], state)[0]
    restored = Encounter.from_dict(state["combat"])
    restored.next_turn()
    restored.next_turn()
    state["combat"] = restored.to_dict()
    assert len(_resolve_game_actions([attack], state)[0]) == 1


def test_damage_to_character_is_also_persisted_in_combat(character):
    player = Combatant("player", "Hero", "player", 45, 16, current_hp=45)
    state = {"combat": Encounter([player]).to_dict(), "in_combat": True}
    damage = {"function": "damage", "args": {"target_id": "player", "amount": 7}}
    _, state = _resolve_game_actions([damage], state, character)
    assert state["combat"]["combatants"][0]["current_hp"] == character.current_hp == 38
