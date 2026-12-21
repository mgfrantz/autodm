"""Compare the old JSON rewrite with indexed story appends in memory."""

import json
from statistics import median
from time import perf_counter

from app.models.models import Base, Character, GameSave, World
from sqlalchemy import create_engine
from sqlalchemy.orm import Session


def compare(count, repetitions=12):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    pair = [{"role": role, "content": "x" * 500} for role in ("player", "dm")]
    original = json.dumps(pair * (count // 2))
    with Session(engine) as db:
        hero = Character(name="Vale", race="Human", char_class="fighter")
        world = World(name="Ashford", description="River town", world_data="{}")
        legacy = GameSave(
            name="Old", character=hero, world=world, legacy_story=original
        )
        indexed = GameSave(name="New", character=hero, world=world, story_log=original)
        db.add_all([legacy, indexed])
        db.commit()
        timings = {"rewrite_ms": [], "append_ms": []}
        for _ in range(repetitions):
            for operation, samples in timings.items():
                start = perf_counter()
                if operation == "rewrite_ms":
                    legacy.legacy_story = json.dumps(
                        json.loads(legacy.legacy_story) + pair
                    )
                else:
                    indexed.append_story(*pair)
                db.commit()
                samples.append((perf_counter() - start) * 1000)
        assert json.loads(legacy.story_log) == json.loads(indexed.story_log)
    engine.dispose()
    return {name: round(median(samples), 3) for name, samples in timings.items()}


if __name__ == "__main__":
    for size in (100, 10_000):
        print(size, compare(size))
