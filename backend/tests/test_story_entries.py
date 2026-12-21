import json

from sqlalchemy.orm import sessionmaker

from app.api.game import story_page
from app.models import database
from app.models.models import GameSave, StoryEntry


def test_upgrade_replay_and_rollback(db_session, character, world, monkeypatch):
    db = db_session
    old = [{"role": "dm", "content": "Mira", "mechanics": {"events": []}}]
    save = GameSave(name="Legacy", character=character, world=world, legacy_story=json.dumps(old))
    db.add(save)
    db.commit()
    timestamp = save.updated_at
    monkeypatch.setattr(database, "engine", db.get_bind())
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=db.get_bind()))
    database.init_db()
    database.init_db()
    db.expire_all()
    assert save.updated_at == timestamp
    assert save.legacy_story == "[]"
    assert json.loads(save.story_log) == old
    original_id = save.story_query().one().id
    save.append_story({"role": "player", "content": "discard"})
    db.rollback()
    assert save.story_query().one().id == original_id

    new = [{"role": "player", "content": str(i)} for i in range(40)]
    save.append_story(*new)
    db.commit()
    first = story_page(save.id, 0, 1, db)
    assert first == {"entries": old, "next_cursor": original_id}
    assert story_page(save.id, original_id, 40, db) == {"entries": new, "next_cursor": None}
    assert save.prompt_entries(["mira"], 2, 1) == [{"role": "dm", "content": "Mira"}, *new[-2:]]
    assert save.story_text(start=39, end=41) == new[-2:]
    save.story_log = json.dumps(old)
    db.commit()
    assert json.loads(save.story_log) == old
    game_id = save.id
    db.delete(save)
    db.commit()
    assert not db.query(StoryEntry).filter_by(game_id=game_id).count()
