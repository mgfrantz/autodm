"""Run synthetic turns against the configured provider, without touching a live save."""

import argparse
import asyncio
import json
import statistics
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

import litellm
from app.api import game
from app.engine.inventory import Inventory, create_potion
from app.llm.config import config
from app.llm.dspy_config import ensure_dspy_configured, get_dspy_lm
from app.models.models import Base, Character, GameSave, StoryEntry, World
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def seed(factory):
    inventory = Inventory()
    inventory.add_item(create_potion("Healing Potion", "Restores HP", uses=1))
    with factory.begin() as db:
        hero = Character(
            name="Vale",
            race="Human",
            char_class="fighter",
            level=3,
            current_hp=5,
            max_hp=30,
            inventory=json.dumps(inventory.to_dict()),
        )
        world = World(name="Ashford", description="A river town", world_data="{}")
        save = GameSave(
            name="Benchmark",
            character=hero,
            world=world,
            game_state=json.dumps({"location": "Ashford", "conditions": []}),
        )
        save.append_story(
            {
                "role": "dm",
                "content": "Mira guards the silver bridge in Ashford. "
                "She gave you a healing potion. The password is marigold.",
            }
        )
        db.add(save)
        db.flush()
        return save.id


class Meter:
    """Count actual LiteLLM invocations and provider-reported usage, including application retries."""

    def __init__(self):
        self.sync = litellm.completion
        self.stream = litellm.acompletion
        self.calls = []

    def completion(self, *args, **kwargs):
        record = {"kind": "structured"}
        self.calls.append(record)
        response = self.sync(*args, **kwargs)
        self.usage(record, response)
        return response

    async def acompletion(self, *args, **kwargs):
        record = {"kind": "narration"}
        self.calls.append(record)
        if kwargs.get("stream") and config.provider == "openai-compatible":
            kwargs.setdefault("stream_options", {"include_usage": True})
        response = await self.stream(*args, **kwargs)

        if not kwargs.get("stream"):
            self.usage(record, response)
            return response

        async def chunks():
            async for chunk in response:
                self.usage(record, chunk)
                yield chunk

        return chunks()

    @staticmethod
    def usage(record, response):
        usage = getattr(response, "usage", None)
        if usage:
            record.update(
                input_tokens=usage.prompt_tokens, output_tokens=usage.completion_tokens
            )


async def measure(factory, game_id, action, expected, terms):
    from app.engine.turn_metrics import score_turn
    from app.llm import action_planner

    with factory() as db:
        initial_hp = db.get(GameSave, game_id).character.current_hp
    proposed = []
    validate = action_planner.validate_actions

    def observe(actions):
        proposed.extend(actions)
        return validate(actions)

    meter = Meter()
    first = done = None
    with (
        patch.object(action_planner, "validate_actions", observe),
        patch.object(litellm, "completion", meter.completion),
        patch.object(litellm, "acompletion", meter.acompletion),
    ):
        start = perf_counter()
        response = await game.player_action_stream(
            game_id, game.PlayerAction(action=action), factory
        )
        async for frame in response.body_iterator:
            event = json.loads(frame.removeprefix("data: "))
            if event["type"] == "error":
                raise RuntimeError(event["message"])
            if event["type"] == "chunk" and first is None:
                first = perf_counter()
            if event["type"] == "done":
                done = perf_counter()
                blocking = len(meter.calls)
                turn = event["turn"]
        if done is None or first is None:
            raise RuntimeError("Incomplete narration")
        await response.background()
        finished = perf_counter()
    with factory() as db:
        save = db.get(GameSave, game_id)
        row = (
            db.query(StoryEntry)
            .filter_by(game_id=game_id)
            .order_by(StoryEntry.id.desc())
            .first()
        )
        mechanics = json.loads(row.payload)["mechanics"]
        actual = {
            "hp": save.character.current_hp,
            "location": json.loads(save.game_state)["location"],
            "analysis_complete": not json.loads(save.game_state)["_turn"].get(
                "pending"
            ),
        }
        expected_hp = initial_hp
        if "use_item" in expected:
            expected_hp += sum(
                e["data"].get("healing") or 0 for e in mechanics["events"]
            )
            actual["healed"] = actual["hp"] > initial_hp
        scores = score_turn(
            proposed or mechanics["actions"],
            mechanics["events"],
            row.content,
            expected_functions=expected,
            continuity_terms=terms,
            expected_state={
                "hp": expected_hp,
                "location": "Ashford",
                "analysis_complete": True,
                **({"healed": True} if "use_item" in expected else {}),
            },
            actual_state=actual,
        )
        return {
            "action": action,
            "first_chunk_ms": round((first - start) * 1000),
            "commit_ms": round((done - start) * 1000),
            "total_ms": round((finished - start) * 1000),
            "blocking_calls": blocking,
            "calls": meter.calls,
            "scores": scores,
            "committed_hp_matches": turn["character"].get("hp", initial_hp)
            == actual["hp"],
        }


async def run(repeats, output):
    if not config.base_url and not config.api_key:
        raise SystemExit(
            "Configure LLM_BASE_URL or LLM_API_KEY before running a live benchmark"
        )
    ensure_dspy_configured()
    get_dspy_lm().cache = False
    results = []
    with TemporaryDirectory() as directory:
        engine = create_engine(f"sqlite:///{directory}/benchmark.db")
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine)
        for _ in range(repeats):
            game_id = seed(factory)
            for action, expected, terms in [
                ("Drink the healing potion", ["use_item"], ["potion"]),
                (
                    "I ask Mira to remind me of the password she gave me.",
                    [],
                    ["marigold"],
                ),
                (
                    "I sneak past Mira. Roll a Stealth check against DC 15.",
                    ["roll_dice"],
                    ["Mira"],
                ),
            ]:
                result = await measure(factory, game_id, action, expected, terms)
                results.append(result)
                print(json.dumps(result), flush=True)
        engine.dispose()
    medians = {
        key: statistics.median(row[key] for row in results)
        for key in ("first_chunk_ms", "commit_ms", "total_ms")
    }
    report = {"model": config.model, "medians_ms": medians, "turns": results}
    if output:
        output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"medians_ms": medians}))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    asyncio.run(run(args.repeats, args.output))
